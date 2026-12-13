"""Prepare current native canary evidence in new, isolated copies of saved archives."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import chdir, closing
import json
from pathlib import Path
from shutil import copyfile
import sqlite3
from subprocess import run
from zipfile import ZipFile

from pypdf import PdfReader

from analysis_stability.qualification_first_v1 import build_scope
from analysis_stability.qualification_first_v2 import source
from analysis_stability.stable_evidence_scoring import canonicalise_requirements
from database import tailoring_version_manager
from database.tailoring_generation_control import _JOIN_SQL, _generation_from_row
from database.tailoring_verification_manager import save_tailoring_verification
from tailoring.phase8_verification import build_phase8_generation_snapshot_fingerprint, build_phase8_verification
from tailoring.phase9f_native_bonus_v312b220 import bind_selected_base_docx
from tailoring.qualification_first_candidate import build_candidate_analysis, project_verified_phase8
from tools.b221_canary_recovery import (
    POLICY, current_base, digest, read_base, read_resume_docx, readonly_db, text_hash,
)


def application_report(db, app):
    return json.loads(db.execute('SELECT report_json FROM applications WHERE id=?', (app,)).fetchone()[0])


def historical_receipt(db, case):
    return db.execute('SELECT * FROM application_tailoring_verifications '
                      'WHERE application_id=? AND verification_id=?',
                      (case['application_id'], case['historical_verification_id'])).fetchone()


def checked_jd(report, case, protected):
    jd = report['raw_jd_text']
    if text_hash(jd) != case['jd_sha256'] or case['jd_sha256'] in protected:
        raise ValueError('JD differs from archive manifest or belongs to the independent holdout')
    return jd


def source_audit(db, case, protected):
    report = application_report(db, case['application_id'])
    jd = checked_jd(report, case, protected)
    historical = json.loads(historical_receipt(db, case)['result_json'])
    original = historical['selected_base_analysis']['stable_analysis']['canonical_requirements']
    by_id = {row['requirement_id']: row for row in original}
    results = {}
    for mode, rows in (
        ('historical', original),
        ('current_saved_profile', canonicalise_requirements(report['jd_profile'], jd)['requirements']),
        ('current_raw_only', canonicalise_requirements({}, jd)['requirements']),
    ):
        scope = build_scope(rows, jd, policy=POLICY)
        blocked = {rid: decision for rid, decision in scope['decisions'].items() if decision['blocking']}
        results[mode] = {
            'row_count': len(rows),
            'matched_historical_ids': sum(row['requirement_id'] in by_id for row in rows),
            'geometry_sha256': scope['original_geometry_sha256'],
            'changed_fields_on_matching_ids': dict(Counter(
                key for row in rows if row['requirement_id'] in by_id
                for key in ('text', 'importance', 'atomic_group_id', 'scoring_parent_occurrence_id',
                            'group_weight_fraction', 'source_provenance', 'score_eligible', 'evidence_eligible',
                            'tailoring_eligible')
                if row.get(key) != by_id[row['requirement_id']].get(key)
            )),
            'lane_counts': dict(Counter(d['lane'] for d in scope['decisions'].values())),
            'blocking_count': len(blocked),
            'blocking_reasons': dict(Counter(d['reason'] for d in blocked.values())),
            'qualification_status': 'unresolved' if blocked else (
                'assessable' if any(d['applied'] in ('required', 'core', 'deal_breaker')
                                    for d in scope['decisions'].values()) else 'no_primary_qualification'
            ),
            'blocking_ids': sorted(blocked),
        }
        if mode == 'current_saved_profile':
            lines = jd.splitlines()
            results[mode]['blocking_rows'] = [
                {'requirement_id': row['requirement_id'], 'text': row['text'], 'native_lane': row['importance'],
                 'decision': blocked[row['requirement_id']], 'source_binds': source(row, lines) is not None,
                 'allocation_origins': [
                     {'parent': p.get('raw_parent_text'), 'grounding': p.get('grounding')}
                     for p in row.get('source_provenance', ()) if p.get('contributes_scoring_allocation')
                 ]}
                for row in rows if row['requirement_id'] in blocked
            ]
    return {'application_id': case['application_id'], 'jd_sha256': case['jd_sha256'],
            'historical_receipt_id': case['historical_verification_id'], 'variants': results}


def restore_authority(case, isolation, downloads, protected):
    root = isolation / ('app-' + str(case['application_id']))
    database = root / 'data/applications.db'
    if root.exists():
        raise ValueError('Isolation directory already exists')
    source_path = Path(case['database'])
    archive_root = downloads / 'bonus_live_test_backup_20261128'
    with closing(readonly_db(source_path)) as db:
        historical_row = historical_receipt(db, case)
        historical = json.loads(historical_row['result_json'])
        report = application_report(db, case['application_id'])
        jd = checked_jd(report, case, protected)
        generation = _generation_from_row(db.execute(
            _JOIN_SQL + ' WHERE versions.application_id=? AND versions.generation_id=?',
            (case['application_id'], case['generation_id']),
        ).fetchone())
        snapshot = build_phase8_generation_snapshot_fingerprint(generation)
        if snapshot != historical['verified_generation_snapshot_fingerprint']:
            raise ValueError('Historical fitted generation changed')
        fit = generation['fit_result']
        frozen = fit['fitting_input_snapshot']['source_artifact']
        base, resume = read_base(db, {'application_id': case['application_id']}, frozen, archive_root)
        old_base = historical['selected_base_analysis']['document_analysis']
        original_docx = Path(case['fitted_docx_path'])
        expected_final = historical['document_analysis']['final_document_sha256']
        if (text_hash(resume) != old_base['resume_text_sha256'] or old_base['jd_text_sha256'] != text_hash(jd)
                or digest(original_docx) != expected_final):
            raise ValueError('Historical documents no longer match their saved authorities')
        relative_docx = Path(fit['docx_path'])
        owned = root / relative_docx
        owned.resolve().relative_to(root.resolve() / 'outputs')
        owned.parent.mkdir(parents=True)
        copyfile(original_docx, owned)
        if digest(owned) != expected_final:
            raise ValueError('Isolated DOCX must be an exact copy')
        fresh_base = current_base(report, jd, resume)
        database.parent.mkdir()
        with closing(sqlite3.connect(database)) as clone:
            db.backup(clone)

    previous_db_path = tailoring_version_manager.DB_PATH
    tailoring_version_manager.DB_PATH = database
    try:
        with chdir(root):
            receipt = build_phase8_verification(baseline_report=fresh_base, generation_state=generation, raw_jd_text=jd)
            if (receipt['document_analysis']['final']['resume_text_sha256']
                    != historical['document_analysis']['final']['resume_text_sha256']
                    or receipt['verification_fingerprint'] == historical['verification_fingerprint']
                    or receipt['verified_generation_snapshot_fingerprint'] != snapshot):
                raise ValueError('Current verification did not retain exact historical document and generation identity')
            receipt['selected_base_bonus_binding'] = bind_selected_base_docx(
                receipt['selected_base_analysis']['document_analysis'], {**frozen, 'artifact_bytes': base},
            )
            stored = save_tailoring_verification(application_id=case['application_id'],
                                                  generation_id=case['generation_id'], result=receipt)
            with closing(readonly_db(database)) as clone:
                if historical_receipt(clone, case)['result_json'] != historical_row['result_json']:
                    raise ValueError('Historical receipt changed in the isolated copy')
                persisted = json.loads(clone.execute(
                    'SELECT result_json FROM application_tailoring_verifications WHERE verification_id=?',
                    (stored['verification_id'],),
                ).fetchone()[0])
            projection = project_verified_phase8(
                persisted, generation, raw_jd=jd, frozen_base_bytes=base, final_path=owned, policy=POLICY,
            )
    finally:
        tailoring_version_manager.DB_PATH = previous_db_path
    return {'application_id': case['application_id'], 'status': 'current_phase8_in_isolated_copy',
            'isolated_database': str(database), 'isolated_docx_path': str(owned),
            'generation_id': case['generation_id'], 'historical_verification_id': case['historical_verification_id'],
            'current_verification_id': stored['verification_id'],
            'phase8_fingerprint': stored['verification_fingerprint'],
            'historical_receipt_unchanged': True,
            'qualification_match': [projection[side]['qualification_match'] for side in ('base', 'fitted')],
            'scope_sha256': projection['scope']['scope_sha256']}


def control_preflight(db, case, protected):
    app = case['application_id']
    report = application_report(db, app)
    jd = checked_jd(report, case, protected)
    path = Path(case.get('observed_base_docx_path') or case['base_location']['path'])
    expected = case.get('observed_base_docx_sha256') or case['base_docx_sha256']
    if digest(path) != expected:
        raise ValueError('Prepared control Base changed')
    base = current_base(report, jd, read_resume_docx(str(path), preserve_complete_text=True))
    candidate = build_candidate_analysis(base['stable_analysis'], jd, policy=POLICY)
    confirmation = db.execute('SELECT 1 FROM phase9f_application_confirmations WHERE application_id=?',
                              (app,)).fetchone()
    problems = Counter(d['reason'] for d in candidate['scope']['decisions'].values() if d['blocking'])
    return {'application_id': app, 'role': case['role'], 'status': 'base_and_jd_preflight', 'jd_sha256': text_hash(jd),
            'base_docx_sha256': expected, 'base_docx_path': str(path), 'phase9f_confirmation_present': bool(confirmation),
            'qualification_match': candidate['measurements']['qualification_match'],
            'qualification_blockers': dict(problems), 'scope_sha256': candidate['scope']['scope_sha256'],
            'paid_fit_authorized': False}


def independent_geometry(case, isolation, libreoffice):
    docx = Path(case['fitted_docx_path']).resolve()
    expected = case['fitted_docx_sha256']
    if digest(docx) != expected:
        raise ValueError('Archived App 12 input differs from its saved exact DOCX')
    output = isolation / 'app12-geometry'
    output.mkdir(parents=True)
    rendered = output / (docx.stem + '.pdf')
    process = run([str(libreoffice), f"-env:UserInstallation={(output / 'profile').as_uri()}",
                   '--headless', '--nologo', '--nodefault', '--nofirststartwizard',
                   '--convert-to', 'pdf', '--outdir', str(output), str(docx)],
                  check=False, capture_output=True, text=True, timeout=60)
    if process.returncode or not rendered.is_file():
        raise ValueError(f'App 12 renderer did not produce a PDF: {process.stderr.strip()}')
    if digest(docx) != expected:
        raise ValueError('Archived App 12 input changed during independent render')
    pdf = PdfReader(rendered)
    if len(pdf.pages) != 1 or not pdf.pages[0].extract_text().strip():
        raise ValueError('Independent App 12 render does not verify a nonempty one-page document')
    return {'pages': 1, 'pdf_sha256': digest(rendered), 'pdf_path': str(rendered),
            'docx_sha256': expected, 'media_box_pt': [float(x) for x in pdf.pages[0].mediabox]}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--recovery', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--isolation', type=Path, required=True)
    parser.add_argument('--libreoffice', type=Path, required=True)
    parser.add_argument('--downloads', type=Path, default=Path.home() / 'Downloads')
    args = parser.parse_args()
    archive = json.loads(args.recovery.read_text(encoding='utf-8-sig'))
    packet = args.downloads / 'Job-AI-Helper-B221-V2-Qualification/B2.24a-human-review-packet.zip'
    if digest(packet) != archive['holdout_packet_sha256']:
        raise ValueError('Independent holdout packet changed')
    with ZipFile(packet) as holdout:
        protected = {job['raw_jd_sha256'] for job in json.loads(holdout.read('frozen_jd_sources.json'))['jobs']}
    cases = {c['application_id']: c for c in archive['cases']}
    if args.output.exists() or args.isolation.exists():
        parser.error('Choose new manifest and isolation paths')
    isolation = args.isolation.resolve()
    geometry = independent_geometry(cases[12], isolation, args.libreoffice.resolve())
    restored = [restore_authority(cases[app], isolation, args.downloads, protected)
                for app in (156, 12)]
    for case in archive['planned_six_case_slate']:
        authority = next((row for row in restored if row['application_id'] == case['application_id']), None)
        if authority:
            case['status'] = authority['status']
            case['current_authority'] = authority
    archive.update(
        version='b221-canary-readiness-v2',
        independent_app12_geometry=geometry,
        open_release_gates=['independent_adjudication_pending', 'three_controls_need_assessable_scope_and_current_fit',
                            'separate_paid_authorizations_pending'],
    )
    with closing(readonly_db(Path('data/applications.db'))) as db:
        archive['qualification_source_audits'] = [source_audit(db, cases[a], protected) for a in (154, 155)]
        sources = [cases[149], *archive['generation_prospects']]
        archive['control_preflight'] = [control_preflight(db, c, protected) for c in sources]
    pending = {row['application_id']: row for row in archive['control_preflight']}
    for case in archive['planned_six_case_slate']:
        if case['application_id'] in pending:
            preflight = pending[case['application_id']]
            case.update(status=('held_unresolved_qualification_scope' if preflight['qualification_blockers']
                                else 'control_fit_pending'), control_preflight=preflight)
    with args.output.open('x', encoding='utf-8') as output:
        json.dump(archive, output, indent=2, ensure_ascii=False)
    print('Restored current isolated Phase 8 authority:', [r['application_id'] for r in restored])


if __name__ == '__main__':
    main()
