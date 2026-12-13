from __future__ import annotations
from copy import deepcopy
import unittest

from analysis_stability import stable_evidence_scoring as s
from tailoring.phase9f_scoring_policy_registry_v312b2190 import B219C, B229A0, DEFAULT_NATIVE_SCORER, policy_path

REQ = 'Support CI/CD, automation, and cloud data platform activities'
BULLET = 'Automated frontend builds, backend tests, GHCR image publishing, and Trivy security scans with GitHub Actions; added Prometheus metrics, alerts, and Grafana dashboards.'
SKILL = {'section':'skills', 'text':'CI/CD', 'source':'resume_profile.skills.Tools[1]', 'evidence_id':'skill'}
PROJECT = {'section':'projects', 'text':BULLET, 'source':'resume_profile.projects[0].bullets[3]', 'evidence_id':'bullet'}
ROW = {'requirement_id':'req_ecd1e75a7d2c', 'text':REQ, 'atomic_focus':REQ,
       'match_label':'transferable', 'match_value':0.55, 'evidence_strength':3,
       'match_source':'present', 'capability_id':'devops.ci_cd',
       'capability_resolution_source':'canonical_taxonomy',
       'capability_taxonomy_cap_status':'not_needed', 'score_eligible':True,
       'evidence_eligible':True, 'structured_match_status':'not_applicable',
       'evidence':[SKILL]}

class CiCdReselection(unittest.TestCase):
    def run_case(self, row=ROW, items=(SKILL, PROJECT), raw=BULLET+'\nCI/CD'):
        return s._apply_b229a0_ci_cd_reselection([deepcopy(row)], evidence_index=list(items),
                  acronym_map={}, raw_resume_text=raw)

    def test_app23_exact_witness(self):
        rows, audit = self.run_case()
        self.assertEqual(rows[0]['match_label'], 'direct')
        self.assertEqual(rows[0]['match_value'], 1.0)
        self.assertEqual(rows[0]['evidence_strength'], 5)
        self.assertEqual(rows[0]['evidence'][0]['text'], BULLET)
        self.assertEqual(len(rows[0]['evidence']), 1)
        self.assertFalse(audit[0]['combined_evidence_rows'])
        self.assertEqual(ROW['match_label'], 'transferable')

    def test_order_invariant(self):
        self.assertEqual(self.run_case(), self.run_case(items=(PROJECT, SKILL)))

    def test_missing_document_or_bullet(self):
        for items, raw in [((SKILL,), BULLET), ((SKILL, PROJECT), 'CI/CD'), ((SKILL, PROJECT), '')]:
            with self.subTest(raw=raw):
                self.assertEqual(self.run_case(items=items, raw=raw), ([ROW], []))

    def test_unrelated_bullet_and_heading(self):
        unrelated = dict(PROJECT, text='Built a C++ game engine with A* pathfinding.')
        heading = dict(PROJECT, source='resume_profile.projects[0]')
        for item in (unrelated, heading):
            self.assertEqual(self.run_case(items=(SKILL, item), raw=item['text']), ([ROW], []))

    def test_existing_guards(self):
        for fields in ({'capability_id':'data.processing'}, {'capability_resolution_source':'technology_registry'},
                       {'capability_taxonomy_cap_status':'applied'}, {'explicit_only_requirement':True},
                       {'credential_policy':'explicit_certification'}, {'score_eligible':False},
                       {'evidence_eligible':False}, {'is_atomic':True}, {'structured_match_status':'applied'},
                       {'match_label':'direct'}, {'match_label':'none'}, {'evidence':[PROJECT]}):
            with self.subTest(fields=fields):
                row = dict(ROW, **fields)
                self.assertEqual(self.run_case(row=row), ([row], []))

    def test_native_pipeline_with_skill_and_without(self):
        if not s._V312A17_RUNTIME_ACTIVE:
            self.skipTest('explicit legacy runtime')
        def build(with_skill):
            return s.build_stable_analysis(
                jd_profile={'responsibilities':[REQ]},
                keyword_match=({'present':[{'keyword':REQ, 'matched_resume_term':'CI/CD', 'match_type':'transferable'}], 'missing':[]}
                               if with_skill else {'present':[], 'missing':[{'keyword':REQ}]}),
                resume_profile={'projects':[{'title':'RequestFlow','bullets':[BULLET]}],
                                'skills':{'Tools':['CI/CD']} if with_skill else {}},
                raw_resume_text=BULLET+('\nCI/CD' if with_skill else ''),
                retrieval_mode_override='lexical')
        for with_skill in (False, True):
            result = build(with_skill)
            rows = [r for r in result['canonical_requirements'] if r.get('capability_id')=='devops.ci_cd']
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]['match_label'],'direct')
            self.assertEqual(rows[0]['evidence'][0]['text'],BULLET)
            self.assertEqual(result['scoring_version'],DEFAULT_NATIVE_SCORER)
            self.assertEqual(result['native_ci_cd_reselection_b229a0']['selection_count'], int(with_skill))
        self.assertEqual(policy_path(B219C,B229A0),(B219C,B229A0))

if __name__=='__main__': unittest.main()
