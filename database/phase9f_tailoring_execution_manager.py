"""Durable Phase 9F-F orchestration for confirmed Minor/Full tailoring.

The manager owns only the private orchestration ledger.  User-visible changed
content remains an ordinary Phase 7 draft, and the existing fit, approval,
and Phase 8 engines remain authoritative.
"""

from __future__ import annotations

import hashlib
import json
import inspect
import sqlite3
import tempfile
import uuid
from contextlib import nullcontext
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from database import db_manager
from database import tailoring_version_manager as base_manager
from database.application_blueprint_manager import (
    get_current_application_blueprint_decision,
)
from database.jd_library_manager import get_exact_job_description_for_application
from database.phase9f_application_confirmation_manager import (
    get_phase9f_application_confirmation,
    init_phase9f_application_confirmation_schema,
)
from database.phase9f_application_execution_manager import (
    resolve_exact_phase9f_d_source,
)
from database.tailoring_generation_control import (
    find_cached_tailoring_generation,
    get_tailoring_generation,
    list_tailoring_generations,
    record_generation_metadata,
    restore_tailoring_generation_as_draft,
)
from database.tailoring_verification_manager import (
    get_latest_tailoring_verification,
    get_tailoring_verification_approval_gate,
    refresh_tailoring_verification_readiness,
    save_tailoring_verification,
)
from database.tailoring_version_manager import save_application_tailoring_generation
from database.user_profile_manager import get_all_evidence_items_for_snapshot
from llm import drain_call_ledger, get_active_model, reset_call_ledger, summarise_call_usage
from resume_builder.docx_projects_skills_replacer import (
    DEFAULT_MINIMUM_TOTAL_SKILLS,
    generate_tailored_resume_copy_fit_one_page,
    prepare_fitting_input_snapshot,
    resolve_effective_fitting_bullet_ceiling,
    resolve_fitting_bullet_allocation_mode,
)
from resume_builder.fitting_provenance import (
    PHASE6C_SEARCH_ALGORITHM_VERSION,
    normalise_fitting_search_algorithm_provenance,
    resolve_fitting_search_algorithm_version,
)
from tailoring.phase8_verification import build_phase8_verification
from tailoring.phase8_verification import (
    PHASE8_VERIFICATION_VERSION,
    build_final_resume_profile,
)
from tailoring.jd_specific_rephrase_preview import (
    JD_REPHRASE_PREVIEW_VERSION,
    evaluate_rephrase_batch_candidate,
    evaluate_rephrase_candidate,
)
from tailoring.phase9e_blueprint_selection import (
    build_effective_tailoring_report,
    fingerprint_value,
    materialise_phase9e_starting_sections,
)
from tailoring.phase9f_tailoring_execution import (
    PHASE9F_F_EVENT_VERSION,
    PHASE9F_F_CONTENT_CHANGE_POLICY_VERSION,
    PHASE9F_F_IDENTITY_POLICY_VERSION,
    PHASE9F_F_FIT_SETTINGS_POLICY_VERSION,
    PHASE9F_F_GENERATION_SETTINGS_POLICY_VERSION,
    PHASE9F_F_MODEL_BINDING_POLICY_VERSION,
    PHASE9F_F_SECTION_SCOPE_POLICY_VERSION,
    PHASE9F_F_SOURCE_ARTIFACT_POLICY_VERSION,
    PHASE9F_F_STAGE_OUTPUT_POLICY_VERSION,
    PHASE9F_F_VERSION,
    Phase9FFExecutionError,
    VALID_INTENSITIES,
    build_execution_identity,
    build_frozen_evidence_snapshot,
    build_section_scope,
    prepare_execution,
    validate_minor_full_execution_scope,
)
from tailoring.combined_project_bullet_sources_v2_7 import (
    POLICY_VERSION as COMBINED_BULLET_POLICY_VERSION,
)
from tailoring.project_section_tailor import (
    build_project_candidate_pool,
    estimate_project_section_length,
    tailor_projects_section,
)
from tailoring.skills_section_tailor import tailor_skills_section
from tailoring.adaptive_skill_selection_v2 import (
    apply_adaptive_skill_selection,
    normalise_adaptive_fit_settings,
)
from tailoring.adaptive_project_selection_v3 import (
    apply_adaptive_project_selection,
    normalise_adaptive_project_settings,
)
from tailoring.tailoring_generation_fingerprint import (
    build_tailoring_input_fingerprint,
)


EXECUTION_STATUSES = {
    "not_started",
    "preparing",
    "running",
    "blocked",
    "waiting_for_approval",
    "waiting_for_phase8",
    "completed",
    "failed",
}


# New F sessions use the ordinary Application Session version table for each
# generated résumé.  The F row remains only the immutable session context and
# append-only audit ledger.  Do not use this marker to reinterpret the older
# private-stage-output contract.
PHASE9F_F_NORMAL_LIFECYCLE_VERSION = "phase9f-f-normal-generation-lifecycle-v1"
PHASE9F_F_NORMAL_GENERATION_KIND = "phase9f_f_normal_projects_skills"
PHASE9F_F_NORMAL_FIT_KIND = "phase9f_f_normal_fit"
PHASE9F_F_NORMAL_REPHRASE_KIND = "phase9f_f_normal_jd_rephrase"
APPLICATION_SESSION_REPHRASE_KIND = "application_session_jd_rephrase"
PHASE9F_F_NORMAL_EVIDENCE_POOL_POLICY_VERSION = (
    "phase9f-f-normal-evidence-pool-v1"
)
PHASE9F_F_NORMAL_FIT_RENDER_POLICY_VERSION = (
    "phase9f-f-normal-fit-render-v2-format-fidelity"
)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    connection = base_manager._connect()
    connection.row_factory = sqlite3.Row
    return connection


def _connect_read_only() -> sqlite3.Connection | None:
    """Open an existing database without creating files during passive reads."""
    path = Path(base_manager.DB_PATH)
    if not path.is_file():
        return None
    connection = sqlite3.connect(
        f"{path.resolve().as_uri()}?mode=ro",
        uri=True,
    )
    connection.row_factory = sqlite3.Row
    return connection


def _clean(value: Any) -> str:
    return " ".join(str(value or "").replace("\u00a0", " ").split()).strip()


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str, sort_keys=True)


def _load(value: Any, fallback: Any) -> Any:
    try:
        parsed = json.loads(str(value or ""))
    except (TypeError, json.JSONDecodeError):
        return deepcopy(fallback)
    return parsed if isinstance(parsed, type(fallback)) else deepcopy(fallback)


def _table_exists(connection: sqlite3.Connection, name: str) -> bool:
    return connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def init_phase9f_tailoring_execution_schema() -> None:
    """Apply additive, idempotent Phase 9F-F private execution storage."""
    init_phase9f_application_confirmation_schema()
    connection = _connect()
    try:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS phase9f_tailoring_executions (
                execution_id TEXT PRIMARY KEY,
                execution_fingerprint TEXT NOT NULL UNIQUE,
                application_id INTEGER NOT NULL UNIQUE,
                execution_version TEXT NOT NULL,
                identity_policy_version TEXT NOT NULL,
                confirmation_id TEXT NOT NULL,
                confirmation_fingerprint TEXT NOT NULL,
                phase9e_decision_id TEXT NOT NULL,
                phase9e_decision_fingerprint TEXT NOT NULL,
                confirmed_intensity TEXT NOT NULL CHECK (
                    confirmed_intensity IN ('minor', 'full')
                ),
                source_type TEXT NOT NULL,
                source_id TEXT NOT NULL,
                starting_snapshot_fingerprint TEXT NOT NULL,
                exact_jd_identity_fingerprint TEXT NOT NULL,
                evidence_snapshot_fingerprint TEXT NOT NULL,
                opportunity_fingerprint TEXT NOT NULL,
                section_scope_fingerprint TEXT NOT NULL,
                status TEXT NOT NULL,
                current_stage TEXT NOT NULL,
                attempt_count INTEGER NOT NULL,
                generation_id TEXT,
                phase8_verification_id TEXT,
                phase8_verification_fingerprint TEXT,
                terminal_reason TEXT,
                last_error_code TEXT,
                last_error_message TEXT,
                semantic_identity_json TEXT NOT NULL,
                source_artifact_json TEXT NOT NULL DEFAULT '{}',
                evidence_snapshot_json TEXT NOT NULL,
                section_scope_json TEXT NOT NULL,
                stage_outputs_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_phase9f_f_execution_status
            ON phase9f_tailoring_executions (
                status, current_stage, updated_at DESC
            );

            CREATE TABLE IF NOT EXISTS phase9f_tailoring_execution_events (
                event_id TEXT PRIMARY KEY,
                event_fingerprint TEXT NOT NULL UNIQUE,
                event_version TEXT NOT NULL,
                event_type TEXT NOT NULL,
                execution_id TEXT NOT NULL,
                application_id INTEGER NOT NULL,
                attempt_number INTEGER NOT NULL,
                status TEXT NOT NULL,
                current_stage TEXT NOT NULL,
                actor_label TEXT NOT NULL,
                event_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_phase9f_f_execution_events
            ON phase9f_tailoring_execution_events (
                application_id, created_at DESC, event_id DESC
            );
            """
        )
        columns = {
            str(row[1])
            for row in connection.execute(
                "PRAGMA table_info(phase9f_tailoring_executions)"
            ).fetchall()
        }
        if "source_artifact_json" not in columns:
            connection.execute(
                "ALTER TABLE phase9f_tailoring_executions "
                "ADD COLUMN source_artifact_json TEXT NOT NULL DEFAULT '{}'"
            )
        from database.phase9f_session_revision import ensure_tables
        ensure_tables(connection)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _event_id(payload: dict[str, Any]) -> tuple[str, str]:
    fingerprint = fingerprint_value(payload)
    return fingerprint[:32], fingerprint


def _insert_event(
    connection: sqlite3.Connection,
    *,
    execution_id: str,
    application_id: int,
    attempt_number: int,
    event_type: str,
    status: str,
    current_stage: str,
    actor_label: str,
    details: dict[str, Any],
    created_at: str | None = None,
) -> None:
    created = created_at or _now()
    event_id, event_fingerprint = _event_id(
        {
            "event_version": PHASE9F_F_EVENT_VERSION,
            "event_type": event_type,
            "execution_id": execution_id,
            "application_id": int(application_id),
            "attempt_number": int(attempt_number),
            "status": status,
            "current_stage": current_stage,
            "details": details,
            "created_at": created,
        }
    )
    connection.execute(
        """
        INSERT OR IGNORE INTO phase9f_tailoring_execution_events (
            event_id, event_fingerprint, event_version, event_type,
            execution_id, application_id, attempt_number, status,
            current_stage, actor_label, event_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            event_id,
            event_fingerprint,
            PHASE9F_F_EVENT_VERSION,
            event_type,
            execution_id,
            int(application_id),
            int(attempt_number),
            status,
            current_stage,
            _clean(actor_label) or "Local user",
            _dump(details),
            created,
        ),
    )


def _normalise_fitting_stage_provenance(
    stage_outputs: dict[str, Any],
) -> dict[str, Any]:
    """Add read-side search provenance to historical private F fit results."""
    outputs = deepcopy(stage_outputs)
    fitting = outputs.get("fitting")
    if not isinstance(fitting, dict):
        return outputs
    result = normalise_fitting_search_algorithm_provenance(
        fitting.get("result")
    )
    if isinstance(result, dict):
        fitting["result"] = result
        fitting.setdefault(
            "fitting_search_algorithm_version",
            resolve_fitting_search_algorithm_version(result),
        )
    outputs["fitting"] = fitting
    return outputs


def _row_to_execution(row: sqlite3.Row) -> dict[str, Any]:
    keys = set(row.keys())
    stage_outputs = _normalise_fitting_stage_provenance(
        _load(row["stage_outputs_json"], {})
    )
    return {
        "execution_id": str(row["execution_id"]),
        "execution_fingerprint": str(row["execution_fingerprint"]),
        "application_id": int(row["application_id"]),
        "execution_version": str(row["execution_version"]),
        "identity_policy_version": str(row["identity_policy_version"]),
        "confirmation_id": str(row["confirmation_id"]),
        "confirmation_fingerprint": str(row["confirmation_fingerprint"]),
        "phase9e_decision_id": str(row["phase9e_decision_id"]),
        "phase9e_decision_fingerprint": str(row["phase9e_decision_fingerprint"]),
        "confirmed_intensity": str(row["confirmed_intensity"]),
        "source_type": str(row["source_type"]),
        "source_id": str(row["source_id"]),
        "starting_snapshot_fingerprint": str(row["starting_snapshot_fingerprint"]),
        "exact_jd_identity_fingerprint": str(row["exact_jd_identity_fingerprint"]),
        "evidence_snapshot_fingerprint": str(row["evidence_snapshot_fingerprint"]),
        "opportunity_fingerprint": str(row["opportunity_fingerprint"]),
        "section_scope_fingerprint": str(row["section_scope_fingerprint"]),
        "status": str(row["status"]),
        "current_stage": str(row["current_stage"]),
        "attempt_count": int(row["attempt_count"]),
        "generation_id": str(row["generation_id"] or ""),
        "phase8_verification_id": str(row["phase8_verification_id"] or ""),
        "phase8_verification_fingerprint": str(row["phase8_verification_fingerprint"] or ""),
        "terminal_reason": str(row["terminal_reason"] or ""),
        "last_error_code": str(row["last_error_code"] or ""),
        "last_error_message": str(row["last_error_message"] or ""),
        "semantic_identity": _load(row["semantic_identity_json"], {}),
        "source_artifact": _load(
            row["source_artifact_json"] if "source_artifact_json" in keys else "{}",
            {},
        ),
        "evidence_snapshot": _load(row["evidence_snapshot_json"], {}),
        "section_scope": _load(row["section_scope_json"], {}),
        "stage_outputs": stage_outputs,
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
        "completed_at": str(row["completed_at"] or ""),
    }


def get_phase9f_tailoring_execution(application_id: int, *, generation_id: str | None = None) -> dict[str, Any] | None:
    """Read F state without applying migrations or writing rows."""
    connection = _connect_read_only()
    if connection is None:
        return None
    try:
        if not _table_exists(connection, "phase9f_tailoring_executions"):
            return None
        from database.phase9f_session_revision import active_execution_row
        row = active_execution_row(connection, int(application_id), generation_id=generation_id)
        if row is None:
            return None
        execution = _row_to_execution(row)
        uncertain_stage = _requested_stage_without_result(execution)
        if uncertain_stage:
            execution["recovery_state"] = "model_attempt_uncertain"
            execution["uncertain_stage"] = uncertain_stage
        return execution
    finally:
        connection.close()


def list_phase9f_tailoring_execution_events(application_id: int) -> list[dict[str, Any]]:
    connection = _connect_read_only()
    if connection is None:
        return []
    try:
        if not _table_exists(connection, "phase9f_tailoring_execution_events"):
            return []
        rows = connection.execute(
            """
            SELECT * FROM phase9f_tailoring_execution_events
            WHERE application_id=? ORDER BY created_at, event_id
            """,
            (int(application_id),),
        ).fetchall()
        return [
            {
                "event_id": str(row["event_id"]),
                "event_type": str(row["event_type"]),
                "status": str(row["status"]),
                "current_stage": str(row["current_stage"]),
                "attempt_number": int(row["attempt_number"]),
                "details": _load(row["event_json"], {}),
                "created_at": str(row["created_at"]),
            }
            for row in rows
        ]
    finally:
        connection.close()


def delete_phase9f_tailoring_execution(application_id: int) -> None:
    """Delete only F orchestration rows during whole-session deletion."""
    connection = _connect()
    try:
        if not _table_exists(connection, "phase9f_tailoring_executions"):
            return
        connection.execute("BEGIN IMMEDIATE")
        if _table_exists(connection, "phase9f_tailoring_execution_events"):
            connection.execute(
                "DELETE FROM phase9f_tailoring_execution_events WHERE application_id=?",
                (int(application_id),),
            )
        connection.execute(
            "DELETE FROM phase9f_tailoring_executions WHERE application_id=?",
            (int(application_id),),
        )
        if _table_exists(connection, 'phase9f_execution_revisions'):
            connection.execute('DELETE FROM phase9f_execution_revisions WHERE application_id=?', (int(application_id),))
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _load_execution_inputs(application_id: int) -> tuple[
    dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]
]:
    confirmation = get_phase9f_application_confirmation(application_id)
    decision = get_current_application_blueprint_decision(application_id)
    exact_jd = get_exact_job_description_for_application(application_id)
    application = db_manager.get_application_by_id(application_id)
    if not isinstance(application, dict) or not isinstance(application.get("report"), dict):
        raise Phase9FFExecutionError(
            "The Phase 9F-D Application Session baseline report is unavailable.",
            code="application_baseline_missing",
        )
    if confirmation is None or decision is None or exact_jd is None:
        raise Phase9FFExecutionError(
            "The current Phase 9F-D confirmation, binding, or exact JD is missing.",
            code="phase9f_d_scope_missing",
        )
    report = deepcopy(application['report'])
    if (report.get('meta') or {}).get('document_analysis'):
        from tailoring.initial_analysis_explainer import load_frozen_document_report
        report['frozen_initial_resume_report'] = load_frozen_document_report(application_id)
    return confirmation, decision, exact_jd, application, report


def _source_artifact_identity(artifact: dict[str, Any]) -> dict[str, Any]:
    """Return the immutable identity for one already-resolved DOCX artifact."""
    content = artifact.get("artifact_bytes")
    artifact_type = _clean(artifact.get("artifact_type")).lower()
    expected_hash = _clean(artifact.get("sha256"))
    try:
        expected_size = int(artifact.get("byte_size") or -1)
    except (TypeError, ValueError):
        expected_size = -1
    actual_hash = hashlib.sha256(content).hexdigest() if isinstance(content, bytes) else ""
    if (
        artifact_type != "docx"
        or not isinstance(content, bytes)
        or not content
        or not expected_hash
        or expected_size < 0
        or len(content) != expected_size
        or actual_hash != expected_hash
    ):
        raise Phase9FFExecutionError(
            "The exact immutable DOCX artifact failed hash or size validation.",
            code="source_docx_artifact_invalid",
            stage="source_preparation",
        )
    return {
        "policy_version": PHASE9F_F_SOURCE_ARTIFACT_POLICY_VERSION,
        "artifact_type": "docx",
        "sha256": expected_hash,
        "byte_size": expected_size,
    }


