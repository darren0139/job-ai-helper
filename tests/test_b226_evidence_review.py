"""Exact-file and lineage controls for the bulk Evidence Library review."""
from hashlib import sha256
from io import BytesIO
import json
import sqlite3
import unittest
from zipfile import ZipFile

from database import evidence_attestation_manager
from tailoring.evidence_attestation_ui import load_review_packet


def packet(source, archive_content, *, supplied=None):
    applicant = 'application:22'
    original = {'applicant_scope': applicant, 'project_id': 'owned-app', 'evidence_id': 'original',
                'text': 'Built an API client for the owned app.', 'kind': 'bullet',
                'origin': 'original_fact', 'source_reference': source, 'source_sha256': sha256(b'original').hexdigest()}
    derived = {'applicant_scope': applicant, 'project_id': 'owned-app', 'evidence_id': 'derived',
               'text': 'Implemented the owned app API client.', 'kind': 'bullet',
               'origin': 'ai_derived', 'fact_ids': ['original']}
    manifest = json.dumps({'applicant_scope': applicant, 'records': supplied or [original, derived]}).encode()
    file = BytesIO()
    with ZipFile(file, 'w') as stream:
        stream.writestr(source, archive_content)
    return manifest, file.getvalue()


class EvidenceReviewPacketTests(unittest.TestCase):
    def test_exact_source_enables_explicit_batch_and_complete_export(self):
        applicant, records, _, hashes = load_review_packet(*packet('sources/notes.txt', b'original'))
        args = {'applicant_scope': applicant, 'records': records, 'source_hashes': hashes}
        with sqlite3.connect(':memory:') as db:
            before = evidence_attestation_manager.review_status(db, **args)
            self.assertEqual({row['review_state'] for row in before.values()}, {'pending_review'})
            stored = evidence_attestation_manager.confirm_batch(
                db, **args, reviewer='Example Applicant', reviewer_role='applicant',
                approved_fingerprints={key: row['content_fingerprint'] for key, row in before.items()},
            )
            self.assertEqual({row['review_state'] for row in stored.values()}, {'verified'})
            data, digest = evidence_attestation_manager.export_verified(db, **args)
            self.assertEqual(sha256(data).hexdigest(), digest)
            self.assertEqual(len(json.loads(data)['records']), 2)

    def test_changed_source_never_uses_the_claimed_manifest_digest(self):
        applicant, records, _, hashes = load_review_packet(*packet('notes.txt', b'changed'))
        with sqlite3.connect(':memory:') as db:
            states = evidence_attestation_manager.review_status(
                db, applicant_scope=applicant, records=records, source_hashes=hashes)
        self.assertEqual({row['review_state'] for row in states.values()}, {'stale_source_or_lineage'})

    def test_unsafe_source_member_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'relative archive paths'):
            load_review_packet(*packet('../notes.txt', b'original'))
