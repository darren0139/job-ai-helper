"""Focused V3.9 before-fitting dedupe tests; pure, without database or DOCX mutation."""
from __future__ import annotations
import unittest
from copy import deepcopy
from tailoring.phase9f_prefit_dedupe_v39 import (
    dedupe_prepared_projects, _same_work, _metadata, _rank, VERSION)

CI_BASE = ('Created a corpus regression and audit runner in GitHub Actions CI on Linux and Windows '
           'to verify ranking, rule resolution, and session workflows for a catalog.')
CI_LIB = ('Wrote automated unit tests and configured GitHub Actions CI for Linux and Windows '
          'to compile the service, check its dependencies, and probe startup health.')
COVER = 'Built an editable order confirmation generator from cart details and delivery preferences.'
DB_BASE = 'Configured PostgREST data access with Row-Level Security to enable real-time queries for inventory updates.'
DB_LIB = 'Set up PostgREST data access and enforced Row-Level Security policies for inventory records.'


ASSET_BULLETS = [
    'Created a C++ asset manager to centralise asset loading in a custom simulator engine.',
    'Built a C++ asset manager for a custom simulator engine to centralize asset loading.',
]
COIL_BULLETS = [
    'Implemented image attachment support using Coil in a mobile app.',
    'Integrated the mobile app build and implemented image attachment support using Coil.',
]
SLIDER_BULLETS = [
    'Implemented UI sliders and level-locking screens for a puzzle game to support player progression.',
    'Implemented UI sliders and level-locking screens for a puzzle game to support progression.',
]


def project(title, bullets, sources, points=None):
    return {'display_title': title, 'draft_bullets': list(bullets),
            'selected_blueprint_bullets': list(bullets),
            'selected_bullet_sources': [list(s) for s in sources],
            'bullet_decision_receipts': [
                {'bullet': b, 'sources': list(s)} for b, s in zip(bullets, sources)],
            'bullet_evidence_priorities': [
                {'bullet_text': b, 'evidence_value': points[i] if points else 0.0,
                 'supported_requirement_ids': ['testing'] if i < 2 else [],
                 'protect_during_fitting': False}
                for i, b in enumerate(bullets)]}


