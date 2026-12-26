"""B2.28g candidate selection over authoritative, current native document evidence."""
from __future__ import annotations

from pathlib import Path

from analysis_stability.stable_evidence_scoring import MATCH_VALUES, requirement_is_score_eligible
from tailoring.phase9f_v37_hard_floor import HARD, compare_evidence_floor

VERSION = 'b228g-native-base-preservation-v2-b254e-content-quality'
SCORE = 'deterministic_alignment_score'
RECEIPT_KEY = 'b228_base_preservation'
APPROVAL_CHECK = 'meaningful_improvement_or_original_base'


def _observations(analysis):
    observations = {}
    seen = set()
    for row in analysis['canonical_requirements']:
        rid = row['requirement_id']
        if not isinstance(rid, str) or not rid or rid in seen:
            raise ValueError('ambiguous_requirement_identity')
        seen.add(rid)
        if not requirement_is_score_eligible(row) or row.get('evidence_eligible') is False:
            continue
        label, strength = row['match_label'], row['evidence_strength']
        if (label not in MATCH_VALUES or type(strength) is not int or not 0 <= strength <= 5
                or (label == 'none') != (strength == 0)):
            raise ValueError('invalid_native_requirement_observation')
        observations[rid] = (row['importance'], label, strength)
    return observations


def compare_native_evidence(baseline, candidate):
    """Both analyses must already be bound to the same exact JD and policy.

    Strict per-row floors avoid compensating a loss with an unrelated gain.
    With no loss, a verified label/strength gain is material at equal score.
    Counts and layout geometry are outside this decision.
    """
    try:
        if not baseline['scoring_version'] or baseline['scoring_version'] != candidate['scoring_version']:
            raise ValueError('native_scoring_policy_mismatch')
        before, after = baseline[SCORE], candidate[SCORE]
        if any(type(score) is not int or not 0 <= score <= 100 for score in (before, after)):
            raise ValueError('invalid_native_score')
        left, right = _observations(baseline), _observations(candidate)
        if not left or {k: v[0] for k, v in left.items()} != {k: v[0] for k, v in right.items()}:
            raise ValueError('canonical_requirement_scope_mismatch')
    except (KeyError, TypeError, ValueError) as exc:
        return {'status': 'unavailable', 'reason': str(exc)}

    losses, gains = [], []
    for rid, (importance, old_label, old_strength) in left.items():
        _, new_label, new_strength = right[rid]
        old = {'match_label': old_label, 'evidence_strength': old_strength}
        new = {'match_label': new_label, 'evidence_strength': new_strength}
        change = compare_evidence_floor(old, new)
        if change != 'maintained':
            (losses if change == 'regressed' else gains).append({
                'requirement_id': rid, 'importance': importance, 'before': old, 'after': new,
            })
    delta = after - before
    if any(row['importance'] in HARD for row in losses):
        status, reason = 'regressed', 'required_core_evidence_regressed'
    elif delta < 0:
        status, reason = 'regressed', 'native_job_match_regressed'
    elif losses:
        status, reason = 'regressed', 'other_requirement_evidence_regressed'
    elif delta > 0 or gains:
        status, reason = 'improved', 'higher_native_job_match' if delta > 0 else 'verified_requirement_evidence_gain'
    else:
        status, reason = 'equivalent', 'no_verified_meaningful_gain'
    return {'status': status, 'reason': reason, 'before_score': before, 'after_score': after,
            'score_delta': delta, 'gained': gains, 'lost': losses}


def compare_phase8_to_base(verification):
    return compare_native_evidence(
        (verification.get('selected_base_analysis') or {}).get('stable_analysis') or {},
        verification.get('after_stable_analysis') or {},
    )


