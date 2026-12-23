"""Persistence for Phase 8 before/after verification results."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from database import tailoring_version_manager as base_manager
from tailoring.phase8_verification import (
    PHASE8_PREAPPROVAL_GATE_VERSION,
    PHASE8_VERIFICATION_VERSION,
    build_phase8_generation_snapshot_fingerprint,
    refresh_phase8_readiness,
    document_artifact_is_current,
)
from tailoring.job_match_ab_analysis import inspect_job_match_ab_lifecycle


_IMMUTABLE_ANALYSIS_FIELDS = (
    "before_stable_analysis",
    "after_stable_analysis",
    "job_match_ab",
    "document_analysis",
    "selected_base_analysis",
    "selected_base_job_match_ab",
)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    connection = base_manager._connect()
    connection.row_factory = sqlite3.Row
    return connection


def init_tailoring_verifications() -> None:
    connection = _connect()
    cursor = connection.cursor()
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS application_tailoring_verifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            application_id INTEGER NOT NULL,
            verification_id TEXT NOT NULL,
            generation_id TEXT NOT NULL,
            phase8_version TEXT NOT NULL,
            verification_mode TEXT NOT NULL,
            verification_fingerprint TEXT NOT NULL,
            result_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(application_id, verification_id)
        )
        """
    )
    cursor.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_tailoring_verification_generation
        ON application_tailoring_verifications (
            application_id,
            generation_id,
            created_at DESC
        )
        """
    )
    cursor.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_tailoring_verification_fingerprint
        ON application_tailoring_verifications (
            application_id,
            generation_id,
            verification_fingerprint
        )
        """
    )
    connection.commit()
    connection.close()


def _row_to_result(row: sqlite3.Row) -> dict[str, Any]:
    result = json.loads(str(row["result_json"] or "{}"))
    result.setdefault("verification_id", str(row["verification_id"]))
    result.setdefault("created_at", str(row["created_at"]))
    return result


