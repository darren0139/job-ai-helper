"""Persist only the optimizer's deterministic actual-document keyword evidence."""
from contextlib import contextmanager
from functools import lru_cache
import hashlib
import json
from tailoring import evidence_cache_lifecycle as lifecycle
from tailoring.evidence_intelligence_cache import EvidenceIntelligenceCache, _EvidenceStore, _policy_fingerprint


@lru_cache(maxsize=1)
def candidate_keyword_policy():
    return _policy_fingerprint(
        "analysis_stability/stable_evidence_scoring.py",
        "analysis_stability/evidence_support.py",
        "analysis_stability/b229_recognition.py",
        "analysis_stability/b229_interpersonal.py",
        "analysis_stability/jd_section_inference.py",
        "tailoring/technology_database_evidence_v312b219b.py",
        "tailoring/phase9f_scoring_policy_registry_v312b2190.py",
    )


class CandidateKeywordCache(_EvidenceStore):
    schema_version = "optimizer-candidate-keyword-v1"
    table = "optimizer_candidate_keyword_v1"
    index_prefix = "optimizer_candidate_keyword"
    dependency_identity = ("selected_base_sha256", "candidate_docx_sha256", "exact_jd_text",
                           "ordered_canonical_requirements", "acronym_map",
                           "ordered_represented_profile", "actual_resume_text", "interpersonal_mode",
                           "native_policy_active")

    @classmethod
    def for_workspace(cls, database_path):
        owner = EvidenceIntelligenceCache.for_workspace(database_path)
        if owner is None or not lifecycle.enabled(owner.settings, cls.table):
            return None
        try:
            return cls(profile=owner.profile, policy=candidate_keyword_policy(),
                       path=owner.path, settings=owner.settings)
        except OSError:
            return None

    def match(self, compute, inputs, *, base_sha, docx_sha, jd_text, control=None):
        from analysis_stability.stable_evidence_scoring import _V312A17_RUNTIME_ACTIVE

        if control is not None:
            control.check()
        try:
            # Skill category traversal can break witness ties. Preserve mapping
            # order as well as list order before passing the digest to the store.
            encoded = json.dumps([jd_text, inputs, _V312A17_RUNTIME_ACTIVE],
                                 allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            if len(encoded) > self.limits.input_bytes:
                raise ValueError("Candidate keyword inputs exceed the storage limit")
        except (TypeError, ValueError, OverflowError, RecursionError):
            self.stats["bypassed"] += 1
            result = self._compute(lambda: compute(**inputs))
            if control is not None:
                control.check()
            return result
        digest = hashlib.sha256(encoded).hexdigest()
        return self._remember(
            [base_sha, docx_sha, digest], lambda: compute(**inputs), kind="candidate_keyword",
            source_identity=docx_sha, source_in_row=True, valid=self._valid, control=control,
            metadata={"jd_sha256": hashlib.sha256(jd_text.encode("utf-8")).hexdigest(),
                      "base_sha256": base_sha})

    @contextmanager
    def trial(self):
        """Publish new seeds only after the current verifier returns successfully."""
        state = self._execution_state()
        if state is None or state.defer_flush:
            yield
            return
        count, size = len(state.pending), state.pending_bytes
        state.defer_flush = True
        try:
            yield
        except BaseException:
            del state.pending[count:]
            state.pending_bytes = size
            state.local.clear()
            state.local_bytes = 0
            raise
        finally:
            state.defer_flush = False
        state.flush_if_full()

    @staticmethod
    def _valid(value):
        return (type(value) is dict and value.keys() == {"present", "missing"}
                and all(type(rows) is list for rows in value.values())
                and all(type(row) is dict and type(row.get("keyword")) is str
                        and all(type(item) is str for item in row.values())
                        for rows in value.values() for row in rows)
                and all({"matched_resume_term", "match_type", "evidence_type", "found_in", "match_reason"} <= row.keys()
                        for row in value["present"]))