def _exact_docx_artifact(
    source_bundle: dict[str, Any],
    *,
    expected_identity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve one exact immutable DOCX without trusting a path as authority."""
    candidates = [
        artifact
        for artifact in source_bundle.get("artifacts") or []
        if isinstance(artifact, dict)
        and _clean(artifact.get("artifact_type")).lower() == "docx"
    ]
    if len(candidates) != 1:
        raise Phase9FFExecutionError(
            "The exact immutable D-bound DOCX source artifact is unavailable.",
            code="source_docx_missing",
            stage="source_preparation",
        )
    artifact = deepcopy(candidates[0])
    identity = _source_artifact_identity(artifact)
    if expected_identity:
        comparable = {
            key: identity.get(key)
            for key in ("policy_version", "artifact_type", "sha256", "byte_size")
        }
        expected = {
            key: expected_identity.get(key)
            for key in ("policy_version", "artifact_type", "sha256", "byte_size")
        }
        if comparable != expected:
            raise Phase9FFExecutionError(
                "The exact immutable DOCX source changed after Phase 9F-F preparation.",
                code="source_docx_identity_mismatch",
                stage="fitting",
            )
    return {
        **identity,
        "source_path": _clean(artifact.get("source_path")),
        "artifact_bytes": bytes(artifact["artifact_bytes"]),
    }


def _resolve_prepared_source_artifact(
    *,
    decision: dict[str, Any],
    confirmation: dict[str, Any],
    expected_identity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    source_bundle = resolve_exact_phase9f_d_source(
        decision=decision,
        confirmation=confirmation,
        require_reuse_page_proof=False,
    )
    return _exact_docx_artifact(
        source_bundle,
        expected_identity=expected_identity,
    )


def prepare_phase9f_tailoring_execution(
    application_id: int,
    *,
    frozen_evidence_snapshot: dict[str, Any] | None = None,
    frozen_section_scope: dict[str, Any] | None = None,
    frozen_source_artifact: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build one F identity from current D-bound facts without persistence."""
    confirmation, decision, exact_jd, application, application_report = _load_execution_inputs(
        int(application_id)
    )
    from analysis_stability.stable_evidence_scoring import SCORING_VERSION
    from tailoring.phase9f_scoring_policy_registry_v312b2190 import needs_exact_recheck
    if needs_exact_recheck(decision, SCORING_VERSION) and decision.get('current_scope_status') != 'current':
        raise Phase9FFExecutionError('Scoring policy changed; recheck and accept the current policy first.', code='scoring_policy_transition_required')
    scope_validator = validate_minor_full_execution_scope
    if decision.get("scoring_policy_transition"):
        from tailoring.phase9f_policy_adoption_v312b215c2 import validate_execution_scope
        scope_validator = validate_execution_scope
    scope = scope_validator(
        application_id=int(application_id),
        confirmation=confirmation,
        decision=decision,
        exact_jd=exact_jd,
    )
    # All generation-facing baseline values come from the exact immutable
    # Phase 9E snapshot and its exact linked JD.  The mutable application
    # report supplies only the enclosing session context.
    baseline_report = build_effective_tailoring_report(
        application_report,
        decision,
    )
    if decision.get("scoring_policy_transition"):
        from tailoring.phase9f_policy_adoption_v312b215c2 import current_base_report
        baseline_report = current_base_report(baseline_report, decision)
    evidence_snapshot = (
        deepcopy(frozen_evidence_snapshot)
        if isinstance(frozen_evidence_snapshot, dict)
        and isinstance(frozen_evidence_snapshot.get("rows"), list)
        else build_frozen_evidence_snapshot(get_all_evidence_items_for_snapshot())
    )
    if isinstance(frozen_section_scope, dict) and frozen_section_scope:
        section_scope = deepcopy(frozen_section_scope)
        if (
            section_scope.get("policy_version")
            != PHASE9F_F_SECTION_SCOPE_POLICY_VERSION
            or section_scope.get("confirmed_intensity")
            != scope["confirmed_intensity"]
        ):
            raise Phase9FFExecutionError(
                "The stored Phase 9F-F section scope is no longer supported.",
                code="section_scope_policy_unsupported",
            )
        snapshot_rows = {
            int(row.get("id") or 0): row
            for row in evidence_snapshot.get("rows") or []
            if isinstance(row, dict)
        }
        selected_rows = section_scope.get("selected_evidence") or []
        if any(
            not isinstance(row, dict)
            or snapshot_rows.get(int(row.get("id") or 0)) != row
            for row in selected_rows
        ):
            raise Phase9FFExecutionError(
                "The stored Phase 9F-F selected evidence does not match its frozen snapshot.",
                code="section_scope_evidence_mismatch",
            )
    else:
        section_scope = build_section_scope(
            application_id=int(application_id),
            baseline_report=baseline_report,
            evidence_snapshot=evidence_snapshot,
            confirmed_intensity=scope["confirmed_intensity"],
        )
    if section_scope.get("enabled_sections"):
        if isinstance(frozen_source_artifact, dict) and frozen_source_artifact:
            source_artifact = deepcopy(frozen_source_artifact)
            source_identity = {
                key: source_artifact.get(key)
                for key in ("policy_version", "artifact_type", "sha256", "byte_size")
            }
            try:
                valid_size = int(source_identity.get("byte_size") or -1) >= 0
            except (TypeError, ValueError):
                valid_size = False
            if (
                source_identity.get("policy_version")
                != PHASE9F_F_SOURCE_ARTIFACT_POLICY_VERSION
                or source_identity.get("artifact_type") != "docx"
                or len(_clean(source_identity.get("sha256"))) != 64
                or not valid_size
            ):
                raise Phase9FFExecutionError(
                    "The stored Phase 9F-F DOCX artifact identity is unsupported.",
                    code="source_docx_identity_unsupported",
                )
        else:
            resolved_source_artifact = _resolve_prepared_source_artifact(
                decision=decision,
                confirmation=confirmation,
            )
            source_artifact = {
                key: resolved_source_artifact.get(key)
                for key in (
                    "policy_version",
                    "artifact_type",
                    "sha256",
                    "byte_size",
                    "source_path",
                )
            }
        source_artifact_identity = {
            key: source_artifact.get(key)
            for key in ("policy_version", "artifact_type", "sha256", "byte_size")
        }
    else:
        source_artifact = {}
        source_artifact_identity = {}
    # Model selection belongs to the explicit Projects/Skills action.  The
    # durable execution identity freezes only the binding contract so opening
    # or initializing F cannot prematurely select a paid-generation model.
    model_policy = {
        "policy_version": PHASE9F_F_MODEL_BINDING_POLICY_VERSION,
        "binding_boundary": "first_explicit_projects_skills_action",
        "model_execution": "existing_projects_and_skills_engines",
        "temperature": 0.0,
    }
    identity = build_execution_identity(
        validated_scope=scope,
        evidence_snapshot=evidence_snapshot,
        section_scope=section_scope,
        model_policy=model_policy,
        source_artifact_identity=source_artifact_identity,
    )
    return {
        **prepare_execution(identity=identity),
        "scope": scope,
        "confirmation": confirmation,
        "decision": decision,
        "exact_jd": exact_jd,
        "application": application,
        "baseline_report": baseline_report,
        "evidence_snapshot": evidence_snapshot,
        "section_scope": section_scope,
        "model_policy": model_policy,
        "source_artifact": source_artifact,
    }


def _start_or_reuse_execution(
    *, prepared: dict[str, Any], actor_label: str
) -> dict[str, Any]:
    identity = prepared["semantic_identity"]
    application_id = int(identity["application_id"])
    connection = _connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        from database.phase9f_session_revision import active_execution_row, confirmation_row
        existing = active_execution_row(connection, application_id)
        confirmation = confirmation_row(connection, application_id)
        is_revision = connection.execute('SELECT 1 FROM phase9f_confirmation_revisions WHERE confirmation_id=?', (confirmation['confirmation_id'],)).fetchone() is not None
        table = 'phase9f_execution_revisions' if is_revision else 'phase9f_tailoring_executions'
        now = _now()
        if existing is not None:
            execution = _row_to_execution(existing)
            if execution["execution_fingerprint"] != prepared["execution_fingerprint"]:
                raise Phase9FFExecutionError(
                    "This Application Session is already bound to a different Phase 9F-F execution identity.",
                    code="execution_identity_conflict",
                )
            connection.rollback()
            return {**execution, "cache_status": "reused"}

        scope = prepared["scope"]
        section_scope = prepared["section_scope"]
        connection.execute(
            f"""
            INSERT INTO {table} (
                execution_id, execution_fingerprint, application_id,
                execution_version, identity_policy_version,
                confirmation_id, confirmation_fingerprint,
                phase9e_decision_id, phase9e_decision_fingerprint,
                confirmed_intensity, source_type, source_id,
                starting_snapshot_fingerprint, exact_jd_identity_fingerprint,
                evidence_snapshot_fingerprint, opportunity_fingerprint,
                section_scope_fingerprint, status, current_stage, attempt_count,
                semantic_identity_json, source_artifact_json, evidence_snapshot_json, section_scope_json,
                stage_outputs_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                      'preparing', 'source_preparation', 1, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                prepared["execution_id"],
                prepared["execution_fingerprint"],
                application_id,
                PHASE9F_F_VERSION,
                PHASE9F_F_IDENTITY_POLICY_VERSION,
                scope["confirmation_id"],
                scope["confirmation_fingerprint"],
                scope["phase9e_decision_id"],
                scope["phase9e_decision_fingerprint"],
                scope["confirmed_intensity"],
                scope["source"]["source_type"],
                scope["source"]["source_id"],
                scope["starting_snapshot_fingerprint"],
                scope["exact_jd"]["jd_identity_fingerprint"],
                prepared["evidence_snapshot"]["snapshot_fingerprint"],
                section_scope["opportunity_fingerprint"],
                section_scope["scope_fingerprint"],
                _dump(prepared["semantic_identity"]),
                _dump(prepared["source_artifact"]),
                _dump(prepared["evidence_snapshot"]),
                _dump(section_scope),
                _dump(
                    {
                        "policy_version": PHASE9F_F_STAGE_OUTPUT_POLICY_VERSION,
                        "normal_lifecycle_adapter_version": (
                            PHASE9F_F_NORMAL_LIFECYCLE_VERSION
                        ),
                    }
                ),
                now,
                now,
            ),
        )
        _insert_event(
            connection,
            execution_id=prepared["execution_id"],
            application_id=application_id,
            attempt_number=1,
            event_type="tailoring_execution_prepared",
            status="preparing",
            current_stage="source_preparation",
            actor_label=actor_label,
            details={
                "confirmed_intensity": scope["confirmed_intensity"],
                "enabled_sections": section_scope["enabled_sections"],
                "evidence_snapshot_fingerprint": prepared["evidence_snapshot"][
                    "snapshot_fingerprint"
                ],
            },
            created_at=now,
        )
        connection.commit()
        row = connection.execute(
            f"SELECT * FROM {table} WHERE execution_id=?",
            (prepared["execution_id"],),
        ).fetchone()
        return {**_row_to_execution(row), "cache_status": "created"}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _can_reuse_legacy_pre_stage_execution(
    *, existing: dict[str, Any], prepared: dict[str, Any]
) -> bool:
    """Permit an unspent older F initialization without rewriting its identity.

    This narrow bridge exists only for pre-stage rows from the uncommitted F
    contract.  Any requested/finished paid stage remains fail-closed: its old
    stage input may have bound settings under the previous policy.
    """
    if _clean(existing.get("identity_policy_version")) == PHASE9F_F_IDENTITY_POLICY_VERSION:
        return False
    if _clean(existing.get("status")) != "preparing":
        return False
    outputs = existing.get("stage_outputs") or {}
    if any(
        key in outputs
        for key in ("generation_settings", "projects", "skills", "fitting", "fitting_attempts")
    ):
        return False
    scope = prepared["scope"]
    section_scope = prepared["section_scope"]
    comparisons = (
        (_clean(existing.get("confirmation_fingerprint")), _clean(scope.get("confirmation_fingerprint"))),
        (_clean(existing.get("phase9e_decision_fingerprint")), _clean(scope.get("phase9e_decision_fingerprint"))),
        (_clean(existing.get("starting_snapshot_fingerprint")), _clean(scope.get("starting_snapshot_fingerprint"))),
        (_clean(existing.get("exact_jd_identity_fingerprint")), _clean((scope.get("exact_jd") or {}).get("jd_identity_fingerprint"))),
        (_clean(existing.get("evidence_snapshot_fingerprint")), _clean((prepared.get("evidence_snapshot") or {}).get("snapshot_fingerprint"))),
        (_clean(existing.get("section_scope_fingerprint")), _clean(section_scope.get("scope_fingerprint"))),
    )
    return all(left and left == right for left, right in comparisons)


def prepare_or_reuse_phase9f_tailoring_execution(
    *, application_id: int, actor_label: str = "Local user"
) -> dict[str, Any]:
    """Persist deterministic F preparation before any paid stage starts."""
    existing = get_phase9f_tailoring_execution(int(application_id))
    init_phase9f_tailoring_execution_schema()
    prepared = prepare_phase9f_tailoring_execution(
        int(application_id),
        frozen_evidence_snapshot=(existing or {}).get("evidence_snapshot"),
        frozen_section_scope=(existing or {}).get("section_scope"),
        frozen_source_artifact=(existing or {}).get("source_artifact"),
    )
    if existing is not None and _can_reuse_legacy_pre_stage_execution(
        existing=existing,
        prepared=prepared,
    ):
        execution = {**existing, "cache_status": "legacy_pre_stage_reused"}
    else:
        execution = _start_or_reuse_execution(prepared=prepared, actor_label=actor_label)
    if execution["status"] == "preparing" and not execution["section_scope"].get(
        "enabled_sections"
    ):
        execution = _update_execution(
            execution_id=execution["execution_id"],
            status="blocked",
            current_stage="no_addressable_changes",
            terminal_reason="no_addressable_changes",
            event_type="no_addressable_changes",
            actor_label=actor_label,
            details={
                "projects_addressable": False,
                "skills_addressable": False,
                "model_call_count": 0,
            },
        )
    return {"execution": execution, "prepared": prepared}


def _update_execution(
    *,
    execution_id: str,
    status: str,
    current_stage: str,
    stage_outputs: dict[str, Any] | None = None,
    generation_id: str | None = None,
    phase8_verification: dict[str, Any] | None = None,
    terminal_reason: str | None = None,
    last_error: Phase9FFExecutionError | Exception | None = None,
    event_type: str,
    actor_label: str,
    details: dict[str, Any],
) -> dict[str, Any]:
    if status not in EXECUTION_STATUSES:
        raise ValueError(f"Unsupported Phase 9F-F status: {status}")
    connection = _connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        from database.phase9f_session_revision import execution_table
        table = execution_table(connection, execution_id)
        row = connection.execute(
            f"SELECT * FROM {table} WHERE execution_id=?",
            (execution_id,),
        ).fetchone()
        if row is None:
            raise Phase9FFExecutionError(
                "The Phase 9F-F execution disappeared during persistence.",
                code="execution_missing",
            )
        current = _row_to_execution(row)
        now = _now()
        error_code = getattr(last_error, "code", "") if last_error else ""
        error_message = str(last_error) if last_error else ""
        verification = phase8_verification or {}
        connection.execute(
            f"""
            UPDATE {table}
            SET status=?, current_stage=?, stage_outputs_json=COALESCE(?, stage_outputs_json),
                generation_id=COALESCE(?, generation_id),
                phase8_verification_id=COALESCE(?, phase8_verification_id),
                phase8_verification_fingerprint=COALESCE(?, phase8_verification_fingerprint),
                terminal_reason=COALESCE(?, terminal_reason),
                last_error_code=?, last_error_message=?, updated_at=?,
                completed_at=CASE WHEN ?='completed' THEN ? ELSE completed_at END
            WHERE execution_id=?
            """,
            (
                status,
                current_stage,
                _dump(stage_outputs) if stage_outputs is not None else None,
                generation_id,
                _clean(verification.get("verification_id")) or None,
                _clean(verification.get("verification_fingerprint")) or None,
                terminal_reason,
                error_code or None,
                error_message or None,
                now,
                status,
                now,
                execution_id,
            ),
        )
        _insert_event(
            connection,
            execution_id=execution_id,
            application_id=current["application_id"],
            attempt_number=current["attempt_count"],
            event_type=event_type,
            status=status,
            current_stage=current_stage,
            actor_label=actor_label,
            details=details,
            created_at=now,
        )
        connection.commit()
        updated = connection.execute(
            f"SELECT * FROM {table} WHERE execution_id=?",
            (execution_id,),
        ).fetchone()
        return _row_to_execution(updated)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _stage_input_fingerprint(
    *, execution: dict[str, Any], stage: str, payload: dict[str, Any]
) -> str:
    return fingerprint_value(
        {
            "execution_fingerprint": execution["execution_fingerprint"],
            "stage": stage,
            "payload": payload,
        }
    )


_GENERATION_ALLOCATION_MODES = {
    "adaptive",
    "prefer_available_evidence",
    "all_canonical_before_fitting",
}


def _integer_setting(
    value: Any,
    *,
    name: str,
    minimum: int,
    maximum: int,
) -> int:
    try:
        normalised = int(value)
    except (TypeError, ValueError) as exc:
        raise Phase9FFExecutionError(
            f"The Phase 9F-F {name} setting is invalid.",
            code=f"{name}_invalid",
            stage="generation_settings",
        ) from exc
    if normalised < minimum or normalised > maximum:
        raise Phase9FFExecutionError(
            f"The Phase 9F-F {name} setting is outside the supported range.",
            code=f"{name}_invalid",
            stage="generation_settings",
        )
    return normalised


def _canonical_generation_settings(settings: dict[str, Any] | None) -> dict[str, Any]:
    """Canonicalise the existing normal Projects/Skills controls at action time."""
    source = settings if isinstance(settings, dict) else {}
    mode = _clean(source.get("bullet_allocation_mode") or "prefer_available_evidence").lower()
    if mode not in _GENERATION_ALLOCATION_MODES:
        raise Phase9FFExecutionError(
            "The selected bullet allocation mode is unsupported.",
            code="bullet_allocation_mode_invalid",
            stage="generation_settings",
        )
    return {
        "policy_version": PHASE9F_F_GENERATION_SETTINGS_POLICY_VERSION,
        "max_projects": _integer_setting(
            source.get("max_projects", 3),
            name="max_projects",
            minimum=1,
            maximum=8,
        ),
        "max_bullets": _integer_setting(
            source.get("max_bullets", 3),
            name="max_bullets",
            minimum=1,
            maximum=4,
        ),
        "bullet_allocation_mode": mode,
    }



def _half_point_setting(value: Any, *, name: str) -> float | int:
    # Accept 0..20 pt in half-point steps; preserve historical integer fingerprints.
    try:
        if isinstance(value, bool):
            raise ValueError("bool is not a spacing value")
        numeric = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise Phase9FFExecutionError(
            f"The Phase 9F-F {name} setting must be a number.",
            code=f"{name}_invalid", stage="fitting",
        ) from exc
    if not 0.0 <= numeric <= 20.0 or numeric * 2 != round(numeric * 2):
        raise Phase9FFExecutionError(
            f"The Phase 9F-F {name} setting must be 0–20 pt in half-point steps.",
            code=f"{name}_invalid", stage="fitting",
        )
    return int(numeric) if numeric.is_integer() else numeric


def _canonical_fit_settings(settings: dict[str, Any] | None) -> dict[str, Any]:
    """Canonicalise normal Build/Fit controls without changing fitter semantics."""
    source = settings if isinstance(settings, dict) else {}
    spacing_mode = _clean(source.get("spacing_mode") or "paragraph_spacing").lower()
    if spacing_mode not in {"source_template", "paragraph_spacing", "blank_line"}:
        raise Phase9FFExecutionError(
            "The selected spacing mode is unsupported.",
            code="spacing_mode_invalid",
            stage="fitting",
        )
    density = _clean(source.get("page_density_mode") or "balanced").lower()
    if density not in {"none", "balanced", "maximize"}:
        raise Phase9FFExecutionError(
            "The selected page density mode is unsupported.",
            code="page_density_mode_invalid",
            stage="fitting",
        )
    project_header_layout = _clean(
        source.get("project_header_layout") or "auto"
    ).lower()
    if project_header_layout not in {"auto", "stacked", "inline"}:
        raise Phase9FFExecutionError(
            "The selected project header layout is unsupported.",
            code="project_header_layout_invalid",
            stage="fitting",
        )
    project_metadata_style = _clean(
        source.get("project_metadata_style") or "pipes"
    ).lower()
    if project_metadata_style not in {"pipes", "parentheses"}:
        raise Phase9FFExecutionError(
            "The selected project metadata style is unsupported.",
            code="project_metadata_style_invalid",
            stage="fitting",
        )
    result = {
        "policy_version": PHASE9F_F_FIT_SETTINGS_POLICY_VERSION,
        "fitting_search_algorithm_version": (
            PHASE6C_SEARCH_ALGORITHM_VERSION
        ),
        "use_compact_before_delete": bool(source.get("use_compact_before_delete", True)),
        "allow_bullet_fusion": bool(source.get("allow_bullet_fusion", True)),
        "prefer_balanced_bullets": bool(source.get("prefer_balanced_bullets", False)),
        "allow_skills_compaction": bool(source.get("allow_skills_compaction", False)),
        "minimum_total_skills": _integer_setting(
            source.get("minimum_total_skills", DEFAULT_MINIMUM_TOTAL_SKILLS),
            name="minimum_total_skills",
            minimum=0,
            maximum=100,
        ),
        "page_density_mode": density,
        "allow_margin_compaction": bool(source.get("allow_margin_compaction", False)),
        "project_header_layout": project_header_layout,
        "project_metadata_style": project_metadata_style,
        "spacing_mode": spacing_mode,
        "add_spacing_before_first_project": bool(
            source.get("add_spacing_before_first_project", False)
        ),
        "project_spacing_pt": _half_point_setting(
            source.get("project_spacing_pt", 10),
            name="project_spacing_pt",
        ),
        "after_projects_spacing_pt": _half_point_setting(
            source.get("after_projects_spacing_pt", 10),
            name="after_projects_spacing_pt",
        ),
        "blank_lines_between_projects": _integer_setting(
            source.get("blank_lines_between_projects", 1),
            name="blank_lines_between_projects",
            minimum=0,
            maximum=3,
        ),
        "blank_lines_after_projects": _integer_setting(
            source.get("blank_lines_after_projects", 1),
            name="blank_lines_after_projects",
            minimum=0,
            maximum=3,
        ),
    }
    # Opt-in only. Old fitting settings retain their exact fingerprints.
    if "adaptive_skills_mode" in source:
        try:
            adaptive_mode, adaptive_keys = normalise_adaptive_fit_settings(
                source.get("adaptive_skills_mode"),
                source.get("adaptive_skill_keys", []),
            )
        except ValueError as exc:
            raise Phase9FFExecutionError(
                str(exc), code="adaptive_skills_invalid", stage="fitting"
            ) from exc
        result["adaptive_skills_mode"] = adaptive_mode
        result["adaptive_skill_keys"] = adaptive_keys
    # Opt-in: retain legacy fit fingerprints when no Projects choice exists.
    if "adaptive_projects_mode" in source:
        try:
            adaptive_mode, adaptive_keys = normalise_adaptive_project_settings(
                source.get("adaptive_projects_mode"),
                source.get("adaptive_project_keys", []),
            )
        except ValueError as exc:
            raise Phase9FFExecutionError(
                str(exc), code="adaptive_projects_invalid", stage="fitting"
            ) from exc
        result["adaptive_projects_mode"] = adaptive_mode
        result["adaptive_project_keys"] = adaptive_keys
    from tailoring.b228h_settings import joint_budget

    joint_effort = source.get("joint_optimization_effort", "fast")
    screening = source.get("joint_screening_mode", "shortlist")
    if screening not in ("shortlist", "complete"):
        raise Phase9FFExecutionError("Unsupported joint evidence screening mode.",
                                      code="joint_screening_mode_invalid", stage="fitting")
    complete = (screening == "complete" or joint_effort in ("extended", "custom")
                or result.get("adaptive_skills_mode") == "full_pool_optimized")
    custom_limit = source.get("joint_custom_render_limit")
    try:
        initial, maximum, elapsed = joint_budget(joint_effort, complete=complete, custom_limit=custom_limit)
    except ValueError as exc:
        raise Phase9FFExecutionError(
            str(exc), code="joint_optimization_effort_invalid", stage="fitting"
        ) from exc
    if joint_effort != "fast":
        from tailoring.b228_live_joint import VERSION as joint_live_version

        if complete:
            from tailoring.b228h_candidate_search import VERSION as joint_campaign_version

            result.update(joint_screening_mode="complete", joint_initial_render_limit=initial,
                          joint_max_render_limit=maximum, joint_elapsed_limit_seconds=elapsed)
            if joint_effort == "custom":
                result["joint_custom_render_limit"] = custom_limit
        else:
            from tailoring.joint_gap_campaign_b228d5 import VERSION as joint_campaign_version

        result["joint_optimization_effort"] = joint_effort
        result["joint_optimization_policy"] = joint_live_version + "+" + joint_campaign_version
    if joint_effort == "fast" and source.get("review_joint_skill_bullet_refinement") is True:
        from tailoring.portfolio_quality_v312b14 import JOINT_REFINEMENT_VERSION
        result["review_joint_skill_bullet_refinement"] = JOINT_REFINEMENT_VERSION
    return result


def build_phase9f_normal_fit_input_fingerprint(
    *,
    lifecycle: dict[str, Any],
    projects: dict[str, Any],
    skills: dict[str, Any],
    canonical_fit_settings: dict[str, Any],
    source_artifact: dict[str, Any],
    section_scope_fingerprint: str,
    fitting_search_algorithm_version: str = (
        PHASE6C_SEARCH_ALGORITHM_VERSION
    ),
    render_policy_version: str = (
        PHASE9F_F_NORMAL_FIT_RENDER_POLICY_VERSION
    ),
) -> str:
    """Build the pre-run normal-fit identity, including render and search policy."""
    from tailoring.final_uniqueness_b249d import VERSION as uniqueness_version
    from tailoring.phase9f_lead_intro_v310 import VERSION as lead_version
    from tailoring.phase9f_prefit_dedupe_v39 import VERSION as dedupe_version

    from tailoring.technology_display import VERSION as technology_display_version
    from tailoring.quality_cache_inspector_b2550f import fit_policy_identity

    return fingerprint_value(
        {
            "achievement_uniqueness": [uniqueness_version, dedupe_version, lead_version],
            "quality_policy_identity": fit_policy_identity(),
            "technology_display_policy": technology_display_version,
            "lifecycle_version": PHASE9F_F_NORMAL_LIFECYCLE_VERSION,
            "generation_input_fingerprint": lifecycle.get(
                "generation_input_fingerprint"
            ),
            "projects_fingerprint": fingerprint_value(projects),
            "skills_fingerprint": fingerprint_value(skills),
            "fit_settings": canonical_fit_settings,
            "fitting_search_algorithm_version": (
                fitting_search_algorithm_version
            ),
            "render_policy_version": render_policy_version,
            "source_artifact": source_artifact,
            "section_scope_fingerprint": section_scope_fingerprint,
        }
    )


def build_phase9f_private_fit_input_payload(
    *,
    fit_snapshot: dict[str, Any],
    projects: dict[str, Any],
    skills: dict[str, Any],
    source_artifact: dict[str, Any],
    section_scope_fingerprint: str,
) -> dict[str, Any]:
    """Build the versioned pre-run payload for a new private F fit stage."""
    return {
        "fit_snapshot": deepcopy(fit_snapshot),
        "fitting_search_algorithm_version": (
            PHASE6C_SEARCH_ALGORITHM_VERSION
        ),
        "render_policy_version": PHASE9F_F_NORMAL_FIT_RENDER_POLICY_VERSION,
        "projects_fingerprint": fingerprint_value(projects),
        "skills_fingerprint": fingerprint_value(skills),
        "source_artifact": deepcopy(source_artifact),
        "section_scope_fingerprint": section_scope_fingerprint,
    }


def _generation_settings_snapshot(execution: dict[str, Any]) -> dict[str, Any] | None:
    state = (execution.get("stage_outputs") or {}).get("generation_settings") or {}
    if (
        state.get("status") == "frozen"
        and isinstance(state.get("settings"), dict)
        and _clean(state.get("settings_fingerprint"))
        and _clean(state.get("model"))
    ):
        return deepcopy(state)
    return None


def _freeze_or_reuse_generation_settings(
    *,
    execution: dict[str, Any],
    generation_settings: dict[str, Any] | None,
    selected_model: str | None,
    actor_label: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Persist the normal generation controls immediately before paid work."""
    existing = _generation_settings_snapshot(execution)
    if existing is not None:
        return execution, existing
    model = _clean(selected_model) or _clean(get_active_model("analysis"))
    if not model:
        raise Phase9FFExecutionError(
            "A Projects/Skills generation model must be selected before paid work.",
            code="generation_model_missing",
            stage="generation_settings",
        )
    settings = _canonical_generation_settings(generation_settings)
    snapshot = {
        "status": "frozen",
        "policy_version": PHASE9F_F_GENERATION_SETTINGS_POLICY_VERSION,
        "settings": settings,
        "settings_fingerprint": fingerprint_value(settings),
        "model": model,
        "model_policy_version": PHASE9F_F_MODEL_BINDING_POLICY_VERSION,
        "binding_boundary": "first_explicit_projects_skills_action",
        "frozen_reason": "first_paid_generation_request",
    }
    outputs = deepcopy(execution.get("stage_outputs") or {})
    outputs["generation_settings"] = snapshot
    updated = _update_execution(
        execution_id=execution["execution_id"],
        status="running",
        current_stage="generation_settings",
        stage_outputs=outputs,
        event_type="generation_settings_frozen",
        actor_label=actor_label,
        details={
            "settings_fingerprint": snapshot["settings_fingerprint"],
            "model": model,
            "bullet_allocation_mode": settings["bullet_allocation_mode"],
            "max_projects": settings["max_projects"],
            "max_bullets": settings["max_bullets"],
        },
    )
    return updated, snapshot


def _mark_stage_requested(
    *,
    execution: dict[str, Any],
    stage: str,
    input_fingerprint: str,
    actor_label: str,
    settings_snapshot: dict[str, Any],
) -> dict[str, Any]:
    outputs = deepcopy(execution.get("stage_outputs") or {})
    outputs[stage] = {
        **(outputs.get(stage) or {}),
        "status": "requested",
        "input_fingerprint": input_fingerprint,
        "attempt_number": int(execution["attempt_count"]),
        "generation_settings_fingerprint": settings_snapshot["settings_fingerprint"],
        "generation_settings": deepcopy(settings_snapshot["settings"]),
        "model": settings_snapshot["model"],
        "model_policy_version": settings_snapshot["model_policy_version"],
    }
    return _update_execution(
        execution_id=execution["execution_id"],
        status="running",
        current_stage=stage,
        stage_outputs=outputs,
        event_type="model_stage_requested",
        actor_label=actor_label,
        details={
            "stage": stage,
            "input_fingerprint": input_fingerprint,
            "generation_settings_fingerprint": settings_snapshot["settings_fingerprint"],
            "model": settings_snapshot["model"],
        },
    )


def _persist_stage_result(
    *,
    execution: dict[str, Any],
    stage: str,
    input_fingerprint: str,
    result: dict[str, Any],
    usage: dict[str, Any],
    actor_label: str,
) -> dict[str, Any]:
    outputs = deepcopy(execution.get("stage_outputs") or {})
    prior = deepcopy(outputs.get(stage) or {})
    outputs[stage] = {
        **{
            key: prior[key]
            for key in (
                "generation_settings_fingerprint",
                "generation_settings",
                "model",
                "model_policy_version",
            )
            if key in prior
        },
        "status": "completed",
        "input_fingerprint": input_fingerprint,
        "result": deepcopy(result),
        "result_fingerprint": fingerprint_value(result),
        "usage": deepcopy(usage),
        "attempt_number": int(execution["attempt_count"]),
    }
    return _update_execution(
        execution_id=execution["execution_id"],
        status="running",
        current_stage=stage,
        stage_outputs=outputs,
        event_type="model_stage_completed",
        actor_label=actor_label,
        details={
            "stage": stage,
            "input_fingerprint": input_fingerprint,
            "result_fingerprint": outputs[stage]["result_fingerprint"],
            "usage": usage,
        },
    )


def _persist_stage_result_with_retry(**kwargs: Any) -> dict[str, Any]:
    try:
        return _persist_stage_result(**kwargs)
    except Exception as first_error:
        try:
            return _persist_stage_result(**kwargs)
        except Exception as second_error:
            raise Phase9FFExecutionError(
                "The successful model response could not be made durable. "
                "It will not be automatically repeated.",
                code="model_response_unrecoverable",
                stage=str(kwargs.get("stage") or "unknown"),
            ) from second_error


def _completed_stage(execution: dict[str, Any], stage: str) -> dict[str, Any] | None:
    state = (execution.get("stage_outputs") or {}).get(stage) or {}
    if state.get("status") == "completed" and isinstance(state.get("result"), dict):
        return deepcopy(state)
    return None


def _materialise_exact_source_docx(
    artifact: dict[str, Any],
) -> tuple[str, tempfile.TemporaryDirectory[str]]:
    """Write only freshly hash-validated immutable bytes for deterministic fit."""
    temporary = tempfile.TemporaryDirectory(prefix="phase9f_f_source_")
    path = Path(temporary.name) / "source.docx"
    path.write_bytes(bytes(artifact["artifact_bytes"]))
    if (
        hashlib.sha256(path.read_bytes()).hexdigest() != artifact["sha256"]
        or path.stat().st_size != int(artifact["byte_size"])
    ):
        temporary.cleanup()
        raise Phase9FFExecutionError(
            "The exact immutable DOCX could not be materialized for fitting.",
            code="source_docx_materialization_invalid",
            stage="fitting",
        )
    return str(path), temporary


def _visible_resume_content_identity(
    *,
    prepared: dict[str, Any],
    projects: dict[str, Any],
    skills: dict[str, Any],
) -> dict[str, Any]:
    """Compare user-visible final résumé content, not generation/debug JSON."""
    baseline_profile = deepcopy(
        (prepared.get("baseline_report") or {}).get("resume_profile") or {}
    )
    if not baseline_profile:
        raise Phase9FFExecutionError(
            "The exact immutable résumé profile is unavailable for content comparison.",
            code="baseline_profile_missing",
            stage="materialise_draft",
        )
    source_sections = materialise_phase9e_starting_sections(prepared["decision"])
    source_profile = build_final_resume_profile(
        baseline_profile,
        {
            "projects": source_sections["projects"],
            "skills": source_sections["skills"],
        },
    )
    changed_profile = build_final_resume_profile(
        baseline_profile,
        {"projects": projects, "skills": skills},
    )
    source_fingerprint = fingerprint_value(source_profile)
    content_fingerprint = fingerprint_value(changed_profile)
    return {
        "policy_version": PHASE9F_F_CONTENT_CHANGE_POLICY_VERSION,
        "base_content_fingerprint": source_fingerprint,
        "content_fingerprint": content_fingerprint,
        "content_changed": content_fingerprint != source_fingerprint,
    }


def _materialise_changed_draft(
    *,
    execution: dict[str, Any],
    prepared: dict[str, Any],
    projects: dict[str, Any],
    skills: dict[str, Any],
    fit_result: dict[str, Any],
    content_identity: dict[str, Any],
) -> dict[str, Any]:
    application_id = int(execution["application_id"])
    generation_id = execution["execution_id"]
    base_fingerprint = _clean(content_identity.get("base_content_fingerprint"))
    content_fingerprint = _clean(content_identity.get("content_fingerprint"))
    if not content_identity.get("content_changed"):
        raise Phase9FFExecutionError(
            "The completed tailored sections do not visibly differ from the frozen source.",
            code="no_semantic_content_change",
            stage="materialise_draft",
        )
    stage_outputs = execution.get("stage_outputs") or {}
    generation_snapshot = _generation_settings_snapshot(execution)
    fit_stage = _completed_stage(execution, "fitting") or {}
    fit_snapshot = fit_stage.get("fit_settings") or {}
    if generation_snapshot is None or not isinstance(fit_snapshot, dict):
        raise Phase9FFExecutionError(
            "The completed Phase 9F-F draft is missing its frozen stage settings.",
            code="draft_stage_settings_missing",
            stage="materialise_draft",
        )
    settings = {
        "phase9f_f_execution_id": execution["execution_id"],
        "phase9f_f_execution_fingerprint": execution["execution_fingerprint"],
        "phase9f_d_confirmation_fingerprint": execution["confirmation_fingerprint"],
        "phase9e_binding": {
            "decision_fingerprint": execution["phase9e_decision_fingerprint"],
        },
        "phase9e_base_content_fingerprint": base_fingerprint,
        "phase9f_f_evidence_snapshot_fingerprint": execution[
            "evidence_snapshot_fingerprint"
        ],
        "phase9f_f_section_scope_fingerprint": execution["section_scope_fingerprint"],
        "phase9f_f_content_change_policy_version": content_identity["policy_version"],
        "generation_settings": deepcopy(generation_snapshot["settings"]),
        "generation_settings_fingerprint": generation_snapshot["settings_fingerprint"],
        "generation_model": generation_snapshot["model"],
        "fit_settings": deepcopy(fit_snapshot.get("settings") or {}),
        "fit_settings_fingerprint": _clean(fit_snapshot.get("settings_fingerprint")),
        "fit_input_fingerprint": _clean(fit_stage.get("input_fingerprint")),
        "bullet_allocation_mode": generation_snapshot["settings"]["bullet_allocation_mode"],
        "max_projects": generation_snapshot["settings"]["max_projects"],
        "max_bullets": generation_snapshot["settings"]["max_bullets"],
        "stage_outputs_fingerprint": fingerprint_value(stage_outputs),
    }
    cached = find_cached_tailoring_generation(
        application_id=application_id,
        input_fingerprint=execution["execution_fingerprint"],
        generation_kind="phase9f_f_tailoring",
    )
    if cached is not None:
        cached_settings = cached.get("generation_settings") or {}
        if (
            _clean(cached.get("generation_id")) != generation_id
            or _clean(cached_settings.get("phase9f_f_execution_fingerprint"))
            != execution["execution_fingerprint"]
            or cached.get("content_changed") is not True
        ):
            raise Phase9FFExecutionError(
                "A cached tailored draft conflicts with the exact Phase 9F-F execution.",
                code="draft_identity_conflict",
                stage="materialise_draft",
            )
        return cached
    save_application_tailoring_generation(
        application_id=application_id,
        generation_id=generation_id,
        candidate_pool=(projects.get("candidate_project_ranking") if isinstance(projects, dict) else None),
        project_inputs={
            "phase9f_f_execution_fingerprint": execution["execution_fingerprint"],
            "stage_outputs_fingerprint": fingerprint_value(stage_outputs),
        },
        projects=projects,
        skills=skills,
        fit_result=fit_result,
        generation_settings=settings,
        docx_path=fit_result.get("docx_path"),
        pdf_path=fit_result.get("pdf_path"),
    )
    record_generation_metadata(
        application_id=application_id,
        generation_id=generation_id,
        input_fingerprint=execution["execution_fingerprint"],
        generation_kind="phase9f_f_tailoring",
        base_content_fingerprint=base_fingerprint,
        content_fingerprint=content_fingerprint,
        content_changed=True,
        phase9e_decision_fingerprint=execution["phase9e_decision_fingerprint"],
    )
    generation = get_tailoring_generation(application_id, generation_id)
    if generation is None:
        raise Phase9FFExecutionError(
            "The complete Phase 9F-F draft could not be reloaded.",
            code="draft_persistence_failed",
            stage="materialise_draft",
        )
    return generation


def _mark_failure(
    execution: dict[str, Any], error: Exception, actor_label: str) -> dict[str, Any]:
    return _update_execution(
        execution_id=execution["execution_id"],
        status="failed",
        current_stage=str(getattr(error, "stage", execution.get("current_stage") or "unknown")),
        last_error=error,
        event_type="tailoring_execution_failed",
        actor_label=actor_label,
        details={"error_code": str(getattr(error, "code", "unexpected_error"))},
    )


def _prepare_frozen_phase8_context(
    execution: dict[str, Any],
) -> dict[str, Any]:
    """Revalidate D/Phase 9E/JD facts without rereading mutable evidence."""
    (
        confirmation,
        decision,
        exact_jd,
        _application,
        application_report,
    ) = _load_execution_inputs(int(execution["application_id"]))
    from analysis_stability.stable_evidence_scoring import SCORING_VERSION
    from tailoring.phase9f_scoring_policy_registry_v312b2190 import needs_exact_recheck
    if needs_exact_recheck(decision, SCORING_VERSION) and decision.get('current_scope_status') != 'current':
        raise Phase9FFExecutionError('Scoring policy changed; recheck and accept the current policy first.', code='scoring_policy_transition_required')
    scope_validator = validate_minor_full_execution_scope
    if decision.get("scoring_policy_transition"):
        from tailoring.phase9f_policy_adoption_v312b215c2 import validate_execution_scope
        scope_validator = validate_execution_scope
    scope = scope_validator(
        application_id=int(execution["application_id"]),
        confirmation=confirmation,
        decision=decision,
        exact_jd=exact_jd,
    )
    identity = execution.get("semantic_identity") or {}
    expected = {
        "confirmation_fingerprint": scope["confirmation_fingerprint"],
        "phase9e_decision_fingerprint": scope["phase9e_decision_fingerprint"],
        "starting_snapshot_fingerprint": scope["starting_snapshot_fingerprint"],
        "source": scope["source"],
        "exact_jd": scope["exact_jd"],
        "frozen_content": scope["frozen_content"],
    }
    actual = {
        "confirmation_fingerprint": _clean(execution.get("confirmation_fingerprint")),
        "phase9e_decision_fingerprint": _clean(
            execution.get("phase9e_decision_fingerprint")
        ),
        "starting_snapshot_fingerprint": _clean(
            execution.get("starting_snapshot_fingerprint")
        ),
        "source": identity.get("source"),
        "exact_jd": identity.get("exact_jd"),
        "frozen_content": identity.get("frozen_content"),
    }
    if actual != expected:
        raise Phase9FFExecutionError(
            "The current Phase 9F-D scope no longer matches the frozen Phase 9F-F execution.",
            code="phase8_execution_scope_mismatch",
            stage="phase8",
        )
    return {
        "decision": decision,
        "confirmation": confirmation,
        "scope": scope,
        "baseline_report": build_effective_tailoring_report(
            application_report,
            decision,
        ),
    }


def _phase8_validity_issues(
    *,
    verification: dict[str, Any],
    expected: dict[str, Any],
    execution: dict[str, Any],
    require_approved: bool = True,
) -> list[str]:
    """Validate Phase 8, optionally before the final approval transition."""
    issues: list[str] = []
    if _clean(verification.get("phase8_version")) != PHASE8_VERIFICATION_VERSION:
        issues.append("phase8_version_mismatch")
    if _clean(verification.get("verification_fingerprint")) != _clean(
        expected.get("verification_fingerprint")
    ):
        issues.append("verification_fingerprint_mismatch")
    if int(verification.get("application_id") or 0) != int(execution["application_id"]):
        issues.append("verification_application_mismatch")
    if _clean(verification.get("generation_id")) != _clean(execution.get("generation_id")):
        issues.append("verification_generation_mismatch")
    if (
        require_approved
        and _clean(verification.get("generation_status")).lower()
        != "approved"
    ):
        issues.append("verification_generation_not_approved")
    if verification.get("comparison_valid") is not True:
        issues.append("verification_canonical_scope_invalid")
    if verification.get("fit_one_page") is not True or int(
        verification.get("page_count") or 0
    ) != 1:
        issues.append("verification_fit_invalid")
    if verification.get("approval_ready") is not True:
        issues.append("verification_approval_readiness_failed")
    if require_approved and verification.get("blueprint_ready") is not True:
        issues.append("verification_readiness_failed")
    if _clean(verification.get("verdict")) not in {"improved", "maintained"}:
        issues.append("verification_verdict_invalid")

    expected_before = expected.get("before_stable_analysis") or {}
    actual_before = verification.get("before_stable_analysis") or {}
    for field in (
        "input_fingerprint",
        "scoring_version",
        "capability_taxonomy_version",
    ):
        if _clean(actual_before.get(field)) != _clean(expected_before.get(field)):
            issues.append(f"verification_baseline_{field}_mismatch")
    expected_ids = sorted(
        _clean(row.get("requirement_id"))
        for row in expected_before.get("canonical_requirements", []) or []
        if isinstance(row, dict) and _clean(row.get("requirement_id"))
    )
    actual_ids = sorted(
        _clean(row.get("requirement_id"))
        for row in actual_before.get("canonical_requirements", []) or []
        if isinstance(row, dict) and _clean(row.get("requirement_id"))
    )
    if actual_ids != expected_ids:
        issues.append("verification_baseline_requirement_scope_mismatch")
    return issues


def _requested_stage_without_result(execution: dict[str, Any]) -> str:
    """Return a durable paid stage whose response may have been lost."""
    if _clean(execution.get("status")) not in {"running", "failed"}:
        return ""
    current_stage = _clean(execution.get("current_stage"))
    if current_stage not in {"projects", "skills"}:
        return ""
    stage = (execution.get("stage_outputs") or {}).get(current_stage) or {}
    if stage.get("status") == "requested" and not isinstance(stage.get("result"), dict):
        return current_stage
    return ""


def _begin_retry_attempt(
    *, execution: dict[str, Any], actor_label: str, acknowledged: bool
) -> dict[str, Any]:
    """Append one durable retry attempt before any resumed stage work."""
    uncertain_stage = _requested_stage_without_result(execution)
    if execution.get("status") != "failed" and not uncertain_stage:
        return execution
    connection = _connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        from database.phase9f_session_revision import execution_table
        table = execution_table(connection, execution['execution_id'])
        row = connection.execute(
            f"SELECT * FROM {table} WHERE execution_id=?",
            (execution["execution_id"],),
        ).fetchone()
        if row is None:
            raise Phase9FFExecutionError(
                "The Phase 9F-F execution disappeared before retry.",
                code="execution_missing",
            )
        current = _row_to_execution(row)
        attempt = int(current["attempt_count"]) + 1
        now = _now()
        connection.execute(
            f"""
            UPDATE {table}
            SET status='preparing', current_stage='source_preparation',
                attempt_count=?, last_error_code=NULL, last_error_message=NULL,
                updated_at=?
            WHERE execution_id=?
            """,
            (attempt, now, current["execution_id"]),
        )
        _insert_event(
            connection,
            execution_id=current["execution_id"],
            application_id=current["application_id"],
            attempt_number=attempt,
            event_type="tailoring_execution_retry_started",
            status="preparing",
            current_stage="source_preparation",
            actor_label=actor_label,
            details={
                "prior_error_code": current["last_error_code"],
                "prior_uncertain_stage": uncertain_stage,
                "uncertain_model_retry_acknowledged": bool(acknowledged),
            },
            created_at=now,
        )
        connection.commit()
        updated = connection.execute(
            f"SELECT * FROM {table} WHERE execution_id=?",
            (current["execution_id"],),
        ).fetchone()
        return _row_to_execution(updated)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _legacy_private_stage_execution(execution: dict[str, Any]) -> bool:
    """Return whether an old F row owns private paid-stage state.

    Those rows remain historical/fail-closed.  New lifecycle work must never
    silently reinterpret private model or fitter output as a normal draft.
    """
    outputs = execution.get("stage_outputs") or {}
    if not isinstance(outputs, dict):
        return True
    if any(
        key in outputs
        for key in (
            "generation_settings",
            "projects",
            "skills",
            "fitting",
            "fitting_attempts",
        )
    ):
        return True
    if outputs.get("normal_lifecycle_adapter_version") == (
        PHASE9F_F_NORMAL_LIFECYCLE_VERSION
    ):
        return False
    return bool(
        _clean(execution.get("generation_id"))
    )


def is_phase9f_normal_lifecycle_execution(
    execution: dict[str, Any] | None,
) -> bool:
    """Identify an F context that delegates outputs to normal generations."""
    return bool(
        isinstance(execution, dict)
        and not _legacy_private_stage_execution(execution)
        and not _clean(execution.get("generation_id"))
        and _clean(execution.get("confirmed_intensity")).lower()
        in VALID_INTENSITIES
    )


def _normal_generation_provenance(
    *,
    execution: dict[str, Any],
    prepared: dict[str, Any],
) -> dict[str, Any]:
    """Return immutable F facts copied into each normal generation."""
    identity = execution.get("semantic_identity") or {}
    return {
        "lifecycle_version": PHASE9F_F_NORMAL_LIFECYCLE_VERSION,
        "execution_id": _clean(execution.get("execution_id")),
        "execution_fingerprint": _clean(execution.get("execution_fingerprint")),
        "confirmation_id": _clean(execution.get("confirmation_id")),
        "confirmation_fingerprint": _clean(execution.get("confirmation_fingerprint")),
        "phase9e_decision_id": _clean(execution.get("phase9e_decision_id")),
        "phase9e_decision_fingerprint": _clean(
            execution.get("phase9e_decision_fingerprint")
        ),
        "starting_snapshot_fingerprint": _clean(
            execution.get("starting_snapshot_fingerprint")
        ),
        "exact_jd_identity_fingerprint": _clean(
            execution.get("exact_jd_identity_fingerprint")
        ),
        "evidence_snapshot_fingerprint": _clean(
            execution.get("evidence_snapshot_fingerprint")
        ),
        "section_scope_fingerprint": _clean(
            execution.get("section_scope_fingerprint")
        ),
        "source_artifact": {
            key: deepcopy((execution.get("source_artifact") or {}).get(key))
            for key in ("policy_version", "artifact_type", "sha256", "byte_size")
        },
        "confirmed_intensity": _clean(execution.get("confirmed_intensity")),
        "enabled_sections": list(
            (execution.get("section_scope") or {}).get("enabled_sections") or []
        ),
        "source": deepcopy(identity.get("source") or {}),
        "exact_jd": deepcopy(identity.get("exact_jd") or {}),
        "frozen_content": deepcopy(identity.get("frozen_content") or {}),
        "model_policy": deepcopy(prepared.get("model_policy") or {}),
    }


def _normal_generation_identity_settings(
    *,
    execution: dict[str, Any],
    prepared: dict[str, Any],
    settings: dict[str, Any],
    model: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build the immutable normal-generation inputs for one explicit action."""
    source_sections = materialise_phase9e_starting_sections(prepared["decision"])
    base_content_fingerprint = fingerprint_value(
        {
            "projects": source_sections["projects"],
            "skills": source_sections["skills"],
        }
    )
    phase9e_binding = {
        "decision_id": _clean(execution.get("phase9e_decision_id")),
        "decision_fingerprint": _clean(
            execution.get("phase9e_decision_fingerprint")
        ),
        "starting_snapshot_fingerprint": _clean(
            execution.get("starting_snapshot_fingerprint")
        ),
    }
    provenance = _normal_generation_provenance(
        execution=execution,
        prepared=prepared,
    )
    fingerprint_settings = {
        "bullet_source_policy_version": COMBINED_BULLET_POLICY_VERSION,
        "max_projects": settings["max_projects"],
        "max_bullets": settings["max_bullets"],
        "bullet_allocation_mode": settings["bullet_allocation_mode"],
        "phase9e_binding": deepcopy(phase9e_binding),
        "phase9e_base_content_fingerprint": base_content_fingerprint,
        "phase9f_f_provenance": provenance,
        "generation_model": model,
    }
    return fingerprint_settings, {
        "phase9e_binding": phase9e_binding,
        "phase9e_base_content_fingerprint": base_content_fingerprint,
        "provenance": provenance,
    }


def _normal_lifecycle_state(generation: dict[str, Any]) -> dict[str, Any]:
    settings = generation.get("generation_settings") or {}
    if not isinstance(settings, dict):
        return {}
    state = settings.get("phase9f_f_normal_lifecycle") or {}
    return deepcopy(state) if isinstance(state, dict) else {}


def _normal_generation_is_complete(generation: dict[str, Any]) -> bool:
    state = _normal_lifecycle_state(generation)
    return bool(
        state.get("lifecycle_version") == PHASE9F_F_NORMAL_LIFECYCLE_VERSION
        and state.get("generation_status") == "completed"
    )


def _normal_generation_is_approvable(generation: dict[str, Any]) -> bool:
    state = _normal_lifecycle_state(generation)
    fit = state.get("fit") or {}
    return bool(
        _normal_generation_is_complete(generation)
        and isinstance(fit, dict)
        and fit.get("status") == "completed"
        and bool((generation.get("fit_result") or {}).get("fit_one_page"))
    )


NORMAL_CONTEXT_FIELDS = (
    "execution_fingerprint", "confirmation_fingerprint", "phase9e_decision_fingerprint",
    "exact_jd_identity_fingerprint", "evidence_snapshot_fingerprint", "section_scope_fingerprint",
)


def normal_generation_context_report(*, execution, generation):
    provenance = _normal_lifecycle_state(generation or {}).get("provenance") or {}
    execution = execution or {}
    fields = [{"field": key, "current": execution.get(key), "generation": provenance.get(key),
               "matches": bool(execution.get(key)) and execution.get(key) == provenance.get(key)}
              for key in NORMAL_CONTEXT_FIELDS]
    return {"compatible": all(row["matches"] for row in fields), "fields": fields}


def _normal_generation_matches_context(*, execution, generation):
    return normal_generation_context_report(execution=execution, generation=generation)["compatible"]


def normal_fit_preflight(*, execution, generation):
    report = normal_generation_context_report(execution=execution, generation=generation)
    reasons = [row["field"] for row in report["fields"] if not row["matches"]]
    if not generation:
        reasons.append("No selected generation")
    elif not _normal_generation_is_complete(generation):
        reasons.append("Projects and Skills generation incomplete")
    elif not generation.get("projects") or not generation.get("skills"):
        reasons.append("Projects or Skills output missing")
    return {**report, "ready": not reasons, "reasons": reasons}


def require_current_normal_execution(execution):
    """Reject publication from an execution superseded while native work ran."""
    current = get_phase9f_tailoring_execution(int(execution["application_id"]))
    if not current or current.get("execution_fingerprint") != execution.get("execution_fingerprint"):
        raise Phase9FFExecutionError(
            "The confirmed execution changed while fitting. The historical draft remains preserved; load the current context.",
            code="normal_fit_execution_changed", stage="normal_fit",
        )


def read_normal_generation_for_inspection(application_id, generation_id):
    from database import tailoring_generation_control as control
    con = _connect_read_only()
    if con is None:
        return None
    try:
        rows = con.execute(control._JOIN_SQL + " WHERE versions.application_id=? AND versions.generation_id=?",
                           (int(application_id), str(generation_id))).fetchall()
        return control._generation_from_row(rows[0]) if len(rows) == 1 else None
    finally:
        con.close()


def _find_normal_generation(
    *,
    application_id: int,
    execution: dict[str, Any],
    input_fingerprint: str,
) -> dict[str, Any] | None:
    """Find a normal F generation, including an incomplete recoverable one."""
    cached = find_cached_tailoring_generation(
        application_id=int(application_id),
        input_fingerprint=str(input_fingerprint),
        generation_kind=PHASE9F_F_NORMAL_GENERATION_KIND,
    )
    if (
        cached is not None
        and _normal_generation_matches_context(
            execution=execution,
            generation=cached,
        )
    ):
        return cached
    # The normal cache deliberately excludes incomplete rows.  Scan the
    # ordinary version history only to recover the same durable partial paid
    # attempt, never to surface it as a complete cache hit.
    for generation in list_tailoring_generations(int(application_id)):
        state = _normal_lifecycle_state(generation)
        if (
            state.get("lifecycle_version") == PHASE9F_F_NORMAL_LIFECYCLE_VERSION
            and state.get("generation_input_fingerprint") == input_fingerprint
            and _normal_generation_matches_context(
                execution=execution,
                generation=generation,
            )
        ):
            return generation
    return None


def _record_normal_generation_event(
    *,
    execution: dict[str, Any],
    event_type: str,
    actor_label: str,
    details: dict[str, Any],
) -> None:
    """Append F audit evidence without turning the F row into a stage store."""
    connection = _connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        _insert_event(
            connection,
            execution_id=str(execution["execution_id"]),
            application_id=int(execution["application_id"]),
            attempt_number=1,
            event_type=event_type,
            status=str(execution.get("status") or "preparing"),
            current_stage="normal_application_generation",
            actor_label=actor_label,
            details=details,
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _save_normal_generation(
    *,
    application_id: int,
    generation_id: str,
    settings: dict[str, Any],
    generation_input_fingerprint: str,
    candidate_pool: Any = None,
    project_inputs: Any = None,
    fit_estimate: Any = None,
    projects: Any = None,
    skills: Any = None,
    fit_result: Any = None,
    base_content_fingerprint: str = "",
    content_fingerprint: str = "",
    content_changed: bool | None = None,
) -> dict[str, Any]:
    """Persist normal generation state; results never live in the F row."""
    save_application_tailoring_generation(
        application_id=int(application_id),
        generation_id=str(generation_id),
        candidate_pool=candidate_pool,
        project_inputs=project_inputs,
        fit_estimate=fit_estimate,
        projects=projects,
        skills=skills,
        fit_result=fit_result,
        generation_settings=settings,
        docx_path=(fit_result or {}).get("docx_path") if isinstance(fit_result, dict) else None,
        pdf_path=(fit_result or {}).get("pdf_path") if isinstance(fit_result, dict) else None,
    )
    record_generation_metadata(
        application_id=int(application_id),
        generation_id=str(generation_id),
        input_fingerprint=generation_input_fingerprint,
        generation_kind=PHASE9F_F_NORMAL_GENERATION_KIND,
        base_content_fingerprint=base_content_fingerprint,
        content_fingerprint=content_fingerprint,
        content_changed=content_changed,
        phase9e_decision_fingerprint=str(
            (settings.get("phase9e_binding") or {}).get("decision_fingerprint")
            or ""
        ),
    )
    saved = get_tailoring_generation(int(application_id), str(generation_id))
    if saved is None:
        raise Phase9FFExecutionError(
            "The normal Application Session generation could not be reloaded.",
            code="normal_generation_persistence_failed",
            stage="normal_generation",
        )
    return saved


def _persist_normal_generation_with_retry(**kwargs: Any) -> dict[str, Any]:
    try:
        return _save_normal_generation(**kwargs)
    except Exception as first_error:
        try:
            return _save_normal_generation(**kwargs)
        except Exception as second_error:
            raise Phase9FFExecutionError(
                "The successful model response could not be made durable. "
                "It will not be automatically repeated.",
                code="model_response_unrecoverable",
                stage="normal_generation",
            ) from second_error


def _normal_generation_evidence_pool(
    *,
    execution: dict[str, Any],
) -> dict[str, Any]:
    """Resolve the exact frozen evidence rows supplied to normal generation.

    Full tailoring keeps Phase 9A as the addressability/diagnostic gate but
    lets the normal Projects/Skills ranking pipeline see the complete immutable
    F Evidence Library snapshot. Minor remains deliberately bounded to the
    positive-gain Phase 9A subset.
    """
    intensity = _clean(execution.get("confirmed_intensity")).lower()
    scope = execution.get("section_scope") or {}

    if intensity == "full":
        snapshot = execution.get("evidence_snapshot") or {}
        rows = snapshot.get("rows")
        if not isinstance(rows, list):
            raise Phase9FFExecutionError(
                "The frozen Phase 9F-F Evidence Library snapshot is unavailable.",
                code="normal_generation_evidence_snapshot_missing",
                stage="normal_generation",
            )
        if _clean(snapshot.get("snapshot_fingerprint")) != _clean(
            execution.get("evidence_snapshot_fingerprint")
        ):
            raise Phase9FFExecutionError(
                "The frozen Phase 9F-F Evidence Library snapshot identity is inconsistent.",
                code="normal_generation_evidence_snapshot_mismatch",
                stage="normal_generation",
            )
        mode = "complete_frozen_snapshot"
    elif intensity == "minor":
        rows = scope.get("selected_evidence")
        if not isinstance(rows, list):
            raise Phase9FFExecutionError(
                "The frozen Phase 9F-F selected evidence subset is unavailable.",
                code="normal_generation_selected_evidence_missing",
                stage="normal_generation",
            )
        mode = "phase9a_selected_evidence"
    else:
        raise Phase9FFExecutionError(
            "The Phase 9F-F normal generation intensity is unsupported.",
            code="normal_generation_intensity_invalid",
            stage="normal_generation",
        )

    if any(not isinstance(row, dict) for row in rows):
        raise Phase9FFExecutionError(
            "The frozen Phase 9F-F evidence pool contains an invalid row.",
            code="normal_generation_evidence_row_invalid",
            stage="normal_generation",
        )

    resolved_rows = deepcopy(rows)
    return {
        "policy_version": PHASE9F_F_NORMAL_EVIDENCE_POOL_POLICY_VERSION,
        "mode": mode,
        "row_ids": [int(row.get("id") or 0) for row in resolved_rows],
        "rows_fingerprint": fingerprint_value(resolved_rows),
        "rows": resolved_rows,
    }


def _stage_input_for_normal_generation(
    *,
    execution: dict[str, Any],
    generation_input_fingerprint: str,
    stage: str,
    payload: dict[str, Any],
) -> str:
    return fingerprint_value(
        {
            "execution_fingerprint": execution["execution_fingerprint"],
            "generation_input_fingerprint": generation_input_fingerprint,
            "stage": stage,
            "payload": payload,
        }
    )


def _prepare_normal_generation(
    *,
    application_id: int,
    actor_label: str,
    generation_settings: dict[str, Any] | None,
    generation_model: str | None,
    qualification_canary: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], str, dict[str, Any]]:
    prepared_result = prepare_or_reuse_phase9f_tailoring_execution(
        application_id=int(application_id), actor_label=actor_label
    )
    execution = prepared_result["execution"]
    outputs = deepcopy(execution.get("stage_outputs") or {})
    if outputs.get("normal_lifecycle_adapter_version") != (
        PHASE9F_F_NORMAL_LIFECYCLE_VERSION
    ) and not _legacy_private_stage_execution(execution):
        outputs["normal_lifecycle_adapter_version"] = (
            PHASE9F_F_NORMAL_LIFECYCLE_VERSION
        )
        execution = _update_execution(
            execution_id=execution["execution_id"],
            status=str(execution.get("status") or "preparing"),
            current_stage="normal_lifecycle_ready",
            stage_outputs=outputs,
            event_type="normal_lifecycle_context_adopted",
            actor_label=actor_label,
            details={
                "normal_lifecycle_version": PHASE9F_F_NORMAL_LIFECYCLE_VERSION,
            },
        )
    if not is_phase9f_normal_lifecycle_execution(execution):
        raise Phase9FFExecutionError(
            "This historical Phase 9F-F execution owns private paid-stage state "
            "and cannot be silently adopted into the normal multi-generation lifecycle.",
            code="legacy_private_execution_not_adoptable",
            stage="normal_generation",
        )
    if execution.get("status") == "blocked":
        raise Phase9FFExecutionError(
            "The frozen Phase 9F-F scope has no addressable Projects or Skills change.",
            code="no_addressable_changes",
            stage="normal_generation",
        )
    settings = _canonical_generation_settings(generation_settings)
    model = _clean(generation_model) or _clean(get_active_model("analysis"))
    if not model:
        raise Phase9FFExecutionError(
            "A Projects/Skills generation model must be selected before paid work.",
            code="generation_model_missing",
            stage="normal_generation",
        )
    fingerprint_settings, persisted_context = _normal_generation_identity_settings(
        execution=execution,
        prepared=prepared_result["prepared"],
        settings=settings,
        model=model,
    )
    scope = execution.get("section_scope") or {}
    evidence_pool = _normal_generation_evidence_pool(execution=execution)
    # A new selection policy must never reuse a prior Library-only generation
    # under the same JD, resume, model, and project settings. Preserve the
    # existing canonical frozen settings schema for legacy F stage retries.
    fingerprint_settings["phase9f_f_project_bullet_source_policy"] = (
        "phase9f-combined-project-bullet-sources-v2.7"
    )
    from tailoring.phase9f_scoring_policy_registry_v312b2190 import NATIVE_POLICY_ACTIVE
    if NATIVE_POLICY_ACTIVE:
        from tailoring.technical_evidence_linking_p3c2c1 import VERSION as technical_linking_version
        fingerprint_settings["phase9f_f_technical_evidence_linking_policy"] = technical_linking_version
    fingerprint_settings["phase9f_f_evidence_pool"] = {
        key: deepcopy(evidence_pool[key])
        for key in (
            "policy_version",
            "mode",
            "row_ids",
            "rows_fingerprint",
        )
    }
    qualification_analysis = None
    if qualification_canary is not None:
        from tailoring.qualification_first_candidate import bind_canary_analysis

        report = prepared_result["prepared"]["baseline_report"]
        qualification_analysis = bind_canary_analysis(
            report["stable_analysis"], report["raw_jd_text"], qualification_canary
        )["downstream_analysis"]
        fingerprint_settings["qualification_canary_namespace"] = qualification_canary["namespace"]
        fingerprint_settings["qualification_canary_binding"] = deepcopy(qualification_canary)
    generation_input_fingerprint = build_tailoring_input_fingerprint(
        report=deepcopy(prepared_result["prepared"]["baseline_report"]),
        evidence_items=deepcopy(evidence_pool["rows"]),
        generation_settings=deepcopy(fingerprint_settings),
        generation_kind=PHASE9F_F_NORMAL_GENERATION_KIND,
        model_id=model,
        lock_projects=not bool(scope.get("projects_addressable")),
        lock_skills=not bool(scope.get("skills_addressable")),
        phase9e_binding=deepcopy(persisted_context["phase9e_binding"]),
    )
    return (
        execution,
        prepared_result["prepared"],
        settings,
        model,
        {
            "fingerprint_settings": fingerprint_settings,
            "persisted_context": persisted_context,
            "generation_input_fingerprint": generation_input_fingerprint,
            "evidence_pool": {
                key: deepcopy(evidence_pool[key])
                for key in (
                    "policy_version",
                    "mode",
                    "row_ids",
                    "rows_fingerprint",
                )
            },
            "evidence_rows": deepcopy(evidence_pool["rows"]),
            **({"qualification_analysis": qualification_analysis} if qualification_analysis is not None else {}),
        },
    )


def _new_normal_generation_settings(
    *,
    execution: dict[str, Any],
    settings: dict[str, Any],
    model: str,
    inputs: dict[str, Any],
) -> dict[str, Any]:
    scope = execution.get("section_scope") or {}
    from tailoring.quality_cache_inspector_b2550f import generation_policy_identity

    lifecycle = {
        "lifecycle_version": PHASE9F_F_NORMAL_LIFECYCLE_VERSION,
        "generation_status": "incomplete",
        "generation_input_fingerprint": inputs["generation_input_fingerprint"],
        "quality_policy_identity": generation_policy_identity(),
        "model": model,
        "settings": deepcopy(settings),
        "provenance": deepcopy(inputs["persisted_context"]["provenance"]),
        "evidence_pool": deepcopy(inputs["evidence_pool"]),
        "stages": {
            "projects": {
                "status": "pending" if scope.get("projects_addressable") else "not_required"
            },
            "skills": {
                "status": "pending" if scope.get("skills_addressable") else "not_required"
            },
        },
        "fit": {"status": "not_started"},
    }
    return {
        **deepcopy(inputs["fingerprint_settings"]),
        "phase9f_f_normal_lifecycle": lifecycle,
    }


def _normal_stage_needs_acknowledgement(state: dict[str, Any]) -> str:
    for stage in ("projects", "skills"):
        row = (state.get("stages") or {}).get(stage) or {}
        if row.get("status") == "requested":
            return stage
    return ""


def run_phase9f_normal_generation(
    *,
    application_id: int,
    actor_label: str = "Local user",
    projects_writer: Callable[..., dict[str, Any]] = tailor_projects_section,
    skills_writer: Callable[..., dict[str, Any]] = tailor_skills_section,
    acknowledge_uncertain_model_retry: bool = False,
    generation_settings: dict[str, Any] | None = None,
    generation_model: str | None = None,
    qualification_canary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run/resume one normal Application Session generation under frozen F truth."""
    execution, prepared, settings, model, inputs = _prepare_normal_generation(
        application_id=application_id,
        actor_label=actor_label,
        generation_settings=generation_settings,
        generation_model=generation_model,
        **({"qualification_canary": qualification_canary} if qualification_canary is not None else {}),
    )
    generation_input_fingerprint = inputs["generation_input_fingerprint"]
    generation = _find_normal_generation(
        application_id=application_id,
        execution=execution,
        input_fingerprint=generation_input_fingerprint,
    )
    if generation is not None and _normal_generation_is_complete(generation):
        return {
            "execution": execution,
            "generation": generation,
            "projects": deepcopy(generation.get("projects") or {}),
            "skills": deepcopy(generation.get("skills") or {}),
            "cache_status": "exact_normal_generation_reused",
        }

    if generation is None:
        generation_id = uuid.uuid4().hex
        persisted_settings = _new_normal_generation_settings(
            execution=execution,
            settings=settings,
            model=model,
            inputs=inputs,
        )
        generation = _save_normal_generation(
            application_id=application_id,
            generation_id=generation_id,
            settings=persisted_settings,
            generation_input_fingerprint=generation_input_fingerprint,
            base_content_fingerprint=inputs["persisted_context"]["phase9e_base_content_fingerprint"],
        )
    else:
        generation_id = str(generation["generation_id"])
        persisted_settings = deepcopy(generation.get("generation_settings") or {})

    lifecycle = _normal_lifecycle_state(generation)
    uncertain_stage = _normal_stage_needs_acknowledgement(lifecycle)
    if uncertain_stage and not acknowledge_uncertain_model_retry:
        raise Phase9FFExecutionError(
            "A prior paid model stage was interrupted before its response was proven durable. "
            "Explicit acknowledgement is required before retrying that exact request.",
            code="uncertain_model_retry_acknowledgement_required",
            stage=uncertain_stage,
        )

    scope = execution.get("section_scope") or {}
    baseline = prepared["baseline_report"]
    writer_analysis = inputs.get("qualification_analysis") or baseline.get("stable_analysis") or {}
    source_sections = materialise_phase9e_starting_sections(prepared["decision"])
    # Use the exact pool that was fingerprinted in _prepare_normal_generation.
    # Never re-read live Evidence Library state here.
    evidence_rows = deepcopy(inputs["evidence_rows"])
    projects = deepcopy(generation.get("projects") or source_sections["projects"])
    skills = deepcopy(generation.get("skills") or source_sections["skills"])
    lifecycle = _normal_lifecycle_state(generation)

    # Re-resolve and hash-check before a paid stage.  The normal generation
    # stores only identity/provenance; the immutable artifact resolver remains
    # the authority for the actual source bytes.
    _resolve_prepared_source_artifact(
        decision=prepared["decision"],
        confirmation=prepared["confirmation"],
        expected_identity=execution.get("source_artifact") or {},
    )

    def persist_current(
        *,
        candidate_pool: Any = None,
        project_inputs: Any = None,
        fit_estimate: Any = None,
        stage_result_projects: Any = None,
        stage_result_skills: Any = None,
        changed: bool | None = None,
        content_fingerprint: str = "",
    ) -> dict[str, Any]:
        return _persist_normal_generation_with_retry(
            application_id=application_id,
            generation_id=generation_id,
            settings=persisted_settings,
            generation_input_fingerprint=generation_input_fingerprint,
            candidate_pool=candidate_pool,
            project_inputs=project_inputs,
            fit_estimate=fit_estimate,
            projects=stage_result_projects,
            skills=stage_result_skills,
            base_content_fingerprint=inputs["persisted_context"]["phase9e_base_content_fingerprint"],
            content_fingerprint=content_fingerprint,
            content_changed=changed,
        )

    project_state = (lifecycle.get("stages") or {}).get("projects") or {}
    if scope.get("projects_addressable") and project_state.get("status") != "completed":
        project_input_fingerprint = _stage_input_for_normal_generation(
            execution=execution,
            generation_input_fingerprint=generation_input_fingerprint,
            stage="projects",
            payload={
                "resume_profile": baseline.get("resume_profile") or {},
                "jd_profile": baseline.get("jd_profile") or {},
                "stable_analysis": writer_analysis,
                "evidence_fingerprint": fingerprint_value(evidence_rows),
                "settings": settings,
                "model": model,
            },
        )
        lifecycle["stages"]["projects"] = {
            "status": "requested",
            "input_fingerprint": project_input_fingerprint,
            "model": model,
        }
        persisted_settings["phase9f_f_normal_lifecycle"] = lifecycle
        persist_current()
        _record_normal_generation_event(
            execution=execution,
            event_type="normal_generation_stage_requested",
            actor_label=actor_label,
            details={
                "generation_id": generation_id,
                "generation_input_fingerprint": generation_input_fingerprint,
                "stage": "projects",
                "stage_input_fingerprint": project_input_fingerprint,
            },
        )
        reset_call_ledger()
        projects = projects_writer(
            **_writer_kwargs(
                projects_writer,
                {
                    "resume_profile": deepcopy(baseline.get("resume_profile") or {}),
                    "jd_profile": deepcopy(baseline.get("jd_profile") or {}),
                    "evidence_items": deepcopy(evidence_rows),
                    "max_projects": settings["max_projects"],
                    "max_bullets_per_project": settings["max_bullets"],
                    "bullet_allocation_mode": settings["bullet_allocation_mode"],
                    "keyword_match": deepcopy(baseline.get("keyword_match") or {}),
                    "raw_jd_text": str(baseline.get("raw_jd_text") or ""),
                    "stable_analysis": deepcopy(writer_analysis),
                },
                model,
            )
        )
        lifecycle["stages"]["projects"] = {
            "status": "completed",
            "input_fingerprint": project_input_fingerprint,
            "result_fingerprint": fingerprint_value(projects),
            "usage": summarise_call_usage(drain_call_ledger()),
            "model": model,
        }
        persisted_settings["phase9f_f_normal_lifecycle"] = lifecycle
        candidate_pool = build_project_candidate_pool(
            resume_profile=deepcopy(baseline.get("resume_profile") or {}),
            evidence_items=deepcopy(evidence_rows),
        )
        generation = persist_current(
            candidate_pool=candidate_pool,
            project_inputs={
                "resume_projects": deepcopy(
                    (baseline.get("resume_profile") or {}).get("projects") or []
                ),
                "evidence_items": deepcopy(evidence_rows),
            },
            stage_result_projects=projects,
        )
        _record_normal_generation_event(
            execution=execution,
            event_type="normal_generation_stage_completed",
            actor_label=actor_label,
            details={
                "generation_id": generation_id,
                "stage": "projects",
                "result_fingerprint": lifecycle["stages"]["projects"]["result_fingerprint"],
            },
        )

    lifecycle = _normal_lifecycle_state(generation)
    skills_state = (lifecycle.get("stages") or {}).get("skills") or {}
    if scope.get("skills_addressable") and skills_state.get("status") != "completed":
        skills_input_fingerprint = _stage_input_for_normal_generation(
            execution=execution,
            generation_input_fingerprint=generation_input_fingerprint,
            stage="skills",
            payload={
                "resume_profile": baseline.get("resume_profile") or {},
                "jd_profile": baseline.get("jd_profile") or {},
                "stable_analysis": writer_analysis,
                "evidence_fingerprint": fingerprint_value(evidence_rows),
                "projects_fingerprint": fingerprint_value(projects),
                "settings": settings,
                "model": model,
            },
        )
        lifecycle["stages"]["skills"] = {
            "status": "requested",
            "input_fingerprint": skills_input_fingerprint,
            "model": model,
        }
        persisted_settings["phase9f_f_normal_lifecycle"] = lifecycle
        persist_current(stage_result_projects=projects)
        _record_normal_generation_event(
            execution=execution,
            event_type="normal_generation_stage_requested",
            actor_label=actor_label,
            details={
                "generation_id": generation_id,
                "generation_input_fingerprint": generation_input_fingerprint,
                "stage": "skills",
                "stage_input_fingerprint": skills_input_fingerprint,
            },
        )
        reset_call_ledger()
        skills = skills_writer(
            **_writer_kwargs(
                skills_writer,
                {
                    "resume_profile": deepcopy(baseline.get("resume_profile") or {}),
                    "jd_profile": deepcopy(baseline.get("jd_profile") or {}),
                    "evidence_items": deepcopy(evidence_rows),
                    "stable_analysis": deepcopy(writer_analysis),
                    "selected_projects_result": deepcopy(projects),
                },
                model,
            )
        )
        lifecycle["stages"]["skills"] = {
            "status": "completed",
            "input_fingerprint": skills_input_fingerprint,
            "result_fingerprint": fingerprint_value(skills),
            "usage": summarise_call_usage(drain_call_ledger()),
            "model": model,
        }
        persisted_settings["phase9f_f_normal_lifecycle"] = lifecycle
        generation = persist_current(
            stage_result_projects=projects,
            stage_result_skills=skills,
            fit_estimate=estimate_project_section_length(
                projects,
                max_projects=max(1, len(projects.get("recommended_projects") or [])),
                max_total_bullets=max(
                    1,
                    sum(
                        len(project.get("draft_bullets") or [])
                        for project in (projects.get("recommended_projects") or [])
                        if isinstance(project, dict)
                    ),
                ),
            ),
        )
        _record_normal_generation_event(
            execution=execution,
            event_type="normal_generation_stage_completed",
            actor_label=actor_label,
            details={
                "generation_id": generation_id,
                "stage": "skills",
                "result_fingerprint": lifecycle["stages"]["skills"]["result_fingerprint"],
            },
        )

    content_identity = _visible_resume_content_identity(
        prepared=prepared,
        projects=projects,
        skills=skills,
    )
    lifecycle = _normal_lifecycle_state(generation)
    # Normal generations may reach Build and Fit with equivalent content.
    # Only actual one-page document verification can decide to retain the Base.
    lifecycle["generation_status"] = "completed"
    lifecycle["content_identity"] = deepcopy(content_identity)
    persisted_settings["phase9f_f_normal_lifecycle"] = lifecycle
    generation = persist_current(
        stage_result_projects=projects,
        stage_result_skills=skills,
        fit_estimate=estimate_project_section_length(
            projects,
            max_projects=max(1, len(projects.get("recommended_projects") or [])),
            max_total_bullets=max(
                1,
                sum(
                    len(project.get("draft_bullets") or [])
                    for project in (projects.get("recommended_projects") or [])
                    if isinstance(project, dict)
                ),
            ),
        ),
        changed=bool(content_identity["content_changed"]),
        content_fingerprint=str(content_identity["content_fingerprint"]),
    )
    _record_normal_generation_event(
        execution=execution,
        event_type="normal_generation_completed",
        actor_label=actor_label,
        details={
            "generation_id": generation_id,
            "generation_input_fingerprint": generation_input_fingerprint,
            "content_changed": bool(content_identity["content_changed"]),
            "content_fingerprint": content_identity["content_fingerprint"],
        },
    )
    return {
        "execution": execution,
        "generation": generation,
        "projects": projects,
        "skills": skills,
        "cache_status": (
            "normal_generation_completed" if content_identity["content_changed"]
            else "normal_generation_equivalent_ready_for_fit"
        ),
    }


def create_phase9f_normal_rephrase_generation(
    *,
    application_id: int,
    source_generation_id: str,
    project_index: int,
    bullet_index: int,
    accepted_bullet: str,
    suggestion_model: str = "",
    suggestion_payload: dict[str, Any] | None = None,
    actor_label: str = "Local user",
) -> dict[str, Any]:
    """Create an unfitted normal generation containing one accepted bullet wording.

    The parent Projects/Skills generation remains immutable. No model call or fit
    occurs here. The normal Phase 9F provenance is copied, while the generation
    input fingerprint is changed so the accepted user variant can never replace
    the original paid-generation cache identity.
    """
    prepared_result = prepare_or_reuse_phase9f_tailoring_execution(
        application_id=int(application_id),
        actor_label=actor_label,
    )
    execution = prepared_result["execution"]
    prepared = prepared_result["prepared"]

    if not is_phase9f_normal_lifecycle_execution(execution):
        raise Phase9FFExecutionError(
            "JD-specific rephrasing is available only for the normal Minor/Full "
            "Application Session lifecycle.",
            code="jd_rephrase_normal_lifecycle_required",
            stage="jd_rephrase",
        )
    if _clean(execution.get("confirmed_intensity")).lower() not in {"minor", "full"}:
        raise Phase9FFExecutionError(
            "Exact Reuse bypasses JD-specific rephrasing.",
            code="jd_rephrase_reuse_bypassed",
            stage="jd_rephrase",
        )

    source = get_tailoring_generation(
        int(application_id),
        str(source_generation_id),
    )
    if (
        source is None
        or not _normal_generation_matches_context(
            execution=execution,
            generation=source,
        )
        or not _normal_generation_is_complete(source)
    ):
        raise Phase9FFExecutionError(
            "The selected normal generation is unavailable or incomplete.",
            code="jd_rephrase_source_generation_invalid",
            stage="jd_rephrase",
        )

    projects = (
        (source.get("projects") or {}).get("recommended_projects") or []
    )
    if not isinstance(projects, list) or not (
        0 <= int(project_index) < len(projects)
    ):
        raise Phase9FFExecutionError(
            "The selected project is unavailable.",
            code="jd_rephrase_project_invalid",
            stage="jd_rephrase",
        )
    source_project = projects[int(project_index)]
    current_bullets = [
        _clean(value)
        for value in source_project.get("draft_bullets", []) or []
        if _clean(value)
    ]
    if not (0 <= int(bullet_index) < len(current_bullets)):
        raise Phase9FFExecutionError(
            "The selected project bullet is unavailable.",
            code="jd_rephrase_bullet_invalid",
            stage="jd_rephrase",
        )

    accepted = _clean(accepted_bullet)
    if not accepted:
        raise Phase9FFExecutionError(
            "Accepted bullet wording is empty.",
            code="jd_rephrase_empty",
            stage="jd_rephrase",
        )
    if accepted == current_bullets[int(bullet_index)]:
        return {
            "execution": execution,
            "generation": source,
            "evaluation": {
                "safe_to_accept": True,
                "no_change": True,
            },
            "cache_status": "jd_rephrase_no_change",
        }

    baseline_report = deepcopy(prepared.get("baseline_report") or {})
    evaluation = evaluate_rephrase_candidate(
        baseline_report=baseline_report,
        current_generation=source,
        project_index=int(project_index),
        bullet_index=int(bullet_index),
        accepted_bullet=accepted,
    )
    if not evaluation.get("safe_to_accept"):
        raise Phase9FFExecutionError(
            "The proposed wording could not be verified against the frozen "
            "project evidence. Keep the canonical/current wording or request "
            "another suggestion.",
            code="jd_rephrase_claim_lineage_failed",
            stage="jd_rephrase",
        )

    proposed = evaluation["proposed_generation"]
    proposed_projects = deepcopy(proposed.get("projects") or {})
    proposed_skills = deepcopy(proposed.get("skills") or {})

    content_identity = _visible_resume_content_identity(
        prepared=prepared,
        projects=proposed_projects,
        skills=proposed_skills,
    )

    source_settings = deepcopy(source.get("generation_settings") or {})
    lifecycle = _normal_lifecycle_state(source)
    parent_generation_input = _clean(
        lifecycle.get("generation_input_fingerprint")
    )
    acceptance_identity = {
        "preview_version": JD_REPHRASE_PREVIEW_VERSION,
        "execution_fingerprint": execution.get("execution_fingerprint"),
        "parent_generation_id": str(source_generation_id),
        "parent_generation_input_fingerprint": parent_generation_input,
        "project_index": int(project_index),
        "project_id": _clean(source_project.get("project_id")),
        "project_title": _clean(
            source_project.get("display_title")
            or source_project.get("title")
        ),
        "bullet_index": int(bullet_index),
        "accepted_bullet": accepted,
        "suggestion_model": _clean(suggestion_model),
    }
    variant_input_fingerprint = fingerprint_value(acceptance_identity)

    lifecycle["generation_input_fingerprint"] = variant_input_fingerprint
    lifecycle["generation_status"] = "completed"
    lifecycle.pop("fit", None)
    lifecycle["rephrase_variant"] = {
        **deepcopy(acceptance_identity),
        "parent_generation_input_fingerprint": parent_generation_input,
    }
    source_settings["phase9f_f_normal_lifecycle"] = lifecycle
    source_settings["jd_rephrase_preview"] = {
        **deepcopy(acceptance_identity),
        "suggestion": deepcopy(suggestion_payload or {}),
        "fresh_score_comparison": deepcopy(
            evaluation.get("fresh_score_comparison") or {}
        ),
        "historical_phase8_used": False,
    }

    new_generation_id = uuid.uuid4().hex
    fit_estimate = estimate_project_section_length(
        proposed_projects,
        max_projects=max(
            1,
            len(proposed_projects.get("recommended_projects") or []),
        ),
        max_total_bullets=max(
            1,
            sum(
                len(project.get("draft_bullets") or [])
                for project in (
                    proposed_projects.get("recommended_projects") or []
                )
                if isinstance(project, dict)
            ),
        ),
    )

    save_application_tailoring_generation(
        application_id=int(application_id),
        generation_id=new_generation_id,
        candidate_pool=deepcopy(source.get("candidate_pool")),
        project_inputs=deepcopy(source.get("project_inputs")),
        fit_estimate=fit_estimate,
        projects=proposed_projects,
        skills=proposed_skills,
        fit_result={},
        generation_settings=source_settings,
        docx_path="",
        pdf_path="",
    )
    record_generation_metadata(
        application_id=int(application_id),
        generation_id=new_generation_id,
        input_fingerprint=variant_input_fingerprint,
        generation_kind=PHASE9F_F_NORMAL_REPHRASE_KIND,
        parent_generation_id=str(source_generation_id),
        base_content_fingerprint=str(
            content_identity.get("base_content_fingerprint")
            or source.get("base_content_fingerprint")
            or ""
        ),
        content_fingerprint=str(
            content_identity.get("content_fingerprint") or ""
        ),
        content_changed=bool(content_identity.get("content_changed", True)),
        phase9e_decision_fingerprint=str(
            source.get("phase9e_decision_fingerprint")
            or (source_settings.get("phase9e_binding") or {}).get(
                "decision_fingerprint"
            )
            or ""
        ),
    )

    saved = get_tailoring_generation(
        int(application_id),
        new_generation_id,
    )
    if saved is None:
        raise Phase9FFExecutionError(
            "The accepted JD-specific wording could not be persisted.",
            code="jd_rephrase_persistence_failed",
            stage="jd_rephrase",
        )

    _record_normal_generation_event(
        execution=execution,
        event_type="normal_jd_rephrase_accepted",
        actor_label=actor_label,
        details={
            "generation_id": new_generation_id,
            "parent_generation_id": str(source_generation_id),
            "project_index": int(project_index),
            "bullet_index": int(bullet_index),
            "accepted_bullet_fingerprint": fingerprint_value(accepted),
            "fresh_score_comparison": deepcopy(
                evaluation.get("fresh_score_comparison") or {}
            ),
            "historical_phase8_used": False,
        },
    )

    return {
        "execution": execution,
        "generation": saved,
        "evaluation": evaluation,
        "cache_status": "jd_rephrase_generation_created",
    }


def create_application_jd_rephrase_generation(
    *,
    application_id: int,
    source_generation_id: str,
    project_index: int,
    bullet_index: int,
    accepted_bullet: str,
    suggestion_model: str = "",
    suggestion_payload: dict[str, Any] | None = None,
    actor_label: str = "Local user",
) -> dict[str, Any]:
    """Create one accepted rephrase as a new unfitted Application Session draft."""
    source = get_tailoring_generation(
        int(application_id),
        str(source_generation_id),
    )
    if source is None:
        raise Phase9FFExecutionError(
            "The selected Application Session generation is unavailable.",
            code="jd_rephrase_source_generation_missing",
            stage="jd_rephrase",
        )

    lifecycle = _normal_lifecycle_state(source)
    if (
        lifecycle.get("lifecycle_version")
        == PHASE9F_F_NORMAL_LIFECYCLE_VERSION
    ):
        return create_phase9f_normal_rephrase_generation(
            application_id=int(application_id),
            source_generation_id=str(source_generation_id),
            project_index=int(project_index),
            bullet_index=int(bullet_index),
            accepted_bullet=str(accepted_bullet),
            suggestion_model=str(suggestion_model or ""),
            suggestion_payload=deepcopy(suggestion_payload or {}),
            actor_label=actor_label,
        )

    if _clean(source.get("status")).lower() != "draft":
        raise Phase9FFExecutionError(
            "JD-specific rephrasing requires an editable Draft. Use the "
            "Résumé Workspace to revise or create an alternative copy first.",
            code="jd_rephrase_editable_draft_required",
            stage="jd_rephrase",
        )

    projects = (
        (source.get("projects") or {}).get("recommended_projects") or []
    )
    if not isinstance(projects, list) or not (
        0 <= int(project_index) < len(projects)
    ):
        raise Phase9FFExecutionError(
            "The selected project is unavailable.",
            code="jd_rephrase_project_invalid",
            stage="jd_rephrase",
        )
    source_project = projects[int(project_index)]
    bullets = [
        _clean(value)
        for value in source_project.get("draft_bullets", []) or []
        if _clean(value)
    ]
    if not (0 <= int(bullet_index) < len(bullets)):
        raise Phase9FFExecutionError(
            "The selected project bullet is unavailable.",
            code="jd_rephrase_bullet_invalid",
            stage="jd_rephrase",
        )

    accepted = _clean(accepted_bullet)
    if not accepted:
        raise Phase9FFExecutionError(
            "Accepted bullet wording is empty.",
            code="jd_rephrase_empty",
            stage="jd_rephrase",
        )
    if accepted == bullets[int(bullet_index)]:
        return {
            "execution": None,
            "generation": source,
            "evaluation": {"safe_to_accept": True, "no_change": True},
            "cache_status": "jd_rephrase_no_change",
        }

    application = db_manager.get_application_by_id(int(application_id))
    baseline_report = (
        deepcopy(application.get("report") or {})
        if isinstance(application, dict)
        else {}
    )
    if not isinstance(baseline_report, dict) or not (
        baseline_report.get("jd_profile")
        or baseline_report.get("raw_jd_text")
    ):
        raise Phase9FFExecutionError(
            "The Application Session does not contain a current target JD.",
            code="jd_rephrase_target_jd_missing",
            stage="jd_rephrase",
        )

    evaluation = evaluate_rephrase_candidate(
        baseline_report=baseline_report,
        current_generation=source,
        project_index=int(project_index),
        bullet_index=int(bullet_index),
        accepted_bullet=accepted,
    )
    if not evaluation.get("safe_to_accept"):
        raise Phase9FFExecutionError(
            "The proposed wording could not be verified against this "
            "generation's stored project evidence.",
            code="jd_rephrase_claim_lineage_failed",
            stage="jd_rephrase",
        )

    proposed = evaluation["proposed_generation"]
    proposed_projects = deepcopy(proposed.get("projects") or {})
    proposed_skills = deepcopy(proposed.get("skills") or {})

    acceptance_identity = {
        "preview_version": JD_REPHRASE_PREVIEW_VERSION,
        "application_id": int(application_id),
        "parent_generation_id": str(source_generation_id),
        "parent_input_fingerprint": _clean(source.get("input_fingerprint")),
        "project_index": int(project_index),
        "project_id": _clean(source_project.get("project_id")),
        "project_title": _clean(
            source_project.get("display_title")
            or source_project.get("title")
        ),
        "bullet_index": int(bullet_index),
        "accepted_bullet": accepted,
        "suggestion_model": _clean(suggestion_model),
    }
    variant_input_fingerprint = fingerprint_value(acceptance_identity)

    source_settings = deepcopy(source.get("generation_settings") or {})
    source_settings["jd_rephrase_preview"] = {
        **deepcopy(acceptance_identity),
        "source_mode": "stored_application_generation",
        "suggestion": deepcopy(suggestion_payload or {}),
        "fresh_score_comparison": deepcopy(
            evaluation.get("fresh_score_comparison") or {}
        ),
        "historical_phase8_used": False,
        "live_evidence_library_used": False,
    }

    new_generation_id = uuid.uuid4().hex
    fit_estimate = estimate_project_section_length(
        proposed_projects,
        max_projects=max(
            1,
            len(proposed_projects.get("recommended_projects") or []),
        ),
        max_total_bullets=max(
            1,
            sum(
                len(project.get("draft_bullets") or [])
                for project in (
                    proposed_projects.get("recommended_projects") or []
                )
                if isinstance(project, dict)
            ),
        ),
    )

    save_application_tailoring_generation(
        application_id=int(application_id),
        generation_id=new_generation_id,
        candidate_pool=deepcopy(source.get("candidate_pool")),
        project_inputs=deepcopy(source.get("project_inputs")),
        fit_estimate=fit_estimate,
        projects=proposed_projects,
        skills=proposed_skills,
        fit_result={},
        generation_settings=source_settings,
        docx_path="",
        pdf_path="",
    )
    record_generation_metadata(
        application_id=int(application_id),
        generation_id=new_generation_id,
        input_fingerprint=variant_input_fingerprint,
        generation_kind=APPLICATION_SESSION_REPHRASE_KIND,
        parent_generation_id=str(source_generation_id),
        base_content_fingerprint=str(
            source.get("base_content_fingerprint") or ""
        ),
        content_fingerprint=fingerprint_value(
            {"projects": proposed_projects, "skills": proposed_skills}
        ),
        content_changed=True,
        phase9e_decision_fingerprint=str(
            source.get("phase9e_decision_fingerprint") or ""
        ),
    )

    saved = get_tailoring_generation(
        int(application_id),
        new_generation_id,
    )
    if saved is None:
        raise Phase9FFExecutionError(
            "The accepted JD-specific wording could not be persisted.",
            code="jd_rephrase_persistence_failed",
            stage="jd_rephrase",
        )

    return {
        "execution": None,
        "generation": saved,
        "evaluation": evaluation,
        "cache_status": "application_jd_rephrase_generation_created",
    }




def create_application_jd_rephrase_batch_generation(
    *,
    application_id: int,
    source_generation_id: str,
    accepted_changes: list[dict[str, Any]],
    suggestion_model: str = "",
    suggestion_payload: dict[str, Any] | None = None,
    actor_label: str = "Local user",
) -> dict[str, Any]:
    """Create one unfitted child Draft containing multiple accepted rephrases.

    Phase 9F normal generations keep their stronger frozen execution/context
    validation. Ordinary Application Session drafts use only evidence already
    persisted with that generation. No model or fitting call occurs here.
    """
    source = get_tailoring_generation(
        int(application_id),
        str(source_generation_id),
    )
    if source is None:
        raise Phase9FFExecutionError(
            "The selected Application Session generation is unavailable.",
            code="jd_rephrase_source_generation_missing",
            stage="jd_rephrase",
        )

    projects = (
        (source.get("projects") or {}).get("recommended_projects") or []
    )
    if not isinstance(projects, list):
        raise Phase9FFExecutionError(
            "The selected generation has no Projects payload.",
            code="jd_rephrase_project_invalid",
            stage="jd_rephrase",
        )

    effective_changes: list[dict[str, Any]] = []
    seen: set[tuple[int, int]] = set()
    for raw_change in accepted_changes or []:
        if not isinstance(raw_change, dict):
            continue
        project_index = int(raw_change.get("project_index", -1))
        bullet_index = int(raw_change.get("bullet_index", -1))
        accepted = _clean(raw_change.get("accepted_bullet"))
        key = (project_index, bullet_index)
        if key in seen:
            raise Phase9FFExecutionError(
                "A batch rephrase target was selected more than once.",
                code="jd_rephrase_duplicate_target",
                stage="jd_rephrase",
            )
        seen.add(key)
        if not (0 <= project_index < len(projects)):
            raise Phase9FFExecutionError(
                "A selected project is unavailable.",
                code="jd_rephrase_project_invalid",
                stage="jd_rephrase",
            )
        project = projects[project_index]
        bullets = [
            _clean(value)
            for value in project.get("draft_bullets", []) or []
            if _clean(value)
        ]
        if not (0 <= bullet_index < len(bullets)):
            raise Phase9FFExecutionError(
                "A selected project bullet is unavailable.",
                code="jd_rephrase_bullet_invalid",
                stage="jd_rephrase",
            )
        if not accepted:
            raise Phase9FFExecutionError(
                "Accepted bullet wording is empty.",
                code="jd_rephrase_empty",
                stage="jd_rephrase",
            )
        if accepted != bullets[bullet_index]:
            effective_changes.append(
                {
                    "project_index": project_index,
                    "bullet_index": bullet_index,
                    "accepted_bullet": accepted,
                }
            )

    lifecycle = _normal_lifecycle_state(source)
    is_phase9f_normal = (
        lifecycle.get("lifecycle_version")
        == PHASE9F_F_NORMAL_LIFECYCLE_VERSION
    )
    execution = None
    prepared = None

    if is_phase9f_normal:
        prepared_result = prepare_or_reuse_phase9f_tailoring_execution(
            application_id=int(application_id),
            actor_label=actor_label,
        )
        execution = prepared_result["execution"]
        prepared = prepared_result["prepared"]
        if not is_phase9f_normal_lifecycle_execution(execution):
            raise Phase9FFExecutionError(
                "JD-specific rephrasing is available only for the normal "
                "Minor/Full Application Session lifecycle.",
                code="jd_rephrase_normal_lifecycle_required",
                stage="jd_rephrase",
            )
        if _clean(execution.get("confirmed_intensity")).lower() not in {
            "minor",
            "full",
        }:
            raise Phase9FFExecutionError(
                "Exact Reuse bypasses JD-specific rephrasing.",
                code="jd_rephrase_reuse_bypassed",
                stage="jd_rephrase",
            )
        if (
            not _normal_generation_matches_context(
                execution=execution,
                generation=source,
            )
            or not _normal_generation_is_complete(source)
        ):
            raise Phase9FFExecutionError(
                "The selected normal generation is unavailable or incomplete.",
                code="jd_rephrase_source_generation_invalid",
                stage="jd_rephrase",
            )
        baseline_report = deepcopy(prepared.get("baseline_report") or {})
    else:
        if _clean(source.get("status")).lower() != "draft":
            raise Phase9FFExecutionError(
                "JD-specific rephrasing requires an editable Draft. Use the "
                "Résumé Workspace to revise or create an alternative copy first.",
                code="jd_rephrase_editable_draft_required",
                stage="jd_rephrase",
            )
        application = db_manager.get_application_by_id(int(application_id))
        baseline_report = (
            deepcopy(application.get("report") or {})
            if isinstance(application, dict)
            else {}
        )
        if not isinstance(baseline_report, dict) or not (
            baseline_report.get("jd_profile")
            or baseline_report.get("raw_jd_text")
        ):
            raise Phase9FFExecutionError(
                "The Application Session does not contain a current target JD.",
                code="jd_rephrase_target_jd_missing",
                stage="jd_rephrase",
            )

    if not effective_changes:
        return {
            "execution": execution,
            "generation": source,
            "evaluation": {"safe_to_accept": True, "no_change": True},
            "cache_status": "jd_rephrase_no_change",
        }

    evaluation = evaluate_rephrase_batch_candidate(
        baseline_report=baseline_report,
        current_generation=source,
        accepted_changes=effective_changes,
    )
    if not evaluation.get("safe_to_accept"):
        raise Phase9FFExecutionError(
            "One or more selected wording changes could not be verified against "
            "the generation's stored/frozen project evidence.",
            code="jd_rephrase_claim_lineage_failed",
            stage="jd_rephrase",
        )

    proposed = evaluation["proposed_generation"]
    proposed_projects = deepcopy(proposed.get("projects") or {})
    proposed_skills = deepcopy(proposed.get("skills") or {})
    source_settings = deepcopy(source.get("generation_settings") or {})

    compact_changes = [
        {
            "project_index": int(change["project_index"]),
            "bullet_index": int(change["bullet_index"]),
            "accepted_bullet": _clean(change["accepted_bullet"]),
            "accepted_bullet_fingerprint": fingerprint_value(
                _clean(change["accepted_bullet"])
            ),
        }
        for change in effective_changes
    ]
    acceptance_identity = {
        "preview_version": JD_REPHRASE_PREVIEW_VERSION,
        "batch": True,
        "change_count": len(compact_changes),
        "parent_generation_id": str(source_generation_id),
        "parent_input_fingerprint": _clean(source.get("input_fingerprint")),
        "changes": compact_changes,
        "suggestion_model": _clean(suggestion_model),
    }

    if is_phase9f_normal:
        acceptance_identity["execution_fingerprint"] = execution.get(
            "execution_fingerprint"
        )
        parent_generation_input = _clean(
            lifecycle.get("generation_input_fingerprint")
        )
        acceptance_identity[
            "parent_generation_input_fingerprint"
        ] = parent_generation_input

    variant_input_fingerprint = fingerprint_value(acceptance_identity)
    source_settings["jd_rephrase_preview"] = {
        **deepcopy(acceptance_identity),
        "source_mode": (
            "phase9f_frozen_generation"
            if is_phase9f_normal
            else "stored_application_generation"
        ),
        "suggestion": deepcopy(suggestion_payload or {}),
        "fresh_score_comparison": deepcopy(
            evaluation.get("fresh_score_comparison") or {}
        ),
        "historical_phase8_used": False,
        "live_evidence_library_used": False,
    }

    if is_phase9f_normal:
        lifecycle["generation_input_fingerprint"] = variant_input_fingerprint
        lifecycle["generation_status"] = "completed"
        lifecycle.pop("fit", None)
        lifecycle["rephrase_variant"] = deepcopy(acceptance_identity)
        source_settings["phase9f_f_normal_lifecycle"] = lifecycle
        content_identity = _visible_resume_content_identity(
            prepared=prepared,
            projects=proposed_projects,
            skills=proposed_skills,
        )
        generation_kind = PHASE9F_F_NORMAL_REPHRASE_KIND
        base_content_fingerprint = str(
            content_identity.get("base_content_fingerprint")
            or source.get("base_content_fingerprint")
            or ""
        )
        content_fingerprint = str(
            content_identity.get("content_fingerprint") or ""
        )
        content_changed = bool(
            content_identity.get("content_changed", True)
        )
    else:
        generation_kind = APPLICATION_SESSION_REPHRASE_KIND
        base_content_fingerprint = str(
            source.get("base_content_fingerprint") or ""
        )
        content_fingerprint = fingerprint_value(
            {"projects": proposed_projects, "skills": proposed_skills}
        )
        content_changed = True

    new_generation_id = uuid.uuid4().hex
    fit_estimate = estimate_project_section_length(
        proposed_projects,
        max_projects=max(
            1,
            len(proposed_projects.get("recommended_projects") or []),
        ),
        max_total_bullets=max(
            1,
            sum(
                len(project.get("draft_bullets") or [])
                for project in (
                    proposed_projects.get("recommended_projects") or []
                )
                if isinstance(project, dict)
            ),
        ),
    )

    save_application_tailoring_generation(
        application_id=int(application_id),
        generation_id=new_generation_id,
        candidate_pool=deepcopy(source.get("candidate_pool")),
        project_inputs=deepcopy(source.get("project_inputs")),
        fit_estimate=fit_estimate,
        projects=proposed_projects,
        skills=proposed_skills,
        fit_result={},
        generation_settings=source_settings,
        docx_path="",
        pdf_path="",
    )
    record_generation_metadata(
        application_id=int(application_id),
        generation_id=new_generation_id,
        input_fingerprint=variant_input_fingerprint,
        generation_kind=generation_kind,
        parent_generation_id=str(source_generation_id),
        base_content_fingerprint=base_content_fingerprint,
        content_fingerprint=content_fingerprint,
        content_changed=content_changed,
        phase9e_decision_fingerprint=str(
            source.get("phase9e_decision_fingerprint")
            or (source_settings.get("phase9e_binding") or {}).get(
                "decision_fingerprint"
            )
            or ""
        ),
    )

    saved = get_tailoring_generation(
        int(application_id),
        new_generation_id,
    )
    if saved is None:
        raise Phase9FFExecutionError(
            "The accepted JD-specific wording could not be persisted.",
            code="jd_rephrase_persistence_failed",
            stage="jd_rephrase",
        )

    if is_phase9f_normal:
        _record_normal_generation_event(
            execution=execution,
            event_type="normal_jd_rephrase_batch_accepted",
            actor_label=actor_label,
            details={
                "generation_id": new_generation_id,
                "parent_generation_id": str(source_generation_id),
                "change_count": len(compact_changes),
                "changes": [
                    {
                        "project_index": change["project_index"],
                        "bullet_index": change["bullet_index"],
                        "accepted_bullet_fingerprint": change[
                            "accepted_bullet_fingerprint"
                        ],
                    }
                    for change in compact_changes
                ],
                "fresh_score_comparison": deepcopy(
                    evaluation.get("fresh_score_comparison") or {}
                ),
                "historical_phase8_used": False,
            },
        )

    return {
        "execution": execution,
        "generation": saved,
        "evaluation": evaluation,
        "cache_status": "application_jd_rephrase_batch_generation_created",
    }

def _current_unique_fit(fit):
    from tailoring.final_uniqueness_b249d import audit_fit

    saved = (fit.get("achievement_uniqueness") or {}).get("actual") or {}
    return saved.get("status") == "checked" and saved == audit_fit(fit)


def _normal_fit_verifier(*, execution, artifact, target, projects, skills):
    """Reuse one frozen native baseline for all actual DOCX trial verifications."""
    baseline = contract = None
    from tailoring.performance_b238_b241 import ExactVerificationMemo
    memo = ExactVerificationMemo()

    def verify(fit, *, candidate_keyword_cache=None, control=None):
        nonlocal baseline, contract
        if baseline is None:
            resolved = _prepare_frozen_phase8_context(execution)["baseline_report"]
            if not (resolved.get("meta") or {}).get("document_analysis"):
                from tailoring.phase9f_v364_document_reverify import build_frozen_selected_base_document_report

                resolved, contract = build_frozen_selected_base_document_report(
                    baseline_report=resolved, jd_text=str(resolved.get("raw_jd_text") or ""),
                    source_artifact=artifact,
                )
            baseline = resolved
        generation = {**target, "projects": projects, "skills": skills, "fit_result": fit}
        def compute():
            cache_options = {}
            if candidate_keyword_cache is not None:
                cache_options = {"candidate_keyword_cache": candidate_keyword_cache, "control": control}
            result = _verify_fit_against_frozen_source(
                baseline=baseline, contract=contract, artifact=artifact, generation=generation, **cache_options)
            if control is not None:
                control.check()
            return result

        return memo.verify(baseline, contract, artifact, generation, compute)

    verify.b238_stats = memo.stats
    return verify


def _verify_fit_against_frozen_source(*, baseline, contract, artifact, generation,
                                      candidate_keyword_cache=None, control=None):
    raw_jd = str(baseline.get("raw_jd_text") or "")
    cache_options = {}
    if candidate_keyword_cache is not None:
        cache_options = {"candidate_keyword_cache": candidate_keyword_cache,
                         "selected_base_sha": artifact.get("sha256"), "control": control}
    verification = build_phase8_verification(
        baseline_report=baseline, generation_state=generation, raw_jd_text=raw_jd, **cache_options)
    verification["b254e_content_quality"] = _b254e_content_quality_receipt(
        baseline=baseline, generation=generation, verification=verification, artifact=artifact,
    )
    if contract is not None:
        verification["starting_document_contract"] = deepcopy(contract)
        verification["verification_mode"] = "selected_base_docx_vs_final_docx"
        verification["initial_document_status"] = "not_available_for_handoff"
    else:
        from tailoring.phase9f_native_bonus_v312b220 import bind_selected_base_docx

        verification["selected_base_bonus_binding"] = bind_selected_base_docx(
            verification["selected_base_analysis"]["document_analysis"], artifact)
    return verification, raw_jd


def _b254e_content_quality_receipt(*, baseline, generation, verification, artifact):
    """Bind existing B2.43 content-quality checks to exact Phase 8 documents.

    This remains a selection gate over authenticated output. It does not alter
    the authoritative JD score or grant evidence to a project or skill.
    """
    from hashlib import sha256
    import json

    from tailoring.project_narrative_b239b import authenticated_quality
    from tailoring.resume_quality_inspector_b254e import (
        VERSION as INSPECTOR_VERSION, compare_whole_resume, read_exact_document_content,
    )
    from tailoring.unified_content_quality_b243 import VERSION

    profile = baseline.get("resume_profile") if isinstance(baseline, dict) else None
    fit = generation.get("fit_result") if isinstance(generation, dict) else None
    document = verification.get("document_analysis") if isinstance(verification, dict) else None
    final_sha = (document or {}).get("final_document_sha256")
    base_sha = artifact.get("sha256") if isinstance(artifact, dict) else None
    if not isinstance(profile, dict) or not isinstance(fit, dict) or not final_sha or not base_sha:
        return {"version": VERSION, "status": "unavailable", "reason": "quality_profile_or_document_identity_missing"}
    profile_projects = profile.get("projects") or []
    profile_skills = profile.get("skills") or {}
    if not isinstance(profile_projects, list) or not isinstance(profile_skills, dict):
        return {"version": VERSION, "status": "unavailable", "reason": "selected_base_content_profile_unavailable"}
    analysis = verification.get("after_stable_analysis") or {}
    source_bytes = artifact.get("artifact_bytes") if isinstance(artifact, dict) else None
    if not isinstance(source_bytes, (bytes, bytearray)):
        return {"version": VERSION, "status": "unavailable", "reason": "selected_base_docx_bytes_unavailable",
                "base_docx_sha256": base_sha, "candidate_docx_sha256": final_sha}
    source_projects = {"recommended_projects": [
        {"title": row.get("title") or "", "display_title": row.get("title") or "",
         "draft_bullets": row.get("bullets") or row.get("achievements") or [],
         "resume_header_tools": row.get("tools") or [], "resume_header_context": row.get("context") or [],
         "period": row.get("date") or row.get("period") or row.get("date_range") or ""}
        for row in profile_projects if isinstance(row, dict)
    ]}
    try:
        candidate_bytes = Path(fit.get("docx_path") or "").read_bytes()
        if sha256(source_bytes).hexdigest() != base_sha or sha256(candidate_bytes).hexdigest() != final_sha:
            return {"version": VERSION, "status": "unavailable", "reason": "content_quality_document_hash_mismatch",
                    "base_docx_sha256": base_sha, "candidate_docx_sha256": final_sha}
        exact_base, base_readback_error = read_exact_document_content(bytes(source_bytes), source_projects)
        exact_candidate, candidate_readback_error = read_exact_document_content(
            candidate_bytes, fit.get("tailored_projects_used") or {},
            require_all_projects=False,
        )
    except (OSError, TypeError, ValueError) as exc:
        return {"version": VERSION, "status": "unavailable", "reason": f"exact_document_readback:{type(exc).__name__}:{exc}",
                "base_docx_sha256": base_sha, "candidate_docx_sha256": final_sha}
    if exact_base is None or exact_candidate is None:
        return {"version": VERSION, "status": "unavailable",
                "reason": f"exact_document_readback:{base_readback_error or candidate_readback_error}",
                "base_docx_sha256": base_sha, "candidate_docx_sha256": final_sha}
    before_projects = exact_base["projects"]
    before_skills = exact_base["skills"]
    after_projects = exact_candidate["projects"]
    after_skills = exact_candidate["skills"]
    if not isinstance(after_projects, dict) or not isinstance(after_skills, dict):
        return {"version": VERSION, "status": "unavailable", "reason": "fitted_content_payload_unavailable"}
    # Compare date preferences against one frozen source pool so a candidate
    # cannot gain recency points merely because the compared project lists
    # carry different date metadata.
    frozen_source_pool = deepcopy(source_projects.get("recommended_projects") or [])
    before_projects["adaptive_fit_original_projects"] = deepcopy(frozen_source_pool)
    after_projects["adaptive_fit_original_projects"] = deepcopy(frozen_source_pool)
    try:
        exact_output_quality = authenticated_quality(
            fit, final_sha, marginal_analysis=analysis,
        )
        if exact_output_quality is None:
            return {"version": VERSION, "status": "unavailable", "reason": "fitted_project_or_skill_readback_not_authenticated",
                    "base_docx_sha256": base_sha, "candidate_docx_sha256": final_sha}
        comparison = compare_whole_resume(
            before_projects, before_skills, after_projects, after_skills, analysis,
            resume_profile=profile, before_fit=None, after_fit=fit,
        )
        before, after = comparison["before"], comparison["after"]
        regressed = comparison["regression"]
        gains = {
            "representative_content": after["quality"][0] > before["quality"][0],
            "jd_matched_skills": after["quality"][4] > before["quality"][4],
            "project_marginal_contribution": after["quality"][9] > before["quality"][9],
            "project_recency_preference": after["quality"][10] > before["quality"][10],
            "technical_depth": after["quality"][11] > before["quality"][11],
            "generic_capability_overlap_reduced": after["quality"][7] > before["quality"][7],
            "repeated_project_context_reduced": after["quality"][1] > before["quality"][1],
            "group_covered_summaries_removed": (
                after.get("group_covered_summary_count", 0) < before.get("group_covered_summary_count", 0)
            ),
            "authenticated_skill_breadth": after["quality"][5] > before["quality"][5],
        }
        meaningful = not regressed and any(gains.values()) and after["quality"] > before["quality"]
        profile_fingerprint = sha256(json.dumps(
            profile, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str,
        ).encode("utf-8")).hexdigest()
        return {
            "version": VERSION,
            "inspector_version": INSPECTOR_VERSION,
            "status": "improved" if meaningful else "regressed" if regressed else "equivalent",
            "base_docx_sha256": base_sha,
            "candidate_docx_sha256": final_sha,
            "resume_profile_fingerprint": profile_fingerprint,
            "exact_project_and_skill_readback": True,
            "authenticated_quality_vector": list(exact_output_quality),
            "before_quality_vector": before["quality"],
            "after_quality_vector": after["quality"],
            "quality_vector_delta": [right-left for left, right in zip(before["quality"], after["quality"])],
            "regression": regressed,
            "meaningful_gain_checks": gains,
            "before_group_covered_summary_count": before.get("group_covered_summary_count", 0),
            "after_group_covered_summary_count": after.get("group_covered_summary_count", 0),
            "before_generic_capability_overlap_count": len(before.get("generic_capability_overlap") or []),
            "after_generic_capability_overlap_count": len(after.get("generic_capability_overlap") or []),
            "before_project_contribution": before.get("project_contribution"),
            "after_project_contribution": after.get("project_contribution"),
            "native_space": comparison.get("native_space"),
            "native_score_modified": False,
        }
    except (KeyError, OSError, TypeError, ValueError) as exc:
        return {"version": VERSION, "status": "unavailable", "reason": f"{type(exc).__name__}:{exc}",
                "base_docx_sha256": base_sha, "candidate_docx_sha256": final_sha}


def _normal_quality_receipt_is_complete(verification, execution):
    from tailoring.b228_base_preservation import VERSION as DECISION_VERSION, _content_quality_fingerprint
    from tailoring.resume_quality_inspector_b254e import VERSION as INSPECTOR_VERSION
    from tailoring.unified_content_quality_b243 import VERSION

    quality = verification.get("b254e_content_quality") or {}
    decision = verification.get("b228_base_preservation") or {}
    if not isinstance(quality, dict) or not isinstance(decision, dict):
        return False
    base_sha = (execution.get("source_artifact") or {}).get("sha256")
    final_sha = (verification.get("document_analysis") or {}).get("final_document_sha256")
    return bool(
        base_sha and final_sha and quality.get("version") == VERSION
        and quality.get("inspector_version") == INSPECTOR_VERSION
        and quality.get("status") in {"improved", "equivalent", "regressed"}
        and quality.get("exact_project_and_skill_readback") is True
        and type(quality.get("regression")) is bool
        and quality.get("base_docx_sha256") == base_sha
        and quality.get("candidate_docx_sha256") == final_sha
        and decision.get("version") == DECISION_VERSION
        and decision.get("base_docx_sha256") == base_sha
        and decision.get("candidate_docx_sha256") == final_sha
        and decision.get("content_quality_fingerprint") == _content_quality_fingerprint(quality)
    )


def _select_normal_fit_output(*, fit, verify, target, projects, skills, artifact, source_path,
                              prepared, settings, lock_projects, lock_skills):
    from resume_builder.docx_projects_skills_replacer import TAILORED_RESUME_DIR
    from tailoring.b228_base_preservation import (
        VERSION, assess_normal_candidate, prepare_retained_base_fit, publish_retained_base_fit,
    )

    def assess(candidate):
        verification, raw_jd = verify(candidate)
        generation = {**target, "projects": projects, "skills": skills, "fit_result": candidate}
        return assess_normal_candidate(verification, generation, raw_jd=raw_jd,
                                       base_sha256=artifact["sha256"], base_docx=artifact["artifact_bytes"])

    selection = {"version": VERSION, "adopted_challenger": bool((fit.get("b228_live_joint") or {}).get("adopted"))}
    has_fit = fit.get("fit_one_page") is True and fit.get("page_count") == 1
    normal = {"status": "unavailable", "reason": "normal_fit_is_not_one_page"}
    if has_fit:
        try:
            normal = assess(fit)
        except (KeyError, OSError, TypeError, ValueError) as exc:
            normal = {"status": "unavailable", "reason": str(exc)}
    selection["fitted_candidate_vs_selected_base"] = normal
    if normal.get("eligible"):
        selection["outcome"] = "retained_original_base" if normal["unchanged_base"] else "verified_improved_draft"
        return fit, selection
    selection["outcome"] = (
        "equivalent_draft_for_review" if normal["status"] == "equivalent"
        else "fitted_draft_requires_review" if has_fit else "no_eligible_one_page_candidate"
    )
    if (lock_projects or lock_skills or settings.get("adaptive_projects_mode") == "manual"
            or settings.get("adaptive_skills_mode") == "manual"
            or (target.get("generation_settings") or {}).get("jd_rephrase_preview")):
        selection["base_fallback_reason"] = "explicit_section_lock_or_selection"
        return fit, selection

    try:
        source_bundle = resolve_exact_phase9f_d_source(
            decision=prepared["decision"], confirmation=prepared["confirmation"],
        )
        original = prepare_retained_base_fit(
            source_bundle=source_bundle, source_path=source_path, source_artifact=artifact,
            decision=prepared["decision"], generation_id=target["generation_id"],
            minimum_total_skills=settings["minimum_total_skills"],
        )
        base = assess(original)
        selection["original_base_verification"] = base
        if not (base.get("eligible") and base.get("unchanged_base")):
            selection["base_fallback_reason"] = base["reason"]
            return fit, selection
        retained = publish_retained_base_fit(original, source_bundle, application_id=target["application_id"],
                                             output_dir=TAILORED_RESUME_DIR)
    except (KeyError, OSError, TypeError, ValueError) as exc:
        selection["base_fallback_reason"] = str(exc)
        return fit, selection
    selection.update(outcome="retained_original_base", retained_docx_sha256=artifact["sha256"],
                     adopted_challenger=False,
                     replaced_fit_audit={key: deepcopy(fit[key]) for key in
                         ("b228_live_joint", "portfolio_quality_b14_final_audit") if key in fit})
    return retained, selection


def _joint_layout_settings(settings):
    effort_controls = {"joint_optimization_effort", "joint_initial_render_limit",
                       "joint_max_render_limit", "joint_elapsed_limit_seconds",
                       "joint_custom_render_limit", "joint_screening_mode"}
    return {key: value for key, value in settings.items() if key not in effort_controls}


def _optimizer_compatible_lifecycle(generation, *, requested_mode):
    state = _normal_lifecycle_state(generation)
    fit = state.get("fit") or {}
    settings = _joint_layout_settings(fit.get("settings") or {})
    if requested_mode == "full_pool_optimized" and settings.get("adaptive_skills_mode") == "preserve_supported":
        settings["adaptive_skills_mode"] = requested_mode
    return {**state, "fit": {**fit, "settings": settings}}


def _compatible_warm_start(*, execution, target, projects, skills, settings, artifact, verify, diagnostics=None):
    """Authenticate prior same-application evidence before building a new fit."""
    from shutil import copyfile

    from database.tailoring_verification_manager import get_latest_tailoring_verification
    from resume_builder.docx_projects_skills_replacer import (
        TAILORED_RESUME_DIR, convert_docx_to_pdf_if_possible, count_pdf_pages,
    )
    from resume_builder.pdf_layout_geometry import measure_resume_layout
    from tailoring.b228_base_preservation import assess_normal_candidate, compare_native_evidence, recorded_approval_matches
    from tailoring.optimizer_quality_b233 import compatible_draft_reasons, compatible_search_policy_revision

    from tailoring.project_narrative_b239b import authenticated_quality, component_floors
    quality_mode = settings.get('adaptive_skills_mode') == 'full_pool_optimized' and settings.get('allow_bullet_fusion') is True
    def note(candidate, reasons):
        if diagnostics is not None:
            diagnostics.append({'generation_id':str(candidate.get('generation_id')), 'reasons':list(reasons)})
    app_id = int(target["application_id"])
    current = {**target, "projects": projects, "skills": skills}
    current["generation_settings"] = {**(target.get("generation_settings") or {}),
        "phase9f_f_normal_lifecycle": {**_normal_lifecycle_state(target),
                                      "fit": {"status": "completed", "settings": settings}}}
    prior = []
    for candidate in list_tailoring_generations(app_id):
        # Old drafts remain inspectable; no silent warm reuse across format policies.
        format_audit = (candidate.get("fit_result") or {}).get("b246_format_fidelity") or {}
        from resume_builder.source_template_fidelity_b246 import VERSION as source_format_version
        if format_audit.get("version") != source_format_version or format_audit.get("status") != "passed":
            note(candidate,["b246_format_revalidation_required"])
            continue
        reasons = compatible_draft_reasons(
            candidate, current,
            context_matches=_normal_generation_matches_context(execution=execution, generation=candidate),
            lifecycle=lambda row: _optimizer_compatible_lifecycle(
                row, requested_mode=settings.get("adaptive_skills_mode")
            ),
        )
        # A known search-version change alone can be retried as a new
        # document candidate. All context, source ranking, exact old receipt,
        # DOCX hash, native rerender, and current verification checks remain.
        if quality_mode and reasons == ['fit_setting:joint_optimization_policy']:
            previous_settings = (_optimizer_compatible_lifecycle(candidate, requested_mode=settings.get('adaptive_skills_mode')).get('fit') or {}).get('settings') or {}
            if compatible_search_policy_revision(previous_settings.get('joint_optimization_policy'),settings.get('joint_optimization_policy')):
                note(candidate,['b239b2_search_revision_reverification_required'])
                reasons=[]
        if reasons:
            note(candidate,reasons)
            print("[B2.33] Warm start rejected", str(candidate.get("generation_id"))[:8], reasons, flush=True)
            continue
        receipt = get_latest_tailoring_verification(app_id, candidate["generation_id"], read_only=True)
        if not receipt or receipt.get("approval_ready") is not True or not recorded_approval_matches(receipt, candidate):
            note(candidate,["approval_receipt_missing_or_not_current"])
            print("[B2.33] Warm start rejected", str(candidate.get("generation_id"))[:8], "approval_receipt_missing_or_not_current", flush=True)
            continue
        from tailoring.final_uniqueness_b249d import audit_fit

        if audit_fit(candidate.get("fit_result") or {})["status"] != "checked":
            note(candidate, ["current_achievement_uniqueness_requires_review"])
            continue
        decision = receipt["b228_base_preservation"]
        if decision.get("base_docx_sha256") == artifact["sha256"]:
            q = authenticated_quality(candidate.get('fit_result') or {}, decision.get('candidate_docx_sha256'),
                                      marginal_analysis=receipt.get("after_stable_analysis") or {}) if quality_mode else None
            prior.append((decision["after_score"], q if q is not None else (-999,)*5, candidate["generation_id"], candidate, receipt))
        else:
            note(candidate,['base_docx_sha256'])

    for _, _, source_id, candidate, receipt in sorted(prior, key=lambda item: item[:3], reverse=True):
        previous = deepcopy(candidate["fit_result"])
        copied = []
        try:
            TAILORED_RESUME_DIR.mkdir(parents=True, exist_ok=True)
            destination = TAILORED_RESUME_DIR / f"app_{app_id}_warm_{uuid.uuid4().hex}.docx"
            copied.append(destination)
            copyfile(previous["docx_path"], destination)
            if hashlib.sha256(destination.read_bytes()).hexdigest() != receipt["document_analysis"]["final_document_sha256"]:
                raise ValueError("Warm-start source changed after receipt authentication")
            if (not previous.get("fitting_input_fingerprint") or
                    (previous.get("fitting_input_snapshot") or {}).get("fitting_input_fingerprint") != previous["fitting_input_fingerprint"]):
                raise ValueError("Warm-start fitting snapshot is unavailable")
            pdf = convert_docx_to_pdf_if_possible(destination)
            if pdf is None:
                raise ValueError("Warm-start document could not be rendered")
            copied.append(pdf)
            if count_pdf_pages(pdf) != 1:
                raise ValueError("Warm-start document no longer fits one page")
            previous.update(docx_path=str(destination), pdf_path=str(pdf))
            categories = [line["category"] for line in previous["tailored_skills_used"]["skill_lines"]]
            previous["layout_geometry"] = measure_resume_layout(pdf, destination, skill_categories=categories)
            previous["generation_id"] = target["generation_id"]
            for key in ("b228_live_joint", "b228_base_preservation", "b230_native_render_cache", "b35_selected_space_path"):
                previous.pop(key, None)
            verification, raw_jd = verify(previous)
            decision = assess_normal_candidate(
                verification, {**current, "fit_result": previous}, raw_jd=raw_jd,
                base_sha256=artifact["sha256"], base_docx=artifact["artifact_bytes"],
            )
            prior_comparison = compare_native_evidence(
                receipt.get("after_stable_analysis") or {}, verification.get("after_stable_analysis") or {},
            )
            components_ok = not quality_mode or not component_floors(receipt.get('after_stable_analysis') or {}, receipt.get('after_stable_analysis') or {}, verification.get('after_stable_analysis') or {})
            if decision.get("eligible") is True and prior_comparison.get("status") in {"equivalent", "improved"} and components_ok:
                note(candidate,['accepted_reverified'])
                previous["optimizer_warm_start"] = {
                    "source_generation_id": source_id, "verified_score": decision["after_score"],
                }
                return previous
            note(candidate,["native_reverification_failed", str(prior_comparison.get("status")), "component_floor_passed:"+str(components_ok)])
        except (KeyError, OSError, TypeError, ValueError) as exc:
            note(candidate,["artifact_rejected",type(exc).__name__,str(exc)])
            print("[B2.33] Warm start artifact rejected", str(source_id)[:8], type(exc).__name__, str(exc), flush=True)
        for path in copied:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass  # An abandoned new output is not authority; never remove prior artifacts.
    return None


def _historical_native_page_matches(fit, *, digest, artifact):
    """Verify page geometry using exact recorded output or a disposable render."""
    from io import BytesIO
    from resume_builder.docx_projects_skills_replacer import convert_docx_to_pdf_if_possible
    from docx import Document
    from resume_builder.source_template_fidelity_b246 import audit_rendered_headers, inspect_source
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    path = Path(fit["docx_path"])
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != digest:
        return False
    recorded = fit.get("b228_live_joint") or {}
    saved_pdf = fit.get("pdf_path")
    if saved_pdf and recorded.get("adopted_docx_sha256") == digest and recorded.get("adopted_pdf_sha256"):
        pdf_bytes = Path(saved_pdf).read_bytes() if Path(saved_pdf).is_file() else b""
        if hashlib.sha256(pdf_bytes).hexdigest() == recorded["adopted_pdf_sha256"]:
            try:
                return len(PdfReader(BytesIO(pdf_bytes)).pages) == 1
            except PdfReadError:
                return False
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(prefix="historical_fit_") as temporary:
        document = Path(temporary) / f"history_{uuid.uuid4().hex}.docx"
        document.write_bytes(content)
        pdf = convert_docx_to_pdf_if_possible(document)
        if pdf is None:
            return False
        try:
            audit = audit_rendered_headers(
                document, pdf, fit.get("project_header_layout_used"),
                source=inspect_source(Document(BytesIO(artifact["artifact_bytes"]))),
            )
            return audit["status"] == "passed"
        finally:
            pdf.unlink(missing_ok=True)


def _retain_compatible_verified_draft(*, execution, saved, artifact, joint_progress):
    """Use the best eligible exact document without restoring search state."""
    from database.tailoring_verification_manager import get_latest_tailoring_verification
    from resume_builder.source_template_fidelity_b246 import VERSION as source_format_version
    from tailoring.b228_base_preservation import assess_normal_candidate, compare_native_evidence
    from tailoring.final_uniqueness_b249d import audit_fit
    from tailoring.historical_draft_protection_b237b import historical_draft_reasons, historical_preference
    from tailoring.phase8_verification import build_phase8_generation_snapshot_fingerprint
    from tailoring.phase9f_native_bonus_v312b220 import phase8_native_bonus, preserves_native_bonus
    from tailoring.phase9f_policy_transition_v312b215c import authenticate_final
    from tailoring.project_narrative_b239b import authenticated_quality
    from tailoring.stable_document_parity_b237a import METRICS, parity

    section = execution.get("section_scope") or {}
    if not (section.get("projects_addressable") and section.get("skills_addressable")):
        return None
    selected_settings = ((_normal_lifecycle_state(saved).get("fit") or {}).get("settings") or {})
    selected_mode = selected_settings.get("adaptive_skills_mode")
    quality_mode = selected_mode == "full_pool_optimized" and selected_settings.get("allow_bullet_fusion") is True
    prior = []
    for candidate in list_tailoring_generations(int(saved["application_id"])):
        reasons = historical_draft_reasons(
            candidate, saved,
            context_matches=_normal_generation_matches_context(execution=execution, generation=candidate),
            lifecycle=lambda row: _optimizer_compatible_lifecycle(row, requested_mode=selected_mode),
        )
        if reasons:
            print("[B2.37b] Historical draft rejected", str(candidate.get("generation_id"))[:8], reasons, flush=True)
            continue
        fit = candidate.get("fit_result") or {}
        format_audit = fit.get("b246_format_fidelity") or {}
        if format_audit.get("version") != source_format_version or format_audit.get("status") != "passed":
            print("[B2.46] Historical draft requires format revalidation", str(candidate.get("generation_id"))[:8], flush=True)
            continue
        receipt = get_latest_tailoring_verification(
            int(saved["application_id"]), str(candidate["generation_id"]), read_only=True,
        )
        if isinstance(receipt, dict):
            prior.append((candidate, receipt))
    if not prior:
        return None
    verifier = _normal_fit_verifier(execution=execution, artifact=artifact, target=saved,
                                   projects=saved.get("projects") or {}, skills=saved.get("skills") or {})
    verification, raw_jd = verifier(saved["fit_result"])
    current = assess_normal_candidate(verification, saved, raw_jd=raw_jd,
        base_sha256=artifact["sha256"], base_docx=artifact["artifact_bytes"])
    current_analysis = verification.get("after_stable_analysis") or {}
    current_q = authenticated_quality(saved["fit_result"], current.get("candidate_docx_sha256"),
                                      marginal_analysis=current_analysis) if quality_mode else None

    def bonus(receipt, fit):
        return phase8_native_bonus(receipt, raw_jd=raw_jd, final_path=Path(fit["docx_path"]),
                                   selected_base_sha256=artifact["sha256"])

    current_bonus = bonus(verification, saved["fit_result"])
    retained = []
    for candidate, receipt in prior:
        source_id = str(candidate["generation_id"])
        fit = candidate["fit_result"]
        try:
            # The prior receipt authorizes only these fitted bytes and this
            # generation. Current selection and approval are evaluated afresh.
            digest = hashlib.sha256(Path(fit["docx_path"]).read_bytes()).hexdigest()
            authenticate_final(
                generation=candidate, prior=receipt,
                snapshot_fingerprint=build_phase8_generation_snapshot_fingerprint(candidate),
                final_sha=digest,
            )
            base = receipt.get("starting_document_contract") or receipt.get("selected_base_bonus_binding") or {}
            if base.get("selected_base_docx_sha256") != artifact["sha256"] or audit_fit(fit)["status"] != "checked":
                continue
            old_analysis = receipt.get("after_stable_analysis") or {}
            if old_analysis.get("scoring_version") == current_analysis.get("scoring_version"):
                comparison = compare_native_evidence(current_analysis, old_analysis)
                if current.get("eligible") and comparison.get("status") not in {"equivalent", "improved"}:
                    print("[B2.37b] Historical draft held", source_id[:8], comparison.get("reason"), flush=True)
                    continue
            old_verifier = _normal_fit_verifier(execution=execution, artifact=artifact, target=candidate,
                projects=candidate.get("projects") or {}, skills=candidate.get("skills") or {})
            fresh, fresh_jd = old_verifier(candidate["fit_result"])
            fresh_decision = assess_normal_candidate(fresh, candidate, raw_jd=fresh_jd,
                base_sha256=artifact["sha256"], base_docx=artifact["artifact_bytes"])
            fresh_analysis = fresh.get("after_stable_analysis") or {}
            if (fresh_decision.get("candidate_docx_sha256") != digest
                    or (old_analysis.get("scoring_version") == fresh_analysis.get("scoring_version")
                        and parity(old_analysis, fresh_analysis)["status"] != "matched")):
                print("[B2.37b] Historical draft held", source_id[:8], "receipt_reverification_mismatch", flush=True)
                continue
            display = fresh.get("technology_display_audit") or {}
            if (display.get("document_sha256") != digest or display.get("duplicates")
                    or display.get("category_observations")
                    or not preserves_native_bonus(current_bonus, bonus(fresh, fit))):
                print("[B2.37b] Historical draft held", source_id[:8], "technology_or_bonus_floor", flush=True)
                continue
            q = authenticated_quality(fit, digest, marginal_analysis=current_analysis) if quality_mode else None
            reason = historical_preference(fresh_decision, current, fresh_analysis, current_analysis,
                compare_native_evidence(current_analysis, fresh_analysis), q, current_q, quality_mode=quality_mode)
            if reason.startswith("retain_"):
                retained.append((candidate, digest, tuple(fresh_analysis[k] for k in METRICS),
                                 q if q is not None else (-999,)*5, reason))
            else:
                print("[B2.37b] Historical draft held", source_id[:8], reason, flush=True)
        except (KeyError, OSError, TypeError, ValueError) as exc:
            print("[B2.37b] Historical draft held", source_id[:8], type(exc).__name__, str(exc), flush=True)
    for candidate, digest, _, _, reason in sorted(
            retained, key=lambda item: (item[2], item[3], str(item[0]["generation_id"])), reverse=True):
        try:
            if not _historical_native_page_matches(candidate["fit_result"], digest=digest, artifact=artifact):
                continue
        except (KeyError, OSError, TypeError, ValueError) as exc:
            print("[B2.37b] Historical page proof unavailable", type(exc).__name__, str(exc), flush=True)
            continue
        message = ("B2.37b: retained freshly reverified compatible draft " + str(candidate["generation_id"])[:8]
                   + " (" + reason + "; new draft " + str(saved["generation_id"])[:8] + " saved for review).")
        print(message, flush=True)
        if joint_progress is not None:
            try:
                joint_progress(message)
            except Exception:
                pass
        return candidate
    return None


def _run_phase9f_normal_fit(
    *,
    application_id: int,
    generation_id: str,
    actor_label: str = "Local user",
    fit_writer: Callable[..., dict[str, Any]] = generate_tailored_resume_copy_fit_one_page,
    fit_settings: dict[str, Any] | None = None,
    joint_progress: Callable[[str], None] | None = None,
    cancel_requested: Callable[[], bool] | None = None,
    bypass_evidence_cache: bool = False,
) -> dict[str, Any]:
    """Fit one completed normal F generation without rerunning paid stages."""
    from tailoring.fit_execution_control import FitExecutionControl

    fit_control = FitExecutionControl(cancel_requested=cancel_requested)
    fit_control.check()
    prepared_result = prepare_or_reuse_phase9f_tailoring_execution(
        application_id=int(application_id), actor_label=actor_label
    )
    execution = prepared_result["execution"]
    if not is_phase9f_normal_lifecycle_execution(execution):
        raise Phase9FFExecutionError(
            "This historical Phase 9F-F execution cannot use the new normal fit lifecycle.",
            code="legacy_private_execution_not_adoptable",
            stage="normal_fit",
        )
    generation = get_tailoring_generation(int(application_id), str(generation_id))
    if generation is None or not _normal_generation_matches_context(
        execution=execution, generation=generation
    ):
        raise Phase9FFExecutionError(
            "The selected normal résumé generation does not belong to this frozen Phase 9F-F context.",
            code="normal_generation_context_mismatch",
            stage="normal_fit",
        )
    if not _normal_generation_is_complete(generation):
        raise Phase9FFExecutionError(
            "Projects and Skills must complete before Build and Fit.",
            code="normal_generation_incomplete",
            stage="normal_fit",
        )
    projects = deepcopy(generation.get("projects") or {})
    skills = deepcopy(generation.get("skills") or {})
    if not projects or not skills:
        raise Phase9FFExecutionError(
            "The completed normal generation is missing Projects or Skills output.",
            code="normal_generation_output_missing",
            stage="normal_fit",
        )
    canonical_fit = _canonical_fit_settings(fit_settings)
    lifecycle = _normal_lifecycle_state(generation)
    if "adaptive_projects_mode" in canonical_fit:
        if not bool((execution.get("section_scope") or {}).get("projects_addressable")):
            if canonical_fit["adaptive_projects_mode"] != "legacy":
                raise Phase9FFExecutionError(
                    "Cannot change Projects when the Phase 9F section is locked.",
                    code="adaptive_projects_section_locked", stage="normal_fit",
                )
        else:
            try:
                projects = apply_adaptive_project_selection(
                    projects,
                    mode=canonical_fit["adaptive_projects_mode"],
                    selected_keys=canonical_fit["adaptive_project_keys"],
                    resume_profile=((prepared_result["prepared"].get("baseline_report") or {}).get("resume_profile") or {}),
                    skills=skills,
                    analysis=((prepared_result["prepared"].get("baseline_report") or {}).get("stable_analysis") or {}),
                )
            except ValueError as exc:
                raise Phase9FFExecutionError(
                    str(exc), code="adaptive_projects_invalid", stage="normal_fit"
                ) from exc
    # Portfolio preparation can change the selected Projects slate.
    v312b11_normal_portfolio_fit_active = bool(
        canonical_fit.get("adaptive_projects_mode") == "portfolio_quality"
        and (execution.get("section_scope") or {}).get("projects_addressable")
    )
    if v312b11_normal_portfolio_fit_active:
        from tailoring.portfolio_quality_v312b1 import improve_portfolio_fit_input
        projects = improve_portfolio_fit_input(
            projects, mode="portfolio_quality", stage="caller"
        )
    if "adaptive_skills_mode" in canonical_fit:
        if not bool((execution.get("section_scope") or {}).get("skills_addressable")):
            if canonical_fit["adaptive_skills_mode"] != "legacy":
                raise Phase9FFExecutionError(
                    "Cannot change Skills when the Phase 9F section is locked.",
                    code="adaptive_skills_section_locked", stage="normal_fit",
                )
        else:
            try:
                skills = apply_adaptive_skill_selection(
                    skills,
                    mode=canonical_fit["adaptive_skills_mode"],
                    selected_keys=canonical_fit["adaptive_skill_keys"],
                    fit_projects=projects,
                    fit_max_projects=(int((lifecycle.get("settings") or {}).get("max_projects") or 1)
                                      if (execution.get("section_scope") or {}).get("projects_addressable") else None),
                    stable_analysis=(prepared_result["prepared"].get("baseline_report") or {}).get("stable_analysis"),
                    allow_skills_compaction=bool(canonical_fit.get("allow_skills_compaction")),
                )
            except ValueError as exc:
                raise Phase9FFExecutionError(
                    str(exc), code="adaptive_skills_invalid", stage="normal_fit"
                ) from exc
    v312b11_effective_render_policy = (
        PHASE9F_F_NORMAL_FIT_RENDER_POLICY_VERSION + "+v312b142-timing-order-fixed+v312b15-candidate-cow+v312b16-lazy-path"
        if v312b11_normal_portfolio_fit_active
        else PHASE9F_F_NORMAL_FIT_RENDER_POLICY_VERSION
    )
    if (skills.get("adaptive_fit_selection") or {}).get("rendered_selection_policy_version"):
        from resume_builder.adaptive_skill_restoration import VERSION as adaptive_restoration_version
        v312b11_effective_render_policy += "+" + adaptive_restoration_version
    native_selection_enabled = fit_writer is generate_tailored_resume_copy_fit_one_page
    if native_selection_enabled:
        from tailoring.b228_base_preservation import VERSION as base_preservation_version

        from tailoring.phase9f_prefit_dedupe_v39 import VERSION as dedupe_version

        v312b11_effective_render_policy += "+" + base_preservation_version + "+" + dedupe_version + "+optimizer-recovery-v1+b233-evidence-first-v1+b234-native-consolidation-v1+b235-canonical-achievement-v1+b236-project-narrative-v1+b236a-narrative-car-v1+b239b-general-project-narrative-v1+b239b1-quality-preservation-v1+b239b2-compact-narrative-v1"
    if native_selection_enabled:
        from resume_builder.source_template_fidelity_b246 import VERSION as source_format_version
        v312b11_effective_render_policy += "+" + source_format_version + "+p3c2d1b-native-reduction-protection-v1"
    fit_input_fingerprint = build_phase9f_normal_fit_input_fingerprint(
        lifecycle=lifecycle,
        projects=projects,
        skills=skills,
        canonical_fit_settings=canonical_fit,
        source_artifact=(execution.get("source_artifact") or {}),
        section_scope_fingerprint=str(
            execution.get("section_scope_fingerprint") or ""
        ),
    )
    prior_fit = lifecycle.get("fit") or {}
    # V3.9: do not silently reuse pre-deduplication fitted documents.
    if (prior_fit.get("status") == "completed" and
            not isinstance((generation.get("fit_result") or {}).get("v310_lead_intro"), dict)
            and not (generation.get("fit_result") or {}).get("retained_selected_base")):
        prior_fit = {}  # Preserve old file; the existing branch creates a new fitted draft.
    prior_campaign = (((generation.get("fit_result") or {}).get("b228_live_joint") or {}).get("campaign") or {})
    resume_requested = (
        native_selection_enabled and canonical_fit.get("joint_screening_mode") == "complete"
        and prior_campaign.get("stop_reason") in {"render_budget_exhausted", "elapsed_time_budget_exhausted"}
        and (prior_campaign.get("unexplored_shortlist_count") or 0) > 0
    )
    if (
        not resume_requested
        and prior_fit.get("status") == "completed"
        and prior_fit.get("input_fingerprint") == fit_input_fingerprint
        and prior_fit.get("render_policy_version")
        == v312b11_effective_render_policy
        and isinstance(generation.get("fit_result"), dict)
        and (not native_selection_enabled or _current_unique_fit(generation["fit_result"]))
    ):
        return {
            "execution": execution,
            "generation": generation,
            "fit_result": deepcopy(generation["fit_result"]),
            "cache_status": "exact_normal_fit_reused",
        }

    from tailoring.quality_cache_inspector_b2550f import fit_policy_identity

    quality_policy_manifest = fit_policy_identity()
    target = generation
    if generation.get("status") == "approved" or isinstance(generation.get("fit_result"), dict):
        target = restore_tailoring_generation_as_draft(
            application_id=int(application_id),
            source_generation_id=str(generation["generation_id"]),
            new_generation_id=uuid.uuid4().hex,
        )
        lifecycle = _normal_lifecycle_state(target)
        lifecycle["fit"] = {
            "status": "not_started",
            "cloned_from_generation_id": str(generation["generation_id"]),
        }
    target_settings = deepcopy(target.get("generation_settings") or {})
    lifecycle = _normal_lifecycle_state(target)
    lifecycle["fit"] = {
        "status": "requested",
        "input_fingerprint": fit_input_fingerprint,
        "quality_policy_identity": quality_policy_manifest,
        "settings": deepcopy(canonical_fit),
        "fitting_search_algorithm_version": (
            PHASE6C_SEARCH_ALGORITHM_VERSION
        ),
        "render_policy_version": v312b11_effective_render_policy,
    }
    target_settings["phase9f_f_normal_lifecycle"] = lifecycle
    generation_input_fingerprint = str(lifecycle.get("generation_input_fingerprint") or "")
    _save_normal_generation(
        application_id=application_id,
        generation_id=str(target["generation_id"]),
        settings=target_settings,
        generation_input_fingerprint=generation_input_fingerprint,
        projects=projects,
        skills=skills,
        base_content_fingerprint=str(
            (lifecycle.get("content_identity") or {}).get("base_content_fingerprint") or ""
        ),
        content_fingerprint=str(
            (lifecycle.get("content_identity") or {}).get("content_fingerprint") or ""
        ),
        content_changed=True,
    )
    _record_normal_generation_event(
        execution=execution,
        event_type="normal_fit_requested",
        actor_label=actor_label,
        details={
            "generation_id": str(target["generation_id"]),
            "fit_input_fingerprint": fit_input_fingerprint,
        },
    )
    prepared = prepared_result["prepared"]
    artifact = _resolve_prepared_source_artifact(
        decision=prepared["decision"],
        confirmation=prepared["confirmation"],
        expected_identity=execution.get("source_artifact") or {},
    )
    from resume_builder.native_render_cache_b230 import begin_render_cache, end_render_cache
    source_path, temporary = _materialise_exact_source_docx(artifact)
    native_render_cache, native_render_cache_token = begin_render_cache(
        application_id, enabled=native_selection_enabled,
    )
    try:
        generation_values = lifecycle.get("settings") or {}
        fit_max_bullets = resolve_effective_fitting_bullet_ceiling(
            projects,
            configured_max_bullets_per_project=int(generation_values.get("max_bullets") or 1),
        )
        if generation_values.get("bullet_allocation_mode") == "all_canonical_before_fitting":
            fit_max_bullets = max(
                fit_max_bullets,
                *[
                    len(project.get("draft_bullets") or [])
                    for project in (projects.get("recommended_projects") or [])
                    if isinstance(project, dict)
                ],
            )
        fitter_projects = deepcopy(projects)
        base_witness_protection = []
        quality_resume_profile = None
        quality_analysis = None
        frozen_quality_report = None
        frozen_quality_contract = None
        if not target_settings.get("jd_rephrase_preview"):
            frozen_quality_report = _prepare_frozen_phase8_context(execution)[
                "baseline_report"
            ]
            if not (frozen_quality_report.get("meta") or {}).get(
                "document_analysis"
            ):
                from tailoring.phase9f_v364_document_reverify import (
                    build_frozen_selected_base_document_report,
                )

                frozen_quality_report, frozen_quality_contract = build_frozen_selected_base_document_report(
                    baseline_report=frozen_quality_report,
                    jd_text=str(frozen_quality_report.get("raw_jd_text") or ""),
                    source_artifact=artifact,
                )
            quality_resume_profile = deepcopy(
                frozen_quality_report.get("resume_profile") or {}
            )
            quality_analysis = deepcopy(
                frozen_quality_report.get("stable_analysis") or {}
            )
        if (native_selection_enabled and canonical_fit.get("adaptive_skills_mode") == "full_pool_optimized"
                and (execution.get("section_scope") or {}).get("projects_addressable")
                and canonical_fit.get("adaptive_projects_mode") != "manual"
                and not target_settings.get("jd_rephrase_preview")):
            from tailoring.optimizer_quality_b233 import protect_base_witnesses
            from tailoring.phase9f_scoring_policy_registry_v312b2190 import NATIVE_POLICY_ACTIVE
            if NATIVE_POLICY_ACTIVE:
                from tailoring.technical_metadata_refresh_p3c2c2 import refresh_projects
                fitter_projects = refresh_projects(
                    fitter_projects, quality_analysis or {}
                )
            fitter_projects, base_witness_protection = protect_base_witnesses(
                fitter_projects, quality_analysis or {},
            )
        prepared_input = prepare_fitting_input_snapshot(
            saved_resume_docx_path=source_path,
            tailored_projects=deepcopy(fitter_projects),
            tailored_skills=deepcopy(skills),
            max_projects=int(generation_values.get("max_projects") or 1),
            max_bullets_per_project=fit_max_bullets,
            spacing_mode=canonical_fit["spacing_mode"],
            project_spacing_pt=canonical_fit["project_spacing_pt"],
            after_projects_spacing_pt=canonical_fit["after_projects_spacing_pt"],
            blank_lines_between_projects=canonical_fit["blank_lines_between_projects"],
            blank_lines_after_projects=canonical_fit["blank_lines_after_projects"],
            add_spacing_before_first_project=canonical_fit["add_spacing_before_first_project"],
            use_compact_before_delete=canonical_fit["use_compact_before_delete"],
            allow_bullet_fusion=canonical_fit["allow_bullet_fusion"],
            prefer_balanced_bullets=canonical_fit["prefer_balanced_bullets"],
            allow_skills_compaction=canonical_fit["allow_skills_compaction"],
            minimum_total_skills=canonical_fit["minimum_total_skills"],
            lock_projects=not bool((execution.get("section_scope") or {}).get("projects_addressable")),
            lock_skills=not bool((execution.get("section_scope") or {}).get("skills_addressable")),
            page_density_mode=canonical_fit["page_density_mode"],
            allow_margin_compaction=canonical_fit["allow_margin_compaction"],
            project_header_layout=canonical_fit["project_header_layout"],
            project_metadata_style=canonical_fit["project_metadata_style"],
            source_artifact_identity=deepcopy(execution.get("source_artifact") or {}),
            quality_analysis=quality_analysis,
            quality_resume_profile=quality_resume_profile,
        )
        fitting_input_snapshot = deepcopy(
            prepared_input.fitting_input_snapshot
        )
        fitting_input_fingerprint = str(
            fitting_input_snapshot["fitting_input_fingerprint"]
        )
        lifecycle["fit"] = {
            "status": "requested",
            "input_fingerprint": fit_input_fingerprint,
            "quality_policy_identity": quality_policy_manifest,
            "fitting_input_fingerprint": fitting_input_fingerprint,
            "fitting_input_snapshot": fitting_input_snapshot,
            "settings": deepcopy(canonical_fit),
            "fitting_search_algorithm_version": (
                PHASE6C_SEARCH_ALGORITHM_VERSION
            ),
            "render_policy_version": v312b11_effective_render_policy,
        }
        target_settings["phase9f_f_normal_lifecycle"] = lifecycle
        _save_normal_generation(
            application_id=application_id,
            generation_id=str(target["generation_id"]),
            settings=target_settings,
            generation_input_fingerprint=generation_input_fingerprint,
            projects=projects,
            skills=skills,
            base_content_fingerprint=str((lifecycle.get("content_identity") or {}).get("base_content_fingerprint") or ""),
            content_fingerprint=str((lifecycle.get("content_identity") or {}).get("content_fingerprint") or ""),
            content_changed=True,
        )
        _record_normal_generation_event(
            execution=execution,
            event_type="normal_fit_input_prepared",
            actor_label=actor_label,
            details={
                "generation_id": str(target["generation_id"]),
                "fit_input_fingerprint": fit_input_fingerprint,
                "fitting_input_fingerprint": fitting_input_fingerprint,
            },
        )
        fitter_payload = {
            "saved_resume_docx_path": source_path,
            "tailored_projects": deepcopy(fitter_projects),
            "tailored_skills": deepcopy(skills),
            "application_id": int(application_id),
            "max_projects": int(generation_values.get("max_projects") or 1),
            "max_bullets_per_project": fit_max_bullets,
            "spacing_mode": canonical_fit["spacing_mode"],
            "project_spacing_pt": canonical_fit["project_spacing_pt"],
            "after_projects_spacing_pt": canonical_fit["after_projects_spacing_pt"],
            "blank_lines_between_projects": canonical_fit["blank_lines_between_projects"],
            "blank_lines_after_projects": canonical_fit["blank_lines_after_projects"],
            "add_spacing_before_first_project": canonical_fit["add_spacing_before_first_project"],
            "use_compact_before_delete": canonical_fit["use_compact_before_delete"],
            "allow_bullet_fusion": canonical_fit["allow_bullet_fusion"],
            "prefer_balanced_bullets": canonical_fit["prefer_balanced_bullets"],
            "allow_skills_compaction": canonical_fit["allow_skills_compaction"],
            "minimum_total_skills": canonical_fit["minimum_total_skills"],
            "lock_projects": not bool((execution.get("section_scope") or {}).get("projects_addressable")),
            "lock_skills": not bool((execution.get("section_scope") or {}).get("skills_addressable")),
            "page_density_mode": canonical_fit["page_density_mode"],
            "allow_margin_compaction": canonical_fit["allow_margin_compaction"],
            "project_header_layout": canonical_fit["project_header_layout"],
            "project_metadata_style": canonical_fit["project_metadata_style"],
            "generation_id": str(target["generation_id"]),
            **({"quality_resume_profile": quality_resume_profile}
               if isinstance(quality_resume_profile, dict) else {}),
            **({"quality_analysis": quality_analysis}
               if isinstance(quality_analysis, dict) else {}),
            "source_artifact_identity": deepcopy(
                execution.get("source_artifact") or {}
            ),
        }
        verify_normal_fit = _normal_fit_verifier(
            execution=execution, artifact=artifact, target=target, projects=projects, skills=skills,
        )
        def render_exact_slate(alternative_projects, alternative_skills, header_layout, density_mode="none", *, control=None):
            if control is not None:
                control.check()
            if header_layout != prepared_input.active_project_header_layout:
                raise ValueError("b246_project_header_layout_locked")
            if not fitter_payload["lock_skills"]:
                from tailoring.technology_display import skills_payload

                alternative_skills = skills_payload(alternative_skills)
            payload = deepcopy(fitter_payload)
            payload.update(tailored_projects=deepcopy(alternative_projects),
                           tailored_skills=deepcopy(alternative_skills),
                           lock_projects=True, lock_skills=True,
                           page_density_mode=density_mode, allow_margin_compaction=False,
                           project_header_layout=header_layout)
            prep = prepare_fitting_input_snapshot(**{
                name: deepcopy(value) for name, value in payload.items()
                if name in inspect.signature(prepare_fitting_input_snapshot).parameters
            })
            if control is not None:
                control.check()
                payload["control"] = control
            rendered = deepcopy(fit_writer(**_fitter_kwargs_with_prepared_input(fit_writer, payload, prep)))
            if control is not None:
                control.check()
            if rendered.get("fit_status") == "verification_failed":
                return rendered
            snapshot = deepcopy(prep.fitting_input_snapshot)
            rendered["fitting_input_snapshot"] = snapshot
            rendered["fitting_input_fingerprint"] = str(snapshot["fitting_input_fingerprint"])
            from tailoring.portfolio_quality_v312b1 import audit_fitted_portfolio_docx

            rendered["portfolio_quality_b1_final_audit"] = audit_fitted_portfolio_docx(rendered)
            return rendered

        try:
            import time as _v312b141_time
            v312b141_fit_started = _v312b141_time.perf_counter()
            warm_fit = None
            warm_diagnostics = []
            if (
                native_selection_enabled and canonical_fit.get("joint_screening_mode") == "complete"
                and not fitter_payload["lock_projects"] and not fitter_payload["lock_skills"]
                and not target_settings.get("jd_rephrase_preview")
                and canonical_fit.get("adaptive_skills_mode") in {"preserve_supported", "full_pool_optimized"}
            ):
                try:
                    warm_fit = _compatible_warm_start(
                        execution=execution, target=target, projects=projects, skills=skills,
                        settings=canonical_fit, artifact=artifact, verify=verify_normal_fit, diagnostics=warm_diagnostics,
                    )
                except (OSError, ValueError, sqlite3.Error) as exc:
                    warm_diagnostics.append({"reasons":["warm_start_unavailable",type(exc).__name__,str(exc)]})
                    warm_fit = None
            fit_control.check()
            if warm_fit is None:
                initial_payload = dict(fitter_payload)
                if native_selection_enabled and cancel_requested is not None:
                    initial_payload["control"] = fit_control
                fit_result = deepcopy(fit_writer(**_fitter_kwargs_with_prepared_input(
                    fit_writer, initial_payload, prepared_input,
                )))
            else:
                fit_result = warm_fit
                fitting_input_snapshot = deepcopy(warm_fit["fitting_input_snapshot"])
                fitting_input_fingerprint = str(warm_fit["fitting_input_fingerprint"])
            v312b141_incumbent_fit_elapsed = round(_v312b141_time.perf_counter()-v312b141_fit_started,3)
            fit_result["fitting_input_snapshot"] = deepcopy(
                fitting_input_snapshot
            )
            # An exact-slate render locks the writer, not the user's editing scope.
            # Resolve confirmed duplicates before the optimizer measures free space.
            uniqueness = None
            uniqueness_checked_fit = None
            projects_locked_for_repair = (
                fitter_payload["lock_projects"] or bool(target_settings.get("jd_rephrase_preview"))
                or canonical_fit.get("adaptive_projects_mode") == "manual"
            )
            if native_selection_enabled:
                from tailoring.final_uniqueness_b249d import audit_fit
                from tailoring.phase9f_native_bonus_v312b220 import phase8_native_bonus
                from tailoring.phase9f_prefit_dedupe_v39 import repair_fitted_projects

                def repair_uniqueness(incumbent):
                    def native_bonus(verification, candidate, jd):
                        return phase8_native_bonus(verification, raw_jd=jd, final_path=Path(candidate["docx_path"]),
                                                  selected_base_sha256=artifact["sha256"])

                    return repair_fitted_projects(
                        incumbent, prepared_projects=prepared_input.working_projects,
                        locked=projects_locked_for_repair, render=render_exact_slate, verify=verify_normal_fit,
                        allow_consolidation=canonical_fit.get("allow_bullet_fusion", True), bonus=native_bonus,
                    )

            # B1.4: real source-grounded Portfolio reallocation with a full
            # independent native Phase 8 gate. Never replace the incumbent if
            # exact DOCX, one-page or Required/Core verification is unavailable.
            accepted_manual_wording = bool(target_settings.get("jd_rephrase_preview"))
            v312b14_native_guarded_swap_active = bool(
                not accepted_manual_wording
                and warm_fit is None
                and v312b11_normal_portfolio_fit_active
                and fit_writer is generate_tailored_resume_copy_fit_one_page
                and isinstance(projects, dict)
                and projects.get("portfolio_quality_b1_active")
                    == "portfolio-quality-v312b1-fit-input-marginal-v1"
            )
            if v312b14_native_guarded_swap_active:
                from tailoring.portfolio_quality_v312b141 import compare_and_select
                from tailoring.portfolio_quality_v312b1 import audit_fitted_portfolio_docx
                try:
                    fit_result["portfolio_quality_b1_final_audit"] = audit_fitted_portfolio_docx(fit_result)
                    def _v312b14_render(alternative_projects, alternative_skills=None):
                        alternative_payload = deepcopy(fitter_payload)
                        alternative_payload["tailored_projects"] = deepcopy(alternative_projects)
                        if alternative_skills is not None:
                            alternative_payload.update(
                                tailored_skills=deepcopy(alternative_skills),
                                lock_projects=True, lock_skills=True,
                                page_density_mode="none", allow_margin_compaction=False,
                                project_header_layout=fit_result["project_header_layout_used"],
                            )
                        preparation_signature = inspect.signature(prepare_fitting_input_snapshot)
                        alternative_input = prepare_fitting_input_snapshot(**{
                            name: deepcopy(value)
                            for name, value in alternative_payload.items()
                            if name in preparation_signature.parameters
                        })
                        rendered = deepcopy(fit_writer(**_fitter_kwargs_with_prepared_input(
                            fit_writer, alternative_payload, alternative_input
                        )))
                        snap = deepcopy(alternative_input.fitting_input_snapshot)
                        rendered["fitting_input_snapshot"] = snap
                        rendered["fitting_input_fingerprint"] = str(snap["fitting_input_fingerprint"])
                        rendered["portfolio_quality_b1_final_audit"] = audit_fitted_portfolio_docx(rendered)
                        return rendered
                    def _v312b14_verify(candidate_fit):
                        return verify_normal_fit(candidate_fit)[0]

                    chosen, b14_audit = compare_and_select(
                        source_projects=projects, incumbent_fit=fit_result,
                        render=_v312b14_render, verify=_v312b14_verify, limit=1,
                    )
                    b14_audit["incumbent_fit_elapsed_seconds"] = v312b141_incumbent_fit_elapsed
                    b14_audit["fit_and_compare_elapsed_seconds"] = round(
                        _v312b141_time.perf_counter()-v312b141_fit_started,3)
                    fit_result = deepcopy(chosen)
                    fit_result["portfolio_quality_b14_final_audit"] = b14_audit
                    fit_result["portfolio_quality_b141_final_audit"] = deepcopy(b14_audit)
                    if b14_audit.get("status") == "SELECTED_NATIVE_SAFE_DEPTH_IMPROVEMENT":
                        fitting_input_snapshot = deepcopy(fit_result["fitting_input_snapshot"])
                        fitting_input_fingerprint = str(fit_result["fitting_input_fingerprint"])
                    if canonical_fit.get("review_joint_skill_bullet_refinement"):
                        from tailoring.portfolio_quality_v312b14 import review_skill_bullet_refinements
                        if (not fitter_payload.get("lock_projects") and not fitter_payload.get("lock_skills")
                                and canonical_fit.get("allow_skills_compaction")
                                and not fit_result.get("margin_compaction_used")
                                and fit_result.get("fit_one_page")):
                            try:
                                fit_result["joint_skill_bullet_review"] = review_skill_bullet_refinements(
                                    source_projects=projects, incumbent_fit=fit_result,
                                    render=_v312b14_render, verify=_v312b14_verify,
                                )
                            except (OSError, ValueError, RuntimeError, KeyError, TypeError) as joint_error:
                                fit_result["joint_skill_bullet_review"] = {
                                    "status": "hold_incumbent",
                                    "stop_reason": "native_review_failed_" + type(joint_error).__name__,
                                }
                except Exception as b14_error:
                    # B1.4 must never invalidate an otherwise successful incumbent.
                    fit_result["portfolio_quality_b14_final_audit"] = {
                        "version": "portfolio-quality-v312b14-guarded-native-cross-project-swap-v1",
                        "status": "HOLD_INCUMBENT",
                        "reason": "B14_EXCEPTION_" + type(b14_error).__name__,
                        "native_score_checked": False,
                        "required_core_checked": False,
                        "no_approval_or_scorer_changes": True,
                    }
                    fit_result["portfolio_quality_b141_final_audit"] = deepcopy(fit_result["portfolio_quality_b14_final_audit"])
            # B2.28d6: explicit live refinement before the normal fit is saved.
            # The exact winning snapshot travels with the winning document.
            if native_selection_enabled and audit_fit(fit_result)["status"] == "confirmed_duplicates":
                incumbent = fit_result
                fit_result, uniqueness = repair_uniqueness(incumbent)
                if fit_result is not incumbent:
                    fitting_input_snapshot = deepcopy(fit_result["fitting_input_snapshot"])
                    fitting_input_fingerprint = str(fit_result["fitting_input_fingerprint"])
                uniqueness_checked_fit = fit_result

            if canonical_fit.get("joint_optimization_effort"):
                from tailoring.b228_live_joint import run_live_joint
                from tailoring.portfolio_quality_v312b1 import audit_fitted_portfolio_docx
                from tailoring.phase9f_native_bonus_v312b220 import phase8_native_bonus
                joint_effort = canonical_fit["joint_optimization_effort"]
                if not native_selection_enabled:
                    fit_result["b228_live_joint"] = {"effort": joint_effort, "status": "hold_incumbent",
                                                     "reason": "normal_native_writer_required", "adopted": False}
                else:
                    # B14 already performs this audit; refresh it against the actual incumbent.
                    try:
                        fit_result["portfolio_quality_b1_final_audit"] = audit_fitted_portfolio_docx(fit_result)
                    except Exception as audit_error:
                        fit_result["portfolio_quality_b1_final_audit"] = {"status": "HOLD_DOCX_AUDIT_EXCEPTION", "reason": type(audit_error).__name__}
                    joint_jd = ""
                    from tailoring.optimizer_candidate_keyword_cache import CandidateKeywordCache
                    candidate_keyword_cache = (None if bypass_evidence_cache
                                               else CandidateKeywordCache.for_workspace(base_manager.DB_PATH))

                    def _b228_live_verify(candidate, *, control=None):
                        from tailoring.phase8_auto_verification import phase8_verification_is_current

                        nonlocal joint_jd
                        with candidate_keyword_cache.trial() if candidate_keyword_cache is not None else nullcontext():
                            if candidate_keyword_cache is None:
                                verification, joint_jd = verify_normal_fit(candidate)
                            else:
                                verification, joint_jd = verify_normal_fit(
                                    candidate, candidate_keyword_cache=candidate_keyword_cache, control=control)
                            simulated = {**target, "projects": projects, "skills": skills, "fit_result": candidate}
                            if (candidate.get("generation_id") != target["generation_id"]
                                    or verification.get("generation_id") != target["generation_id"]
                                    or verification.get("application_id") != target["application_id"]
                                    or not phase8_verification_is_current(verification, simulated)):
                                raise ValueError("live_phase8_document_identity_failed")
                            if control is not None:
                                control.check()
                        return verification
                    def _b228_live_bonus(verification, candidate):
                        return phase8_native_bonus(verification,
                            raw_jd=joint_jd,
                            final_path=Path(candidate["docx_path"]),
                            selected_base_sha256=(execution.get("source_artifact") or {}).get("sha256"))
                    # Use requested layout controls and effective fitting ceiling, not
                    # the candidate's temporary locks as the user's section policy.
                    fit_control.check()
                    joint_settings = {**fitter_payload, **canonical_fit, "cancel_requested": cancel_requested,
                                      "joint_controlled_render": True}
                    if candidate_keyword_cache is not None:
                        joint_settings["joint_controlled_verify"] = True
                    # No layout-and-content exchange may implicitly override Auto.
                    joint_settings["project_header_layout"] = prepared_input.active_project_header_layout
                    if accepted_manual_wording:
                        joint_settings["lock_projects"] = True
                    source_pool_error = None
                    evidence_cache = None
                    attempted_evidence_cache = False
                    complete_search = joint_settings.get("joint_screening_mode") == "complete"
                    if ((complete_search or joint_settings["page_density_mode"] != "none")
                            and not joint_settings.get("lock_projects") and not joint_settings.get("lock_skills")
                            and canonical_fit.get("adaptive_projects_mode") != "manual"
                            and canonical_fit.get("adaptive_skills_mode") != "manual"
                            and canonical_fit.get("allow_skills_compaction")):
                        from tailoring.b228h_evidence_pool import build_source_pool

                        low_confidence = projects.get("low_confidence_selection") or {}
                        joint_settings["allow_joint_project_substitution"] = not (
                            low_confidence.get("selection_source") == "user_override"
                            or canonical_fit.get("adaptive_projects_mode") == "preserve_generated")
                        try:
                            from tailoring.evidence_intelligence_cache import EvidenceIntelligenceCache

                            evidence_pool = _normal_generation_evidence_pool(execution=execution)
                            if not bypass_evidence_cache:
                                attempted_evidence_cache = True
                                evidence_cache = EvidenceIntelligenceCache.for_workspace(base_manager.DB_PATH)
                            with evidence_cache.execution() if evidence_cache is not None else nullcontext():
                                joint_settings["joint_source_pool"] = build_source_pool(
                                    base_path=source_path, base_sha256=artifact["sha256"],
                                    resume_profile=(prepared.get("baseline_report") or {}).get("resume_profile") or {},
                                    evidence_items=evidence_pool["rows"], evidence_cache=evidence_cache,
                                    control=fit_control,
                                )
                        except (OSError, ValueError, TypeError, KeyError, Phase9FFExecutionError) as exc:
                            source_pool_error = str(exc)
                    if native_render_cache is not None and joint_settings.get("joint_source_pool"):
                        try:
                            from resume_builder.docx_projects_skills_replacer import _find_libreoffice_executable
                            from resume_builder.native_render_cache_b230 import package_identity
                            from tailoring.b228h_candidate_search import VERSION as candidate_search_version, signature
                            from tailoring.job_match_ab_analysis import current_ab_identity
                            from tailoring.optimizer_search_checkpoint import SearchCheckpoint, checkpoint_identity
                            from tailoring.phase9f_prefit_dedupe_v39 import VERSION as current_dedupe_version

                            render_key = native_render_cache.key(source_path, _find_libreoffice_executable())
                            incumbent_package = package_identity(fit_result["docx_path"])
                            if render_key and incumbent_package:
                                input_id = build_phase9f_normal_fit_input_fingerprint(
                                    lifecycle=lifecycle, projects=projects, skills=skills,
                                    canonical_fit_settings=_joint_layout_settings(canonical_fit),
                                    source_artifact=execution["source_artifact"],
                                    section_scope_fingerprint=str(execution.get("section_scope_fingerprint") or ""),
                                )
                                raw_jd = str((prepared.get("baseline_report") or {}).get("raw_jd_text") or "")
                                identity = checkpoint_identity(
                                    application_id=application_id, input_fingerprint=input_id, renderer=render_key,
                                    authority=[current_ab_identity(raw_jd), execution.get("exact_jd_identity_fingerprint"),
                                               v312b11_effective_render_policy, candidate_search_version,
                                               current_dedupe_version, incumbent_package,
                                               signature(fit_result["tailored_projects_used"], fit_result["tailored_skills_used"],
                                                         fit_result.get("project_header_layout_used"))],
                                    source_pool=joint_settings["joint_source_pool"],
                                )
                                joint_settings["joint_checkpoint"] = SearchCheckpoint(native_render_cache.path, identity)
                        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error) as exc:
                            print("[Optimizer] Checkpoint unavailable:", str(exc), flush=True)
                            joint_settings.pop("joint_checkpoint", None)
                    relationship_cache = evidence_cache.relationships() if evidence_cache is not None else None
                    if relationship_cache is not None:
                        joint_settings["relationship_cache"] = relationship_cache
                    requirement_cache = evidence_cache.requirement_screening() if evidence_cache is not None else None
                    if requirement_cache is not None:
                        joint_settings["requirement_screening_cache"] = requirement_cache
                        from tailoring.document_grounded_analysis import text_fingerprint

                        cache_jd = str((prepared.get("baseline_report") or {}).get("raw_jd_text") or "")
                        if cache_jd:
                            joint_settings["evidence_cache_jd_sha256"] = text_fingerprint(cache_jd)
                    if complete_search and source_pool_error is not None:
                        chosen_joint, joint_receipt = fit_result, {
                            "effort": joint_effort, "status": "hold_incumbent", "adopted": False,
                            "reason": "joint_source_pool_unavailable", "detail": source_pool_error,
                            "render_requests": 0,
                        }
                    else:
                        if complete_search:
                            from tailoring.fit_execution_control import JointExecutionBudget
                            joint_settings["joint_execution_budget"] = JointExecutionBudget(
                                joint_settings["joint_elapsed_limit_seconds"], cancel_requested)
                        with (relationship_cache.execution() if relationship_cache is not None else nullcontext(),
                              candidate_keyword_cache.execution() if candidate_keyword_cache is not None else nullcontext()):
                            chosen_joint, joint_receipt = run_live_joint(
                                source_projects=projects, incumbent_fit=fit_result,
                                render=render_exact_slate, verify=_b228_live_verify, bonus=_b228_live_bonus,
                                settings=joint_settings, effort=joint_effort, progress=joint_progress,
                                restore_render=render_exact_slate,
                            )
                    if evidence_cache is not None:
                        joint_receipt["evidence_intelligence_cache"] = evidence_cache.receipt()
                        if relationship_cache is not None:
                            joint_receipt["evidence_intelligence_cache"]["relationships"] = relationship_cache.receipt()
                        if requirement_cache is not None:
                            joint_receipt["evidence_intelligence_cache"]["requirement_screening"] = requirement_cache.receipt()
                    if candidate_keyword_cache is not None:
                        joint_receipt.setdefault("evidence_intelligence_cache", {})["candidate_keyword"] = candidate_keyword_cache.receipt()
                    from tailoring.evidence_cache_lifecycle import workspace_enabled

                    if bypass_evidence_cache:
                        cache_mode = "bypassed_for_execution"
                    elif not workspace_enabled():
                        cache_mode = "disabled_by_workspace"
                    elif evidence_cache is not None or candidate_keyword_cache is not None:
                        cache_mode = "available"
                    elif attempted_evidence_cache:
                        cache_mode = "storage_or_configuration_unavailable"
                        from resume_builder.native_render_cache_b230 import CACHE_PATH
                        from tailoring.evidence_cache_lifecycle import load_settings

                        try:
                            if not workspace_enabled(load_settings(CACHE_PATH)):
                                cache_mode = "disabled_by_workspace"
                        except (OSError, ValueError):
                            pass
                    else:
                        cache_mode = "outside_evidence_cache_scope"
                    joint_receipt["evidence_cache_mode"] = cache_mode
                    if joint_receipt.get("adopted"):
                        fitting_input_snapshot = deepcopy(chosen_joint["fitting_input_snapshot"])
                        fitting_input_fingerprint = str(chosen_joint["fitting_input_fingerprint"])
                        # Prior B14 evidence is historical, not an audit of the new DOCX.
                        joint_receipt["prior_portfolio_depth_review"] = deepcopy(fit_result.get("portfolio_quality_b14_final_audit"))
                    fit_result = chosen_joint
                    if warm_fit:
                        fit_result["optimizer_warm_start"] = warm_fit["optimizer_warm_start"]
                    fit_result["b228_live_joint"] = joint_receipt
            fit_control.check()
            fit_result["fitting_input_fingerprint"] = fitting_input_fingerprint
            if native_selection_enabled:
                previous = fit_result
                if fit_result is not uniqueness_checked_fit and (
                        uniqueness_checked_fit is None
                        or fit_result.get("docx_path") != uniqueness_checked_fit.get("docx_path")):
                    early_uniqueness = uniqueness
                    fit_result, uniqueness = repair_uniqueness(fit_result)
                    if early_uniqueness:
                        uniqueness["before_joint"] = early_uniqueness
                    # A post-joint correction can free space after the normal
                    # density pass has already run. Reuse its bounded native
                    # restoration on the corrected artifact when enabled.
                    if (uniqueness.get("status") == "verified_repair"
                            and canonical_fit.get("joint_optimization_effort")
                            and joint_settings.get("joint_source_pool")
                            and joint_settings.get("page_density_mode") not in (None, "none")
                            and not joint_settings.get("lock_projects")
                            and not joint_settings.get("lock_skills")):
                        from tailoring.b228_live_joint import restore_unique_fit_density

                        fit_result, restoration = restore_unique_fit_density(
                            source_projects=projects, incumbent_fit=fit_result, render=render_exact_slate,
                            verify=_b228_live_verify, bonus=_b228_live_bonus, settings=joint_settings,
                            progress=joint_progress,
                        )
                        uniqueness["post_repair_density"] = restoration
                if fit_result is not previous:
                    for key in ("b228_live_joint", "optimizer_warm_start"):
                        if key in previous:
                            uniqueness.setdefault("prior_fit", {})[key] = deepcopy(previous[key])
                fit_result, selection = _select_normal_fit_output(
                    fit=fit_result, verify=verify_normal_fit, target=target, projects=projects, skills=skills,
                    artifact=artifact, source_path=source_path, prepared=prepared, settings=canonical_fit,
                    lock_projects=fitter_payload["lock_projects"], lock_skills=fitter_payload["lock_skills"],
                )
                if fit_result.get("retained_selected_base"):
                    from tailoring.final_uniqueness_b249d import audit_fit

                    actual = audit_fit(fit_result)
                    uniqueness = {"status": actual["status"], "actual": actual, "prior_fit": uniqueness}
                fit_result["achievement_uniqueness"] = uniqueness
                fit_result["b228_base_preservation"] = selection
                fit_result["b238_exact_verification_memo"] = dict(getattr(verify_normal_fit, "b238_stats", {}))
                fitting_input_snapshot = deepcopy(fit_result["fitting_input_snapshot"])
                fitting_input_fingerprint = str(fit_result["fitting_input_fingerprint"])
            fit_result["b239b1_warm_start_diagnostics"] = warm_diagnostics
            fit_control.check()
        except Exception:
            lifecycle["fit"] = {
                "status": "failed",
                "input_fingerprint": fit_input_fingerprint,
                "quality_policy_identity": quality_policy_manifest,
                "fitting_input_fingerprint": fitting_input_fingerprint,
                "fitting_input_snapshot": fitting_input_snapshot,
                "settings": deepcopy(canonical_fit),
                "fitting_search_algorithm_version": (
                    PHASE6C_SEARCH_ALGORITHM_VERSION
                ),
                "render_policy_version": v312b11_effective_render_policy,
            }
            target_settings["phase9f_f_normal_lifecycle"] = lifecycle
            _save_normal_generation(
                application_id=application_id,
                generation_id=str(target["generation_id"]),
                settings=target_settings,
                generation_input_fingerprint=generation_input_fingerprint,
                projects=projects,
                skills=skills,
                base_content_fingerprint=str((lifecycle.get("content_identity") or {}).get("base_content_fingerprint") or ""),
                content_fingerprint=str((lifecycle.get("content_identity") or {}).get("content_fingerprint") or ""),
                content_changed=True,
            )
            _record_normal_generation_event(
                execution=execution,
                event_type="normal_fit_failed",
                actor_label=actor_label,
                details={
                    "generation_id": str(target["generation_id"]),
                    "fitting_input_fingerprint": fitting_input_fingerprint,
                },
            )
            raise
    finally:
        end_render_cache(native_render_cache_token)
        temporary.cleanup()
    if bypass_evidence_cache:
        fit_result["evidence_cache_mode"] = "bypassed_for_execution"
    if native_render_cache is not None:
        fit_result["b230_native_render_cache"] = native_render_cache.receipt()
        _cache_stats = fit_result["b230_native_render_cache"]
        _cache_message = (
            "Persistent render cache: "
            f"{_cache_stats['hits']} PDF conversions reused "
            f"({_cache_stats.get('same_application_hits', 0)} same-app, "
            f"{_cache_stats.get('cross_application_hits', 0)} cross-app), "
            f"{_cache_stats['misses']} misses, {_cache_stats['stores']} stored, "
            f"{_cache_stats['bypassed']} bypassed, {_cache_stats['errors']} cache errors."
        )
        print("[B2.30a.2] " + _cache_message, flush=True)
        print("[B2.30a.2] Cross-application enabled:", _cache_stats.get("cross_application_enabled"),
              "| sources:", _cache_stats.get("cross_application_source_ids", {}),
              "| miss reasons:", _cache_stats.get("miss_reasons", {}),
              "| bypass reasons:", _cache_stats.get("bypass_reasons", {}),
              "| invalid entries:", _cache_stats.get("invalid_entries", {}), flush=True)
        if joint_progress is not None:
            try:
                joint_progress(_cache_message)
            except Exception:
                pass  # UI feedback is not document authority.
    selection = skills.get("adaptive_fit_selection") or {}
    if selection.get("mode") == "full_pool_optimized":
        printed = (fit_result.get("tailored_skills_used") or {}).get("skill_lines") or []
        fit_result["optimizer_skill_diagnostics"] = {
            "available": selection["available_skill_count"],
            "eligible": selection["eligible_skill_count"],
            "screened": selection["screened_skill_count"],
            "initial": selection["selected_count"],
            "printed": sum(len(line.get("items") or []) for line in printed),
            "exclusions": selection["exclusion_reasons"],
        }
    if not bool(fit_result.get("fit_one_page")):
        lifecycle["fit"] = {
            "status": "failed",
            "input_fingerprint": fit_input_fingerprint,
            "quality_policy_identity": quality_policy_manifest,
            "fitting_input_fingerprint": fitting_input_fingerprint,
            "fitting_input_snapshot": fitting_input_snapshot,
            "settings": deepcopy(canonical_fit),
            "fitting_search_algorithm_version": (
                PHASE6C_SEARCH_ALGORITHM_VERSION
            ),
            "render_policy_version": v312b11_effective_render_policy,
        }
        target_settings["phase9f_f_normal_lifecycle"] = lifecycle
        _save_normal_generation(
            application_id=application_id,
            generation_id=str(target["generation_id"]),
            settings=target_settings,
            generation_input_fingerprint=generation_input_fingerprint,
            projects=projects,
            skills=skills,
            fit_result=fit_result,
            base_content_fingerprint=str((lifecycle.get("content_identity") or {}).get("base_content_fingerprint") or ""),
            content_fingerprint=str((lifecycle.get("content_identity") or {}).get("content_fingerprint") or ""),
            content_changed=True,
        )
        _record_normal_generation_event(
            execution=execution,
            event_type="normal_fit_failed",
            actor_label=actor_label,
            details={
                "generation_id": str(target["generation_id"]),
                "fitting_input_fingerprint": fitting_input_fingerprint,
            },
        )
        if fit_result.get("fit_status") == "verification_failed":
            timed_out = bool(fit_result.get("libreoffice_timeout_count"))
            raise Phase9FFExecutionError(
                "Native rendering timed out before page count could be verified." if timed_out
                else "Native rendering did not produce a verifiable PDF.",
                code="renderer_timeout" if timed_out else "renderer_failure",
                stage="normal_fit",
            )
        raise Phase9FFExecutionError(
            "The deterministic fitter did not produce a one-page résumé.",
            code="fit_one_page_failed",
            stage="normal_fit",
        )
    # Audit the ACTUAL fitted DOCX, not the pre-fit proxy slate.
    # Never infer or auto-approve a native Job Match from this audit.
    if v312b11_normal_portfolio_fit_active and not fit_result.get("retained_selected_base"):
        from tailoring.portfolio_quality_v312b1 import audit_fitted_portfolio_docx
        fit_result["portfolio_quality_b1_final_audit"] = audit_fitted_portfolio_docx(fit_result)
        # B1.3: final-document depth is observed from the B1 DOCX readback,
        # not from the preview's pre-fit estimated bullet counts.
        from tailoring.portfolio_quality_v312b13 import audit_portfolio_depth_after_fit
        fit_result["portfolio_quality_b13_final_audit"] = audit_portfolio_depth_after_fit(
            projects, fit_result
        )
    fit_result["b233_base_witness_protection"] = base_witness_protection
    from tailoring.b35_space_ledger import bind_selected_campaign_path

    fit_result.pop("b35_selected_space_path", None)
    selected_space_path = bind_selected_campaign_path(fit_result)
    if selected_space_path is not None:
        fit_result["b35_selected_space_path"] = selected_space_path
    lifecycle["fit"] = {
        "status": "completed",
        "input_fingerprint": fit_input_fingerprint,
        "quality_policy_identity": quality_policy_manifest,
        "fitting_input_fingerprint": fitting_input_fingerprint,
        "settings": deepcopy(canonical_fit),
        "fitting_search_algorithm_version": (
            PHASE6C_SEARCH_ALGORITHM_VERSION
        ),
        "render_policy_version": v312b11_effective_render_policy,
        "fitting_input_snapshot": fitting_input_snapshot,
        "result_fingerprint": fingerprint_value(fit_result),
    }
    base_retained = fit_result.get("retained_selected_base") is True
    content_identity = lifecycle.get("content_identity") or {}
    if base_retained:
        content_identity = {**content_identity, "content_changed": False,
                            "content_fingerprint": content_identity.get("base_content_fingerprint")}
        lifecycle["content_identity"] = content_identity
    target_settings["phase9f_f_normal_lifecycle"] = lifecycle
    fit_control.check()
    require_current_normal_execution(execution)
    saved = _save_normal_generation(
        application_id=application_id,
        generation_id=str(target["generation_id"]),
        settings=target_settings,
        generation_input_fingerprint=generation_input_fingerprint,
        projects=projects,
        skills=skills,
        fit_result=fit_result,
        base_content_fingerprint=str(content_identity.get("base_content_fingerprint") or ""),
        content_fingerprint=str(content_identity.get("content_fingerprint") or ""),
        content_changed=not base_retained,
    )
    _record_normal_generation_event(
        execution=execution,
        event_type="normal_fit_completed",
        actor_label=actor_label,
        details={
            "generation_id": str(target["generation_id"]),
            "fit_input_fingerprint": fit_input_fingerprint,
            "fitting_input_fingerprint": fitting_input_fingerprint,
            "fit_result_fingerprint": lifecycle["fit"]["result_fingerprint"],
        },
    )
    if native_selection_enabled:
        try:
            previous = _retain_compatible_verified_draft(
                execution=execution, saved=saved, artifact=artifact, joint_progress=joint_progress,
            )
        except (KeyError, OSError, TypeError, ValueError, sqlite3.Error) as exc:
            # The new draft is already durable; do not pretend an unverified old
            # document is safe or bypass ordinary Phase 8 approval safeguards.
            print("[B2.31a.1] Historical protection unavailable:", str(exc), flush=True)
            previous = None
        if previous is not None:
            return {
                "execution": execution, "generation": previous,
                "fit_result": deepcopy(previous["fit_result"]),
                "cache_status": "compatible_verified_draft_retained",
                "new_draft_generation_id": saved["generation_id"],
                "attempted_fit_result": deepcopy(fit_result),
                "_phase8_starting_context": _phase8_starting_context(
                    frozen_quality_report, frozen_quality_contract,
                ),
            }
    return {
        "execution": execution,
        "generation": saved,
        "fit_result": fit_result,
        "attempted_fit_result": fit_result,
        "cache_status": "normal_fit_completed",
        "_phase8_starting_context": _phase8_starting_context(
            frozen_quality_report, frozen_quality_contract,
        ),
    }


def _phase8_starting_context(baseline_report, source_contract):
    """Carry the already authenticated starting analysis to automatic Phase 8.

    This context stays in memory between the normal fit and its Phase 8 wrapper;
    it is not added to persisted generation or receipt state.
    """
    if not isinstance(baseline_report, dict):
        return None
    if not (baseline_report.get("meta") or {}).get("document_analysis"):
        return None
    return {
        "baseline_report": deepcopy(baseline_report),
        "source_contract": deepcopy(source_contract),
    }


def run_phase9f_normal_fit(
    *,
    application_id: int,
    generation_id: str,
    actor_label: str = "Local user",
    fit_writer: Callable[..., dict[str, Any]] = generate_tailored_resume_copy_fit_one_page,
    fit_settings: dict[str, Any] | None = None,
    joint_progress: Callable[[str], None] | None = None,
    cancel_requested: Callable[[], bool] | None = None,
    bypass_evidence_cache: bool = False,
) -> dict[str, Any]:
    """Fit, then automatically verify the exact selected one-page generation.

    Phase 8 is a separate deterministic lifecycle stage. A verification error
    must be visible to the caller while preserving the already saved fit.
    Keeping this wrapper at the manager boundary covers fresh fits, exact fit
    reuse, warm starts and historical incumbent selection with one shared path.
    """
    result = _run_phase9f_normal_fit(
        application_id=application_id,
        generation_id=generation_id,
        actor_label=actor_label,
        fit_writer=fit_writer,
        fit_settings=fit_settings,
        joint_progress=joint_progress,
        cancel_requested=cancel_requested,
        bypass_evidence_cache=bypass_evidence_cache,
    )
    starting_document_context = (
        result.pop("_phase8_starting_context", None)
        if isinstance(result, dict) else None
    )
    generation = result.get("generation") if isinstance(result, dict) else None
    fit = (generation or {}).get("fit_result") if isinstance(generation, dict) else None
    if not isinstance(generation, dict) or not isinstance(fit, dict) or fit.get("fit_one_page") is not True:
        return result

    selected_id = _clean(generation.get("generation_id"))
    require_current_normal_execution(result["execution"])
    try:
        phase8 = run_or_reuse_phase9f_normal_generation_phase8(
            application_id=int(application_id),
            generation_id=selected_id,
            actor_label=actor_label,
            starting_document_context=starting_document_context,
        )
        verification = phase8.get("verification") or {}
        if phase8.get("cache_status") == "phase8_retry_required":
            issues = phase8.get("issues") or []
            from tailoring.phase8_auto_verification import phase8_verification_is_current

            selected = get_tailoring_generation(int(application_id), selected_id)
            review_only = bool(issues) and set(issues) <= {
                "verification_approval_readiness_failed", "verification_verdict_invalid",
            }
            if review_only and phase8_verification_is_current(verification, selected):
                result["phase8_verification"] = {
                    "status": "verified", "generation_id": selected_id,
                    "verification_id": verification.get("verification_id"),
                    "verification_fingerprint": verification.get("verification_fingerprint"),
                    "cache_status": phase8.get("receipt_cache_status"),
                    "approval_ready": False, "approval_issues": issues,
                }
            else:
                result["phase8_verification"] = {
                    "status": "failed",
                    "generation_id": selected_id,
                    "reason": "; ".join(str(value) for value in issues)
                        or "Phase 8 receipt did not pass currentness validation.",
                    "verification_id": verification.get("verification_id"),
                }
        else:
            result["phase8_verification"] = {
                "status": "verified",
                "generation_id": selected_id,
                "verification_id": verification.get("verification_id"),
                "verification_fingerprint": verification.get("verification_fingerprint"),
                "cache_status": phase8.get("receipt_cache_status") or phase8.get("cache_status"),
            }
    except Exception as exc:
        failure = {
            "status": "failed",
            "generation_id": selected_id,
            "reason": f"{type(exc).__name__}: {exc}",
        }
        result["phase8_verification"] = failure
        try:
            execution = result.get("execution") or get_phase9f_tailoring_execution(int(application_id))
            if execution:
                _record_normal_generation_event(
                    execution=execution,
                    event_type="normal_phase8_auto_verification_failed",
                    actor_label=actor_label,
                    details=failure,
                )
        except Exception:
            # A diagnostic event cannot invalidate the successfully persisted fit.
            pass
    require_current_normal_execution(result["execution"])
    return result


def _writer_kwargs(
    writer: Callable[..., dict[str, Any]],
    payload: dict[str, Any],
    model: str,
) -> dict[str, Any]:
    """Pass frozen model identity without breaking legacy test writers."""
    try:
        parameters = inspect.signature(writer).parameters.values()
        supports_model = any(
            parameter.name == "model"
            or parameter.kind == inspect.Parameter.VAR_KEYWORD
            for parameter in parameters
        )
    except (TypeError, ValueError):
        supports_model = True
    if supports_model:
        payload["model"] = model
    return payload


def _fitter_kwargs_with_prepared_input(
    writer: Callable[..., dict[str, Any]],
    payload: dict[str, Any],
    prepared_input: Any,
) -> dict[str, Any]:
    """Reuse shared pre-render provenance without breaking legacy test writers."""
    try:
        parameters = inspect.signature(writer).parameters.values()
        supports_prepared_input = any(
            parameter.name == "prepared_fitting_input"
            or parameter.kind == inspect.Parameter.VAR_KEYWORD
            for parameter in parameters
        )
    except (TypeError, ValueError):
        supports_prepared_input = True
    if supports_prepared_input:
        payload["prepared_fitting_input"] = prepared_input
    return payload


def execute_phase9f_tailoring(
    *,
    application_id: int,
    actor_label: str = "Local user",
    projects_writer: Callable[..., dict[str, Any]] = tailor_projects_section,
    skills_writer: Callable[..., dict[str, Any]] = tailor_skills_section,
    fit_writer: Callable[..., dict[str, Any]] = generate_tailored_resume_copy_fit_one_page,
    acknowledge_uncertain_model_retry: bool = False,
    generation_settings: dict[str, Any] | None = None,
    generation_model: str | None = None,
    fit_settings: dict[str, Any] | None = None,
    stop_after_sections: bool = False,
    require_completed_sections: bool = False,
) -> dict[str, Any]:
    """Begin or resume one Minor/Full F execution without duplicating durable work."""
    prepared_result = prepare_or_reuse_phase9f_tailoring_execution(
        application_id=int(application_id), actor_label=actor_label
    )
    prepared = prepared_result["prepared"]
    execution = prepared_result["execution"]
    if execution["status"] in {"completed", "blocked", "waiting_for_approval", "waiting_for_phase8"}:
        return {"execution": execution, "cache_status": execution.get("cache_status", "reused")}
    uncertain_stage = _requested_stage_without_result(execution)
    if (
        execution["status"] == "failed"
        and execution.get("last_error_code") == "model_response_unrecoverable"
        and not acknowledge_uncertain_model_retry
    ):
        raise Phase9FFExecutionError(
            "A prior model response was not durably persisted. Explicit acknowledgement is required before another paid attempt.",
            code="uncertain_model_retry_acknowledgement_required",
            stage=execution.get("current_stage") or "unknown",
        )
    if uncertain_stage and not acknowledge_uncertain_model_retry:
        raise Phase9FFExecutionError(
            "A prior paid model stage was interrupted before its response was proven durable. Explicit acknowledgement is required before another paid attempt.",
            code="uncertain_model_retry_acknowledgement_required",
            stage=uncertain_stage,
        )
    execution = _begin_retry_attempt(
        execution=execution,
        actor_label=actor_label,
        acknowledged=acknowledge_uncertain_model_retry,
    )

    section_scope = execution["section_scope"]
    if not section_scope.get("enabled_sections"):
        blocked = _update_execution(
            execution_id=execution["execution_id"],
            status="blocked",
            current_stage="no_addressable_changes",
            terminal_reason="no_addressable_changes",
            event_type="no_addressable_changes",
            actor_label=actor_label,
            details={
                "projects_addressable": False,
                "skills_addressable": False,
                "model_call_count": 0,
            },
        )
        return {"execution": blocked, "cache_status": "blocked"}

    completed_projects = _completed_stage(execution, "projects")
    completed_skills = _completed_stage(execution, "skills")
    generation_needed = bool(
        (section_scope.get("projects_addressable") and completed_projects is None)
        or (section_scope.get("skills_addressable") and completed_skills is None)
    )
    generation_snapshot = _generation_settings_snapshot(execution)
    if generation_needed:
        execution, generation_snapshot = _freeze_or_reuse_generation_settings(
            execution=execution,
            generation_settings=generation_settings,
            selected_model=generation_model,
            actor_label=actor_label,
        )
    elif generation_snapshot is None:
        raise Phase9FFExecutionError(
            "Completed Phase 9F-F section outputs are missing their frozen generation settings.",
            code="generation_settings_missing",
            stage="generation_settings",
        )

    starting_sections = materialise_phase9e_starting_sections(prepared["decision"])
    evidence_rows = deepcopy(section_scope.get("selected_evidence") or [])
    baseline = prepared["baseline_report"]
    projects = deepcopy(starting_sections["projects"])
    skills = deepcopy(starting_sections["skills"])
    source_temporary: tempfile.TemporaryDirectory[str] | None = None
    try:
        # Revalidate the exact immutable DOCX before a paid stage. The persisted
        # source artifact identity remains authoritative; a path is only a
        # location used by the resolver, never an input to fitting.
        source_identity = execution.get("source_artifact") or {}
        if not source_identity:
            raise Phase9FFExecutionError(
                "The frozen Phase 9F-F DOCX artifact identity is unavailable.",
                code="source_docx_identity_missing",
                stage="source_preparation",
            )
        _resolve_prepared_source_artifact(
            decision=prepared["decision"],
            confirmation=prepared["confirmation"],
            expected_identity=source_identity,
        )
        prior_projects = _completed_stage(execution, "projects")
        if section_scope.get("projects_addressable"):
            project_input = {
                "resume_profile": baseline["resume_profile"],
                "jd_profile": baseline.get("jd_profile") or {},
                "stable_analysis": baseline.get("stable_analysis") or {},
                "evidence_fingerprint": fingerprint_value(evidence_rows),
                "generation_settings": deepcopy(generation_snapshot["settings"]),
                "generation_settings_fingerprint": generation_snapshot[
                    "settings_fingerprint"
                ],
                "model": generation_snapshot["model"],
            }
            project_input_fp = _stage_input_fingerprint(
                execution=execution, stage="projects", payload=project_input
            )
            if prior_projects and prior_projects.get("input_fingerprint") == project_input_fp:
                projects = deepcopy(prior_projects["result"])
            else:
                if require_completed_sections:
                    raise Phase9FFExecutionError(
                        "Projects must complete through the normal Projects and Skills stage before fitting.",
                        code="projects_stage_incomplete",
                        stage="projects",
                    )
                execution = _mark_stage_requested(
                    execution=execution,
                    stage="projects",
                    input_fingerprint=project_input_fp,
                    actor_label=actor_label,
                    settings_snapshot=generation_snapshot,
                )
                reset_call_ledger()
                projects = projects_writer(**_writer_kwargs(
                    projects_writer,
                    {
                        "resume_profile": deepcopy(baseline["resume_profile"]),
                        "jd_profile": deepcopy(baseline.get("jd_profile") or {}),
                        "evidence_items": deepcopy(evidence_rows),
                        "max_projects": generation_snapshot["settings"]["max_projects"],
                        "max_bullets_per_project": generation_snapshot["settings"]["max_bullets"],
                        "bullet_allocation_mode": generation_snapshot["settings"]["bullet_allocation_mode"],
                        "keyword_match": deepcopy(baseline.get("keyword_match") or {}),
                        "raw_jd_text": str(baseline.get("raw_jd_text") or ""),
                        "stable_analysis": deepcopy(baseline.get("stable_analysis") or {}),
                    },
                    str(project_input["model"] or ""),
                ))
                usage = summarise_call_usage(drain_call_ledger())
                execution = _persist_stage_result_with_retry(
                    execution=execution,
                    stage="projects",
                    input_fingerprint=project_input_fp,
                    result=projects,
                    usage=usage,
                    actor_label=actor_label,
                )

        prior_skills = _completed_stage(execution, "skills")
        if section_scope.get("skills_addressable"):
            skills_input = {
                "resume_profile": baseline["resume_profile"],
                "jd_profile": baseline.get("jd_profile") or {},
                "stable_analysis": baseline.get("stable_analysis") or {},
                "evidence_fingerprint": fingerprint_value(evidence_rows),
                "projects_fingerprint": fingerprint_value(projects),
                "generation_settings": deepcopy(generation_snapshot["settings"]),
                "generation_settings_fingerprint": generation_snapshot[
                    "settings_fingerprint"
                ],
                "model": generation_snapshot["model"],
            }
            skills_input_fp = _stage_input_fingerprint(
                execution=execution, stage="skills", payload=skills_input
            )
            if prior_skills and prior_skills.get("input_fingerprint") == skills_input_fp:
                skills = deepcopy(prior_skills["result"])
            else:
                if require_completed_sections:
                    raise Phase9FFExecutionError(
                        "Skills must complete through the normal Projects and Skills stage before fitting.",
                        code="skills_stage_incomplete",
                        stage="skills",
                    )
                execution = _mark_stage_requested(
                    execution=execution,
                    stage="skills",
                    input_fingerprint=skills_input_fp,
                    actor_label=actor_label,
                    settings_snapshot=generation_snapshot,
                )
                reset_call_ledger()
                skills = skills_writer(**_writer_kwargs(
                    skills_writer,
                    {
                        "resume_profile": deepcopy(baseline["resume_profile"]),
                        "jd_profile": deepcopy(baseline.get("jd_profile") or {}),
                        "evidence_items": deepcopy(evidence_rows),
                        "stable_analysis": deepcopy(baseline.get("stable_analysis") or {}),
                        "selected_projects_result": deepcopy(projects),
                    },
                    str(skills_input["model"] or ""),
                ))
                usage = summarise_call_usage(drain_call_ledger())
                execution = _persist_stage_result_with_retry(
                    execution=execution,
                    stage="skills",
                    input_fingerprint=skills_input_fp,
                    result=skills,
                    usage=usage,
                    actor_label=actor_label,
                )

        content_identity = _visible_resume_content_identity(
            prepared=prepared,
            projects=projects,
            skills=skills,
        )
        if not content_identity["content_changed"]:
            blocked = _update_execution(
                execution_id=execution["execution_id"],
                status="blocked",
                current_stage="no_semantic_content_change",
                terminal_reason="no_semantic_content_change",
                event_type="no_semantic_content_change",
                actor_label=actor_label,
                details={
                    "content_change_policy_version": content_identity[
                        "policy_version"
                    ],
                    "base_content_fingerprint": content_identity[
                        "base_content_fingerprint"
                    ],
                    "content_fingerprint": content_identity["content_fingerprint"],
                },
            )
            return {"execution": blocked, "cache_status": "blocked"}

        if stop_after_sections:
            ready = _update_execution(
                execution_id=execution["execution_id"],
                status="running",
                current_stage="build_fit_pending",
                event_type="projects_skills_ready_for_existing_build_fit",
                actor_label=actor_label,
                details={
                    "projects_fingerprint": fingerprint_value(projects),
                    "skills_fingerprint": fingerprint_value(skills),
                    "content_fingerprint": content_identity["content_fingerprint"],
                },
            )
            return {
                "execution": ready,
                "projects": projects,
                "skills": skills,
                "cache_status": "sections_ready_for_build_fit",
            }

        fit_stage = _completed_stage(execution, "fitting")
        if fit_stage:
            fit_result = deepcopy(fit_stage["result"])
        else:
            canonical_fit_settings = _canonical_fit_settings(fit_settings)
            generation_values = generation_snapshot["settings"]
            fit_max_bullets = resolve_effective_fitting_bullet_ceiling(
                projects,
                configured_max_bullets_per_project=generation_values["max_bullets"],
            )
            if (
                generation_values["bullet_allocation_mode"]
                == "all_canonical_before_fitting"
            ):
                fit_max_bullets = max(
                    generation_values["max_bullets"],
                    *[
                        len(project.get("draft_bullets") or [])
                        for project in (
                            projects.get("recommended_projects") or []
                        )
                        if isinstance(project, dict)
                    ],
                )
            fit_allocation_mode = resolve_fitting_bullet_allocation_mode(
                projects,
                fallback_mode=generation_values["bullet_allocation_mode"],
            )
            fit_snapshot = {
                "policy_version": PHASE9F_F_FIT_SETTINGS_POLICY_VERSION,
                "settings": canonical_fit_settings,
                "settings_fingerprint": fingerprint_value(canonical_fit_settings),
                "fitting_search_algorithm_version": (
                    PHASE6C_SEARCH_ALGORITHM_VERSION
                ),
                "render_policy_version": (
                    PHASE9F_F_NORMAL_FIT_RENDER_POLICY_VERSION
                ),
                "generation_settings_fingerprint": generation_snapshot[
                    "settings_fingerprint"
                ],
                "effective_max_projects": generation_values["max_projects"],
                "effective_max_bullets_per_project": fit_max_bullets,
                "effective_bullet_allocation_mode": fit_allocation_mode,
                "frozen_reason": "explicit_build_and_fit_action",
            }
            fit_input = build_phase9f_private_fit_input_payload(
                fit_snapshot=fit_snapshot,
                projects=projects,
                skills=skills,
                source_artifact=source_identity,
                section_scope_fingerprint=execution[
                    "section_scope_fingerprint"
                ],
            )
            fit_input_fp = _stage_input_fingerprint(
                execution=execution,
                stage="fitting",
                payload=fit_input,
            )
            # Resolve and hash-check again immediately before fitting. This
            # catches source replacement after durable model stages without
            # repeating those paid calls on the later retry.
            fitting_artifact = _resolve_prepared_source_artifact(
                decision=prepared["decision"],
                confirmation=prepared["confirmation"],
                expected_identity=source_identity,
            )
            source_path, source_temporary = _materialise_exact_source_docx(
                fitting_artifact
            )
            prepared_input = prepare_fitting_input_snapshot(
                saved_resume_docx_path=source_path,
                tailored_projects=deepcopy(projects),
                tailored_skills=deepcopy(skills),
                max_projects=generation_values["max_projects"],
                max_bullets_per_project=fit_max_bullets,
                spacing_mode=canonical_fit_settings["spacing_mode"],
                project_spacing_pt=canonical_fit_settings["project_spacing_pt"],
                after_projects_spacing_pt=canonical_fit_settings[
                    "after_projects_spacing_pt"
                ],
                blank_lines_between_projects=canonical_fit_settings[
                    "blank_lines_between_projects"
                ],
                blank_lines_after_projects=canonical_fit_settings[
                    "blank_lines_after_projects"
                ],
                add_spacing_before_first_project=canonical_fit_settings[
                    "add_spacing_before_first_project"
                ],
                use_compact_before_delete=canonical_fit_settings[
                    "use_compact_before_delete"
                ],
                allow_bullet_fusion=canonical_fit_settings[
                    "allow_bullet_fusion"
                ],
                prefer_balanced_bullets=canonical_fit_settings[
                    "prefer_balanced_bullets"
                ],
                allow_skills_compaction=canonical_fit_settings[
                    "allow_skills_compaction"
                ],
                minimum_total_skills=canonical_fit_settings[
                    "minimum_total_skills"
                ],
                lock_projects=not bool(section_scope.get("projects_addressable")),
                lock_skills=not bool(section_scope.get("skills_addressable")),
                page_density_mode=canonical_fit_settings["page_density_mode"],
                allow_margin_compaction=canonical_fit_settings[
                    "allow_margin_compaction"
                ],
                project_header_layout=canonical_fit_settings[
                    "project_header_layout"
                ],
                project_metadata_style=canonical_fit_settings[
                    "project_metadata_style"
                ],
                source_artifact_identity=deepcopy(source_identity),
            )
            fitting_input_snapshot = deepcopy(
                prepared_input.fitting_input_snapshot
            )
            fitting_input_fingerprint = str(
                fitting_input_snapshot["fitting_input_fingerprint"]
            )
            outputs = deepcopy(execution.get("stage_outputs") or {})
            attempts = list(outputs.get("fitting_attempts") or [])
            attempt = {
                "status": "requested",
                "attempt_number": int(execution["attempt_count"]),
                "input_fingerprint": fit_input_fp,
                "fitting_input_fingerprint": fitting_input_fingerprint,
                "fitting_input_snapshot": fitting_input_snapshot,
                "fit_settings": deepcopy(fit_snapshot),
                "fitting_search_algorithm_version": (
                    PHASE6C_SEARCH_ALGORITHM_VERSION
                ),
                "render_policy_version": (
                    PHASE9F_F_NORMAL_FIT_RENDER_POLICY_VERSION
                ),
            }
            attempts.append(attempt)
            outputs["fitting_attempts"] = attempts
            outputs["fitting"] = {
                "status": "requested",
                "input_fingerprint": fit_input_fp,
                "fitting_input_fingerprint": fitting_input_fingerprint,
                "fitting_input_snapshot": fitting_input_snapshot,
                "fit_settings": deepcopy(fit_snapshot),
                "fitting_search_algorithm_version": (
                    PHASE6C_SEARCH_ALGORITHM_VERSION
                ),
                "render_policy_version": (
                    PHASE9F_F_NORMAL_FIT_RENDER_POLICY_VERSION
                ),
                "attempt_number": int(execution["attempt_count"]),
            }
            execution = _update_execution(
                execution_id=execution["execution_id"],
                status="running",
                current_stage="fitting",
                stage_outputs=outputs,
                event_type="deterministic_fitting_started",
                actor_label=actor_label,
                details={
                    "input_fingerprint": fit_input_fp,
                    "fitting_input_fingerprint": fitting_input_fingerprint,
                    "fit_settings_fingerprint": fit_snapshot["settings_fingerprint"],
                    "projects_fingerprint": fit_input["projects_fingerprint"],
                    "skills_fingerprint": fit_input["skills_fingerprint"],
                },
            )
            fitter_payload = {
                "saved_resume_docx_path": source_path,
                "tailored_projects": deepcopy(projects),
                "tailored_skills": deepcopy(skills),
                "application_id": int(application_id),
                "max_projects": generation_values["max_projects"],
                "max_bullets_per_project": fit_max_bullets,
                "spacing_mode": canonical_fit_settings["spacing_mode"],
                "project_spacing_pt": canonical_fit_settings["project_spacing_pt"],
                "after_projects_spacing_pt": canonical_fit_settings[
                    "after_projects_spacing_pt"
                ],
                "blank_lines_between_projects": canonical_fit_settings[
                    "blank_lines_between_projects"
                ],
                "blank_lines_after_projects": canonical_fit_settings[
                    "blank_lines_after_projects"
                ],
                "add_spacing_before_first_project": canonical_fit_settings[
                    "add_spacing_before_first_project"
                ],
                "use_compact_before_delete": canonical_fit_settings[
                    "use_compact_before_delete"
                ],
                "allow_bullet_fusion": canonical_fit_settings[
                    "allow_bullet_fusion"
                ],
                "prefer_balanced_bullets": canonical_fit_settings[
                    "prefer_balanced_bullets"
                ],
                "allow_skills_compaction": canonical_fit_settings[
                    "allow_skills_compaction"
                ],
                "minimum_total_skills": canonical_fit_settings[
                    "minimum_total_skills"
                ],
                "lock_projects": not bool(section_scope.get("projects_addressable")),
                "lock_skills": not bool(section_scope.get("skills_addressable")),
                "page_density_mode": canonical_fit_settings["page_density_mode"],
                "allow_margin_compaction": canonical_fit_settings[
                    "allow_margin_compaction"
                ],
                "project_header_layout": canonical_fit_settings[
                    "project_header_layout"
                ],
                "project_metadata_style": canonical_fit_settings[
                    "project_metadata_style"
                ],
                "generation_id": execution["execution_id"],
                "source_artifact_identity": deepcopy(source_identity),
            }
            fit_result = deepcopy(fit_writer(**_fitter_kwargs_with_prepared_input(
                fit_writer, fitter_payload, prepared_input,
            )))
            fit_result["fitting_input_snapshot"] = deepcopy(
                fitting_input_snapshot
            )
            fit_result["fitting_input_fingerprint"] = fitting_input_fingerprint
            if not bool(fit_result.get("fit_one_page")):
                outputs = deepcopy(execution.get("stage_outputs") or {})
                outputs["fitting"] = {
                    "status": "failed",
                    "input_fingerprint": fit_input_fp,
                    "fitting_input_fingerprint": fitting_input_fingerprint,
                    "fitting_input_snapshot": fitting_input_snapshot,
                    "fit_settings": deepcopy(fit_snapshot),
                    "fitting_search_algorithm_version": (
                        PHASE6C_SEARCH_ALGORITHM_VERSION
                    ),
                    "render_policy_version": (
                        PHASE9F_F_NORMAL_FIT_RENDER_POLICY_VERSION
                    ),
                    "result": deepcopy(fit_result),
                    "result_fingerprint": fingerprint_value(fit_result),
                    "attempt_number": int(execution["attempt_count"]),
                }
                attempts = list(outputs.get("fitting_attempts") or [])
                if attempts:
                    attempts[-1] = {
                        **attempts[-1],
                        "status": "failed",
                        "result_fingerprint": outputs["fitting"]["result_fingerprint"],
                    }
                    outputs["fitting_attempts"] = attempts
                execution = _update_execution(
                    execution_id=execution["execution_id"],
                    status="running",
                    current_stage="fitting",
                    stage_outputs=outputs,
                    event_type="deterministic_fitting_failed",
                    actor_label=actor_label,
                    details={
                        "input_fingerprint": fit_input_fp,
                        "fitting_input_fingerprint": fitting_input_fingerprint,
                    },
                )
                raise Phase9FFExecutionError(
                    "The deterministic fitter did not produce a one-page résumé.",
                    code="fit_one_page_failed",
                    stage="fitting",
                )
            outputs = deepcopy(execution.get("stage_outputs") or {})
            outputs["fitting"] = {
                "status": "completed",
                "input_fingerprint": fit_input_fp,
                "fitting_input_fingerprint": fitting_input_fingerprint,
                "fit_settings": deepcopy(fit_snapshot),
                "fitting_search_algorithm_version": (
                    PHASE6C_SEARCH_ALGORITHM_VERSION
                ),
                "render_policy_version": (
                    PHASE9F_F_NORMAL_FIT_RENDER_POLICY_VERSION
                ),
                "fitting_input_snapshot": fitting_input_snapshot,
                "result": deepcopy(fit_result),
                "result_fingerprint": fingerprint_value(fit_result),
                "attempt_number": int(execution["attempt_count"]),
            }
            attempts = list(outputs.get("fitting_attempts") or [])
            if attempts:
                attempts[-1] = {
                    **attempts[-1],
                    "status": "completed",
                    "result_fingerprint": outputs["fitting"]["result_fingerprint"],
                }
                outputs["fitting_attempts"] = attempts
            execution = _update_execution(
                execution_id=execution["execution_id"],
                status="running",
                current_stage="fitting",
                stage_outputs=outputs,
                event_type="deterministic_fitting_completed",
                actor_label=actor_label,
                details={
                    "input_fingerprint": fit_input_fp,
                    "fitting_input_fingerprint": fitting_input_fingerprint,
                    "fit_settings_fingerprint": fit_snapshot["settings_fingerprint"],
                    "fit_result_fingerprint": outputs["fitting"]["result_fingerprint"],
                },
            )

        draft = _materialise_changed_draft(
            execution=execution,
            prepared=prepared,
            projects=projects,
            skills=skills,
            fit_result=fit_result,
            content_identity=content_identity,
        )
        execution = _update_execution(
            execution_id=execution["execution_id"],
            status="waiting_for_approval",
            current_stage="changed_content_ready",
            generation_id=draft["generation_id"],
            event_type="complete_changed_draft_materialised",
            actor_label=actor_label,
            details={"generation_id": draft["generation_id"], "content_changed": True},
        )
        return {"execution": execution, "draft": draft, "cache_status": "draft_ready"}
    except Exception as exc:
        try:
            failed = _mark_failure(execution, exc, actor_label)
        except Exception:
            raise exc
        return {"execution": failed, "cache_status": "failed", "error": str(exc)}
    finally:
        if source_temporary is not None:
            source_temporary.cleanup()


def run_phase9f_tailoring_projects_skills(
    *,
    application_id: int,
    actor_label: str = "Local user",
    projects_writer: Callable[..., dict[str, Any]] = tailor_projects_section,
    skills_writer: Callable[..., dict[str, Any]] = tailor_skills_section,
    acknowledge_uncertain_model_retry: bool = False,
    generation_settings: dict[str, Any] | None = None,
    generation_model: str | None = None,
) -> dict[str, Any]:
    """Run only F's durable Projects/Skills stage for the normal UI."""
    return execute_phase9f_tailoring(
        application_id=application_id,
        actor_label=actor_label,
        projects_writer=projects_writer,
        skills_writer=skills_writer,
        acknowledge_uncertain_model_retry=acknowledge_uncertain_model_retry,
        generation_settings=generation_settings,
        generation_model=generation_model,
        stop_after_sections=True,
    )


def run_phase9f_tailoring_fit(
    *,
    application_id: int,
    actor_label: str = "Local user",
    fit_writer: Callable[..., dict[str, Any]] = generate_tailored_resume_copy_fit_one_page,
    fit_settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run only deterministic fitting after durable F sections are complete."""
    prepared_result = prepare_or_reuse_phase9f_tailoring_execution(
        application_id=int(application_id), actor_label=actor_label
    )
    execution = prepared_result["execution"]
    if execution["status"] in {
        "completed",
        "blocked",
        "waiting_for_approval",
        "waiting_for_phase8",
    }:
        return {"execution": execution, "cache_status": "reused"}
    for stage in execution.get("section_scope", {}).get("enabled_sections") or []:
        if _completed_stage(execution, str(stage)) is None:
            raise Phase9FFExecutionError(
                "Complete the normal Projects and Skills stage before Build and Fit.",
                code="projects_skills_stage_incomplete",
                stage=str(stage),
            )
    return execute_phase9f_tailoring(
        application_id=application_id,
        actor_label=actor_label,
        fit_writer=fit_writer,
        fit_settings=fit_settings,
        require_completed_sections=True,
    )


def reconcile_phase9f_tailoring_approval(
    *, application_id: int, actor_label: str = "Local user"
) -> dict[str, Any] | None:
    """Observe approval and finalize the exact pre-approval Phase 8 receipt."""
    execution = get_phase9f_tailoring_execution(application_id)
    if execution is None:
        return execution

    if is_phase9f_normal_lifecycle_execution(execution):
        # Normal F owns frozen context, not a single generation. Resolve only
        # the generation recorded by Phase 8; never guess from latest drafts.
        outputs = execution.get("stage_outputs") or {}
        normal_phase8 = outputs.get("normal_phase8") or {}
        recorded_generation_id = _clean(normal_phase8.get("generation_id"))
        recorded_verification_fingerprint = _clean(
            normal_phase8.get("verification_fingerprint")
        )
        if not recorded_generation_id or not recorded_verification_fingerprint:
            return execution
        generation = get_tailoring_generation(application_id, recorded_generation_id)
        if (
            generation is None
            or _clean(generation.get("generation_id")) != recorded_generation_id
            or generation.get("status") != "approved"
            or not _normal_generation_matches_context(execution=execution, generation=generation)
            or not _normal_generation_is_approvable(generation)
        ):
            return execution
        gate = get_tailoring_verification_approval_gate(application_id, recorded_generation_id)
        latest = gate.get("verification") or {}
        if (
            gate.get("ready") is not True
            or _clean(latest.get("verification_fingerprint")) != recorded_verification_fingerprint
        ):
            return execution
        if (
            execution.get("status") == "completed"
            and execution.get("phase8_verification_fingerprint") == recorded_verification_fingerprint
            and latest.get("blueprint_ready") is True
        ):
            return execution
        refreshed = refresh_tailoring_verification_readiness(application_id, recorded_generation_id)
        if (
            refreshed.get("blueprint_ready") is not True
            or _clean(refreshed.get("verification_fingerprint")) != recorded_verification_fingerprint
        ):
            return execution
        return _update_execution(
            execution_id=execution["execution_id"],
            status="completed",
            current_stage="normal_phase8_verified_and_approved",
            # Keep generation_id NULL: the receipt owns the exact generation.
            phase8_verification=refreshed,
            event_type="normal_verified_approval_observed",
            actor_label=actor_label,
            details={
                "generation_id": recorded_generation_id,
                "verification_fingerprint": recorded_verification_fingerprint,
            },
        )

    # Historical private-stage execution retains its original binding.
    if not execution.get("generation_id"):
        return execution
    generation = get_tailoring_generation(application_id, execution["generation_id"])
    if generation is None or generation.get("status") != "approved":
        return execution
    if execution["status"] in {"waiting_for_phase8", "completed"}:
        return execution
    return _update_execution(
        execution_id=execution["execution_id"],
        status="waiting_for_phase8",
        current_stage="approved_changed_output",
        event_type="existing_approval_observed",
        actor_label=actor_label,
        details={"generation_id": execution["generation_id"]},
    )


def run_or_reuse_phase9f_tailoring_phase8(
    *, application_id: int, actor_label: str = "Local user"
) -> dict[str, Any]:
    """Run existing authoritative Phase 8 only after matching approval."""
    execution = reconcile_phase9f_tailoring_approval(
        application_id=application_id, actor_label=actor_label
    )
    if execution is None or execution.get("status") != "waiting_for_phase8":
        raise Phase9FFExecutionError(
            "Phase 9F-F requires the exact changed draft to be approved before Phase 8.",
            code="phase8_approval_required",
            stage="phase8",
        )
    generation = get_tailoring_generation(application_id, execution["generation_id"])
    if generation is None or generation.get("status") != "approved":
        raise Phase9FFExecutionError(
            "The exact Phase 9F-F draft is no longer approved.",
            code="phase8_generation_not_approved",
            stage="phase8",
        )
    prepared = _prepare_frozen_phase8_context(execution)
    result = build_phase8_verification(
        baseline_report=prepared["baseline_report"],
        generation_state=generation,
        raw_jd_text=str(prepared["baseline_report"].get("raw_jd_text") or ""),
    )
    latest = save_tailoring_verification(
        application_id=application_id,
        generation_id=execution["generation_id"],
        result=result,
    )
    issues = _phase8_validity_issues(
        verification=latest,
        expected=result,
        execution=execution,
    )
    if issues:
        retryable = _update_execution(
            execution_id=execution["execution_id"],
            status="waiting_for_phase8",
            current_stage="phase8_verification_invalid",
            event_type="phase8_verification_rejected",
            actor_label=actor_label,
            details={
                "generation_id": execution["generation_id"],
                "verification_fingerprint": latest.get("verification_fingerprint"),
                "issues": issues,
            },
        )
        return {
            "execution": retryable,
            "verification": latest,
            "cache_status": "phase8_retry_required",
            "issues": issues,
        }
    return {
        "execution": _update_execution(
            execution_id=execution["execution_id"],
            status="completed",
            current_stage="phase8_verified",
            phase8_verification=latest,
            event_type="existing_phase8_completed",
            actor_label=actor_label,
            details={
                "generation_id": execution["generation_id"],
                "verification_fingerprint": latest.get("verification_fingerprint"),
            },
        ),
        "verification": latest,
    }


def run_or_reuse_phase9f_normal_generation_phase8(
    *,
    application_id: int,
    generation_id: str,
    actor_label: str = "Local user",
    starting_document_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run Phase 8 on the exact fitted normal generation before approval."""
    execution = get_phase9f_tailoring_execution(int(application_id))
    generation = get_tailoring_generation(
        int(application_id),
        str(generation_id),
    )
    if (
        not is_phase9f_normal_lifecycle_execution(execution)
        or generation is None
        or not _normal_generation_matches_context(
            execution=execution or {},
            generation=generation,
        )
        or not _normal_generation_is_approvable(generation)
        or _clean(generation.get("status")).lower()
        not in {"draft", "approved"}
    ):
        raise Phase9FFExecutionError(
            "Phase 8 requires the exact fitted, completed normal generation "
            "for this frozen Phase 9F-F context.",
            code="normal_phase8_generation_invalid",
            stage="phase8",
        )

    from tailoring.phase8_auto_verification import phase8_verification_is_current

    latest = get_latest_tailoring_verification(
        int(application_id), str(generation_id), read_only=True
    )
    try:
        receipt_is_current = phase8_verification_is_current(latest, generation)
    except (OSError, TypeError, ValueError, OverflowError):
        receipt_is_current = False
    requires_quality = bool((generation.get("fit_result") or {}).get("b228_base_preservation"))
    if receipt_is_current and requires_quality:
        receipt_is_current = _normal_quality_receipt_is_complete(latest, execution)
    if receipt_is_current:
        # A valid exact receipt bypasses frozen-baseline rebuilding and scoring.
        prepared = None
        source_contract = selected_source = None
        baseline_for_verification = {}
    else:
        prepared = _prepare_frozen_phase8_context(execution)
        source_contract = selected_source = None
        baseline_for_verification = prepared["baseline_report"]
        candidate_context = starting_document_context if isinstance(starting_document_context, dict) else {}
        candidate_baseline = candidate_context.get("baseline_report")
        candidate_contract = candidate_context.get("source_contract")
        candidate_analysis = (
            (candidate_baseline.get("meta") or {}).get("document_analysis")
            if isinstance(candidate_baseline, dict) else None
        )
        prepared_jd = str(baseline_for_verification.get("raw_jd_text") or "")
        if (
            isinstance(candidate_baseline, dict)
            and isinstance(candidate_analysis, dict)
            and prepared_jd
            and str(candidate_baseline.get("raw_jd_text") or "") == prepared_jd
        ):
            context_is_compatible = candidate_contract is None
            if isinstance(candidate_contract, dict):
                frozen_identity = execution.get("source_artifact") or {}
                context_is_compatible = (
                    candidate_contract.get("version") == "phase9f-v364-selected-base-source-docx-v1"
                    and candidate_contract.get("mode") == "selected_base_docx_only"
                    and candidate_contract.get("selected_base_docx_sha256") == frozen_identity.get("sha256")
                    and candidate_contract.get("selected_base_document_analysis_fingerprint")
                    == candidate_analysis.get("fingerprint")
                    and candidate_contract.get("selected_base_resume_text_sha256")
                    == candidate_analysis.get("resume_text_sha256")
                )
            if context_is_compatible:
                baseline_for_verification = deepcopy(candidate_baseline)
                source_contract = deepcopy(candidate_contract)
                if source_contract is not None:
                    selected_source = _resolve_prepared_source_artifact(
                        decision=prepared["decision"],
                        confirmation=prepared["confirmation"],
                        expected_identity=execution.get("source_artifact") or {},
                    )
    if not receipt_is_current and not (baseline_for_verification.get('meta') or {}).get('document_analysis'):
        # Handoff sessions have an immutable selected-source DOCX, but no
        # independently uploaded Initial DOCX. Never turn that missing Initial
        # into a fabricated historical receipt.
        from tailoring.phase9f_v364_document_reverify import build_frozen_selected_base_document_report
        frozen_artifact_identity = execution.get('source_artifact') or {}
        if (not isinstance(frozen_artifact_identity, dict)
                or not isinstance(frozen_artifact_identity.get('sha256'), str)
                or len(frozen_artifact_identity['sha256']) != 64
                or frozen_artifact_identity.get('artifact_type') != 'docx'):
            raise Phase9FFExecutionError(
                'Frozen Selected Base DOCX source identity was never established; cannot certify a new Phase 8 baseline.',
                code='phase8_selected_base_docx_not_frozen', stage='phase8')
        selected_source = _resolve_prepared_source_artifact(
            decision=prepared['decision'],
            confirmation=prepared['confirmation'],
            expected_identity=frozen_artifact_identity,
        )
        baseline_for_verification, source_contract = build_frozen_selected_base_document_report(
            baseline_report=baseline_for_verification,
            jd_text=str(baseline_for_verification.get('raw_jd_text') or ''),
            source_artifact=selected_source,
        )
    if receipt_is_current:
        # Reuse exact receipt and its saved scores; no repeated native scoring.
        result = latest
        cache_status = "hit"
    else:
        result = build_phase8_verification(
            baseline_report=baseline_for_verification,
            generation_state=generation,
            raw_jd_text=str(baseline_for_verification.get('raw_jd_text') or ''),
        )
        if source_contract is not None:
            result['starting_document_contract'] = source_contract
            result['verification_mode'] = 'selected_base_docx_vs_final_docx'
            # The already-sealed Initial role inside Phase 8 represents the first
            # starting document *for this handoff*. Expose its true Selected Base
            # role and do not claim a separate uploaded Initial comparison.
            result['initial_document_status'] = 'not_available_for_handoff'
        elif (execution.get('source_artifact') or {}).get('artifact_type') == 'docx':
            from tailoring.phase9f_native_bonus_v312b220 import bind_selected_base_docx
            try:
                selected_source = _resolve_prepared_source_artifact(
                    decision=prepared['decision'], confirmation=prepared['confirmation'],
                    expected_identity=execution['source_artifact'],
                )
                result['selected_base_bonus_binding'] = bind_selected_base_docx(
                    result['selected_base_analysis']['document_analysis'], selected_source)
            except (Phase9FFExecutionError, OSError, ValueError, KeyError, TypeError):
                # The optional bonus comparison needs byte authority. Phase 8's
                # existing document analysis and readiness keep their own contract.
                pass
        if requires_quality:
            from tailoring.b228_base_preservation import bind_normal_approval_policy

            result["b254e_content_quality"] = _b254e_content_quality_receipt(
                baseline=baseline_for_verification, generation=generation, verification=result,
                artifact=selected_source or (execution.get("source_artifact") or {}),
            )
            bind_normal_approval_policy(
                result, generation, raw_jd=str(baseline_for_verification.get("raw_jd_text") or ""),
                base_sha256=(execution.get("source_artifact") or {}).get("sha256"),
                base_docx=(selected_source or {}).get("artifact_bytes"),
            )
        require_current_normal_execution(execution)
        latest = save_tailoring_verification(
            application_id=int(application_id),
            generation_id=str(generation_id),
            result=result,
        )
        cache_status = "miss"
    already_approved = _clean(generation.get("status")).lower() == "approved"
    issues = [
        issue
        for issue in _phase8_validity_issues(
            verification=latest,
            expected=result,
            execution={**execution, "generation_id": str(generation_id)},
            require_approved=already_approved,
        )
        if issue != "verification_generation_mismatch"
    ]
    if issues:
        _record_normal_generation_event(
            execution=execution,
            event_type="normal_phase8_verification_rejected",
            actor_label=actor_label,
            details={
                "generation_id": str(generation_id),
                "verification_fingerprint": latest.get(
                    "verification_fingerprint"
                ),
                "issues": issues,
            },
        )
        return {
            "execution": execution,
            "verification": latest,
            "cache_status": "phase8_retry_required",
            "receipt_cache_status": cache_status,
            "issues": issues,
        }

    receipt_cache_status = cache_status
    outputs = deepcopy(execution.get("stage_outputs") or {})
    outputs["normal_lifecycle_adapter_version"] = PHASE9F_F_NORMAL_LIFECYCLE_VERSION
    outputs["normal_phase8"] = {
        "generation_id": str(generation_id),
        "verification_id": latest.get("verification_id"),
        "verification_fingerprint": latest.get("verification_fingerprint"),
        "verified_generation_snapshot_fingerprint": latest.get(
            "verified_generation_snapshot_fingerprint"
        ),
        "verified_before_approval": not already_approved,
    }

    if already_approved:
        status = "completed"
        current_stage = "normal_phase8_verified"
        event_type = "normal_phase8_completed"
        cache_status = "normal_phase8_completed"
    else:
        status = "waiting_for_approval"
        current_stage = "normal_phase8_verified_waiting_for_approval"
        event_type = "normal_phase8_preapproval_completed"
        cache_status = "normal_phase8_preapproval_completed"

    require_current_normal_execution(execution)
    updated = _update_execution(
        execution_id=execution["execution_id"],
        status=status,
        current_stage=current_stage,
        stage_outputs=outputs,
        # phase9f-normal-phase8-null-generation-binding-v1
        # Generation identity is already stored in outputs["normal_phase8"].
        phase8_verification=latest,
        event_type=event_type,
        actor_label=actor_label,
        details={
            "generation_id": str(generation_id),
            "verification_fingerprint": latest.get("verification_fingerprint"),
            "verified_before_approval": not already_approved,
        },
    )
    return {
        "execution": updated,
        "verification": latest,
        "cache_status": cache_status,
        "receipt_cache_status": receipt_cache_status,
    }
