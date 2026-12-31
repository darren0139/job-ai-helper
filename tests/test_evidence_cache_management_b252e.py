from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
import json
import sqlite3
import unittest
from unittest.mock import patch

from tailoring import evidence_cache_lifecycle as lifecycle
from tailoring.document_grounded_analysis import text_fingerprint
from tailoring.evidence_cache_management import CacheManagement, Selection
from tailoring.evidence_cache_management_ui import diagnostics
from tailoring.evidence_intelligence_cache import (
    EvidenceIntelligenceCache, EvidenceRelationshipCache, RequirementScreeningCache,
    project_recognition_policy, workspace_profile_identity,
)
from tailoring.optimizer_candidate_keyword_cache import CandidateKeywordCache
from tailoring.ui_timing import timed_ui_call
from tests.test_b247a_cross_profile_benchmark import isolated_test_directory


RESULT = {"present": [], "missing": [{"keyword": "Example"}]}
JD = "Build and maintain an ingestion pipeline."


def run_with_cache_panel(app, *, opened=True):
    """Supply the state that the browser sends for a stateful expander."""
    from tailoring.evidence_cache_management_ui import PAGE

    panel = next(item for item in app.expander if item.label == PAGE)
    state = app._tree.get_widget_states()
    state.widgets.add(id=panel.proto.id, bool_value=opened)
    return app._run(state, timeout=45)


class ManagementTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(isolated_test_directory()))
        self.path = self.root / "cache.sqlite"
        self.db = self.root / "applications.sqlite"
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute("CREATE TABLE applications(id INTEGER PRIMARY KEY, report_json TEXT, job_title TEXT, company TEXT)")
            con.executemany("INSERT INTO applications VALUES (?,?,?,?)",
                            [(1, json.dumps({"raw_jd_text": JD}), "Engineer", "Example"),
                             (2, json.dumps({"raw_jd_text": JD}), "Analyst", "Example")])
        self.profile = workspace_profile_identity(self.db)
        self.manager = CacheManagement(self.profile, self.path)

    def store(self, cls, profile=None):
        return cls(path=self.path, profile=profile or self.profile, policy=self.manager.policies()[cls.table])

    def test_filters_pagination_details_exact_and_bulk_delete(self):
        screening = self.store(RequirementScreeningCache)
        sha = text_fingerprint(JD)
        for i in range(4):
            screening.evaluate("req", f"source-{i}", "Example", True, "scorer", True,
                               lambda: (False, None), jd_sha256=sha, label="Example Project")
        self.store(RequirementScreeningCache, "other").evaluate(
            "req", "source-x", "Example", True, "scorer", True, lambda: (False, None), jd_sha256=sha)
        rows, more = self.manager.entries(self.profile, search="project", exact={"jd_sha256": sha}, limit=2)
        self.assertEqual(len(rows), 2)
        self.assertTrue(more)
        self.assertEqual(self.manager.result(self.profile, rows[0]["layer"], rows[0]["key"]), [False, None])
        next_rows, more = self.manager.entries(self.profile, exact={"jd_sha256": sha}, offset=2, limit=2)
        self.assertFalse(more)
        self.assertFalse({row["key"] for row in rows} & {row["key"] for row in next_rows})
        self.assertEqual(self.manager.entries(self.profile, exact={"jd_sha256": sha[:10]})[0], [])
        for keys in ((rows[0]["key"],), tuple(row["key"] for row in next_rows)):
            selection = Selection(self.profile, "keys", keys, screening.table)
            self.assertEqual(sum(self.manager.delete(selection, self.manager.preview(selection)).values()), len(keys))
        self.assertEqual(len(self.manager.entries(self.profile)[0]), 1)
        self.assertEqual(len(self.manager.entries("other")[0]), 1)

    def test_application_jd_clear_is_shared_and_leaves_relationships_and_library(self):
        db_before = self.db.read_bytes()
        first = self.manager.application_jd(self.db, 1)
        self.assertEqual(self.manager.application_jd(self.db, 2), first)
        recognition = self.store(EvidenceIntelligenceCache)
        recognition.recognize_project({"title": "Project"}, lambda _: {
            "title": "Project", "evidence_library_evidence": {"bullets": ["Implemented ingestion."]}},
            kind="library", source_identity=["manual", 17])
        relationship = self.store(EvidenceRelationshipCache)
        relationship.compare({"text": "Implemented ingestion.", "source_bullet_ids": ["one"]},
                             {"text": "Implemented ingestion.", "source_bullet_ids": ["two"]}, project={"title": "Project"})
        keyword = self.store(CandidateKeywordCache)
        keyword.match(lambda **_: RESULT, {}, base_sha="base", docx_sha="docx", jd_text=JD)
        keyword.match(lambda **_: RESULT, {}, base_sha="base", docx_sha="docx", jd_text="Other JD")
        screening = self.store(RequirementScreeningCache)
        screening.evaluate("req", "source", "Example", True, "scorer", True, lambda: (False, None), jd_sha256=first)
        screening.evaluate("req", "source", "Example", True, "scorer", True, lambda: (False, None))
        selection = Selection(self.profile, "jd", first)
        self.assertEqual(sum(self.manager.delete(selection, self.manager.preview(selection)).values()), 2)
        entries, _ = self.manager.entries(self.profile)
        self.assertEqual({row["layer"] for row in entries}, {recognition.table, relationship.table, keyword.table, screening.table})
        self.assertEqual(len(entries), 4)
        record = Selection(self.profile, "record", "17")
        self.assertEqual(sum(self.manager.delete(record, self.manager.preview(record)).values()), 1)
        self.assertEqual(self.db.read_bytes(), db_before)

    def test_selective_clear_fences_active_writer_and_stale_confirmation(self):
        cache = self.store(CandidateKeywordCache)
        def write(key):
            return cache.match(lambda **_: RESULT, {}, base_sha="base", docx_sha=key, jd_text=JD)
        write("saved")
        selection = Selection(self.profile, "jd", text_fingerprint(JD))
        stale = self.manager.preview(selection)
        write("another")
        with self.assertRaisesRegex(ValueError, "Preview"):
            self.manager.delete(selection, stale)
        with cache.execution():
            self.assertEqual(write("pending"), RESULT)
            self.assertEqual(sum(self.manager.delete(selection, self.manager.preview(selection)).values()), 2)
        self.assertEqual(cache.stats["maintenance_fenced_rows"], 1)
        self.assertEqual(self.manager.entries(self.profile)[0], [])

    def test_local_configuration_controls_reuse_and_refresh_recomputes_current_record(self):
        recognition = self.store(EvidenceIntelligenceCache)
        old = {"title": "Project", "category": "project", "id": 17, "source_type": "manual",
               "description": "Implemented an old queue."}
        new = {**old, "description": "Implemented a new queue."}
        from tailoring.project_section_tailor import build_project_candidate_pool
        build_project_candidate_pool(resume_profile={}, evidence_items=[old], evidence_cache=recognition)
        row = self.manager.entries(self.profile)[0][0]
        self.assertEqual(row["record_id"], "17")
        selected = Selection(self.profile, "keys", (row["key"],), recognition.table)
        with patch.object(EvidenceIntelligenceCache, "for_workspace", return_value=recognition), patch(
            "database.user_profile_manager.get_all_evidence_items_for_snapshot", return_value=[new]
        ) as reader:
            self.manager.refresh_recognition(self.db, (17,), selected, self.manager.preview(selected))
        reader.assert_called_once_with(read_only=True, db_path=self.db.resolve(), item_ids=(17,))
        current = self.manager.entries(self.profile)[0][0]
        self.assertNotEqual(row["key"], current["key"])
        self.assertIn("Implemented a new queue.", str(self.manager.result(self.profile, current["layer"], current["key"])))
        lifecycle.save_settings(self.path, {"enabled": {recognition.table: False, RequirementScreeningCache.table: True}})
        disabled = self.store(EvidenceIntelligenceCache)
        self.assertEqual(build_project_candidate_pool(resume_profile={}, evidence_items=[new], evidence_cache=disabled),
                         build_project_candidate_pool(resume_profile={}, evidence_items=[new]))
        self.assertEqual((disabled.stats["hits"], disabled.stats["bypassed"]), (0, 1))
        with patch.dict("os.environ", {"JOB_AI_HELPER_REQUIREMENT_SCREENING_CACHE": "0"}):
            self.assertIsNone(disabled.requirement_screening())
        with self.assertRaises(ValueError):
            lifecycle.save_settings(self.path, {"enabled": {recognition.table: "off"}})

    def test_empty_unavailable_page_and_real_diagnostics(self):
        from streamlit.testing.v1 import AppTest
        script = "from tailoring.evidence_cache_management_ui import render_cache_management\nrender_cache_management(__import__('streamlit'), 'unused')"
        ui = self.root / "ui.py"
        ui.write_text(script, encoding="utf-8")
        with patch.object(CacheManagement, "for_workspace", return_value=self.manager):
            app = AppTest.from_file(str(ui)).run(timeout=45)
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[0].label, "Evidence cache payload")
        self.path.write_bytes(b"broken SQLite")
        with patch.object(CacheManagement, "for_workspace", return_value=self.manager):
            app = AppTest.from_file(str(ui)).run(timeout=45)
        self.assertFalse(app.exception)
        self.assertIn("unavailable", app.warning[0].value)
        receipt = diagnostics({"b228_live_joint": {"evidence_cache_mode": "bypassed_for_execution",
                               "evidence_intelligence_cache": {"requirement_screening": {"hits": 0, "misses": 5}}},
                               "b230_native_render_cache": {"hits": 2}})
        self.assertEqual(receipt["layers"]["Requirement screening"]["hits"], 0)
        self.assertNotIn("Candidate keyword evaluation", receipt["layers"])
        self.assertEqual(receipt["mode"], "bypassed_for_execution")
        self.assertEqual(receipt["native"], {"hits": 2})

    def test_section_navigation_across_reruns_and_application_switches(self):
        from streamlit.elements.lib import policies
        from streamlit.testing.v1 import AppTest

        ui = self.root / "section_navigation.py"
        ui.write_text(
            "import streamlit as st\n"
            "from tailoring.evidence_cache_management_ui import render_cache_management\n"
            f"render_cache_management(st, {str(self.db)!r})\n",
            encoding="utf-8",
        )
        app = AppTest.from_file(str(ui))
        section_key = "cache_management_section"
        with (patch.object(CacheManagement, "for_workspace", return_value=self.manager),
              patch.object(policies, "_shown_default_value_warning", False),
              self.assertNoLogs("streamlit.elements.lib.policies", level="WARNING")):
            app.run(timeout=45)
            self.assertEqual(app.segmented_control(key=section_key).value, "Overview")
            for _ in range(2):
                inspect = next(button for button in app.button if button.label == "Inspect cached entries")
                inspect.click().run(timeout=45)
                self.assertEqual(app.segmented_control(key=section_key).value, "Cache Entries")
                for application in (1, 2):
                    app.selectbox(key="cache_management_application").set_value(application).run(timeout=45)
                    app.run(timeout=45)
                    self.assertEqual(app.selectbox(key="cache_management_application").value, application)
                    self.assertEqual(app.segmented_control(key=section_key).value, "Cache Entries")
                    self.assertFalse(app.exception)
                app.segmented_control(key=section_key).set_value("Overview").run(timeout=45)
                self.assertFalse(app.exception)

    def test_ui_timing_is_opt_in_and_omits_function_arguments(self):
        for enabled in ("0", "1"):
            output = StringIO()
            with patch.dict("os.environ", {"JOB_AI_HELPER_UI_TIMING": enabled}), redirect_stdout(output):
                self.assertEqual(timed_ui_call("application_record_read", str, "private"), "private")
            if enabled == "1":
                self.assertIn("stage=application_record_read started", output.getvalue())
                self.assertIn("stage=application_record_read ended elapsed_ms=", output.getvalue())
                self.assertNotIn("private", output.getvalue())
            else:
                self.assertEqual(output.getvalue(), "")

    def test_capacity_preview_and_ui_jd_confirmation(self):
        from streamlit.testing.v1 import AppTest

        cache = self.store(CandidateKeywordCache)
        for document in ("one", "two"):
            cache.match(lambda **_: RESULT, {}, base_sha="base", docx_sha=document, jd_text=JD)
        lifecycle.save_settings(self.path, {"layers": {cache.table: {"entries": 1}}})
        preview = self.manager.capacity()
        self.assertEqual(preview[3][cache.table], 1)
        self.assertEqual(len(self.manager.entries(self.profile)[0]), 2)
        self.assertEqual(self.manager.capacity(preview=preview), preview)
        self.assertEqual(len(self.manager.entries(self.profile)[0]), 1)

        script = ("import streamlit as st\n"
                  "from tailoring.evidence_cache_management_ui import render_cache_management\n"
                  f"render_cache_management(st, {str(self.db)!r})")
        ui = self.root / "confirmation.py"
        ui.write_text(script, encoding="utf-8")
        app = AppTest.from_file(str(ui))
        app.session_state["cache_management_section"] = "Cache Entries"
        app.session_state["cache_management_application"] = 1
        with patch.object(CacheManagement, "for_workspace", return_value=self.manager):
            app.run(timeout=45)
            self.assertFalse(app.exception)
            app.button(key="cache_entries_jd_preview").click().run(timeout=45)
            self.assertFalse(app.exception)
            self.assertEqual(len(self.manager.entries(self.profile)[0]), 1)
            app.button(key="cache_entries_jd_apply").click().run(timeout=45)
        self.assertFalse(app.exception)
        self.assertEqual(self.manager.entries(self.profile)[0], [])

    def test_application_summary_renders_partial_counters_without_arrow_repair(self):
        from streamlit.testing.v1 import AppTest
        from tailoring.evidence_cache_management_ui import PAGE

        fit = {"generation_id": "synthetic", "b228_live_joint": {
            "evidence_cache_mode": "bypassed_for_execution",
            "evidence_intelligence_cache": {
                "requirement_screening": {"hits": 0, "misses": 5, "computations": 5, "stores": 5},
                "relationships": {"hits": 0, "misses": 0, "computations": 0, "stores": 0},
            },
        }}
        ui = self.root / "application_summary.py"
        ui.write_text(
            "import streamlit as st\n"
            "from tailoring.evidence_cache_management_ui import render_application_cache\n"
            f"render_application_cache(st, 1, {fit!r}, {str(self.db)!r})\n",
            encoding="utf-8",
        )
        with (patch.object(CacheManagement, "for_workspace", return_value=self.manager) as workspace,
              self.assertNoLogs("streamlit.dataframe_util", level="INFO")):
            app = AppTest.from_file(str(ui)).run(timeout=45)
            self.assertFalse(app.exception)
            summary = next(item for item in app.expander if item.label == PAGE)
            self.assertTrue(summary.proto.expanded)
            workspace.assert_not_called()
            self.assertTrue(app.dataframe)
            run_with_cache_panel(app)
            self.assertFalse(app.exception)
            workspace.assert_not_called()
            rows = app.dataframe[0].value.set_index("Layer")
            self.assertEqual(rows.loc["Requirement screening", "Persistent hits"], "0")
            self.assertEqual(rows.loc["Requirement screening", "Misses"], "5")
            self.assertEqual(rows.loc["Requirement screening", "Successful stores"], "5")
            self.assertEqual(rows.loc["Requirement screening", "Computations"], "5")
            self.assertEqual(rows.loc["Achievement relationships", "Recorded use"], "Not invoked")
            self.assertEqual(rows.loc["Candidate keyword evaluation", "Misses"], "Unavailable")
            self.assertFalse(app.get("download_button"))
            app.button(key="app_cache_1_synthetic_prepare").click()
            run_with_cache_panel(app)
            self.assertTrue(app.get("download_button"))
            export = json.loads(app.session_state["app_cache_1_synthetic_cache_diagnostic_export"])
            self.assertEqual((export["application_id"], export["generation_id"]), (1, "synthetic"))
            workspace.assert_not_called()

    def test_application_panel_capacity_changes_persist_without_inventory_or_policy_reset(self):
        from streamlit.testing.v1 import AppTest
        lifecycle.save_settings(self.path, {"persistent_enabled": False})
        script = ("import streamlit as st\n"
                  "from tailoring.evidence_cache_management_ui import render_application_cache\n"
                  f"render_application_cache(st, 1, {{'generation_id': 'current'}}, {str(self.db)!r})\n")
        with (patch.object(CacheManagement, "cache_path_for_workspace", return_value=self.path),
              patch.object(CacheManagement, "for_workspace", return_value=self.manager) as manager):
            app = AppTest.from_string(script).run(timeout=45)
            self.assertFalse(app.exception)
            self.assertIn("Cache Capacity Settings", [item.value for item in app.subheader])
            values = {"Evidence relevance entries": 640, "Maximum individual evidence input (bytes)": 786432,
                      "Technology registry labels": 5120}
            for label, value in values.items():
                next(item for item in app.number_input if item.label == label).set_value(value)
            next(item for item in app.button if item.label == "Save capacity settings").click()
            run_with_cache_panel(app)
            self.assertFalse(app.exception)
            self.assertTrue(any("saved" in notice.value for notice in app.success))
            expected = dict(zip(("entries", "payload_bytes", "registry_labels"), values.values()))
            self.assertEqual(lifecycle.load_settings(self.path)["optimization_capacity"], expected)
            app = AppTest.from_string(script).run(timeout=45)
            self.assertEqual({item.label: item.value for item in app.number_input}, values)
            next(item for item in app.button if item.label == "Restore capacity defaults").click()
            run_with_cache_panel(app)
            self.assertFalse(app.exception)
            self.assertEqual(lifecycle.load_settings(self.path)["optimization_capacity"], lifecycle.default_settings()["optimization_capacity"])
            self.assertFalse(lifecycle.load_settings(self.path)["persistent_enabled"])
            manager.assert_not_called()
            self.assertFalse(self.path.exists())

    def test_effective_configuration_discloses_environment_precedence(self):
        from tailoring.evidence_cache_management_ui import _effective_configuration

        layer = RequirementScreeningCache.table
        settings = lifecycle.default_settings()
        settings["enabled"][layer] = False
        override = lifecycle.OPT_IN_FLAGS[layer]
        with patch.dict("os.environ", {"JOB_AI_HELPER_OFFLINE_REPLAY": "0", "JOB_AI_HELPER_EVIDENCE_CACHE": "on",
                                       override: "1"}):
            self.assertEqual(_effective_configuration(settings, layer), ("Enabled", f"Environment · {override}"))
            self.assertFalse(settings["enabled"][layer])
        with patch.dict("os.environ", {"JOB_AI_HELPER_OFFLINE_REPLAY": "1"}):
            self.assertEqual(_effective_configuration(settings, layer),
                             ("Disabled", "Workspace override · JOB_AI_HELPER_OFFLINE_REPLAY"))

    def test_global_cache_toggle_and_recommended_defaults_via_settings(self):
        from streamlit.testing.v1 import AppTest

        script = ("import streamlit as st\n"
                  "from tailoring.evidence_cache_management import CacheManagement\n"
                  "from tailoring.evidence_cache_management_ui import _settings\n"
                  f"_settings(st, CacheManagement({self.profile!r}, {str(self.path)!r}))\n")
        app = AppTest.from_string(script).run(timeout=45)
        self.assertFalse(app.exception)
        app.toggle(key="persistent_cache_enabled_0").set_value(False)
        next(button for button in app.button if button.label == "Save settings").click().run(timeout=45)
        self.assertFalse(app.exception)
        self.assertFalse(lifecycle.load_settings(self.path)["persistent_enabled"])
        next(button for button in app.button if button.label == "Restore recommended defaults").click().run(timeout=45)
        self.assertFalse(app.exception)
        self.assertEqual(lifecycle.load_settings(self.path), lifecycle.default_settings())
        self.assertFalse(self.path.exists())

    def test_inline_inspection_uses_shared_store_and_resets_maintenance_on_switch(self):
        from streamlit.testing.v1 import AppTest

        cache = self.store(CandidateKeywordCache)
        cache.match(lambda **_: RESULT, {}, base_sha="base", docx_sha="fitted", jd_text=JD)
        relationship = self.store(EvidenceRelationshipCache)
        relationship.compare({"text": "Implemented ingestion.", "source_bullet_ids": ["one"]},
                             {"text": "Implemented ingestion.", "source_bullet_ids": ["two"]},
                             project={"title": "Project"})
        self.store(RequirementScreeningCache, "other").evaluate(
            "req", "source", "Example", True, "scorer", True, lambda: (False, None),
            jd_sha256=text_fingerprint(JD))
        script = ("import streamlit as st\n"
                  "from tailoring.evidence_cache_management_ui import render_application_cache, reset_application_cache_state\n"
                  "page = st.radio('Page', ['Application', 'Tracker', 'Cache'], key='page')\n"
                  "application = st.radio('Application', [1, 2], key='application')\n"
                  "if page == 'Application':\n"
                  f"    render_application_cache(st, application, {{'generation_id': 'test', "
                  f"'b230_native_render_cache': {{'hits': 0}}}}, {str(self.db)!r})\n"
                  "else:\n"
                  "    reset_application_cache_state(st)\n")
        ui = self.root / "inline.py"
        ui.write_text(script, encoding="utf-8")
        app = AppTest.from_file(str(ui))
        with patch.object(CacheManagement, "for_workspace", return_value=self.manager) as workspace:
            app.run(timeout=45)
            run_with_cache_panel(app)
            self.assertIn("No recorded Evidence Intelligence statistics", app.info[0].value)
            self.assertFalse(app.dataframe)
            self.assertTrue(any("PDF hits: 0" in caption.value for caption in app.caption))
            workspace.assert_not_called()
            app.checkbox(key="app_cache_1_test_inspect").check()
            run_with_cache_panel(app)
            self.assertFalse(app.exception)
            self.assertEqual(app.dataframe[0].value.iloc[0]["Scope"], "JD-dependent")
            app.selectbox(key="app_cache_1_test_layer").set_value(cache.table)
            run_with_cache_panel(app)
            scope = next(item for item in app.button_group if item.key == "app_cache_1_test_scope")
            scope.set_value("Shared profile evidence")
            run_with_cache_panel(app)
            self.assertFalse(app.exception)
            self.assertEqual(app.selectbox(key="app_cache_1_test_layer").value, None)
            self.assertEqual(list(app.dataframe[0].value["Layer"]), ["Achievement relationships"])
            self.assertTrue(any("1 matching entries" in caption.value for caption in app.caption))
            self.assertEqual(len(self.manager.entries(self.profile, layer=relationship.table)[0]), 1)
            self.assertFalse(any("Clear this exact JD" in button.label for button in app.button))
            next(item for item in app.button_group if item.key == "app_cache_1_test_scope").set_value("Exact saved JD")
            run_with_cache_panel(app)
            self.assertEqual(list(app.dataframe[0].value["Layer"]), ["Candidate keyword evaluation"])
            app.text_input(key="app_cache_1_test_jd_search").set_value("no match")
            run_with_cache_panel(app)
            self.assertTrue(any("match these filters" in item.value for item in app.info))
            self.assertEqual([metric.value for metric in app.metric
                              if metric.label == "Exact saved JD entries"], ["1"])
            app.radio(key="page").set_value("Tracker").run(timeout=45)
            workspace.reset_mock()
            app.radio(key="page").set_value("Application").run(timeout=45)
            workspace.assert_called_once()
            self.assertTrue(app.checkbox(key="app_cache_1_test_inspect").value)
            self.assertEqual(app.text_input(key="app_cache_1_test_jd_search").value, "no match")
            app.button(key="app_cache_1_test_clear_filters").click()
            run_with_cache_panel(app)
            app.button(key="app_cache_1_test_jd_preview").click()
            run_with_cache_panel(app)
            self.assertFalse(app.exception)
            self.assertTrue(app.button(key="app_cache_1_test_jd_apply"))
            self.assertTrue(any("Analyst — Example — App 2" in caption.value for caption in app.caption))
            selector = app.selectbox(key="app_cache_1_test_entry")
            chosen = self.manager.entries(self.profile, exact={"jd_sha256": text_fingerprint(JD)})[0][0]
            selector.set_value((chosen["layer"], chosen["key"]))
            run_with_cache_panel(app)
            app.radio(key="page").set_value("Cache").run(timeout=45)
            app.radio(key="page").set_value("Application").run(timeout=45)
            self.assertFalse(app.exception)
            self.assertEqual(app.selectbox(key="app_cache_1_test_entry").value, (chosen["layer"], chosen["key"]))
            self.assertNotIn("app_cache_1_test_jd_pending", app.session_state)
            app.radio(key="page").set_value("Tracker").run(timeout=45)
            selection = Selection(self.profile, "keys", (chosen["key"],), chosen["layer"], jd_sha256=text_fingerprint(JD))
            self.manager.delete(selection, self.manager.preview(selection))
            app.radio(key="page").set_value("Application").run(timeout=45)
            self.assertFalse(app.exception)
            self.assertFalse(any(box.key == "app_cache_1_test_entry" for box in app.selectbox))
            app.radio(key="application").set_value(2).run(timeout=45)
            self.assertFalse(app.exception)
            self.assertFalse(any(button.label == "Confirm maintenance" for button in app.button))
            self.assertNotIn("app_cache_1_test_jd_pending", app.session_state)
            self.assertEqual(len(self.manager.entries(self.profile)[0]), 1)

    def test_browser_uses_stable_entry_ids_and_native_table_selection(self):
        from streamlit.testing.v1 import AppTest

        store = self.store(EvidenceIntelligenceCache)
        for kind, field in (("base", "resume_evidence"), ("library", "evidence_library_evidence")):
            store.recognize_project({"title": "Same Project"},
                                    lambda _, field=field: {"title": "Same Project", field: {"bullets": ["Example"]}},
                                    kind=kind, source_identity=["source", 17])
        rows = self.manager.entries(self.profile)[0]
        both = [(row["layer"], row["key"]) for row in rows]
        script = (f"import streamlit as st\nfrom pathlib import Path\n"
                  "from tailoring.evidence_cache_management import CacheManagement\n"
                  "from tailoring.evidence_cache_management_ui import _entry_controls\n"
                  f"_entry_controls(st, CacheManagement({self.profile!r}, Path({str(self.path)!r})), {str(self.db)!r})\n")
        app = AppTest.from_string(script).run(timeout=45)
        self.assertFalse(app.exception)
        self.assertEqual(set(app.dataframe[0].value["Source"]), {"Base résumé", "Evidence Library"})
        self.assertIn("Project evidence recognition (2)", app.selectbox(key="cache_entries_layer").options)
        self.assertFalse(any(button.label == "Next" for button in app.button))
        app.selectbox(key="cache_entries_entry").set_value(both[0]).run(timeout=45)
        self.assertTrue(app.json)
        self.assertEqual(json.loads(app.dataframe[0].proto.selection_state)["selection"]["rows"], [0])
        state = app._tree.get_widget_states()
        state.widgets.add(id=app.dataframe[0].proto.id, string_value=json.dumps({"selection": {"rows": [1]}}))
        app._run(state, timeout=45)
        self.assertEqual(app.selectbox(key="cache_entries_entry").value, both[1])
        app.selectbox(key="cache_entries_jd_source_kind").set_value("base").run(timeout=45)
        self.assertEqual(list(app.dataframe[0].value["Source"]), ["Base résumé"])
        app.selectbox(key="cache_entries_jd_advanced").set_value("key").run(timeout=45)
        app.text_input(key="cache_entries_jd_key_value").set_value("does-not-exist").run(timeout=45)
        self.assertTrue(any("match these filters" in item.value for item in app.info))
        app.button(key="cache_entries_clear_filters").click().run(timeout=45)
        self.assertFalse(app.exception)
        self.assertFalse(any("match these filters" in item.value for item in app.info))
        self.assertEqual(len(app.dataframe[0].value), 2)

    def test_browse_first_empty_exact_jd_and_populated_shared_recognition(self):
        from streamlit.testing.v1 import AppTest

        self.store(EvidenceIntelligenceCache).recognize_project(
            {"title": "Example Project"}, lambda _: {
                "title": "Example Project", "evidence_library_evidence": {"bullets": ["Implemented ingestion."]}},
            kind="library", source_identity=["manual", 17],
        )
        script = (
            "import streamlit as st\n"
            "from tailoring.evidence_cache_management_ui import render_application_cache\n"
            f"render_application_cache(st, 1, {{'generation_id': 'test'}}, {str(self.db)!r})\n"
        )
        with patch.object(CacheManagement, "for_workspace", return_value=self.manager):
            ui = AppTest.from_string(script).run(timeout=45)
            run_with_cache_panel(ui)
            ui.checkbox(key="app_cache_1_test_inspect").check()
            run_with_cache_panel(ui)
            self.assertFalse(ui.exception)
            for label, expected in (("Exact saved JD entries", "0"),
                                    ("Shared profile entries", "1")):
                self.assertEqual([metric.value for metric in ui.metric
                                  if metric.label == label], [expected])
            self.assertFalse(ui.text_input)
            self.assertFalse(any(button.label == "Next" for button in ui.button))
            ui.button(key="app_cache_1_test_browse_shared").click()
            run_with_cache_panel(ui)
            self.assertFalse(ui.exception)
            self.assertEqual(list(ui.dataframe[0].value["Layer"]), ["Project evidence recognition"])

    def test_availability_counts_other_profiles_and_missing_jd_metadata(self):
        self.store(RequirementScreeningCache, "other").evaluate(
            "req", "source", "Example", True, "scorer", True, lambda: (False, None),
            jd_sha256=text_fingerprint(JD))
        screening = self.store(RequirementScreeningCache)
        screening.evaluate("req", "source", "Example", True, "scorer", True, lambda: (False, None))
        db_before = self.db.read_bytes()
        result = self.manager.availability(text_fingerprint(JD), diagnostic=True)
        self.assertEqual(result["layers"][screening.table], dict(jd=0, unassociated=1, policy_match=1,
                                                                  total=2, profile=1))
        self.assertEqual(db_before, self.db.read_bytes())
        self.assertEqual(CacheManagement(self.profile, self.root / "missing.sqlite").availability()["storage"], "missing")

    def test_contextual_cache_fragment_does_not_rerun_application_script(self):
        from streamlit.testing.v1 import AppTest
        from tests.streamlit_interactions import fragment_interactions

        script = (
            "import streamlit as st\n"
            "from tailoring.evidence_cache_management_ui import render_application_cache\n"
            "st.session_state['app_runs'] = st.session_state.get('app_runs', 0) + 1\n"
            f"render_application_cache(st, 1, {{'generation_id': 'test'}}, {str(self.db)!r})\n"
        )
        with (fragment_interactions() as run_fragment,
              patch.object(CacheManagement, "for_workspace", return_value=self.manager)):
            app = AppTest.from_string(script).run(timeout=45)
            run_with_cache_panel(app)
            self.assertEqual(app.session_state["app_runs"], 2)
            app.checkbox(key="app_cache_1_test_inspect").check()
            run_fragment(app)
            self.assertTrue(any(metric.label == "Exact saved JD entries" for metric in app.metric))
            scope = next(item for item in app.button_group if item.key == "app_cache_1_test_scope")
            scope.set_value("Shared profile evidence")
            run_fragment(app)
            self.assertTrue(any("shared profile evidence" in item.value for item in app.caption))
            panel = next(item for item in app.expander if item.label == "Cache & Evidence Intelligence")
            run_fragment(app, block=panel, widget=app.checkbox(key="app_cache_1_test_inspect"))
            self.assertFalse(app.metric)
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state["app_runs"], 2)

    def test_closed_project_details_skip_evidence_reconstruction(self):
        from streamlit.testing.v1 import AppTest
        from tailoring import phase9f_project_bullet_sources_v2_3 as sources

        ui = self.root / "project_details.py"
        ui.write_text(
            "import streamlit as st\n"
            "from pathlib import Path\n"
            "from tailoring.phase9f_final_evidence_comparison_v2_4 import render_final_evidence_audit\n"
            "render_final_evidence_audit(st, application_id=1, projects={}, fit={}, execution={}, "
            "decision={}, generation_id='test', repo_root=Path.cwd())\n",
            encoding="utf-8",
        )
        with patch.object(sources, "_bound_candidate_sources", wraps=sources._bound_candidate_sources) as bound:
            app = AppTest.from_file(str(ui)).run(timeout=45)
            self.assertFalse(app.exception)
            app.run(timeout=45)
            bound.assert_not_called()
            panel = app.expander[0]
            state = app._tree.get_widget_states()
            state.widgets.add(id=panel.proto.id, bool_value=True)
            app._run(state, timeout=45)
            self.assertFalse(app.exception)
            bound.assert_called_once()

    def test_view_tabs_restore_per_application_and_fall_back_when_unavailable(self):
        from streamlit.testing.v1 import AppTest
        from tests.streamlit_interactions import select_stateful_tab

        app = AppTest.from_string(
            "import streamlit as st\n"
            "from tailoring.phase9f_navigation_state import view_tabs\n"
            "app = st.radio('Application', [1, 2])\n"
            "show = st.checkbox('Show results', value=True)\n"
            "has_base = st.checkbox('Base available', value=True)\n"
            "if show:\n"
            "    labels = ['Final', 'Base'] if has_base else ['Final']\n"
            "    tabs = view_tabs(st, app, labels, key=f'preview_{app}', preference='preview')\n"
            "    for label, tab in zip(labels, tabs):\n"
            "        if tab.open:\n"
            "            st.caption(label)\n"
        ).run(timeout=45)
        self.assertFalse(app.exception)
        self.assertEqual([item.value for item in app.caption], ["Final"])
        select_stateful_tab(app, "Base")
        self.assertEqual([item.value for item in app.caption], ["Base"])
        app.radio[0].set_value(2).run(timeout=45)
        self.assertEqual([item.value for item in app.caption], ["Final"])
        app.radio[0].set_value(1).run(timeout=45)
        self.assertEqual([item.value for item in app.caption], ["Base"])
        app.checkbox[0].uncheck().run(timeout=45)
        self.assertFalse(app.caption)
        app.checkbox[0].check().run(timeout=45)
        self.assertEqual([item.value for item in app.caption], ["Base"])
        app.checkbox[1].uncheck().run(timeout=45)
        self.assertFalse(app.exception)
        self.assertEqual([item.value for item in app.caption], ["Final"])

    def test_mixed_evidence_preview_loads_sources_only_on_explicit_inspection(self):
        from streamlit.testing.v1 import AppTest
        from tailoring import phase9f_pre_generation_combined_ui_v2_7 as preview

        with patch.object(preview, "preview_mixed_allocation") as allocate:
            app = AppTest.from_string(
                "import streamlit as st\n"
                "from tailoring.phase9f_pre_generation_combined_ui_v2_7 import render_combined_evidence_preview\n"
                "def load_sources():\n"
                "    st.session_state['loaded'] = st.session_state.get('loaded', 0) + 1\n"
                "    return None, 'Synthetic source'\n"
                "render_combined_evidence_preview(st, application_id=1, load_sources=load_sources,\n"
                "    stable_analysis={}, selected_count=3, allocation_mode='default', max_bullets_per_project=3)\n"
            ).run(timeout=45)
            self.assertNotIn("loaded", app.session_state)
            app.checkbox[0].check().run(timeout=45)
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state["loaded"], 1)
            allocate.assert_not_called()

    def test_browsing_a_stale_receipt_never_runs_verification(self):
        from streamlit.testing.v1 import AppTest
        from tailoring import phase8_verification_ui as ui_module

        ui = self.root / "phase8.py"
        ui.write_text(
            "from tailoring.phase8_verification_ui import render_phase8_verification\n"
            "render_phase8_verification(application_id=1, baseline_report={}, raw_jd_text='JD')\n",
            encoding="utf-8",
        )
        generation = {"generation_id": "test", "status": "draft", "fit_result": {"page_count": 1}}
        with (patch.object(ui_module, "list_tailoring_generations", return_value=[generation]),
              patch.object(ui_module, "is_phase9f_normal_generation_approvable", return_value=True),
              patch.object(ui_module, "get_application_generation_control", return_value={}),
              patch.object(ui_module, "get_latest_tailoring_verification",
                           return_value={"generation_id": "test", "phase8_version": "obsolete"}) as receipt,
              patch.object(ui_module, "build_phase8_verification", side_effect=ValueError("Synthetic unavailable")) as verify):
            app = AppTest.from_file(str(ui)).run(timeout=45)
            self.assertFalse(app.exception)
            self.assertTrue(any("Scores and downloads are withheld" in w.value for w in app.warning))
            receipt.assert_called_once_with(1, "test", read_only=True)
            verify.assert_not_called()
            receipt.return_value = {"generation_id": "other", "phase8_version": "fresh"}
            with patch.object(ui_module, "phase8_verification_refresh_reason") as freshness:
                app.run(timeout=45)
                freshness.assert_not_called()
                verify.assert_not_called()
                self.assertTrue(any("Scores and downloads are withheld" in w.value for w in app.warning))
            app.button(key="phase8_verify_1_test").click().run(timeout=45)
            verify.assert_called_once()

    def test_opening_approval_does_not_run_gates_until_explicit_click(self):
        from streamlit.testing.v1 import AppTest
        from tailoring import generation_controls_ui as ui_module

        ui = self.root / "approval.py"
        ui.write_text(
            "import streamlit as st\n"
            "from tailoring.generation_controls_ui import render_tailoring_generation_controls\n"
            "st.session_state['tailored_generation_id_1'] = 'test'\n"
            "render_tailoring_generation_controls(application_id=1, workspace_managed=True, "
            "require_phase8_before_approval=True)\n",
            encoding="utf-8",
        )
        generation = {"generation_id": "test", "status": "draft", "fit_result": {"page_count": 1}}
        with (patch.object(ui_module, "list_tailoring_generations", return_value=[generation]),
              patch.object(ui_module, "is_phase9f_normal_generation_incomplete", return_value=False),
              patch.object(ui_module, "get_application_generation_control", return_value={}),
              patch.object(ui_module, "get_tailoring_verification_approval_gate", return_value={"ready": False}) as gate,
              patch.object(ui_module, "approve_tailoring_generation") as approve):
            app = AppTest.from_file(str(ui)).run(timeout=45)
            self.assertFalse(app.exception)
            gate.assert_not_called()
            approve.assert_not_called()
            app.button(key="phase7_approve_loaded_1").click().run(timeout=45)
            self.assertFalse(app.exception)
            gate.assert_called_once_with(1, "test")
            approve.assert_not_called()
