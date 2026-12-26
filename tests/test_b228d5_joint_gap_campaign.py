import unittest
from copy import deepcopy
from tailoring.joint_gap_campaign_b228d5 import propose, _gap_hits, _skill_lines, _prefers_tied_project_evidence


def fixture():
    def p(name, bullets):
        return {'project_id':name,'draft_bullets':bullets,'bullet_evidence_priorities':[{'bullet_index':i,'bullet_text':t,'evidence_value':1,'supported_requirement_ids':['already'],'protect_during_fitting':i==0} for i,t in enumerate(bullets)]}
    lead='Built a full-stack application.'; redundant='Implemented repeated navigation.'; testing='Created automated backend and frontend tests.'; deployment='Automated frontend builds and deployment with GitHub Actions.'
    source={'recommended_projects':[p('A',[lead,redundant,testing,deployment]),p('B',['Built a separate service.','Added notes.'])]}
    current=deepcopy(source); current['recommended_projects'][0]=p('A',[lead,redundant]);
    fit={'tailored_projects_used':current,'tailored_skills_used':{'skill_lines':[{'category':'Programming','items':['Python']},{'category':'Web & App','items':['React']},{'category':'Tools','items':['Docker','Editor']}], 'adaptive_fit_selection':{'mode':'balanced','restoration_eligible_skill_keys':['git','python','react','docker','editor'],'protected_skill_keys':['python']},'deterministic_skill_ranking':[{'skill':s,'category':c,'selection_relevance_band':b,'deterministic_priority_score':10*b} for s,c,b in [('Python','Programming',5),('React','Web & App',5),('Docker','Tools',3),('Editor','Tools',1),('Git','Tools',3)]]},'project_header_layout_used':'stacked'}
    requirements=[{'requirement_id':'test','importance':'core','match_label':'none','text':'Execute unit and integration testing'},{'requirement_id':'deploy','importance':'core','match_label':'weak','text':'Using configuration management and build automation tools to deploy applications'},{'requirement_id':'already','importance':'preferred','match_label':'direct','text':'Web development','evidence':[{'text':lead}]}]
    settings={'project_header_layout':'auto','allow_skills_compaction':True,'max_bullets_per_project':30,'minimum_total_skills':2}
    return source,fit,requirements,settings

