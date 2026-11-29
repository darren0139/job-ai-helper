"""Compare frozen V2 and the V3 development candidate on known, allowlisted cases."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
from zipfile import ZipFile

from analysis_stability import qualification_first_v1 as v1
from analysis_stability import qualification_first_v2 as v2
from analysis_stability import qualification_first_v3 as v3
from analysis_stability.stable_evidence_scoring import SCORING_VERSION
from database.tailoring_generation_control import _JOIN_SQL, _generation_from_row
from tailoring.phase8_verification import build_phase8_verification
from tools.b221_canary_readiness import application_report, historical_receipt
from tools.b221_canary_recovery import current_base, digest, read_base, read_resume_docx, readonly_db, text_hash


def compare(stable, raw):
    if stable['scoring_version'] != SCORING_VERSION:
        raise ValueError('Expected pinned native scorer')
    rows = stable['canonical_requirements']
    earlier = v1.build_scope(rows, raw, policy=v2.POLICY)
    candidate = v3.build_scope(rows, raw)
    measurements = [
        v1.score_candidate(projection, scope)
        for scope, projection in ((earlier, v1.project_rows(rows, raw, earlier)),
                                  (candidate, v3.project_rows(rows, raw, candidate)))
    ]
    blocked = {rid: row for rid, row in candidate['decisions'].items() if row['blocking']}
    return {
        'v2_blockers': len(measurements[0]['qualification_blockers']),
        'v3_blockers': len(blocked),
        'v3_blocker_reasons': dict(Counter(row['reason'] for row in blocked.values())),
        'qualification_match': [m['qualification_match'] for m in measurements],
        'status': ('unresolved' if blocked else 'no_assessable_primary'
                   if measurements[1]['qualification_match'] is None else 'assessable'),
        'changes': [{'id': row['requirement_id'], 'text': row['text'],
                     'v2': earlier['decisions'][row['requirement_id']],
                     'v3': candidate['decisions'][row['requirement_id']],
                     'span': candidate['source_span_provenance'].get(row['requirement_id'])}
                    for row in rows if earlier['decisions'][row['requirement_id']] !=
                    candidate['decisions'][row['requirement_id']]],
    }


def archived_report(db, entry, report, raw, downloads):
    # App 158 already has current exact native before/after evidence.
    receipt = json.loads(historical_receipt(db, entry)['result_json'])
    if entry['status'] == 'current_exact_replay':
        return receipt['selected_base_analysis']['stable_analysis'], receipt['after_stable_analysis']
    generation = _generation_from_row(db.execute(
        _JOIN_SQL + ' WHERE versions.application_id=? AND versions.generation_id=?',
        (entry['application_id'], entry['generation_id']),
    ).fetchone())
    frozen = generation['fit_result']['fitting_input_snapshot']['source_artifact']
    content, text = read_base(db, {'application_id': entry['application_id']}, frozen,
                              downloads / 'bonus_live_test_backup_20261128')
    fitted = Path(entry['fitted_docx_path'])
    if (text_hash(text) != entry['base_text_sha256'] or digest(fitted) != entry['fitted_docx_sha256']
            or frozen['sha256'] != entry['base_docx_sha256'] or len(content) != frozen['byte_size']):
        raise ValueError('Archive document identities differ')
    generation = deepcopy(generation)
    generation['fit_result']['docx_path'] = str(fitted)
    current = build_phase8_verification(baseline_report=current_base(report, raw, text),
                                        generation_state=generation, raw_jd_text=raw)
    if not current.get('comparison_valid'):
        raise ValueError('Archived DOCX pair no longer compares under the pinned scorer')
    return current['selected_base_analysis']['stable_analysis'], current['after_stable_analysis']


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--readiness', type=Path, required=True)
    parser.add_argument('--downloads', type=Path, default=Path.home() / 'Downloads')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads(args.readiness.read_text(encoding='utf-8'))
    packet = args.downloads / 'Job-AI-Helper-B221-V2-Qualification/B2.24a-human-review-packet.zip'
    if digest(packet) != manifest['holdout_packet_sha256']:
        raise ValueError('Independent review packet differs from prior checkpoint')
    with ZipFile(packet) as archive:
        protected = {job['raw_jd_sha256'] for job in json.loads(archive.read('frozen_jd_sources.json'))['jobs']}
    inputs = {row['application_id']: row for row in manifest['cases'] if row['status'] != 'blocked'}
    inputs.update({row['application_id']: row for row in manifest['control_preflight']})
    results = []
    for app in (154, 155, 149, 140, 152, 158, 156, 12):
        entry = inputs[app]
        db_path = Path(entry.get('database') or 'data/applications.db')
        with closing(readonly_db(db_path)) as db:
            report = application_report(db, app)
            raw = report['raw_jd_text']
            if text_hash(raw) in protected or text_hash(raw) != entry['jd_sha256']:
                raise ValueError('Development JD changed or belongs to independent review')
            if 'fitted_docx_path' in entry:
                reports = archived_report(db, entry, report, raw, args.downloads)
                document_shas = {'base': entry['base_docx_sha256'], 'fitted': entry['fitted_docx_sha256']}
            else:
                path = Path(entry['base_docx_path'])
                if digest(path) != entry['base_docx_sha256']:
                    raise ValueError('Control Base DOCX bytes differ')
                base = current_base(report, raw, read_resume_docx(str(path), preserve_complete_text=True))
                reports = [base['stable_analysis']]
                document_shas = {'base': entry['base_docx_sha256']}
            output = {role: compare(stable, raw) for role, stable in zip(('base', 'fitted'), reports)}
            results.append({'application_id': app, 'jd_sha256': entry['jd_sha256'], 'document_hashes': document_shas,
                            **output})
    with args.output.open('x', encoding='utf-8') as output:
        json.dump({'policy': v3.POLICY, 'v2_policy': v2.POLICY, 'scorer': SCORING_VERSION,
                   'holdout_packet_sha256': digest(packet), 'cases': results}, output, indent=2, ensure_ascii=False)
    for row in results:
        print(row['application_id'], row['base']['v2_blockers'], row['base']['v3_blockers'],
              row['base']['status'], row['base']['qualification_match'])


if __name__ == '__main__':
    main()
