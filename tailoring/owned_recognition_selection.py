"""Explicitly selected native ownership policy for validated implementation capabilities."""
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import json
from pathlib import Path
import os
import re

from tailoring.owned_application_recognition_development import Recognition, api_development, fullstack_project
from database.evidence_attestation_manager import POLICY as ATTESTATION_POLICY
from tailoring.verified_project_evidence_v1 import ProjectEvidence, verified_library_evidence

ENV = 'JOB_AI_HELPER_OWNED_RECOGNITION_POLICY'
TOKEN = 'fullstack-api-v1'
VERSION = 'v312b222d4-owned-fullstack-api-native-v1'
ACTIVE = (os.environ.get(ENV, '').strip() == TOKEN
          and os.environ.get('JOB_AI_HELPER_V312A17_NATIVE_FULLSTACK_POLICY',
                             'v312a17_fullstack_single_row').strip() == 'v312a17_fullstack_single_row')
_TARGETS = {'fullstack.integration', 'backend.api_development'}
_RANK = {'none': 0, 'transferable': 1, 'direct': 2}
_PROJECT_SOURCE = re.compile(r'resume_profile\.projects\[(\d+)\]\.bullets\[\d+\]$')
_SECTIONS = frozenset({'skills', 'technical skills', 'education', 'certifications', 'experience',
                       'professional experience', 'work experience', 'additional information'})
_BULLET = re.compile(r'^\s*(?:[•●▪‣·]\s*|-\s+)')
_CONSTRAINT = re.compile(r'\b(?:\d+\s*\+?\s*years?|using|demonstrated proficiency in|must include)\b')


_VERIFIED_LIBRARY = ContextVar('owned_project_verified_library', default=())


def approved_library(application_id):
    """Open one explicitly bound, immutable attestation export for an isolated run."""
    configured = os.environ.get('JOB_AI_HELPER_OWNED_LIBRARY_EXPORT')
    if not ACTIVE or not configured:
        return None
    if os.environ.get('JOB_AI_HELPER_OWNED_LIBRARY_APPLICATION_ID') != str(application_id):
        return None
    expected = os.environ.get('JOB_AI_HELPER_OWNED_LIBRARY_SHA256')
    content = Path(configured).read_bytes()
    if sha256(content).hexdigest() != expected:
        raise ValueError('Approved Evidence Library export differs from its pinned identity')
    header = json.loads(content)
    if header.get('attestation_policy') != ATTESTATION_POLICY:
        raise ValueError('A review-backed Evidence Library export is required')
    records = verified_library_evidence(content, expected_sha256=expected,
                                        project_ids={row['project_id'] for row in header['records']},
                                        applicant_scope=f'application:{application_id}')
    return expected, records


@contextmanager
def library_scope(binding):
    scope = _VERIFIED_LIBRARY.set(binding[1] if binding else ())
    try:
        yield
    finally:
        _VERIFIED_LIBRARY.reset(scope)


def target(requirement, known=None):
    if not ACTIVE or requirement.get('explicit_only_requirement') or requirement.get('score_eligible') is False:
        return None
    wording = ' '.join(str(requirement.get('text') or '').casefold().split())
    if _CONSTRAINT.search(wording) or ';' in wording:
        return None
    capability = known or requirement.get('capability_id')
    if not capability:
        from tailoring.capability_taxonomy import classify_requirement_record
        capability = (classify_requirement_record(requirement) or {}).get('capability_id')
    return capability if capability in _TARGETS else None


def observe(capability, project_id, records):
    if capability == 'fullstack.integration':
        return fullstack_project(project_id, records)
    hits = [(api_development(row.text), row.evidence_id)
            for row in records if row.project_id == project_id]
    if not hits:
        return Recognition('none')
    label, evidence_id = max(hits, key=lambda x: _RANK[x[0]])
    return Recognition(label, (evidence_id,) if label != 'none' else ())


