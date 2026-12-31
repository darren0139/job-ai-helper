"""B3.5c-2: deterministic shared-policy and whole-candidate boundary tests."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from tailoring.b35_joint_skill_admission import assess_additions, assess_verified_additions, visible_ranking_keys


def skills(*labels):
    return {"skill_lines": [{"category": "Technical Skills", "items": list(labels)}]}


def fit(labels, text="Original project evidence"):
    return {"tailored_skills_used": skills(*labels),
            "tailored_projects_used": {"recommended_projects": [{"title": "Project", "draft_bullets": [text]}]}}


def analysis(project_covers=False):
    return {"canonical_requirements": [{"requirement_id": "req-ui", "text": "UI implementation",
             "importance": "core", "match_label": "direct" if project_covers else "none",
             "evidence": [{"section": "projects", "source": "resume_profile.projects.bullets",
                           "text": "Implemented UI"}] if project_covers else []}]}


def row(label, source="evidence_library.skill", match=True):
    return {"skill": label, "skill_key": label, "skill_sources": [source],
            "requirement_match_details": [{"requirement_id": "req-ui", "match_label": "direct"}] if match else []}


class JointAdmissionTests(unittest.TestCase):
    def test_concrete_authentication_does_not_depend_on_jd_coverage(self):
        decisions = assess_additions(skills(), skills("Python", "Unverified Framework"),
                                     [row("Python", "resume.languages", False)], analysis(True))
        self.assertTrue(decisions[0]["eligible"])
        self.assertFalse(decisions[1]["eligible"])

    def test_incremental_capability_is_rechecked_when_project_evidence_changes(self):
        ranking = [row("UI implementation")]
        original, changed = fit([]), fit(["UI implementation"], "Implemented UI")
        old = deepcopy(changed)
        with patch("tailoring.b35_joint_skill_admission.rank_authenticated_skills", return_value=ranking) as rank:
            self.assertTrue(assess_verified_additions({}, original, changed, analysis(False), {})[0]["eligible"])
            decision = assess_verified_additions({}, original, changed, analysis(True), {})[0]
        self.assertFalse(decision["eligible"])
        self.assertEqual(rank.call_count, 2)
        self.assertEqual(rank.call_args.args[1], changed["tailored_projects_used"])
        self.assertEqual(changed, old)

    def test_new_visible_technology_can_make_capability_redundant(self):
        ranked = [row("UI implementation"), row("React", "resume.frameworks")]
        decisions = assess_additions(skills(), skills("UI implementation", "React"), ranked, analysis())
        self.assertEqual([decision["eligible"] for decision in decisions], [False, True])
        decisions = assess_additions(skills("React"), skills("UI implementation"), ranked, analysis())
        self.assertTrue(decisions[0]["eligible"])

    def test_earlier_automatic_additions_are_not_grandfathered_at_new_frontier(self):
        original = fit(["Python"])
        subsequent = fit(["Python", "UI implementation"], "Implemented UI")
        with patch("tailoring.b35_joint_skill_admission.rank_authenticated_skills", return_value=[row("UI implementation")]):
            self.assertFalse(assess_verified_additions({}, original, subsequent, analysis(True), {})[0]["eligible"])

    def test_existing_incumbent_is_not_reclassified_or_removed(self):
        original = fit(["UI implementation"])
        changed = fit(["UI implementation"], "Implemented UI")
        with patch("tailoring.b35_joint_skill_admission.rank_authenticated_skills") as rank:
            self.assertEqual(assess_verified_additions({}, original, changed, analysis(True), {}), [])
        rank.assert_not_called()
        self.assertEqual(changed["tailored_skills_used"], original["tailored_skills_used"])

    def test_display_alias_is_bound_to_ranked_key(self):
        ranked = [row("GitHub Actions (CI)", "resume.tools"), row("UI implementation")]
        keys = visible_ranking_keys(skills("GitHub Actions"), ranked)
        self.assertIn("githubactionsci", keys)
        self.assertEqual(assess_additions(skills("GitHub Actions (CI)"), skills("GitHub Actions"), ranked, analysis()), [])


if __name__ == "__main__":
    unittest.main()
