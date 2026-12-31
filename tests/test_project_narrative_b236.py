import unittest
from copy import deepcopy
from pathlib import Path
from tailoring.project_narrative_b236 import propose, quality, query_detail_wording, reintroduced, ci_style_variant
from tailoring.optimizer_consolidation_b234 import candidate_wording, _proof_valid, PROOF, VERSION
from tailoring.canonical_achievement_b235 import canonical_covers
from tests.test_canonical_evidence_library_b235 import CI1,CI2,CI,F

LEAD='Built full-stack help-desk workflows in a 4-person team using React and Supabase/PostgreSQL, connecting frontend ticket-management features with a secure database-backed service.'
SETUP='Set up the React and Supabase project environment and connected the frontend to the PostgreSQL-backed service.'
FEATURE='Built help-desk workflows including login, note submission, and ticket editing, giving users working frontend access to ticket operations.'
ANDROID='Led frontend implementation for a GPS-based Android application using Kotlin and Jetpack Compose.'
INTRO='Built an AI-assisted Streamlit platform for resume/JD parsing, application sessions, Job Match analysis, and evidence-grounded tailoring.'

def row(texts):
    return {'title':'Fixture','draft_bullets':texts,'bullet_evidence_priorities':[{'bullet_index':i,'bullet_text':t,'supported_requirement_ids':[str(i)],'protected_requirement_ids':[str(i)],'protect_during_fitting':True} for i,t in enumerate(texts)]}
def projects(r):return {'recommended_projects':[r]}

class NarrativeTests(unittest.TestCase):
    def test_ci_preserves_fusion_and_source_relationship(self):
        r=row([INTRO,CI]);r[PROOF]=[{'version':VERSION,'method':'shared_clause_fusion','sources':[CI1,CI2],'retained':CI}]
        before=deepcopy(r);out=propose(r,{CI1,CI2},[])
        self.assertEqual(len(out),1); c,_=out[0];t=c['draft_bullets'][1]
        self.assertTrue(t.startswith('Developed '));self.assertEqual(t[len('Developed '):],CI[len('Built '):]);self.assertEqual(r,before)
        self.assertTrue(_proof_valid(c[PROOF][0],c['draft_bullets']));self.assertTrue(canonical_covers(t,CI1));self.assertTrue(canonical_covers(t,CI));self.assertGreater(quality(projects(c)),quality(projects(r)))
        self.assertFalse(propose(r,{CI1},[]))
    def test_query_detail_and_scope(self):
        t=query_detail_wording(LEAD,SETUP,FEATURE)
        for word in ('React and Supabase project environment','login','note submission','ticket editing','frontend access'):
            self.assertIn(word,t)
        self.assertIsNone(query_detail_wording(LEAD,SETUP,FEATURE.replace('help-desk','unrelated')))
        self.assertIsNone(query_detail_wording(LEAD,SETUP.replace('React','Angular'),FEATURE))
    def test_query_candidate_and_guard(self):
        r=row([LEAD,SETUP,FEATURE]);r['bullet_evidence_priorities'][0]['lead_first_policy_version']='existing'
        def merger(c,first_index,second_index,merged_bullet):
            i,j=first_index,second_index;m=c['bullet_evidence_priorities'];m[i]['supported_requirement_ids']+=m[j]['supported_requirement_ids'];m[i]['protected_requirement_ids']+=m[j]['protected_requirement_ids'];m[i]['bullet_text']=merged_bullet;m[i]['fusion_source_count']=2;m.pop(j);c['draft_bullets'][i]=merged_bullet;c['draft_bullets'].pop(j)
        c,k=propose(r,set(r['draft_bullets']),[],fuse=merger,car=lambda *a:{'preserves_minimum':True})[0]
        self.assertEqual(k,'consolidate_lead_details');self.assertEqual(c['draft_bullets'][0],LEAD);self.assertEqual(len(c['draft_bullets']),2);self.assertGreater(quality(projects(c)),quality(projects(r)))
        self.assertEqual(set(c['bullet_evidence_priorities'][1]['protected_requirement_ids']),{'1','2'})
        c['draft_bullets'].append(SETUP);self.assertTrue(reintroduced(projects(c)))
        self.assertFalse(propose(r,{LEAD,SETUP,FEATURE},[],fuse=merger,car=lambda *a:{'preserves_minimum':False}))
    def test_android_literal_source_only(self):
        r=row([F]);out=propose(r,set(),[{'text':ANDROID,'sources':['base'],'metadata':{}}]);c,_=out[0]
        self.assertEqual(c['draft_bullets'],[ANDROID,F]);self.assertGreater(quality(projects(c)),quality(projects(r)))
        self.assertFalse(propose(r,set(),[{'text':ANDROID,'sources':[]}]))
    def test_panel_single_location(self):
        root=Path(__file__).resolve().parents[1];app=(root/'app.py').read_text(encoding='utf-8');phase=(root/'tailoring/phase8_verification_ui.py').read_text(encoding='utf-8');ui=(root/'tailoring/canonical_evidence_library_ui_b235.py').read_text(encoding='utf-8')
        self.assertIn('render_active_fit_promotion(',app);self.assertNotIn('render_promotion(st, generation=selected',phase);self.assertIn("expanded=True",ui);self.assertIn('phase8_verification_is_current',ui)
