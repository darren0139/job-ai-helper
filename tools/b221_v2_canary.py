"""Read-only native qualification-first canary preflight and existing-document replay."""
from __future__ import annotations

import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path

from analysis_stability.qualification_first_v1 import build_scope
from analysis_stability.qualification_first_v2 import POLICY
from analysis_stability.stable_evidence_scoring import SCORING_VERSION, canonicalise_requirements
from database.tailoring_generation_control import _JOIN_SQL, _generation_from_row
from tailoring.phase9f_automatic_bestof_v30 import QUALIFICATION_SELECTION_VERSION
from tailoring.qualification_first_candidate import project_verified_phase8
from tools.b221_qualification_replay import readonly_db, recover_cohort, text_hash
from tools.b224a_qualification_holdout import evaluate as evaluate_human_holdout

PLAN_VERSION = 'b221-native-canary-plan-v1'


def _json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _receipt_candidates(db):
    return db.execute('SELECT application_id,generation_id,verification_id,result_json '
                      'FROM application_tailoring_verifications ORDER BY rowid DESC')


def _jd_by_hash(db):
    index = {}
    for raw, title in db.execute('SELECT raw_text,title FROM job_descriptions WHERE raw_text IS NOT NULL'):
        index[text_hash(raw)] = (raw,title)
    for raw, title in db.execute('SELECT v.raw_text,j.title FROM job_description_versions v '
                                 'JOIN job_descriptions j ON j.id=v.job_description_id WHERE v.raw_text IS NOT NULL'):
        index.setdefault(text_hash(raw), (raw,title))
    return index


def _file_sha(path):
    if not path.is_file():
        return None
    return sha256(path.read_bytes()).hexdigest()


