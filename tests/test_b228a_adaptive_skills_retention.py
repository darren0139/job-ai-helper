"""B2.28a: fit-only selection boundaries, not native Job Match or PDF fit."""
import unittest
from copy import deepcopy
from tailoring.adaptive_skill_selection_v2 import (
    apply_adaptive_skill_selection as select,
    supported_skill_options,
    normalise_adaptive_fit_settings,
    MAX_PRESERVE_SUPPORTED,
)


def fixture(n=131, matched=2, project=5):
    rows = [{"skill": f"Tool {i}", "skill_key": f"tool{i}", "category": "Tools",
             "required_match": i < matched, "preferred_match": False,
             "selected_project_support": n-project <= i,
             "resume_support": True, "deterministic_priority_score": n-i,
             "skill_sources": ["evidence_library.tool"]}
            for i in range(n)]
    return {"deterministic_skill_ranking": rows,
            "skill_lines": [{"category": "Tools", "items": [r["skill"] for r in rows[:20]]}],
            "skill_priorities": deepcopy(rows[:20])}


class AdaptiveRetentionTests(unittest.TestCase):
    def test_realistic_pool_preserve_all(self):
        source = fixture(); before = deepcopy(source)
        got = select(source, mode="preserve_supported")
        self.assertEqual(len(got["skill_priorities"]), 131)
        self.assertEqual(len(supported_skill_options(source)), 131)
        self.assertEqual(sum(len(x["items"]) for x in got["skill_lines"]), 131)
        self.assertEqual(got["adaptive_fit_selection"]["not_selected_skill_keys"], [])
        self.assertEqual(source, before)
        self.assertEqual(got["deterministic_skill_ranking"], before["deterministic_skill_ranking"])

    def test_bound_kept_and_no_silent_truncation(self):
        # MAX_PRESERVE_SUPPORTED is now a compatibility constant, not a cap.
        for count in (MAX_PRESERVE_SUPPORTED, MAX_PRESERVE_SUPPORTED + 1, 500):
            with self.subTest(count=count):
                source = fixture(count)
                before = deepcopy(source)
                got = select(source, mode="preserve_supported")
                expected = {row["skill_key"] for row in source["deterministic_skill_ranking"]}
                self.assertEqual(len(got["skill_priorities"]), count)
                self.assertEqual({row["skill_key"] for row in got["skill_priorities"]}, expected)
                self.assertEqual(sum(len(line["items"]) for line in got["skill_lines"]), count)
                self.assertEqual(got["adaptive_fit_selection"]["not_selected_skill_keys"], [])
                self.assertEqual(source, before)
        with self.assertRaisesRegex(ValueError, "Too many manually"):
            normalise_adaptive_fit_settings("manual", [f"tool{i}" for i in range(101)])

    def test_focus_sparse_matches_backfill_without_promoting(self):
        source = fixture(); before = deepcopy(source)
        got = select(source, mode="jd_focused")
        rows = got["skill_priorities"]
        self.assertEqual(len(rows), 8)
        self.assertEqual([r["skill_key"] for r in rows[:2]], ["tool0", "tool1"])
        self.assertEqual(sum(bool(r["selected_project_support"]) for r in rows), 5)
        self.assertEqual(sum(bool(r["required_match"]) for r in rows), 2)
        receipt = got["adaptive_fit_selection"]
        self.assertEqual(receipt["jd_focused_minimum_target"], 8)
        self.assertEqual(receipt["jd_focused_backfill_skill_keys"], [r["skill_key"] for r in rows[2:]])
        self.assertEqual(receipt["jd_focused_matched_count"], 2)
        self.assertEqual(source, before)
        self.assertFalse(receipt["scorer_modified"])
        self.assertEqual(rows, [next(r for r in before["deterministic_skill_ranking"] if r["skill_key"] == chosen["skill_key"]) for chosen in rows])

    def test_no_matches_short_pool_and_many_matches(self):
        for n, matched, expected in [(131, 0, 8), (3, 2, 3), (131, 8, 8), (131, 15, 15), (131, 35, 20)]:
            with self.subTest(n=n, matched=matched):
                got = select(fixture(n, matched), mode="jd_focused")
                self.assertEqual(len(got["skill_priorities"]), expected)
                self.assertEqual(sum(bool(r["required_match"]) for r in got["skill_priorities"]), min(matched, expected))

    def test_legacy_balanced_manual_and_rejection(self):
        from tailoring.technology_display import skill_identity, skills_payload

        source = fixture()
        before = deepcopy(source)
        legacy = select(source, mode="legacy")
        normalized = skills_payload(source)
        self.assertEqual(legacy["skill_lines"], normalized["skill_lines"])
        self.assertEqual(legacy["deterministic_skill_ranking"], normalized["deterministic_skill_ranking"])
        self.assertEqual(legacy["skill_priorities"], normalized["skill_priorities"])
        self.assertIn("visible_skill_admission_receipt", legacy)
        self.assertEqual(source, before)
        self.assertEqual(legacy["deterministic_skill_ranking"], before["deterministic_skill_ranking"])
        self.assertEqual(legacy["skill_priorities"], before["skill_priorities"])
        source_ids = [skill_identity(item) for line in before["skill_lines"] for item in line["items"]]
        legacy_ids = [skill_identity(item) for line in legacy["skill_lines"] for item in line["items"]]
        self.assertEqual(legacy_ids, source_ids)
        self.assertEqual(len(select(source, mode="balanced")["skill_priorities"]), 30)
        self.assertEqual([r["skill_key"] for r in select(source, mode="manual", selected_keys=["tool130"])["skill_priorities"]], ["tool130"])
        with self.assertRaises(ValueError):
            select(source, mode="manual", selected_keys=["unowned"])
        broken = deepcopy(source)
        broken["deterministic_skill_ranking"].append(deepcopy(broken["deterministic_skill_ranking"][0]))
        with self.assertRaisesRegex(ValueError, "Duplicate skill identity"):
            select(broken, mode="preserve_supported")

if __name__ == "__main__":
    unittest.main()
