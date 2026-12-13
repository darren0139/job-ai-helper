"""Read-only deterministic recheck of the archived B2.21 canary documents."""
from argparse import ArgumentParser
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from pypdf import PdfReader

from analysis_stability.qualification_first_v2 import POLICY
from analysis_stability.stable_evidence_scoring import SCORING_VERSION
from database.tailoring_generation_control import _JOIN_SQL, _generation_from_row
from parse import read_resume_docx
from tailoring.document_grounded_analysis import analyze_actual_resume_against_jd, seal_document_report
from tailoring.jd_user_input_overrides import apply_application_session_jd_user_inputs
from tailoring.phase8_verification import build_phase8_generation_snapshot_fingerprint, build_phase8_verification
from tailoring.qualification_first_candidate import (
    _compare_bound_candidates, build_candidate_analysis, project_verified_phase8,
)
from tools.b221_qualification_replay import readonly_db, text_hash


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def matching_file(paths, expected):
    for path in paths:
        if path.is_file() and digest(path) == expected:
            return path.resolve()
    raise ValueError(f'DOCX bytes unavailable for {expected}')


def read_base(db, case, frozen, backup):
    base_sha = frozen.get('sha256')
    if frozen.get('artifact_type') != 'docx' or not base_sha:
        raise ValueError('Generation has no frozen Base DOCX identity')
    match = db.execute('SELECT artifact_bytes FROM global_master_resume_artifacts '
                       'WHERE sha256=? AND authoritative=1', (base_sha,)).fetchone()
    if match:
        content = match[0]
        source = BytesIO(content)
        location = {'storage': 'global_master_resume_artifacts', 'key': base_sha}
    else:
        paths = [p for root in (Path.cwd(), backup) for p in
                 (root / 'data/saved_resumes').glob(f"app_{case['application_id']}_*.docx")]
        path = matching_file(paths, base_sha)
        location = {'storage': 'saved_resume_docx', 'path': str(path)}
        content = path.read_bytes()
        source = str(path)
    if sha256(content).hexdigest() != base_sha or len(content) != frozen.get('byte_size'):
        raise ValueError('Base bytes differ from the frozen fitter identity')
    resume = read_resume_docx(source, preserve_complete_text=True)
    if isinstance(source, str) and path.read_bytes() != content:
        raise ValueError('Base changed during readback')
    case.update(base_docx_sha256=base_sha, base_docx_byte_size=len(content), base_location=location)
    return content, resume


def current_base(report, jd, resume):
    actual = analyze_actual_resume_against_jd(
        resume_text=resume, jd_text=jd, jd_profile=report['jd_profile'], resume_profile=report['resume_profile'],
    )
    preferred = ((report.get('meta') or {}).get('jd_user_inputs') or {}).get('preferred_requirement_overrides') or []
    authority = actual.pop('document_analysis')
    actual = apply_application_session_jd_user_inputs(
        actual, raw_jd_text=jd, raw_resume_text=resume, preferred_requirements=preferred,
    )
    actual.update(raw_jd_text=jd, raw_resume_text=resume)
    actual.setdefault('meta', {})['document_analysis'] = authority
    return seal_document_report(actual)


