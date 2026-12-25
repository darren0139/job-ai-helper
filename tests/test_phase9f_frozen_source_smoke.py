"""The Phase 9F smoke must give the verifier a genuine frozen DOCX."""

from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
import unittest
from unittest.mock import patch
from zipfile import is_zipfile

from parse import read_resume_docx
from scripts.check_phase9f_tailoring_execution import main
import tailoring.phase9f_v364_document_reverify as frozen_reverify


class Phase9FFrozenSourceSmokeTests(unittest.TestCase):
    def test_frozen_selected_base_is_readable_until_verification_finishes(self):
        frozen_paths = []
        parsed_hashes = []
        authenticated_source_hashes = []
        original_builder = frozen_reverify.build_frozen_selected_base_document_report

        def observe_frozen_builder(**kwargs):
            source = kwargs["source_artifact"]
            source_hash = sha256(source["artifact_bytes"]).hexdigest()
            self.assertEqual(source_hash, source["sha256"])
            authenticated_source_hashes.append(source_hash)
            return original_builder(**kwargs)

        def observe_parser(path, **kwargs):
            path = Path(path)
            if path.name == "frozen_selected_base.docx":
                self.assertTrue(path.is_file())
                self.assertTrue(is_zipfile(path), "Expected a real DOCX package")
                frozen_paths.append(path)
                parsed_hashes.append(sha256(path.read_bytes()).hexdigest())
            return read_resume_docx(str(path), **kwargs)

        output = StringIO()
        with (
            patch("parse.read_resume_docx", side_effect=observe_parser),
            patch.object(
                frozen_reverify,
                "build_frozen_selected_base_document_report",
                side_effect=observe_frozen_builder,
            ),
            redirect_stdout(output),
        ):
            main()

        self.assertEqual(len(frozen_paths), 1)
        self.assertEqual(len(authenticated_source_hashes), 1)
        self.assertEqual(parsed_hashes, authenticated_source_hashes)
        self.assertFalse(frozen_paths[0].parent.exists())
        self.assertIn("phase8=preapproval_then_approved", output.getvalue())
