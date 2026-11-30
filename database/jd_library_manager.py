"""
database/jd_library_manager.py — canonical JD storage for analyzed jobs.

A job description is stored once per logical company/title/location identity.
Application sessions link to that canonical row through application_job_links.
Exact/revised posting text is retained in job_description_versions.

The migration is automatic and preserves existing job_descriptions rows.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from rag.jd_identity import (build_job_identity, normalize_field,
                             exact_source_version_id, source_version_matches)


DB_PATH = Path("data/applications.db")


def _connect(db_path=None) -> sqlite3.Connection:
    """Open SQLite and make sure the data folder exists."""
    path = Path(db_path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def _table_exists(cursor: sqlite3.Cursor, table_name: str) -> bool:
    cursor.execute(
        """
        SELECT 1
        FROM sqlite_master
        WHERE type = 'table' AND name = ?
        LIMIT 1
        """,
        (str(table_name),),
    )
    return cursor.fetchone() is not None


def _column_exists(cursor: sqlite3.Cursor, table_name: str, column_name: str) -> bool:
    cursor.execute(f"PRAGMA table_info({table_name})")
    return column_name in {str(row[1]) for row in cursor.fetchall()}


def _add_column_if_missing(
    cursor: sqlite3.Cursor,
    table_name: str,
    column_name: str,
    column_definition: str,
) -> None:
    if not _column_exists(cursor, table_name, column_name):
        cursor.execute(
            f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_definition}"
        )


def _safe_json_loads(value: str | None) -> dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _json_dumps(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False)


def _extract_location(jd_profile: dict[str, Any], explicit_location: str = "") -> str:
    if explicit_location.strip():
        return explicit_location.strip()

    for key in ("location", "job_location", "work_location"):
        value = jd_profile.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()

    locations = jd_profile.get("locations")
    if isinstance(locations, list):
        values = [str(item).strip() for item in locations if str(item).strip()]
        if values:
            return ", ".join(values)

    return ""


def _resolved_jd_profile_identity(
    jd_profile: dict[str, Any],
    *,
    title: str,
    company: str,
    location: str,
) -> dict[str, Any]:
    """Persist the exact identity values used to build the canonical JD ID."""
    resolved = dict(jd_profile)
    resolved["job_title"] = str(title or "").strip()
    resolved["company"] = str(company or "").strip()
    resolved["location"] = str(location or "").strip()
    return resolved


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _create_schema(cursor: sqlite3.Cursor) -> None:
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS job_descriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            application_id INTEGER,
            title TEXT,
            company TEXT,
            location TEXT,
            source_type TEXT,
            source_url TEXT,
            raw_text TEXT,
            jd_profile_json TEXT,
            canonical_jd_id TEXT,
            source_version_id TEXT,
            company_normalized TEXT,
            title_normalized TEXT,
            location_normalized TEXT,
            first_seen_at TEXT,
            last_seen_at TEXT,
            created_at TEXT,
            updated_at TEXT
        )
        """
    )

    legacy_columns = {
        "application_id": "INTEGER",
        "title": "TEXT",
        "company": "TEXT",
        "location": "TEXT",
        "source_type": "TEXT",
        "source_url": "TEXT",
        "raw_text": "TEXT",
        "jd_profile_json": "TEXT",
        "canonical_jd_id": "TEXT",
        "source_version_id": "TEXT",
        "company_normalized": "TEXT",
        "title_normalized": "TEXT",
        "location_normalized": "TEXT",
        "first_seen_at": "TEXT",
        "last_seen_at": "TEXT",
        "created_at": "TEXT",
        "updated_at": "TEXT",
    }
    for column_name, definition in legacy_columns.items():
        _add_column_if_missing(cursor, "job_descriptions", column_name, definition)

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS job_description_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_description_id INTEGER NOT NULL,
            source_version_id TEXT NOT NULL,
            raw_text TEXT NOT NULL,
            jd_profile_json TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(job_description_id, source_version_id)
        )
        """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS job_description_version_availability (
            job_description_id INTEGER NOT NULL,
            source_version_id TEXT NOT NULL,
            availability_status TEXT NOT NULL
                CHECK (availability_status IN ('available', 'archived')),
            archived_at TEXT,
            archived_by TEXT,
            archive_reason TEXT NOT NULL DEFAULT '',
            restored_at TEXT,
            restored_by TEXT,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (job_description_id, source_version_id)
        )
        """
    )
    cursor.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_jd_version_availability_status
        ON job_description_version_availability (
            availability_status,
            updated_at DESC
        )
        """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS application_job_links (
            application_id INTEGER PRIMARY KEY,
            job_description_id INTEGER NOT NULL,
            source_version_id TEXT NOT NULL,
            linked_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )

    # The old index encoded "one JD row per session". The link table owns that
    # constraint now, so retaining this index would misrepresent the new model.
    cursor.execute("DROP INDEX IF EXISTS idx_job_descriptions_application_id_unique")

    cursor.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_application_job_links_job_id
        ON application_job_links(job_description_id)
        """
    )
    cursor.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_job_description_versions_job_id
        ON job_description_versions(job_description_id)
        """
    )


def _resolve_write_version_id(cursor: sqlite3.Cursor, job_id: int, raw_text: str) -> str:
    """Reuse immutable exact text, including legacy IDs; never alias unequal text."""
    rows = cursor.execute(
        """SELECT source_version_id FROM job_description_versions
           WHERE job_description_id = ? AND raw_text = ?
           ORDER BY id ASC""", (job_id, raw_text),
    ).fetchall()
    for row in rows:
        version_id = str(row["source_version_id"])
        if source_version_matches(raw_text, version_id):
            return version_id
    return exact_source_version_id(raw_text)


def _upsert_version(
    cursor: sqlite3.Cursor,
    *,
    job_description_id: int,
    source_version_id: str,
    raw_text: str,
    jd_profile_json: str,
    created_at: str,
) -> bool:
    cursor.execute(
        """
        SELECT raw_text
        FROM job_description_versions
        WHERE job_description_id = ? AND source_version_id = ?
        """,
        (job_description_id, source_version_id),
    )
    existing = cursor.fetchone()
    existed = existing is not None
    if existed and str(existing["raw_text"]) != raw_text:
        raise ValueError("JD version ID collision: refusing to overwrite immutable text.")

    cursor.execute(
        """
        INSERT OR IGNORE INTO job_description_versions (
            job_description_id,
            source_version_id,
            raw_text,
            jd_profile_json,
            created_at
        )
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            job_description_id,
            source_version_id,
            raw_text,
            jd_profile_json,
            created_at,
        ),
    )
    return not existed


