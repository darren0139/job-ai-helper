"""The browser workspace planner never follows unrelated artifact paths."""
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from unittest import TestCase
from tools.b2550h_fixture_integrity import FixtureBlocked
from unittest.mock import patch
from tools.b2550h_browser_acceptance import REPO, prepare_workspace


class WorkspaceIntegrityTests(TestCase):
    def test_external_artifacts_block_workspace_without_external_reads(self):
        parent=REPO/'.validation-work'; parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent) as folder:
            root=Path(folder); source=root/'original'; data=source/'data'; data.mkdir(parents=True)
            database=data/'applications.db'; output=root/'clone'
            with closing(sqlite3.connect(database)) as con:
                with con:
                    con.execute('CREATE TABLE application_tailoring_versions(application_id INTEGER,generation_id TEXT,docx_path TEXT,pdf_path TEXT,fit_result_json TEXT)')
                    con.execute('INSERT INTO application_tailoring_versions VALUES(?,?,?,?,?)',(163,'old','outputs/missing.docx',str(root/'outside.pdf'),json.dumps({})))
            original=database.read_bytes()
            with patch('tools.b2550h_fixture_integrity.digest', side_effect=AssertionError('Unexpected artifact read')):
                with self.assertRaisesRegex(FixtureBlocked, 'External artifact reference'):
                    prepare_workspace(database,output,163)
            self.assertEqual(database.read_bytes(),original)
            with self.assertRaises(ValueError): prepare_workspace(database,output,163)

    def test_missing_relative_artifact_is_reported(self):
        parent=REPO/'.validation-work'; parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent) as folder:
            root=Path(folder); source=root/'original'; data=source/'data'; data.mkdir(parents=True)
            database=data/'applications.db'; output=root/'clone'
            with closing(sqlite3.connect(database)) as con:
                with con:
                    con.execute('CREATE TABLE application_tailoring_versions(application_id INTEGER,generation_id TEXT,docx_path TEXT,pdf_path TEXT,fit_result_json TEXT)')
                    con.execute('INSERT INTO application_tailoring_versions VALUES(?,?,?,?,?)',(163,'old','outputs/missing.docx',None,json.dumps({})))
            original=database.read_bytes()
            result=prepare_workspace(database,output,163)
            self.assertEqual(result['references'][0]['docx_path']['state'],'missing_relative')
            self.assertEqual(database.read_bytes(),original)
