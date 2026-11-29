"""Append-only Evidence Library verification for one applicant and project scope."""
from hashlib import sha256
import json
import re

POLICY = 'verified-library-attestation-v1'
_HEX_DIGEST = re.compile(r'[0-9a-f]{64}')


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('Evidence ownership, exact wording, and reviewer references must be present')
    return value


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def _hash(value):
    return sha256(_json(value)).hexdigest()


def _record(applicant, row):
    required = {key: _text(row.get(key)) for key in ('evidence_id', 'project_id', 'kind', 'text')}
    if row.get('applicant_scope') != applicant:
        raise ValueError('Evidence belongs to a different applicant scope')
    if required['kind'] not in ('bullet', 'impact'):
        raise ValueError('Attestation requires an exact factual bullet or impact')
    origin = row.get('origin')
    if origin == 'original_fact':
        source = _text(row.get('source_reference'))
        sha = _text(row.get('source_sha256'))
        if not _HEX_DIGEST.fullmatch(sha):
            raise ValueError('Original factual source must carry a SHA-256')
        lineage = {'source_reference': source, 'source_sha256': sha}
    elif origin == 'ai_derived':
        references = row.get('fact_ids')
        if (not isinstance(references, list) or not references
                or any(not isinstance(item, str) or not item for item in references)
                or len(references) != len(set(references))):
            raise ValueError('Derived wording must list unique underlying fact IDs')
        lineage = {'fact_ids': sorted(references)}
    else:
        raise ValueError('Evidence origin must identify original fact or derived wording')
    return {**required, 'applicant_scope': applicant, 'origin': origin, **lineage}


def _records(records, applicant):
    parsed = {}
    for row in records:
        item = _record(applicant, row)
        if item['evidence_id'] in parsed:
            raise ValueError('Current evidence IDs must be unique per applicant')
        parsed[item['evidence_id']] = item
    return parsed


def _init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS evidence_library_attestation (
        attestation_id TEXT PRIMARY KEY, applicant_scope TEXT NOT NULL, evidence_id TEXT NOT NULL,
        version_sha256 TEXT NOT NULL, reviewer TEXT NOT NULL, reviewer_role TEXT NOT NULL,
        record_json TEXT NOT NULL, revoked_id TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")


def _reviewed(db, applicant):
    rows = db.execute("SELECT attestation_id, version_sha256, revoked_id FROM evidence_library_attestation "
                      "WHERE applicant_scope=? ORDER BY rowid", (applicant,)).fetchall()
    revoked = {r[2] for r in rows if r[2]}
    return {version: identity for identity, version, revocation in rows
            if not revocation and identity not in revoked}


def _current_version(record, items, source_hashes):
    if record['origin'] == 'original_fact':
        return _hash(record) if source_hashes.get(record['source_reference']) == record['source_sha256'] else None
    facts = [items.get(key) for key in record['fact_ids']]
    if any(not f or f['origin'] != 'original_fact' or f['project_id'] != record['project_id'] for f in facts):
        return None
    versions = [_current_version(fact, items, source_hashes) for fact in facts]
    if not all(versions):
        return None
    return _hash({**record, 'fact_versions': versions})


def _version_valid(record, versions, reviewed):
    own = versions[record['evidence_id']]
    return bool(own in reviewed and (record['origin'] != 'ai_derived'
                or all(versions[key] in reviewed for key in record['fact_ids'])))


def review_status(db, *, applicant_scope, records, source_hashes):
    """List existing, stale and pending evidence without creating or writing a table."""
    items = _records(records, _text(applicant_scope))
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='evidence_library_attestation'").fetchone()
    prior = _reviewed(db, applicant_scope) if exists else {}
    versions = {key: _current_version(record, items, source_hashes) for key, record in items.items()}
    return {key: {
        'evidence_id': key, 'project_id': record['project_id'], 'content_fingerprint': versions[key],
        'review_state': ('verified' if _version_valid(record, versions, prior) else
                         'stale_source_or_lineage' if versions[key] is None else 'pending_review'),
        'verification_reference': prior.get(versions[key]),
    } for key, record in items.items()}


def confirm_batch(db, *, applicant_scope, records, source_hashes, approved_fingerprints, reviewer, reviewer_role):
    """Atomically confirm exact reviewed versions, including derived factual relationships."""
    applicant = _text(applicant_scope)
    actor = _text(reviewer)
    if reviewer_role not in ('applicant', 'reviewer'):
        raise ValueError('Explicit applicant or reviewer confirmation is required')
    items = _records(records, applicant)
    current = {key: _current_version(record, items, source_hashes) for key, record in items.items()}
    for key, expected in approved_fingerprints.items():
        if key not in current or current[key] is None or current[key] != expected:
            raise ValueError('Reviewed content or source lineage changed')
    with db:
        _init(db)
        prior = _reviewed(db, applicant)
        accepted = set(prior) | set(approved_fingerprints.values())
        for key in approved_fingerprints:
            if not _version_valid(items[key], current, accepted):
                raise ValueError('Derived wording requires verified current underlying facts')
        for key, version in approved_fingerprints.items():
            if version in prior:
                continue
            # Include the next immutable event index so re-confirming previously
            # revoked evidence creates its own subsequent confirmation.
            index = db.execute('SELECT count(*) FROM evidence_library_attestation WHERE applicant_scope=?',
                               (applicant,)).fetchone()[0]
            identity = _hash([POLICY, applicant, version, actor, reviewer_role, index])
            db.execute("INSERT INTO evidence_library_attestation "
                       "(attestation_id,applicant_scope,evidence_id,version_sha256,reviewer,reviewer_role,record_json) "
                       "VALUES (?,?,?,?,?,?,?)",
                       (identity, applicant, key, version, actor, reviewer_role, _json(items[key]).decode()))
    return review_status(db, applicant_scope=applicant, records=records, source_hashes=source_hashes)


def revoke(db, *, applicant_scope, attestation_id, reviewer, reason):
    """Record an explicit revocation without rewriting the confirmation event."""
    with db:
        row = db.execute("SELECT evidence_id,version_sha256 FROM evidence_library_attestation "
                         "WHERE applicant_scope=? AND attestation_id=? AND revoked_id IS NULL",
                         (_text(applicant_scope), _text(attestation_id))).fetchone()
        if not row:
            raise ValueError('Unknown attestation in this applicant scope')
        identity = _hash([POLICY, applicant_scope, attestation_id, _text(reviewer), _text(reason)])
        db.execute("INSERT OR IGNORE INTO evidence_library_attestation "
                   "(attestation_id,applicant_scope,evidence_id,version_sha256,reviewer,reviewer_role,record_json,revoked_id) "
                   "VALUES (?,?,?,?,?,?,?,?)",
                   (identity, applicant_scope, row[0], row[1], reviewer, 'revocation',
                    _json({'reason': reason}).decode(), attestation_id))


def export_verified(db, *, applicant_scope, records, source_hashes):
    """Produce the existing byte-pinned B2.24c verified-project export."""
    statuses = review_status(db, applicant_scope=applicant_scope, records=records, source_hashes=source_hashes)
    accepted = []
    for row in records:
        status = statuses[row['evidence_id']]
        if status['review_state'] == 'verified':
            accepted.append({**_record(applicant_scope, row), 'verification_status': 'verified',
                             'verification_reference': status['verification_reference'],
                             'content_fingerprint': status['content_fingerprint']})
    raw = _json({'format': 'verified-project-evidence-v1', 'attestation_policy': POLICY,
                 'applicant_scope': applicant_scope, 'records': sorted(accepted, key=lambda x: x['evidence_id'])})
    return raw, sha256(raw).hexdigest()