def _backfill_legacy_rows(
    cursor: sqlite3.Cursor,
    *,
    migrate_legacy_application_links: bool,
    migrate_legacy_version_table: bool,
) -> None:
    """Convert legacy rows while keeping the link table authoritative.

    ``job_descriptions.application_id`` is a compatibility field. It may seed
    ``application_job_links`` only when that table did not exist before schema
    creation. Once the link table exists, deleted/unlinked relationships must
    never be recreated from the legacy column.
    """
    cursor.execute(
        """
        SELECT *
        FROM job_descriptions
        ORDER BY id ASC
        """
    )
    rows = list(cursor.fetchall())

    canonical_owner: dict[str, int] = {}

    for row in rows:
        row_id = int(row["id"])
        raw_text = str(row["raw_text"] or "").strip()
        jd_profile = _safe_json_loads(row["jd_profile_json"])
        title = str(row["title"] or jd_profile.get("job_title") or "Untitled Job").strip()
        company = str(row["company"] or jd_profile.get("company") or "Unknown Company").strip()
        location = _extract_location(jd_profile, str(row["location"] or ""))

        identity = build_job_identity(
            company=company,
            title=title,
            location=location,
            raw_jd_text=raw_text,
        )
        canonical_id = identity.canonical_jd_id
        source_id = identity.source_version_id
        created_at = str(row["created_at"] or row["updated_at"] or _now())
        updated_at = str(row["updated_at"] or created_at)

        target_id = canonical_owner.get(canonical_id)
        if target_id is None:
            cursor.execute(
                """
                SELECT id
                FROM job_descriptions
                WHERE canonical_jd_id = ? AND id != ?
                ORDER BY id ASC
                LIMIT 1
                """,
                (canonical_id, row_id),
            )
            existing = cursor.fetchone()
            target_id = int(existing["id"]) if existing else row_id
            canonical_owner[canonical_id] = target_id

        # Startup must not replace an already-persisted exact ID with a
        # normalized ID. Legacy migration may still use its original ID.
        stored_id = str(row["source_version_id"] or "")
        if target_id == row_id and stored_id and source_version_matches(raw_text, stored_id):
            existing = cursor.execute(
                "SELECT raw_text FROM job_description_versions WHERE job_description_id=? AND source_version_id=?",
                (row_id, stored_id),
            ).fetchone()
            if existing is not None and str(existing["raw_text"]) == raw_text:
                source_id = stored_id
            elif existing is None and migrate_legacy_version_table:
                # First-time version-table migration: the canonical row is the
                # legacy source of truth. Preserve its reproducible ID so an
                # existing application link still resolves to the same posting.
                # Do not reconstruct missing historical versions on a modern DB.
                source_id = stored_id
            else:
                source_id = _resolve_write_version_id(cursor, target_id, raw_text)
        else:
            # Preserve the historical normalized ID when it is unoccupied;
            # split legacy collisions rather than dropping a distinct posting.
            existing = cursor.execute(
                "SELECT raw_text FROM job_description_versions WHERE job_description_id=? AND source_version_id=?",
                (target_id, source_id),
            ).fetchone()
            if existing is not None and str(existing["raw_text"]) != raw_text:
                source_id = _resolve_write_version_id(cursor, target_id, raw_text)
        _upsert_version(
            cursor,
            job_description_id=target_id,
            source_version_id=source_id,
            raw_text=raw_text,
            jd_profile_json=_json_dumps(jd_profile),
            created_at=created_at,
        )

        application_id = row["application_id"]
        if migrate_legacy_application_links and application_id is not None:
            cursor.execute(
                """
                INSERT INTO application_job_links (
                    application_id,
                    job_description_id,
                    source_version_id,
                    linked_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(application_id) DO NOTHING
                """,
                (int(application_id), target_id, source_id, created_at, updated_at),
            )

        if target_id == row_id:
            cursor.execute(
                """
                UPDATE job_descriptions
                SET
                    title = ?,
                    company = ?,
                    location = ?,
                    raw_text = ?,
                    jd_profile_json = ?,
                    canonical_jd_id = ?,
                    source_version_id = ?,
                    company_normalized = ?,
                    title_normalized = ?,
                    location_normalized = ?,
                    first_seen_at = COALESCE(first_seen_at, ?, created_at, ?),
                    last_seen_at = COALESCE(last_seen_at, updated_at, ?, ?),
                    created_at = COALESCE(created_at, ?),
                    updated_at = COALESCE(updated_at, ?)
                WHERE id = ?
                """,
                (
                    title,
                    company,
                    location,
                    raw_text,
                    _json_dumps(jd_profile),
                    canonical_id,
                    source_id,
                    identity.company_normalized,
                    identity.title_normalized,
                    identity.location_normalized,
                    created_at,
                    created_at,
                    updated_at,
                    updated_at,
                    created_at,
                    updated_at,
                    row_id,
                ),
            )
        else:
            cursor.execute(
                "DELETE FROM job_description_versions WHERE job_description_id = ?",
                (row_id,),
            )
            cursor.execute("DELETE FROM job_descriptions WHERE id = ?", (row_id,))

    # Re-point each canonical row's legacy application_id field to one current
    # link for backwards-compatible displays. The link table remains authoritative.
    cursor.execute("SELECT id FROM job_descriptions")
    for result in cursor.fetchall():
        job_id = int(result["id"])
        cursor.execute(
            """
            SELECT MIN(application_id) AS application_id
            FROM application_job_links
            WHERE job_description_id = ?
            """,
            (job_id,),
        )
        linked = cursor.fetchone()
        cursor.execute(
            "UPDATE job_descriptions SET application_id = ? WHERE id = ?",
            (linked["application_id"] if linked else None, job_id),
        )


def _repair_missing_version_identity_profiles(
    cursor: sqlite3.Cursor,
) -> None:
    # Reconcile exact-version identity metadata to the canonical JD row.
    #
    # job_descriptions owns canonical company/title/location. Older exact
    # version profiles can contain blank or stale non-empty identity metadata,
    # which makes exact saved-JD reconstruction fail closed.
    #
    # Repair only direct identity metadata. Requirements, skills,
    # responsibilities, raw text, source-version IDs, archive state, and
    # Application Session links remain unchanged.
    cursor.execute(
        """
        SELECT
            version.id AS version_id,
            version.jd_profile_json,
            jd.title,
            jd.company,
            jd.location
        FROM job_description_versions AS version
        JOIN job_descriptions AS jd
          ON jd.id = version.job_description_id
        """
    )

    for row in cursor.fetchall():
        profile = _safe_json_loads(row["jd_profile_json"])

        profile_title = str(
            profile.get("job_title") or profile.get("title") or ""
        ).strip()
        profile_company = str(
            profile.get("company") or profile.get("company_name") or ""
        ).strip()

        # A valid historical profile is immutable even if a later posting
        # uses different casing or punctuation for the same canonical job.
        if all(key in profile for key in ("job_title", "company", "location")) and profile_title and profile_company:
            prior = build_job_identity(company=profile_company, title=profile_title,
                                       location=_extract_location(profile, ""), raw_jd_text="")
            current = build_job_identity(company=str(row["company"] or ""), title=str(row["title"] or ""),
                                         location=str(row["location"] or ""), raw_jd_text="")
            if prior.canonical_jd_id == current.canonical_jd_id:
                continue
        resolved_title = str(
            row["title"] or profile_title or "Untitled Job"
        ).strip()
        resolved_company = str(
            row["company"] or profile_company or "Unknown Company"
        ).strip()
        resolved_location = str(row["location"] or "").strip()

        if (
            str(profile.get("job_title") or "").strip() == resolved_title
            and str(profile.get("company") or "").strip() == resolved_company
            and str(profile.get("location") or "").strip()
            == resolved_location
        ):
            continue

        resolved_profile = _resolved_jd_profile_identity(
            profile,
            title=resolved_title,
            company=resolved_company,
            location=resolved_location,
        )
        cursor.execute(
            """
            UPDATE job_description_versions
            SET jd_profile_json = ?
            WHERE id = ?
            """,
            (
                _json_dumps(resolved_profile),
                int(row["version_id"]),
            ),
        )


