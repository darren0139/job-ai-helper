import unittest
from tools.b2550h_browser_result import fresh_snapshot, completed_generation, phase8_pattern, confined
from pathlib import Path
import tempfile

class BrowserResultTests(unittest.TestCase):
    gid='e347768048a462df03909cd1c0583d0c'
    def caption(self, seconds):
        return f'Last Generate & Fit: completed | normal Phase 9F | {seconds}s | restored generation={self.gid}'
    def test_old_caption(self):
        old=self.caption(1)
        self.assertIsNone(fresh_snapshot({'terminal':'completed','text':old},old)['terminal'])
    def test_new_caption(self):
        new=self.caption(2)
        self.assertEqual(fresh_snapshot({'text':new},self.caption(1))['terminal'],'completed')
        self.assertEqual(completed_generation(new),self.gid)
    def test_wrong_caption(self):
        self.assertIsNone(fresh_snapshot({'terminal':'completed','text':'Last Generate & Fit: completed'},'')['terminal'])
    def test_phase8(self):
        pattern=phase8_pattern(self.gid)
        self.assertTrue(pattern.search('Phase 8 loaded for e3477680 — current exact fitted snapshot. Approval remains a separate explicit user action.'))
        self.assertFalse(pattern.search('Phase 8 loaded for deadbeef — current exact fitted snapshot.'))
    def test_path_escape(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'outside').touch(); (root/'inside').mkdir()
            with self.assertRaises(ValueError): confined(root/'inside','../outside')


class PublicationTests(unittest.TestCase):
    def setUp(self):
        from tools.b2550h_browser_result import publication_outcome
        self.classify=publication_outcome
        self.receipt=dict(generation_id='g',verification_id='r',verification_fingerprint='f',verified_generation_snapshot_fingerprint='s')
        self.execution=dict(status='preparing')
        self.issues=['verification_approval_readiness_failed']
        self.event=dict(generation_id='g',verification_fingerprint='f',issues=self.issues)
    def test_review(self):
        self.assertEqual(self.classify(self.execution,{},self.receipt,self.issues,[self.event]),'PASS_REVIEW_REQUIRED')
    def test_no_event(self):
        with self.assertRaises(ValueError): self.classify(self.execution,{},self.receipt,self.issues,[])
    def test_wrong_event(self):
        with self.assertRaises(ValueError): self.classify(self.execution,{},self.receipt,self.issues,[dict(self.event,generation_id='old')])
    def test_invalid(self):
        with self.assertRaises(ValueError): self.classify(self.execution,{},self.receipt,self.issues+['verification_fit_invalid'],[self.event])
    def test_unexplained(self):
        with self.assertRaises(ValueError): self.classify(self.execution,{},self.receipt,[],[])
    def test_published(self):
        execution=dict(status='waiting_for_approval',phase8_verification_id='r',phase8_verification_fingerprint='f')
        self.assertEqual(self.classify(execution,self.receipt,self.receipt,[],[]),'PASS_PUBLISHED')
        with self.assertRaises(ValueError): self.classify(execution,dict(self.receipt,verification_id='old'),self.receipt,[],[])
