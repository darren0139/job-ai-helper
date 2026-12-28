import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from tools.b35_screening_replay import main, digest, deny


class ScreeningReplayTests(unittest.TestCase):
    def test_blocked_report_and_no_overwrite(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'report.json'
            args = [item for name in ('generation', 'verification', 'debug', 'base-docx', 'incumbent-docx') for item in ('--'+name, str(Path(folder)/'missing'))]
            args += ['--output', str(path), '--preflight']
            self.assertEqual(main(args), 1)
            self.assertEqual(json.loads(path.read_text())['status'], 'blocked')
            with self.assertRaises(FileExistsError):
                main(args)

    def test_digest_and_guard(self):
        self.assertEqual(digest({'b': 1, 'a': 2}), digest({'a': 2, 'b': 1}))
        with self.assertRaises(RuntimeError):
            deny()

    def test_preflight_does_not_import_production_search(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'report.json'
            args = [item for name in ('generation', 'verification', 'debug', 'base-docx', 'incumbent-docx') for item in ('--'+name, 'unused')]
            args += ['--output', str(path), '--preflight']
            g = {'generation_id': 'g', 'application_id': 27}
            fit = {'b228_live_joint': {'campaign': {'version': 'v'}}}
            with patch('tools.b35_screening_replay.load', return_value=g), patch('tools.b35_screening_replay.reconstruct', return_value=(fit, {}, {}, {}, {}, {}, [], 'hash')):
                self.assertEqual(main(args), 0)
            self.assertEqual(json.loads(path.read_text())['status'], 'preflight_passed')
