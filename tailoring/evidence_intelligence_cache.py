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

from resume_builder.native_render_cache_b230 import CACHE_PATH, _json_hash
from tailoring import evidence_cache_lifecycle as lifecycle

SCHEMA_VERSION = "evidence-intelligence-v1"
_TABLE = "evidence_intelligence_v1"


_BATCH_SIZE = 64
_LOCAL_LIMIT = 128
_WORKING_BYTES = 2 * 1024 * 1024
_RELATIONSHIP_PREFETCH_ROWS = 1024
_ACCESS_BATCH_LIMIT = 512
_ACCESS_GRANULARITY_SECONDS = 900  # Coalesce touch writes. This never affects compatibility.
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
        self.parent = _ACTIVE.get()
        self.local = OrderedDict()
        self.local_bytes = 0
        self.pending = []
        self.pending_bytes = 0
        self.defer_flush = False
        self.accesses = OrderedDict()
        self.epoch = None
        self.epoch_read = False
        self.reader = self.writer = None
        self.initialized = False
        self.prefetched = False
        self.snapshot = None
        self.sources = set()

    def read(self):
        if self.reader is None:
            self.reader = self.store._read()
        return self.reader

    def touch(self, key, last_used):
        if last_used < time.time() - _ACCESS_GRANULARITY_SECONDS:
            self.accesses.pop(key, None)
            self.accesses[key] = None
            if len(self.accesses) > _ACCESS_BATCH_LIMIT:
                self.accesses.popitem(last=False)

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
            rows = store._read_rows(con, """SELECT key, source, policy,
                CASE WHEN length(payload)<=? THEN payload END, digest, {used}
                FROM {table} WHERE profile=? LIMIT ?""",
                (store.prefetch_payload_chars, store.profile, _RELATIONSHIP_PREFETCH_ROWS + 1)).fetchall()
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc):
                raise
            self.snapshot = {}
            return
        if len(rows) <= _RELATIONSHIP_PREFETCH_ROWS:
            self.sources = {row[1] for row in rows}
            self.snapshot = {key: (payload, digest, written)
                             for key, _, policy, payload, digest, written in rows if policy == store.policy}

    def flush(self):
        if self.defer_flush:
            return
        if not (self.pending or self.accesses) or self.epoch is None:
            return
        batch, self.pending = self.pending, []
        self.pending_bytes = 0
        accesses, self.accesses = self.accesses, OrderedDict()
        try:
            if self.writer is None:
                self.writer = self.store._write()
            if not self.store._commit(self.writer, batch, accesses, self.epoch, initialize=not self.initialized):
                return
            self.initialized = True
            if self.snapshot is not None:
                # A cache miss enters the local memo immediately. Let evicted
                # memo keys read back the newest committed rows on demand.
                if len(self.snapshot) + len(batch) > _RELATIONSHIP_PREFETCH_ROWS:
                    self.snapshot = None
                else:
                    for key, _, source, _, _, payload, digest, _, written, *_ in batch:
                        self.sources.add(source)
                        self.snapshot[key] = payload, digest, written
        except (OSError, sqlite3.Error):
            self.store.stats["errors"] += 1

    def flush_if_full(self):
        if len(self.pending) >= _BATCH_SIZE or self.pending_bytes >= _WORKING_BYTES:
            self.flush()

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
    prefetch_payload_chars = 0
    dependency_identity = ()

    def __init__(self, *, profile, policy, path=CACHE_PATH, settings=None):
        if not profile or not policy:
            raise ValueError("Profile and recognition policy are required")
        self.profile = profile
        self.policy = policy
        self.path = Path(path).resolve()
        self.settings = lifecycle.load_settings(self.path) if settings is None else lifecycle.validate_settings(settings)
        self.limits = lifecycle.LayerLimits(**self.settings["layers"][self.table])
        self.last_maintenance = None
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

    def _commit(self, con, batch, accesses, expected_epoch, *, initialize):
        with con:
            con.execute("BEGIN IMMEDIATE")
            if lifecycle.epoch(con) != expected_epoch:
                self.stats["maintenance_fenced_rows"] += len(batch)
                return False
            if initialize:
                self._schema(con)
                lifecycle.initialize_metadata(con)
                for table in lifecycle.existing_layers(con):
                    lifecycle.migrate_layer(con, table)
            if accesses:
                now = time.time()
                con.executemany(f"""UPDATE {self.table} SET last_used=?
                    WHERE key=? AND profile=? AND policy=? AND COALESCE(last_used,written)<?""",
                    ((now, key, self.profile, self.policy, now - _ACCESS_GRANULARITY_SECONDS) for key in accesses))
            if batch:
                con.executemany(f"""INSERT INTO {self.table}
                    (key,profile,source,source_kind,policy,payload,digest,size,written,
                     jd_sha256,base_sha256,record_id,label,last_used)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                    ON CONFLICT(key) DO UPDATE SET payload=excluded.payload,digest=excluded.digest,
                    size=excluded.size,written=excluded.written,last_used=excluded.written,
                    jd_sha256=excluded.jd_sha256,base_sha256=excluded.base_sha256,
                    record_id=excluded.record_id,label=excluded.label""", batch)
                removed = lifecycle.enforce_budgets(con, self.settings)
            else:
                removed = {}
        self.stats["write_transactions"] += 1
        self.stats["stores"] += len(batch)
        self.stats["access_transactions"] += bool(accesses)
        self.stats.update({f"evicted_{reason}": count for reason, count in removed.items()})
        return True

    def _compute(self, evaluate):
        self.stats["computations"] += 1
        start = time.perf_counter()
        try:
            return evaluate()
        finally:
            self.stats["evaluation_seconds"] += time.perf_counter() - start

    def _read_rows(self, con, sql, parameters):
        try:
            return con.execute(sql.format(table=self.table, used="COALESCE(last_used,written)"), parameters)
        except sqlite3.OperationalError as exc:
            if "no such column: last_used" not in str(exc):
                raise
            self.stats["sqlite_read_queries"] += 1
            return con.execute(sql.format(table=self.table, used="written"), parameters)

    def _lookup(self, con, key, source, valid):
        self.stats["persistent_lookups"] += 1
        self.stats["sqlite_read_queries"] += 1
        cached = self._read_rows(con, """SELECT CASE WHEN size<=? AND length(CAST(payload AS BLOB))<=?
                                    THEN payload END, digest, {used} FROM {table}
                                    WHERE key=? AND profile=? AND policy=?""",
                                 (self.limits.item_bytes, self.limits.item_bytes,
                                  key, self.profile, self.policy)).fetchone()
        if cached:
            return self._validate_row(cached, key, valid)
        self.stats["sqlite_read_queries"] += 1
        if con.execute(f"SELECT 1 FROM {self.table} WHERE profile=? AND source=? LIMIT 1",
                       (self.profile, source)).fetchone():
            self.stats["incompatible"] += 1
        return None

    def _validate_row(self, cached, key, valid):
        payload, digest, used = cached
        if isinstance(payload, str):
            size = len(payload.encode("utf-8"))
            if size <= self.limits.item_bytes:
                value = json.loads(payload)
                if _json_hash([key, value]) == digest and valid(value):
                    return value, used, size
        self.stats["invalid"] += 1
        return None

    def _schema(self, con):
        con.execute(f"""CREATE TABLE IF NOT EXISTS {self.table} (
            key TEXT PRIMARY KEY, profile TEXT NOT NULL, source TEXT NOT NULL,
            source_kind TEXT NOT NULL, policy TEXT NOT NULL, payload TEXT NOT NULL,
            digest TEXT NOT NULL, size INTEGER NOT NULL, written REAL NOT NULL
        )""")
        con.execute(f"CREATE INDEX IF NOT EXISTS {self.index_prefix}_source_v1 ON {self.table} (profile, source)")

    def _execution_state(self):
        state = _ACTIVE.get()
        while state is not None and (state.store is not self or state.thread != get_ident()):
            state = state.parent
        return state

    def _remember(self, row, evaluate, *, kind, source_identity, valid, control, source_in_row=False, metadata=None):
        def check():
            if control is not None:
                control.check()

        check()
        state = self._execution_state()
        memo_key = None
        input_size = 0
        if state is not None:
            try:
                # The relationship row already carries every source identity.
                memo_key = _local_key(row if source_in_row else [kind, source_identity, row])
            except (TypeError, RecursionError):
                pass
            if memo_key is not None and memo_key in state.local:
                state.local.move_to_end(memo_key)
                value, _ = state.local[memo_key]
                self.stats["local_hits"] += 1
                return deepcopy(value)

        def remember_local(value, size):
            weight = input_size * 4 + size * 4
            if memo_key is not None and weight <= _WORKING_BYTES:
                while len(state.local) >= _LOCAL_LIMIT or state.local_bytes + weight > _WORKING_BYTES:
                    _, (_, removed) = state.local.popitem(last=False)
                    state.local_bytes -= removed
                state.local[memo_key] = deepcopy(value), weight
                state.local_bytes += weight

        try:
            source = _json_hash([kind, source_identity])
            # Reject inputs whose JSON representation would collapse Python types.
            encoded = json.dumps(row, ensure_ascii=False, allow_nan=False, sort_keys=True)
            input_size = len(encoded.encode("utf-8"))
            if (input_size > self.limits.input_bytes
                    or (memo_key is None and json.loads(encoded) != row)):
                raise ValueError("Unsupported evidence input")
            key = _json_hash([self.schema_version, self.profile, self.policy, source, encoded])
        except (ValueError, TypeError, OverflowError, UnicodeError):
            self.stats["bypassed"] += 1
            result = self._compute(evaluate)
            check()
            return result

        expected_epoch = None
        try:
            cached = None
            if state is not None:
                if not state.epoch_read:
                    state.epoch_read = True
                    if self.path.is_file():
                        reader = state.read()
                        self.stats["sqlite_read_queries"] += 1
                        state.epoch = lifecycle.epoch(reader)
                    else:
                        state.epoch = 0
                expected_epoch = state.epoch
            if state is not None and self.prefetch_payload_chars and not state.prefetched:
                state.prefetch()
                check()
            if state is not None and state.snapshot is not None:
                row = state.snapshot.get(key)
                if row is not None:
                    cached = self._validate_row(row, key, valid)
                elif source in state.sources:
                    self.stats["incompatible"] += 1
            elif state is not None and state.reader is not None:
                cached = self._lookup(state.reader, key, source, valid)
            elif self.path.is_file():
                if state is None:
                    with closing(self._read()) as con:
                        self.stats["sqlite_read_queries"] += 1
                        expected_epoch = lifecycle.epoch(con)
                        cached = self._lookup(con, key, source, valid)
                else:
                    cached = self._lookup(state.read(), key, source, valid)
            elif state is None:
                expected_epoch = 0
            if cached is not None:
                value, used, size = cached
                check()
                self.stats["hits"] += 1
                if state is not None:
                    state.touch(key, used)
                    remember_local(value, size)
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
            if (size > min(self.limits.item_bytes, self.limits.payload_bytes, self.settings["total_payload_bytes"])
                    or (type(result) is not str and json.loads(payload) != result)):
                self.stats["bypassed"] += 1
                return result
            check()
            written = time.time()
            metadata = metadata or {}
            entry = (key, self.profile, source, kind, self.policy, payload,
                     _json_hash([key, result]), size, written,
                     *(metadata.get(column) for column in lifecycle.ENTRY_METADATA))
            if expected_epoch is None:
                return result
            if state is None:
                with closing(self._write()) as con:
                    self._commit(con, [entry], (), expected_epoch, initialize=True)
            else:
                if state.pending_bytes + size > _WORKING_BYTES:
                    state.flush()
                state.pending.append(entry)
                state.pending_bytes += size
                state.flush_if_full()
            remember_local(result, size)
        except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError):
            self.stats["errors"] += 1
        return result

    def receipt(self):
        return {"schema_version": self.schema_version, "profile": self.profile, "policy": self.policy,
                "reuse": "persistent_sqlite", "retention": "dependency_compatibility_and_capacity",
                "layer": self.table, "limits": dict(self.settings["layers"][self.table]),
                "dependency_identity": list(self.dependency_identity),
                "total_payload_limit": self.settings["total_payload_bytes"], **self.stats}

    def _file_usage(self):
        usage = {}
        for label, suffix in (("database", ""), ("wal", "-wal"), ("shared_memory", "-shm"), ("journal", "-journal")):
            try:
                usage[label] = Path(str(self.path) + suffix).stat().st_size
            except OSError:
                usage[label] = 0
        return usage

    def inspect(self, *, limit=50, offset=0):
        """Read-only totals and a bounded page of profile entry metadata."""
        limit = min(200, max(0, limit))
        offset = max(0, offset)
        inventory = {**self.receipt(), "entries": [], "entry_count": 0, "payload_bytes": 0,
                     "file_bytes": self._file_usage(), "last_maintenance": self.last_maintenance,
                     "layers": {}, "total_entries": 0, "total_payload_bytes": 0,
                     "offset": offset, "limit": limit, "has_more": False}
        if not self.path.is_file():
            return {**inventory, "status": "empty"}
        try:
            with closing(self._read()) as con:
                con.execute("BEGIN")
                inventory["sqlite_pages"] = con.execute("PRAGMA page_count").fetchone()[0]
                inventory["sqlite_free_pages"] = con.execute("PRAGMA freelist_count").fetchone()[0]
                inventory["sqlite_page_bytes"] = con.execute("PRAGMA page_size").fetchone()[0]
                try:
                    totals = {table: (count, size) for table, count, size in
                              con.execute(f"SELECT layer,entries,bytes FROM {lifecycle.TOTALS}")}
                except sqlite3.OperationalError as exc:
                    if "no such table" not in str(exc):
                        raise
                    totals = {}
                for table in lifecycle.existing_layers(con):
                    count, size = totals[table] if table in totals else con.execute(
                        f"SELECT count(*),COALESCE(SUM(size),0) FROM {table}").fetchone()
                    own_count, own_size = con.execute(
                        f"SELECT count(*),COALESCE(SUM(size),0) FROM {table} WHERE profile=?", (self.profile,)).fetchone()
                    inventory["layers"][table] = {"entries": count, "payload_bytes": size,
                                                  "profile_entries": own_count, "profile_payload_bytes": own_size}
                    inventory["total_entries"] += count
                    inventory["total_payload_bytes"] += size
                layer = inventory["layers"].get(self.table)
                if layer is None:
                    return {**inventory, "status": "empty"}
                rows = self._read_rows(con, """SELECT source, source_kind, policy, size, written, {used}
                    FROM {table} WHERE profile=? ORDER BY written DESC,key LIMIT ? OFFSET ?""",
                    (self.profile, limit, offset)).fetchall()
        except sqlite3.OperationalError as exc:
            return {**inventory, "status": "empty" if "no such table" in str(exc) else "unavailable"}
        except (OSError, sqlite3.Error):
            return {**inventory, "status": "unavailable"}
        inventory["entries"] = [
            {"source_fingerprint": source, "source_kind": kind, "policy": policy,
             "payload_bytes": size, "written": written, "last_used": used,
             "compatible_policy": policy == self.policy, "within_item_limit": size <= self.limits.item_bytes}
            for source, kind, policy, size, written, used in rows
        ]
        return {**inventory, "status": "available", "entry_count": layer["profile_entries"],
                "payload_bytes": layer["profile_payload_bytes"], "has_more": offset + limit < layer["profile_entries"]}

    def maintain(self, *, clear_layer=False, clear_profile=False, prune_obsolete=False):
        """Run maintenance without new evaluations, using the cache database only."""
        if clear_layer and clear_profile:
            raise ValueError("Choose one clearing scope")
        result = {"cleared": 0, "obsolete_policy": 0, "oversized": 0}
        try:
            with closing(self._write()) as con, con:
                con.execute("BEGIN IMMEDIATE")
                lifecycle.initialize_metadata(con)
                con.execute(f"UPDATE {lifecycle.META} SET epoch=epoch+1 WHERE id=1")
                for table in lifecycle.existing_layers(con):
                    lifecycle.migrate_layer(con, table)
                    if clear_profile:
                        result["cleared"] += con.execute(f"DELETE FROM {table} WHERE profile=?", (self.profile,)).rowcount
                    elif clear_layer and table == self.table:
                        result["cleared"] += con.execute(f"DELETE FROM {table}").rowcount
                    if prune_obsolete and table == self.table:
                        result["obsolete_policy"] += con.execute(
                            f"DELETE FROM {table} WHERE profile=? AND policy<>?", (self.profile, self.policy)).rowcount
                    result["oversized"] += con.execute(
                        f"DELETE FROM {table} WHERE size>?", (self.settings["layers"][table]["item_bytes"],)).rowcount
                result.update(lifecycle.enforce_budgets(con, self.settings))
        except (OSError, sqlite3.Error) as exc:
            self.last_maintenance = {"status": "unavailable", "error_type": type(exc).__name__}
        else:
            self.last_maintenance = {"status": "completed", **result}
        return dict(self.last_maintenance)


