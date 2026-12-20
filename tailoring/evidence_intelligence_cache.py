"""Bounded local reuse of authenticated evidence recognition and relationships."""
from __future__ import annotations

from collections import Counter, OrderedDict
from contextlib import closing, contextmanager
from contextvars import ContextVar
from copy import deepcopy
from threading import get_ident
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


_BATCH_SIZE = 64
_LOCAL_LIMIT = 128
_ACTIVE = ContextVar("evidence_cache_execution", default=None)


def _local_key(value):
    """Use only lossless built-in JSON types, without encoding repeated inputs."""
    kind = type(value)
    if kind is dict and all(type(key) is str for key in value):
        return kind, frozenset((key, _local_key(item)) for key, item in value.items())
    if kind is list:
        return kind, tuple(map(_local_key, value))
    if kind in (str, int, type(None)):
        return value
    if kind is bool:
        return kind, value
    # Float equality collapses signed zero. Leave it on the exact JSON path.
    raise TypeError("Unsupported execution memo input")


class _Execution:
    def __init__(self, store):
        self.store = store
        self.thread = get_ident()
        self.local = OrderedDict()
        self.pending = []
        self.reader = self.writer = None
        self.initialized = False
        self.prefetched = False
        self.snapshot = None
        self.sources = set()

    def read(self):
        if self.reader is None:
            self.reader = self.store._read()
        return self.reader

    def prefetch(self):
        """Read one bounded set of short relationship labels, never a payload-heavy layer."""
        self.prefetched = True
        store = self.store
        if not store.path.is_file():
            self.snapshot = {}
            return
        store.stats["persistent_lookups"] += 1
        store.stats["persistent_prefetches"] += 1
        try:
            con = self.read()
            store.stats["sqlite_read_queries"] += 1
            rows = con.execute(f"""SELECT key, source, policy,
                CASE WHEN length(payload)<=? THEN payload END, digest, written
                FROM {store.table} WHERE profile=? LIMIT ?""",
                (store.prefetch_payload_chars, store.profile, store.max_rows + 1)).fetchall()
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc):
                raise
            self.snapshot = {}
            return
        if len(rows) <= store.max_rows:
            self.sources = {row[1] for row in rows}
            self.snapshot = {key: (payload, digest, written)
                             for key, _, policy, payload, digest, written in rows if policy == store.policy}

    def flush(self):
        if not self.pending:
            return
        batch, self.pending = self.pending, []
        try:
            if self.writer is None:
                self.writer = self.store._write()
            self.store._commit(self.writer, batch, initialize=not self.initialized)
            self.initialized = True
            if self.snapshot is not None:
                # A cache miss enters the local memo immediately. Let evicted
                # memo keys read back the newest committed rows on demand.
                if len(self.snapshot) + len(batch) > self.store.max_rows:
                    self.snapshot = None
                else:
                    for key, _, source, _, _, payload, digest, _, written in batch:
                        self.sources.add(source)
                        self.snapshot[key] = payload, digest, written
        except (OSError, sqlite3.Error):
            self.store.stats["errors"] += 1

    def close(self):
        for connection in (self.reader, self.writer):
            if connection is not None:
                connection.close()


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


