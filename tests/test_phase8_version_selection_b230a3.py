import unittest
from tailoring.phase8_version_selection_b230a3 import (
    selection_state, record_selection, return_to_preferred,
    saved_fit_labels, receipt_is_selected,
)


class Phase8SelectionTests(unittest.TestCase):
    def test_first_open_follows_preferred(self):
        self.assertEqual(selection_state(None, ["old", "new"], "new")["selected"], "new")

    def test_new_successful_fit_switches_even_with_manual_selection(self):
        self.assertEqual(selection_state({"target":"old", "selected":"other"},
            ["old", "new", "other"], "new")["selected"], "new")

    def test_manual_history_survives_reruns_and_reordering(self):
        self.assertEqual(selection_state({"target":"new", "selected":"old"},
            ["old", "new"], "new")["selected"], "old")

    def test_failed_fit_or_unrelated_row_does_not_override(self):
        self.assertEqual(selection_state({"target":"new", "selected":"old"},
            ["unrelated", "new", "old"], "new")["selected"], "old")

    def test_deleted_selection_falls_back(self):
        self.assertEqual(selection_state({"target":"new", "selected":"old"},
            ["new"], "new")["selected"], "new")

    def test_unavailable_preferred_uses_eligible_approved(self):
        self.assertEqual(selection_state(None, ["draft", "approved"], "missing", "approved"),
                         {"target":"approved", "selected":"approved"})

    def test_no_preferred_no_false_authority(self):
        self.assertEqual(selection_state(None, ["a", "b"]), {"target":"", "selected":"a"})
        self.assertEqual(selection_state({"target":"", "selected":"a"}, ["b", "a"])["selected"], "a")

    def test_empty_eligible(self):
        self.assertEqual(selection_state(None, [], "old"), {"target":"", "selected":""})

    def test_callback_records_manual_selection_and_return(self):
        state = {"a":{"target":"new", "selected":"new"}, "w":"old", "other":{"selected":"z"}}
        record_selection(state, "a", "w", ("new", "old"))
        self.assertEqual(state["a"]["selected"], "old")
        state["w"] = "invalid"
        record_selection(state, "a", "w", ("new", "old"))
        self.assertEqual(state["a"]["selected"], "old")
        return_to_preferred(state, "a", "wrong")
        self.assertEqual(state["a"]["selected"], "old")
        return_to_preferred(state, "a", "new")
        self.assertEqual(state["a"]["selected"], "new")
        self.assertEqual(state["other"], {"selected":"z"})

    def test_saved_settings_not_live_controls(self):
        s = {"generation_settings":{"joint_optimization_effort":"extended",
             "phase9f_f_normal_lifecycle":{"fit":{"settings":{
                 "joint_optimization_effort":"thorough", "joint_screening_mode":"complete",
                 "adaptive_skills_mode":"preserve_supported"}}}}}
        self.assertEqual(saved_fit_labels(s), ("Thorough", "Complete pool", "Preserve all supported"))
        s["generation_settings"]["phase9f_f_normal_lifecycle"]["fit"]["settings"].pop("joint_screening_mode")
        self.assertEqual(saved_fit_labels(s)[1], "Saved shortlist")

    def test_legacy_unknown_settings(self):
        self.assertEqual(saved_fit_labels({}), ("Not recorded",)*3)
        self.assertEqual(saved_fit_labels({"generation_settings": "bad"}), ("Not recorded",)*3)

    def test_receipt_identity_is_exact_not_prefix(self):
        self.assertTrue(receipt_is_selected({"generation_id":"ff295ec1a"}, "ff295ec1a"))
        self.assertFalse(receipt_is_selected({"generation_id":"ff295ec1b"}, "ff295ec1a"))
        self.assertFalse(receipt_is_selected({}, "ff295ec1a"))
        self.assertFalse(receipt_is_selected(None, "ff295ec1a"))


class Phase8WidgetContractTests(unittest.TestCase):
    """Execute the actual inserted selector block without a Streamlit server."""
    def setUp(self):
        import pathlib, textwrap
        source = (pathlib.Path(__file__).resolve().parents[1] / "tailoring" /
                  "phase8_verification_ui.py").read_text(encoding="utf-8")
        start = source.index('    preferred_id = str(preferred_generation_id or "").strip()')
        end = source.index('    status_col, pages_col, cost_col = st.columns(3)', start)
        block = source[start:end]
        self.code = compile(textwrap.dedent(block), "phase8_selector", "exec")
        self.rows = [{"generation_id":"old123456789"},{"generation_id":"new123456789"}]
        class FakeStreamlit:
            def __init__(self):
                self.session_state = {"phase8_generation_162":"old123456789"}
                self.messages = []
                self.callbacks = {}
            def caption(self, text): self.messages.append(text)
            def info(self, text): self.messages.append(text)
            def warning(self, text): self.messages.append(text)
            def selectbox(self, label, *, options, format_func, key, on_change, args):
                assert self.session_state[key] in options
                self.callbacks[key] = (on_change,args)
                self.labels = [format_func(v) for v in options]
                return self.session_state[key]
            def button(self, label, *, width, key, on_click, args):
                self.callbacks[key] = (on_click,args)
                return False
        self.st = FakeStreamlit()

    def render(self, preferred="new123456789"):
        env = dict(globals(), st=self.st, application_id=162, eligible=self.rows,
                   preferred_generation_id=preferred, approved_id="", _label=lambda s:s["generation_id"],
                   phase8_verification_is_current=lambda r,s: r.get("fresh") is True)
        self.st.messages.clear()
        exec(self.code, env)
        return env

    def test_existing_stale_widget_is_reset_on_first_render(self):
        self.assertEqual(self.render()["selected_id"], "new123456789")
        self.assertTrue(any("Inspecting new12345" in x for x in self.st.messages))

    def test_manual_switch_and_return_button(self):
        self.render()
        widget = "phase8_generation_162"
        self.st.session_state[widget] = "old123456789"
        fn,args = self.st.callbacks[widget]; fn(*args)
        self.assertEqual(self.render()["selected_id"], "old123456789")
        self.assertTrue(any("alternate saved version" in x for x in self.st.messages))
        fn,args = self.st.callbacks["phase8_return_preferred_b230a3_162"]; fn(*args)
        self.assertEqual(self.render()["selected_id"], "new123456789")

    def test_new_active_generation_overrides_inspection(self):
        self.render()
        self.rows.append({"generation_id":"next12345678"})
        self.assertEqual(self.render("next12345678")["selected_id"], "next12345678")

    def test_exact_receipt_guard_runs_before_freshness(self):
        guard = self.render()["_selected_receipt_current"]
        self.assertTrue(guard({"generation_id":"new123456789", "fresh":True}))
        self.assertFalse(guard({"generation_id":"old123456789", "fresh":True}))
        self.assertFalse(guard({"generation_id":"new123456789", "fresh":False}))
        self.assertFalse(guard(None))

if __name__ == "__main__":
    unittest.main()
