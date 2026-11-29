"""Run B2.21 candidate on frozen local evidence and a predeclared holdout."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
from io import BytesIO
import json
from pathlib import Path

from analysis_stability.qualification_first_v1 import build_scope
from analysis_stability.stable_evidence_scoring import canonicalise_requirements
from database.tailoring_generation_control import _JOIN_SQL, _generation_from_row
from parse import read_resume_docx
from tailoring.document_grounded_analysis import analyze_actual_resume_against_jd
from tailoring.qualification_first_candidate import build_candidate_analysis, project_verified_phase8
from tailoring.stable_tailoring_ranking import build_deterministic_skills_result, rank_projects_deterministically
from tailoring.deterministic_bullet_allocation import build_deterministic_bullet_allocation
from tailoring.portfolio_quality_v311 import optimize_portfolio_projects
from tools.b221_qualification_replay import digest, get_documents, normalize, readonly_db, recover_cohort, text_hash

HOLDOUT = Path('tests/fixtures/b221e_new_employer_holdout.json')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def _actual(text, raw, profile=None):
    return analyze_actual_resume_against_jd(resume_text=text, jd_text=raw,
                   jd_profile={}, resume_profile=profile or {})['stable_analysis']


def _archive_app22(downloads):
    item = read_json(downloads/'bonus_integration_int3_inputs.json')['cases']['app22_lifecycle']
    documents = {}
    for side in ('base', 'fitted'):
        path = Path(item[side+'_files'][0])
        content = path.read_bytes()
        if digest(content) != item[side+'_sha256']:
            raise ValueError('App 22 archive bytes differ from the exact frozen inventory')
        documents[side] = read_resume_docx(BytesIO(content), preserve_complete_text=True)
    return documents, {side: item[side+'_sha256'] for side in documents}


def _downstream(debug, stable):
    projects = debug['tailored_projects_result']
    candidates = debug['combined_project_candidate_pool']
    ranked, _ = rank_projects_deterministically(ranked_rows=projects['candidate_project_ranking'],
        project_candidates=candidates, stable_analysis=stable)
    ranked_index = {normalize(row['title']): row for row in ranked}
    selected = {normalize(row['title']) for row in projects['recommended_projects']}
    pairs = [(candidate, ranked_index[key]) for candidate in candidates
             if (key := normalize(candidate['title'])) in selected & ranked_index.keys()]
    allocation = build_deterministic_bullet_allocation(selected_pairs=pairs, max_bullets_per_project=8)
    slate = {'recommended_projects': [
        {**project, 'requirement_matches': ranked_index[normalize(project['title'])]['requirement_matches']}
        for project in projects['recommended_projects'] if normalize(project['title']) in ranked_index]}
    portfolio = optimize_portfolio_projects(slate)
    skills = build_deterministic_skills_result(raw_result=debug['tailored_skills_result'],
        resume_profile=debug['analysis_report']['resume_profile'], evidence_items=[],
        stable_analysis=stable, selected_projects_result=projects)
    return {'project_ranking': [(row['title'], row['final_score']) for row in ranked],
            'allocation': allocation, 'portfolio': portfolio,
            'skills': skills.get('skill_lines'), 'skills_ranking': skills.get('deterministic_skill_ranking')}


def _resolved_prediction(stable, raw, expected):
    scope = build_scope(stable['canonical_requirements'], raw)
    defaults = {row['requirement_id']: row['importance'] for row in stable['canonical_requirements']}
    return [{'id': rid, 'expected': lane, 'previous': defaults.get(rid, 'missing'),
             'prediction': scope['decisions'].get(rid, {}).get('lane', 'missing'),
             'reason': scope['decisions'].get(rid, {}).get('reason', 'missing')}
            for rid, lane in expected.items()]


def evaluate(db, root, downloads, holdout):
    phase8, baseline, resume, profiles, final, _ = get_documents(db, root, downloads)
    raw = baseline['raw_jd_text']
    actual_generation = _generation_from_row(db.execute(
        _JOIN_SQL+' WHERE versions.application_id=? AND versions.generation_id=?',
        (158, phase8['generation_id'])).fetchone())
    base_content = db.execute('SELECT artifact_bytes FROM global_master_resume_artifacts WHERE sha256=? AND authoritative=1',
                              (phase8['starting_document_contract']['selected_base_docx_sha256'],)).fetchone()[0]
    phase8_candidate = project_verified_phase8(phase8, actual_generation, raw_jd=raw,
                                               frozen_base_bytes=base_content, final_path=final)
    debug = read_json(downloads/'app_158_openai_gpt-5.6-luna_debug_bundle_20261128_223531.json')
    base_stable = phase8['before_stable_analysis']
    candidate_stable = build_candidate_analysis(base_stable, raw)['downstream_analysis']
    data = {'app158': {'authority': phase8_candidate,
                       'native_scores': [phase8[k]['deterministic_alignment_score'] for k in
                                         ('before_stable_analysis', 'after_stable_analysis')],
                       'downstream_current': _downstream(debug, base_stable),
                       'downstream_candidate': _downstream(debug, candidate_stable)}}

    app22, hashes = _archive_app22(downloads)
    analysed = {side: _actual(text, raw) for side, text in app22.items()}
    data['additional_app22'] = {'docx_sha256': hashes, 'jd_sha256': text_hash(raw),
        'document_authority': 'byte-checked archived DOCX, independent readback against App 158 JD',
        'independent_profile': (normalize(app22['base'].splitlines()[0]) != normalize(resume['base'].splitlines()[0])),
        'current': {k: v['deterministic_alignment_score'] for k, v in analysed.items()},
        'candidate': {k: build_candidate_analysis(v, raw)['measurements'] for k, v in analysed.items()}}

    historical = read_json(downloads/'experimental_native_419_candidate.json')
    recovery = recover_cohort(db, downloads/'job_ai_helper_phase2d3_rebaseline_v14.zip', historical)
    data['retrospective_recovery'] = {cohort: sum(key[0] == cohort for key in recovery) for cohort in ('FROZEN','RETRO')}
    prior_file = downloads/'Job-AI-Helper-B221-Qualification-First/b221_qualification_readonly.json'
    disagreements = read_json(prior_file)['review_419']['disagreements']
    # These data were available during rule development, so report them as development only.
    cases = []
    for job_id in sorted({row['job_id'] for row in disagreements}):
        jd = recovery['FROZEN',job_id][0]
        stable = {'canonical_requirements': canonicalise_requirements(jd_profile={},raw_jd_text=jd)['requirements']}
        rows = [row for row in disagreements if row['job_id'] == job_id]
        for result, source in zip(_resolved_prediction(stable, jd, {r['requirement_id']: r['reviewed_lane'] for r in rows}),
                                  rows, strict=True):
            cases.append({**result, 'review_number': source['review_number'],
                          'earlier_regression': source['current_lane'] == source['reviewed_lane']})
    data['development_recheck'] = cases

    records = []
    for item in holdout['jobs']:
        job_id = item['job_id']
        jd = db.execute('SELECT description FROM discovered_jobs WHERE id=?',(job_id,)).fetchone()[0]
        if text_hash(jd) != item['jd_hash']:
            raise ValueError(f'New holdout JD {job_id} no longer matches frozen bytes')
        native = {label: _actual(text, jd, profile) for label, text, profile in (
            ('app158_base', resume['base'], profiles['base']), ('app22_base', app22['base'], None))}
        records.append({'job_id': job_id, 'jd_sha256': item['jd_hash'],
            'classifications': _resolved_prediction(native['app158_base'], jd, item['expected']),
            'applicants': {label: {'current_job_match': stable['deterministic_alignment_score'],
                                   **build_candidate_analysis(stable, jd)['measurements']}
                           for label, stable in native.items()}})
    data['independent_holdout'] = records
    rows = [row for record in records for row in record['classifications']]
    data['holdout_counts'] = {'jobs': len(records), 'labels': len(rows), 'agrees': sum(r['expected']==r['prediction'] for r in rows),
       'abstains': sum(r['prediction']=='ambiguous' for r in rows),
       'regressions': sum(r['previous']==r['expected']!=r['prediction'] for r in rows),
       'previous_agrees': sum(r['previous']==r['expected'] for r in rows),
       'new_mandatory_misses': sum(r['expected']=='required' and r['prediction']!='required' for r in rows),
       'new_mandatory_false_promotions': sum(r['prediction']=='required' and r['expected']!='required' for r in rows)}
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--database', type=Path, required=True)
    p.add_argument('--downloads', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    with closing(readonly_db(args.database)) as db:
        output = evaluate(db, Path.cwd(), args.downloads, read_json(HOLDOUT))
    with args.output.open('x', encoding='utf-8') as file:
        json.dump(output, file, ensure_ascii=False, indent=2)
    print(output['holdout_counts'])


if __name__ == '__main__':
    main()