class EvidenceIntelligenceCache(_EvidenceStore):
    dependency_identity = ("exact_source_row", "source_kind", "source_identity", "selected_base_if_applicable")

    @classmethod
    def for_workspace(cls, database_path):
        if not lifecycle.workspace_enabled():
            return None
        try:
            database = Path(database_path).resolve(strict=True)
            path = CACHE_PATH.resolve()
            if path == database or (path.exists() and path.samefile(database)):
                return None
            settings = lifecycle.load_settings(path)
            if not lifecycle.workspace_enabled(settings):
                return None
            return cls(profile=workspace_profile_identity(database), policy=project_recognition_policy(), path=path,
                       settings=settings)
        except (OSError, ValueError):
            return None

    def recognize_project(self, row, converter, *, kind, source_identity, control=None):
        """Reuse the exact converter result for a currently supplied source row."""
        if not lifecycle.enabled(self.settings, self.table):
            if control is not None:
                control.check()
            self.stats["bypassed"] += 1
            result = self._compute(lambda: converter(row))
            if control is not None:
                control.check()
            return result
        bound = source_identity if isinstance(source_identity, list) and len(source_identity) == 2 else None
        return self._remember(row, lambda: converter(row), kind=kind, source_identity=source_identity,
                              valid=lambda value: _valid_candidate(value, kind), control=control,
                              metadata={"label": str(row.get("title") or "")[:256],
                                        "record_id": str(bound[1]) if bound and kind == "library" else None,
                                        "base_sha256": bound[0] if bound and kind == "base" else None})

    def relationships(self):
        """Use the same local cache and owner with independently bounded entries."""
        if not lifecycle.enabled(self.settings, EvidenceRelationshipCache.table):
            return None
        try:
            return EvidenceRelationshipCache(profile=self.profile, policy=_json_hash([self.policy, relationship_policy()]),
                                             path=self.path, settings=self.settings)
        except OSError:
            return None

    def requirement_screening(self):
        # Cold writes dominate the sampled workload and warm reuse is close to
        # the evaluator memo. Leave persistent screening available for opt-in.
        if not lifecycle.enabled(self.settings, RequirementScreeningCache.table):
            return None
        try:
            return RequirementScreeningCache(
                profile=self.profile, policy=requirement_screening_policy(), path=self.path, settings=self.settings)
        except OSError:
            return None