def save_tailoring_verification(
    *,
    application_id: int,
    generation_id: str,
    result: dict[str, Any],
) -> dict[str, Any]:
    """Save once per exact verification fingerprint."""
    init_tailoring_verifications()
    fingerprint = str(
        result.get("verification_fingerprint") or ""
    ).strip()
    if not fingerprint:
        raise ValueError("verification_fingerprint is required.")

    connection = _connect()
    cursor = connection.cursor()
    cursor.execute(
        """
        SELECT *
        FROM application_tailoring_verifications
        WHERE application_id = ?
          AND generation_id = ?
          AND verification_fingerprint = ?
        ORDER BY created_at DESC, id DESC
        LIMIT 1
        """,
        (
            int(application_id),
            str(generation_id),
            fingerprint,
        ),
    )
    existing = cursor.fetchone()
    if existing is not None:
        existing_result = _row_to_result(existing)
        for field in _IMMUTABLE_ANALYSIS_FIELDS:
            if (
                field in existing_result
                and field in result
                and existing_result[field] != result[field]
            ):
                connection.close()
                raise ValueError(
                    "Saved Initial/Tailored Job Match analysis is immutable "
                    f"for this verification fingerprint ({field})."
                )
        stored = {
            **existing_result,
            **result,
            "verification_id": str(existing["verification_id"]),
            "created_at": str(existing["created_at"]),
        }

        comparable_existing = dict(existing_result)
        comparable_existing.pop("cache_status", None)
        comparable_stored = dict(stored)
        comparable_stored.pop("cache_status", None)
        changed = comparable_existing != comparable_stored

        if changed:
            cursor.execute(
                """
                UPDATE application_tailoring_verifications
                SET result_json = ?,
                    phase8_version = ?,
                    verification_mode = ?
                WHERE id = ?
                """,
                (
                    json.dumps(
                        stored,
                        ensure_ascii=False,
                        default=str,
                    ),
                    str(
                        stored.get("phase8_version")
                        or PHASE8_VERIFICATION_VERSION
                    ),
                    str(
                        stored.get("verification_mode")
                        or "zero_cost_deterministic"
                    ),
                    int(existing["id"]),
                ),
            )
            connection.commit()

        connection.close()
        stored["cache_status"] = (
            "hit_refreshed"
            if changed
            else "hit"
        )
        return stored

    verification_id = uuid.uuid4().hex
    created_at = _now()
    stored = {
        **result,
        "verification_id": verification_id,
        "created_at": created_at,
    }
    cursor.execute(
        """
        INSERT INTO application_tailoring_verifications (
            application_id,
            verification_id,
            generation_id,
            phase8_version,
            verification_mode,
            verification_fingerprint,
            result_json,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(application_id),
            verification_id,
            str(generation_id),
            str(
                result.get("phase8_version")
                or PHASE8_VERIFICATION_VERSION
            ),
            str(
                result.get("verification_mode")
                or "zero_cost_deterministic"
            ),
            fingerprint,
            json.dumps(
                stored,
                ensure_ascii=False,
                default=str,
            ),
            created_at,
        ),
    )
    connection.commit()
    connection.close()
    stored["cache_status"] = "miss"
    return stored


def get_latest_tailoring_verification(
    application_id: int,
    generation_id: str,
    *,
    read_only: bool = False,
) -> dict[str, Any] | None:
    if read_only:
        path = Path(base_manager.DB_PATH)
        if not path.is_file():
            return None
        connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        connection.row_factory = sqlite3.Row
    else:
        init_tailoring_verifications()
        connection = _connect()
    try:
        if read_only and connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'application_tailoring_verifications'"
        ).fetchone() is None:
            return None
        row = connection.execute(
            """
            SELECT *
            FROM application_tailoring_verifications
            WHERE application_id = ?
              AND generation_id = ?
            ORDER BY created_at DESC, id DESC
            LIMIT 1
            """,
            (int(application_id), str(generation_id)),
        ).fetchone()
        return _row_to_result(row) if row is not None else None
    finally:
        connection.close()


def get_tailoring_verification_approval_gate(
    application_id: int,
    generation_id: str,
) -> dict[str, Any]:
    """Return a fail-closed approval gate for one exact fitted generation."""
    from database.tailoring_generation_control import get_tailoring_generation

    generation = get_tailoring_generation(
        int(application_id),
        str(generation_id),
    )
    verification = get_latest_tailoring_verification(
        int(application_id),
        str(generation_id),
    )
    reasons: list[str] = []

    if generation is None:
        reasons.append("generation_missing")
        current_snapshot_fingerprint = ""
    else:
        current_snapshot_fingerprint = (
            build_phase8_generation_snapshot_fingerprint(generation)
        )

    if verification is None:
        reasons.append("verification_missing")
    else:
        if generation and not document_artifact_is_current(verification, generation):
            reasons.append('actual_final_document_changed_or_unavailable')
        if (
            str(verification.get("phase8_version") or "").strip()
            != PHASE8_VERIFICATION_VERSION
        ):
            reasons.append("phase8_version_mismatch")
        if verification.get("approval_ready") is not True:
            reasons.append("approval_readiness_failed")
        if generation:
            from tailoring.final_uniqueness_b249d import receipt_policy_is_current

            if not receipt_policy_is_current(verification, generation):
                reasons.append("achievement_uniqueness_requires_fresh_verification")
            elif (verification.get("b249d_uniqueness") or {}).get("status") not in (None, "checked"):
                reasons.append("achievement_uniqueness_approval_hold")
        if generation and (generation.get("fit_result") or {}).get("b228_base_preservation"):
            from tailoring.b228_base_preservation import recorded_approval_matches

            if not recorded_approval_matches(verification, generation):
                reasons.append("meaningful_improvement_or_original_base_unverified")
        if (
            str(verification.get("approval_gate_version") or "").strip()
            != PHASE8_PREAPPROVAL_GATE_VERSION
        ):
            reasons.append("approval_gate_version_mismatch")
        if (
            str(
                verification.get(
                    "verified_generation_snapshot_fingerprint"
                )
                or ""
            ).strip()
            != current_snapshot_fingerprint
        ):
            reasons.append("verified_generation_snapshot_mismatch")
        lifecycle = inspect_job_match_ab_lifecycle(
            verification.get("job_match_ab"),
            current_generation_snapshot_fingerprint=(
                current_snapshot_fingerprint
            ),
        )
        if lifecycle.get("state") != (
            "both_analyses_available_and_comparable"
        ):
            reasons.append(
                str(lifecycle.get("state") or "job_match_ab_not_current")
            )

    return {
        "ready": not reasons,
        "application_id": int(application_id),
        "generation_id": str(generation_id),
        "reasons": reasons,
        "generation": generation,
        "verification": verification,
        "current_snapshot_fingerprint": current_snapshot_fingerprint,
    }


def refresh_tailoring_verification_readiness(
    application_id: int,
    generation_id: str,
) -> dict[str, Any]:
    """Refresh lifecycle readiness only for a still-current verified output."""
    gate = get_tailoring_verification_approval_gate(
        int(application_id),
        str(generation_id),
    )
    if not gate["ready"]:
        raise ValueError(
            "The exact fitted generation does not have a current successful "
            "Phase 8 verification: " + ", ".join(gate["reasons"])
        )

    refreshed = refresh_phase8_readiness(
        gate["verification"],
        gate["generation"],
    )
    return save_tailoring_verification(
        application_id=int(application_id),
        generation_id=str(generation_id),
        result=refreshed,
    )


def list_tailoring_verifications(
    application_id: int,
) -> list[dict[str, Any]]:
    init_tailoring_verifications()
    connection = _connect()
    cursor = connection.cursor()
    cursor.execute(
        """
        SELECT *
        FROM application_tailoring_verifications
        WHERE application_id = ?
        ORDER BY created_at DESC, id DESC
        """,
        (int(application_id),),
    )
    rows = cursor.fetchall()
    connection.close()
    return [_row_to_result(row) for row in rows]


def delete_application_tailoring_verifications(
    application_id: int,
) -> int:
    init_tailoring_verifications()
    connection = _connect()
    cursor = connection.cursor()
    cursor.execute(
        """
        DELETE FROM application_tailoring_verifications
        WHERE application_id = ?
        """,
        (int(application_id),),
    )
    deleted = max(0, int(cursor.rowcount or 0))
    connection.commit()
    connection.close()
    return deleted
