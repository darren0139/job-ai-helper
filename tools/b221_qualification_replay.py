"""Offline B2.21 classification and aggregation replay. No production callers."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
import csv
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from statistics import mean, median

from analysis_stability.stable_evidence_scoring import (
    MATCH_VALUES, SCORING_VERSION, _weighted_coverage,
    canonicalise_requirements, compute_deterministic_alignment, requirement_is_score_eligible,
)
from tailoring.phase9f_v37_corpus_benchmark import load_frozen_packet, readonly_db

POLICY = 'b221-qualification-first-shadow-v1'
HARD = {'required', 'core', 'deal_breaker'}
PRIMARY = HARD | {'preferred', 'supporting'}
MATCH_RANK = {'none': 0, 'weak': 1, 'transferable': 2, 'direct': 3}
DOCUMENT_METRICS = ('deterministic_alignment_score', 'required_core_coverage_score',
                    'preferred_coverage_score', 'evidence_strength_score')
OPTIONAL = re.compile(r'\b(?:added advantage|nice to have|a plus|desirable|prefer(?:red|able)|bonus)\b|\bnot (?:strictly )?required\b', re.I)
MANDATORY = re.compile(
    r'^(?:(?:the )?candidates?\s+)?(?:must (?:have|hold|possess|demonstrate|be able to)|require(?:d)?\s*:|'
    r'minimum\b|at least\b)|\b(?:prior |demonstrated )?(?:experience|proficiency|certification|degree)\b'
    r'.{0,100}\b(?:is|are) (?:mandatory|required)\b|\bat least\s+\d+\+?\s+years?\b', re.I,
)
QUALIFICATION = re.compile(
    r'^(?:(?:prior|proven|demonstrated|hands-on|relevant|strong|solid|working|practical|equivalent)\s+)*'
    r'(?:experience|proficiency|knowledge|familiarity|understanding|degree|diploma|certification|'
    r'(?:bachelor|master)(?:[’\']s)?(?: degree)?|ability|skills?)(?:\s|\b)'
    r'|^\d+\+?\s*(?:[-–]\s*\d+\s*)?years?\s+of\b', re.I,
)
ELIGIBILITY = re.compile(
    r'\b(?:work authori[sz]ation|(?:authori[sz]ed|eligible|right) to work|visa sponsorship|'
    r'(?:citizens?|citizenship|permanent residents?) only|(?:must be|open to) (?:[\w-]+ ){0,3}'
    r'(?:citizens?|permanent residents?)|(?:recent|fresh) grad(?:uate)?s?\b.{0,100}'
    r'\b(?:up to|no more than|less than|within)\b|graduat(?:ion|ed)\b.{0,60}\b(?:within|between)\b|'
    r'(?:must be |must remain |required to be )available\s+(?:to start|for|from|on)\b)', re.I,
)
DUTY = re.compile(
    r'^(?:you (?:will|are responsible for)|the (?:candidate|successful applicant) will|responsible for)\b|'
    r'^(?:act|analyse|analyze|assist|build|collaborate|continually|contribute|coordinate|create|deploy|'
    r'design|develop|document|drive|ensure|execute|identify|implement|improve|investigate|lead|'
    r'maintain|manage|monitor|operate|optimise|optimize|oversee|partner|perform|plan|prepare|'
    r'provide|recommend|review|run|support|test|troubleshoot|use|using|work(?:ing)?)\b', re.I,
)
MIXED_SEPARATOR = re.compile(r'\s*;\s*|\s+and\s+(?=(?:you\s+)?will\b|must\b|responsible\b)', re.I)


def digest(data):
    return sha256(data).hexdigest()


def text_hash(text):
    return digest(text.encode('utf-8'))


def normalize(text):
    return ' '.join(str(text or '').split()).strip(' .').casefold()


def explicit_origin(row, raw_jd):
    """Bind a whole native canonical row to its saved, exact raw parent line."""
    lines = raw_jd.splitlines()
    origins = [p for p in row.get('source_provenance', ()) if p.get('contributes_scoring_allocation')]
    if len(origins) != 1:
        return None
    source = origins[0]
    parent = source.get('raw_parent_text') or source.get('parent_text')
    ground = source.get('grounding') or {}
    line = ground.get('line_index')
    if (not parent or type(line) is not int or not 1 <= line <= len(lines)
            or normalize(parent) not in normalize(lines[line - 1])
            or not source.get('parent_occurrence_id')):
        return None
    return source


def propose_lane(row, raw_jd):
    """Return proposed lane and audit reason without editing a canonical row."""
    current = row['importance']
    if not requirement_is_score_eligible(row) or current not in PRIMARY:
        return 'non_assessable', 'native_non_scoring'
    origin = explicit_origin(row, raw_jd)
    if not origin:
        return 'ambiguous', 'raw_source_unbound'
    parent = origin.get('raw_parent_text') or origin['parent_text']
    surface = row['text']
    pieces = MIXED_SEPARATOR.split(parent)
    if (len(pieces) > 1 and any(MANDATORY.search(p) or QUALIFICATION.search(p) or ELIGIBILITY.search(p) for p in pieces)
            and any(DUTY.search(p) for p in pieces)):
        return 'ambiguous', 'mixed_qualification_and_duty'
    if normalize(surface) != normalize(parent):
        return 'ambiguous', 'fragment_or_atomic_facet'
    if ELIGIBILITY.search(surface):
        if OPTIONAL.search(surface):
            return 'ambiguous', 'optional_eligibility_wording'
        return 'eligibility', 'explicit_eligibility_condition'
    mandatory = bool(MANDATORY.search(surface))
    optional = bool(OPTIONAL.search(surface))
    if mandatory and optional:
        return 'ambiguous', 'conflicting_mandatory_and_optional'
    if mandatory:
        return (current if current in {'required', 'deal_breaker'} else 'required'), 'explicit_mandatory_qualification'
    if current in {'required', 'deal_breaker'}:
        return current, 'existing_hard_guard'
    if optional or current == 'preferred':
        return 'preferred', 'explicit_or_existing_preference'
    ground = origin.get('grounding') or {}
    if QUALIFICATION.search(surface):
        if current == 'supporting' and ground.get('section') != 'requirements':
            return current, 'existing_supporting_qualification'
        return 'core', 'explicit_candidate_qualification'
    source_lanes = {(p.get('grounding') or {}).get('section') for p in row['source_provenance']
                    if str(p.get('source') or '').startswith('raw_jd.')}
    in_duties = ground.get('section') == 'responsibilities' and ground.get('section_detection') == 'exact'
    is_future = bool(re.match(r'^(?:you|the candidate|the successful applicant) will\b|^responsible for\b', surface, re.I))
    if DUTY.search(surface) and (in_duties or is_future):
        if 'responsibilities' in source_lanes and source_lanes & {'requirements', 'preferred'}:
            return 'ambiguous', 'conflicting_source_sections'
        return 'supporting', 'grounded_future_role_duty'
    if DUTY.search(surface) and current == 'core':
        return 'ambiguous', 'duty_like_wording_without_clear_role_modality'
    return current, 'keep_existing_until_review'


def classify(rows, raw_jd):
    groups = Counter(row.get('atomic_group_id') or row['requirement_id'] for row in rows)
    decisions = {}
    for row in rows:
        rid, current = row['requirement_id'], row['importance']
        lane, reason = propose_lane(row, raw_jd)
        applied = lane if lane in PRIMARY | {'eligibility'} else current
        group = row.get('atomic_group_id') or rid
        if groups[group] > 1 and applied != current:
            applied, reason = current, 'shared_atomic_group_held_for_review'
        decisions[rid] = {'proposed': lane, 'applied': applied, 'reason': reason}
    return decisions


def eligibility_outcome(criteria, documented):
    """Consume explicit structured evidence only. Missing facts remain open."""
    if not criteria:
        return 'not_applicable'
    values = [documented.get(criterion) for criterion in criteria]
    if any(value is False for value in values):
        return 'does_not_meet'
    return 'meets' if all(value is True for value in values) else 'insufficient_information'


def shadow_rows(rows, decisions):
    changed = []
    for row in rows:
        out = dict(row)
        lane = decisions[row['requirement_id']]['applied']
        if lane == 'eligibility':
            out['score_eligible'] = False
        elif lane != row['importance']:
            out['importance'] = lane
        changed.append(out)
    return changed


def metrics(rows):
    out = compute_deterministic_alignment(rows)
    result = {field: out[field] for field in DOCUMENT_METRICS}
    earned, available = {}, {}
    for name, group in (('qualifications', HARD), ('preferred', {'preferred'}), ('supporting', {'supporting'})):
        score, numerator, denominator = _weighted_coverage(rows, group)
        earned[name] = score / 100 if denominator else None
        available[name] = bool(denominator)
        result[name] = {'coverage_pct': round(score, 4) if denominator else None,
                        'earned_weight': round(numerator, 6), 'available_weight': round(denominator, 6),
                        'rows': sum(requirement_is_score_eligible(r) and r['importance'] in group for r in rows)}
    mandatory_complete = all(r.get('match_value') == MATCH_VALUES['direct'] for r in rows
                             if requirement_is_score_eligible(r) and r['importance'] in {'required', 'deal_breaker'})
    qualification = earned['qualifications']
    bonus = [earned[lane] for lane in ('preferred', 'supporting') if available[lane]]
    uplift_input = mean(bonus) if mandatory_complete and bonus else 0
    result['formula_options'] = {'mandatory_complete_for_uplift': mandatory_complete}
    if qualification is not None:
        result['formula_options'].update(
            qualification_only=round(qualification * 100, 4),
            uplift_5=round(min(100, qualification * 100 + 5 * uplift_input), 4),
            uplift_10=round(min(100, qualification * 100 + 10 * uplift_input), 4),
            convex_90_10=round(100 * (.9 * qualification + .1 * mean(bonus)) if bonus else 100 * qualification, 4),
        )
    return result


def priority_changes(base, fitted):
    changes = {'hard_gain': [], 'hard_loss': [], 'preferred_gain': [], 'preferred_loss': [],
               'supporting_gain': [], 'supporting_loss': []}
    for a, b in zip(base, fitted, strict=True):
        if not requirement_is_score_eligible(a):
            continue
        lane = 'hard' if a['importance'] in HARD else a['importance']
        if lane not in {'hard', 'preferred', 'supporting'}:
            continue
        left = (MATCH_RANK[a['match_label']], a['evidence_strength'])
        right = (MATCH_RANK[b['match_label']], b['evidence_strength'])
        if lane == 'hard':
            regressed = any(new < old for old, new in zip(left, right, strict=True))
            if regressed:
                changes['hard_loss'].append(a['requirement_id'])
            elif left != right:
                changes['hard_gain'].append(a['requirement_id'])
        elif left[0] != right[0]:
            changes[lane + ('_gain' if right[0] > left[0] else '_loss')].append(a['requirement_id'])
    return changes


def analyse_pair(base, fitted, raw_jd):
    fields = ('requirement_id', 'text', 'importance', 'atomic_group_id', 'group_weight_fraction', 'source_provenance')
    geometry = lambda rows: {r['requirement_id']: tuple(r.get(k) for k in fields) for r in rows}
    if len(geometry(base)) != len(base) or len(geometry(fitted)) != len(fitted) or geometry(base) != geometry(fitted):
        raise ValueError('Compared documents have different native JD identities or source geometry')
    after = {r['requirement_id']: r for r in fitted}
    fitted = [after[r['requirement_id']] for r in base]
    decisions = classify(base, raw_jd)
    proposed_base, proposed_final = (shadow_rows(rows, decisions) for rows in (base, fitted))
    gates = [rid for rid, d in decisions.items() if d['applied'] == 'eligibility']
    return {'base_current': metrics(base), 'fitted_current': metrics(fitted), 'base_shadow': metrics(proposed_base),
            'fitted_shadow': metrics(proposed_final), 'shadow_eligibility': eligibility_outcome(gates, {}),
            'current_priorities': priority_changes(base, fitted),
            'shadow_priorities': priority_changes(proposed_base, proposed_final)}, decisions, fitted


def recover_cohort(db, archive, historical):
    expected = {row['raw_jd_sha256']: (row['cohort'], row['job_id']) for row in historical['jobs']}
    if archive and archive.is_file():
        packet, _ = load_frozen_packet(archive)
        return {(row['cohort'], row['job_id']): (row['jd'], row.get('company') or '', 'frozen_packet')
                for row in packet if expected.get(row['raw_jd_sha256']) == (row['cohort'], row['job_id'])}
    recovered = {}
    for source, sql in (
        ('discovered_jobs', 'SELECT description, company FROM discovered_jobs'),
        ('job_description_versions', 'SELECT v.raw_text, j.company FROM job_description_versions v '
                                     'JOIN job_descriptions j ON j.id=v.job_description_id'),
        ('job_descriptions', 'SELECT raw_text, company FROM job_descriptions'),
    ):
        for raw, company in db.execute(sql):
            if not raw:
                continue
            for exact in (raw, raw.replace('\r\n', '\n').strip()):
                key = expected.get(text_hash(exact))
                if key and (key not in recovered or not recovered[key][1]):
                    recovered[key] = (exact, company or '', source)
    return recovered


def review_rows(path, cohorts):
    labels = {'qualification': 'qualification', 'preferred': 'preferred',
              'supporting': 'supporting', 'role_relevance': 'supporting', 'preferred_qualification': 'preferred',
              'role_relevance_nontechnical': 'supporting', 'non_technical_role_relevance': 'supporting',
              'role_relevance_non_technical': 'supporting'}
    rebind, examples, by_split = Counter(), [], {}
    with path.open(encoding='utf-8-sig', newline='') as handle:
        for item in csv.DictReader(handle):
            rebind['review_rows'] += 1
            cohort = cohorts.get(('FROZEN', int(item['Job ID'])))
            if not cohort or text_hash(cohort['raw_jd']) != item['Raw JD SHA256']:
                continue
            rebind['raw_jd_exact'] += 1
            rid = item['Requirement ID']
            row = cohort['rows'].get(rid)
            if not row or row['text'] != item['Exact unresolved wording']:
                continue
            rebind['canonical_id_and_wording_exact'] += 1
            origin = explicit_origin(row, cohort['raw_jd'])
            if not origin:
                continue
            ground = origin.get('grounding') or {}
            if (origin.get('parent_occurrence_id') != item['Original parent occurrence ID']
                    or origin.get('raw_parent_text') != item['Full raw source parent']
                    or ground.get('section_heading') != item['JD section']
                    or origin.get('source') != item['Source field']
                    or str(ground.get('line_index')) != item['Source line']
                    or float(item['Original parent weight fraction']) != row.get('group_weight_fraction')):
                continue
            rebind['strict_source_and_weight_exact'] += 1
            if (item['Review confirmation status'] != 'CONFIRMED_IN_CHAT'
                    or item['Later suggested refinement (unconfirmed)'] or item['Repair/inspection flags']):
                continue
            rebind['strict_confirmed_unflagged'] += 1
            raw_label = item['Proposed lane (working only)'].strip().lower().replace(' ', '_').replace('/', '_')
            expected = labels.get(raw_label)
            if not expected:
                continue
            proposal = cohort['decisions'][rid]
            applied = 'qualification' if proposal['applied'] in HARD else proposal['applied']
            original = 'qualification' if row['importance'] in HARD else row['importance']
            split = cohort['split']
            counts = by_split.setdefault(split, Counter())
            counts['labels'] += 1
            counts['current_agrees'] += original == expected
            counts['shadow_agrees'] += applied == expected
            counts['shadow_abstentions'] += proposal['proposed'] == 'ambiguous'
            if applied != expected:
                examples.append({'review_number': int(item['Review #']), 'job_id': int(item['Job ID']),
                                 'requirement_id': rid, 'wording': row['text'], 'split': split,
                                 'reviewed_lane': expected, 'current_lane': original,
                                 'shadow_lane': applied, 'reason': proposal['reason']})
    return {'rebind': dict(rebind), 'by_employer_split': by_split, 'disagreements': examples}


def get_documents(db, root, downloads):
    from parse import read_resume_docx
    from tailoring.phase8_verification import build_final_resume_profile

    phase8 = json.loads((downloads/'phase8_verification_17117217.json').read_text(encoding='utf-8-sig'))
    debug = json.loads((downloads/'app_158_openai_gpt-5.6-luna_debug_bundle_20261128_223531.json').read_text(encoding='utf-8-sig'))
    baseline = debug['analysis_report']
    raw = baseline['raw_jd_text']
    saved = db.execute('SELECT result_json FROM application_tailoring_verifications WHERE application_id=? AND verification_id=?',
                       (158, phase8['verification_id'])).fetchone()
    if not saved or json.loads(saved[0]) != phase8:
        raise ValueError('App 158 download differs from the exact saved Phase 8 receipt')
    if text_hash(raw) != phase8['document_analysis']['initial']['jd_text_sha256']:
        raise ValueError('App 158 exact JD bytes differ')
    contract = phase8['starting_document_contract']
    base_hash = contract['selected_base_docx_sha256']
    base = db.execute('SELECT artifact_bytes, byte_size FROM global_master_resume_artifacts WHERE sha256=? AND authoritative=1',
                      (base_hash,)).fetchone()
    final_hash = phase8['document_analysis']['final_document_sha256']
    fit = debug['one_page_fitting_result']
    final_path = (root / fit['docx_path']).resolve()
    if (not base or len(base[0]) != base[1] or digest(base[0]) != base_hash or not final_path.is_relative_to(root/'outputs')
            or digest(final_path.read_bytes()) != final_hash or fit['generation_id'] != phase8['generation_id']):
        raise ValueError('App 158 exact résumé bytes or fitted generation unavailable')
    text = {'base': read_resume_docx(BytesIO(base[0]), preserve_complete_text=True),
            'fitted': read_resume_docx(str(final_path), preserve_complete_text=True)}
    if (text_hash(text['base']) != phase8['document_analysis']['initial']['resume_text_sha256']
            or text_hash(text['fitted']) != phase8['document_analysis']['final']['resume_text_sha256']
            or digest(final_path.read_bytes()) != final_hash):
        raise ValueError('App 158 actual-document readback differs')
    fit_state = {'fit_result': fit, 'projects_result': debug['tailored_projects_result'], 'skills_result': debug['tailored_skills_result']}
    profiles = {'base': baseline['resume_profile'], 'fitted': build_final_resume_profile(baseline['resume_profile'], fit_state)}
    return phase8, baseline, text, profiles, final_path, fit_state


def metric_summary(records):
    if not records:
        return {'jobs': 0}
    out = {'jobs': len(records)}
    for side in ('base', 'fitted'):
        differences = [r[side+'_shadow']['deterministic_alignment_score'] - r[side+'_current']['deterministic_alignment_score']
                       for r in records]
        out[side+'_classification_effect'] = {'min': min(differences), 'median': median(differences),
                                               'max': max(differences), 'mean': round(mean(differences), 4),
                                               'positive': sum(v > 0 for v in differences), 'negative': sum(v < 0 for v in differences)}
    out['eligibility'] = dict(Counter(r['shadow_eligibility'] for r in records))
    out['optimizer_priority_changes'] = sum(r['current_priorities'] != r['shadow_priorities'] for r in records)
    return out


def run(root, db, downloads, archive):
    from tailoring.document_grounded_analysis import analyze_actual_resume_against_jd
    from tailoring.phase9f_automatic_bestof_v30 import native_document_score

    historical = json.loads((downloads/'experimental_native_419_candidate.json').read_text(encoding='utf-8-sig'))
    phase8, baseline, texts, profiles, final_path, fit = get_documents(db, root, downloads)
    raw = baseline['raw_jd_text']
    app_before = analyze_actual_resume_against_jd(resume_text=texts['base'], jd_text=raw,
                 jd_profile=baseline['jd_profile'], resume_profile=profiles['base'])['stable_analysis']
    app_after = native_document_score(docx_path=final_path, generation_state=fit, baseline_report=baseline,
                 raw_jd_text=raw, expected_sha256=phase8['document_analysis']['final_document_sha256'])
    app, decisions, fitted = analyse_pair(app_before['canonical_requirements'], app_after['canonical_requirements'], raw)
    for side, field in (('base', 'before_stable_analysis'), ('fitted', 'after_stable_analysis')):
        if any(app[side+'_current'][key] != phase8[field][key] for key in DOCUMENT_METRICS):
            raise ValueError(f'Native App 158 {side} replay differs from the saved receipt')
    for replayed, field in ((app_before['canonical_requirements'], 'before_stable_analysis'),
                            (fitted, 'after_stable_analysis')):
        def recorded(rows):
            return {r['requirement_id']: (r['match_label'], r['match_value'], r['evidence_strength']) for r in rows}

        if recorded(replayed) != recorded(phase8[field]['canonical_requirements']):
            raise ValueError(f'App 158 native requirement labels or strengths differ for {field}')
    app.update(application_id=158, generation_id=phase8['generation_id'], verification_id=phase8['verification_id'],
               jd_sha256=text_hash(raw), base_docx_sha256=phase8['starting_document_contract']['selected_base_docx_sha256'],
               fitted_docx_sha256=phase8['document_analysis']['final_document_sha256'])
    app['mapping'] = []
    for a, b in zip(app_before['canonical_requirements'], fitted, strict=True):
        origin = explicit_origin(a, raw) or {}
        app['mapping'].append({'id': a['requirement_id'], 'wording': a['text'], 'current': a['importance'],
                               'semantic_type': a['semantic_type'], 'weight_fraction': a.get('group_weight_fraction'),
                               'atomic_group_id': a.get('atomic_group_id'), 'source': origin.get('source'),
                               'source_parent': origin.get('parent_occurrence_id'),
                               'source_line_index': (origin.get('grounding') or {}).get('line_index'),
                               'base_match': a['match_label'], 'fitted_match': b['match_label'],
                               'base_strength': a['evidence_strength'], 'fitted_strength': b['evidence_strength'],
                               **decisions[a['requirement_id']]})
    recovered = recover_cohort(db, archive, historical)
    records, corpora = [], {}
    for (kind, job_id), (jd, company, authority) in sorted(recovered.items()):
        native = {side: analyze_actual_resume_against_jd(resume_text=texts[side], jd_text=jd,
                   jd_profile={}, resume_profile=profiles[side])['stable_analysis']['canonical_requirements']
                  for side in ('base', 'fitted')}
        pair, lanes, _ = analyse_pair(native['base'], native['fitted'], jd)
        employer = normalize(company)
        split = ('held_out' if employer and int(text_hash('b221-holdout-v1|'+employer)[:8], 16) % 3 == 0
                 else 'development' if employer else 'employer_unknown')
        corpora[(kind, job_id)] = {'raw_jd': jd, 'rows': {r['requirement_id']: r for r in native['base']},
                                  'decisions': lanes, 'split': split}
        records.append({'cohort': kind, 'job_id': job_id, 'jd_sha256': text_hash(jd), 'source': authority,
                        'employer_split': split, 'employer': company,
                        'decisions': dict(Counter((d['reason'] for d in lanes.values()))),
                        'applied_movements': dict(Counter(r['importance']+' → '+lanes[r['requirement_id']]['applied']
                            for r in native['base'] if lanes[r['requirement_id']]['applied'] != r['importance'])), **pair})
    absent = [{'cohort': j['cohort'], 'job_id': j['job_id'], 'raw_jd_sha256': j['raw_jd_sha256'],
               'historical_score': j['native_analysis'].get('deterministic_alignment_score')}
              for j in historical['jobs'] if (j['cohort'], j['job_id']) not in recovered]
    return {'policy': POLICY, 'active_scorer': SCORING_VERSION, 'mode': 'offline_unactivated',
            'app158': app, 'cohort_scores': records, 'historical_only_missing_raw': absent,
            'cohort_summary': {kind: metric_summary([r for r in records if r['cohort'] == kind])
                               for kind in ('FROZEN', 'RETRO')},
            'review_419': review_rows(downloads/'complete_review_419.csv', corpora)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', required=True, type=Path)
    parser.add_argument('--downloads', required=True, type=Path)
    parser.add_argument('--archive', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    with closing(readonly_db(args.database)) as db:
        output = run(Path.cwd(), db, args.downloads, args.archive)
    with args.output.open('x', encoding='utf-8') as handle:
        json.dump(output, handle, ensure_ascii=False, indent=2)
    print(json.dumps(output['cohort_summary'], ensure_ascii=False))


if __name__ == '__main__':
    main()