class PrefitDedupeTests(unittest.TestCase):
    def test_same_source_achievements(self):
        distinct = 'Integrated spatial audio and input calibration into a custom simulator engine.'
        projects = [
            project('Canopy Simulator', [*ASSET_BULLETS, distinct], [['library']] * 3),
            project('Recipe Notebook', COIL_BULLETS, [['base']] * 2),
            project('Puzzle Board', SLIDER_BULLETS, [[], []]),
        ]
        got = dedupe_prepared_projects({'recommended_projects': projects})
        self.assertEqual([p['draft_bullets'] for p in got['recommended_projects']],
                         [[ASSET_BULLETS[0], distinct], [COIL_BULLETS[1]], [SLIDER_BULLETS[0]]])
        self.assertEqual([r['match_reason'] for r in got['_v39_auto_dedupe']['removals']],
                         ['equivalent_achievement'] * 3)

    def test_keeps_distinct_outcome_and_unique_requirement_witness(self):
        distinct = "Added offline image attachment retry using Coil and reduced failed uploads by 20%."
        row = project('Recipe Notebook', [*COIL_BULLETS, distinct], [['base']] * 3)
        row['bullet_evidence_priorities'][0]['supported_requirement_ids'].append('mobile-requirement')
        got = dedupe_prepared_projects({'recommended_projects': [row]})
        self.assertEqual(got['recommended_projects'][0]['draft_bullets'], [*COIL_BULLETS, distinct])

    def test_readback_distinguishes_a_duplicate_from_verified_removal(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from docx import Document
        from tailoring.phase9f_prefit_dedupe_v39 import verify_saved_fit_removals

        with TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / 'outputs' / 'tailored_resumes' / 'app_1_test.docx'
            path.parent.mkdir(parents=True)
            row = project('Puzzle Board', SLIDER_BULLETS, [[], []])
            fitted = dedupe_prepared_projects({'recommended_projects': [row]})
            fit = {'docx_path': path, 'fit_one_page': True,
                   'v39_auto_dedupe': fitted['_v39_auto_dedupe'], 'tailored_projects_used': fitted}
            doc = Document()
            doc.add_heading('Projects')
            doc.add_paragraph('Puzzle Board')
            doc.add_paragraph(SLIDER_BULLETS[0], style='List Bullet')
            doc.save(path)
            self.assertEqual(verify_saved_fit_removals(fit, repo_root=root, application_id=1)['status'], 'verified')
            historical_fit = deepcopy(fit)
            historical_fit['v39_auto_dedupe']['version'] = (
                'phase9f-v39-pre-fit-dedupe-v4+project-achievement-relationships-v7'
            )
            self.assertEqual(verify_saved_fit_removals(historical_fit, repo_root=root, application_id=1)['status'], 'verified')
            doc.add_paragraph(SLIDER_BULLETS[1], style='List Bullet')
            doc.save(path)
            audit = verify_saved_fit_removals(fit, repo_root=root, application_id=1)
            self.assertEqual(audit['status'], 'partial')
            self.assertEqual(audit['remaining_achievements'][0]['wordings'], SLIDER_BULLETS)
            self.assertEqual(verify_saved_fit_removals(historical_fit, repo_root=root, application_id=1)['status'], 'partial')

    def test_shared_ci_does_not_remove_distinct_contributions(self):
        raw = {'recommended_projects': [project('Order Catalog', [CI_LIB, CI_BASE, COVER],
                        [['library'], ['base'], ['library']], [9, 9, 0])]}
        snapshot = deepcopy(raw)
        result = dedupe_prepared_projects(raw)
        self.assertEqual(raw, snapshot)
        self.assertEqual(result['recommended_projects'][0]['draft_bullets'], [CI_LIB, CI_BASE, COVER])
        self.assertEqual(result['_v39_auto_dedupe']['removals'], [])

    def test_retains_unique_realtime_query_detail(self):
        raw = {'recommended_projects': [project('Inventory Console', [DB_LIB, DB_BASE],
                        [['library'], ['base']], [9, 9])]}
        result = dedupe_prepared_projects(raw)
        self.assertEqual(result['recommended_projects'][0]['draft_bullets'], [DB_LIB, DB_BASE])
        self.assertEqual(result['_v39_auto_dedupe']['removals'], [])

    def test_higher_score_wins_even_if_base(self):
        raw = {'recommended_projects': [project('One', SLIDER_BULLETS,
                        [['library'], ['base']], [3, 12])]}
        self.assertEqual(dedupe_prepared_projects(raw)['recommended_projects'][0]['draft_bullets'],
                         [SLIDER_BULLETS[1]])

    def test_distinct_work_kept(self):
        raw={'recommended_projects': [project('Order Catalog', [CI_LIB, COVER],
                        [['library'], ['library']], [9, 0])]}
        self.assertEqual(dedupe_prepared_projects(raw)['recommended_projects'][0]['draft_bullets'], [CI_LIB, COVER])

    def test_shared_keyword_same_source_kept(self):
        raw={'recommended_projects': [project('Order Catalog', [CI_LIB, CI_BASE],
                        [['library'], ['library']], [9, 9])]}
        self.assertEqual(len(dedupe_prepared_projects(raw)['recommended_projects'][0]['draft_bullets']), 2)

    def test_no_pair_across_projects(self):
        raw={'recommended_projects': [project('One', [CI_LIB], [['library']]),
                                      project('Two', [CI_BASE], [['base']])]}
        self.assertEqual(dedupe_prepared_projects(raw)['_v39_auto_dedupe']['removals'], [])

    def test_identical_wording_dedupes_without_source_tags(self):
        raw={'recommended_projects': [project('One', [CI_BASE, CI_BASE], [[], []])]}
        result=dedupe_prepared_projects(raw)
        self.assertEqual(result['recommended_projects'][0]['draft_bullets'], [CI_BASE])

    def test_unlabelled_nonidentical_refused(self):
        raw={'recommended_projects': [project('One', [CI_LIB, CI_BASE], [[], []])]}
        self.assertEqual(len(dedupe_prepared_projects(raw)['recommended_projects'][0]['draft_bullets']), 2)

    def test_locked_skips(self):
        raw={'recommended_projects': [project('One', [CI_LIB, CI_BASE], [['library'], ['base']])]}
        result=dedupe_prepared_projects(raw, enabled=False)
        self.assertEqual(len(result['recommended_projects'][0]['draft_bullets']), 2)
        self.assertEqual(result['_v39_auto_dedupe']['status'], 'projects_locked')

    def test_preserves_compact_index_alignment(self):
        raw={'recommended_projects': [project('One', SLIDER_BULLETS, [['library'], ['base']], [9, 9])]}
        raw['recommended_projects'][0]['compact_bullets']=['compact lib','compact base']
        got=dedupe_prepared_projects(raw)['recommended_projects'][0]
        self.assertEqual(got['compact_bullets'], ['compact lib'])

    def test_all_project_final_scores_recorded(self):
        raw={'recommended_projects': [project('One', [*SLIDER_BULLETS, COVER],
                                         [['library'], ['base'], ['library']], [9, 9, 0])]}
        got=dedupe_prepared_projects(raw)['_v39_auto_dedupe']['project_scores'][0]
        self.assertEqual([i['saved_evidence_points'] for i in got['bullets']], [9.0, 0.0])

    def test_numerical_high_unknown_protected(self):
        p=project('One',SLIDER_BULLETS,[['library'],['base']],[9, 2])
        p['bullet_evidence_priorities'][1]['protect_during_fitting']=True
        got=dedupe_prepared_projects({'recommended_projects':[p]})
        self.assertEqual(got['recommended_projects'][0]['draft_bullets'], [SLIDER_BULLETS[1]])

if __name__=='__main__': unittest.main()
