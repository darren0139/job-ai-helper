"""Read-only B2.24c qualification coverage for a verified evidence packet."""
from hashlib import sha256
from io import BytesIO

from analysis_stability import qualification_first_v3 as v3
from analysis_stability.qualification_first_v1 import HARD_LANES, jd_sha256, project_rows
from analysis_stability.stable_evidence_scoring import (
    IMPORTANCE_WEIGHTS, MATCH_VALUES, SCORING_VERSION, requirement_is_score_eligible,
)
from parse import read_resume_docx
from tailoring.document_grounded_analysis import validate_document_report
from tailoring.job_match_ab_analysis import current_ab_identity
from tailoring.phase6d_ranking_adapter import match_requirement_to_candidate
from tailoring.verified_project_evidence_v1 import read_project_evidence, verified_library_evidence

POLICY = 'b224c-verified-evidence-potential-v1-development'


def _words(text):
    return ' '.join(text.casefold().split())


def _best(row, evidence):
    observations = []
    for source in evidence:
        match = match_requirement_to_candidate(requirement=row, candidate_evidence_text=source.text)
        label = match.get('label')
        if label in MATCH_VALUES and MATCH_VALUES[label] > 0:
            observations.append((label, source.evidence_id))
    return max(observations, key=lambda item: MATCH_VALUES[item[0]], default=('none', None))


def _gap_fact(fact, digest, rid, applicant):
    return (isinstance(fact, dict) and fact.get('jd_sha256') == digest
            and fact.get('requirement_id') == rid and fact.get('applicant_scope') == applicant
            and fact.get('meets') is False
            and fact.get('source') in ('applicant_declaration', 'verified_document')
            and bool(fact.get('verification_reference')))


def calculate_potential(*, applicant_scope, base_report, base_docx, base_docx_sha256,
                        project_titles, qualification_scope, library_snapshot, library_sha256,
                        confirmed_gaps=None):
    """Report a union of verified witnesses before any one-page constraint."""
    authority = validate_document_report(base_report)
    stable = base_report['stable_analysis']
    jd = base_report['raw_jd_text']
    jd_digest = jd_sha256(jd)
    if (not applicant_scope or authority['jd_text_sha256'] != jd_digest
            or authority['identity'] != current_ab_identity(jd)
            or stable['scoring_version'] != SCORING_VERSION
            or sha256(base_docx).hexdigest() != base_docx_sha256):
        raise ValueError('Exact current Base and JD authority are required')
    resume = read_resume_docx(BytesIO(base_docx), preserve_complete_text=True)
    if resume != base_report['raw_resume_text']:
        raise ValueError('Base DOCX readback differs from the sealed document analysis')
    base = read_project_evidence(base_docx, expected_sha256=base_docx_sha256, project_titles=project_titles)
    library = verified_library_evidence(library_snapshot, expected_sha256=library_sha256,
                                        project_ids=set(project_titles), applicant_scope=applicant_scope)
    omitted = [item for item in library if _words(item.text) not in _words(resume)]
    projection = v3.project_rows if qualification_scope['policy'] == v3.POLICY else project_rows
    rows = projection(stable['canonical_requirements'], jd, qualification_scope)

    details = []
    total = current = potential = 0.0
    for row in rows:
        rid = row['requirement_id']
        if qualification_scope['decisions'][rid]['blocking']:
            details.append({'requirement_id': rid, 'classification': 'unresolved', 'state': 'classification_unresolved'})
            continue
        if row['importance'] not in HARD_LANES or not requirement_is_score_eligible(row):
            continue
        weight = IMPORTANCE_WEIGHTS[row['importance']] * row['group_weight_fraction']
        native = row['match_label']
        best_visible, visible_id = _best(row, base)
        best_omitted, omitted_id = _best(row, omitted)
        visible_gain = MATCH_VALUES[best_visible] > MATCH_VALUES[native]
        omitted_gain = MATCH_VALUES[best_omitted] > max(MATCH_VALUES[native], MATCH_VALUES[best_visible])
        best = max(MATCH_VALUES[label] for label in (native, best_visible, best_omitted))
        gap = _gap_fact((confirmed_gaps or {}).get(rid), jd_digest, rid, applicant_scope)
        total += weight
        current += weight * MATCH_VALUES[native]
        potential += weight * best
        if gap:
            state = 'gap_evidence_conflict' if best else 'confirmed_applicant_gap'
        elif omitted_gain:
            state = 'verified_omitted_evidence'
        elif visible_gain:
            state = 'visible_unrecognized_evidence'
        elif best:
            state = 'visible_native_evidence'
        else:
            state = 'no_verified_evidence'
        details.append({
            'requirement_id': rid, 'classification': row['importance'], 'state': state,
            'native_label': native, 'visible_candidate_label': best_visible, 'visible_evidence_id': visible_id,
            'omitted_candidate_label': best_omitted, 'omitted_evidence_id': omitted_id,
            'visible_unrecognized': visible_gain, 'verified_omitted_evidence': omitted_id is not None,
            'verified_omitted_improvement': omitted_gain,
            'available_units': weight,
        })
    ready = total and not any(row['classification'] == 'unresolved' or row['state'] == 'gap_evidence_conflict'
                              for row in details)
    return {'policy': POLICY, 'scope_sha256': qualification_scope['scope_sha256'], 'scoring_version': SCORING_VERSION,
            'jd_sha256': jd_digest, 'base_docx_sha256': base_docx_sha256, 'library_sha256': library_sha256,
            'coverage_scope': 'verified_evidence_packet_before_fitting',
            'native_qualification_coverage': round(100 * current / total, 4) if ready else None,
            'document_and_evidence_packet_potential': round(100 * potential / total, 4) if ready else None,
            'available_units': round(total, 6), 'requirements': details}