def prepare_plan(db, *, holdout=None):
    jds = _jd_by_hash(db)
    verified, archived, seen = [], [], set()
    for application, generation_id, verification, payload in _receipt_candidates(db):
        receipt = json.loads(payload)
        contract = receipt.get('starting_document_contract') or receipt.get('selected_base_bonus_binding') or {}
        docs = receipt.get('document_analysis') or {}
        auth = docs.get('initial') or {}
        final_sha = docs.get('final_document_sha256')
        if not isinstance(final_sha, str):
            continue
        identity = application, generation_id
        # The newest receipt per generation defines currentness.
        if identity in seen:
            continue
        seen.add(identity)
        jd_hash = auth.get('jd_text_sha256')
        title = jds.get(jd_hash, ('', ''))[1]
        observed = {'application_id':application,'generation_id':generation_id,'verification_id':verification,
                    'jd_sha256':jd_hash,'role':title,'base_docx_sha256':contract.get('selected_base_docx_sha256'),
                    'fitted_docx_sha256':final_sha}
        version = (receipt.get('after_stable_analysis') or {}).get('scoring_version')
        if version != SCORING_VERSION:
            archived.append({**observed,'status':'historical_scorer_requires_current_document_verification'})
            continue
        if not jd_hash or jd_hash not in jds or not contract.get('selected_base_docx_sha256'):
            archived.append({**observed,'status':'exact_jd_or_frozen_base_binding_unavailable'})
            continue
        row = db.execute(_JOIN_SQL+' WHERE versions.application_id=? AND versions.generation_id=?',
                         identity).fetchone()
        base = db.execute('SELECT artifact_bytes FROM global_master_resume_artifacts WHERE sha256=? AND authoritative=1',
                          (contract['selected_base_docx_sha256'],)).fetchone()
        if row is None or base is None:
            archived.append({**observed,'status':'frozen_base_or_fitted_generation_unavailable'})
            continue
        generation = _generation_from_row(row)
        path = Path(generation.get('stored_docx_path') or '')
        if _file_sha(path) != final_sha:
            archived.append({**observed,'status':'fitted_readback_unavailable'})
            continue
        try:
            projection = project_verified_phase8(receipt, generation, raw_jd=jds[jd_hash][0],
                                                frozen_base_bytes=base[0], final_path=path, policy=POLICY)
        except (ValueError, KeyError, OSError) as exc:
            archived.append({**observed,'status':'current_replay_refused','reason':str(exc)})
            continue
        floors = projection['comparison']['decision'].get('hard_floors') or ()
        if (any(projection[side]['qualification_match'] is None for side in ('base', 'fitted'))
                or not floors or any(row['status'] in ('regressed', 'unavailable') for row in floors)):
            archived.append({**observed, 'status': 'qualification_gates_not_satisfied'})
            continue
        namespace = _digest([PLAN_VERSION, POLICY, SCORING_VERSION, application, jd_hash,
                             projection['scope']['scope_sha256'], projection['verification_fingerprint']])
        verified.append({**observed, 'status':'exact_existing_document_replay', 'namespace':namespace,
                         'projection':projection})
    eligible_apps = {row['application_id'] for row in verified}
    eligible_jds = {row['jd_sha256'] for row in verified}
    holdout_result = evaluate_human_holdout(holdout) if holdout else None
    blockers = []
    if not holdout_result or holdout_result['classification_gate_passed'] is not True:
        blockers.append('independently_adjudicated_classification_gate_pending_or_failed')
    if not {158} <= eligible_apps or len(eligible_apps) < 6 or len(eligible_jds) < 6:
        blockers.append('six_distinct_verified_applicant_jd_pairs_unavailable')
    blockers.append('live_generation_requires_separate_explicit_authorization')
    instructions = [
        'Start only from an isolated copy with explicit authorization and six exact allowlisted cases.',
        'Use separate legacy and qualification cache namespaces with frozen exact environment and source inputs.',
        'Generate and fit with run_phase9f_normal_generation and run_phase9f_normal_fit. Require the candidate scope in project, skill, allocation and portfolio inputs.',
        'Verify the new one-page fitted document with run_or_reuse_phase9f_normal_generation_phase8, then project the V2 comparison.',
        'Use the existing actual-document Best-of path and factual review gate. Verify the challenger independently before attributing any gain.',
        'Compare native per-row mandatory floors, Bonus lanes, project/bullet/skill selections and source ownership. Record comparisons side by side.',
        'Use draft-only artifacts. Restore the prior policy pointer and namespace if rollback is later needed. Preserve both receipt sets.',
    ]
    plan = {'version':PLAN_VERSION,'policy':POLICY,'native_scorer':SCORING_VERSION,'verified_replays':verified,
            'historical_or_unavailable':archived,'minimum_distinct_applications':6,
            'verified_application_count':len(eligible_apps),'verified_jd_count':len(eligible_jds),
            'holdout':({k:holdout_result[k] for k in ('sources_sha256','qualification_review_sha256',
                       'jd_review_sha256','classification_gate_passed')} if holdout_result else None),
            'blockers':blockers,'live_status':'not_authorized','entry_sequence':instructions}
    return {**plan,'plan_sha256':_digest(plan)}


def _check_plan(plan, original):
    expected = {row['namespace']: row for row in plan['verified_replays']}.get(original.get('namespace'))
    if expected != original or plan.get('plan_sha256') != _digest({k:v for k,v in plan.items() if k != 'plan_sha256'}):
        raise ValueError('Canary source or plan identity changed')
    if any(reason != 'live_generation_requires_separate_explicit_authorization' for reason in plan['blockers']):
        raise ValueError('Independent classification and exact case gates are still open')


def authorized_launch_binding(plan, original, authorization):
    """Build the native runner input only after a separate live authorization."""
    _check_plan(plan, original)
    if (authorization.get('plan_sha256') != plan['plan_sha256']
            or authorization.get('live_generate_and_fit') is not True
            or not str(authorization.get('approved_by') or '').strip()):
        raise ValueError('Separate explicit live Generate & Fit authorization is required')
    return {'policy': POLICY, 'namespace': original['namespace'], 'jd_sha256': original['jd_sha256'],
            'scope_sha256': original['projection']['scope']['scope_sha256']}


