import tempfile
import unittest
from pathlib import Path
from tools.b2550h_browser_launcher import classify, disposable

class LauncherTests(unittest.TestCase):
    def test_status(self):
        for code, status, expected in [(3,'BLOCKED','BLOCKED'),(0,'PASS','PASS'),(2,'PARTIAL','PARTIAL'),(1,'PASS','FAIL'),(0,'FAIL','FAIL'),(0,'PARTIAL','FAIL')]:
            self.assertEqual(classify(code,{'status':status}),expected)
    def test_paths(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); base=root/'.validation-work'; base.mkdir(); p=base/'clone'; p.mkdir()
            self.assertEqual(disposable(str(p),root),p)
            for bad in (root,base):
                with self.assertRaises(ValueError): disposable(str(bad),root)
