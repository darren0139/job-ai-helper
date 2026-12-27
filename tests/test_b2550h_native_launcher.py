import tempfile, unittest, zipfile
from pathlib import Path
from tools.b2550h_browser_launcher import choose_port, package_evidence, classify
class NativeLauncherTests(unittest.TestCase):
    def test_port(self):
        self.assertGreater(choose_port(),0)
        with self.assertRaises(ValueError): choose_port('80')
    def test_archive(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); browser=root/'browser'; browser.mkdir()
            (browser/'browser.json').write_text('{}'); (browser/'applications.db').write_text('private')
            (browser/'isolated-app').mkdir(); (browser/'isolated-app'/'browser.json').write_text('private')
            with zipfile.ZipFile(package_evidence(root)) as z: self.assertEqual(z.namelist(),['browser/browser.json'])
    def test_partial(self):
        self.assertEqual(classify(2,{'status':'PARTIAL'}),'PARTIAL')
        self.assertEqual(classify(0,{'status':'PARTIAL'}),'FAIL')
