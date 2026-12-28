import tempfile
import unittest
from pathlib import Path
from tools.disposable_streamlit import check_workspace, validation_root


class DisposableIsolationTests(unittest.TestCase):
    def test_reject_non_disposable_and_missing_database(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            with self.assertRaises(ValueError):
                validation_root(root)
            base = root / '.validation-work'
            work = base / 'work'
            work.mkdir(parents=True)
            self.assertEqual(validation_root(work), base)
            with self.assertRaises(ValueError):
                check_workspace(work, base)
            (work / 'data').mkdir()
            (work / 'data/applications.db').touch()
            self.assertEqual(check_workspace(work, base), work)
            with self.assertRaises(ValueError):
                check_workspace(root, base)