@lru_cache(maxsize=1)
def requirement_screening_policy():
    return _policy_fingerprint(
        "tailoring/performance_b238_b241.py",
        "tailoring/phase9f_scoring_policy_registry_v312b2190.py",
        "tailoring/technical_evidence_linking_p3c2c1.py",
        "tailoring/fullstack_direct_evidence_v312a14.py",
        "tailoring/software_testing_evidence_v312b219a.py",
        "analysis_stability/b229_recognition.py",
        "analysis_stability/b229_interpersonal.py",
        "analysis_stability/technical_recognition_p3c2d.py",
        "analysis_stability/qualification_duration_p3c2a.py",
        "analysis_stability/context_stack_p3c2.py",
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
    prefetch_payload_chars = 0

    def __init__(self, *, profile, policy, path=CACHE_PATH):
        if not profile or not policy:
            raise ValueError("Profile and recognition policy are required")
        self.profile = profile
        self.policy = policy
        self.path = Path(path).resolve()
        self.stats = Counter(dict(hits=0, misses=0, computations=0, stores=0,
                                  incompatible=0, invalid=0, errors=0, bypassed=0,
                                  local_hits=0, persistent_lookups=0, persistent_prefetches=0, connections_opened=0,
                                  sqlite_read_queries=0, write_transactions=0, evaluation_seconds=0.0))

    @contextmanager
    def execution(self):
        """Keep connections and completed memo entries on the executing thread."""
        state = _Execution(self)
        token = _ACTIVE.set(state)
        try:
            yield self
            state.flush()
        finally:
            _ACTIVE.reset(token)
            state.close()

    def _open(self, *args, **kwargs):
        connection = sqlite3.connect(*args, timeout=0.1, **kwargs)
        self.stats["connections_opened"] += 1
        return connection

    def _read(self):
        return self._open(self.path.as_uri() + "?mode=ro", uri=True)

    def _write(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return self._open(self.path)

    def _commit(self, con, batch, *, initialize):
        with con:
            if initialize:
                self._schema(con)
            con.executemany(f"INSERT OR REPLACE INTO {self.table} VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", batch)
            con.execute(f"DELETE FROM {self.table} WHERE written<=?", (time.time() - MAX_AGE,))
            con.execute(f"""DELETE FROM {self.table} WHERE key IN (
                SELECT key FROM {self.table} ORDER BY written DESC, key LIMIT -1 OFFSET ?
            )""", (self.max_rows,))
        self.stats["write_transactions"] += 1
        self.stats["stores"] += len(batch)

    def _compute(self, evaluate):
        self.stats["computations"] += 1
        start = time.perf_counter()
        try:
            return evaluate()
        finally:
            self.stats["evaluation_seconds"] += time.perf_counter() - start

    def _lookup(self, con, key, source, cutoff, valid):
        self.stats["persistent_lookups"] += 1
        self.stats["sqlite_read_queries"] += 1
        cached = con.execute(f"""SELECT payload, digest, written FROM {self.table}
                                WHERE key=? AND profile=? AND policy=?""",
                             (key, self.profile, self.policy)).fetchone()
        if cached:
            return self._validate_row(cached, key, cutoff, valid)
        self.stats["sqlite_read_queries"] += 1
        if con.execute(f"SELECT 1 FROM {self.table} WHERE profile=? AND source=? LIMIT 1",
                       (self.profile, source)).fetchone():
            self.stats["incompatible"] += 1
        return None

    def _validate_row(self, cached, key, cutoff, valid):
        payload, digest, written = cached
        if written <= cutoff:
            self.stats["incompatible"] += 1
            return None
        if isinstance(payload, str) and len(payload.encode("utf-8")) <= self.max_item_bytes:
            value = json.loads(payload)
            if _json_hash([key, value]) == digest and valid(value):
                return value, written
        self.stats["invalid"] += 1
        return None

    def _schema(self, con):
        con.execute(f"""CREATE TABLE IF NOT EXISTS {self.table} (
            key TEXT PRIMARY KEY, profile TEXT NOT NULL, source TEXT NOT NULL,
            source_kind TEXT NOT NULL, policy TEXT NOT NULL, payload TEXT NOT NULL,
            digest TEXT NOT NULL, size INTEGER NOT NULL, written REAL NOT NULL
        )""")
        con.execute(f"CREATE INDEX IF NOT EXISTS {self.index_prefix}_source_v1 ON {self.table} (profile, source)")
        con.execute(f"CREATE INDEX IF NOT EXISTS {self.index_prefix}_age_v1 ON {self.table} (written DESC, key)")

    def _remember(self, row, evaluate, *, kind, source_identity, valid, control, source_in_row=False):
        def check():
            if control is not None:
                control.check()

        check()
        state = _ACTIVE.get()
        if state is not None and (state.store is not self or state.thread != get_ident()):
            state = None
        cutoff = time.time() - MAX_AGE
        memo_key = None
        if state is not None:
            try:
                # The relationship row already carries every source identity.
                memo_key = _local_key(row if source_in_row else [kind, source_identity, row])
            except (TypeError, RecursionError):
                pass
            if memo_key is not None and memo_key in state.local:
                value, written = state.local.pop(memo_key)
                if written > cutoff:
                    state.local[memo_key] = value, written
                    self.stats["local_hits"] += 1
                    return deepcopy(value)

        def remember_local(value, written):
            if memo_key is not None:
                state.local[memo_key] = deepcopy(value), written
                if len(state.local) > _LOCAL_LIMIT:
                    state.local.popitem(last=False)

        try:
            source = _json_hash([kind, source_identity])
            # Reject inputs whose JSON representation would collapse Python types.
            encoded = json.dumps(row, ensure_ascii=False, allow_nan=False, sort_keys=True)
            if (len(encoded.encode("utf-8")) > self.max_item_bytes
                    or (memo_key is None and json.loads(encoded) != row)):
                raise ValueError("Unsupported evidence input")
            key = _json_hash([self.schema_version, self.profile, self.policy, source, encoded])
        except (ValueError, TypeError, OverflowError, UnicodeError):
            self.stats["bypassed"] += 1
            result = self._compute(evaluate)
            check()
            return result

        try:
            cached = None
            if state is not None and self.prefetch_payload_chars and not state.prefetched:
                state.prefetch()
                check()
            if state is not None and state.snapshot is not None:
                row = state.snapshot.get(key)
                if row is not None:
                    cached = self._validate_row(row, key, cutoff, valid)
                elif source in state.sources:
                    self.stats["incompatible"] += 1
            elif state is not None and state.reader is not None:
                cached = self._lookup(state.reader, key, source, cutoff, valid)
            elif self.path.is_file():
                if state is None:
                    with closing(self._read()) as con:
                        cached = self._lookup(con, key, source, cutoff, valid)
                else:
                    cached = self._lookup(state.read(), key, source, cutoff, valid)
            if cached is not None:
                value, written = cached
                check()
                self.stats["hits"] += 1
                remember_local(value, written)
                return value
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc):
                self.stats["errors"] += 1
        except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError):
            self.stats["errors"] += 1
        self.stats["misses"] += 1
        check()
        result = self._compute(evaluate)
        check()
        if not valid(result):
            self.stats["bypassed"] += 1
            return result
        try:
            payload = json.dumps(result, ensure_ascii=False, allow_nan=False)
            size = len(payload.encode("utf-8"))
            if size > self.max_item_bytes or (type(result) is not str and json.loads(payload) != result):
                self.stats["bypassed"] += 1
                return result
            check()
            written = time.time()
            entry = (key, self.profile, source, kind, self.policy, payload,
                     _json_hash([key, result]), size, written)
            if state is None:
                with closing(self._write()) as con:
                    self._commit(con, [entry], initialize=True)
            else:
                state.pending.append(entry)
                if len(state.pending) >= _BATCH_SIZE:
                    state.flush()
            remember_local(result, written)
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

    def requirement_screening(self):
        # Cold writes dominate the sampled workload and warm reuse is close to
        # the evaluator memo. Leave persistent screening available for opt-in.
        if os.environ.get("JOB_AI_HELPER_REQUIREMENT_SCREENING_CACHE") != "1":
            return None
        try:
            return RequirementScreeningCache(
                profile=self.profile, policy=requirement_screening_policy(), path=self.path)
        except OSError:
            return None


