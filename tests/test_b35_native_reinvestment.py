"""Opt-in integrated controlled native packing and evidence reinvestment."""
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


@unittest.skipUnless(os.environ.get('JOB_AI_B35_NATIVE_REINVEST_DIR'),
                     'Explicit disposable native artifact directory required')
class NativeReinvestment(unittest.TestCase):
    def test_integrated_native_reinvestment(self):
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
        from resume_builder.source_template_fidelity_b246 import audit_rendered_headers
        from tailoring.b228h_candidate_search import propose_complete
        from tailoring.b35_space_ledger import snapshot, extend, summarize, bind_selected_campaign_path
        from tailoring.resume_quality_inspector_b254e import read_exact_document_content
        from tailoring.unified_content_quality_b243 import compare
        from tailoring.space_aware_marginal_b239g1 import scope, activity
        from tests.test_b229_recognition import native

        out = Path(os.environ['JOB_AI_B35_NATIVE_REINVEST_DIR']).resolve()
        out.mkdir(parents=True, exist_ok=False)
        report = {'scope': 'controlled_integrated_native_proposals', 'phase8_exercised': False,
                  'status': 'FAIL', 'cases': {}}
        old = 'Implemented PostgreSQL database schema validation and implemented REST API request authentication.'
        extra = 'Implemented Alembic migrations for version-controlled PostgreSQL schema changes.'
        long = ('Designed a multi-stage PostgreSQL migration and recovery workflow covering dependency discovery, '
                'legacy data inventory, schema mapping, transaction isolation, extensive integration testing, '
                'database compatibility checks, incremental reconciliation, migration history preservation, '
                'offline artifact retention, rollback preparation, multiple environment deployment coordination, '
                'backup integrity verification, throughput benchmarking, monitoring dashboards, service recovery '
                'exercises, migration automation, repeated failure injection, infrastructure configuration, '
                'change documentation, stakeholder approval coordination, operational handover, release '
                'validation, and independent audit reporting to support safe automated migration delivery.')
        rows = [{**row(old), 'title': 'Portal', 'period': 'Jan 2025 - Feb 2025', 'resume_header_tools': ['Python']},
                {**row('Configured Docker deployments.'), 'title': 'Service', 'period': 'Mar 2025 - Apr 2025',
                 'resume_header_tools': ['Docker']}]
        projects = {'recommended_projects': rows}
        skills = {'skill_lines': [{'category': 'Tools & Platforms', 'items': ['Git']}]}
        normal = native('Requirements\nExperience with PostgreSQL schema migration and migration automation.',
                        bullets=[old, rows[1]['draft_bullets'][0]], skills=('Git',))
        requirement = normal['canonical_requirements'][0]
        hit = {'requirement_id': requirement['requirement_id'], 'importance': requirement['importance'],
               'restores_base': False, 'reason': 'retrieval_signal', 'proposed_label': 'direct'}
        admitted = items(rows[0], extra, long)
        for item in admitted[1:]:
            item['hits'] = [hit]
            item['metadata']['supported_requirement_ids'] = [requirement['requirement_id']]
        admission = {'skills': [], 'projects': [], 'bullets': [
            {**item, 'current_project': r['title'], 'project': r['title']}
            for r, sources in ((rows[0], admitted), (rows[1], items(rows[1]))) for item in sources]}
        fake = ModuleType('tailoring.b228h_evidence_pool')
        fake.screen_pool = lambda *a, control=None: (deepcopy(admission), {})
        settings = {'allow_bullet_fusion': True, 'adaptive_skills_mode': 'full_pool_optimized',
                    'max_bullets_per_project': 3, 'project_header_layout': 'auto', 'project_metadata_style': 'pipes'}
        exact = {}

        def render(name, content, header):
            print('Native integrated reinvestment:', name, flush=True)
            d = Document()
            section = d.sections[0]
            section.page_width, section.page_height = Inches(8.5), Inches(11)
            section.left_margin = section.right_margin = Inches(.75)
            section.top_margin = section.bottom_margin = Inches(.75)
            d.styles['Normal'].font.name, d.styles['Normal'].font.size = 'Arial', Pt(11)
            d.styles['Normal'].paragraph_format.space_after = Pt(3)
            # Fixed synthetic content consumes realistic body height; these
            # paragraphs are identical in all controlled exact artifacts.
            d.add_paragraph().add_run('EXPERIENCE').bold = True
            for i in range(28):
                d.add_paragraph(f'Controlled fixture record {i+1} with unchanged content.')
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
            path = out / (name + '.docx'); d.save(path)
            with patch.object(renderer, 'PREVIEW_DIR', out):
                pdf = renderer.convert_docx_to_pdf_if_possible(path)
            self.assertIsNotNone(pdf)
            audit = audit_rendered_headers(path, pdf, header)
            self.assertEqual(audit['status'], 'passed', audit)
            with pymupdf.open(str(pdf)) as rendered:
                self.assertEqual(len(rendered), 1)
                printed = ' '.join(rendered[0].get_text().split())
                for r in content['recommended_projects']:
                    for bullet in r['draft_bullets']:
                        self.assertIn(bullet, printed)
            layout = measure_resume_layout(pdf, path, skill_categories=['Tools & Platforms'])
            self.assertEqual(layout['pages'][0]['text_below_body_pt'], 0)
            digest = sha256(path.read_bytes()).hexdigest()
            exact[name], reason = read_exact_document_content(path.read_bytes(), content, require_all_projects=True)
            self.assertIsNotNone(exact[name], reason)
            fit = {'docx_path': str(path), 'pdf_path': str(pdf), 'docx_sha256': digest,
                   'fit_one_page': True, 'page_count': 1, 'tailored_projects_used': content,
                   'tailored_skills_used': skills, 'project_header_layout_used': header,
                   'layout_geometry': layout, 'b246_format_fidelity': audit}
            report['cases'][name] = {'docx_sha256': digest, 'pdf_sha256': sha256(Path(pdf).read_bytes()).hexdigest(),
                                     'geometry': layout['pages'][0], 'header_audit': audit}
            return fit

        try:
            before = render('baseline-stacked', projects, 'stacked')
            with patch.dict('sys.modules', {'tailoring.b228h_evidence_pool': fake}):
                packing, _ = propose_complete({'projects': []}, projects, before, normal, normal, settings)
            candidate = next(c for c in packing if c['strategy'] == 'layout_and_compaction')
            recovered = render('recovered-inline', candidate['projects'], candidate['header_layout'])
            with patch.dict('sys.modules', {'tailoring.b228h_evidence_pool': fake}):
                moves, diagnostics = propose_complete({'projects': []}, candidate['projects'], recovered, normal, normal,
                    {**settings, 'project_header_layout': 'inline', 'final_density_restoration': True})
            short = next(c for c in moves if c['strategy'] == 'restore_distinct_achievement' and c['bullet_added'] == extra)
            costly = next(c for c in moves if c['strategy'] == 'restore_distinct_achievement' and c['bullet_added'] == long)
            self.assertEqual(short['density_cost_hint']['affordability'], 'within_measured_slack')
            self.assertEqual(costly['density_cost_hint']['affordability'], 'exceeds_measured_slack')
            report['affordability'] = {name: move['density_cost_hint'] for name,move in [('distinct',short),('costly',costly)]}
            report['selection_counts'] = diagnostics['density_affordability_counts']
            self.assertTrue(activity(extra) & scope(normal))
            final = render('reinvested', short['projects'], short['header_layout'])
            def quality(first, second):
                a,b=exact[first],exact[second]
                return compare(a['projects'],a['skills'],b['projects'],b['skills'],normal)
            report['quality'] = {'packing': quality('baseline-stacked','recovered-inline'),
                                 'reinvestment': quality('recovered-inline','reinvested')}
            self.assertFalse(report['quality']['packing']['regression'])
            self.assertEqual(report['quality']['reinvestment']['status'], 'improved')
            a,b,c = [snapshot(f,f['docx_sha256']) for f in (before,recovered,final)]
            self.assertLess(a['free_pt'], b['free_pt'])
            self.assertGreater(b['free_pt'], c['free_pt'])
            head = summarize(extend([],a,b,'layout_and_compaction','best_feasible'),a,b)
            tail = summarize(extend([],b,c,'restore_distinct_achievement','best_feasible'),b,c)
            def campaign(path, node):
                return {'best_feasible_space_path': path, 'best_feasible': {**node, 'status': 'verified_feasible'}}
            restoration = {'adopted': True, 'version': 'b250ef2-final-density-v2', 'campaign': campaign(tail,c),
                'incumbent_docx_sha256': b['docx_sha256'], 'incumbent_pdf_sha256': b['pdf_sha256'],
                'pre_restoration_docx_sha256': b['docx_sha256'], 'pre_restoration_pdf_sha256': b['pdf_sha256'],
                'adopted_docx_sha256': c['docx_sha256'], 'adopted_pdf_sha256': c['pdf_sha256'],
                'final_docx_sha256': c['docx_sha256'], 'final_pdf_sha256': c['pdf_sha256']}
            final['b228_live_joint'] = {'adopted': True, 'incumbent_docx_sha256': a['docx_sha256'],
                'incumbent_pdf_sha256': a['pdf_sha256'], 'adopted_docx_sha256': c['docx_sha256'],
                'adopted_pdf_sha256': c['pdf_sha256'], 'campaign': campaign(head,b), 'final_restoration': restoration}
            ledger = bind_selected_campaign_path(final)
            self.assertIsNotNone(ledger)
            self.assertEqual(len(ledger['transitions']), 2)
            self.assertAlmostEqual(ledger['net_recovered_pt'], b['free_pt']-a['free_pt'], places=2)
            self.assertAlmostEqual(ledger['net_consumed_pt'], b['free_pt']-c['free_pt'], places=2)
            report['ledger'] = ledger
            report['status'] = 'PASS'
        finally:
            (out / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf8')
            print(report['status'], 'integrated controlled native fixture:', out, flush=True)