def validate_generated_case(plan, original, generation, phase8_receipt, *, raw_jd, frozen_base_bytes,
                            final_path, bestof):
    """Verify artifacts returned by a separately authorized isolated live driver."""
    _check_plan(plan, original)
    if (generation.get('application_id') != original['application_id'] or generation.get('generation_id') == original['generation_id']
            or generation.get('status') != 'draft'
            or (generation.get('generation_settings') or {}).get('qualification_canary_namespace') != original['namespace']):
        raise ValueError('Separate unapproved, cache-isolated generated draft is required')
    projected = project_verified_phase8(phase8_receipt, generation, raw_jd=raw_jd,
                                        frozen_base_bytes=frozen_base_bytes, final_path=final_path, policy=POLICY)
    if (projected['jd_sha256'] != original['jd_sha256'] or projected['base_docx_sha256'] != original['base_docx_sha256']
            or projected['scope']['scope_sha256'] != original['projection']['scope']['scope_sha256']):
        raise ValueError('Verified candidate does not match the frozen canary scope')
    if projected['base']['qualification_match'] is None or projected['fitted']['qualification_match'] is None:
        raise ValueError('Qualification candidate headline is not available for both exact documents')
    if any(row['status'] in ('regressed','unavailable') for row in projected['comparison']['decision'].get('hard_floors', ())):
        raise ValueError('Mandatory or Core evidence regressed or could not be verified')
    qualification = bestof.get('qualification_candidate') or {}
    if (bestof.get('status') != 'verified' or bestof.get('generation_id') != generation['generation_id']
            or bestof.get('candidate_approved') is not False
            or bestof.get('a_docx_sha256') != projected['fitted_docx_sha256']
            or bestof.get('scoring_version') != SCORING_VERSION
            or qualification.get('policy') != POLICY
            or qualification.get('selection_policy') != QUALIFICATION_SELECTION_VERSION
            or qualification.get('scope_sha256') != projected['scope']['scope_sha256']
            or not qualification.get('decision', {}).get('hard_floors')
            or qualification.get('decision', {}).get('decision') == 'unavailable'
            or bestof.get('winner') not in ('existing_final', 'optimized_candidate')
            or qualification.get('recommended_winner') != bestof['winner']):
        raise ValueError('Unapproved, independently verified V2 Best-of challenger is required')
    for field, path_field in (('b_docx_sha256','candidate_file'), ('candidate_pdf_sha256','candidate_pdf')):
        if not bestof.get(field) or _file_sha(Path(bestof.get(path_field) or '')) != bestof[field]:
            raise ValueError('Best-of challenger artifact identity differs')
    return projected


def recheck_development(db, downloads):
    prior = _json(downloads/'Job-AI-Helper-B221-Candidate-Validation/b221e_final_validation.json')
    cases = []
    for job in prior['independent_holdout']:
        jd = db.execute('SELECT description FROM discovered_jobs WHERE id=?',(job['job_id'],)).fetchone()[0]
        if text_hash(jd) != job['jd_sha256']:
            raise ValueError('Seen V1 benchmark JD changed')
        rows = canonicalise_requirements(jd_profile={},raw_jd_text=jd)['requirements']
        scope = build_scope(rows, jd, policy=POLICY)
        for row in job['classifications']:
            cases.append({**row,'job_id':job['job_id'],**scope['decisions'][row['id']],
                          'was_v1_regression':row['previous']==row['expected']!=row['prediction']})
    raw = _json(downloads/'experimental_native_419_candidate.json')
    frozen = recover_cohort(db, downloads/'job_ai_helper_phase2d3_rebaseline_v14.zip', raw)
    old = _json(downloads/'Job-AI-Helper-B221-Qualification-First/b221_qualification_readonly.json')
    earlier = [r for r in old['review_419']['disagreements'] if r['current_lane']==r['reviewed_lane']]
    source_guards = []
    for item in earlier:
        raw_jd = frozen['FROZEN',item['job_id']][0]
        source_rows = canonicalise_requirements(jd_profile={},raw_jd_text=raw_jd)['requirements']
        scope = build_scope(source_rows,raw_jd,policy=POLICY)
        source_guards.append({**item,'v2':scope['decisions'][item['requirement_id']]})
    return {'stage':'seen_development_only','cases':cases,'six_earlier_regressions':source_guards}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',type=Path,default=Path('data/applications.db'))
    parser.add_argument('--downloads',type=Path,default=Path.home()/'Downloads')
    parser.add_argument('--holdout',type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    with closing(readonly_db(args.database)) as db:
        result={'native_canary':prepare_plan(db,holdout=args.holdout),
                'seen_development':recheck_development(db,args.downloads)}
    with args.output.open('x',encoding='utf-8') as output:
        json.dump(result,output,ensure_ascii=False,indent=2)
    print(result['native_canary']['verified_application_count'],result['native_canary']['blockers'])


if __name__ == '__main__':
    main()