def verified_duplicate_reduction(base_docx, candidate_docx):
    """Permit removal of repeated, identical project bullets with identical remaining text."""
    from collections import Counter
    from io import BytesIO

    from docx import Document
    from tailoring.phase9f_final_evidence_comparison_v2_4 import _is_project_bullet, _project_bullet_text

    def read(path):
        document = Document(path)
        if document.tables or document.inline_shapes:
            return None, {}
        signature, counts = [], Counter()
        project_section, block = False, 0
        for paragraph in document.paragraphs:
            text = ' '.join(paragraph.text.split())
            if not text:
                continue
            if text.casefold() == 'projects':
                project_section = True
            if text.casefold() in {'skills', 'technical skills', 'certifications', 'additional information'}:
                project_section = False
            if project_section and _is_project_bullet(paragraph):
                key = (block, _project_bullet_text(paragraph))
                counts[key] += 1
                if counts[key] == 1:
                    signature.append(('project_bullet', key))
            else:
                block += 1
                signature.append(('paragraph', text))
        return signature, counts

    try:
        before, old_counts = read(BytesIO(base_docx))
        after, new_counts = read(str(candidate_docx))
    except (OSError, ValueError, KeyError):
        return False
    return bool(before and before == after and new_counts < old_counts)


def _content_quality_fingerprint(quality):
    if not isinstance(quality, dict) or quality.get('status') == 'unavailable':
        return ''
    import json
    from hashlib import sha256
    payload = json.dumps(quality, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str)
    return sha256(payload.encode('utf-8')).hexdigest()


def assess_normal_candidate(verification, generation, *, raw_jd, base_sha256, base_docx=None):
    """Check actual-document authority independently from the decision to adopt."""
    from tailoring.phase8_auto_verification import phase8_verification_is_current
    from tailoring.phase9f_native_bonus_v312b220 import phase8_native_bonus
    from tailoring.phase9f_v361_approval_floor import assess_phase9f_approval_floor

    gid = generation.get('generation_id')
    fit = generation.get('fit_result') or {}
    if (not gid or not generation.get('application_id')
            or fit.get('generation_id') != gid or verification.get('generation_id') != gid
            or verification.get('application_id') != generation['application_id']
            or fit.get('fit_status') != 'verified_one_page' or fit.get('page_count') != 1
            or not phase8_verification_is_current(verification, generation)):
        return {'status': 'unavailable', 'reason': 'phase8_generation_or_artifact_not_current'}
    binding = phase8_native_bonus(verification, raw_jd=raw_jd, final_path=Path(fit['docx_path']),
                                  selected_base_sha256=base_sha256)
    if binding['status'] != 'verified':
        return {'status': 'unavailable', 'reason': binding.get('reason', 'native_document_binding_unavailable')}
    digest = binding['after_docx_sha256']
    comparison = compare_phase8_to_base(verification)
    floor = assess_phase9f_approval_floor(verification, generation_id=gid, docx_sha256=digest)
    unchanged = digest == base_sha256
    if not unchanged and comparison['status'] == 'equivalent' and base_docx:
        from hashlib import sha256

        if sha256(base_docx).hexdigest() == base_sha256 and verified_duplicate_reduction(base_docx, fit['docx_path']):
            comparison.update(status='improved', reason='verified_exact_duplicate_project_bullet_removed')
    quality = verification.get('b254e_content_quality') or {}
    quality_fingerprint = _content_quality_fingerprint(quality)
    content_quality_improved = (
        quality.get('status') == 'improved'
        and quality.get('base_docx_sha256') == base_sha256
        and quality.get('candidate_docx_sha256') == digest
        and quality.get('exact_project_and_skill_readback') is True
        and quality.get('regression') is False
    )
    content_quality_safe = (
        quality.get('status') in {'improved', 'equivalent'}
        and quality.get('base_docx_sha256') == base_sha256
        and quality.get('candidate_docx_sha256') == digest
        and quality.get('exact_project_and_skill_readback') is True
        and quality.get('regression') is False
    )
    meaningful = unchanged and comparison['status'] == 'equivalent'
    meaningful = meaningful or (content_quality_safe and comparison['status'] in {'equivalent', 'improved'})
    eligible = floor['ready'] and meaningful
    decision_reason = (
        'verified_content_quality_improvement_at_equivalent_job_match'
        if content_quality_improved and comparison['status'] == 'equivalent'
        else comparison['reason']
    )
    return {**comparison, 'approval_floor_ready': floor['ready'], 'approval_floor_reason': floor['reason'],
            'eligible': eligible, 'unchanged_base': unchanged,
            'decision_reason': decision_reason,
            'content_quality_improved': content_quality_improved,
            'content_quality_safe': content_quality_safe or unchanged,
            'content_quality_status': quality.get('status') or 'unavailable',
            'content_quality_fingerprint': quality_fingerprint,
            'application_id': generation['application_id'], 'generation_id': gid, 'base_docx_sha256': base_sha256,
            'candidate_docx_sha256': digest, 'jd_sha256': binding['jd_sha256'],
            'canonical_requirement_fingerprint': verification['document_analysis']['final']['canonical_requirement_fingerprint'],
            'native_identity': binding['native_identity'],
            'verification_fingerprint': verification['verification_fingerprint'],
            'verified_generation_snapshot_fingerprint': verification['verified_generation_snapshot_fingerprint']}


