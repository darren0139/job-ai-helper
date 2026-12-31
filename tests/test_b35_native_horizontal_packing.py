"""Opt-in controlled native horizontal packing test using exact artifacts."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import sqlite3
from types import ModuleType
import unittest
from unittest.mock import patch

from tests.test_optimizer_consolidation_b234 import row
from tests.test_project_narrative_b239b import items, project


@unittest.skipUnless(os.environ.get('JOB_AI_B35_NATIVE_HORIZONTAL_DIR'),
                     'Explicit disposable native artifact directory required')
class NativeHorizontalPacking(unittest.TestCase):
    def test_controlled_native_horizontal_packing(self):
        def denied(*args, **kwargs):
            raise RuntimeError('Offline fixture: network/database access denied')

        with patch.object(socket.socket, 'connect', denied), \
             patch.object(socket.socket, 'connect_ex', denied), \
             patch.object(socket, 'create_connection', denied), \
             patch.object(sqlite3, 'connect', denied):
            self.run_fixture()

    def run_fixture(self):
        from docx import Document
        from docx.shared import Inches, Pt
        import pymupdf
        from resume_builder import docx_projects_skills_replacer as renderer
        from resume_builder.pdf_layout_geometry import measure_resume_layout
        from resume_builder.horizontal_skill_packing_b231a import horizontal_layout_preserved
        from tailoring.b228h_candidate_search import propose_complete
        from tailoring.evidence_redundancy_audit_b239a import read_fitted_projects
        from tailoring.project_narrative_b239b import authenticated_quality, PROOF
        from tests.test_b228h_complete_search import CompletePoolTests

        out = Path(os.environ['JOB_AI_B35_NATIVE_HORIZONTAL_DIR']).resolve()
        out.mkdir(parents=True, exist_ok=False)
        report = {'scope': 'controlled_native_fixture', 'phase8_exercised': False,
                  'status': 'FAIL', 'cases': {}}

        def render(name, projects, skills):
            print('Native horizontal packing:', name, flush=True)
            d = Document()
            section = d.sections[0]
            section.page_width, section.page_height = Inches(8.5), Inches(11)
            section.left_margin = section.right_margin = Inches(.75)
            section.top_margin = section.bottom_margin = Inches(.75)
            style = d.styles['Normal']
            style.font.name, style.font.size = 'Arial', Pt(11)
            style.paragraph_format.space_after = Pt(3)
            d.add_paragraph('PROJECTS')
            for r in projects['recommended_projects']:
                d.add_paragraph(r['title'])
                for text in r['draft_bullets']:
                    d.add_paragraph('• ' + text)
            d.add_paragraph('SKILLS')
            for line in skills['skill_lines']:
                d.add_paragraph(line['category'] + ': ' + ', '.join(line['items']))
            path = out / (name + '.docx')
            d.save(path)
            with patch.object(renderer, 'PREVIEW_DIR', out):
                pdf = renderer.convert_docx_to_pdf_if_possible(path)
            self.assertIsNotNone(pdf, 'LibreOffice conversion required')
            docx_hash = sha256(path.read_bytes()).hexdigest()
            with pymupdf.open(str(pdf)) as rendered:
                self.assertEqual(len(rendered), 1)
                actual = ' '.join(rendered[0].get_text().split())
                for r in projects['recommended_projects']:
                    for bullet in r['draft_bullets']:
                        self.assertIn(bullet, actual)
                for line in skills['skill_lines']:
                    self.assertIn(', '.join(line['items']), actual)
            layout = measure_resume_layout(pdf, path, skill_categories=[line['category']
                                           for line in skills['skill_lines']])
            self.assertEqual(layout['status'], 'measured')
            self.assertEqual(layout['pages'][0]['text_below_body_pt'], 0)
            fit = {'docx_path': str(path), 'docx_sha256': docx_hash, 'page_count': 1,
                   'fit_one_page': True, 'tailored_projects_used': projects,
                   'tailored_skills_used': skills, 'layout_geometry': layout,
                   'project_header_layout_used': 'stacked'}
            read_fitted_projects(fit, path.read_bytes())
            self.assertIsNotNone(authenticated_quality(fit, docx_hash))
            report['cases'][name] = {'docx_sha256': docx_hash,
                    'pdf_sha256': sha256(Path(pdf).read_bytes()).hexdigest(),
                    'geometry': layout['pages'][0]}
            return fit

        try:
            old = 'Implemented PostgreSQL database schema validation and implemented REST API request authentication.'
            original = row(old)
            projects = project(original)
            skills = {'skill_lines': [{'category': 'Tools & Platforms', 'items': ['Git']}]}
            before = render('bullet-before', projects, skills)
            admission = {'skills': [], 'projects': [], 'bullets': [
                {**i, 'current_project': original['title'], 'project': original['title']}
                for i in items(original)]}
            fake = ModuleType('tailoring.b228h_evidence_pool')
            fake.screen_pool = lambda *a, control=None: (deepcopy(admission), {})
            settings = {'allow_bullet_fusion': True, 'max_bullets_per_project': 3,
                        'adaptive_skills_mode': 'full_pool_optimized'}
            with patch.dict('sys.modules', {'tailoring.b228h_evidence_pool': fake}):
                candidates, _ = propose_complete({'projects': []}, projects, before,
                    {'canonical_requirements': []}, {}, settings)
            candidate = next(c for c in candidates if c.get('b239b_method') == 'compact_parallel_action')
            rewritten = candidate['projects']['recommended_projects'][0]
            self.assertEqual(rewritten['bullet_evidence_priorities'][0]['protected_requirement_ids'], ['req_0'])
            self.assertTrue(rewritten[PROOF][-1]['car_retention']['preserves_minimum'])
            self.assertIn(old, [record['text'] for record in rewritten['evidence_records']])
            report['opportunity'] = candidate['native_wrap_opportunity']
            after = render('bullet-after', candidate['projects'], candidate['skills'])
            first, second = [f['layout_geometry']['pages'][0] for f in (before, after)]
            self.assertEqual(first['line_count'] - second['line_count'], 1)
            self.assertGreater(second['unused_bottom_body_pt'], first['unused_bottom_body_pt'])
            report['bullet_recovery_pt'] = round(second['unused_bottom_body_pt'] - first['unused_bottom_body_pt'], 2)

            # Run the ordinary final-density proposal against authenticated
            # frozen Base/JD data from the existing complete-pool fixture.
            fixture = CompletePoolTests()
            fixture.setUp()
            fixture.pool['base_profile']['skills']['Tools'].append('REST APIs')
            fixture.fit['tailored_skills_used']['skill_lines'].append(
                {'category': 'Technical Skills', 'items': ['REST APIs']})
            initial = render('skills-before', fixture.projects, fixture.fit['tailored_skills_used'])
            moves, _ = propose_complete(fixture.pool, fixture.projects, initial, fixture.normal, fixture.base,
                {**fixture.settings, 'adaptive_skills_mode': 'full_pool_optimized', 'final_density_restoration': True})
            inline = next(c for c in moves if c['strategy'] == 'restore_inline_skill'
                          and 'Linux CLI' in c['skills_added'])
            packed = render('skills-after', inline['projects'], inline['skills'])
            self.assertTrue(horizontal_layout_preserved(initial['layout_geometry'], packed['layout_geometry']))
            self.assertEqual(initial['layout_geometry']['pages'][0]['line_count'],
                             packed['layout_geometry']['pages'][0]['line_count'])
            report['skill_added'] = inline['skills_added']
            report['status'] = 'PASS'
        finally:
            (out / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf8')
            print(report['status'], 'controlled native horizontal fixture:', out, flush=True)
