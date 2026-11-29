"""Read-only exact development-case explanations after the frozen B2.24a evaluation."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
import json
from pathlib import Path

from analysis_stability import qualification_first_v1 as v1
from analysis_stability import qualification_first_v3 as v3
from analysis_stability.mixed_qualification_geometry import mixed_clause_geometry, validate_geometry
from analysis_stability.stable_evidence_scoring import MATCH_VALUES, canonicalise_requirements
from database.tailoring_generation_control import _JOIN_SQL, _generation_from_row
from tailoring.qualification_evidence_potential import _best, calculate_potential
from tailoring.verified_project_evidence_v1 import read_project_evidence
from tools.b221_canary_recovery import current_base, read_base
from hashlib import sha256
from tools.b221_canary_readiness import application_report, checked_jd
from tools.b221_canary_recovery import readonly_db
from tools.b221_v3_development import archived_report
from tools.b224a_frozen_evaluation import json_file


def _visible_observations(archive, db, report, downloads):
    generation = _generation_from_row(db.execute(
        _JOIN_SQL + ' WHERE versions.application_id=? AND versions.generation_id=?',
        (archive['application_id'], archive['generation_id']),
    ).fetchone())
    fit = generation['fit_result']
    base, text = read_base(db, dict(archive), fit['fitting_input_snapshot']['source_artifact'],
                           downloads/'bonus_live_test_backup_20261128')
    base_titles = {str(i): row['title'] for i, row in enumerate(report['resume_profile']['projects'])}
    fitted_titles = {r['project_id']: r.get('display_title') or r['title']
                     for r in fit['tailored_projects_used']['recommended_projects']}
    sources = {}
    for side, bytes_, sha, titles in (
        ('base', base, archive['base_docx_sha256'], base_titles),
        ('fitted', Path(archive['fitted_docx_path']).read_bytes(), archive['fitted_docx_sha256'], fitted_titles),
    ):
        try:
            sources[side] = read_project_evidence(bytes_, expected_sha256=sha, project_titles=titles)
        except ValueError as exc:
            sources[side] = str(exc)
    return sources, base, text, base_titles


def _exact_selected_row(row, independent):
    if isinstance(independent, str):
        observation = {'status': 'owned_project_readback_unavailable', 'reason': independent}
    else:
        label, witness = _best(row, independent)
        observation = {'status': ('candidate_witness_stronger_than_native'
                                   if MATCH_VALUES[label] > row['match_value'] else 'not_established'),
                       'candidate_label': label, 'evidence_id': witness}
    return {'match_label': row['match_label'], 'match_value': row['match_value'],
            'evidence_strength': row['evidence_strength'], 'evidence': row.get('evidence', []),
            'unrecognized_visible_evidence': observation,
            'omitted_verified_evidence': 'comparison unavailable without applicant-attested Library records',
            'capability': 'document_witness_only' if row['match_label'] != 'none' else 'unverified',
            'confirmed_applicant_gap': None}


def _review_grounded_development_row(row):
    sources = [p for p in row.get('source_provenance', ()) if p.get('contributes_scoring_allocation')]
    if len(sources) != 1:
        raise ValueError('Development employer audit lacks a unique native parent')
    source = sources[0]
    grounding = source['grounding']
    section = grounding.get('section')
    parent = source.get('raw_parent_text') or row['text']
    if section == 'requirements':
        expected = 'core'  # dConstruct describes competencies without a minimum or must-have heading.
    elif section == 'preferred':
        expected = 'preferred'
    elif section == 'responsibilities' or ' is hiring ' in parent.casefold():
        expected = 'supporting'
    else:
        expected = 'review'
    return {'reviewed_lane': expected, 'raw_parent': parent, 'raw_line': grounding.get('line_index'),
            'heading': grounding.get('section_heading')}


def explain(db, app, entry, protected, downloads):
    report = application_report(db, app)
    jd = checked_jd(report, entry, protected)
    base, fitted = archived_report(db, entry, report, jd, downloads)
    witnesses, content, resume_text, titles = _visible_observations(entry, db, report, downloads)
    a, b = (value['canonical_requirements'] for value in (base, fitted))
    scope = v3.build_scope(a, jd)
    by_id = {row['requirement_id']: row for row in b}
    rows = []
    for left in a:
        rid = left['requirement_id']
        decision = scope['decisions'][rid]
        review = _review_grounded_development_row(left)
        rows.append({'requirement_id': rid, 'text': left['text'], 'classification': decision,
                     'employer_review': {**review, 'matches': decision['lane'] == review['reviewed_lane']},
                     'parent_fraction': left['group_weight_fraction'],
                     'base': _exact_selected_row(left, witnesses['base']),
                     'fitted': _exact_selected_row(by_id[rid], witnesses['fitted'])})
    applicant = f'app-{app}-base-only-development'
    empty_export = json.dumps({'format': 'verified-project-evidence-v1', 'applicant_scope': applicant,
                               'records': []}).encode()
    try:
        potential = calculate_potential(
            applicant_scope=applicant, base_report=current_base(report, jd, resume_text),
            base_docx=content, base_docx_sha256=entry['base_docx_sha256'],
            project_titles=titles, qualification_scope=scope, library_snapshot=empty_export,
            library_sha256=sha256(empty_export).hexdigest(),
        )
    except ValueError as exc:
        potential = {'status': 'unavailable', 'reason': str(exc)}
    return {'application_id': app, 'jd_sha256': entry['jd_sha256'], 'scope_sha256': scope['scope_sha256'],
            'evidence_potential_base_only': potential,
            'base_docx_sha256': entry['base_docx_sha256'], 'fitted_docx_sha256': entry['fitted_docx_sha256'],
            'archived_factual_review_count': entry['claim_reviews'], 'requirements': rows,
            'measurements': {key: v1.score_candidate(v3.project_rows(native, jd, scope), scope)
                             for key, native in (('base', a), ('fitted', b))}}


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('--readiness', type=Path, required=True)
    p.add_argument('--frozen-evaluation', type=Path, required=True)
    p.add_argument('--downloads', type=Path, default=Path.home()/'Downloads')
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    manifest = json.loads(args.readiness.read_bytes())
    frozen = args.frozen_evaluation/'reviewed-input/frozen_jd_sources.json'
    protected = {r['raw_jd_sha256'] for r in json.loads(frozen.read_bytes())['jobs']}
    archive = {a['application_id']: a for a in manifest['cases']}
    control = {a['application_id']: a for a in manifest['control_preflight']}
    with closing(readonly_db(Path('data/applications.db'))) as db:
        explanations = [explain(db, app, archive[app], protected, args.downloads) for app in (154, 155)]
        results = {}
        for app in (152, 140):
            report = application_report(db, app)
            jd = checked_jd(report, control[app], protected)
            rows = canonicalise_requirements(report['jd_profile'], jd)['requirements']
            if app == 140:
                geometry = mixed_clause_geometry(rows, jd)
                validate_geometry(rows, jd, geometry)
                results[app] = geometry
            else:
                scope = v3.build_scope(rows, jd)
                results[app] = {'jd_sha256': scope['jd_sha256'], 'complete_jd_review': True,
                                'raw_sections': [
                                    {'raw_lines': [1, 5], 'reading': 'organisation and business context'},
                                    {'raw_lines': [6, 14], 'reading': 'future work, collaboration and professional currency'},
                                    {'raw_lines': [15, 23], 'reading': 'explicit technical preferences and general professional qualities'},
                                    {'raw_lines': [24, 29], 'reading': 'culture, benefits and employer offer'},
                                ],
                                'qualification_status': 'no_assessable_primary',
                                'ambiguities': [{'requirement_id': r['requirement_id'], 'text': r['text'],
                                                 **scope['decisions'][r['requirement_id']]}
                                                for r in rows if scope['decisions'][r['requirement_id']]['lane'] == 'ambiguous'],
                                'lanes': dict(Counter(d['applied'] for d in scope['decisions'].values()))}
    json_file(args.output, {'policy': v3.POLICY, 'cases': explanations, 'other_controls': results})
    for row in explanations:
        print(row['application_id'], row['measurements']['base']['lanes']['qualifications'],
              row['measurements']['fitted']['lanes']['qualifications'],
              'employer lane agreements', sum(r['employer_review']['matches'] for r in row['requirements']))
    print('App 140 geometry splits:', len(results[140]['proposed_splits']))


if __name__ == '__main__':
    main()