def bind_normal_approval_policy(verification, generation, *, raw_jd, base_sha256, base_docx=None):
    decision = assess_normal_candidate(verification, generation, raw_jd=raw_jd,
                                       base_sha256=base_sha256, base_docx=base_docx)
    verification[RECEIPT_KEY] = {'version': VERSION, **decision}
    eligible = decision.get('eligible') is True
    for flag, reasons in (('approval_ready', 'approval_readiness_reasons'),
                          ('blueprint_ready', 'blueprint_readiness_reasons')):
        verification[reasons][APPROVAL_CHECK] = eligible
        verification[flag] = verification[flag] and eligible


def recorded_approval_matches(verification, generation):
    """Read a Phase 8 decision only for the exact snapshot and actual DOCX."""
    from tailoring.phase8_auto_verification import phase8_verification_is_current

    decision = verification.get(RECEIPT_KEY) or {}
    doc = verification.get('document_analysis') or {}
    base = verification.get('starting_document_contract') or verification.get('selected_base_bonus_binding') or {}
    if decision.get('version') != VERSION or decision.get('eligible') is not True:
        return False
    expected = {
        'application_id': generation.get('application_id'),
        'generation_id': generation.get('generation_id'),
        'base_docx_sha256': base.get('selected_base_docx_sha256'),
        'candidate_docx_sha256': doc.get('final_document_sha256'),
        'jd_sha256': (doc.get('final') or {}).get('jd_text_sha256'),
        'canonical_requirement_fingerprint': (doc.get('final') or {}).get('canonical_requirement_fingerprint'),
        'native_identity': (doc.get('final') or {}).get('identity'),
        'verification_fingerprint': verification.get('verification_fingerprint'),
        'verified_generation_snapshot_fingerprint': verification.get('verified_generation_snapshot_fingerprint'),
    }
    quality = verification.get('b254e_content_quality') or {}
    if quality.get('status') != 'unavailable':
        expected['content_quality_fingerprint'] = _content_quality_fingerprint(quality)
    return (all(value and decision.get(key) == value for key, value in expected.items())
            and phase8_verification_is_current(verification, generation))


