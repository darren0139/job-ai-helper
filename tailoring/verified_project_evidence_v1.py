"""Owned project wording from exact readback or an explicitly verified library snapshot."""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json

from tailoring.phase9f_final_evidence_comparison_v2_4 import _read_exact_docx_bullets


@dataclass(frozen=True)
class ProjectEvidence:
    evidence_id: str
    project_id: str
    text: str
    source: str
    kind: str
    source_sha256: str


def read_project_evidence(content, *, expected_sha256, project_titles):
    digest = sha256(content).hexdigest()
    if digest != expected_sha256:
        raise ValueError('Exact owned DOCX bytes differ')
    if (not project_titles or any(not key or not title for key, title in project_titles.items())
            or len(set(project_titles.values())) != len(project_titles)):
        raise ValueError('Unique resolved project ownership is required')
    wordings, reason = _read_exact_docx_bullets(BytesIO(content), list(project_titles.values()), present_only=True)
    if reason:
        raise ValueError(reason)
    return tuple(ProjectEvidence(f'{digest}:{project}:{index}', project, text, 'resume', 'bullet', digest)
                 for project, title in project_titles.items()
                 for index, text in enumerate(wordings.get(title, ())) if text)


def verified_library_evidence(snapshot, *, expected_sha256, project_ids, applicant_scope=None):
    """Read a byte-pinned verification export, including per-record attestations."""
    digest = sha256(snapshot).hexdigest()
    if digest != expected_sha256:
        raise ValueError('Verified Evidence Library snapshot changed')
    body = json.loads(snapshot)
    if (body.get('format') != 'verified-project-evidence-v1' or not body.get('applicant_scope')
            or (applicant_scope is not None and body['applicant_scope'] != applicant_scope)):
        raise ValueError('Verified applicant evidence snapshot is required')
    out, seen = [], set()
    for row in body['records']:
        key = row['evidence_id']
        text = row['text']
        if not isinstance(key, str) or not key or key in seen:
            raise ValueError('Evidence snapshot IDs must be unique and present')
        seen.add(key)
        if (row.get('verification_status') != 'verified' or not row.get('verification_reference')
                or row['project_id'] not in project_ids or row['kind'] not in ('bullet', 'impact')
                or not isinstance(text, str) or not text.strip()):
            continue
        out.append(ProjectEvidence(key, row['project_id'], text, 'evidence_library', row['kind'], digest))
    return tuple(out)
