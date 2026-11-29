"""B2.24c read-only verified-packet coverage controls."""
from hashlib import sha256
from io import BytesIO
import json
import unittest
from unittest.mock import patch

from docx import Document

from analysis_stability.qualification_first_v3 import build_scope
from parse import read_resume_docx
from tailoring.document_grounded_analysis import analyze_actual_resume_against_jd, seal_document_report
from tailoring.qualification_evidence_potential import calculate_potential


def packet(jd):
    doc = Document()
    doc.add_paragraph('Registered test applicant and archived professional project evidence.')
    doc.add_paragraph('PROJECTS')
    doc.add_paragraph('Inventory')
    doc.add_paragraph('Built Python automation for inventory reconciliation and reporting with repeatable outputs.',
                      style='List Bullet')
    doc.add_paragraph('Built memory-safe command line utilities with borrow checking and Cargo packages.',
                      style='List Bullet')
    doc.add_paragraph('SKILLS')
    doc.add_paragraph('Documentation, inventory reconciliation, and validation of reporting inputs.')
    stream = BytesIO()
    doc.save(stream)
    content = stream.getvalue()
    report = analyze_actual_resume_against_jd(
        jd_text=jd, jd_profile={}, resume_profile={},
        resume_text=read_resume_docx(BytesIO(content), preserve_complete_text=True),
    )
    report['meta'] = {'document_analysis': report.pop('document_analysis')}
    seal_document_report(report)
    scope = build_scope(report['stable_analysis']['canonical_requirements'], jd)
    verified = {'kind': 'bullet', 'project_id': 'inventory', 'verification_reference': 'fact-review-1',
                'verification_status': 'verified'}
    library = json.dumps({
        'format': 'verified-project-evidence-v1', 'applicant_scope': 'fixture-applicant',
        'records': [
            {**verified, 'project_id': 'archive', 'evidence_id': 'go', 'text': 'Built Go data pipelines.'},
            {**verified, 'evidence_id': 'php', 'text': 'Built PHP software.', 'verification_status': 'draft'},
        ],
    }).encode()
    ids = {row['text']: row['requirement_id'] for row in report['stable_analysis']['canonical_requirements']}
    return {'applicant_scope': 'fixture-applicant', 'base_report': report, 'base_docx': content,
            'base_docx_sha256': sha256(content).hexdigest(), 'project_titles': {'inventory': 'Inventory', 'archive': 'Archived Work'},
            'qualification_scope': scope, 'library_snapshot': library, 'library_sha256': sha256(library).hexdigest()}, ids


class EvidencePotentialTests(unittest.TestCase):
    def test_disjoint_authority_channels_and_missing_capability(self):
        jd = ('Qualifications\n- Experience with Python.\n- Experience with Go.\n'
              '- Experience with Rust.\n- Experience with Scala.\n- Experience with PHP.')
        args, ids = packet(jd)

        def governed(*, requirement, candidate_evidence_text):
            # Controlled matcher responses isolate the packet calculation from the
            # independent recognition implementation and its existing regression suite.
            language = requirement['text'].split()[-1]
            visible = language in candidate_evidence_text or (language == 'Rust' and 'borrow checking' in candidate_evidence_text)
            return {'label': 'direct' if visible else 'none'}

        rid = ids['Experience with Scala']
        fact = {rid: {'requirement_id': rid, 'jd_sha256': args['qualification_scope']['jd_sha256'],
                      'applicant_scope': 'fixture-applicant', 'verification_reference': 'manual-record-1',
                      'source': 'applicant_declaration', 'meets': False}}
        with patch('tailoring.qualification_evidence_potential.match_requirement_to_candidate', side_effect=governed):
            measured = calculate_potential(**args, confirmed_gaps=fact)
        states = {row['requirement_id']: row['state'] for row in measured['requirements']}
        self.assertEqual(states[ids['Experience with Python']], 'visible_native_evidence')
        self.assertEqual(states[ids['Experience with Go']], 'verified_omitted_evidence')
        self.assertEqual(states[ids['Experience with Rust']], 'visible_unrecognized_evidence')
        self.assertEqual(states[rid], 'confirmed_applicant_gap')
        self.assertEqual(states[ids['Experience with PHP']], 'no_verified_evidence')
        self.assertGreater(measured['document_and_evidence_packet_potential'],
                           measured['native_qualification_coverage'])
        self.assertEqual(measured['coverage_scope'], 'verified_evidence_packet_before_fitting')

    def test_unresolved_scope_withholds_aggregate_and_cross_applicant_snapshot_fails(self):
        jd = ('Qualifications\n- Experience with Python.\n'
              '- 3+ years of experience (5+ years for Senior role).')
        args, _ = packet(jd)
        result = calculate_potential(**args)
        self.assertIsNone(result['document_and_evidence_packet_potential'])
        self.assertIn('classification_unresolved', {row['state'] for row in result['requirements']})
        with self.assertRaisesRegex(ValueError, 'Verified applicant'):
            calculate_potential(**{**args, 'applicant_scope': 'another-person'})
        with self.assertRaisesRegex(ValueError, 'Base and JD'):
            calculate_potential(**{**args, 'base_docx_sha256': '0' * 64})
