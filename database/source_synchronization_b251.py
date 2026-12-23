"""B2.51 guarded same-session Evidence Library synchronization.

Historical Phase 9F executions and generated documents are immutable. A source
change creates an explicit confirmation revision and a fresh F execution.
No model, embedding, native fitting, or rendering calls occur here.
"""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sqlite3
from typing import Any

VERSION = "b251-evidence-source-synchronization-v1"


def evidence_snapshot_with_connection(connection: sqlite3.Connection) -> dict[str, Any]:
    """Read evidence in the *same transaction* as the D revision guard."""
    from database.user_profile_manager import _row_to_dict
    from tailoring.phase9f_tailoring_execution import build_frozen_evidence_snapshot
    present = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='user_evidence'"
    ).fetchone()
    if not present:
        return build_frozen_evidence_snapshot([])
    rows = connection.execute(
        """SELECT id, category, title, subtitle, description, period,
                  skills_json, tools_json, resume_header_tools_json,
                  resume_header_context_json, impact, source_type,
                  created_at, updated_at
           FROM user_evidence ORDER BY id"""
    ).fetchall()
    return build_frozen_evidence_snapshot([_row_to_dict(tuple(row)) for row in rows])


def _source_rows(snapshot: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {
        int(row["id"]): row for row in snapshot.get("rows", [])
        if isinstance(row, dict) and int(row.get("id") or 0) > 0
    }


def _semantic_evidence(row: dict[str, Any]) -> dict[str, Any]:
    # Timestamp-only updates must not cause an expensive regenerated résumé.
    return {k: v for k, v in row.items() if k not in (
        "created_at", "updated_at", "content_fingerprint"
    )}


def evidence_diff(frozen: dict[str, Any], current: dict[str, Any]) -> list[dict[str, Any]]:
    before, after = _source_rows(frozen), _source_rows(current)
    out: list[dict[str, Any]] = []
    for row_id in sorted(before.keys() | after.keys()):
        old, new = before.get(row_id), after.get(row_id)
        kind = ("added" if old is None else "removed" if new is None
                else "modified" if _semantic_evidence(old) != _semantic_evidence(new)
                else None)
        if kind:
            out.append({
                "id": row_id, "change": kind,
                "title": str((new or old).get("title") or ""),
            })
    return out


def _read_only_connection() -> sqlite3.Connection | None:
    from database.tailoring_version_manager import DB_PATH
    path = Path(DB_PATH)
    if not path.is_file():
        return None
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def preview_source_synchronization(application_id: int) -> dict[str, Any]:
    """Passive currentness preview; does not initialize or update any tables."""
    from database.phase9f_tailoring_execution_manager import get_phase9f_tailoring_execution
    from database.phase9f_application_confirmation_manager import get_phase9f_application_confirmation

    result: dict[str, Any] = {
        "application_id": int(application_id),
        "status": "unavailable",
        "changes": [], "can_sync": False,
        "master_update": False, "blueprint_update": False,
    }
    connection = _read_only_connection()
    if connection is None:
        return {**result, "reason": "Application database is unavailable."}
    try:
        confirmation = get_phase9f_application_confirmation(int(application_id))
        if not confirmation:
            return {**result, "reason": "No Phase 9F confirmed source. Select a Base in Step 3."}
        starting = (((confirmation.get("confirmation_snapshot") or {})
                    .get("phase9e_exact_decision") or {})
                    .get("starting_snapshot") or {})
        identity = starting.get("source_identity") or {}
        source_type = str(identity.get("source_type") or starting.get("source_type") or "")
        source_id = str(identity.get("source_id") or "")
        result["bound_source_type"] = source_type
        result["bound_source_id"] = source_id
        result["confirmation_id"] = confirmation["confirmation_id"]

        if source_type == "base_resume":
            active = connection.execute(
                "SELECT current_master_version_id FROM global_master_resume_state LIMIT 1"
            ).fetchone()
            result["current_master_version_id"] = str(active[0] or "") if active else ""
            result["master_update"] = bool(
                active and str(active[0] or "") != source_id
            )
        elif source_type == "global_blueprint":
            blueprint = connection.execute(
                "SELECT status, superseded_by_blueprint_id FROM global_blueprint_versions WHERE blueprint_id=?",
                (source_id,),
            ).fetchone()
            result["blueprint_update"] = not blueprint or str(blueprint[0]).lower() != "active"
        active_execution = get_phase9f_tailoring_execution(int(application_id))
        if not active_execution:
            return {**result, "status": "no_frozen_evidence",
                    "reason": "No frozen F execution yet. The next first execution will capture the current Evidence Library."}

        frozen = active_execution.get("evidence_snapshot") or {}
        current = evidence_snapshot_with_connection(connection)
        changes = evidence_diff(frozen, current)
        result.update({
            "changes": changes,
            "old_evidence_fingerprint": str(frozen.get("snapshot_fingerprint") or ""),
            "new_evidence_fingerprint": str(current.get("snapshot_fingerprint") or ""),
            "execution_id": str(active_execution.get("execution_id") or ""),
            "execution_status": str(active_execution.get("status") or ""),
        })
        if not changes:
            return {**result, "status": "current", "reason":
                    "Evidence Library matches the frozen working execution."}
        outputs = active_execution.get("stage_outputs") or {}
        requested = any(
            isinstance(value, dict) and value.get("status") == "requested"
            for value in outputs.values()
        )
        busy = str(active_execution.get("status") or "") == "running" or requested
        source_outdated = result["master_update"] or result["blueprint_update"]
        eligible = (
            confirmation.get("confirmed_intensity") in ("minor", "full")
            and not busy and not source_outdated
            and bool(result["old_evidence_fingerprint"])
            and bool(result["new_evidence_fingerprint"])
        )
        return {**result, "status": "changes_available" if eligible else "review_required",
                "can_sync": eligible,
                "reason": (
                    "Choose an updated starting source in Step 3 first."
                    if source_outdated else
                    "Finish or reconcile the active model attempt before syncing."
                    if busy else
                    "Evidence changes available for guarded same-Base reconfirmation."
                    if eligible else
                    "The selected source does not permit automatic evidence reconfirmation."
                )}
    except (sqlite3.Error, ValueError, KeyError, TypeError) as exc:
        return {**result, "status": "unavailable", "reason": str(exc)}
    finally:
        connection.close()


def verify_source_sync_in_transaction(
    connection: sqlite3.Connection,
    *,
    application_id: int,
    previous_confirmation_id: str,
    source_sync: dict[str, Any],
) -> None:
    """Reject TOCTOU, a different active F owner, or a changed source snapshot."""
    from database.phase9f_session_revision import active_execution_row
    from tailoring.phase9f_application_confirmation import Phase9FDConfirmationError
    execution = active_execution_row(connection, int(application_id))
    if (execution is None
            or execution["confirmation_id"] != previous_confirmation_id
            or execution["execution_id"] != source_sync.get("execution_id")
            or execution["evidence_snapshot_fingerprint"] != source_sync.get("old_evidence_fingerprint")):
        raise Phase9FDConfirmationError(
            "The active evidence execution changed. Review source changes again.",
            code="b251_execution_changed",
        )
    outputs = __import__("json").loads(execution["stage_outputs_json"] or "{}")
    if execution["status"] == "running" or any(
        isinstance(v, dict) and v.get("status") == "requested"
        for v in outputs.values()
    ):
        raise Phase9FDConfirmationError(
            "Resolve the active model attempt before source synchronization.",
            code="b251_execution_busy",
        )
    latest = evidence_snapshot_with_connection(connection)["snapshot_fingerprint"]
    if (latest != source_sync.get("new_evidence_fingerprint")
            or latest == source_sync.get("old_evidence_fingerprint")):
        raise Phase9FDConfirmationError(
            "Evidence changed again or was not modified. Review source changes.",
            code="b251_evidence_changed",
        )


def synchronize_evidence_sources(
    application_id: int, *,
    preview: dict[str, Any],
    explicitly_confirmed: bool,
) -> dict[str, Any]:
    """Explicitly rebind the same current Base with new frozen evidence identity."""
    if explicitly_confirmed is not True:
        raise ValueError("Explicit source synchronization approval is required.")
    current = preview_source_synchronization(int(application_id))
    for key in ("confirmation_id", "execution_id",
                "old_evidence_fingerprint", "new_evidence_fingerprint"):
        if current.get(key) != preview.get(key):
            raise ValueError("Source changed since preview. Review it again.")
    if not current.get("can_sync"):
        raise ValueError(str(current.get("reason") or "Cannot synchronize."))
    from database.phase9f_application_confirmation_manager import (
        get_phase9f_application_confirmation, confirm_phase9f_application_session,
    )
    from database.jd_library_manager import get_exact_job_description_for_application
    from database.phase9f_tailoring_execution_manager import prepare_or_reuse_phase9f_tailoring_execution
    from database.phase9f_application_confirmation_manager import _current_source_scope_with_connection, _connect
    from tailoring.phase9f_jd_intake import build_saved_exact_jd_snapshot
    from tailoring.phase9f_starting_source_ranking import rank_prepared_context
    from tailoring.phase9f_tailoring_intensity import recommend_tailoring_intensity

    old = get_phase9f_application_confirmation(int(application_id))
    if not old or old["confirmation_id"] != preview["confirmation_id"]:
        raise ValueError("Confirmed Base changed. Reload this Application Session.")
    jd = get_exact_job_description_for_application(int(application_id))
    if not jd:
        raise ValueError("The exact linked JD is unavailable.")
    jd_snapshot = build_saved_exact_jd_snapshot(jd)
    # Build current ranking using the same exact JD + authoritative source
    # resolver that normal D confirmation uses. This is deterministic (no LLM).
    connection = _connect()
    try:
        context, _, _, _ = _current_source_scope_with_connection(
            connection, exact_jd=jd_snapshot
        )
    finally:
        connection.close()
    ranking = rank_prepared_context(context)
    recommendation = recommend_tailoring_intensity(
        ranking, expected_ranking_input_fingerprint=ranking["ranking_input_fingerprint"]
    )
    selected = (((old["confirmation_snapshot"]).get("selected_candidate") or {})
                .get("normalized_source_fingerprint") or "")
    if not selected:
        raise ValueError("The frozen selected-source fingerprint is unavailable.")
    sync_identity = {
        "policy_version": VERSION,
        "execution_id": current["execution_id"],
        "old_evidence_fingerprint": current["old_evidence_fingerprint"],
        "new_evidence_fingerprint": current["new_evidence_fingerprint"],
    }
    updated = confirm_phase9f_application_session(
        phase9f_a_snapshot=jd_snapshot,
        persisted_exact_jd_snapshot=jd_snapshot,
        ranking_result=ranking,
        phase9f_c_recommendation=recommendation,
        confirmed_normalized_source_fingerprint=selected,
        confirmed_intensity=old["confirmed_intensity"],
        application_intent_id=f"b251-source-sync:{int(application_id)}",
        existing_application_id=int(application_id),
        reconfirm_confirmation_id=old["confirmation_id"],
        _source_sync_reconfirmation=sync_identity,
    )
    # A new F execution must snapshot the latest library. We do NOT copy the
    # old F execution's frozen evidence or section scope into the new revision.
    execution_result = prepare_or_reuse_phase9f_tailoring_execution(
        application_id=int(application_id),
    )
    new_execution = execution_result["execution"]
    if new_execution.get("evidence_snapshot_fingerprint") != current["new_evidence_fingerprint"]:
        raise RuntimeError(
            "A new confirmation was saved but the new execution does not match "
            "the reviewed evidence. Reopen the session; do not generate yet."
        )
    return {
        "status": "synchronized",
        "confirmation_id": updated["confirmation"]["confirmation_id"],
        "execution_id": new_execution["execution_id"],
        "source_changes": current["changes"],
        "historical_documents_rewritten": False,
    }


def synchronize_current_master(
    application_id: int, *,
    preview: dict[str, Any],
    explicitly_confirmed: bool,
) -> dict[str, Any]:
    """Reconfirm the newest Master as a different immutable starting-source version.

    Only applies to sessions that originally selected the Master, never
    automatically substitutes an unrelated Blueprint.
    """
    if explicitly_confirmed is not True:
        raise ValueError("Explicit Master Résumé synchronization approval is required.")
    latest = preview_source_synchronization(int(application_id))
    if (not latest.get("master_update")
            or latest.get("bound_source_type") != "base_resume"
            or latest.get("confirmation_id") != preview.get("confirmation_id")
            or latest.get("current_master_version_id") != preview.get("current_master_version_id")):
        raise ValueError("The Master source changed again or is not eligible. Review Step 3.")
    old = __import__(
        "database.phase9f_application_confirmation_manager", fromlist=["get_phase9f_application_confirmation"]
    ).get_phase9f_application_confirmation(int(application_id))
    if old is None or old["confirmed_intensity"] not in ("minor", "full"):
        raise ValueError("Only confirmed Minor/Full sessions can create a new Master revision.")
    from database.jd_library_manager import get_exact_job_description_for_application
    from database.phase9f_application_confirmation_manager import (
        _connect, _current_source_scope_with_connection,
        confirm_phase9f_application_session,
    )
    from database.phase9f_tailoring_execution_manager import (
        prepare_or_reuse_phase9f_tailoring_execution,
    )
    from tailoring.phase9f_jd_intake import build_saved_exact_jd_snapshot
    from tailoring.phase9f_starting_source_ranking import rank_prepared_context
    from tailoring.phase9f_tailoring_intensity import recommend_tailoring_intensity
    jd = get_exact_job_description_for_application(int(application_id))
    if not jd:
        raise ValueError("Exact linked JD unavailable.")
    exact = build_saved_exact_jd_snapshot(jd)
    conn = _connect()
    try:
        context, master, _, _ = _current_source_scope_with_connection(
            conn, exact_jd=exact
        )
    finally:
        conn.close()
    if (master is None
            or master.get("master_version_id") != preview["current_master_version_id"]):
        raise ValueError("Current Master changed. Review the synchronization preview.")
    current_candidates = [
        row for row in context.get("_normalized_sources") or []
        if row.get("source_type") == "base_resume"
        and str(row.get("source_id") or "") == str(master["master_version_id"])
    ]
    if len(current_candidates) != 1:
        raise ValueError("A unique eligible current Master was not found.")
    current_fingerprint = str(
        current_candidates[0].get("normalized_source_fingerprint") or ""
    )
    if not current_fingerprint:
        raise ValueError("Current Master source fingerprint is missing.")
    ranking = rank_prepared_context(context)
    recommendation = recommend_tailoring_intensity(
        ranking, expected_ranking_input_fingerprint=ranking["ranking_input_fingerprint"]
    )
    updated = confirm_phase9f_application_session(
        phase9f_a_snapshot=exact,
        persisted_exact_jd_snapshot=exact,
        ranking_result=ranking,
        phase9f_c_recommendation=recommendation,
        confirmed_normalized_source_fingerprint=current_fingerprint,
        confirmed_intensity=old["confirmed_intensity"],
        application_intent_id=f"b251-master-sync:{int(application_id)}",
        existing_application_id=int(application_id),
        reconfirm_confirmation_id=old["confirmation_id"],
    )
    execution = prepare_or_reuse_phase9f_tailoring_execution(
        application_id=int(application_id),
    )["execution"]
    if str(execution.get("source_id") or "") != str(preview["current_master_version_id"]):
        raise RuntimeError("New confirmation saved, but the current execution source is inconsistent.")
    return {
        "status": "synchronized_master",
        "confirmation_id": updated["confirmation"]["confirmation_id"],
        "execution_id": execution["execution_id"],
        "historical_documents_rewritten": False,
    }
