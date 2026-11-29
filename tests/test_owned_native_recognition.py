"""Focused native ownership controls exercised under the explicit process flag."""
import unittest

from analysis_stability.stable_evidence_scoring import SCORING_VERSION, build_stable_analysis
from tailoring.owned_recognition_selection import ACTIVE, VERSION
from tailoring.phase6d_ranking_adapter import match_requirement_to_candidate
from tailoring.phase9f_scoring_policy_registry_v312b2190 import B219C, policy_path
from tailoring.stable_tailoring_ranking import _deterministic_family_match
from tests.test_b222_owned_recognition import BACK, BRIDGE, CI, FRONT

FULLSTACK = 'Experience with frontend and backend web application development'
API = 'Experience with REST API development'
JD = 'Qualifications\n- ' + FULLSTACK + '.\n- ' + API + '.'
OWNED = ('Built a full-stack IT service request tracker with React, TypeScript, FastAPI, and PostgreSQL, '
         'spanning application development, database design, and RESTful APIs.')


def requirement(text):
    return {'text': text, 'atomic_focus': text, 'importance': 'core'}


def actual(projects):
    raw = 'PROJECTS\n' + '\n'.join(title + '\n' + '\n'.join(bullets) for title, bullets in projects)
    profile = {'projects': [{'title': title, 'bullets': bullets} for title, bullets in projects]}
    return build_stable_analysis(jd_profile={}, keyword_match={}, raw_jd_text=JD,
                                 raw_resume_text=raw, resume_profile=profile,
                                 retrieval_mode_override='lexical')


class OwnedNativeRecognitionTests(unittest.TestCase):
    def test_runtime_version_is_explicit_and_registered(self):
        if ACTIVE:
            self.assertTrue(SCORING_VERSION.endswith(VERSION))
            self.assertEqual(policy_path(B219C, SCORING_VERSION), (B219C, SCORING_VERSION))
        else:
            self.assertFalse(SCORING_VERSION.endswith(VERSION))
            self.assertIsNone(policy_path(B219C, B219C + '-' + VERSION))

    @unittest.skipUnless(ACTIVE, 'set the opt-in native recognition policy')
    def test_actual_and_single_wording_share_api_fullstack_boundaries(self):
        for wording, expected in ((OWNED, 'direct'), (CI, 'none')):
            candidates = actual([('Project', [wording])])['canonical_requirements']
            for row in candidates:
                self.assertEqual(row['match_label'], expected, (wording, row['text'], row.get('capability_id')))
                label = match_requirement_to_candidate(requirement=requirement(row['text']),
                                                       candidate_evidence_text=wording)['label']
                self.assertEqual(label, expected)

    @unittest.skipUnless(ACTIVE, 'set the opt-in native recognition policy')
    def test_frozen_library_attestation_is_scoped_and_does_not_credit_actual_docx(self):
        import json
        from hashlib import sha256
        from unittest.mock import patch
        from database.evidence_attestation_manager import POLICY
        from tailoring.owned_recognition_selection import approved_library, library_scope

        profile = {'project_id': 'owned', 'evidence_records': [
            {'evidence_id': 'library', 'source': 'evidence_library', 'kind': 'bullet', 'text': OWNED},
        ]}
        snapshot = json.dumps({'format': 'verified-project-evidence-v1', 'attestation_policy': POLICY,
                               'applicant_scope': 'application:9', 'records': [
                                   {**profile['evidence_records'][0], 'project_id': 'owned',
                                    'verification_status': 'verified', 'verification_reference': 'fixture-review'},
                               ]}).encode()
        settings = {'JOB_AI_HELPER_OWNED_LIBRARY_EXPORT': 'isolated-fixture.json',
                    'JOB_AI_HELPER_OWNED_LIBRARY_APPLICATION_ID': '9',
                    'JOB_AI_HELPER_OWNED_LIBRARY_SHA256': sha256(snapshot).hexdigest()}
        with patch.dict('os.environ', settings), patch('pathlib.Path.read_bytes', return_value=snapshot):
            binding = approved_library(9)
            self.assertIsNone(approved_library(10))
        def rank():
            return _deterministic_family_match(requirement=requirement(FULLSTACK),
                                                candidate={}, project_profile=profile)[0]
        self.assertEqual(rank(), 'none')
        with library_scope(binding):
            self.assertEqual(rank(), 'direct')
            self.assertTrue(all(row['match_label'] == 'none' for row in actual([('Project', [CI])])['canonical_requirements']))
        self.assertEqual(rank(), 'none')

    @unittest.skipUnless(ACTIVE, 'set the opt-in native recognition policy')
    def test_actual_and_rank_require_same_project_composite(self):
        rows = [{'evidence_id': str(i), 'source': 'resume', 'kind': 'bullet', 'text': wording}
                for i, wording in enumerate((FRONT, BACK, BRIDGE))]
        labelled, ids, _, _ = _deterministic_family_match(
            requirement=requirement(FULLSTACK), candidate={}, project_profile={'project_id': 'owned', 'evidence_records': rows},
        )
        self.assertEqual((labelled, ids), ('direct', ['0', '1', '2']))
        from tailoring.stable_tailoring_ranking import build_bullet_evidence_priorities
        priorities = build_bullet_evidence_priorities(bullets=[FRONT, BACK, BRIDGE], ranking_row={
            'requirement_matches': [{'requirement_id': 'full', 'requirement_text': FULLSTACK,
                                     'capability_id': 'fullstack.integration', 'importance': 'core',
                                     'coverage_points': 36, 'match_label': 'direct', 'source': 'owned_recognition'}],
        })
        self.assertEqual([row['evidence_value'] for row in priorities], [19.8, 19.8, 19.8])
        together = actual([('HelpDesk', [FRONT, BACK, BRIDGE])])
        apart = actual([('HelpDesk', [FRONT, BRIDGE]), ('Payroll', [BACK])])
        for report, expected in ((together, 'direct'), (apart, 'transferable')):
            row = next(r for r in report['canonical_requirements'] if r['text'] == FULLSTACK)
            self.assertEqual(row['match_label'], expected)
        self.assertEqual(match_requirement_to_candidate(requirement=requirement(FULLSTACK),
                                                        candidate_evidence_text=BRIDGE)['label'], 'transferable')
