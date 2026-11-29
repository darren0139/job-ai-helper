"""Attestation lifecycle and B2.24c export integration."""
from copy import deepcopy
import json
import sqlite3
import unittest
from unittest.mock import patch

from database.evidence_attestation_manager import confirm_batch, export_verified, review_status, revoke
from tailoring.qualification_evidence_potential import calculate_potential
from tailoring.verified_project_evidence_v1 import verified_library_evidence
from tests.test_b224_evidence_potential import packet


class EvidenceAttestationTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.app = 'fixture-applicant'
        self.source = {'signed-project-source': 'a' * 64}
        self.fact = {'applicant_scope': self.app, 'project_id': 'archive', 'evidence_id': 'fact',
                     'kind': 'bullet', 'origin': 'original_fact', 'text': 'Built Go data pipelines.',
                     'source_reference': 'signed-project-source', 'source_sha256': 'a' * 64}
        self.derived = {'applicant_scope': self.app, 'project_id': 'archive', 'evidence_id': 'derived',
                        'kind': 'impact', 'origin': 'ai_derived', 'text': 'Implemented Go ingestion.',
                        'fact_ids': ['fact']}

    def status(self, rows, sources=None):
        return review_status(self.db, applicant_scope=self.app, records=rows, source_hashes=sources or self.source)

    def confirm(self, rows, keys):
        planned = self.status(rows)
        return confirm_batch(self.db, applicant_scope=self.app, records=rows, source_hashes=self.source,
                             approved_fingerprints={key: planned[key]['content_fingerprint'] for key in keys},
                             reviewer='applicant-confirmation-fixture', reviewer_role='applicant')

    def test_bulk_confirmation_and_idempotence_with_explicit_derived_review(self):
        rows = [self.derived, self.fact]
        self.assertEqual(self.status(rows)['fact']['review_state'], 'pending_review')
        self.assertIsNone(self.db.execute("SELECT name FROM sqlite_master").fetchone())
        with self.assertRaisesRegex(ValueError, 'verified current underlying facts'):
            self.confirm(rows, ['derived'])
        confirmed = self.confirm(rows, ['derived', 'fact'])
        self.assertEqual(self.confirm(rows, ['derived', 'fact']), confirmed)
        self.assertEqual(self.db.execute('SELECT count(*) FROM evidence_library_attestation').fetchone()[0], 2)
        raw, digest = export_verified(self.db, applicant_scope=self.app, records=rows, source_hashes=self.source)
        admitted = verified_library_evidence(raw, expected_sha256=digest, project_ids={'archive'},
                                             applicant_scope=self.app)
        self.assertEqual({r.evidence_id for r in admitted}, {'fact', 'derived'})

    def test_content_source_and_reviewer_revocation_invalidate_child(self):
        rows = [deepcopy(self.derived), self.fact]
        tracked = self.confirm(rows, ['fact', 'derived'])
        stale = self.status(rows, {'signed-project-source': 'b' * 64})
        self.assertEqual({r['review_state'] for r in stale.values()}, {'stale_source_or_lineage'})
        edited = [self.derived, {**self.fact, 'text': 'Built five Go data pipelines.'}]
        self.assertEqual({r['review_state'] for r in self.status(edited).values()}, {'pending_review'})
        rephrased = [{**self.derived, 'text': 'Led development of the Go ingestion platform.'}, self.fact]
        self.assertEqual(self.status(rephrased)['derived']['review_state'], 'pending_review')
        revoke(self.db, applicant_scope=self.app, attestation_id=tracked['fact']['verification_reference'],
               reviewer='reviewer-fixture', reason='Withdraw factual confirmation')
        self.assertEqual({r['review_state'] for r in self.status(rows).values()}, {'pending_review'})

    def test_cross_project_and_cross_applicant_attestations_are_refused(self):
        foreign = {**self.fact, 'applicant_scope': 'another-applicant'}
        with self.assertRaisesRegex(ValueError, 'different applicant'):
            self.status([foreign])
        foreign_project = {**self.fact, 'project_id': 'different-project'}
        self.assertEqual(self.status([self.derived, foreign_project])['derived']['review_state'],
                         'stale_source_or_lineage')
        reviewed = self.status([self.fact])['fact']['content_fingerprint']
        with self.assertRaisesRegex(ValueError, 'changed'):
            confirm_batch(self.db, applicant_scope=self.app, records=[{**self.fact, 'text': 'Changed'}],
                          source_hashes=self.source, approved_fingerprints={'fact': reviewed},
                          reviewer='reviewer-fixture', reviewer_role='reviewer')

    def test_attested_omitted_records_reach_evidence_potential(self):
        args, ids = packet('Qualifications\n- Experience with Go.')
        self.confirm([self.fact], ['fact'])
        raw, digest = export_verified(self.db, applicant_scope=self.app, records=[self.fact],
                                      source_hashes=self.source)
        self.assertEqual(json.loads(raw)['records'][0]['verification_status'], 'verified')
        with patch('tailoring.qualification_evidence_potential.match_requirement_to_candidate',
                   side_effect=lambda *, requirement, candidate_evidence_text: {
                       'label': 'direct' if 'Go' in candidate_evidence_text else 'none'}):
            result = calculate_potential(**{**args, 'library_snapshot': raw, 'library_sha256': digest})
        self.assertEqual(result['requirements'][0]['requirement_id'], ids['Experience with Go'])
        self.assertEqual(result['requirements'][0]['state'], 'verified_omitted_evidence')
        self.assertEqual(result['document_and_evidence_packet_potential'], 100)
