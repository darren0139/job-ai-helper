"""Prepare or score a frozen, human-labelled qualification benchmark."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
from hashlib import sha256
import json
from pathlib import Path
import re

from analysis_stability.qualification_first_v1 import build_scope
from analysis_stability.qualification_first_v2 import POLICY
from analysis_stability.stable_evidence_scoring import canonicalise_requirements
from tools.b221_qualification_replay import normalize, readonly_db, recover_cohort, text_hash

FORMAT = 'b224a-qualification-holdout-v1'
LABELS = {'required', 'core', 'preferred', 'supporting', 'eligibility', 'non_assessable', 'ambiguous'}
CUES = {
    'mandatory_review': r'\b(?:must (?:have|hold|demonstrate)|minimum|at least\s+\d|\d+\+? years[’\']? (?:of )?experience|is required)\b',
    'mixed': r'\b(?:years?.{0,85}(?:senior|junior|principal)|and (?:must|will|optionally)|but not required)\b|;',
    'eligibility_review': r'\b(?:citizens? only|singaporeans only|right to work|work authori[sz]ation|fresh graduates|available to start|permanent residents?)\b',
    'preferred_review': r'\b(?:advantage|a plus|preferred|desirable|nice to have)\b',
    'ambiguity_review': r'\b(?:familiar|familiarity|depending on|as appropriate|or equivalent|interest in)\b',
}
COUNTS = {'mandatory_review': 42, 'mixed': 18, 'eligibility_review': 12, 'preferred_review': 16,
          'ambiguity_review': 16, 'responsibility_review': 22, 'other': 20}
REVIEW_FIELDS = ('jd_id', 'requirement_id', 'pool_stratum', 'heading', 'wording', 'source_parent',
                 'expected_lane', 'reviewer', 'notes')
JD_FIELDS = ('jd_id', 'job_title', 'candidate_qualifications_in_full_jd', 'reviewer', 'notes')


def _write_csv(path, rows, fields):
    with path.open('x', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def _sha(path):
    return sha256(path.read_bytes()).hexdigest()


def _intake(jd_id, rows, raw):
    for row in rows:
        source = next((p for p in row.get('source_provenance', ()) if p.get('contributes_scoring_allocation')), {})
        ground = source.get('grounding') or {}
        parent = source.get('raw_parent_text') or row['text']
        surface = row['text']
        bucket = next((key for key in ('eligibility_review', 'mixed', 'mandatory_review',
                                     'preferred_review', 'ambiguity_review')
                       if re.search(CUES[key], surface, re.I)), None)
        yield {'jd_id': jd_id, 'requirement_id': row['requirement_id'],
               'pool_stratum': bucket or ('responsibility_review' if ground.get('section') == 'responsibilities' else 'other'),
               'heading': ground.get('section_heading', ''), 'wording': surface, 'source_parent': parent}
    # Exact text outside native canonicalization remains reviewable by source
    # line. Candidate eligibility criteria retain the originating line ID.
    for number, line in enumerate(raw.splitlines(), 1):
        if re.search(CUES['eligibility_review'], line, re.I) and not any(normalize(r['text']) in normalize(line)
                    and re.search(CUES['eligibility_review'], r['text'], re.I) for r in rows):
            yield {'jd_id': jd_id, 'requirement_id': f'source-line:{number}', 'pool_stratum': 'eligibility_review',
                   'heading': '', 'wording': line.strip(), 'source_parent': line.strip()}


def prepare(db, downloads, output):
    historical = _read_json(downloads/'experimental_native_419_candidate.json')
    previous = recover_cohort(db, downloads/'job_ai_helper_phase2d3_rebaseline_v14.zip', historical)
    seen_employers = {normalize(row[1]) for row in previous.values()}
    seen_employers.update(normalize(row['company']) for row in
                           _read_json(Path('tests/fixtures/b221e_new_employer_holdout.json'))['jobs'])
    seen_hashes = {r['raw_jd_sha256'] for r in historical['jobs']}
    jobs, candidates = {}, defaultdict(list)
    for jid, company, title, raw in db.execute(
            'SELECT id, company, title, description FROM discovered_jobs '
            'WHERE length(description) BETWEEN 480 AND 6500 AND length(company)>0 ORDER BY id DESC'):
        employer = normalize(company)
        if employer in seen_employers or text_hash(raw) in seen_hashes:
            continue
        native = canonicalise_requirements(jd_profile={}, raw_jd_text=raw)['requirements']
        if not native:
            continue
        review = list(_intake(jid, native, raw))
        before = sum(min(len(candidates[k]), quota) for k, quota in COUNTS.items())
        new = Counter(row['pool_stratum'] for row in review)
        contribution = sum(min(len(candidates[k]) + new[k], limit) for k, limit in COUNTS.items()) - before
        no_primary_candidate = not any(re.search(r'\b(?:required|qualifications|years? of experience|experience (?:with|in))\b',
                                                  row['text'], re.I) for row in native)
        if contribution < 2 and not (no_primary_candidate and sum(r['review_no_primary'] for r in jobs.values()) < 4):
            continue
        jobs[jid] = {'jd_id': jid, 'company': company, 'job_title': title, 'raw_jd': raw,
                     'raw_jd_sha256': text_hash(raw), 'review_no_primary': no_primary_candidate}
        seen_employers.add(employer)
        for row in review:
            candidates[row['pool_stratum']].append(row)
        if (all(len(candidates[k]) >= n for k, n in COUNTS.items())
                and sum(r['review_no_primary'] for r in jobs.values()) >= 4):
            break
        if len(jobs) >= 60:
            break
    selected = [row for lane, count in COUNTS.items() for row in candidates[lane][:count]]
    source_ids = {r['jd_id'] for r in selected} | {jid for jid, job in jobs.items() if job['review_no_primary']}
    output.mkdir(exist_ok=False, parents=True)
    source_path = output/'frozen_jd_sources.json'
    source_path.write_text(json.dumps({'format':FORMAT, 'jobs':[jobs[jid] for jid in sorted(source_ids)]},
                                      ensure_ascii=False, indent=2), encoding='utf-8')
    manifest = {'format': FORMAT, 'sources_sha256': _sha(source_path),
                'selected': [[r['jd_id'],r['requirement_id']] for r in selected],
                'strata': dict(Counter(row['pool_stratum'] for row in selected)),
                'reviewer_status': 'awaiting_independent_human_labels'}
    (output/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    _write_csv(output/'requirement_review.csv', selected, REVIEW_FIELDS)
    _write_csv(output/'jd_review.csv', ({k:jobs[jid][k] for k in ('jd_id','job_title')}
                                        for jid in sorted(source_ids)), JD_FIELDS)
    print(json.dumps({'jobs': len(source_ids), 'rows':len(selected),
                      'no_primary_review_candidates':sum(jobs[jid]['review_no_primary'] for jid in source_ids),
                      **manifest['strata']}))


def _result_category(expected, shown, applied):
    if expected == 'required' and shown not in ('required', 'deal_breaker'):
        return 'unresolved_mandatory' if shown == 'ambiguous' else 'unsafe_mandatory_demotion'
    if expected != 'required' and applied in ('required', 'deal_breaker'):
        return 'unjustified_required'
    if shown == 'deal_breaker':
        shown = 'required'
    if expected == shown:
        return 'correct_ambiguity' if shown == 'ambiguous' else 'correct'
    return 'unnecessary_abstention' if shown == 'ambiguous' else 'incorrect'


def evaluate(directory):
    p = directory/'frozen_jd_sources.json'
    manifest = _read_json(directory/'manifest.json')
    if _sha(p) != manifest['sources_sha256']:
        raise ValueError('Frozen JD packet identity changed')
    label_hash = _sha(directory/'requirement_review.csv')
    jd_label_hash = _sha(directory/'jd_review.csv')
    with (directory/'requirement_review.csv').open(encoding='utf-8-sig', newline='') as f:
        reviewed = list(csv.DictReader(f))
    with (directory/'jd_review.csv').open(encoding='utf-8-sig', newline='') as f:
        jd_review = list(csv.DictReader(f))
    expected_ids = {(int(i), r) for i,r in manifest['selected']}
    review_ids = {(int(r['jd_id']),r['requirement_id']) for r in reviewed}
    source = {row['jd_id']:row for row in _read_json(p)['jobs']}
    if (expected_ids != review_ids or len(reviewed) != len(review_ids) or len(reviewed) < 100
            or any(r['expected_lane'] not in LABELS or not r['reviewer'].strip() for r in reviewed)
            or sum(r['expected_lane']=='required' for r in reviewed) < 30
            or len(jd_review) != len(source) or {int(r['jd_id']) for r in jd_review} != source.keys()
            or any(r['candidate_qualifications_in_full_jd'] not in ('yes','no') or not r['reviewer'].strip() for r in jd_review)
            or not any(r['candidate_qualifications_in_full_jd']=='no' for r in jd_review)):
        raise ValueError('Independent complete requirement and full-JD adjudication is required before evaluation')
    decisions, invalid_mass = {}, []
    for jid, item in source.items():
        raw = item['raw_jd']
        if text_hash(raw) != item['raw_jd_sha256']:
            raise ValueError('Exact individual JD digest changed')
        rows = canonicalise_requirements(jd_profile={}, raw_jd_text=raw)['requirements']
        scope = build_scope(rows, raw, policy=POLICY)
        invalid_mass.extend([jid, rid] for rid, decision in scope['decisions'].items()
                           if decision['reason'] == 'invalid_atomic_weight')
        extra = {'source-line:'+str(row['line']): {'lane':'eligibility','applied':'eligibility'}
                 for row in scope['eligibility_criteria'].values()}
        decisions[jid] = scope['decisions'] | extra
    cases = []
    for row in reviewed:
        jid, rid, expected = int(row['jd_id']), row['requirement_id'], row['expected_lane']
        decision = decisions[jid].get(rid, {'lane':'ambiguous','applied':'unresolved'})
        cases.append({'jd_id':jid, 'requirement_id':rid, 'expected':expected, **decision,
                      'result':_result_category(expected, decision['lane'], decision['applied'])})
    counts = Counter(row['result'] for row in cases)
    jd_leak = [int(r['jd_id']) for r in jd_review if r['candidate_qualifications_in_full_jd']=='no'
               and any(d['applied'] in ('core','required','deal_breaker') for d in decisions[int(r['jd_id'])].values())]
    denominator_leak = [[row['jd_id'], row['requirement_id']] for row in cases
                        if row['expected'] in ('preferred', 'supporting', 'eligibility')
                        and row['applied'] in ('core', 'required', 'deal_breaker')]
    if label_hash != _sha(directory/'requirement_review.csv') or jd_label_hash != _sha(directory/'jd_review.csv'):
        raise ValueError('Human adjudication labels changed during evaluation')
    agreement = (counts['correct'] + counts['correct_ambiguity']) / len(cases)
    abstentions = sum(row['lane']=='ambiguous' for row in cases) / len(cases)
    gate = (agreement >= .9 and abstentions <= .1 and not jd_leak and not denominator_leak
            and not invalid_mass and not any(counts[key] for key in
                ('unresolved_mandatory','unsafe_mandatory_demotion','unjustified_required')))
    return {'policy':POLICY,'sources_sha256':manifest['sources_sha256'],
            'qualification_review_sha256':label_hash, 'jd_review_sha256':jd_label_hash,'labels':len(cases),
            'agreement':agreement,'abstentions':abstentions,'counts':dict(counts),
            'no_primary_leakage':jd_leak,'denominator_leakage':denominator_leak,
            'atomic_weight_blockers':invalid_mass,'classification_gate_passed':gate,'cases':cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('prepare','evaluate'))
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--database', type=Path, default=Path('data/applications.db'))
    parser.add_argument('--downloads', type=Path, default=Path.home()/'Downloads')
    args = parser.parse_args()
    if args.mode == 'prepare':
        with closing(readonly_db(args.database)) as db:
            prepare(db, args.downloads, args.directory)
    else:
        result = evaluate(args.directory)
        with (args.directory/'evaluation.json').open('x', encoding='utf-8') as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2)


if __name__ == '__main__':
    main()
