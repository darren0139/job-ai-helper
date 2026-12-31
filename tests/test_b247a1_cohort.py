import unittest
from unittest.mock import patch
from pathlib import Path
try:
    from tools import b247a1_cohort as c
except ImportError:
    import b247a1_cohort as c
class Cohort(unittest.TestCase):
    def test_four(self):
        self.assertEqual(len(c.FOUR),4)
    def test_dirty(self):
        with self.assertRaises(c.b.Blocked):c.checkpoint(Path('.'),{'tracked_clean':False})
    def test_duplicate(self):
        row={'case_id':'keith25','profile':'keith','application_id':25,'generation_id':'x','protected_claims':[],'protected_skills':[],'files':{}}
        with patch.object(c.b,'packet_cases',return_value=({},[(row,{}, {})])):
            with self.assertRaisesRegex(c.b.Blocked,'Duplicate'):c.merge([Path('a'),Path('b')],Path('/tmp/nonexistent-b247a1-test'),Path.cwd(),True)
    def test_nonbenchmark_commit(self):
        code={'tracked_clean':True,'tracked_diff_sha256':c.b.sha(b''),'head':'a'*40}
        with patch.object(c.subprocess,'run') as run,patch.object(c.b,'git',return_value='tailoring/scorer.py'):
            run.return_value.returncode=0
            with self.assertRaisesRegex(c.b.Blocked,'non-benchmark'):c.checkpoint(Path('.'),code)
    def test_partial_gate(self):
        a=c.b.seal({'code':{},'cases':dict.fromkeys(c.FOUR),'complete_packet':False})
        with patch.object(c,'checkpoint'):
            with self.assertRaisesRegex(c.b.Blocked,'Incomplete'):c.compare(Path('.'),a,a)
    def test_development_status(self):
        a=c.b.seal({'code':{},'cases':dict.fromkeys(c.FOUR),'complete_packet':False})
        with patch.object(c,'checkpoint'),patch.object(c.b,'compare',return_value=c.b.seal({'issues':['incomplete_required_cohort','reference_not_clean_c4ec2a45_checkpoint']})):
            self.assertEqual(c.compare(Path('.'),a,a,True)['status'],'PASS_DEVELOPMENT_FOUR_CASES_ONLY')