def reverify(db, case, report, receipt, generation, downloads):
    jd = report['raw_jd_text']
    snapshot = build_phase8_generation_snapshot_fingerprint(generation)
    if snapshot != receipt['verified_generation_snapshot_fingerprint']:
        raise ValueError('Historical generation snapshot differs')
    case['historical_generation_snapshot_fingerprint'] = snapshot
    backup = downloads / 'bonus_live_test_backup_20261128'
    fit = generation['fit_result']
    frozen = (fit.get('fitting_input_snapshot') or {}).get('source_artifact') or {}
    content, resume = read_base(db, case, frozen, backup)
    contract = receipt.get('starting_document_contract') or receipt.get('selected_base_bonus_binding') or {}
    bound_base = contract.get('selected_base_docx_sha256')
    if bound_base is not None and bound_base != case['base_docx_sha256']:
        raise ValueError('Fitter and Phase 8 Base DOCX identities conflict')
    case['base_authority'] = 'exact fitter input' + (' and Phase 8' if bound_base else '')
    documents = receipt.get('document_analysis') or {}
    fit_path = Path(fit['docx_path'])
    final_sha = documents.get('final_document_sha256')
    case['historical_fit_path'] = str(fit_path)
    if not final_sha:
        if fit_path.is_file():
            case['unverified_observed_fitted_docx_sha256'] = digest(fit_path)
        raise ValueError('Historical verification lacks an authoritative fitted DOCX hash')
    case['fitted_docx_sha256'] = final_sha
    final_path = matching_file((fit_path, backup / fit_path, downloads / fit_path.name), final_sha)
    final_text = read_resume_docx(str(final_path), preserve_complete_text=True)
    before = (receipt.get('selected_base_analysis') or {}).get('document_analysis') or documents['initial']
    after = documents['final']
    expected = (before['resume_text_sha256'], after['resume_text_sha256'], before['jd_text_sha256'],
                after['jd_text_sha256'], final_sha)
    if (text_hash(resume), text_hash(final_text), case['jd_sha256'], case['jd_sha256'], digest(final_path)) != expected:
        raise ValueError('Recovered documents differ from the saved Phase 8 text or JD identities')
    if receipt.get('fit_one_page') is not True or receipt.get('page_count') != 1:
        raise ValueError('Historical fit does not establish one page')
    case.update(fitted_docx_path=str(final_path), base_text_sha256=text_hash(resume),
                fitted_text_sha256=text_hash(final_text), one_page_authority='historical Phase 8 fit receipt',
                historical_native_scorer=receipt['after_stable_analysis']['scoring_version'])
    pdf = Path(fit.get('pdf_path') or '')
    preview = next((p for p in (pdf, Path('outputs/resume_previews') / pdf.name,
                                backup / 'outputs/resume_previews' / pdf.name, downloads / pdf.name)
                    if p.is_file()), None)
    if preview:
        pages = len(PdfReader(preview).pages)
        case['preview'] = {'pages': pages, 'observed_pdf_sha256': digest(preview), 'path': str(preview.resolve())}
        if pages != 1:
            raise ValueError('Archived companion PDF is not one page')
    if case['historical_native_scorer'] == SCORING_VERSION:
        projected = project_verified_phase8(
            receipt, generation, raw_jd=jd, frozen_base_bytes=content, final_path=final_path, policy=POLICY,
        )
        current = receipt
        status = 'current_exact_replay'
    else:
        transport = deepcopy(generation)
        if fit_path.resolve() != final_path:
            transport['fit_result']['docx_path'] = str(final_path)
        current = build_phase8_verification(
            baseline_report=current_base(report, jd, resume), generation_state=transport, raw_jd_text=jd,
        )
        if not current.get('comparison_valid') or current['document_analysis']['final_document_sha256'] != final_sha:
            raise ValueError('Detached Phase 8 recheck did not verify the recovered pair')
        a = build_candidate_analysis(current['before_stable_analysis'], jd, policy=POLICY)
        b = build_candidate_analysis(current['after_stable_analysis'], jd, scope=a['scope'], policy=POLICY)
        projected = {'scope': a['scope'], 'base': a['measurements'], 'fitted': b['measurements'],
                     'comparison': _compare_bound_candidates(a, b, raw_jd=jd)}
        case['detached_snapshot_fingerprint'] = current['verified_generation_snapshot_fingerprint']
        status = 'exact_detached_phase8_replay'
    launch_blockers = []
    if projected['base']['qualification_match'] is None or projected['fitted']['qualification_match'] is None:
        launch_blockers.append('qualification_headline_unavailable')
    if current['claim_lineage']['claim_review_required_count']:
        launch_blockers.append('factual_claim_review_required')
    if status == 'exact_detached_phase8_replay':
        launch_blockers.append('current_persisted_authority_required_in_isolation')
    if preview is None:
        launch_blockers.append('companion_pdf_unavailable_for_independent_page_readback')
    case.update(status=status, launch_blockers=launch_blockers, phase8_fingerprint=current['verification_fingerprint'],
                native_job_match=[current['comparison'][key] for key in ('before_score', 'after_score')],
                claim_reviews=current['claim_lineage']['claim_review_required_count'],
                native_phase8_readiness=current['approval_readiness_reasons'], projection=projected)


