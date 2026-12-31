import unittest

from tailoring.claim_observations_b250a import analyze_project
from tailoring.phase9f_bullet_redundancy import group_coverage_relationship
from tailoring.unified_content_quality_b243 import audit, marginally_redundant_capability, regression
from tests.test_project_narrative_b239b import ASSET, AUDIO, BROAD2


SUMMARY = "Built gameplay and UI features in a small team, contributing to a completed mobile game released on Google Play."
UI = "Implemented user-facing UI features such as sliders and level-locking screens to support player progression."
GAMEPLAY = "Scripted Unity gameplay features including power-ups, environmental hazards, and high-score tracking for a published mobile game."


class ConceptualRedundancyTests(unittest.TestCase):
    def test_specific_bullets_collectively_cover_broad_summary(self):
        result = group_coverage_relationship(
            SUMMARY, [UI, GAMEPLAY], context=["Published on Google Play", "Team of 2"])
        self.assertEqual(result["relationship"], "group_covered_summary")
        self.assertEqual(set(result["uncovered_facets"]), set())
        self.assertFalse(result["deletion_authority"])

    def test_partial_overlap_keeps_uncovered_gameplay_evidence(self):
        result = group_coverage_relationship(SUMMARY, [UI], context=["Published on Google Play", "Team of 2"])
        self.assertEqual(result["relationship"], "partial_conceptual_overlap")
        self.assertIn("gameplay_features", result["uncovered_facets"])

    def test_header_publication_and_team_size_repeats_are_reported(self):
        findings = analyze_project(
            "CyberSphere — Shooter Game",
            ["C#, Unity Engine", "Published on Google Play", "Team of 2"],
            [SUMMARY, UI, GAMEPLAY],
        )
        kinds = {item["kind"] for item in findings}
        self.assertIn("publication_context_repeat", kinds)
        self.assertIn("team_scope_context_repeat", kinds)
        self.assertIn("group_covered_summary", kinds)
        self.assertTrue(all(item["disposition"] == "candidate_only" for item in findings))
        migration = analyze_project("The Great Migration", ["C++, Custom Game Engine, FMOD", "Team of 8"],
                                    [ASSET, BROAD2, AUDIO])
        self.assertIn("team_size_context_repeat", {item["kind"] for item in migration})

    def test_concrete_technology_repetition_does_not_get_capability_penalty(self):
        projects = {"recommended_projects": [{
            "title": "Data Processing",
            "resume_header_tools": ["Docker"],
            "draft_bullets": ["Containerized the data-processing workflow with Docker for consistent execution."],
        }]}
        skills = {"skill_lines": [{"category": "Cloud & DevOps", "items": ["Docker"]}],
                  "deterministic_skill_ranking": []}
        result = audit(projects, skills, {})
        self.assertFalse(result["generic_capability_overlap"])
        self.assertFalse(marginally_redundant_capability("Docker", projects, {}))

    def test_specific_security_mechanism_repetition_is_preserved(self):
        projects = {"recommended_projects": [{
            "title": "QueryAI",
            "draft_bullets": ["Implemented Row-Level Security policies to secure database operations."],
        }]}
        self.assertFalse(marginally_redundant_capability("Row-Level Security", projects, {}))

    def test_collective_summary_is_detected_and_removing_it_improves_quality(self):
        before_projects = {"recommended_projects": [{"title": "CyberSphere", "resume_header_context":
            ["Published on Google Play", "Team of 2"], "draft_bullets": [SUMMARY, UI, GAMEPLAY]}]}
        after_projects = {"recommended_projects": [{"title": "CyberSphere", "resume_header_context":
            ["Published on Google Play", "Team of 2"], "draft_bullets": [UI, GAMEPLAY]}]}
        before = audit(before_projects, {"skill_lines": []}, {})
        after = audit(after_projects, {"skill_lines": []}, {})
        self.assertEqual(before["group_covered_summary_count"], 1)
        self.assertEqual(after["group_covered_summary_count"], 0)
        self.assertFalse(regression(before["quality"], after["quality"]))
        self.assertTrue(regression(after["quality"], before["quality"]))

    def test_partial_overlap_keeps_unique_interface_evidence(self):
        finding = group_coverage_relationship(SUMMARY, [GAMEPLAY],
                                              context=["Published on Google Play", "Team of 2"])
        self.assertEqual(finding["relationship"], "partial_conceptual_overlap")
        self.assertIn("interface_features", finding["uncovered_facets"])

    def test_generic_capability_overlap_counts_project_and_internship_evidence(self):
        projects = {"recommended_projects": [{
            "title": "Workout Buddy",
            "draft_bullets": ["Integrated team members' code into a working Android application, supporting collaboration across a 5-person project."],
        }]}
        skills = {"skill_lines": [{"category": "Web & App", "items": ["team collaboration"]}],
                  "deterministic_skill_ranking": []}
        profile = {"experience": [{"bullets": [
            "Collaborated with a six-person intern team in a Scrum environment to integrate features into the completed simulation."
        ]}]}
        result = audit(projects, skills, {}, resume_profile=profile)
        overlap, = result["generic_capability_overlap"]
        self.assertEqual(set(overlap["evidence_sections"]), {"projects", "experience"})
        self.assertFalse(result["native_score_claim"])


if __name__ == "__main__":
    unittest.main()