class JointCampaign(unittest.TestCase):
    def test_old_links_do_not_hide_native_gaps(self):
        s,f,r,c=fixture(); p,d=propose(s,f,r,c)
        self.assertTrue(any('tests' in x.get('bullet_added','') for x in p));self.assertTrue(any('builds' in x.get('bullet_added','') for x in p));self.assertTrue(d['retrieval_is_not_native_credit'])
        self.assertNotIn('label',_gap_hits('Created automated tests.',{},r)[0])
    def test_layout_keeps_exact_skills_and_combined_candidates(self):
        s,f,r,c=fixture(); p,d=propose(s,f,r,c)
        self.assertFalse(any(x['strategy']=='consolidate_skill_categories' for x in p))
        self.assertFalse(any('Languages & Frontend' in str(x.get('skills',{})) for x in p))
        self.assertTrue(any(x['strategy']=='joint_layout_and_gap_bullet' for x in p));self.assertTrue(any(x['header_layout']=='inline' for x in p))
    def test_no_mutation_and_source_only(self):
        s,f,r,c=fixture();old=deepcopy((s,f,r,c));p,_=propose(s,f,r,c);self.assertEqual((s,f,r,c),old)
        for x in p:
            for a,b in zip(x['projects']['recommended_projects'],s['recommended_projects']):
                self.assertEqual(a['draft_bullets'][0],b['draft_bullets'][0]);self.assertTrue(set(a['draft_bullets'])<=set(b['draft_bullets']))
    def test_locks_and_manual(self):
        s,f,r,c=fixture();p,_=propose(s,f,r,{**c,'lock_projects':True,'lock_skills':True});self.assertEqual(p,[])
        f['tailored_skills_used']['adaptive_fit_selection']['mode']='manual';p,_=propose(s,f,r,c);self.assertTrue(all(x['skills']==f['tailored_skills_used'] for x in p))
    def test_metadata_mismatch_fails_closed(self):
        s,f,r,c=fixture();s['recommended_projects'][0]['bullet_evidence_priorities'][1]['bullet_text']='mismatch';p,d=propose(s,f,r,c);self.assertEqual(p,[]);self.assertEqual(d['reason'],'source_or_current_metadata_unavailable')
    def test_no_duplicate_render_signatures_and_respects_ceiling(self):
        s,f,r,c=fixture();p,_=propose(s,f,r,{**c,'max_bullets_per_project':2});self.assertEqual(len({x['signature'] for x in p}),len(p));self.assertTrue(all(len(row['draft_bullets'])<=2 for x in p for row in x['projects']['recommended_projects']))
    def test_current_native_witness_not_donor(self):
        s,f,r,c=fixture();r[2]['evidence'].append({'text':'Implemented repeated navigation.'});p,_=propose(s,f,r,c);self.assertFalse(any(x.get('bullet_removed')=='Implemented repeated navigation.' for x in p))

    def test_joint_reinvestment_rejects_collectively_covered_summary(self):
        s,f,r,c=fixture()
        summary='Built GitHub Actions regression testing and validation for the project.'
        first='Created an automated regression testing suite for the project.'
        second='Integrated GitHub Actions CI to validate the project changes.'
        source=s['recommended_projects'][0]
        source['draft_bullets']=[*source['draft_bullets'],summary]
        source['bullet_evidence_priorities'].append({
            'bullet_index':len(source['draft_bullets'])-1,'bullet_text':summary,
            'evidence_value':1,'supported_requirement_ids':['test'],
        })
        current=f['tailored_projects_used']['recommended_projects'][0]
        current['draft_bullets']=[current['draft_bullets'][0],first,second]
        current['bullet_evidence_priorities']=[
            {**current['bullet_evidence_priorities'][0],'bullet_index':0,
             'bullet_text':current['draft_bullets'][0]},
            {'bullet_index':1,'bullet_text':first,'evidence_value':1,'supported_requirement_ids':['already']},
            {'bullet_index':2,'bullet_text':second,'evidence_value':1,'supported_requirement_ids':['already']},
        ]
        candidates, diagnostics=propose(s,f,r,c)
        self.assertTrue(diagnostics['shortlisted_additions'])
        self.assertTrue(any(row['bullet']==summary and row['status']=='shortlisted'
                            for row in diagnostics['missed_bullets']))
        self.assertFalse(any(item.get('bullet_added')==summary for item in candidates))

    def test_equally_ranked_restoration_preserves_existing_project_claims(self):
        session = "Implemented offline SQLite sessions with a persistent activity history."
        roles = "Implemented access policies for inventory roles."
        original = [("tracker", (session,)), ("catalog", ("Built an inventory catalog.",))]
        verified = {"rank": (41, 5), "retained_skills": [("Tools", ("Git",))],
                    "requirement_deltas_from_baseline": []}
        restore = {**verified, "retained_projects": [original[0], ("catalog", (*original[1][1], roles))]}
        swap = {**verified, "retained_projects": [("tracker", ()), ("catalog", (*original[1][1], roles))]}
        self.assertTrue(_prefers_tied_project_evidence(original, restore, swap))
        self.assertFalse(_prefers_tied_project_evidence(original, swap, restore))
        self.assertFalse(_prefers_tied_project_evidence(original, {**restore, "rank": (40, 5)}, swap))
        self.assertFalse(_prefers_tied_project_evidence(
            original, {**restore, "requirement_deltas_from_baseline": [{"requirement_id": "changed"}]}, swap
        ))


if __name__=='__main__':unittest.main()