class RequirementScreeningCache(_EvidenceStore):
    """Exact single-evidence retrieval hints, without scoring authority."""

    schema_version = "requirement-screening-v1"
    table = "requirement_screening_v1"
    index_prefix = "requirement_screening"
    dependency_identity = ("canonical_requirement_row", "evidence_provenance", "exact_evidence_text",
                           "experience", "native_scorer", "native_policy_active")

    def receipt(self):
        return {**super().receipt(), "authority": "single_evidence_retrieval_hint",
                "entry_limit": self.limits.entries, "max_item_bytes": self.limits.item_bytes}

    def evaluate(self, requirement_key, evidence_key, text, experience, policy, active, compute, *,
                 control=None, jd_sha256=None, base_sha256=None, record_id=None, label=None):
        def encode():
            recognized, hint = compute()
            return [recognized, list(hint) if hint is not None else None]

        row = [requirement_key, evidence_key, text, experience, policy, active]
        if jd_sha256:
            row.append(jd_sha256)
        recognized, hint = self._remember(
            row, encode,
            kind="requirement_screening", source_identity=evidence_key,
            valid=self._valid_hint, control=control, source_in_row=True,
            metadata={"jd_sha256": jd_sha256, "base_sha256": base_sha256,
                      "record_id": record_id, "label": label},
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
    dependency_identity = ("project_context", "ordered_exact_evidence_pair", "source_bullet_lineage")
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
            source_in_row=True, metadata={"label": str(project.get("title") or "")[:256],
                                         "base_sha256": project.get("base_sha256")},
        )


def _valid_candidate(value, kind):
    if not isinstance(value, dict) or not isinstance(value.get("title"), str) or not value["title"]:
        return False
    field = "resume_evidence" if kind == "base" else "evidence_library_evidence"
    evidence = value.get(field)
    return (isinstance(evidence, dict) and isinstance(evidence.get("bullets"), list)
            and all(isinstance(bullet, str) for bullet in evidence["bullets"]))