class RequirementScreeningCache(_EvidenceStore):
    """Exact single-evidence retrieval hints, without scoring authority."""

    schema_version = "requirement-screening-v1"
    table = "requirement_screening_v1"
    index_prefix = "requirement_screening"
    max_rows = 4096
    max_item_bytes = 4096

    def receipt(self):
        return {**super().receipt(), "authority": "single_evidence_retrieval_hint",
                "entry_limit": self.max_rows, "max_item_bytes": self.max_item_bytes,
                "dependency_identity": ["canonical_requirement_row", "evidence_provenance", "exact_evidence_text",
                                        "experience", "native_scorer", "native_policy_active"]}

    def evaluate(self, requirement_key, evidence_key, text, experience, policy, active, compute, *, control=None):
        def encode():
            recognized, hint = compute()
            return [recognized, list(hint) if hint is not None else None]

        recognized, hint = self._remember(
            [requirement_key, evidence_key, text, experience, policy, active], encode,
            kind="requirement_screening", source_identity=evidence_key,
            valid=self._valid_hint, control=control, source_in_row=True,
        )
        return recognized, tuple(hint) if hint is not None else None

    @staticmethod
    def _valid_hint(value):
        if type(value) is not list or len(value) != 2 or type(value[0]) is not bool:
            return False
        recognized, hint = value
        if hint is None:
            return not recognized
        return (type(hint) is list and len(hint) == 2
                and hint[0] in ("none", "weak", "transferable", "direct") and type(hint[1]) is str)


class EvidenceRelationshipCache(_EvidenceStore):
    schema_version = "evidence-relationships-v1"
    table = "evidence_relationships_v1"
    index_prefix = "evidence_relationships"
    max_rows = 4096
    # Relationship values are short labels. Limit key inputs independently.
    prefetch_payload_chars = 32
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
            source_in_row=True,
        )


def _valid_candidate(value, kind):
    if not isinstance(value, dict) or not isinstance(value.get("title"), str) or not value["title"]:
        return False
    field = "resume_evidence" if kind == "base" else "evidence_library_evidence"
    evidence = value.get(field)
    return (isinstance(evidence, dict) and isinstance(evidence.get("bullets"), list)
            and all(isinstance(bullet, str) for bullet in evidence["bullets"]))
