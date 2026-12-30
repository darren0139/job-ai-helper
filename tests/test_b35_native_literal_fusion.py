"""Opt-in controlled native fusion fixture; no application DB or provider needed.

Run explicitly with JOB_AI_B35_NATIVE_FUSION_DIR set to a new artifact directory.
Only admission is fixture-backed; construction, CAR, merger and readback are real.
This is not a Phase 8 scoring or production-manager acceptance run.
"""
import json
import os
import socket
import sqlite3
import unittest
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from tests.test_optimizer_consolidation_b234 import row
from tests.test_project_narrative_b239b import items, project

A = 'Developed REST APIs for request management and implemented schema validation.'
B = 'Implemented REST endpoints for request management and added retry handling.'
EXTRA = 'Configured Prometheus monitoring for service availability.'
NEGATIVE = B.replace('request management', 'user management')


@unittest.skipUnless(os.environ.get('JOB_AI_B35_NATIVE_FUSION_DIR'),
                     'Explicit native artifact directory required')
class NativeLiteralFusion(unittest.TestCase):
    def test_controlled_native_fusion(self):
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
        from tailoring.b228h_candidate_search import propose_complete
        from tailoring.project_narrative_b239b import (
            literal_fusion, literal_credit, visible_literal_fusion_sources,
            authenticated_quality, reintroduced,
        )
        from tailoring.evidence_redundancy_audit_b239a import read_fitted_projects
        from resume_builder import docx_projects_skills_replacer as renderer
        from resume_builder.pdf_layout_geometry import measure_resume_layout
        from types import ModuleType

        out = Path(os.environ['JOB_AI_B35_NATIVE_FUSION_DIR']).resolve()
        out.mkdir(parents=True, exist_ok=False)
        report = {'scope': 'controlled_native_fixture', 'phase8_exercised': False,
                  'admission': 'frozen synthetic fixture', 'cases': {}, 'status': 'FAIL'}

        def screen(second):
            r = {**row(A, second), 'title': 'Service'}
            p = project(r)
            source = items(r, EXTRA)
            source[-1]['metadata']['bullet_text'] = EXTRA
            source[-1]['hits'] = [{'requirement_id': 'req_monitor', 'importance': 'core',
                                   'proposed_label': 'direct', 'restores_base': False,
                                   'reason': 'retrieval_signal'}]
            admission = {'skills': [], 'projects': [], 'bullets': [
                {**i, 'current_project': r['title'], 'project': r['title']} for i in source]}
            fit = {'tailored_projects_used': p, 'tailored_skills_used': {'skill_lines': []},
                   'project_header_layout_used': 'stacked'}
            settings = {'allow_bullet_fusion': True, 'adaptive_skills_mode': 'full_pool_optimized',
                        'max_bullets_per_project': 4}
            fake = ModuleType('tailoring.b228h_evidence_pool')
            fake.screen_pool = lambda *a, control=None: (deepcopy(admission), {})
            with patch.dict('sys.modules', {'tailoring.b228h_evidence_pool': fake}):
                candidates, diag = propose_complete({'projects': []}, p, fit,
                    {'canonical_requirements': []}, {}, settings)
            return r, candidates, diag['b35_literal_fusion_counts']

        def render(name, r):
            print('Native fusion:', name, flush=True)
            d = Document()
            sec = d.sections[0]
            sec.page_width, sec.page_height = Inches(8.5), Inches(11)
            sec.left_margin = sec.right_margin = Inches(0.75)
            sec.top_margin = sec.bottom_margin = Inches(0.75)
            style = d.styles['Normal']
            style.font.name, style.font.size = 'Arial', Pt(11)
            style.paragraph_format.space_after = Pt(3)
            d.add_paragraph('PROJECTS')
            d.add_paragraph(r['title'])
            for text in r['draft_bullets']:
                d.add_paragraph('• ' + text)
            d.add_paragraph('SKILLS')
            d.add_paragraph('Tools: Git')
            path = out / (name + '.docx')
            d.save(path)
            with patch.object(renderer, 'PREVIEW_DIR', out):
                pdf = renderer.convert_docx_to_pdf_if_possible(path)
            self.assertIsNotNone(pdf, 'LibreOffice conversion required')
            digest = sha256(path.read_bytes()).hexdigest()
            with pymupdf.open(str(pdf)) as doc:
                self.assertEqual(len(doc), 1)
                text = ' '.join(doc[0].get_text().split())
                for bullet in r['draft_bullets']:
                    self.assertIn(bullet, text)
            fit = {'docx_path': str(path), 'docx_sha256': digest, 'page_count': 1,
                   'fit_one_page': True, 'tailored_projects_used': project(r)}
            read_fitted_projects(fit, path.read_bytes())
            self.assertIsNotNone(authenticated_quality(fit, digest))
            self.assertIsNone(authenticated_quality(fit, '0' * 64))
            geometry = measure_resume_layout(pdf, path)
            self.assertEqual(geometry['status'], 'measured')
            page = geometry['pages'][0]
            self.assertEqual(page['text_below_body_pt'], 0)
            report['cases'][name] = {'docx_sha256': digest,
                'pdf_sha256': sha256(Path(pdf).read_bytes()).hexdigest(),
                'bullets': r['draft_bullets'], 'geometry': page,
                'literal_credit': literal_credit(project(r))}
            return page['unused_bottom_body_pt']

        try:
            original, candidates, counts = screen(B)
            report['positive_counts'] = counts
            _, negative, negative_counts = screen(NEGATIVE)
            report['negative_counts'] = negative_counts
            self.assertIsNone(literal_fusion(A, NEGATIVE))
            self.assertFalse(any(c.get('b239b_method') == 'literal_shared_clause_fusion' for c in negative))
            self.assertEqual(sum(negative_counts['constructed'].values()), 0)
            fused = literal_fusion(A, B)
            self.assertIsNotNone(fused)
            baseline = render('baseline', original)
            for name, strategy in [('standalone', 'general_project_narrative'),
                                   ('reinvestment', 'merge_and_reinvest')]:
                self.assertGreaterEqual(counts['shortlisted'][name], 1)
                candidate = next(c for c in candidates if c.get('b239b_method') ==
                                 'literal_shared_clause_fusion' and c['strategy'] == strategy)
                r = candidate['projects']['recommended_projects'][0]
                self.assertEqual(r['draft_bullets'], [fused] + ([EXTRA] if name == 'reinvestment' else []))
                if name == 'standalone':
                    self.assertEqual(visible_literal_fusion_sources(original, r), (A, B))
                else:
                    self.assertEqual(r['draft_bullets'][:-1], standalone['draft_bullets'])
                self.assertEqual(literal_credit(project(r)), 1)
                self.assertFalse(reintroduced(project(r)))
                self.assertEqual(set(r['bullet_evidence_priorities'][0]['protected_requirement_ids']),
                                 {'req_0', 'req_1'})
                self.assertEqual(set(r['bullet_evidence_priorities'][0]['supported_requirement_ids']),
                                 {'req_0', 'req_1'})
                if name == 'standalone':
                    standalone = r
                slack = render(name, r)
                report['cases'][name]['net_recovered_vs_baseline_pt'] = round(slack - baseline, 2)
            report['status'] = 'PASS'
        finally:
            (out / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf8')
            print(report['status'], 'controlled native fixture:', out, flush=True)