def prepare_retained_base_fit(*, source_bundle, source_path, source_artifact, decision, generation_id,
                              minimum_total_skills):
    """Prepare the original bytes as a candidate using the existing source page proof."""
    from hashlib import sha256
    from io import BytesIO

    from docx import Document
    from pypdf import PdfReader

    from tailoring.phase9e_blueprint_selection import fingerprint_value, materialise_phase9e_starting_sections
    from tailoring.phase9f_resume_changes import read_base_projects
    from tailoring.project_title_resolution_v1 import mutually_resolve_project

    by_type = {row['artifact_type']: row for row in source_bundle['artifacts']}
    docx, pdf = (by_type[kind] for kind in ('docx', 'pdf'))
    if (set(by_type) != {'docx', 'pdf'} or len(by_type) != len(source_bundle['artifacts'])
            or source_bundle.get('page_count') != 1
            or docx['sha256'] != source_artifact['sha256']
            or sha256(Path(source_path).read_bytes()).hexdigest() != docx['sha256']
            or sha256(docx['artifact_bytes']).hexdigest() != docx['sha256']
            or sha256(pdf['artifact_bytes']).hexdigest() != pdf['sha256']
            or len(PdfReader(BytesIO(pdf['artifact_bytes'])).pages) != 1):
        raise ValueError('selected_base_has_no_exact_one_page_proof')

    sections = materialise_phase9e_starting_sections(decision)
    actual = read_base_projects(source_artifact, decision)
    project_rows = sections['projects']['recommended_projects']
    # The readback owns exact bullet text and order. Use the frozen metadata
    # only for those same unambiguous project headings.
    if not actual or len(actual) != len(project_rows):
        raise ValueError('selected_base_project_sections_not_verified')
    exact_projects = []
    for row in actual:
        frozen, _ = mutually_resolve_project(row, actual, project_rows)
        if frozen is None:
            raise ValueError('selected_base_project_sections_not_verified')
        exact_projects.append({**frozen, 'display_title': row['project'], 'draft_bullets': row['bullets']})
    sections['projects']['recommended_projects'] = exact_projects

    paragraphs = [' '.join(p.text.split()) for p in Document(source_path).paragraphs if p.text.strip()]
    skills_headings = [i for i, text in enumerate(paragraphs) if text.casefold() in {'skills', 'technical skills'}]
    if len(skills_headings) != 1:
        raise ValueError('selected_base_skills_section_not_verified')
    lines = []
    for text in paragraphs[skills_headings[0] + 1:]:
        if text.casefold() in {'certifications', 'additional information', 'education', 'experience', 'work experience'}:
            break
        category, sep, values = text.partition(':')
        items = [item.strip() for item in values.split(',') if item.strip()]
        if not (category.strip() and sep and items):
            raise ValueError('selected_base_skills_layout_not_verified')
        lines.append({'category': category.strip(), 'items': items})
    if not lines or len({item.casefold() for line in lines for item in line['items']}) < minimum_total_skills:
        raise ValueError('selected_base_minimum_skills_not_met')
    sections['skills']['skill_lines'] = lines
    before = {'snapshot_version': VERSION, 'source_artifact': {
        key: source_artifact[key] for key in ('artifact_type', 'sha256', 'byte_size')},
        'prepared_initial_state': sections, 'source_pdf_sha256': pdf['sha256']}
    before['fitting_input_fingerprint'] = fingerprint_value(before)
    return {
        'generation_id': generation_id, 'docx_path': str(source_path), 'fit_one_page': True,
        'fit_status': 'verified_one_page', 'page_count': 1, 'docx_sha256': docx['sha256'],
        'fitting_input_snapshot': before, 'fitting_input_fingerprint': before['fitting_input_fingerprint'],
        'tailored_projects_used': sections['projects'], 'tailored_skills_used': sections['skills'],
        'remaining_active_reductions': [], 'retained_selected_base': True,
        'note': 'Retained the original Selected Base DOCX unchanged after native verification.',
    }


def publish_retained_base_fit(fit, source_bundle, *, application_id, output_dir):
    """Copy both immutable artifacts to the ordinary generation output directory."""
    from hashlib import sha256
    from uuid import uuid4

    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    stem = f'app_{int(application_id)}_selected_base_{uuid4().hex}'
    paths = {}
    try:
        for row in source_bundle['artifacts']:
            kind = row['artifact_type']
            path = root / f'{stem}.{kind}'
            with path.open('xb') as output:
                paths[kind + '_path'] = str(path)
                output.write(row['artifact_bytes'])
            if sha256(path.read_bytes()).hexdigest() != row['sha256']:
                raise ValueError('retained_base_copy_identity_mismatch')
    except (OSError, ValueError):
        for path in paths.values():
            Path(path).unlink(missing_ok=True)
        raise
    return {**fit, **paths}

