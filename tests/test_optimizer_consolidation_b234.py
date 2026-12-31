"""B2.34 tests: no provider, database or native renderer required for construction."""
import unittest
from copy import deepcopy
from tailoring.optimizer_consolidation_b234 import (
    PROOF, candidate_wording, consolidation_credit, propose_project_consolidations,
    reintroduced_sources,
)

TEAM_A = "Integrated team members' code into a working build and implemented image-attachment support using Coil."
TEAM_B = "Integrated team members’ code into a working Android application, supporting collaboration across a 5-person project."
CI_A = "Built 30-job corpus regression/audit tooling and GitHub Actions CI across Windows/Ubuntu to validate scoring, taxonomy resolution, sessions, and UI workflows."
CI_B = "Added automated unit tests and GitHub Actions CI across Ubuntu and Windows, running dependency checks, compilation, the full test suite, and a Streamlit startup health check."


def row(*texts):
    return {'title': 'Example project', 'draft_bullets': list(texts),
            'bullet_evidence_priorities': [dict(bullet_index=i, bullet_text=t,
                supported_requirement_ids=[f'req_{i}'], protected_requirement_ids=[f'req_{i}'],
                protect_during_fitting=True, unique_required_core_count=1) for i,t in enumerate(texts)]}


def fixture_merge(project, *, first_index, second_index, merged_bullet):
    """Test double for the existing Phase 6C adjacent metadata merger."""
    ts, ms = project['draft_bullets'], project['bullet_evidence_priorities']
    a,b = ms[first_index],ms[second_index]
    m = deepcopy(a)
    for key in ('supported_requirement_ids','protected_requirement_ids'):
        m[key] = sorted(set(a.get(key,[])) | set(b.get(key,[])))
    m['protect_during_fitting'] = a.get('protect_during_fitting') or b.get('protect_during_fitting')
    m['fusion_source_count'] = 2
    ts[first_index:second_index+1] = [merged_bullet]
    ms[first_index:second_index+1] = [m]
    for i,(t,m) in enumerate(zip(ts,ms)):
        m.update(bullet_index=i, bullet_text=t)


def proposals(r, auth=None, car=True, fuse=fixture_merge):
    return propose_project_consolidations(r, set(r['draft_bullets']) if auth is None else auth,
        fuse=fuse, car=lambda *args:{'preserves_minimum':car})


