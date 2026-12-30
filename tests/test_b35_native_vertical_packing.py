"""Opt-in native vertical layout and content packing with an explicit spacing fixture."""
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
from tests.test_project_narrative_b239b import items


@unittest.skipUnless(os.environ.get('JOB_AI_B35_NATIVE_VERTICAL_DIR'),
                     'Explicit disposable native artifact directory required')
class NativeVerticalPacking(unittest.TestCase):
    def test_controlled_native_vertical_packing(self):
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
        from resume_builder import docx_projects_skills_replacer as renderer
        from resume_builder.pdf_layout_geometry import measure_resume_layout, project_vertical_opportunities
        from resume_builder.source_template_fidelity_b246 import audit_rendered_headers
        from tailoring.b228h_candidate_search import propose_complete
        from tailoring.evidence_redundancy_audit_b239a import read_fitted_projects
        from tailoring.unified_content_quality_b243 import compare
        from tailoring.b35_space_ledger import snapshot, extend, summarize
        from tailoring.project_narrative_b239b import PROOF
        import pymupdf

        out = Path(os.environ['JOB_AI_B35_NATIVE_VERTICAL_DIR']).resolve()
        out.mkdir(parents=True, exist_ok=False)
        report = {'scope': 'controlled_direct_search_and_native_renderer', 'phase8_exercised': False,
                  'status': 'FAIL', 'cases': {}}
        old = 'Implemented PostgreSQL database schema validation and implemented REST API request authentication.'
        rows = [{**row(old), 'title': 'Portal', 'period': 'Jan 2025 - Feb 2025', 'resume_header_tools': ['Python']},
                {**row('Configured Docker deployments.'), 'title': 'Service', 'period': 'Mar 2025 - Apr 2025',
                 'resume_header_tools': ['Docker']}]
        projects = {'recommended_projects': rows}
        skills = {'skill_lines': [{'category': 'Tools & Platforms', 'items': ['Git']}]}
        normal = {'canonical_requirements': []}

        def render(name, content, header):
            print('Native vertical packing:', name, flush=True)
            d = Document()
            section = d.sections[0]
            section.page_width, section.page_height = Inches(8.5), Inches(11)
            section.left_margin = section.right_margin = Inches(.75)
            section.top_margin = section.bottom_margin = Inches(.75)
            d.styles['Normal'].font.name, d.styles['Normal'].font.size = 'Arial', Pt(11)
            d.styles['Normal'].paragraph_format.space_after = Pt(3)
            d.add_paragraph().add_run('PROJECTS').bold = True
            template = d.add_paragraph()
            template.add_run('Original\tJan 2025 - Feb 2025').bold = True
            template.paragraph_format.space_before = Pt(6)
            d.add_paragraph('Python').runs[0].italic = True
            d.add_paragraph('• Built the original application.')
            d.add_paragraph().add_run('SKILLS').bold = True
            d.add_paragraph('Tools & Platforms: Git')
            renderer.replace_projects_section(d, content, max_projects=2, max_bullets_per_project=3,
                spacing_mode='paragraph_spacing', project_spacing_pt=3, after_projects_spacing_pt=0,
                add_spacing_before_first_project=False, project_header_layout=header, project_metadata_style='pipes')
            headings = [p for p in d.paragraphs if p.text.startswith(('Portal', 'Service')) and '\t' in p.text]
            self.assertEqual([p.paragraph_format.space_before.pt for p in headings], [0, 3])
            path = out / (name + '.docx')
            d.save(path)
            with patch.object(renderer, 'PREVIEW_DIR', out):
                pdf = renderer.convert_docx_to_pdf_if_possible(path)
            self.assertIsNotNone(pdf)
            audit = audit_rendered_headers(path, pdf, header)
            self.assertEqual(audit['status'], 'passed', audit)
            with pymupdf.open(str(pdf)) as rendered:
                self.assertEqual(len(rendered), 1)
                actual = ' '.join(rendered[0].get_text().split())
                for r in content['recommended_projects']:
                    for bullet in r['draft_bullets']:
                        self.assertIn(bullet, actual)
            layout = measure_resume_layout(pdf, path, skill_categories=['Tools & Platforms'])
            self.assertEqual(layout['status'], 'measured')
            self.assertEqual(layout['pages'][0]['text_below_body_pt'], 0)
            digest = sha256(path.read_bytes()).hexdigest()
            fit = {'docx_path': str(path), 'pdf_path': str(pdf), 'docx_sha256': digest,
                   'fit_one_page': True, 'page_count': 1, 'tailored_projects_used': content,
                   'tailored_skills_used': skills, 'project_header_layout_used': header,
                   'layout_geometry': layout, 'b246_format_fidelity': audit}
            read_fitted_projects(fit, path.read_bytes())
            report['cases'][name] = {'docx_sha256': digest, 'pdf_sha256': sha256(Path(pdf).read_bytes()).hexdigest(),
                                     'geometry': layout['pages'][0], 'header_audit': audit,
                                     'explicit_heading_spacing_pt': [0, 3]}
            return fit

        try:
            before = render('stacked', projects, 'stacked')
            opportunity = project_vertical_opportunities(before['layout_geometry'], projects, before['b246_format_fidelity'])
            report['observed_opportunity'] = opportunity
            self.assertEqual(opportunity['estimated_inline_recovered_rows'], 2, opportunity)
            admission = {'skills': [], 'projects': [], 'bullets': [{**item, 'current_project': r['title'],
                     'project': r['title']} for r in rows for item in items(r)]}
            fake = ModuleType('tailoring.b228h_evidence_pool')
            fake.screen_pool = lambda *a, control=None: (deepcopy(admission), {})
            settings = {'allow_bullet_fusion': True, 'adaptive_skills_mode': 'full_pool_optimized',
                        'max_bullets_per_project': 3, 'project_header_layout': 'auto', 'project_metadata_style': 'pipes'}
            with patch.dict('sys.modules', {'tailoring.b228h_evidence_pool': fake}):
                candidates, _ = propose_complete({'projects': []}, projects, before, normal, {}, settings)
                locked, _ = propose_complete({'projects': []}, projects,
                    {**before, 'project_header_layout_requested': 'stacked'}, normal, {}, settings)
            self.assertTrue(all(c['header_layout'] == 'stacked' for c in locked))
            header = next(c for c in candidates if c['strategy'] == 'compact_project_headers')
            combined = next(c for c in candidates if c['strategy'] == 'layout_and_compaction')
            self.assertNotEqual(header['signature'], combined['signature'])
            inline = render('inline', header['projects'], header['header_layout'])
            self.assertEqual(compare(projects, skills, header['projects'], skills, normal)['status'], 'equivalent')
            compacted = combined['projects']['recommended_projects'][0]
            self.assertEqual(compacted['bullet_evidence_priorities'][0]['protected_requirement_ids'], ['req_0'])
            self.assertTrue(compacted[PROOF][-1]['car_retention']['preserves_minimum'])
            final = render('inline-compacted', combined['projects'], combined['header_layout'])
            self.assertFalse(compare(projects, skills, combined['projects'], skills, normal)['regression'])
            nodes = [snapshot(f, f['docx_sha256']) for f in (before, inline, final)]
            self.assertLess(nodes[0]['free_pt'], nodes[1]['free_pt'])
            self.assertLess(nodes[1]['free_pt'], nodes[2]['free_pt'])
            path = extend([], nodes[0], nodes[1], 'compact_project_headers', 'controlled')
            path = extend(path, nodes[1], nodes[2], 'compact_parallel_action', 'controlled')
            ledger = summarize(path, nodes[0], nodes[2])
            self.assertEqual(ledger['net_consumed_pt'], 0)
            self.assertAlmostEqual(ledger['net_recovered_pt'], nodes[2]['free_pt'] - nodes[0]['free_pt'], places=2)
            report['ledger'] = ledger
            report['status'] = 'PASS'
        finally:
            (out / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf8')
            print(report['status'], 'controlled native vertical fixture:', out, flush=True)
