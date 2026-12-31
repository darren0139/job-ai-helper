"""Bounded, local management of the existing Evidence Intelligence SQLite tables."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
import json
import sqlite3

from resume_builder.native_render_cache_b230 import CACHE_PATH
from tailoring import evidence_cache_lifecycle as lifecycle
from tailoring.evidence_intelligence_cache import (
    EvidenceIntelligenceCache, EvidenceRelationshipCache, RequirementScreeningCache,
    _json_hash, project_recognition_policy, relationship_policy, requirement_screening_policy,
    workspace_profile_identity,
)
from tailoring.optimizer_candidate_keyword_cache import CandidateKeywordCache, candidate_keyword_policy
from tailoring.ui_timing import timed_ui_call


LAYERS = {
    EvidenceIntelligenceCache.table: "Project evidence recognition",
    EvidenceRelationshipCache.table: "Achievement relationships",
    RequirementScreeningCache.table: "Requirement screening",
    CandidateKeywordCache.table: "Candidate keyword evaluation",
}
JD_LAYERS = (RequirementScreeningCache.table, CandidateKeywordCache.table)
RECORD_LAYERS = (EvidenceIntelligenceCache.table, RequirementScreeningCache.table)
NATIVE = {
    "pdf_cache": ("Native PDF renders", "size"),
    "layout_cache": ("Native layout", "length(CAST(geometry AS BLOB))"),
    "optimizer_search_checkpoints": ("Optimizer checkpoint records", "length(payload)"),
}


@dataclass(frozen=True)
class Selection:
    """One explicit deletion scope. Fingerprint and record matching are exact."""
    profile: str | None
    operation: str
    value: str | tuple[str, ...] | None = None
    layer: str | None = None
    jd_sha256: str | None = None


class CacheManagement:
    def __init__(self, profile, path):
        self.profile = profile
        self.path = Path(path).resolve()

    @classmethod
    def cache_path_for_workspace(cls, database_path):
        database = Path(database_path).resolve(strict=True)
        path = CACHE_PATH.resolve()
        if path == database or (path.exists() and path.samefile(database)):
            raise ValueError("Unsafe cache location")
        return path

    @classmethod
    def for_workspace(cls, database_path):
        path = cls.cache_path_for_workspace(database_path)
        database = Path(database_path).resolve(strict=True)
        return cls(timed_ui_call("cache_evidence_profile", workspace_profile_identity, database), path)

    @contextmanager
    def reader(self):
        if not self.path.exists():
            yield None
        else:
            with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=0.1)) as con:
                con.row_factory = sqlite3.Row
                con.execute("BEGIN")
                yield con

    @contextmanager
    def writer(self):
        # Never create a database during management. A missing cache has no entries.
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=0.1)) as con, con:
            con.execute("BEGIN IMMEDIATE")
            yield con

    @staticmethod
    def policies():
        recognition = project_recognition_policy()
        return {
            EvidenceIntelligenceCache.table: recognition,
            EvidenceRelationshipCache.table: _json_hash([recognition, relationship_policy()]),
            RequirementScreeningCache.table: requirement_screening_policy(),
            CandidateKeywordCache.table: candidate_keyword_policy(),
        }

    def overview(self):
        owner = EvidenceIntelligenceCache(profile=self.profile, policy=project_recognition_policy(), path=self.path)
        result = owner.inspect(limit=0)
        result["native"] = {}
        result["policy_rows"] = {}
        with self.reader() as con:
            if con is not None:
                tables = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                for table, (_, size) in NATIVE.items():
                    if table in tables:
                        count, payload = con.execute(f"SELECT count(*), COALESCE(SUM({size}),0) FROM {table}").fetchone()
                        result["native"][table] = {"entries": count, "payload_bytes": payload}
                for layer, policy in self.policies().items():
                    if layer in tables:
                        current, obsolete = con.execute(f"""SELECT
                            COUNT(CASE WHEN policy=? THEN 1 END), COUNT(CASE WHEN policy<>? THEN 1 END)
                            FROM {layer} WHERE profile=?""", (policy, policy, self.profile)).fetchone()
                        result["policy_rows"][layer] = {"current": current, "obsolete": obsolete}
        return result

    def profiles(self):
        with self.reader() as con:
            if con is None:
                return [self.profile]
            tables = lifecycle.existing_layers(con)
            union = " UNION ".join(f"SELECT DISTINCT profile FROM {layer}" for layer in tables)
            rows = [row[0] for row in con.execute(f"{union} ORDER BY profile LIMIT 100")] if tables else []
            return [self.profile, *(profile for profile in rows if profile != self.profile)]

    def availability(self, jd=None, *, diagnostic=False):
        """Count inventory without loading cached results or initializing schema."""
        policies = self.policies() if diagnostic else {}
        result = {"storage": "missing", "layers": {}}
        with self.reader() as con:
            if con is None:
                return result
            result["storage"] = "available"
            for layer in timed_ui_call("cache_inspection_schema", lifecycle.existing_layers, con):
                columns = {row[1] for row in con.execute(f"PRAGMA table_info({layer})")}
                has_jd = layer in JD_LAYERS and "jd_sha256" in columns
                parameters = []
                jd_count = "0"
                if jd and has_jd:
                    jd_count = "COUNT(CASE WHEN profile=? AND jd_sha256=? THEN 1 END)"
                    parameters.extend((self.profile, jd))
                unknown = "0"
                if layer in JD_LAYERS:
                    without_jd = "AND (jd_sha256 IS NULL OR jd_sha256='')" if has_jd else ""
                    unknown = f"COUNT(CASE WHEN profile=? {without_jd} THEN 1 END)"
                    parameters.append(self.profile)
                compatible = "0"
                if diagnostic:
                    compatible = "COUNT(CASE WHEN profile=? AND policy=? THEN 1 END)"
                    parameters.extend((self.profile, policies[layer]))
                row = con.execute(f"""SELECT {jd_count}, {unknown}, {compatible}, COUNT(*),
                                  COUNT(CASE WHEN profile=? THEN 1 END) FROM {layer}""",
                                  (*parameters, self.profile)).fetchone()
                result["layers"][layer] = dict(zip(("jd", "unassociated", "policy_match", "total", "profile"), row))
        return result

    def applications(self, database_path):
        """Load searchable saved application labels without their large report payloads."""
        with self._application_reader(database_path) as con:
            rows = con.execute("SELECT id, job_title, company FROM applications ORDER BY id DESC")
            return {app: " — ".join(part for part in (title, company, f"App {app}") if part)
                    for app, title, company in rows}

    @contextmanager
    def _application_reader(self, database_path):
        path = Path(database_path).resolve(strict=True)
        if workspace_profile_identity(path) != self.profile:
            raise ValueError("Application belongs to a different workspace")
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.1)) as con:
            yield con

    @staticmethod
    def _saved_jd(con, application_id):
        row = con.execute("""SELECT CASE WHEN json_valid(report_json) THEN
            CASE WHEN json_type(report_json, '$.raw_jd_text')='text'
                 THEN json_extract(report_json, '$.raw_jd_text') END END FROM applications WHERE id=?""",
            (int(application_id),)).fetchone()
        text = row[0] if row else None
        return text if isinstance(text, str) and text.strip() else None

    def application_jd(self, database_path, application_id):
        """Bind the application's saved raw JD, without changing its record."""
        with self._application_reader(database_path) as con:
            text = self._saved_jd(con, application_id)
        if text is None:
            return None
        from tailoring.document_grounded_analysis import text_fingerprint
        return text_fingerprint(text)

    def shared_jd_applications(self, database_path, application_id, expected_jd):
        """Return a bounded sample of other saved applications matching exact JD text."""
        from tailoring.document_grounded_analysis import text_fingerprint

        with self._application_reader(database_path) as con:
            text = self._saved_jd(con, application_id)
            if text is None or text_fingerprint(text) != expected_jd:
                raise ValueError("The application's saved JD has changed")
            matches = con.execute("""SELECT id, job_title, company FROM applications
                WHERE id<>? AND CASE WHEN json_valid(report_json)
                    THEN json_extract(report_json, '$.raw_jd_text') END = ?
                ORDER BY id DESC LIMIT 6""", (application_id, text)).fetchall()
        return [" — ".join(part for part in (title, company, f"App {app}") if part)
                for app, title, company in matches[:5]], len(matches) > 5

    def refresh_recognition(self, database_path, evidence_ids, selection, preview):
        """Recompute the selected current Library rows using the normal converter."""
        path = Path(database_path).resolve(strict=True)
        if (workspace_profile_identity(path) != self.profile or selection.profile != self.profile
                or selection.layer != EvidenceIntelligenceCache.table or selection.operation != "keys"):
            raise ValueError("Refresh requires selected recognition rows from the current profile")
        owner = EvidenceIntelligenceCache.for_workspace(path)
        if owner is None or owner.path != self.path or not lifecycle.enabled(owner.settings, owner.table):
            raise ValueError("Enable recognition caching before rebuilding entries")
        with self.reader() as con:
            targets = list(self._targets(con, selection)) if con else []
            records = [row[0] for table, where, args in targets
                       for row in con.execute(f"SELECT record_id FROM {table} WHERE {where}", args)]
        if not records or None in records or set(records) != {str(item_id) for item_id in evidence_ids}:
            raise ValueError("Selected entries lack an exact Evidence Library record")
        from database.user_profile_manager import get_all_evidence_items_for_snapshot
        from tailoring.project_section_tailor import build_project_candidate_pool

        rows = get_all_evidence_items_for_snapshot(read_only=True, db_path=path, item_ids=evidence_ids)
        eligible = [row for row in rows if str(row.get("category", "")).strip().casefold() == "project"]
        if {str(row["id"]) for row in eligible} != set(records):
            raise ValueError("Some selected Library records are missing or no longer project evidence")
        self.delete(selection, preview)
        with owner.execution():
            build_project_candidate_pool(resume_profile={}, evidence_items=eligible, evidence_cache=owner)
        return owner.receipt()

    def entries(self, profile, *, layer=None, layers=None, status=None, search="", exact=None,
                limit=30, offset=0, counts=None, source_kind=None, source_counts=None, unassociated_jd=False,
                facets_only=False):
        exact = exact or {}
        if (layer is not None and layer not in LAYERS) or (layers is not None and set(layers) - LAYERS.keys()):
            raise ValueError("Unknown cache layer")
        if exact.keys() - {"key", "source", "jd_sha256", "base_sha256", "policy", "record_id"}:
            raise ValueError("Unknown cache filter")
        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))
        policies = self.policies() if not facets_only or status in {"current", "obsolete"} else {}
        queries, parameters = [], []
        with self.reader() as con:
            if con is None:
                return [], False
            for table in lifecycle.existing_layers(con):
                if (layer and table != layer) or (layers is not None and table not in layers):
                    continue
                columns = {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
                if any(field not in columns for field in exact):
                    continue
                tests, values = ["profile=?"], [profile]
                if source_kind is not None:
                    tests.append("source_kind=?")
                    values.append(source_kind)
                if unassociated_jd and "jd_sha256" in columns:
                    tests.append("(jd_sha256 IS NULL OR jd_sha256='')")
                for field, value in exact.items():
                    tests.append(f"{field}=?")
                    values.append(value)
                if status in {"current", "obsolete"}:
                    tests.append("policy=?" if status == "current" else "policy<>?")
                    values.append(policies[table])
                if search.strip():
                    searchable = [field for field in ("key", "source", "label", "record_id", "jd_sha256")
                                  if field in columns]
                    tests.append("(" + " OR ".join(f"instr(lower({field}), lower(?))>0" for field in searchable) + ")")
                    values.extend([search.strip()] * len(searchable))
                metadata = ", ".join(field if field in columns else f"NULL AS {field}"
                                     for field in lifecycle.ENTRY_METADATA)
                last_used = "COALESCE(last_used,written)" if "last_used" in columns else "written"
                queries.append(f"""SELECT '{table}' AS layer,key,source,source_kind,policy,size,written,
                                {last_used} AS used,{metadata} FROM {table} WHERE {" AND ".join(tests)}""")
                parameters.extend(values)
            if not queries:
                return [], False
            union = " UNION ALL ".join(queries)
            if counts is not None and source_counts is not None:
                for name, kind, number in con.execute(
                    f"SELECT layer, source_kind, count(*) FROM ({union}) GROUP BY layer, source_kind ORDER BY source_kind",
                    parameters,
                ):
                    counts[name] = counts.get(name, 0) + number
                    if kind in source_counts or len(source_counts) < 40:
                        source_counts[kind] = source_counts.get(kind, 0) + number
            elif counts is not None:
                counts.update(con.execute(f"SELECT layer, count(*) FROM ({union}) GROUP BY layer", parameters))
            elif source_counts is not None:
                source_counts.update(con.execute(
                    f"SELECT source_kind, count(*) FROM ({union}) GROUP BY source_kind ORDER BY source_kind LIMIT 40",
                    parameters,
                ))
            if facets_only:
                return [], False
            rows = con.execute(union + " ORDER BY written DESC,layer,key LIMIT ? OFFSET ?",
                               (*parameters, limit + 1, offset)).fetchall()
        entries = [dict(row) for row in rows[:limit]]
        for row in entries:
            row["policy_status"] = "current" if row["policy"] == policies[row["layer"]] else "obsolete"
        return entries, len(rows) > limit

    def result(self, profile, layer, key):
        """Read only the selected payload after verifying its existing digest."""
        if layer not in LAYERS:
            raise ValueError("Unknown cache layer")
        with self.reader() as con:
            if con is None or layer not in lifecycle.existing_layers(con):
                return None
            row = con.execute(f"""SELECT payload,digest FROM {layer}
                WHERE profile=? AND key=? AND length(CAST(payload AS BLOB)) <= ?""",
                              (profile, key, lifecycle.load_settings(self.path)["layers"][layer]["item_bytes"])).fetchone()
        if row is None:
            return None
        value = json.loads(row["payload"])
        if _json_hash([key, value]) != row["digest"]:
            raise ValueError("Cached payload failed its integrity check")
        return value

    def _targets(self, con, selection):
        op, value, profile, layer = selection.operation, selection.value, selection.profile, selection.layer
        if op not in {"keys", "jd", "source", "record", "layer", "profile", "obsolete"}:
            raise ValueError("Unknown maintenance scope")
        if layer is not None and layer not in LAYERS:
            raise ValueError("Unknown cache layer")
        if op in {"layer", "obsolete", "keys", "source"} and layer is None:
            raise ValueError("Select a cache layer")
        if profile is None and op != "layer":
            raise ValueError("Select a profile")
        if op == "keys" and (type(value) is not tuple or not 1 <= len(value) <= 100):
            raise ValueError("Select between 1 and 100 exact entries")
        if op in {"jd", "source", "record"} and (type(value) is not str or not value):
            raise ValueError("An exact identity is required")
        for table in lifecycle.existing_layers(con):
            if (layer and table != layer or (op == "jd" or selection.jd_sha256) and table not in JD_LAYERS
                    or op == "record" and table not in RECORD_LAYERS):
                continue
            tests, args = (["profile=?"], [profile]) if profile is not None else ([], [])
            if op == "keys":
                tests.append("key IN (" + ",".join("?" for _ in value) + ")")
                args.extend(value)
                if selection.jd_sha256:
                    if "jd_sha256" not in {row[1] for row in con.execute(f"PRAGMA table_info({table})")}:
                        continue
                    tests.append("jd_sha256=?")
                    args.append(selection.jd_sha256)
            if op in {"jd", "source", "record"}:
                field = {"jd": "jd_sha256", "source": "source", "record": "record_id"}[op]
                if field not in {row[1] for row in con.execute(f"PRAGMA table_info({table})")}:
                    continue
                tests.append(f"{field}=?")
                args.append(value)
            if op == "obsolete":
                tests.append("policy<>?")
                args.append(self.policies()[table])
            yield table, " AND ".join(tests) or "1=1", args

    def _counts(self, con, targets):
        return {table: con.execute(f"SELECT count(*) FROM {table} WHERE {where}", args).fetchone()[0]
                for table, where, args in targets}

    def preview(self, selection):
        with self.reader() as con:
            if con is None:
                return 0, {}
            return lifecycle.epoch(con), self._counts(con, self._targets(con, selection))

    def delete(self, selection, preview):
        with self.writer() as con:
            targets = list(self._targets(con, selection))
            counts = self._counts(con, targets)
            if (lifecycle.epoch(con), counts) != preview:
                raise ValueError("Cache contents changed. Preview the deletion again.")
            if not sum(counts.values()):
                return counts
            lifecycle.initialize_metadata(con)
            con.execute(f"UPDATE {lifecycle.META} SET epoch=epoch+1 WHERE id=1")
            for table, where, args in targets:
                lifecycle.migrate_layer(con, table)
                con.execute(f"DELETE FROM {table} WHERE {where}", args)
            return counts

    def capacity(self, *, preview=None):
        """Preview exact capacity deletions with a savepoint and apply on confirmation."""
        if not self.path.exists():
            return 0, {}, 0, {}, ""
        settings = lifecycle.load_settings(self.path)
        with self.writer() as con:
            epoch = lifecycle.epoch(con)
            con.execute("SAVEPOINT capacity_preview")
            lifecycle.initialize_metadata(con)
            oversized = 0
            tables = lifecycle.existing_layers(con)
            before = {}
            for table in tables:
                lifecycle.migrate_layer(con, table)
                before[table] = con.execute(f"SELECT entries FROM {lifecycle.TOTALS} WHERE layer=?", (table,)).fetchone()[0]
                oversized += con.execute(f"DELETE FROM {table} WHERE size>?",
                                        (settings["layers"][table]["item_bytes"],)).rowcount
            reasons = lifecycle.enforce_budgets(con, settings)
            removed = {table: before[table] - count for table, count in
                       con.execute(f"SELECT layer,entries FROM {lifecycle.TOTALS}") if table in before}
            result = epoch, reasons, oversized, removed, _json_hash(settings)
            if preview is None:
                con.execute("ROLLBACK TO capacity_preview")
            elif preview != result:
                raise ValueError("Capacity or cache contents changed. Preview again.")
            elif oversized or sum(result[1].values()):
                con.execute(f"UPDATE {lifecycle.META} SET epoch=epoch+1 WHERE id=1")
            con.execute("RELEASE capacity_preview")
            return result
