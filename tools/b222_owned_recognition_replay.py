"""Measure the B2.22 ownership candidates on an archived, exact App 158 pair."""
from argparse import ArgumentParser
from contextlib import closing
import json
from pathlib import Path

from database.tailoring_generation_control import _JOIN_SQL, _generation_from_row
from tailoring.owned_application_recognition_development import (
    API_POLICY, DEPLOYMENT_POLICY, FULLSTACK_POLICY, api_development, deployment, fullstack_project,
)
from tailoring.phase8_verification import build_phase8_generation_snapshot_fingerprint
from tailoring.verified_project_evidence_v1 import read_project_evidence
from tools.b221_canary_readiness import application_report, historical_receipt
from tools.b221_canary_recovery import digest, read_base, readonly_db


def project_readback(content, digest, titles, project_id):
    source = read_project_evidence(content, expected_sha256=digest, project_titles=titles)
    return {
        'docx_sha256': digest,
        'fullstack': fullstack_project(project_id, source, actual_document_only=True).__dict__,
        'wording_labels': [
            {'text': row.text, 'evidence_id': row.evidence_id, 'api': api_development(row.text),
             'deployment': deployment(row.text), 'fullstack': fullstack_project(project_id, [row]).label}
            for row in source if row.project_id == project_id
        ],
    }


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('--readiness', type=Path, required=True)
    p.add_argument('--downloads', type=Path, default=Path.home() / 'Downloads')
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    archive = json.loads(args.readiness.read_text(encoding='utf-8'))
    case = next(c for c in archive['cases'] if c['application_id'] == 158 and c['status'] == 'current_exact_replay')
    with closing(readonly_db(Path(case['database']))) as db:
        baseline = application_report(db, 158)
        receipt = json.loads(historical_receipt(db, case)['result_json'])
        state = _generation_from_row(db.execute(_JOIN_SQL + ' WHERE versions.application_id=158 '
                                                'AND versions.generation_id=?', (case['generation_id'],)).fetchone())
        if build_phase8_generation_snapshot_fingerprint(state) != receipt['verified_generation_snapshot_fingerprint']:
            raise ValueError('Archived generation is not the exact verified App 158')
        fitted = state['fit_result']
        source = fitted['fitting_input_snapshot']['source_artifact']
        base, _ = read_base(db, case, source, args.downloads / 'bonus_live_test_backup_20261128')
        project = next(row for row in state['projects']['candidate_project_ranking']
                       if row['title'] == 'Job AI Helper')
        project_id = project['project_id']
        final_titles = {row['project_id']: row['display_title']
                        for row in fitted['tailored_projects_used']['recommended_projects']}
        id_by_title = {name: key for key, name in final_titles.items()}
        base_titles = {id_by_title.get(row['title'], row['title']): row['title']
                       for row in baseline['resume_profile']['projects']}
        stored_links = [r for r in project['requirement_matches']
                        if 'frontend and backend' in r['requirement_text'].casefold()]
    path = Path(case['fitted_docx_path'])
    if digest(path) != case['fitted_docx_sha256'] or digest(path) != receipt['document_analysis']['final_document_sha256']:
        raise ValueError('Fitted DOCX authority differs')
    result = {'generation_id': case['generation_id'], 'jd_sha256': case['jd_sha256'],
              'project_id': project_id, 'saved_ranking_links': stored_links,
              'candidate_policies': [FULLSTACK_POLICY, API_POLICY, DEPLOYMENT_POLICY],
              'baseline_scorer': archive['native_scorer'],
              'base': project_readback(base, case['base_docx_sha256'], base_titles, project_id),
              'fitted': project_readback(path.read_bytes(), case['fitted_docx_sha256'], final_titles, project_id)}
    with args.output.open('x', encoding='utf-8') as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print('App 158 exact project readback:', result['base']['fullstack']['label'], result['fitted']['fullstack']['label'])


if __name__ == '__main__':
    main()
