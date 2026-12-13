from __future__ import annotations

from copy import deepcopy
import unittest

from tailoring.phase9f_tailoring_intensity import (
    recommend_tailoring_intensity, _canonical_outcomes,
    Phase9FCTailoringIntensityError,
)
from tailoring.phase9f_starting_source_ranking import (
    build_comparison_result_identity, build_ranking_result_identity, fingerprint_value,
)
from tests.test_phase9f_tailoring_intensity import make_phase9f_b_result


def fixture(*, important=16, gaps=7, required=47, overall=51, evidence=91, supporting=2):
    ranking = make_phase9f_b_result(
        name="supporting-contract", overall=overall, required_core=required,
        preferred=0, evidence=evidence, important_requirement_count=important,
        important_gap_count=gaps, deal_breaker_gap_count=0,
        preferred_requirement_count=supporting,
    )
    winner = ranking["ranked_candidates"][0]
    for row in winner["canonical_requirement_results"]:
        if row["importance"] == "preferred":
            row.update(importance="supporting", match_label="none", evidence_strength=0)
    winner["comparison_result_fingerprint"] = fingerprint_value(
        build_comparison_result_identity(
            canonical_requirement_results=winner["canonical_requirement_results"],
            deterministic_alignment_score=overall,
            required_core_coverage_score=required,
            preferred_coverage_score=0,
            evidence_strength_score=evidence,
            important_gaps=winner["important_gaps"],
        )
    )
    ranking["recommended_source"] = deepcopy(winner)
    ranking["ranking_fingerprint"] = fingerprint_value(build_ranking_result_identity(
        ranking_input_fingerprint=ranking["ranking_input_fingerprint"],
        ranked_candidates=ranking["ranked_candidates"],
    ))
    return ranking


def recommend(ranking):
    return recommend_tailoring_intensity(ranking, expected_ranking_input_fingerprint=ranking["ranking_input_fingerprint"])


class SupportingImportanceTests(unittest.TestCase):
    def test_report_shape_recommends_full_without_counting_supporting_as_core(self):
        ranking = fixture()
        before = deepcopy(ranking)
        result = recommend(ranking)
        self.assertEqual(result["status"], "recommended", result)
        self.assertEqual(result["recommended_intensity"], "full")
        self.assertEqual(result["decisive_rule"]["code"], "full_required_core_below_partial")
        self.assertEqual(result["metrics"]["important_gap_count"], 7)
        self.assertEqual(result["metrics"]["important_requirement_count"], 16)
        self.assertEqual(result["metrics"]["current_jd_alignment"], 51)
        rows = result["semantic_identity"]["current_jd_winner"]["canonical_requirement_outcomes"]
        self.assertEqual(sum(r["importance"] == "supporting" for r in rows), 2)
        self.assertEqual(ranking, before)

    def test_supporting_missing_does_not_block_reuse_when_existing_gates_pass(self):
        result = recommend(fixture(important=10, gaps=0, required=90, overall=90, evidence=90))
        self.assertEqual(result["recommended_intensity"], "reuse", result)
        self.assertEqual(result["metrics"]["important_gap_count"], 0)
        self.assertEqual(result["metrics"]["important_requirement_count"], 10)

    def test_supporting_only_still_fails_closed(self):
        result = recommend(fixture(important=0, gaps=0, required=0, overall=0, evidence=0))
        self.assertEqual(result["failure_code"], "insufficient_important_requirement_scope", result)

    def test_unknown_importance_still_fails_with_id(self):
        for label in ("unexpected", ""):
            with self.subTest(label=label), self.assertRaises(Phase9FCTailoringIntensityError) as exc:
                _canonical_outcomes({"canonical_requirement_results": [{"requirement_id": "req_unknown", "importance": label, "match_label": "none", "evidence_strength": 0}]})
            self.assertEqual(exc.exception.code, "canonical_requirement_importance_invalid")
            self.assertIn("req_unknown", str(exc.exception))

    def test_supporting_invalid_match_or_evidence_remains_rejected(self):
        for label, strength in (("unexpected", 0), ("none", 5), ("direct", 6)):
            with self.subTest(label=label, strength=strength), self.assertRaises(Phase9FCTailoringIntensityError):
                _canonical_outcomes({"canonical_requirement_results": [{"requirement_id": "req_support", "importance": "supporting", "match_label": label, "evidence_strength": strength}]})


if __name__ == "__main__":
    unittest.main()
