import unittest
from tailoring.joint_gap_campaign_b228d5 import propose, _continuation_wave, _requirement_deltas, _bullet_count, MAX_REQUESTS, INITIAL_REQUESTS
from tests.test_b228d5_joint_gap_campaign import fixture

class SpaceReinvestment(unittest.TestCase):
    def test_space_prefers_new_bullets_and_diversity(self):
        s,f,r,c=fixture(); pool,_=propose(s,f,r,c,extended=True)
        wave=_continuation_wave(pool,33.73,3)
        self.assertEqual(wave[0]['strategy'],'restore_gap_bullet')
        self.assertIn('tests',wave[0]['bullet_added'])
        self.assertTrue(any(x['strategy']=='restore_gap_bullet' for x in wave[1:]))
        self.assertEqual(len({x['signature'] for x in wave}),len(wave))
        self.assertEqual(_bullet_count(f),4)
    def test_low_space_does_not_force_additions(self):
        s,f,r,c=fixture();pool,_=propose(s,f,r,c,extended=True)
        self.assertNotEqual(_continuation_wave(pool,5,3)[0]['strategy'],'restore_gap_bullet')
    def test_extended_respects_locks(self):
        s,f,r,c=fixture();p,_=propose(s,f,r,{**c,'lock_projects':True,'lock_skills':True},extended=True);self.assertEqual(p,[])
    def test_deltas_are_native_not_retrieval(self):
        a={'requirements':{'db':{'label':'transferable','strength':3,'importance':'preferred'}}};b={'requirements':{'db':{'label':'direct','strength':5,'importance':'preferred'}}}
        self.assertEqual(_requirement_deltas(a,a),[])
        self.assertEqual(_requirement_deltas(a,b)[0]['after_label'],'direct')
    def test_bounded_continuation(self):
        self.assertEqual(INITIAL_REQUESTS,9);self.assertEqual(MAX_REQUESTS,15)
if __name__=='__main__':unittest.main()
