import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from database import phase9f_tailoring_execution_manager as m
from tailoring.phase9f_final_evidence_comparison_v2_4 import _docx_path
from diagnostics.inspectors.application_lifecycle_inspector import inspect_bundle

class LifecyclePreflightTests(unittest.TestCase):
    def test_each_mismatch_blocks(self):
        execution = dict.fromkeys(m.NORMAL_CONTEXT_FIELDS, "current")
        for field in m.NORMAL_CONTEXT_FIELDS:
            with self.subTest(field=field):
                provenance = dict(execution, **{field: "historical"})
                generation = {"generation_settings": {"phase9f_f_normal_lifecycle": {"provenance": provenance}}}
                self.assertFalse(m.normal_fit_preflight(execution=execution, generation=generation)["ready"])
                self.assertFalse(m._normal_generation_matches_context(execution=execution, generation=generation))
    def test_missing_identity_fails_closed(self):
        self.assertFalse(m._normal_generation_matches_context(execution={}, generation={}))
    def test_complete_matching_generation(self):
        execution = dict.fromkeys(m.NORMAL_CONTEXT_FIELDS, "current")
        generation = {"projects": {"x":1}, "skills":{"x":1}, "generation_settings":{"phase9f_f_normal_lifecycle":{"provenance":execution,"lifecycle_version":m.PHASE9F_F_NORMAL_LIFECYCLE_VERSION,"generation_status":"completed"}}}
        self.assertTrue(m.normal_fit_preflight(execution=execution,generation=generation)["ready"])
    def test_missing_artifact_reason(self):
        with TemporaryDirectory() as d:
            _, error = _docx_path({"docx_path":"outputs/tailored_resumes/app_163_test.docx"},Path(d),163)
            self.assertIn("absent from this workspace",error)
    def test_export_inspection_preserves_unknown(self):
        self.assertIsNone(inspect_bundle({})["loaded_generation"])
