import unittest
from copy import deepcopy
from tailoring.project_narrative_b236 import propose, quality, reintroduced
from tests.test_project_narrative_b236 import LEAD, SETUP, FEATURE, row, projects

class NarrativeCompletionTests(unittest.TestCase):
    def test_real_car_and_metadata_merger(self):
        from resume_builder.car_retention import evaluate_car_retention
        from resume_builder.evidence_aware_fitting import fuse_project_bullets
        r=row([LEAD,SETUP,FEATURE]); r['bullet_evidence_priorities'][0]['lead_first_policy_version']='existing'
        original=deepcopy(r); diagnostics=[]
        result=propose(r,set(r['draft_bullets']),[],diagnostics=diagnostics)
        self.assertEqual(len(result),1, diagnostics)
        c,method=result[0]
        self.assertEqual(method,'consolidate_lead_details')
        self.assertEqual(c['draft_bullets'][0],LEAD)
        self.assertEqual(len(c['draft_bullets']),2)
        self.assertNotIn('connected the frontend',c['draft_bullets'][1])
        self.assertIn('login, note submission, and ticket editing',c['draft_bullets'][1])
        self.assertEqual(set(c['bullet_evidence_priorities'][1]['protected_requirement_ids']),{'1','2'})
        self.assertTrue(c['bullet_evidence_priorities'][1]['protect_during_fitting'])
        self.assertEqual(r,original)
        self.assertGreater(quality(projects(c)),quality(projects(r)))
        self.assertTrue(c['b236_narrative_trials'][-1]['project_car']['preserves_minimum'])
        self.assertEqual(diagnostics[-1]['reason'],'constructed')
        c['draft_bullets'].pop(0)
        self.assertTrue(reintroduced(projects(c)))

    def test_known_car_result_only_rejection_recovers(self):
        from tests.test_optimizer_consolidation_b234 import fixture_merge
        r=row([LEAD,SETUP,FEATURE]); diagnostics=[]
        def car(s,t):
            if len(s)==3: return {'preserves_minimum':True}
            return {'preserves_minimum':False,'reasons':['candidate_lost_result_dimension','candidate_lost_too_many_result_signals'],'source_result_cues':['connect'],'retained_result_cues':[]}
        result=propose(r,set(r['draft_bullets']),[],car=car,fuse=fixture_merge,diagnostics=diagnostics)
        self.assertEqual(len(result),1,diagnostics)
        c,_=result[0]
        self.assertEqual(c['draft_bullets'][0],LEAD)
        self.assertEqual(len(c['draft_bullets']),2)
        self.assertEqual(diagnostics[-1]['reason'],'constructed')
        c['draft_bullets'].append(SETUP)
        self.assertTrue(reintroduced(projects(c)))

    def test_source_and_non_result_losses_block(self):
        r=row([LEAD,SETUP,FEATURE]); diagnostics=[]
        self.assertFalse(propose(r,{SETUP,FEATURE},[],diagnostics=diagnostics))
        self.assertEqual(diagnostics[0]['reason'],'lead_source_not_authorized')
        self.assertFalse(propose(r,{LEAD,SETUP},[]))
        def car(s,t):
            if len(s)==3: return {'preserves_minimum':True}
            return {'preserves_minimum':False,'reasons':['candidate_lost_action_dimension']}
        # Inject a merger that must not be invoked for a blocked candidate.
        def fuse(*a,**kw): self.fail('unsafe merger invoked')
        self.assertFalse(propose(r,set(r['draft_bullets']),[],car=car,fuse=fuse))