class ConsolidationTests(unittest.TestCase):
    def test_team_repeated_clause_preserves_unique_facts(self):
        text,activity = candidate_wording(TEAM_A,TEAM_B)
        self.assertEqual(activity,'team_code_integration')
        for fact in ('Android application','5-person project','supporting collaboration','image-attachment support using Coil'):
            self.assertIn(fact,text)
        self.assertEqual(text.count('Integrated team members'),1)
        self.assertLess(len(text),len(TEAM_A)+len(TEAM_B))
        self.assertEqual(candidate_wording(TEAM_B,TEAM_A),(text,activity))

    def test_ci_preserves_both_activities_and_checks(self):
        text,activity = candidate_wording(CI_A,CI_B)
        self.assertEqual(activity,'ci_testing_validation')
        for fact in ('30-job corpus regression/audit tooling','automated unit tests','Windows/Ubuntu',
                     'scoring, taxonomy resolution, sessions, and UI workflows',
                     'dependency checks, compilation, the full test suite, and a Streamlit startup health check'):
            self.assertIn(fact,text)
        self.assertEqual(text.count('GitHub Actions'),1)
        self.assertLess(len(text),len(CI_A)+len(CI_B))
        self.assertEqual(candidate_wording(CI_B,CI_A),(text,activity))

    def test_not_project_or_application_specific(self):
        a=TEAM_A.replace('Coil','Glide'); b=TEAM_B.replace('5-person','7-person')
        text,_=candidate_wording(a,b)
        self.assertIn('Glide',text); self.assertIn('7-person',text)
        self.assertNotIn('Coil',text); self.assertNotIn('5-person',text)

    def test_unknown_or_different_context_not_fused(self):
        self.assertIsNone(candidate_wording(CI_A,CI_B.replace('Ubuntu and Windows','Linux and macOS')))
        self.assertIsNone(candidate_wording(TEAM_A,'Integrated team members’ code into a working Android application, then redesigned storage.'))
        self.assertIsNone(candidate_wording(TEAM_A,'Developed a GPS Android application.'))

    def test_protected_metadata_union_and_nonadjacent_order(self):
        r=row('Built a platform.',CI_A,'Engineered a scoring pipeline.',CI_B,'Deployed a service.')
        r['bullet_evidence_priorities'][0]['lead_first_policy_version']='lead-v310'
        before=deepcopy(r)
        result=proposals(r)
        self.assertEqual(len(result),1)
        candidate,proof=result[0]
        self.assertEqual(r,before)
        self.assertEqual(candidate['draft_bullets'],[r['draft_bullets'][0],proof['retained'],r['draft_bullets'][2],r['draft_bullets'][4]])
        m=candidate['bullet_evidence_priorities'][1]
        self.assertEqual(set(m['protected_requirement_ids']),{'req_1','req_3'})
        self.assertTrue(m['protect_during_fitting'])
        self.assertEqual(consolidation_credit({'recommended_projects':[candidate]}),1)
        self.assertTrue(proof['requires_native_verification'])

    def test_no_source_no_fusion_and_car_gate(self):
        r=row(TEAM_A,TEAM_B)
        self.assertEqual(proposals(r,{TEAM_A}),[])
        self.assertEqual(proposals(r,car=False),[])
        self.assertEqual(proposals(r),proposals(r))

    def test_v310_lead_and_existing_fusion_not_rewritten(self):
        r=row(TEAM_A,TEAM_B)
        r['bullet_evidence_priorities'][0]['lead_first_policy_version']='lead-v310'
        self.assertEqual(proposals(r),[])
        del r['bullet_evidence_priorities'][0]['lead_first_policy_version']
        r['bullet_evidence_priorities'][0]['fusion_source_count']=2
        self.assertEqual(proposals(r),[])

    def test_corrupt_or_incomplete_metadata_blocks(self):
        r=row(TEAM_A,TEAM_B);r['bullet_evidence_priorities'][0]['bullet_text']='unrelated'
        self.assertEqual(proposals(r),[])
        def bad_merge(*args,**kwargs):
            fixture_merge(*args,**kwargs)
            args[0]['bullet_evidence_priorities'][0]['protected_requirement_ids']=[]
        self.assertEqual(proposals(row(TEAM_A,TEAM_B),fuse=bad_merge),[])

    def test_proof_not_credit_if_source_reintroduced_or_wording_changed(self):
        candidate,proof=proposals(row(TEAM_A,TEAM_B))[0]
        projects={'recommended_projects':[candidate]}
        candidate['draft_bullets'].append(TEAM_A)
        self.assertTrue(reintroduced_sources(projects))
        self.assertEqual(consolidation_credit(projects),0)
        candidate['draft_bullets']=['Something else.']
        self.assertEqual(consolidation_credit(projects),0)
        self.assertFalse(reintroduced_sources(projects))
        candidate['draft_bullets']=[proof['retained']]
        candidate[PROOF][0]['retained']='Fabricated result.'
        self.assertEqual(consolidation_credit(projects),0)

    def test_automatic_original_selection_only_when_subsumed_and_unprotected(self):
        b="Integrated team members' code into a working build."
        r=row(TEAM_A,b)
        self.assertEqual(proposals(r),[])
        r['bullet_evidence_priorities'][1].update(protect_during_fitting=False,
            protected_requirement_ids=[],unique_required_core_count=0,supported_requirement_ids=['req_0'])
        result=proposals(r)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0][0]['draft_bullets'],[TEAM_A])
        self.assertEqual(result[0][1]['method'],'literal_original_selection')
        self.assertEqual(consolidation_credit({'recommended_projects':[result[0][0]]}),1)

    def test_real_phase6c_metadata_and_car(self):
        # This is exercised on the complete local repository, not the partial
        # recovery snapshot. Missing modules deliberately fail here unless the
        # snapshot-only test harness selects the independent test cases.
        for a,b in ((TEAM_A,TEAM_B),(CI_A,CI_B)):
            r=row(a,b)
            results=propose_project_consolidations(r,{a,b})
            self.assertEqual(len(results),1)
            candidate,proof=results[0]
            self.assertTrue(proof['car_retention']['preserves_minimum'])
            self.assertEqual(set(candidate['bullet_evidence_priorities'][0]['protected_requirement_ids']),{'req_0','req_1'})


if __name__ == '__main__': unittest.main()