def wording_label(capability, text):
    evidence = ProjectEvidence('wording', 'single', text, 'resume', 'bullet', '')
    return observe(capability, 'single', (evidence,)).label


def project_records(project):
    """Ranking uses exact source records. Verified Library data require a separate attestation."""
    pid = project['project_id']
    approved = {(r.kind, r.text): r for r in _VERIFIED_LIBRARY.get() if r.project_id == pid}
    result = []
    for row in project.get('evidence_records', ()):
        if row['kind'] not in ('bullet', 'impact'):
            continue
        witness = approved.get((row['kind'], row['text'])) if row['source'] == 'evidence_library' else None
        if row['source'] == 'resume' or witness is not None:
            result.append(ProjectEvidence(row['evidence_id'], pid, row['text'], row['source'], row['kind'],
                                          witness.source_sha256 if witness else ''))
    return tuple(result)


def _key(value):
    return ' '.join(value.casefold().split())


def _document_project_lines(raw, titles):
    """Match exact heading ownership in unmodified paragraph text."""
    normalized_titles = {key: _key(title) for key, title in titles.items() if title}
    if len(set(normalized_titles.values())) != len(normalized_titles):
        return {}
    grouped, duplicate = {}, set()
    current, in_projects = None, False
    for line in raw.splitlines():
        stripped = line.strip()
        normalized = _key(stripped)
        if normalized == 'projects':
            if in_projects or grouped:
                return {}
            in_projects = True
            continue
        if normalized in _SECTIONS:
            in_projects = False
            current = None
            continue
        if not in_projects or not normalized:
            continue
        heading = _key(re.split(r'\t|\s+\|\s+', stripped, maxsplit=1)[0])
        matches = [key for key, value in normalized_titles.items() if value == heading]
        if len(matches) == 1:
            current = matches[0]
            if current in grouped:
                duplicate.add(current)
            grouped.setdefault(current, set())
        elif current is not None:
            grouped[current].add(_key(_BULLET.sub('', stripped)))
    return {key: values for key, values in grouped.items() if key not in duplicate}


def apply_native(rows, evidence_index, profile, raw):
    """Reconcile target rows only against physically owned project paragraphs."""
    if not ACTIVE:
        return []
    from analysis_stability.stable_evidence_scoring import MATCH_VALUES

    projects = (profile or {}).get('projects') or ()
    titles = {i: str(row.get('title') or '') for i, row in enumerate(projects) if isinstance(row, dict)}
    visible = _document_project_lines(raw, titles)
    digest = sha256(raw.encode()).hexdigest()
    grouped, evidence_by_id = {}, {}
    for item in evidence_index:
        witness = _PROJECT_SOURCE.fullmatch(item['source'])
        if not witness:
            continue
        index = int(witness.group(1))
        if _key(item['text']) not in visible.get(index, ()):
            continue
        pid = str(index)
        evidence_by_id[item['evidence_id']] = item
        grouped.setdefault(pid, []).append(
            ProjectEvidence(item['evidence_id'], pid, item['text'], 'resume', 'bullet', digest))
    audit = []
    for row in rows:
        capability = target(row)
        if capability is None or row.get('evidence_eligible') is False:
            continue
        hits = [observe(capability, pid, items) for pid, items in grouped.items()]
        winner = max(hits, key=lambda hit: _RANK[hit.label], default=Recognition('none'))
        # When exact project ownership cannot be established, require a fresh
        # source instead of filling the gap with generic technology matches.
        prior = row['match_label']
        selected = [{**evidence_by_id[key], 'reason': VERSION} for key in winner.evidence_ids]
        row.update(match_label=winner.label, match_value=MATCH_VALUES[winner.label],
                   evidence_strength={'none': 0, 'transferable': 3, 'direct': 5}[winner.label],
                   match_source=VERSION, evidence=selected)
        audit.append({'requirement_id': row['requirement_id'], 'capability_id': capability,
                      'prior_match_label': prior, 'label': winner.label,
                      'evidence_ids': list(winner.evidence_ids)})
    return audit
