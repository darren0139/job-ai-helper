"""Native recognition replay on exact archive bytes, including real Phase 8 and Best-of scoring."""
from argparse import ArgumentParser
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path

from analysis_stability.stable_evidence_scoring import SCORING_VERSION
from database.tailoring_generation_control import _JOIN_SQL, _generation_from_row
from tailoring.phase8_verification import build_phase8_generation_snapshot_fingerprint, build_phase8_verification
from tailoring.phase9f_automatic_bestof_v30 import native_document_score
from tailoring.stable_tailoring_ranking import _deterministic_family_match, build_candidate_evidence_profile
from tools.b221_canary_readiness import application_report, historical_receipt
from tools.b221_canary_recovery import current_base, digest, read_base, readonly_db, text_hash
from tools.b224a_frozen_evaluation import json_file


def native_rows(analysis, ids):
    return {row['requirement_id']: {'label': row['match_label'], 'evidence': row['evidence']}
            for row in analysis['canonical_requirements'] if row['requirement_id'] in ids}


def replay(entry, downloads):
    with closing(readonly_db(Path(entry['database']))) as db:
        n = entry['application_id']
        report = application_report(db, n)
        jd = report['raw_jd_text']
        version = _generation_from_row(db.execute(_JOIN_SQL + ' WHERE versions.application_id=? '
                                                  'AND versions.generation_id=?',
                                                  (n, entry['generation_id'])).fetchone())
        receipt = json.loads(historical_receipt(db, entry)['result_json'])
        if (text_hash(jd) != entry['jd_sha256'] or build_phase8_generation_snapshot_fingerprint(version)
                != receipt['verified_generation_snapshot_fingerprint']):
            raise ValueError('Frozen JD or native generation changed')
        artifact = version['fit_result']['fitting_input_snapshot']['source_artifact']
        content, text = read_base(db, dict(entry), artifact, downloads/'bonus_live_test_backup_20261128')
        if artifact['sha256'] != entry['base_docx_sha256'] or len(content) != artifact['byte_size']:
            raise ValueError('Exact Base bytes differ')
    fitted = Path(entry['fitted_docx_path'])
    if digest(fitted) != entry['fitted_docx_sha256']:
        raise ValueError('Fitted document differs')
    detached = deepcopy(version)
    detached['fit_result']['docx_path'] = str(fitted)
    baseline = current_base(report, jd, text)
    phase8 = build_phase8_verification(baseline_report=baseline, generation_state=detached, raw_jd_text=jd)
    challenger = native_document_score(docx_path=fitted, generation_state=detached, baseline_report=baseline,
                                      raw_jd_text=jd, expected_sha256=entry['fitted_docx_sha256'])
    rows = [r for r in baseline['stable_analysis']['canonical_requirements']
            if r.get('capability_id') in ('fullstack.integration', 'backend.api_development')]
    ids = {r['requirement_id'] for r in rows}
    pool = version['candidate_pool']
    profiles = build_candidate_evidence_profile(pool)['projects']
    by_title = {str(r.get('display_title') or r.get('title')): r for r in pool}
    ranking = {}
    for profile in profiles:
        candidate = by_title.get(profile['title'])
        if candidate is None:
            raise ValueError('Archived project ranking ownership differs')
        result = {}
        for row in rows:
            label, sources, snippets, details = _deterministic_family_match(
                requirement=row, candidate=candidate, project_profile=profile,
            )
            result[row['requirement_id']] = {'label': label, 'evidence_ids': sources, 'snippets': snippets,
                                              'source_comparison': details.get('owned_source_comparison')}
        ranking[profile['title']] = result
    output = {'application_id': n, 'generation_id': entry['generation_id'],
              'jd_sha256': entry['jd_sha256'], 'base_sha256': entry['base_docx_sha256'],
              'fitted_sha256': entry['fitted_docx_sha256'],
              'phase8_before': native_rows(phase8['before_stable_analysis'], ids),
              'phase8_after': native_rows(phase8['after_stable_analysis'], ids),
              'best_of_fitted': native_rows(challenger, ids), 'candidate_ranking': ranking,
              'job_match': [phase8['comparison'][key] for key in ('before_score', 'after_score')],
              'comparable': phase8['comparison_valid']}
    if output['best_of_fitted'] != output['phase8_after'] or not output['comparable']:
        raise ValueError('Same-document Phase 8 and native Best-of evidence disagree')
    return output


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--readiness', type=Path, required=True)
    parser.add_argument('--downloads', type=Path, default=Path.home()/'Downloads')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    archive = json.loads(args.readiness.read_bytes())
    cases = [replay(entry, args.downloads) for entry in archive['cases'] if entry['application_id'] in (158, 12)]
    json_file(args.output, {'scoring_version': SCORING_VERSION, 'document_authority': 'exact_historical_bytes_replayed',
                           'cases': cases})
    print(SCORING_VERSION)
    for case in cases:
        print(case['application_id'], case['job_match'], len(case['phase8_before']), case['comparable'])


if __name__ == '__main__':
    main()
