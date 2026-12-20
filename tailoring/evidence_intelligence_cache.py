"""Bounded local reuse of authenticated evidence recognition and relationships."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

from resume_builder.native_render_cache_b230 import CACHE_PATH, MAX_AGE, _json_hash

SCHEMA_VERSION = "evidence-intelligence-v1"
# The two limits cap logical payload storage at 32 MiB.
MAX_ROWS = 512
MAX_ITEM_BYTES = 64 * 1024
_TABLE = "evidence_intelligence_v1"


@lru_cache(maxsize=1)
def project_recognition_policy():
    """Bind unversioned parser dependencies as well as the storage contract."""
    return _policy_fingerprint("tailoring/project_section_tailor.py", "resume_builder/project_header_format.py")


@lru_cache(maxsize=1)
def relationship_policy():
    return _policy_fingerprint(
        "tailoring/phase9f_bullet_redundancy.py",
        "tailoring/canonical_achievement_b235.py",
        "tailoring/project_narrative_b236.py",
        "tailoring/optimizer_consolidation_b234.py",
        "tailoring/candidate_quality_b241b_b239g.py",
    )


def _policy_fingerprint(*inputs):
    root = Path(__file__).resolve().parents[1]
    return _json_hash([list(sys.version_info[:3]),
                       [(name, sha256((root / name).read_bytes()).hexdigest()) for name in inputs]])


def workspace_profile_identity(database_path):
    """The local data model has one Evidence Library profile per physical DB."""
    path = Path(database_path).resolve(strict=True)
    stat = path.stat()
    if not path.is_file() or not stat.st_ino:
        raise ValueError("No stable workspace profile identity")
    return _json_hash([os.path.normcase(str(path)), stat.st_dev, stat.st_ino,
                       getattr(stat, "st_birthtime_ns", None)])


class _EvidenceStore:
    schema_version = SCHEMA_VERSION
    table = _TABLE
    index_prefix = "evidence_intelligence"
    max_rows = MAX_ROWS
    max_item_bytes = MAX_ITEM_BYTES

    def __init__(self, *, profile, policy, path=CACHE_PATH):
        if not profile or not policy:
            raise ValueError("Profile and recognition policy are required")
        self.profile = profile
        self.policy = policy
        self.path = Path(path).resolve()
        self.stats = Counter(dict(hits=0, misses=0, computations=0, stores=0,
                                  incompatible=0, invalid=0, errors=0, bypassed=0))

    def _read(self):
        return sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=0.1)

    def _write(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self.path, timeout=0.1)

    def _schema(self, con):
        con.execute(f"""CREATE TABLE IF NOT EXISTS {self.table} (
            key TEXT PRIMARY KEY, profile TEXT NOT NULL, source TEXT NOT NULL,
            source_kind TEXT NOT NULL, policy TEXT NOT NULL, payload TEXT NOT NULL,
            digest TEXT NOT NULL, size INTEGER NOT NULL, written REAL NOT NULL
        )""")
        con.execute(f"CREATE INDEX IF NOT EXISTS {self.index_prefix}_source_v1 ON {self.table} (profile, source)")
        con.execute(f"CREATE INDEX IF NOT EXISTS {self.index_prefix}_age_v1 ON {self.table} (written DESC, key)")

    def _remember(self, row, evaluate, *, kind, source_identity, valid, control):
        def check():
            if control is not None:
                control.check()

        check()
        try:
            source = _json_hash([kind, source_identity])
            # Reject inputs whose JSON representation would collapse Python types.
            encoded = json.dumps(row, ensure_ascii=False, allow_nan=False, sort_keys=True)
            if len(encoded.encode("utf-8")) > self.max_item_bytes or json.loads(encoded) != row:
                raise ValueError("Unsupported evidence input")
            key = _json_hash([self.schema_version, self.profile, self.policy, source, encoded])
        except (ValueError, TypeError, OverflowError, UnicodeError):
            self.stats["bypassed"] += 1
            self.stats["computations"] += 1
            result = evaluate()
            check()
            return result

        cutoff = time.time() - MAX_AGE
        try:
            if self.path.is_file():
                with closing(self._read()) as con:
                    cached = con.execute(f"""SELECT payload, digest, written FROM {self.table}
                                            WHERE key=? AND profile=? AND policy=?""",
                                         (key, self.profile, self.policy)).fetchone()
                    if cached:
                        payload, digest, written = cached
                        if written > cutoff and isinstance(payload, str) and len(payload.encode("utf-8")) <= self.max_item_bytes:
                            value = json.loads(payload)
                            if _json_hash([key, value]) == digest and valid(value):
                                check()
                                self.stats["hits"] += 1
                                return value
                            self.stats["invalid"] += 1
                        else:
                            self.stats["incompatible"] += 1
                    elif con.execute(f"SELECT 1 FROM {self.table} WHERE profile=? AND source=? LIMIT 1",
                                     (self.profile, source)).fetchone():
                        self.stats["incompatible"] += 1
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc):
                self.stats["errors"] += 1
        except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError):
            self.stats["errors"] += 1
        self.stats["misses"] += 1
        check()
        self.stats["computations"] += 1
        result = evaluate()
        check()
        if not valid(result):
            self.stats["bypassed"] += 1
            return result
        try:
            payload = json.dumps(result, ensure_ascii=False, allow_nan=False)
            size = len(payload.encode("utf-8"))
            if size > self.max_item_bytes or json.loads(payload) != result:
                self.stats["bypassed"] += 1
                return result
            check()
            with closing(self._write()) as con, con:
                self._schema(con)
                con.execute(f"INSERT OR REPLACE INTO {self.table} VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (key, self.profile, source, kind, self.policy, payload, _json_hash([key, result]),
                             size, time.time()))
                con.execute(f"DELETE FROM {self.table} WHERE written<=?", (cutoff,))
                con.execute(f"""DELETE FROM {self.table} WHERE key IN (
                    SELECT key FROM {self.table} ORDER BY written DESC, key LIMIT -1 OFFSET ?
                )""", (self.max_rows,))
            self.stats["stores"] += 1
        except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError):
            self.stats["errors"] += 1
        return result

    def receipt(self):
        return {"schema_version": self.schema_version, "profile": self.profile, "policy": self.policy,
                "reuse": "persistent_sqlite", **self.stats}

    def inspect(self):
        """Read-only inventory for this profile. Payloads and raw source identities stay private."""
        inventory = {**self.receipt(), "entries": [], "entry_count": 0, "payload_bytes": 0}
        if not self.path.is_file():
            return {**inventory, "status": "empty"}
        try:
            with closing(self._read()) as con:
                rows = con.execute(f"""SELECT source, source_kind, policy, size, written FROM {self.table}
                                       WHERE profile=? ORDER BY written DESC, key""", (self.profile,)).fetchall()
        except sqlite3.OperationalError as exc:
            return {**inventory, "status": "empty" if "no such table" in str(exc) else "unavailable"}
        except (OSError, sqlite3.Error):
            return {**inventory, "status": "unavailable"}
        cutoff = time.time() - MAX_AGE
        inventory["entries"] = [
            {"source_fingerprint": source, "source_kind": kind, "policy": policy,
             "payload_bytes": size, "written": written, "compatible_policy_and_age": policy == self.policy and written > cutoff}
            for source, kind, policy, size, written in rows
        ]
        return {**inventory, "status": "available", "entry_count": len(rows),
                "payload_bytes": sum(row[3] for row in rows)}


class EvidenceIntelligenceCache(_EvidenceStore):
    @classmethod
    def for_workspace(cls, database_path):
        if (os.environ.get("JOB_AI_HELPER_EVIDENCE_CACHE", "on").lower() in {"0", "off", "false", "no"}
                or os.environ.get("JOB_AI_HELPER_OFFLINE_REPLAY") == "1"):
            return None
        try:
            database = Path(database_path).resolve(strict=True)
            path = CACHE_PATH.resolve()
            if path == database or (path.exists() and path.samefile(database)):
                return None
            return cls(profile=workspace_profile_identity(database), policy=project_recognition_policy(), path=path)
        except (OSError, ValueError):
            return None

    def recognize_project(self, row, converter, *, kind, source_identity, control=None):
        """Reuse the exact converter result for a currently supplied source row."""
        return self._remember(row, lambda: converter(row), kind=kind, source_identity=source_identity,
                              valid=lambda value: _valid_candidate(value, kind), control=control)

    def relationships(self):
        """Use the same local cache and owner with independently bounded entries."""
        try:
            return EvidenceRelationshipCache(profile=self.profile, policy=_json_hash([self.policy, relationship_policy()]), path=self.path)
        except OSError:
            return None


class EvidenceRelationshipCache(_EvidenceStore):
    schema_version = "evidence-relationships-v1"
    table = "evidence_relationships_v1"
    index_prefix = "evidence_relationships"
    max_rows = 4096
    # Relationship values are short labels. Limit key inputs independently.
    entry_types = ("equivalent", "left_subsumes", "right_subsumes", "partial_overlap", "distinct")

    def compare(self, left, right, *, project, control=None):
        """Evaluate one ordered pair from the caller's current eligible project."""
        from tailoring.phase9f_bullet_redundancy import achievement_relationship

        text = [left["text"], right["text"]]
        identities = [left["source_bullet_ids"], right["source_bullet_ids"]]
        return self._remember(
            {"project": project, "left": left, "right": right},
            lambda: achievement_relationship(*text),
            kind="achievement_relationship", source_identity=[project, identities],
            valid=lambda value: type(value) is str and value in self.entry_types, control=control,
        )


def _valid_candidate(value, kind):
    if not isinstance(value, dict) or not isinstance(value.get("title"), str) or not value["title"]:
        return False
    field = "resume_evidence" if kind == "base" else "evidence_library_evidence"
    evidence = value.get(field)
    return (isinstance(evidence, dict) and isinstance(evidence.get("bullets"), list)
            and all(isinstance(bullet, str) for bullet in evidence["bullets"]))