def init_jd_library(*, db_path=None) -> None:
    """Create/migrate the canonical JD schema and backfill legacy rows."""
    connection = _connect(db_path)
    try:
        cursor = connection.cursor()
        had_application_job_links = _table_exists(
            cursor,
            "application_job_links",
        )
        had_version_table = _table_exists(cursor, "job_description_versions")
        _create_schema(cursor)
        _backfill_legacy_rows(
            cursor,
            migrate_legacy_application_links=not had_application_job_links,
            migrate_legacy_version_table=not had_version_table,
        )
        _repair_missing_version_identity_profiles(cursor)
        cursor.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_job_descriptions_canonical_jd_id_unique
            ON job_descriptions(canonical_jd_id)
            WHERE canonical_jd_id IS NOT NULL
            """
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _find_compatible_canonical_row(
    cursor: sqlite3.Cursor,
    *,
    canonical_jd_id: str,
    company_normalized: str,
    title_normalized: str,
    location_normalized: str,
) -> sqlite3.Row | None:
    """Return only the row with the exact canonical identity.

    A source version is later verified by recomputing its canonical identity
    from its own persisted profile.  Linking a blank-location profile to a
    same-company/title row with a populated location would therefore create a
    version that can never satisfy that fail-closed guard.
    """
    cursor.execute(
        "SELECT * FROM job_descriptions WHERE canonical_jd_id = ?",
        (canonical_jd_id,),
    )
    return cursor.fetchone()


def _delete_orphaned_job(cursor: sqlite3.Cursor, job_description_id: int) -> dict[str, Any]:
    cursor.execute(
        "SELECT canonical_jd_id, source_type FROM job_descriptions WHERE id = ?",
        (job_description_id,),
    )
    row = cursor.fetchone()
    canonical_id = str(row["canonical_jd_id"] or "") if row else ""
    source_type = str(row["source_type"] or "") if row else ""

    cursor.execute(
        "SELECT COUNT(*) AS count FROM application_job_links WHERE job_description_id = ?",
        (job_description_id,),
    )
    remaining_count = int(cursor.fetchone()["count"])

    if remaining_count == 0 and source_type != "jd_library":
        cursor.execute(
            """
            DELETE FROM job_description_version_availability
            WHERE job_description_id = ?
            """,
            (job_description_id,),
        )
        cursor.execute(
            "DELETE FROM job_description_versions WHERE job_description_id = ?",
            (job_description_id,),
        )
        cursor.execute(
            "DELETE FROM job_descriptions WHERE id = ?",
            (job_description_id,),
        )
        return {
            "deleted": True,
            "job_description_id": job_description_id,
            "canonical_jd_id": canonical_id,
            "remaining_link_count": 0,
        }

    if remaining_count == 0:
        cursor.execute(
            "UPDATE job_descriptions SET application_id = NULL WHERE id = ?",
            (job_description_id,),
        )
        return {
            "deleted": False,
            "job_description_id": job_description_id,
            "canonical_jd_id": canonical_id,
            "remaining_link_count": 0,
            "retained_as_saved_jd": True,
        }

    cursor.execute(
        """
        SELECT MIN(application_id) AS application_id
        FROM application_job_links
        WHERE job_description_id = ?
        """,
        (job_description_id,),
    )
    replacement = cursor.fetchone()
    cursor.execute(
        "UPDATE job_descriptions SET application_id = ? WHERE id = ?",
        (replacement["application_id"], job_description_id),
    )
    return {
        "deleted": False,
        "job_description_id": job_description_id,
        "canonical_jd_id": canonical_id,
        "remaining_link_count": remaining_count,
    }


def save_or_link_job_description_for_application(
    *,
    application_id: int,
    raw_text: str,
    jd_profile: dict[str, Any],
    title: str = "",
    company: str = "",
    location: str = "",
    source_type: str = "application_session",
    source_url: str | None = "",
) -> dict[str, Any]:
    """
    Save/link a JD without duplicating its canonical row or Chroma version.

    Returns flags used by app.py to decide whether embeddings must be created.
    """
    cleaned_text = raw_text.strip()
    if not cleaned_text:
        raise ValueError("Job description text cannot be empty.")

    final_title = (
        title.strip()
        or str(jd_profile.get("job_title") or "Untitled Job").strip()
    )
    final_company = (
        company.strip()
        or str(jd_profile.get("company") or "Unknown Company").strip()
    )
    final_location = _extract_location(jd_profile, location)
    now = _now()

    identity = build_job_identity(
        company=final_company,
        title=final_title,
        location=final_location,
        raw_jd_text=cleaned_text,
    )
    resolved_profile = _resolved_jd_profile_identity(
        jd_profile,
        title=final_title,
        company=final_company,
        location=final_location,
    )
    profile_json = _json_dumps(resolved_profile)
    cleaned_source_url = str(source_url or "").strip()

    version_id = exact_source_version_id(cleaned_text)
    connection = _connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        cursor = connection.cursor()

        cursor.execute(
            "SELECT job_description_id FROM application_job_links WHERE application_id = ?",
            (application_id,),
        )
        existing_link = cursor.fetchone()
        previous_job_id = int(existing_link["job_description_id"]) if existing_link else None

        canonical_row = _find_compatible_canonical_row(
            cursor,
            canonical_jd_id=identity.canonical_jd_id,
            company_normalized=identity.company_normalized,
            title_normalized=identity.title_normalized,
            location_normalized=identity.location_normalized,
        )

        created_new_job = canonical_row is None
        if created_new_job:
            cursor.execute(
                """
                INSERT INTO job_descriptions (
                    application_id,
                    title,
                    company,
                    location,
                    source_type,
                    source_url,
                    raw_text,
                    jd_profile_json,
                    canonical_jd_id,
                    source_version_id,
                    company_normalized,
                    title_normalized,
                    location_normalized,
                    first_seen_at,
                    last_seen_at,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    application_id,
                    final_title,
                    final_company,
                    final_location,
                    source_type,
                    cleaned_source_url,
                    cleaned_text,
                    profile_json,
                    identity.canonical_jd_id,
                    version_id,
                    identity.company_normalized,
                    identity.title_normalized,
                    identity.location_normalized,
                    now,
                    now,
                    now,
                    now,
                ),
            )
            job_id = int(cursor.lastrowid)
            canonical_id = identity.canonical_jd_id
        else:
            job_id = int(canonical_row["id"])
            canonical_id = str(canonical_row["canonical_jd_id"])

        version_id = _resolve_write_version_id(cursor, job_id, cleaned_text)
        created_new_version = _upsert_version(
            cursor,
            job_description_id=job_id,
            source_version_id=version_id,
            raw_text=cleaned_text,
            jd_profile_json=profile_json,
            created_at=now,
        )

        if not created_new_job:
            cursor.execute(
                """
                UPDATE job_descriptions
                SET
                    title = ?,
                    company = ?,
                    location = ?,
                    source_type = CASE
                        WHEN source_type = 'jd_library' THEN source_type
                        ELSE ?
                    END,
                    source_url = CASE
                        WHEN source_type = 'jd_library' AND source_url <> ''
                            THEN source_url
                        WHEN ? IS NULL THEN source_url
                        ELSE ?
                    END,
                    last_seen_at = ?,
                    updated_at = ?,
                    application_id = COALESCE(application_id, ?)
                WHERE id = ?
                """,
                (
                    final_title,
                    final_company,
                    final_location,
                    source_type,
                    source_url,
                    cleaned_source_url,
                    now,
                    now,
                    application_id,
                    job_id,
                ),
            )

        # A new source version becomes the latest canonical representation.
        if created_new_job or created_new_version:
            cursor.execute(
                """
                UPDATE job_descriptions
                SET
                    raw_text = ?,
                    jd_profile_json = ?,
                    source_version_id = ?,
                    last_seen_at = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    cleaned_text,
                    profile_json,
                    version_id,
                    now,
                    now,
                    job_id,
                ),
            )

        created_new_link = existing_link is None or previous_job_id != job_id
        cursor.execute(
            """
            INSERT INTO application_job_links (
                application_id,
                job_description_id,
                source_version_id,
                linked_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(application_id) DO UPDATE SET
                job_description_id = excluded.job_description_id,
                source_version_id = excluded.source_version_id,
                updated_at = excluded.updated_at
            """,
            (
                application_id,
                job_id,
                version_id,
                now,
                now,
            ),
        )

        orphaned = None
        if previous_job_id is not None and previous_job_id != job_id:
            orphaned = _delete_orphaned_job(cursor, previous_job_id)

        connection.commit()
        return {
            "job_description_id": job_id,
            "canonical_jd_id": canonical_id,
            "source_version_id": version_id,
            "created_new_job": created_new_job,
            "created_new_version": created_new_version,
            "created_new_link": created_new_link,
            "needs_chroma_index": created_new_job or created_new_version,
            "orphaned_job_description_id": (
                orphaned["job_description_id"]
                if orphaned and orphaned["deleted"]
                else None
            ),
            "orphaned_canonical_jd_id": (
                orphaned["canonical_jd_id"]
                if orphaned and orphaned["deleted"]
                else None
            ),
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def save_or_update_job_description_for_application(**kwargs: Any) -> int:
    """Backward-compatible wrapper returning only the canonical JD row ID."""
    result = save_or_link_job_description_for_application(**kwargs)
    return int(result["job_description_id"])


def link_exact_job_description_with_connection(
    connection: sqlite3.Connection,
    *,
    application_id: int,
    persisted_exact_jd: dict[str, Any],
    linked_at: str,
    reuse_existing_link: bool = False,
) -> None:
    """Validate and link one already-persisted exact JD without committing."""
    if not isinstance(persisted_exact_jd, dict):
        raise ValueError("The persisted exact JD snapshot is required.")
    job_id = int(persisted_exact_jd.get("library_jd_id") or 0)
    version_id = str(
        persisted_exact_jd.get("source_version_id") or ""
    ).strip()
    row = connection.execute(
        """
        SELECT
            jd.canonical_jd_id,
            version.raw_text,
            version.jd_profile_json
        FROM job_descriptions AS jd
        JOIN job_description_versions AS version
          ON version.job_description_id = jd.id
        WHERE jd.id = ? AND version.source_version_id = ?
        LIMIT 1
        """,
        (job_id, version_id),
    ).fetchone()
    if row is None:
        raise ValueError("The exact persisted JD version no longer exists.")
    raw_text = str(row["raw_text"] or "")
    profile = _safe_json_loads(row["jd_profile_json"])
    if (
        str(row["canonical_jd_id"] or "")
        != str(persisted_exact_jd.get("canonical_jd_id") or "")
        or raw_text != str(persisted_exact_jd.get("raw_text") or "")
        or profile != (persisted_exact_jd.get("jd_profile") or {})
        or hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
        != str(persisted_exact_jd.get("raw_jd_sha256") or "")
    ):
        raise ValueError(
            "The exact persisted JD changed after Phase 9F-A preparation."
        )
    if reuse_existing_link:
        existing = connection.execute('SELECT job_description_id, source_version_id FROM application_job_links WHERE application_id=?', (int(application_id),)).fetchone()
        if existing is None or int(existing['job_description_id']) != job_id or str(existing['source_version_id']) != version_id:
            raise ValueError('The existing application JD link differs; source reconfirmation cannot replace it.')
        return
    connection.execute(
        """
        INSERT INTO application_job_links (
            application_id, job_description_id, source_version_id,
            linked_at, updated_at
        ) VALUES (?, ?, ?, ?, ?)
        """,
        (
            int(application_id),
            job_id,
            version_id,
            str(linked_at),
            str(linked_at),
        ),
    )


def get_recent_job_descriptions(limit: int = 20) -> list[tuple]:
    """Return unique canonical JDs, not one row per application session."""
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT
                jd.id,
                MIN(link.application_id) AS application_id,
                jd.title,
                jd.company,
                jd.source_type,
                COALESCE(jd.last_seen_at, jd.updated_at, jd.created_at) AS seen_at
            FROM job_descriptions AS jd
            LEFT JOIN application_job_links AS link
                ON link.job_description_id = jd.id
            GROUP BY jd.id
            ORDER BY seen_at DESC, jd.id DESC
            LIMIT ?
            """,
            (limit,),
        )
        return [tuple(row) for row in cursor.fetchall()]
    finally:
        connection.close()


def get_job_description_by_id(jd_id: int) -> dict[str, Any] | None:
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute("SELECT * FROM job_descriptions WHERE id = ?", (jd_id,))
        row = cursor.fetchone()
        if row is None:
            return None

        cursor.execute(
            """
            SELECT application_id
            FROM application_job_links
            WHERE job_description_id = ?
            ORDER BY application_id ASC
            """,
            (jd_id,),
        )
        application_ids = [int(item["application_id"]) for item in cursor.fetchall()]

        return {
            "id": jd_id,
            "application_id": application_ids[0] if application_ids else row["application_id"],
            "application_ids": application_ids,
            "application_count": len(application_ids),
            "title": row["title"],
            "company": row["company"],
            "location": row["location"] or "",
            "source_type": row["source_type"],
            "source_url": row["source_url"],
            "raw_text": row["raw_text"],
            "jd_profile": _safe_json_loads(row["jd_profile_json"]),
            "canonical_jd_id": row["canonical_jd_id"],
            "source_version_id": row["source_version_id"],
            "company_normalized": row["company_normalized"],
            "title_normalized": row["title_normalized"],
            "location_normalized": row["location_normalized"],
            "first_seen_at": row["first_seen_at"],
            "last_seen_at": row["last_seen_at"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
    finally:
        connection.close()


def save_job_description_to_library(
    *,
    raw_text: str,
    jd_profile: dict[str, Any],
    title: str = "",
    company: str = "",
    location: str = "",
    source_url: str = "",
    db_path=None,
) -> dict[str, Any]:
    """Persist/reuse one standalone JD without creating an application link."""
    cleaned_text = str(raw_text or "").strip()
    if not cleaned_text:
        raise ValueError("Job description text cannot be empty.")
    if not isinstance(jd_profile, dict) or not jd_profile:
        raise ValueError("A structured job-description profile is required.")

    final_title = str(title or jd_profile.get("job_title") or "").strip()
    final_company = str(company or jd_profile.get("company") or "").strip()
    final_location = _extract_location(jd_profile, location)
    if not final_title or not final_company:
        raise ValueError(
            "Saving to the JD Library requires a job title and company. "
            "Add the missing metadata rather than saving an ambiguous identity."
        )

    identity = build_job_identity(
        company=final_company,
        title=final_title,
        location=final_location,
        raw_jd_text=cleaned_text,
    )
    profile = dict(jd_profile)
    profile["job_title"] = final_title
    profile["company"] = final_company
    profile["location"] = final_location
    profile_json = _json_dumps(profile)
    now = _now()

    version_id = exact_source_version_id(cleaned_text)
    connection = _connect(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        cursor = connection.cursor()
        canonical_row = _find_compatible_canonical_row(
            cursor,
            canonical_jd_id=identity.canonical_jd_id,
            company_normalized=identity.company_normalized,
            title_normalized=identity.title_normalized,
            location_normalized=identity.location_normalized,
        )
        created_new_job = canonical_row is None
        if created_new_job:
            cursor.execute(
                """
                INSERT INTO job_descriptions (
                    application_id, title, company, location, source_type,
                    source_url, raw_text, jd_profile_json, canonical_jd_id,
                    source_version_id, company_normalized, title_normalized,
                    location_normalized, first_seen_at, last_seen_at,
                    created_at, updated_at
                ) VALUES (NULL, ?, ?, ?, 'jd_library', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    final_title,
                    final_company,
                    final_location,
                    str(source_url or "").strip(),
                    cleaned_text,
                    profile_json,
                    identity.canonical_jd_id,
                    version_id,
                    identity.company_normalized,
                    identity.title_normalized,
                    identity.location_normalized,
                    now,
                    now,
                    now,
                    now,
                ),
            )
            job_id = int(cursor.lastrowid)
        else:
            job_id = int(canonical_row["id"])

        version_id = _resolve_write_version_id(cursor, job_id, cleaned_text)
        created_new_version = _upsert_version(
            cursor,
            job_description_id=job_id,
            source_version_id=version_id,
            raw_text=cleaned_text,
            jd_profile_json=profile_json,
            created_at=now,
        )
        cursor.execute(
            """
            UPDATE job_descriptions
            SET title = ?, company = ?, location = ?, source_type = 'jd_library',
                source_url = CASE WHEN ? <> '' THEN ? ELSE source_url END,
                last_seen_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                final_title,
                final_company,
                final_location,
                str(source_url or "").strip(),
                str(source_url or "").strip(),
                now,
                now,
                job_id,
            ),
        )
        if created_new_job or created_new_version:
            cursor.execute(
                """
                UPDATE job_descriptions
                SET raw_text = ?, jd_profile_json = ?, source_version_id = ?,
                    last_seen_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    cleaned_text,
                    profile_json,
                    version_id,
                    now,
                    now,
                    job_id,
                ),
            )
        connection.commit()
        return {
            "job_description_id": job_id,
            "canonical_jd_id": identity.canonical_jd_id,
            "source_version_id": version_id,
            "created_new_job": created_new_job,
            "created_new_version": created_new_version,
            "created_new_link": False,
            "needs_chroma_index": created_new_job or created_new_version,
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def get_job_description_by_application_id(application_id: int) -> dict[str, Any] | None:
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT job_description_id
            FROM application_job_links
            WHERE application_id = ?
            """,
            (application_id,),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        job_id = int(row["job_description_id"])
    finally:
        connection.close()
    return get_job_description_by_id(job_id)


def get_exact_job_description_for_application(
    application_id: int,
) -> dict[str, Any] | None:
    """Return the exact JD version linked to one application.

    Unlike ``get_job_description_by_application_id``, this resolver joins the
    stored ``source_version_id`` to ``job_description_versions``.  All text,
    profile, hashes, and canonical requirements in the returned snapshot are
    therefore derived from that one immutable linked version.
    """
    connection = _connect()
    try:
        return exact_job_description_for_application_with_connection(connection, application_id)
    finally:
        connection.close()


def exact_job_description_for_application_with_connection(
    connection: sqlite3.Connection, application_id: int,
) -> dict[str, Any] | None:
    from analysis_stability.stable_evidence_scoring import canonicalise_requirements

    row = connection.execute(
        """
        SELECT
            link.application_id,
            link.job_description_id,
            link.source_version_id AS linked_source_version_id,
            link.linked_at,
            link.updated_at AS link_updated_at,
            version.raw_text AS version_raw_text,
            version.jd_profile_json AS version_jd_profile_json,
            version.created_at AS version_created_at,
            jd.canonical_jd_id
        FROM application_job_links AS link
        JOIN job_descriptions AS jd
          ON jd.id = link.job_description_id
        JOIN job_description_versions AS version
          ON version.job_description_id = link.job_description_id
         AND version.source_version_id = link.source_version_id
        WHERE link.application_id = ?
        LIMIT 1
        """,
        (int(application_id),),
    ).fetchone()

    if row is None:
        return None

    raw_text = str(row["version_raw_text"] or "")
    profile = _safe_json_loads(row["version_jd_profile_json"])
    if not raw_text.strip() or not isinstance(profile, dict) or not profile:
        raise ValueError(
            "The linked JD version is missing its raw text or parsed profile."
        )

    title = str(profile.get("job_title") or profile.get("title") or "").strip()
    company = str(
        profile.get("company") or profile.get("company_name") or ""
    ).strip()
    location = _extract_location(profile, "")
    if not title or not company:
        raise ValueError(
            "The linked JD version lacks title/company identity in its profile."
        )

    identity = build_job_identity(
        company=company,
        title=title,
        location=location,
        raw_jd_text=raw_text,
    )
    linked_version = str(row["linked_source_version_id"] or "")
    stored_canonical_id = str(row["canonical_jd_id"] or "")
    if not source_version_matches(raw_text, linked_version):
        raise ValueError(
            "The linked JD source-version identity does not reproduce from its text."
        )
    if identity.canonical_jd_id != stored_canonical_id:
        raise ValueError(
            "The linked JD canonical identity does not reproduce from its profile."
        )

    canonical = canonicalise_requirements(
        jd_profile=profile,
        raw_jd_text=raw_text,
    )
    requirement_rows = [
        dict(requirement)
        for requirement in canonical.get("requirements", [])
        if isinstance(requirement, dict)
    ]
    compact_rows = [
        {
            "requirement_id": str(row.get("requirement_id") or ""),
            "text": " ".join(str(row.get("text") or "").split()),
            "importance": str(row.get("importance") or ""),
            "atomic_group_id": str(row.get("atomic_group_id") or ""),
            "group_weight_fraction": row.get("group_weight_fraction"),
        }
        for row in requirement_rows
    ]
    canonical_payload = json.dumps(
        compact_rows,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )

    return {
        "id": int(row["job_description_id"]),
        "library_jd_id": int(row["job_description_id"]),
        "application_id": int(row["application_id"]),
        "title": title,
        "company": company,
        "location": location,
        "raw_text": raw_text,
        "jd_profile": profile,
        "canonical_jd_id": stored_canonical_id,
        "source_version_id": linked_version,
        "raw_jd_sha256": hashlib.sha256(raw_text.encode("utf-8")).hexdigest(),
        "canonical_requirements": requirement_rows,
        "canonical_requirement_ids": sorted(
            str(requirement.get("requirement_id") or "")
            for requirement in requirement_rows
            if str(requirement.get("requirement_id") or "").strip()
        ),
        "canonical_requirement_fingerprint": hashlib.sha256(
            canonical_payload.encode("utf-8")
        ).hexdigest(),
        "canonicalisation": canonical,
        "source_application_link": {
            "application_id": int(row["application_id"]),
            "job_description_id": int(row["job_description_id"]),
            "source_version_id": linked_version,
            "linked_at": str(row["linked_at"] or ""),
            "updated_at": str(row["link_updated_at"] or ""),
        },
        "version_created_at": str(row["version_created_at"] or ""),
    }


def get_all_job_descriptions(limit: int = 200) -> list[dict[str, Any]]:
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT id
            FROM job_descriptions
            ORDER BY COALESCE(last_seen_at, updated_at, created_at) DESC, id DESC
            LIMIT ?
            """,
            (limit,),
        )
        ids = [int(row["id"]) for row in cursor.fetchall()]
    finally:
        connection.close()

    return [job for job_id in ids if (job := get_job_description_by_id(job_id))]


def get_jd_library_stats() -> dict[str, int]:
    connection = _connect()
    try:
        cursor = connection.cursor()
        stats: dict[str, int] = {}
        for key, table in (
            ("canonical_jobs", "job_descriptions"),
            ("versions", "job_description_versions"),
            ("session_links", "application_job_links"),
        ):
            cursor.execute(f"SELECT COUNT(*) AS count FROM {table}")
            stats[key] = int(cursor.fetchone()["count"])
        return stats
    finally:
        connection.close()


def delete_job_description(jd_id: int) -> None:
    """Delete a canonical JD, all versions and all session links."""
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute(
            "DELETE FROM application_job_links WHERE job_description_id = ?",
            (jd_id,),
        )
        cursor.execute(
            """
            DELETE FROM job_description_version_availability
            WHERE job_description_id = ?
            """,
            (jd_id,),
        )
        cursor.execute(
            "DELETE FROM job_description_versions WHERE job_description_id = ?",
            (jd_id,),
        )
        cursor.execute("DELETE FROM job_descriptions WHERE id = ?", (jd_id,))
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def unlink_job_description_from_application(application_id: int) -> dict[str, Any]:
    """Unlink one session; delete the canonical JD only when no sessions remain."""
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute(
            "SELECT job_description_id FROM application_job_links WHERE application_id = ?",
            (application_id,),
        )
        row = cursor.fetchone()
        if row is None:
            return {
                "job_description_id": None,
                "canonical_jd_id": None,
                "deleted_canonical_job": False,
                "remaining_link_count": 0,
            }

        job_id = int(row["job_description_id"])
        cursor.execute(
            "DELETE FROM application_job_links WHERE application_id = ?",
            (application_id,),
        )
        result = _delete_orphaned_job(cursor, job_id)
        connection.commit()
        return {
            "job_description_id": job_id,
            "canonical_jd_id": result["canonical_jd_id"],
            "deleted_canonical_job": bool(result["deleted"]),
            "remaining_link_count": int(result["remaining_link_count"]),
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def delete_job_description_by_application_id(application_id: int) -> None:
    """Backward-compatible wrapper around session unlinking."""
    unlink_job_description_from_application(application_id)


def get_job_description_versions(
    jd_id: int,
    *,
    include_archived: bool = False,
) -> list[dict[str, Any]]:
    """Return stored exact versions newest-first.

    Archived rows are hidden from normal reuse by default. Callers resolving a
    historical Application Session should continue using the exact-version
    resolvers, which intentionally ignore this availability projection.
    """
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT
                version.source_version_id,
                version.raw_text,
                version.jd_profile_json,
                version.created_at,
                COALESCE(
                    availability.availability_status,
                    'available'
                ) AS availability_status,
                COALESCE(availability.archived_at, '') AS archived_at,
                COALESCE(availability.archived_by, '') AS archived_by,
                COALESCE(availability.archive_reason, '') AS archive_reason,
                COALESCE(availability.restored_at, '') AS restored_at,
                COALESCE(availability.restored_by, '') AS restored_by,
                COALESCE(availability.updated_at, '') AS availability_updated_at
            FROM job_description_versions AS version
            LEFT JOIN job_description_version_availability AS availability
              ON availability.job_description_id = version.job_description_id
             AND availability.source_version_id = version.source_version_id
            WHERE version.job_description_id = ?
              AND (
                    ? = 1
                    OR COALESCE(
                        availability.availability_status,
                        'available'
                    ) = 'available'
              )
            ORDER BY version.created_at DESC, version.id DESC
            """,
            (int(jd_id), 1 if include_archived else 0),
        )
        return [
            {
                "source_version_id": str(row["source_version_id"] or ""),
                "raw_text": str(row["raw_text"] or ""),
                "jd_profile": _safe_json_loads(row["jd_profile_json"]),
                "created_at": str(row["created_at"] or ""),
                "availability_status": str(
                    row["availability_status"] or "available"
                ),
                "is_archived": (
                    str(row["availability_status"] or "") == "archived"
                ),
                "archived_at": str(row["archived_at"] or ""),
                "archived_by": str(row["archived_by"] or ""),
                "archive_reason": str(row["archive_reason"] or ""),
                "restored_at": str(row["restored_at"] or ""),
                "restored_by": str(row["restored_by"] or ""),
                "availability_updated_at": str(
                    row["availability_updated_at"] or ""
                ),
            }
            for row in cursor.fetchall()
        ]
    finally:
        connection.close()


def _version_reference_count(
    cursor: sqlite3.Cursor,
    *,
    jd_id: int,
    source_version_id: str,
) -> int:
    cursor.execute(
        """
        SELECT COUNT(*) AS count
        FROM application_job_links
        WHERE job_description_id = ? AND source_version_id = ?
        """,
        (int(jd_id), str(source_version_id)),
    )
    return int(cursor.fetchone()["count"])


def _latest_available_version(
    cursor: sqlite3.Cursor,
    *,
    jd_id: int,
    excluding_source_version_id: str = "",
) -> sqlite3.Row | None:
    cursor.execute(
        """
        SELECT
            version.source_version_id,
            version.raw_text,
            version.jd_profile_json,
            version.created_at
        FROM job_description_versions AS version
        LEFT JOIN job_description_version_availability AS availability
          ON availability.job_description_id = version.job_description_id
         AND availability.source_version_id = version.source_version_id
        WHERE version.job_description_id = ?
          AND version.source_version_id != ?
          AND COALESCE(
                availability.availability_status,
                'available'
              ) = 'available'
        ORDER BY version.created_at DESC, version.id DESC
        LIMIT 1
        """,
        (int(jd_id), str(excluding_source_version_id or "")),
    )
    return cursor.fetchone()


def _promote_canonical_version(
    cursor: sqlite3.Cursor,
    *,
    jd_id: int,
    version: sqlite3.Row,
) -> None:
    now = _now()
    cursor.execute(
        """
        UPDATE job_descriptions
        SET raw_text = ?,
            jd_profile_json = ?,
            source_version_id = ?,
            last_seen_at = ?,
            updated_at = ?
        WHERE id = ?
        """,
        (
            str(version["raw_text"] or ""),
            str(version["jd_profile_json"] or ""),
            str(version["source_version_id"] or ""),
            now,
            now,
            int(jd_id),
        ),
    )


def archive_job_description_version(
    jd_id: int,
    source_version_id: str,
    *,
    reason: str = "",
    actor_label: str = "Local user",
) -> dict[str, Any]:
    """Hide one exact version from normal reuse without deleting history."""
    init_jd_library()
    jd_id = int(jd_id)
    source_version_id = str(source_version_id or "").strip()
    if jd_id <= 0 or not source_version_id:
        raise ValueError(
            "A canonical JD ID and exact source-version ID are required."
        )

    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute("BEGIN IMMEDIATE")
        cursor.execute(
            """
            SELECT
                version.source_version_id,
                jd.source_version_id AS canonical_source_version_id,
                COALESCE(
                    availability.availability_status,
                    'available'
                ) AS availability_status
            FROM job_description_versions AS version
            JOIN job_descriptions AS jd
              ON jd.id = version.job_description_id
            LEFT JOIN job_description_version_availability AS availability
              ON availability.job_description_id = version.job_description_id
             AND availability.source_version_id = version.source_version_id
            WHERE version.job_description_id = ?
              AND version.source_version_id = ?
            LIMIT 1
            """,
            (jd_id, source_version_id),
        )
        target = cursor.fetchone()
        if target is None:
            raise ValueError("The exact JD version was not found.")

        if str(target["availability_status"] or "") == "archived":
            connection.rollback()
            return {
                "status": "already_archived",
                "job_description_id": jd_id,
                "source_version_id": source_version_id,
                "needs_chroma_reindex": False,
            }

        replacement = _latest_available_version(
            cursor,
            jd_id=jd_id,
            excluding_source_version_id=source_version_id,
        )
        if replacement is None:
            raise ValueError(
                "Cannot archive the last available exact JD version. "
                "Keep at least one normal version selectable."
            )

        now = _now()
        cursor.execute(
            """
            INSERT INTO job_description_version_availability (
                job_description_id,
                source_version_id,
                availability_status,
                archived_at,
                archived_by,
                archive_reason,
                restored_at,
                restored_by,
                updated_at
            )
            VALUES (?, ?, 'archived', ?, ?, ?, NULL, NULL, ?)
            ON CONFLICT(job_description_id, source_version_id) DO UPDATE SET
                availability_status = 'archived',
                archived_at = excluded.archived_at,
                archived_by = excluded.archived_by,
                archive_reason = excluded.archive_reason,
                restored_at = NULL,
                restored_by = NULL,
                updated_at = excluded.updated_at
            """,
            (
                jd_id,
                source_version_id,
                now,
                str(actor_label or "Local user").strip() or "Local user",
                str(reason or "").strip(),
                now,
            ),
        )

        was_canonical = (
            str(target["canonical_source_version_id"] or "")
            == source_version_id
        )
        if was_canonical:
            _promote_canonical_version(
                cursor,
                jd_id=jd_id,
                version=replacement,
            )

        reference_count = _version_reference_count(
            cursor,
            jd_id=jd_id,
            source_version_id=source_version_id,
        )
        connection.commit()
        return {
            "status": "archived",
            "job_description_id": jd_id,
            "source_version_id": source_version_id,
            "archived_at": now,
            "linked_application_count": reference_count,
            "needs_chroma_reindex": was_canonical,
            "promoted_source_version_id": (
                str(replacement["source_version_id"] or "")
                if was_canonical
                else ""
            ),
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def restore_job_description_version(
    jd_id: int,
    source_version_id: str,
    *,
    actor_label: str = "Local user",
) -> dict[str, Any]:
    """Restore an archived exact version to the normal Tailor Resume picker."""
    init_jd_library()
    jd_id = int(jd_id)
    source_version_id = str(source_version_id or "").strip()
    if jd_id <= 0 or not source_version_id:
        raise ValueError(
            "A canonical JD ID and exact source-version ID are required."
        )

    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute("BEGIN IMMEDIATE")
        cursor.execute(
            """
            SELECT 1
            FROM job_description_versions
            WHERE job_description_id = ? AND source_version_id = ?
            LIMIT 1
            """,
            (jd_id, source_version_id),
        )
        if cursor.fetchone() is None:
            raise ValueError("The exact JD version was not found.")

        cursor.execute(
            """
            SELECT availability_status
            FROM job_description_version_availability
            WHERE job_description_id = ? AND source_version_id = ?
            LIMIT 1
            """,
            (jd_id, source_version_id),
        )
        current = cursor.fetchone()
        if current is None or str(current["availability_status"]) == "available":
            connection.rollback()
            return {
                "status": "already_available",
                "job_description_id": jd_id,
                "source_version_id": source_version_id,
            }

        now = _now()
        cursor.execute(
            """
            UPDATE job_description_version_availability
            SET availability_status = 'available',
                restored_at = ?,
                restored_by = ?,
                updated_at = ?
            WHERE job_description_id = ? AND source_version_id = ?
            """,
            (
                now,
                str(actor_label or "Local user").strip() or "Local user",
                now,
                jd_id,
                source_version_id,
            ),
        )
        connection.commit()
        return {
            "status": "restored",
            "job_description_id": jd_id,
            "source_version_id": source_version_id,
            "restored_at": now,
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def get_jd_library_cleanup_preview() -> dict[str, Any]:
    """Return read-only cleanup candidates; nothing is deleted here."""
    init_jd_library()
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT
                version.job_description_id,
                version.source_version_id,
                version.created_at,
                jd.company,
                jd.title,
                COALESCE(availability.archive_reason, '') AS archive_reason,
                (
                    SELECT COUNT(*)
                    FROM application_job_links AS link
                    WHERE link.job_description_id = version.job_description_id
                      AND link.source_version_id = version.source_version_id
                ) AS linked_application_count,
                CASE
                    WHEN jd.source_version_id = version.source_version_id
                    THEN 1 ELSE 0
                END AS is_canonical_current
            FROM job_description_versions AS version
            JOIN job_descriptions AS jd
              ON jd.id = version.job_description_id
            JOIN job_description_version_availability AS availability
              ON availability.job_description_id = version.job_description_id
             AND availability.source_version_id = version.source_version_id
            WHERE availability.availability_status = 'archived'
            ORDER BY version.created_at ASC, version.id ASC
            """
        )
        archived = [dict(row) for row in cursor.fetchall()]

        cursor.execute(
            """
            SELECT
                jd.id AS job_description_id,
                jd.canonical_jd_id,
                jd.company,
                jd.title,
                COALESCE(jd.last_seen_at, jd.updated_at, jd.created_at) AS seen_at,
                COUNT(version.id) AS version_count
            FROM job_descriptions AS jd
            LEFT JOIN application_job_links AS link
              ON link.job_description_id = jd.id
            JOIN job_description_versions AS version
              ON version.job_description_id = jd.id
            WHERE jd.source_type = 'jd_library'
            GROUP BY jd.id
            HAVING COUNT(DISTINCT link.application_id) = 0
            ORDER BY seen_at ASC, jd.id ASC
            """
        )
        unlinked_saved_jobs = [dict(row) for row in cursor.fetchall()]

        purgeable = [
            row
            for row in archived
            if int(row.get("linked_application_count") or 0) == 0
            and not bool(row.get("is_canonical_current"))
        ]
        protected = [
            row
            for row in archived
            if row not in purgeable
        ]
        return {
            "archived_versions": archived,
            "purgeable_archived_versions": purgeable,
            "protected_archived_versions": protected,
            "unlinked_saved_jobs": unlinked_saved_jobs,
            "archived_version_count": len(archived),
            "purgeable_archived_version_count": len(purgeable),
            "protected_archived_version_count": len(protected),
            "unlinked_saved_job_count": len(unlinked_saved_jobs),
        }
    finally:
        connection.close()


def purge_unreferenced_archived_job_description_versions() -> dict[str, Any]:
    """Hard-delete archived versions that no Application Session references."""
    init_jd_library()
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute("BEGIN IMMEDIATE")
        cursor.execute(
            """
            SELECT
                version.job_description_id,
                version.source_version_id
            FROM job_description_versions AS version
            JOIN job_descriptions AS jd
              ON jd.id = version.job_description_id
            JOIN job_description_version_availability AS availability
              ON availability.job_description_id = version.job_description_id
             AND availability.source_version_id = version.source_version_id
            WHERE availability.availability_status = 'archived'
              AND jd.source_version_id != version.source_version_id
              AND NOT EXISTS (
                    SELECT 1
                    FROM application_job_links AS link
                    WHERE link.job_description_id = version.job_description_id
                      AND link.source_version_id = version.source_version_id
              )
            ORDER BY version.job_description_id, version.source_version_id
            """
        )
        targets = [dict(row) for row in cursor.fetchall()]
        for row in targets:
            cursor.execute(
                """
                DELETE FROM job_description_version_availability
                WHERE job_description_id = ? AND source_version_id = ?
                """,
                (
                    int(row["job_description_id"]),
                    str(row["source_version_id"]),
                ),
            )
            cursor.execute(
                """
                DELETE FROM job_description_versions
                WHERE job_description_id = ? AND source_version_id = ?
                """,
                (
                    int(row["job_description_id"]),
                    str(row["source_version_id"]),
                ),
            )
        connection.commit()
        return {
            "purged_version_count": len(targets),
            "purged_versions": targets,
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def delete_unlinked_saved_job_description(jd_id: int) -> dict[str, Any]:
    """Delete one explicitly saved JD only when no Application Session uses it."""
    init_jd_library()
    jd_id = int(jd_id)
    if jd_id <= 0:
        raise ValueError("A canonical JD ID is required.")

    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute("BEGIN IMMEDIATE")
        cursor.execute(
            """
            SELECT canonical_jd_id, source_type
            FROM job_descriptions
            WHERE id = ?
            LIMIT 1
            """,
            (jd_id,),
        )
        job = cursor.fetchone()
        if job is None:
            raise ValueError("The saved JD was not found.")
        if str(job["source_type"] or "") != "jd_library":
            raise ValueError(
                "Only explicitly saved JD Library rows can be removed by "
                "library cleanup."
            )

        cursor.execute(
            """
            SELECT COUNT(*) AS count
            FROM application_job_links
            WHERE job_description_id = ?
            """,
            (jd_id,),
        )
        link_count = int(cursor.fetchone()["count"])
        if link_count:
            raise ValueError(
                "This saved JD is still referenced by one or more "
                "Application Sessions."
            )

        cursor.execute(
            """
            DELETE FROM job_description_version_availability
            WHERE job_description_id = ?
            """,
            (jd_id,),
        )
        cursor.execute(
            "DELETE FROM job_description_versions WHERE job_description_id = ?",
            (jd_id,),
        )
        cursor.execute("DELETE FROM job_descriptions WHERE id = ?", (jd_id,))
        connection.commit()
        return {
            "status": "deleted",
            "job_description_id": jd_id,
            "canonical_jd_id": str(job["canonical_jd_id"] or ""),
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def find_exact_saved_jd_by_raw_text(raw_text: str, *, title: str = "", company: str = "", location: str = "") -> dict[str, Any] | None:
    """Find an available authoritative version; ambiguous identities require fresh intake."""
    text = str(raw_text or "").strip()
    if not text:
        return None
    connection = _connect()
    try:
        rows = connection.execute(
            """SELECT v.job_description_id, v.source_version_id, v.jd_profile_json
               FROM job_description_versions v
               LEFT JOIN job_description_version_availability a
                 ON a.job_description_id=v.job_description_id AND a.source_version_id=v.source_version_id
               WHERE v.raw_text=? AND COALESCE(a.availability_status, 'available')='available'
               ORDER BY v.id ASC""", (text,),
        ).fetchall()
    finally:
        connection.close()
    matches = []
    for row in rows:
        profile = _safe_json_loads(row["jd_profile_json"])
        if any(normalize_field(value) != normalize_field(str(profile.get(key) or ""))
               for key, value in (("job_title", title), ("company", company), ("location", location)) if str(value or "").strip()):
            continue
        matches.append(row)
    if len({int(row["job_description_id"]) for row in matches}) != 1:
        return None
    row = matches[0]
    return get_exact_job_description_version(int(row["job_description_id"]), str(row["source_version_id"]))


def get_exact_job_description_version(
    jd_id: int,
    source_version_id: str,
) -> dict[str, Any] | None:
    """Return and verify one exact authoritative saved JD version."""
    from analysis_stability.stable_evidence_scoring import (
        canonicalise_requirements,
    )

    connection = _connect()
    try:
        row = connection.execute(
            """
            SELECT
                jd.id AS job_description_id,
                jd.canonical_jd_id,
                jd.source_type,
                jd.source_url,
                version.source_version_id,
                version.raw_text,
                version.jd_profile_json,
                version.created_at
            FROM job_descriptions AS jd
            JOIN job_description_versions AS version
              ON version.job_description_id = jd.id
            WHERE jd.id = ? AND version.source_version_id = ?
            LIMIT 1
            """,
            (int(jd_id), str(source_version_id or "")),
        ).fetchone()
    finally:
        connection.close()
    if row is None:
        return None

    raw_text = str(row["raw_text"] or "")
    profile = _safe_json_loads(row["jd_profile_json"])
    if not raw_text.strip() or not profile:
        raise ValueError(
            "The saved JD version is missing its raw text or structured profile."
        )
    title = str(profile.get("job_title") or profile.get("title") or "").strip()
    company = str(
        profile.get("company") or profile.get("company_name") or ""
    ).strip()
    location = _extract_location(profile, "")
    if not title or not company:
        raise ValueError(
            "The saved JD version lacks title/company identity in its profile."
        )
    identity = build_job_identity(
        company=company,
        title=title,
        location=location,
        raw_jd_text=raw_text,
    )
    stored_version = str(row["source_version_id"] or "")
    stored_canonical = str(row["canonical_jd_id"] or "")
    if not source_version_matches(raw_text, stored_version):
        raise ValueError(
            "The saved JD source-version identity does not reproduce from its text."
        )
    if identity.canonical_jd_id != stored_canonical:
        raise ValueError(
            "The saved JD canonical identity does not reproduce from its profile."
        )

    canonical = canonicalise_requirements(
        jd_profile=profile,
        raw_jd_text=raw_text,
    )
    requirements = [
        dict(item)
        for item in canonical.get("requirements", []) or []
        if isinstance(item, dict)
    ]
    compact = [
        {
            "requirement_id": str(item.get("requirement_id") or ""),
            "text": " ".join(str(item.get("text") or "").split()),
            "importance": str(item.get("importance") or ""),
            "atomic_group_id": str(item.get("atomic_group_id") or ""),
            "group_weight_fraction": item.get("group_weight_fraction"),
        }
        for item in requirements
    ]
    payload = json.dumps(
        compact,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return {
        "id": int(row["job_description_id"]),
        "library_jd_id": int(row["job_description_id"]),
        "title": title,
        "company": company,
        "location": location,
        "source_type": str(row["source_type"] or ""),
        "source_url": str(row["source_url"] or ""),
        "raw_text": raw_text,
        "jd_profile": profile,
        "canonical_jd_id": stored_canonical,
        "source_version_id": stored_version,
        "raw_jd_sha256": hashlib.sha256(raw_text.encode("utf-8")).hexdigest(),
        "canonical_requirements": requirements,
        "canonical_requirement_ids": sorted(
            str(item.get("requirement_id") or "")
            for item in requirements
            if str(item.get("requirement_id") or "").strip()
        ),
        "canonical_requirement_fingerprint": hashlib.sha256(
            payload.encode("utf-8")
        ).hexdigest(),
        "canonicalisation": canonical,
        "version_created_at": str(row["created_at"] or ""),
    }


def get_application_job_links() -> list[dict[str, Any]]:
    """Return session-to-canonical-JD links for diagnostics/tests."""
    connection = _connect()
    try:
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT application_id, job_description_id, source_version_id, linked_at, updated_at
            FROM application_job_links
            ORDER BY application_id ASC
            """
        )
        return [dict(row) for row in cursor.fetchall()]
    finally:
        connection.close()
