from __future__ import annotations

import unittest
from unittest.mock import patch

from tailoring.adaptive_skill_selection_v2 import apply_adaptive_skill_selection
from tailoring.stable_tailoring_ranking import build_deterministic_skills_result
from tailoring.technology_first_skill_admission import (
    VERSION as ADMISSION_VERSION,
    assess_visible_skill_admission,
)


def _analysis(*requirements):
    return {"canonical_requirements": list(requirements)}


class TechnologyFirstPolicyTests(unittest.TestCase):
    def test_policy_version_is_registered_in_generation_and_fit_cache_identity(self):
        from tailoring.quality_cache_inspector_b2550f import (
            fit_policy_identity, generation_policy_identity,
        )
        from tailoring.technology_display import VERSION as DISPLAY_VERSION
        from tailoring.unified_content_quality_b243 import VERSION as QUALITY_VERSION

        generation = generation_policy_identity()
        fitting = fit_policy_identity()
        self.assertEqual(generation["visible_skill_admission"], ADMISSION_VERSION)
        self.assertEqual(generation["technology_display"], DISPLAY_VERSION)
        self.assertEqual(fitting["content_quality"], QUALITY_VERSION)
        with patch("tailoring.technology_first_skill_admission.VERSION", ADMISSION_VERSION + "+next"):
            self.assertNotEqual(generation_policy_identity()["visible_skill_admission"],
                                generation["visible_skill_admission"])

    def test_generation_preserves_provenance_and_filters_generic_capabilities(self):
        profile = {"skills": {"languages": ["C#"], "capabilities": ["game systems", "SQL"]}}
        evidence = [
            {"id": "experience-1", "title": "Service work", "category": "Experience",
             "skills": [], "tools": ["Docker"]},
            {"id": "project-1", "title": "Interface project", "category": "Project",
             "skills": ["UI implementation"], "tools": ["Unity Engine"]},
        ]
        analysis = _analysis({
            "requirement_id": "req-ui",
            "text": "UI implementation",
            "importance": "core",
            "score_eligible": True,
            "evidence": [],
        })
        frozen_analysis = {"canonical_requirements": [dict(analysis["canonical_requirements"][0])]}
        result = build_deterministic_skills_result(
            raw_result={}, resume_profile=profile, evidence_items=evidence,
            stable_analysis=analysis, max_items=40,
        )
        ranked = {row["skill"]: row for row in result["deterministic_skill_ranking"]}
        visible = {item for line in result["skill_lines"] for item in line["items"]}

        self.assertEqual(result["visible_skill_admission_policy_version"], ADMISSION_VERSION)
        self.assertTrue({"C#", "SQL", "Docker", "Unity Engine", "UI implementation"}.issubset(visible))
        self.assertNotIn("game systems", visible)
        self.assertIn("game systems", ranked)  # Internal evidence mapping remains available.
        self.assertEqual(ranked["C#"]["visible_skill_admission"]["reason"], "authenticated_concrete_technology")
        self.assertEqual(ranked["UI implementation"]["visible_skill_admission"]["reason"],
                         "authenticated_incremental_jd_capability")
        self.assertIn("req-ui", ranked["UI implementation"]["matched_requirement_ids"])
        self.assertEqual(analysis, frozen_analysis)  # Internal scoring input is unchanged.
        self.assertIn("languages", " ".join(ranked["C#"]["skill_sources"]))
        self.assertTrue(any(p["source_field"] == "tools" for p in ranked["Docker"]["source_provenance"]))
        self.assertTrue(any(p["source_field"] == "skills" for p in ranked["UI implementation"]["source_provenance"]))

    def test_incremental_capability_is_rejected_when_non_skill_evidence_already_covers_requirement(self):
        row = {
            "skill": "UI implementation", "category": "Technical Skills",
            "skill_sources": ["evidence_library.skill"],
            "requirement_match_details": [{"requirement_id": "req-ui", "match_label": "direct"}],
        }
        analysis = _analysis({
            "requirement_id": "req-ui", "match_label": "direct",
            "evidence": [{"section": "projects", "source": "project.bullets", "text": "Built UI"}],
        })
        decision = assess_visible_skill_admission(row, stable_analysis=analysis, candidate_rows=[row])
        self.assertFalse(decision["eligible"])
        self.assertEqual(decision["reason"], "capability_is_internal_without_incremental_jd_coverage")

    def test_earlier_unselected_ranked_capability_does_not_suppress_incremental_coverage(self):
        earlier = {
            "skill": "game systems", "category": "Technical Skills",
            "skill_sources": ["evidence_library.skill"],
            "requirement_match_details": [{"requirement_id": "req-systems", "match_label": "direct"}],
        }
        candidate = {
            "skill": "audio systems", "category": "Technical Skills",
            "skill_sources": ["evidence_library.skill"],
            "requirement_match_details": [{"requirement_id": "req-systems", "match_label": "transferable"}],
        }
        analysis = _analysis({
            "requirement_id": "req-systems", "text": "audio systems", "match_label": "direct",
            "evidence": [],
        })
        unselected = assess_visible_skill_admission(
            candidate, stable_analysis=analysis, candidate_rows=[earlier, candidate],
        )
        visible = assess_visible_skill_admission(
            candidate, stable_analysis=analysis, candidate_rows=[earlier, candidate],
            currently_visible_skill_keys={"gamesystems"},
        )
        self.assertTrue(unselected["eligible"])
        self.assertFalse(visible["eligible"])

    def test_primary_category_membership_does_not_make_generic_capability_concrete(self):
        generic = {
            "skill": "UI implementation", "category": "Tools & Platforms",
            "skill_sources": ["evidence_library.skill"],
        }
        generic_decision = assess_visible_skill_admission(
            generic, stable_analysis=_analysis(), candidate_rows=[generic],
        )
        self.assertFalse(generic_decision["eligible"])
        self.assertEqual(generic_decision["reason"], "capability_is_internal_without_incremental_jd_coverage")

        concrete = {
            "skill": "Python", "category": "Technical Skills",
            "skill_sources": ["resume.languages"],
        }
        concrete_decision = assess_visible_skill_admission(
            concrete, stable_analysis=_analysis(), candidate_rows=[concrete],
        )
        self.assertTrue(concrete_decision["eligible"])
        self.assertEqual(concrete_decision["reason"], "authenticated_concrete_technology")

    def test_adaptive_selection_uses_same_admission_and_marks_deferred_vs_internal(self):
        ranked = [
            {"skill": "Python", "skill_key": "python", "category": "Programming",
             "skill_sources": ["resume.languages"], "deterministic_priority_score": 100},
            {"skill": "audio systems", "skill_key": "audio systems", "category": "Technical Skills",
             "skill_sources": ["evidence_library.skill"], "deterministic_priority_score": 80},
        ]
        skills = {
            "skill_lines": [{"category": "Programming", "items": ["Python"]}],
            "deterministic_skill_ranking": ranked,
            "skill_priorities": ranked[:1],
        }
        result = apply_adaptive_skill_selection(skills, mode="preserve_supported")
        visible = {item for line in result["skill_lines"] for item in line["items"]}
        self.assertEqual(visible, {"Python"})
        self.assertIn("audiosystems", result["adaptive_fit_selection"]["internal_only_skill_keys"])
        self.assertEqual(result["adaptive_fit_selection"]["actual_rendered_inclusion"],
                         "pending_exact_document_readback")


if __name__ == "__main__":
    unittest.main()