def verify_case(db_path, application, verification_id, downloads, protected):
    case = {'database': str(db_path.resolve()), 'application_id': application, 'historical_verification_id': verification_id}
    with closing(readonly_db(db_path)) as db:
        vr = db.execute('SELECT * FROM application_tailoring_verifications WHERE application_id=? AND verification_id=?',
                        (application, verification_id)).fetchone()
        app = db.execute('SELECT job_title,company,report_json FROM applications WHERE id=?', (application,)).fetchone()
        if vr is None or app is None:
            return {**case, 'status': 'blocked', 'reason': 'Application or verification missing from archive'}
        report = json.loads(app['report_json'])
        case.update(generation_id=vr['generation_id'], employer=app['company'], role=app['job_title'],
                    jd_sha256=text_hash(report['raw_jd_text']), historical_receipt_fingerprint=vr['verification_fingerprint'])
        if case['jd_sha256'] in protected:
            return {**case, 'status': 'reserved_for_independent_holdout'}
        row = db.execute(_JOIN_SQL + ' WHERE versions.application_id=? AND versions.generation_id=?',
                         (application, vr['generation_id'])).fetchone()
        if row is None:
            return {**case, 'status': 'blocked', 'reason': 'Generation missing from archive'}
        try:
            reverify(db, case, report, json.loads(vr['result_json']), _generation_from_row(row), downloads)
        except (KeyError, ValueError, OSError) as exc:
            case.update(status='blocked', reason=str(exc))
    return case


def prospective_case(database, application, protected):
    with closing(readonly_db(database)) as db:
        app = db.execute('SELECT job_title,company,report_json FROM applications WHERE id=?', (application,)).fetchone()
        jd_sha = text_hash(json.loads(app['report_json'])['raw_jd_text'])
        case = {'application_id': application, 'employer': app['company'], 'role': app['job_title'],
                'database': str(database.resolve()), 'jd_sha256': jd_sha, 'generation_id': None,
                'fitted_docx_sha256': None}
        if jd_sha in protected:
            return {**case, 'status': 'reserved_for_independent_holdout'}
        base_paths = list(Path('data/saved_resumes').glob(f'app_{application}_*.docx'))
        base = base_paths[0] if len(base_paths) == 1 else None
        return {**case, 'status': 'base_prospect_requires_generation',
                'observed_base_docx_sha256': digest(base) if base else None,
                'observed_base_docx_path': str(base.resolve()) if base else None,
                'reason': 'Application-owned saved upload requires explicit native source sealing before fresh Generate & Fit'}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--downloads', type=Path, default=Path.home() / 'Downloads')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    packet = args.downloads / 'Job-AI-Helper-B221-V2-Qualification/B2.24a-human-review-packet.zip'
    with ZipFile(packet) as archive:
        jobs = json.loads(archive.read('frozen_jd_sources.json'))['jobs']
    protected = {job['raw_jd_sha256'] for job in jobs}
    live = Path('data/applications.db')
    archived = args.downloads / 'applications.db'
    candidates = [
        (live, 158, '3f819e401ff14cb88d0e920e6681618d'),
        (live, 154, '5edd3c5a65244a82ad58474c779aea6f'),
        (live, 155, '4ba3ffe3136d43acbaf0b8562e361ddb'),
        (live, 156, 'ccbc672de15d47b7912da57f27fc454f'),
        (archived, 12, 'e5e26168919b44fdaf2d7d07a66c9b11'),
        (live, 149, 'c4baac021d6d4afca5dfeeb5dccc31ea'),
    ]
    cases = [verify_case(*candidate, args.downloads, protected) for candidate in candidates]
    exact = {case['jd_sha256'] for case in cases if case['status'] in
             ('current_exact_replay', 'exact_detached_phase8_replay')}
    by_app = {case['application_id']: case for case in cases}
    prospects = {app: prospective_case(live, app, protected) for app in (140, 152)}
    by_app.update(prospects)
    coverage = {
        158: 'Current authority, 37 to 45 native, mandatory floors, both Bonus lanes, eligibility.',
        156: 'Legacy scorer transition, exact Base and fitter readback, mandatory floors.',
        12: 'Independent applicant, recovered archive transport, Bonus and historical one-page authority.',
        149: 'Staff-level qualifications, experience thresholds, seniority and authority rejection.',
        140: 'DevOps/MLOps role, another applicant, mandatory floors and operational duties.',
        152: 'Different employer, engineering qualifications and role duties.',
    }
    slate = [{'application_id': app, 'expected_coverage': coverage[app],
              'status': by_app[app]['status'], 'jd_sha256': by_app[app]['jd_sha256']}
             for app in coverage]
    result = {'version': 'b221-canary-archive-recovery-v1', 'policy': POLICY, 'native_scorer': SCORING_VERSION,
              'holdout_packet_sha256': digest(packet), 'exact_distinct_jd_count': len(exact), 'cases': cases,
              'planned_six_case_slate': slate, 'generation_prospects': list(prospects.values()),
              'launch_authorized': False}
    with args.output.open('x', encoding='utf-8') as output:
        json.dump(result, output, indent=2, ensure_ascii=False)
    for case in cases:
        print(case['application_id'], case['status'], case.get('reason', ''))


if __name__ == '__main__':
    main()
