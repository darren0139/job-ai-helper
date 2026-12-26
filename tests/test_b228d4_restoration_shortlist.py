"""B2.28d-4 shortlist contracts and browser picker fallback."""
import copy
import unittest
from unittest.mock import MagicMock
from resume_builder.adaptive_skill_restoration import (
    restoration_skill_keys, deferred_skill_changes, normalized_skill_addition,
)
from tools.b228_browser_replay import open_application_from_sidebar


def payload(mode, bands):
    rows = [{"skill": "Skill" + str(i), "skill_key": "skill" + str(i), "category": "Tools",
             "selection_relevance_band": band, "evidence_strength": 4,
             "fit_selected_project_support": band == 1,
             "deterministic_priority_score": 100 - i, "jd_relevance": band}
            for i, band in enumerate(bands)]
    keys = [r["skill_key"] for r in rows]
    return {"deterministic_skill_ranking": rows, "adaptive_fit_selection": {
        "mode": mode, "restoration_eligible_skill_keys": keys, "initially_deferred_skill_keys": keys}}


class RestorationShortlist(unittest.TestCase):
    def test_restoration_uses_rendered_category_and_rejects_display_duplicates(self):
        before = {"skill_lines": [{"category": "Databases & Data", "items": ["SQLite"]}]}
        restored = copy.deepcopy(before)
        restored["skill_lines"].append({"category": "Backend & Database", "items": ["Postgres"]})
        normalized, addition = normalized_skill_addition(before, restored)
        self.assertEqual(addition, ("Databases & Data", "PostgreSQL"))
        self.assertEqual(normalized["skill_lines"][0]["items"], ["SQLite", "PostgreSQL"])
        duplicate = copy.deepcopy(normalized)
        duplicate["skill_lines"].append({"category": "Backend & Database", "items": ["Postgres"]})
        self.assertIsNone(normalized_skill_addition(normalized, duplicate)[1])

    def test_rich_pool_does_not_restore_project_only_padding(self):
        for mode in ("balanced", "preserve_supported", "jd_focused"):
            p = payload(mode, [3] * 13 + [1] * 6)
            original = copy.deepcopy(p)
            self.assertEqual(restoration_skill_keys(p), {"skill" + str(i) for i in range(13)})
            self.assertEqual(len(deferred_skill_changes(p)), 13)
            self.assertEqual(p, original)

    def test_sparse_pool_backfill_is_bounded_and_mode_aware(self):
        for mode in ("balanced", "preserve_supported"):
            p = payload(mode, [3, 2] + [1] * 12)
            self.assertEqual(restoration_skill_keys(p), {"skill" + str(i) for i in range(8)})
            self.assertEqual(len(deferred_skill_changes(p)), 8)
        self.assertEqual(restoration_skill_keys(payload("jd_focused", [3, 2, 1, 1])), {"skill0", "skill1"})

    def test_no_unowned_or_ineligible_backfill(self):
        p = payload("balanced", [3, 1, 1, 0, 2])
        p["deterministic_skill_ranking"][1]["fit_selected_project_support"] = False
        p["deterministic_skill_ranking"][2]["evidence_strength"] = 2
        p["adaptive_fit_selection"]["restoration_eligible_skill_keys"].remove("skill4")
        self.assertEqual(restoration_skill_keys(p), {"skill0"})
        self.assertEqual(restoration_skill_keys(payload("manual", [3, 1])), set())

    def test_visible_session_bypasses_picker(self):
        page = MagicMock()
        session = page.get_by_role.return_value.first
        session.is_visible.return_value = True
        open_application_from_sidebar(page, 22)
        page.locator.assert_not_called()
        session.click.assert_called_once_with(timeout=30000)

    def test_react_aria_open_button_and_exact_option(self):
        page = MagicMock()
        session, option, widget, picker, opener = [MagicMock() for _ in range(5)]
        page.get_by_role.side_effect = lambda role, **kwargs: MagicMock(first=session) if role == "button" else option
        page.locator.return_value.filter.return_value = widget
        widget.get_by_role.side_effect = lambda role, **kwargs: picker if role == "combobox" else opener
        session.is_visible.return_value = False
        option.is_visible.return_value = False
        opener.is_visible.return_value = True
        open_application_from_sidebar(page, 22)
        opener.click.assert_called_once_with(timeout=15000)
        picker.click.assert_not_called()
        option.click.assert_called_once_with(timeout=15000)
        session.click.assert_called_once_with(timeout=30000)


if __name__ == "__main__":
    unittest.main()
