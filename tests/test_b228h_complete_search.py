"""B2.28h source admission and deterministic move construction."""
from copy import deepcopy
import unittest

from tailoring.b228h_candidate_search import propose_complete, signature, reconsideration_probes
from tailoring.b228h_evidence_pool import screen_pool
from tailoring.project_section_tailor import build_project_candidate_pool
from tests.test_b229_recognition import native


class CompletePoolTests(unittest.TestCase):
    def setUp(self):
        jd = ("Responsibilities\nBuild and support data integration from databases.\n"
              "Requirements\nFamiliarity with Linux or Unix environments.")
        old = "Built a customer dashboard with authentication."
        redundant = "Added accessibility labels and improved dashboard navigation."
        migration = "Migrated company records from PostgreSQL to a managed database."
        self.migration = migration
        profile = {"skills": {"Tools": ["Linux CLI", "C++", "Python"]},
                   "projects": [{"title": "Customer Portal", "bullets": [old]}]}
        library = [
            {"title": "Customer Portal", "category": "project", "description": migration,
             "tools": ["PostgreSQL"], "skills": ["Database migrations"]},
            {"title": "Warehouse App", "category": "project",
             "description": "Ingested historical records from a relational database for reporting.",
             "skills": ["SQL"], "tools": []},
        ]
        self.pool = {"base_profile": profile, "base_sha256": "digest", "library": library,
                     "projects": build_project_candidate_pool(resume_profile=profile, evidence_items=library)}
        row = {"title": "Customer Portal", "display_title": "Customer Portal", "project_id": "p",
               "draft_bullets": [old, redundant], "bullet_evidence_priorities":
                   [{"bullet_index": i, "bullet_text": text} for i, text in enumerate((old, redundant))]}
        self.projects = {"recommended_projects": [row]}
        self.fit = {
            "tailored_projects_used": self.projects,
            "tailored_skills_used": {
                "skill_lines": [{"category": "Programming", "items": ["C++", "Python"]}],
                "adaptive_fit_selection": {"mode": "balanced", "restoration_eligible_skill_keys": ["C++"]},
            },
            "project_header_layout_used": "stacked",
        }
        self.normal = native(jd, bullets=[old, redundant], skills=("C++", "Python"))
        self.base = native(jd, bullets=[old], skills=("Linux CLI", "C++", "Python"))
        self.settings = {"allow_skills_compaction": True, "max_projects": 2,
                         "max_bullets_per_project": 3, "minimum_total_skills": 2}

    def test_complete_admission_reaches_literal_base_and_library(self):
        result, _ = screen_pool(self.pool, self.fit, self.normal, self.base, self.projects, self.settings)
        linux = next(row for row in result["skills"] if row["text"] == "Linux CLI")
        self.assertFalse(linux["previously_shortlisted"])
        self.assertEqual(linux["admission"], "eligible")
        self.assertTrue(any(hit["restores_base"] for hit in linux["hits"]))
        project = next(row for row in result["projects"] if row["title"] == "Warehouse App")
        self.assertEqual(project["admission"], "eligible_substitution")
        migration = next(row for row in result["bullets"] if row["text"] == self.migration)
        self.assertEqual(migration["sources"], ["library"])
        self.assertTrue(migration["hits"])

    def test_b35c2_screening_keeps_internal_and_stale_rows_out_of_visible_additions(self):
        self.pool["base_profile"]["skills"]["capabilities"] = ["UI implementation"]
        self.fit["tailored_skills_used"]["deterministic_skill_ranking"] = [
            {"skill": "Unverified Framework", "category": "Tools & Platforms", "skill_sources": ["resume.tools"]}
        ]
        moves, diagnostic = propose_complete(self.pool, self.projects, self.fit, self.normal, self.base,
                                             {**self.settings, "adaptive_skills_mode": "full_pool_optimized"})
        rows = {row["text"]: row for row in diagnostic["skills"]}
        self.assertEqual(rows["UI implementation"]["admission"], "internal_only")
        self.assertFalse(rows["UI implementation"]["visible_skill_admission"]["eligible"])
        self.assertEqual(rows["Unverified Framework"]["admission"], "not_in_authenticated_current_sources")
        self.assertEqual(rows["PostgreSQL"]["admission"], "eligible")
        self.assertTrue(rows["Linux CLI"]["visible_skill_admission"]["eligible"])
        self.assertTrue(any(hit["restores_base"] for hit in rows["Linux CLI"]["hits"]))
        for move in moves:
            visible = {label for line in move["skills"]["skill_lines"] for label in line["items"]}
            self.assertFalse(visible & {"UI implementation", "Unverified Framework"})

    def test_b35c2_manual_and_locked_skills_are_not_rewritten(self):
        self.fit["tailored_skills_used"]["skill_lines"].append({"category": "Technical Skills", "items": ["UI implementation"]})
        self.pool["base_profile"]["skills"]["capabilities"] = ["UI implementation"]
        original = deepcopy(self.fit)
        for option in ({"lock_skills": True}, {"adaptive_skills_mode": "manual"}):
            moves, diagnostic = propose_complete(self.pool, self.projects, self.fit, self.normal, self.base,
                                                 {**self.settings, **option})
            self.assertEqual(moves, [])
            self.assertEqual(diagnostic["reason"], "locked_or_manual")
            self.assertEqual(self.fit, original)

    def test_underfilled_portfolio_reserves_admitted_additions_once(self):
        from tailoring.portfolio_quality_v311 import _key
        project = {"title": "Warehouse App", "draft_bullets": ["Ingested historical records from a relational database for reporting."]}
        source = {**self.projects, "adaptive_fit_original_projects": [*self.projects["recommended_projects"], project],
                  "adaptive_fit_selection": {"excluded_project_ids": [_key(project)]}}
        fit = {**self.fit, "page_count": 1, "layout_geometry": {"pages": [{
            "unused_bottom_body_pt": 120, "text_above_body_pt": 0, "text_below_body_pt": 0}]}}
        settings = {**self.settings, "adaptive_projects_mode": "portfolio_quality",
                    "adaptive_skills_mode": "full_pool_optimized", "page_density_mode": "maximize",
                    "max_projects": 3, "joint_source_pool": self.pool}
        moves, _ = propose_complete(self.pool, source, fit, self.normal, self.base, settings)
        selected = reconsideration_probes(moves, fit, source, self.normal, settings, [], 3)
        self.assertEqual([row["project_added"] for row in selected], ["Warehouse App"])
        self.assertEqual(selected[0]["projects"]["recommended_projects"][0]["draft_bullets"],
                         self.projects["recommended_projects"][0]["draft_bullets"])
        self.assertEqual(reconsideration_probes(moves, fit, source, self.normal, settings, selected, 3), [])
        self.assertEqual(reconsideration_probes(moves, fit, source, self.normal, settings, [], 0), [])
        self.assertEqual(reconsideration_probes(moves, fit, source, self.normal, settings, [], 1), selected)
        self.assertEqual(reconsideration_probes(list(reversed(moves)), fit, source, self.normal, settings, [], 3), selected)
        # A project initially selected by the proxy can still be removed by
        # one-page fitting. Compare against the actual surviving document.
        selected_then_trimmed = {**source, "adaptive_fit_selection": {"excluded_project_ids": []}}
        self.assertEqual(reconsideration_probes(moves, fit, selected_then_trimmed, self.normal, settings, [], 3), selected)
        self.assertEqual(reconsideration_probes(moves, fit, source, self.normal, {**settings,"lock_projects":True}, [], 3), [])
        fit["layout_geometry"]["pages"][0]["unused_bottom_body_pt"] = 12
        self.assertEqual(reconsideration_probes(moves, fit, source, self.normal, settings, [], 3), [])

    def test_competing_portfolio_projects_share_bounded_native_slots(self):
        from tailoring.portfolio_quality_v311 import _key

        extra = {"title": "Data Pipeline", "category": "project",
                 "description": "Integrated database records into an automated data processing pipeline.",
                 "skills": ["SQL"], "tools": ["Python"]}
        library = [*self.pool["library"], extra]
        pool = {**self.pool, "library": library, "projects": build_project_candidate_pool(
            resume_profile=self.pool["base_profile"], evidence_items=library)}
        excluded = [{"title": row["title"], "draft_bullets": [row["description"]]}
                    for row in (library[1], extra)]
        source = {**self.projects, "adaptive_fit_original_projects": [*self.projects["recommended_projects"], *excluded],
                  "adaptive_fit_selection": {"excluded_project_ids": [_key(row) for row in excluded]}}
        fit = {**self.fit, "page_count": 1, "layout_geometry": {"pages": [{
            "unused_bottom_body_pt": 150, "text_above_body_pt": 0, "text_below_body_pt": 0}]}}
        settings = {**self.settings, "adaptive_projects_mode": "portfolio_quality", "page_density_mode": "maximize",
                    "max_projects": 3, "joint_source_pool": pool}
        moves, _ = propose_complete(pool, source, fit, self.normal, self.base, settings)
        selected = reconsideration_probes(moves, fit, source, self.normal, settings, [], 3)
        self.assertEqual({row["project_added"] for row in selected}, {row["title"] for row in excluded})
        first = reconsideration_probes(moves, fit, source, self.normal, settings, [], 1)
        self.assertEqual(first, selected[:1])
        self.assertEqual(reconsideration_probes(moves, fit, source, self.normal, settings, first, 1), selected[1:])

    def test_combines_skill_and_bullet_with_unique_ordered_signatures(self):
        before = deepcopy(self.fit)
        def propose():
            return propose_complete(self.pool, self.projects, self.fit, self.normal, self.base, self.settings)
        candidates, diagnostics = propose()
        keys = [row["signature"] for row in candidates]
        self.assertEqual(keys, [row["signature"] for row in propose()[0]])
        self.assertEqual(len(keys), len(set(keys)))
        self.assertTrue(any(c.get("skill_added") == "Linux CLI" and c.get("bullet_added") == self.migration
                            for c in candidates))
        self.assertNotIn(signature(self.projects, self.fit["tailored_skills_used"], "stacked"), keys)
        self.assertGreaterEqual(diagnostics["cheap_evaluation_count"], len(candidates))
        timing = diagnostics["search_timing"]
        self.assertGreater(timing["candidate_trial_calls"], 0)
        self.assertGreater(timing["candidate_order_calls"], 0)
        self.assertGreater(timing["evidence_screening_seconds"], 0)
        self.assertGreater(timing["candidate_construction_seconds"], 0)
        self.assertGreater(timing["trial_signature_seconds"], 0)
        self.assertEqual(self.fit, before)

    def test_layout_signal_defers_oversized_moves_without_excluding_sources(self):
        long = self.migration.rstrip(".") + " for " + ("a report used every day " * 43).strip() + "."
        self.pool["projects"][0]["evidence_library_evidence"]["bullets"] = [long]
        def with_space(free):
            return {**self.fit, "layout_geometry": {"pages": [{"unused_bottom_body_pt": free,
                "text_above_body_pt": 0, "text_below_body_pt": 0}]}}
        _, cramped = propose_complete(self.pool, self.projects, with_space(1), self.normal, self.base, self.settings)
        self.assertGreater(cramped["layout_deferred_candidate_count"], 0)
        row = next(item for item in cramped["bullets"] if item["text"] == long)
        self.assertEqual(row["admission"], "eligible")
        self.assertEqual(row["shortlist_reason"], "deferred_by_current_page_space_estimate")
        _, roomy = propose_complete(self.pool, self.projects, with_space(180), self.normal, self.base, self.settings)
        self.assertTrue(next(item for item in roomy["bullets"] if item["text"] == long)["shortlisted"])

    def test_full_pool_can_trade_a_low_relevance_skill_line_for_project_evidence(self):
        self.pool["base_profile"]["skills"]["Tools"].append("Inkscape")
        self.fit["tailored_skills_used"]["skill_lines"].append({"category": "Tools", "items": ["Inkscape"]})
        options = {**self.settings, "adaptive_skills_mode": "full_pool_optimized"}
        moves, _ = propose_complete(self.pool, self.projects, self.fit, self.normal, self.base, options)
        joint = next(move for move in moves if move["strategy"] == "reinvest_skill_space"
                     and move.get("bullet_added") == self.migration and move.get("skill_removed") == "Inkscape")
        self.assertEqual(joint["skills"]["skill_lines"], [{"category": "Programming", "items": ["C++", "Python"]}])
        self.assertIn(self.migration, joint["projects"]["recommended_projects"][0]["draft_bullets"])
        locked, diagnostics = propose_complete(
            self.pool, self.projects, self.fit, self.normal, self.base, {**options, "lock_skills": True})
        self.assertEqual(locked, [])
        self.assertEqual(diagnostics["reason"], "locked_or_manual")

    def test_skill_exchange_can_use_relevance_even_where_requirement_is_already_covered(self):
        jd = "Qualifications\nProficiency in database."
        bullet = "Migrated company records from PostgreSQL to a managed database."
        current = native(jd, bullets=[bullet], skills=("Inkscape", "Python"))
        self.pool["base_profile"]["skills"]["Tools"].append("Inkscape")
        self.fit["tailored_skills_used"]["skill_lines"] = [
            {"category": "Programming", "items": ["Python"]},
            {"category": "Tools", "items": ["Inkscape"]},
        ]
        moves, admission = propose_complete(
            self.pool, self.projects, self.fit, current, current,
            {**self.settings, "adaptive_skills_mode": "full_pool_optimized"})
        postgres = next(row for row in admission["skills"] if row["text"] == "PostgreSQL")
        self.assertEqual(postgres["hits"], [])
        self.assertTrue(postgres["selection_associations"])
        self.assertTrue(postgres["project_evidence"][0]["fit_selected_project"])
        self.assertTrue(any(move["strategy"] == "exchange_skill" and move["skill_added"] == "PostgreSQL"
                            and move["skill_removed"] == "Inkscape" for move in moves))
        exchange = next(move for move in moves if move["strategy"] == "exchange_skill"
                        and move["skill_added"] == "PostgreSQL" and move["skill_removed"] == "Inkscape")
        self.assertLess(tuple(exchange["b35c3b_utility_order"]), (0, 0, 0, 0))
        self.assertLess(tuple(exchange["b35c3b2_slate_order"]), (0, 0, 0, 0))
        self.assertGreater(admission["search_timing"]["b35_slate_evaluations"], 0)

    def test_final_density_uses_authenticated_inline_skills_and_distinct_achievements(self):
        skills = self.fit["tailored_skills_used"]
        skills["skill_lines"].append({"category": "Databases & Data", "items": ["SQLite"]})
        profile = self.pool["base_profile"]
        profile["skills"]["Tools"].extend(["PostgreSQL", "Inkscape"])
        self.fit["layout_geometry"] = {"pages": [{
            "skill_categories": {"Databases & Data": {"line_count": 1, "last_line": {
                "width_pt": 100, "characters": 20, "right_slack_pt": 300}}},
        }]}
        options = {**self.settings, "adaptive_skills_mode": "full_pool_optimized",
                   "final_density_restoration": True}
        moves, _ = propose_complete(self.pool, self.projects, self.fit, self.normal, self.base, options)
        joint = next(move for move in moves if move["strategy"] == "restore_achievement_and_inline_skills"
                     and move["bullet_added"] == self.migration)
        self.assertIn("PostgreSQL", joint["skills_added"])
        self.assertTrue(all("Inkscape" not in move.get("skills_added", []) for move in moves))
        original = self.projects["recommended_projects"][0]["draft_bullets"]
        self.assertEqual(joint["projects"]["recommended_projects"][0]["draft_bullets"], [*original, self.migration])
        self.assertTrue(all(not move.get("skill_removed") and not move.get("bullet_removed") for move in moves))
        locked, _ = propose_complete(self.pool, self.projects, self.fit, self.normal, self.base,
                                     {**options, "lock_projects": True})
        self.assertEqual(locked, [])

    def test_vertical_header_opportunity_respects_resolved_layout_lock(self):
        from resume_builder.pdf_layout_geometry import _line_identity
        self.projects['recommended_projects'][0]['resume_header_tools'] = ['Python']
        title, period = 'Customer Portal', 'Jan 2025 - Feb 2025'
        def line(text, left, right, top):
            return {'text_sha256': _line_identity(text), 'left_pt': left, 'right_pt': right,
                    'width_pt': right-left, 'top_pt': top, 'bottom_pt': top+10}
        self.fit['layout_geometry'] = {'pages': [{'project_line_measurements': [
            line(title, 54, 140, 100), line(period, 440, 550, 100), line('Python', 54, 90, 114)]}]}
        self.fit['b246_format_fidelity'] = {'status': 'passed', 'headers': [
            {'title': title, 'period': period, 'layout': 'stacked'}]}
        opts = {**self.settings, 'project_header_layout': 'auto', 'adaptive_skills_mode': 'full_pool_optimized'}
        moves, diag = propose_complete(self.pool, self.projects, self.fit, self.normal, self.base, opts)
        self.assertTrue(diag['vertical_layout_opportunities']['header_alternative_authorized'])
        candidate = next(c for c in moves if c['strategy'] == 'compact_project_headers')
        self.assertEqual(candidate['estimated_header_recovered_rows'], 1)
        self.assertEqual(candidate['layout_line_estimate_delta'], -1)
        self.fit['project_header_layout_requested'] = 'stacked'
        locked, diag = propose_complete(self.pool, self.projects, self.fit, self.normal, self.base, opts)
        self.assertFalse(diag['vertical_layout_opportunities']['header_alternative_authorized'])
        self.assertTrue(all(c['header_layout'] == 'stacked' for c in locked))
        self.fit.pop('project_header_layout_requested')
        self.fit['layout_geometry']['pages'][0]['project_line_measurements'][1]['left_pt'] = 170
        self.fit['layout_geometry']['pages'][0]['project_line_measurements'][1]['width_pt'] = 380
        unfit, diag = propose_complete(self.pool, self.projects, self.fit, self.normal, self.base, opts)
        self.assertEqual(diag['vertical_layout_opportunities']['estimated_inline_recovered_rows'], 0)
        self.assertTrue(all(c['header_layout'] == 'stacked' for c in unfit))

    def test_measured_density_cost_hints_distinguish_achievement_affordability(self):
        from types import ModuleType
        from unittest.mock import patch
        from tests.test_optimizer_consolidation_b234 import row
        from tests.test_project_narrative_b239b import items, project
        original = row('Built a customer dashboard.')
        short = 'Configured Prometheus monitoring for service availability.'
        long = ('Configured Kubernetes monitoring and alerting dashboards for service availability, '
                'request latency, database health, and deployment failure diagnostics.')
        projects = project(original)
        source = items(original, short, long)
        hit = {'requirement_id': 'monitor', 'importance': 'core', 'restores_base': False,
               'reason': 'retrieval_signal', 'proposed_label': 'direct'}
        for item in source[1:]:
            item['hits'] = [hit]
        fake = ModuleType('tailoring.b228h_evidence_pool')
        fake.screen_pool = lambda *a, control=None: ({'skills': [], 'projects': [], 'bullets': [
            {**item, 'current_project': original['title']} for item in source]}, {})
        fit = {'tailored_projects_used': projects, 'tailored_skills_used': {'skill_lines': []},
               'project_header_layout_used': 'stacked', 'layout_geometry': {'pages': [{
                   'unused_bottom_body_pt': 19.08, 'text_above_body_pt': 0, 'text_below_body_pt': 0,
                   'project_line_measurements': [{'height_pt': 11, 'top_pt': 100},
                                                 {'height_pt': 11, 'top_pt': 113.75}]}]}}
        with patch.dict('sys.modules', {'tailoring.b228h_evidence_pool': fake}):
            moves, diag = propose_complete({'projects': []}, projects, fit, {'canonical_requirements': []}, {},
                {'final_density_restoration': True, 'adaptive_skills_mode': 'full_pool_optimized'})
        costs = {move['bullet_added']: move['density_cost_hint'] for move in moves}
        self.assertEqual(costs[short]['estimated_cost_pt'], 13.75)
        self.assertEqual(costs[short]['affordability'], 'within_measured_slack')
        self.assertEqual(costs[long]['estimated_cost_pt'], 27.5)
        self.assertEqual(costs[long]['affordability'], 'exceeds_measured_slack')
        self.assertEqual(diag['density_affordability_counts'], {'within_measured_slack': 1, 'exceeds_measured_slack': 1})

    def test_useful_vertical_skill_competes_with_measured_slack(self):
        self.fit['layout_geometry'] = {'pages': [{'unused_bottom_body_pt': 19.08,
            'text_above_body_pt': 0, 'text_below_body_pt': 0,
            'project_line_measurements': [{'height_pt': 11, 'top_pt': 100}, {'height_pt': 11, 'top_pt': 113.75}]}]}
        moves, _ = propose_complete(self.pool,self.projects,self.fit,self.normal,self.base,
            {**self.settings,'adaptive_skills_mode':'full_pool_optimized','final_density_restoration':True})
        candidate = next(c for c in moves if c['strategy']=='restore_vertical_skill' and 'Linux CLI' in c['skills_added'])
        self.assertTrue(candidate['density_vertical_skill'])
        self.assertEqual(candidate['density_cost_hint']['estimated_cost_pt'],13.75)
        self.assertEqual(candidate['density_cost_hint']['affordability'],'within_measured_slack')

    def test_final_density_uses_visible_category_and_passes_requirement_ids(self):
        from unittest.mock import patch
        from resume_builder.horizontal_skill_packing_b231a import propose_horizontal_packs
        skills = self.fit['tailored_skills_used']
        skills['skill_lines'].append({'category': 'Tools & Platforms', 'items': ['Git']})
        tail = {'line_count': 1, 'last_line': {
            'width_pt': 100, 'characters': 20, 'right_slack_pt': 300}}
        self.fit['layout_geometry'] = {'pages': [{'skill_categories': {'Tools & Platforms': tail}}]}
        options = {**self.settings, 'adaptive_skills_mode': 'full_pool_optimized',
                   'final_density_restoration': True}
        rejected, _ = propose_complete(self.pool, self.projects, self.fit, self.normal, self.base, options)
        self.assertFalse(any('Linux CLI' in c.get('skills_added', []) for c in rejected))
        skills['skill_lines'].append({'category': 'Technical Skills', 'items': ['REST APIs']})
        self.fit['layout_geometry']['pages'][0]['skill_categories']['Technical Skills'] = tail
        with patch('resume_builder.horizontal_skill_packing_b231a.propose_horizontal_packs',
                   wraps=propose_horizontal_packs) as packer:
            moves, _ = propose_complete(self.pool, self.projects, self.fit, self.normal, self.base, options)
        candidate = next(c for c in packer.call_args.args[0]
                         if c['change_applied']['restored_skill'] == 'Linux CLI')
        self.assertEqual(candidate['change_applied']['category'], 'Technical Skills')
        self.assertTrue(candidate['quality_requirement_ids'])
        self.assertTrue(any('Linux CLI' in c.get('skills_added', []) for c in moves))

    def test_exclusions_and_manual_selection_are_reported(self):
        result, _ = screen_pool(self.pool, self.fit, self.normal, self.base, self.projects, {
            **self.settings, "excluded_skill_keys": ["Linux CLI"],
            "adaptive_projects_mode": "manual",
        })
        self.assertEqual(next(r for r in result["skills"] if r["text"] == "Linux CLI")["admission"],
                         "user_excluded")
        self.assertEqual({r["admission"] for r in result["projects"]}, {"projects_locked"})



class AdaptiveNativeBoundaryTests(unittest.TestCase):
    def setUp(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.analysis = {
            "scoring_version": "fixture-native-policy", "deterministic_alignment_score": 50,
            "canonical_requirements": [{"requirement_id": "database", "importance": "core", "text": "Database experience",
                                        "match_label": "weak", "evidence_strength": 2}],
        }
        self.projects = {"recommended_projects": [{"title": "Project Alpha", "draft_bullets": ["Original evidence"]}]}
        self.skills = {"skill_lines": [{"category": "Tools", "items": ["SQL"]}]}
        self.fit = self.make_fit("incumbent", self.projects, 3)
        self.requests = []
        replacements = {
            "tailoring.portfolio_quality_v312b14._docx_authority": True,
            "resume_builder.docx_projects_skills_replacer.count_pdf_pages": 1,
            "tailoring.phase9f_v361_approval_floor.assess_phase9f_approval_floor": {"ready": True},
        }
        for name, value in replacements.items():
            p = patch(name, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def make_fit(self, name, projects, free):
        from docx import Document

        doc, pdf = self.root / (name + ".docx"), self.root / (name + ".pdf")
        document = Document()
        document.add_paragraph("Tools: SQL")
        document.save(doc)
        pdf.write_bytes(name.encode())
        return {"docx_path": str(doc), "pdf_path": str(pdf), "tailored_projects_used": projects,
                "tailored_skills_used": self.skills, "project_header_layout_used": "stacked",
                "layout_geometry": {"pages": [{"unused_bottom_body_pt": free, "text_above_body_pt": 0,
                                               "text_below_body_pt": 0}]},
                "candidate_states_rendered": 1, "render_cache_hits": 0}

    def proposal(self, key, evidence):
        return {"signature": key, "strategy": key, "skills": self.skills, "header_layout": "stacked",
                "projects": {"recommended_projects": [{"title": "Project Alpha", "draft_bullets": [evidence]}]}}

    def render(self, projects, skills, header):
        evidence = projects["recommended_projects"][0]["draft_bullets"][0]
        self.requests.append(evidence)
        return self.make_fit(evidence, projects, 14 if evidence == "compacted" else 3)

    def verify(self, fit):
        from hashlib import sha256
        from pathlib import Path

        evidence = fit["tailored_projects_used"]["recommended_projects"][0]["draft_bullets"][0]
        after = deepcopy(self.analysis)
        if evidence == "combined":
            after["canonical_requirements"][0].update(match_label="direct", evidence_strength=5)
        return {"comparison_valid": True, "job_match_ab": {"comparable": True},
                "claim_lineage": {"claim_review_required_count": 0},
                "application_id": 1, "generation_id": "same",
                "document_analysis": {"final_document_sha256": sha256(Path(fit["docx_path"]).read_bytes()).hexdigest()},
                "after_stable_analysis": after, "selected_base_analysis": {"stable_analysis": self.analysis}}

    def bonus(self, verification, fit):
        return {"status": "verified", "jd_sha256": "same JD", "before_docx_sha256": "base",
                "after_docx_sha256": verification["document_analysis"]["final_document_sha256"], "lanes": {}}

    def run_review(self, propose, maximum=9, seconds=60, checkpoint=None, **settings):
        from unittest.mock import patch
        from tailoring.joint_gap_campaign_b228d5 import review

        def scan(*args, control=None):
            proposals = propose(*args)
            return proposals, {"constructed_candidate_count": len(proposals), "cheap_evaluation_count": len(proposals)}
        with patch("tailoring.b228h_candidate_search.propose_complete", side_effect=scan):
            return review(source_projects=self.projects, incumbent_fit=self.fit, render=self.render, verify=self.verify,
                          bonus=self.bonus, settings={"joint_screening_mode": "complete",
                                                     "joint_initial_render_limit": 1,
                                                     "joint_elapsed_limit_seconds": seconds,
                                                     "joint_source_pool": {"base_sha256": "base",
                                                         "base_profile": {"skills": {"Tools": ["SQL", "Inkscape", "Git", "Docker"]}},
                                                         "library": []},
                                                     "joint_checkpoint": checkpoint, **settings},
                          limit=maximum)

    def test_campaign_capacity_settings_snapshot_survives_saved_change(self):
        from unittest.mock import patch
        from tailoring import evidence_cache_lifecycle as lifecycle
        from tailoring.b35_capacity_settings import capacity_limit, capacity_source
        from pathlib import Path
        path = Path(self.fit["docx_path"]).parent / "capacity-test.sqlite"
        initial = {"entries": 640, "payload_bytes": 786432, "registry_labels": 5120}
        updated = {"entries": 256, "payload_bytes": 524288, "registry_labels": 2048}
        keys = tuple(initial)
        lifecycle.save_settings(path, {"optimization_capacity": initial})
        seen = []
        def scan(*args):
            seen.append(({key: capacity_limit(key, 0) for key in keys}, capacity_source()))
            lifecycle.save_settings(path, {"optimization_capacity": updated})
            seen.append(({key: capacity_limit(key, 0) for key in keys}, capacity_source()))
            return []
        with patch("resume_builder.native_render_cache_b230.CACHE_PATH", path):
            self.run_review(scan)
            self.run_review(scan)
        self.assertEqual(seen, [(initial, "workspace_settings"), (initial, "workspace_settings"),
                                (updated, "workspace_settings"), (updated, "workspace_settings")])

    def test_b35c2_exact_review_rejects_unsupported_skill_even_with_forged_receipt(self):
        from docx import Document
        from unittest.mock import patch

        candidate = self.proposal("unsupported", "combined")
        candidate["skills"] = {"skill_lines": [{"category": "Tools", "items": ["SQL", "Unverified Framework"]}],
                               "deterministic_skill_ranking": [{"skill": "Unverified Framework", "skill_sources": ["resume.tools"]}]}
        candidate["visible_skill_admission"] = {"eligible": True}

        def render(projects, skills, _):
            fit = self.make_fit("unsupported", projects, 3)
            doc = Document()
            doc.add_paragraph("Tools: SQL, Unverified Framework")
            doc.save(fit["docx_path"])
            return {**fit, "tailored_skills_used": skills}

        with patch.object(self, "render", side_effect=render):
            receipt = self.run_review(lambda *_: [candidate], maximum=1)
        probe = receipt["probes"][0]
        self.assertEqual(probe["reason"], "candidate_visible_skill_admission_failed")
        self.assertIsNone(receipt["best_feasible"])
        self.assertEqual(probe["b35c2_verified_skill_admission"]["document_sha256"], probe["rendered_docx_sha256"])
        self.assertEqual(probe["b35c2_verified_skill_admission"]["decisions"][0]["reason"],
                         "authenticated_source_provenance_missing")

    def test_b35c2_exact_review_rejects_capability_redundant_after_project_change(self):
        from docx import Document
        from unittest.mock import patch

        self.analysis["canonical_requirements"][0].update(requirement_id="req-ui", text="UI implementation")
        candidate = self.proposal("combined-ui", "combined")
        candidate["skills"] = {"skill_lines": [{"category": "Tools", "items": ["SQL", "UI implementation"]}]}
        native_verify = self.verify

        def verify(fit):
            result = native_verify(fit)
            if fit["tailored_projects_used"] != self.projects:
                result["after_stable_analysis"]["canonical_requirements"][0]["evidence"] = [
                    {"section": "projects", "source": "resume_profile.projects.bullets", "text": "combined"}]
            return result

        def render(projects, skills, _):
            fit = self.make_fit("combined-ui", projects, 3)
            doc = Document()
            doc.add_paragraph("Tools: SQL, UI implementation")
            doc.save(fit["docx_path"])
            return {**fit, "tailored_skills_used": skills}

        ranked = [{"skill": "UI implementation", "skill_sources": ["evidence_library.skill"],
                   "requirement_match_details": [{"requirement_id": "req-ui", "match_label": "direct"}]}]
        # Isolate the verified boundary from taxonomy ranking: the actual
        # policy must receive the candidate's evidence, not the old analysis.
        with patch.object(self, "render", side_effect=render), patch.object(self, "verify", side_effect=verify), \
                patch("tailoring.b35_joint_skill_admission.rank_authenticated_skills", return_value=ranked) as rank:
            receipt = self.run_review(lambda *_: [candidate], maximum=1)
        self.assertEqual(receipt["probes"][0]["reason"], "candidate_visible_skill_admission_failed")
        self.assertEqual(receipt["probes"][0]["b35c2_verified_skill_admission"]["decisions"][0]["reason"],
                         "capability_is_internal_without_incremental_jd_coverage")
        self.assertEqual(rank.call_args.args[1], candidate["projects"])
        self.assertIsNone(receipt["best_feasible"])

    def test_b35c2_legacy_checkpoint_is_rescreened(self):
        from tailoring.optimizer_search_checkpoint import SearchCheckpoint

        checkpoint = SearchCheckpoint(self.root / "legacy-admission.db", "same-context")
        stale = self.proposal("stale", "obsolete edit")
        checkpoint.save("search", {"pending": [stale], "best": None, "frontier": None})
        checkpoint.save("fresh", {"conclusive": True})
        receipt = self.run_review(lambda *_: [self.proposal("fresh", "combined")], maximum=1, checkpoint=checkpoint)
        self.assertTrue(receipt["b35c2_incompatible_checkpoint_ignored"])
        self.assertFalse(receipt["checkpoint_restored"])
        self.assertEqual(self.requests, ["combined"])
        self.assertEqual(receipt["probes"][0]["signature"], "fresh")
        self.assertIn("visible_admission_search_version", checkpoint.load()["search"])

    def test_reserved_portfolio_candidate_precedes_default_wave(self):
        from tailoring.portfolio_quality_v311 import _key

        project = {"title": "Data Pipeline", "draft_bullets": ["Integrated relational database records."]}
        self.projects.update(adaptive_fit_original_projects=[*self.projects["recommended_projects"], project],
                             adaptive_fit_selection={"excluded_project_ids": [_key(project)]})
        self.fit["page_count"] = 1
        self.fit["layout_geometry"]["pages"][0]["unused_bottom_body_pt"] = 120
        reserved = self.proposal("addition", "Original evidence")
        reserved["projects"]["recommended_projects"].append(project)
        reserved.update(strategy="add_project", project_added=project["title"], gap_hits=[],
                        layout_line_estimate_delta=3)
        ordinary = self.proposal("ordinary", "combined")
        result = self.run_review(lambda *_: [ordinary, reserved], maximum=1,
                                 adaptive_projects_mode="portfolio_quality", page_density_mode="maximize")
        self.assertEqual(result["probes"][0]["signature"], "addition")
        self.assertTrue(result["probes"][0]["portfolio_reconsideration"])
        self.assertEqual(result["unexplored_shortlist_count"], 1)
        self.assertEqual(result["rounds"][0]["portfolio_reconsideration_candidates"],
                         [{"signature": "addition", "project": "Data Pipeline"}])

    def test_checkpoint_continues_bounded_search_and_retries_transient_render(self):
        from unittest.mock import patch
        from tailoring.optimizer_search_checkpoint import SearchCheckpoint, checkpoint_identity

        identity = checkpoint_identity(application_id=1, input_fingerprint="fit", renderer="libreoffice",
                                       authority="jd1", source_pool=[])
        checkpoint = SearchCheckpoint(self.root / "disposable-search.db", identity)

        def propose(*_):
            return [self.proposal("first", "equivalent"), self.proposal("winner", "combined")]

        with patch.object(self, "render", side_effect=TimeoutError("transient renderer timeout")):
            interrupted = self.run_review(propose, maximum=1, checkpoint=checkpoint)
        self.assertEqual(interrupted["checkpoint_errors"], 0)
        self.assertEqual(interrupted["probes"][0]["error_type"], "TimeoutError")
        self.assertGreater(interrupted["checkpoint_timing"]["queue_save_attempts"], 0)
        self.assertGreater(interrupted["checkpoint_timing"]["queue_encoded_bytes_total"], 0)
        self.assertGreaterEqual(interrupted["candidate_evaluation_seconds"], 0)
        self.assertGreater(interrupted["candidate_selection_seconds"], 0)
        self.assertGreaterEqual(interrupted["unattributed_seconds"], 0)
        self.assertFalse(checkpoint.load()["first"]["conclusive"])

        def must_use_queue(*_):
            self.fail("The initial queue was reconstructed before continuing")

        resumed = self.run_review(must_use_queue, maximum=1, checkpoint=checkpoint)
        self.assertTrue(resumed["checkpoint_restored"])
        self.assertLess(resumed["checkpoint_timing"]["queue_save_attempts"],
                        resumed["checkpoint_storage"]["queue_save_attempts"])
        self.assertGreater(resumed["checkpoint_timing"]["load_seconds"], 0)
        self.assertGreater(resumed["probes"][0]["processing_timing"]["verification_seconds"], 0)
        self.assertEqual(self.requests, ["combined"])
        self.assertEqual(resumed["best_feasible"]["signature"], "winner")
        self.assertIn("first", [item["signature"] for item in checkpoint.load()["search"]["pending"]])
        changed = checkpoint_identity(application_id=1, input_fingerprint="fit", renderer="changed",
                                      authority="jd1", source_pool=[])
        self.assertEqual(SearchCheckpoint(checkpoint.path, changed).load(), {})

    def test_checkpoint_keyboard_interrupt_keeps_inflight_and_pending_candidates(self):
        from unittest.mock import patch
        from tailoring.optimizer_search_checkpoint import SearchCheckpoint

        checkpoint = SearchCheckpoint(self.root / "interrupt-search.db", "interrupt-context")
        def propose(*_):
            return [self.proposal("first", "equivalent"), self.proposal("winner", "combined")]
        with patch.object(self, "render", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.run_review(propose, maximum=1, checkpoint=checkpoint)
        pending = checkpoint.load()["search"]["pending"]
        self.assertEqual({item["signature"] for item in pending}, {"first", "winner"})
        resumed = self.run_review(propose, maximum=1, checkpoint=checkpoint)
        self.assertTrue(resumed["checkpoint_restored"])
        self.assertEqual(self.requests, ["combined"])

    def test_neutral_compaction_unlocks_same_score_native_improvement_and_reuses_cache(self):
        def propose(pool, source, fit, *_):
            neutral = self.proposal("layout", "compacted")
            if fit is self.fit:
                return [neutral]
            return [neutral, self.proposal("joint", "combined")]
        receipt = self.run_review(propose)
        self.assertEqual(self.requests, ["compacted", "combined"])
        self.assertEqual(receipt["neutral_frontiers_explored"], 1)
        self.assertGreaterEqual(receipt["candidate_cache_hits"], 1)
        self.assertEqual(receipt["actual_renders"], 2)
        self.assertEqual(receipt["challenger_native_verifications"], 2)
        self.assertEqual(receipt["best_feasible"]["signature"], "joint")
        self.assertEqual(receipt["best_feasible"]["normal_fit_comparison"]["reason"],
                         "verified_requirement_evidence_gain")
        self.assertEqual(receipt["probes"][0]["status"], "held")

    def test_space_path_tracks_neutral_frontier_to_best_feasible(self):
        from unittest.mock import patch

        def geometry(fit):
            fit["layout_geometry"]["pages"][0].update(
                page_size_pt=[600, 800], margins_pt=dict(left=40, top=40, right=40, bottom=40))
            return fit

        geometry(self.fit)
        original = self.render

        def render(*args, **kwargs):
            return geometry(original(*args, **kwargs))

        def propose(pool, source, fit, *_):
            return [self.proposal("layout", "compacted")] if fit is self.fit else [self.proposal("joint", "combined")]

        with patch.object(self, "render", side_effect=render):
            receipt = self.run_review(propose)
        ledger = receipt["best_feasible_space_path"]
        self.assertEqual([e["kind"] for e in ledger["transitions"]], ["neutral_frontier", "best_feasible"])
        self.assertEqual(ledger["terminal"]["docx_sha256"], receipt["best_feasible"]["docx_sha256"])
        self.assertAlmostEqual(ledger["initial"]["free_pt"] + ledger["net_recovered_pt"] -
                               ledger["net_consumed_pt"], ledger["remaining_pt"], places=2)

    def test_checkpoint_space_path_reverified_on_exact_revisit(self):
        from unittest.mock import patch
        from tailoring.optimizer_search_checkpoint import SearchCheckpoint
        checkpoint = SearchCheckpoint(self.root / "space-search.db", "space-context")
        def geometry(fit):
            fit["layout_geometry"]["pages"][0].update(
                page_size_pt=[600, 800], margins_pt=dict(left=40, top=40, right=40, bottom=40))
            return fit
        geometry(self.fit)
        original = self.render
        cached = {}
        def render(projects, skills, header):
            key = projects["recommended_projects"][0]["draft_bullets"][0]
            if key not in cached:
                cached[key] = geometry(original(projects, skills, header))
            return cached[key]
        def propose(pool, source, fit, *_):
            return [self.proposal("layout", "compacted")] if fit is self.fit else [self.proposal("joint", "combined")]
        with patch.object(self, "render", side_effect=render):
            first = self.run_review(propose, maximum=2, checkpoint=checkpoint)
            saved = checkpoint.load()["search"]["space_paths"]["best"]
            self.assertEqual(saved, first["best_feasible_space_path"])
            # Fresh screening replaces the restored queue at the original root.
            # Explicitly re-admit the saved complete slate for this ledger test.
            def revisit(*_):
                return [self.proposal("joint", "combined")]
            with patch.object(self, "verify", wraps=self.verify) as verified:
                second = self.run_review(revisit, maximum=1, checkpoint=checkpoint)
                self.assertEqual(second["best_feasible"]["signature"], "joint")
                self.assertTrue(any(call.args[0] is cached["combined"]
                                    for call in verified.call_args_list))
            self.assertTrue(second["b35_checkpoint_space_path_reverified"])
            self.assertEqual(second["best_feasible_space_path"], saved)
            # A different PDF must not inherit the old two-edge path.
            from pathlib import Path
            Path(cached["combined"]["pdf_path"]).write_bytes(b"changed combined")
            third = self.run_review(revisit, maximum=1, checkpoint=checkpoint)
            self.assertEqual(third["best_feasible"]["signature"], "joint")
            self.assertFalse(third.get("b35_checkpoint_space_path_reverified", False))
            self.assertEqual(len(third["best_feasible_space_path"]["transitions"]), 1)
            self.assertNotEqual(third["best_feasible_space_path"]["terminal"]["pdf_sha256"],
                                saved["terminal"]["pdf_sha256"])

    def test_checkpoint_promising_slate_survives_ordinary_rescreening(self):
        from tailoring.optimizer_search_checkpoint import SearchCheckpoint
        from tailoring.b228h_candidate_search import signature
        checkpoint = SearchCheckpoint(self.root / "ordinary-revisit.db", "same-context")
        layout = self.proposal("layout", "compacted")
        joint = self.proposal("joint", "combined")
        for move in (layout, joint):
            move["signature"] = signature(move["projects"], move["skills"], move["header_layout"])
        def geometry(fit):
            fit["layout_geometry"]["pages"][0].update(
                page_size_pt=[600, 800], margins_pt=dict(left=40, top=40, right=40, bottom=40))
            return fit
        geometry(self.fit)
        original = self.render
        cached = {}
        def render(projects, skills, header):
            evidence = projects["recommended_projects"][0]["draft_bullets"][0]
            if evidence not in cached:
                cached[evidence] = geometry(original(projects, skills, header))
            else:
                self.requests.append(evidence)
            return cached[evidence]
        self.render = render
        def propose(pool, source, fit, *_):
            return [layout] if fit is self.fit else [joint]
        first = self.run_review(propose, maximum=2, checkpoint=checkpoint)
        self.assertEqual(first["best_feasible"]["signature"], joint["signature"])
        saved = checkpoint.load()["search"]["space_paths"]["best"]
        self.requests.clear()
        second = self.run_review(propose, maximum=1, checkpoint=checkpoint)
        self.assertTrue(second["checkpoint_restored"])
        self.assertEqual(self.requests, ["combined"])
        self.assertEqual(second["best_feasible"]["signature"], joint["signature"])
        self.assertTrue(second["b35_checkpoint_space_path_reverified"])
        self.assertEqual(second["best_feasible_space_path"], saved)
        self.assertEqual(second["checkpoint_revisit"]["revisited"], 1)
        # A matching checkpoint context is insufficient when the saved complete
        # slate no longer matches its candidate identity.
        stale = checkpoint.load()["search"]
        for name in ("best", "frontier"):
            if stale.get(name):
                stale[name]["projects"] = self.proposal("stale", "foreign")["projects"]
        stale["pending"] = []
        checkpoint.save("search", stale)
        self.requests.clear()
        third = self.run_review(propose, maximum=1, checkpoint=checkpoint)
        self.assertGreater(third["checkpoint_revisit"]["rejected"], 0)
        self.assertEqual(third["checkpoint_revisit"]["revisited"], 0)
        self.assertEqual(self.requests, ["compacted"])

    def test_affordable_saved_revisit_precedes_unaffordable_screen(self):
        from tailoring.optimizer_search_checkpoint import SearchCheckpoint
        from tailoring.b228h_candidate_search import signature
        from tailoring.fit_execution_control import JointExecutionBudget
        checkpoint = SearchCheckpoint(self.root / "budget-revisit.db", "same-context")
        layout, joint = self.proposal("layout", "compacted"), self.proposal("joint", "combined")
        for move in (layout, joint):
            move["signature"] = signature(move["projects"], move["skills"], move["header_layout"])
        def propose(pool, source, fit, *_):
            return [layout] if fit is self.fit else [joint]
        self.run_review(propose, maximum=2, checkpoint=checkpoint)
        self.requests.clear()
        def expensive(*_):
            self.fail("Unaffordable fresh screening started")
        result = self.run_review(expensive, maximum=1, seconds=40, checkpoint=checkpoint,
                                 joint_execution_budget=JointExecutionBudget(40))
        self.assertEqual(self.requests, ["combined"])
        self.assertEqual(result["best_feasible"]["signature"], joint["signature"])
        self.assertTrue(result["checkpoint_revisit"]["screening_deferred_for_revisit"])

    def test_unaffordable_restoration_reservation_releases_to_trial(self):
        from tailoring.fit_execution_control import JointExecutionBudget
        from unittest.mock import patch
        clock = [100.0]
        with patch("tailoring.fit_execution_control.perf_counter", side_effect=lambda: clock[0]):
            budget = JointExecutionBudget(120)
            self.assertTrue(budget.reserve(True))
            reserved = budget.reservation
            clock[0] += 70
            self.assertFalse(budget.reserve(True))
            self.assertEqual(budget.reservation, 0)
            self.assertEqual(budget.receipt()["released_reservation_seconds"], reserved)
            self.assertTrue(budget.admit("native_trial"))
            budget.observe("render", 1)
            self.assertEqual(budget.receipt()["estimate_sources"]["render"], "bounded_default_floor")
            self.assertEqual(budget.receipt()["recent_observed_max_seconds"]["render"], 1)

    def test_after_compaction_search_only_renders_proposals_screened_against_new_frontier(self):
        def propose(pool, source, fit, *_):
            if fit is self.fit:
                return [self.proposal("layout", "compacted"), self.proposal("stale", "obsolete edit")]
            return [self.proposal("joint", "combined")]

        receipt = self.run_review(propose)
        self.assertEqual(self.requests, ["compacted", "combined"])
        self.assertEqual(receipt["best_feasible"]["signature"], "joint")

    def test_score_neutral_support_only_skill_addition_cannot_win(self):
        from docx import Document
        from unittest.mock import patch

        extra_skills = {"skill_lines": [{"category": "Tools", "items": ["SQL", "Inkscape"]}]}
        proposal = {**self.proposal("more-skills", "Original evidence"), "skills": extra_skills}
        def render(projects, skills, _):
            fit = self.make_fit("extra-skill", projects, 3)
            doc = Document()
            doc.add_paragraph("Tools: SQL, Inkscape")
            doc.save(fit["docx_path"])
            return {**fit, "tailored_skills_used": skills}

        with patch.object(self, "render", side_effect=render):
            receipt = self.run_review(lambda *_: [proposal], adaptive_skills_mode="full_pool_optimized")
        self.assertIsNone(receipt["best_feasible"])
        self.assertEqual(receipt["probes"][0]["reason"], "skill_only_no_distinct_jd_relevance_gain")

    def test_checkpoint_free_final_density_defers_comparable_native_overflows(self):
        from unittest.mock import patch
        proposals = []
        for name in ('first', 'second', 'third'):
            candidate = self.proposal(name, name + ' distinct evidence')
            candidate.update(strategy='restore_distinct_achievement', bullet_added=name, gap_hits=[],
                             density_cost_hint={'affordability': 'exceeds_measured_slack',
                                                'estimated_cost_pt': 27.5, 'estimated_lines': 2})
            proposals.append(candidate)
        def pages(path):
            return 1 if path == self.fit['pdf_path'] else 2
        with patch('resume_builder.docx_projects_skills_replacer.count_pdf_pages', side_effect=pages):
            result = self.run_review(lambda *_: proposals, final_density_restoration=True,
                                     page_density_mode='maximize', maximum=6)
        self.assertEqual(self.requests, ['first distinct evidence'])
        self.assertEqual(result['probes'][0]['reason'], 'native_overflow')
        self.assertEqual(result['probes'][0]['pages'], 2)
        self.assertEqual(result['unexplored_shortlist_count'], 2)
        self.assertEqual(set(result['density_cost_deferred_signatures']), {'second', 'third'})
        self.assertIsNone(result['best_feasible'])

    def test_final_density_holds_wrapped_skills_and_preserves_the_exact_native_floor(self):
        from hashlib import sha256
        from pathlib import Path
        from unittest.mock import patch

        from tests.fitted_resume_test_support import write_fitted_fixture_docx

        self.analysis.update(required_core_coverage_score=50, preferred_coverage_score=0, evidence_strength_score=40)
        expected = {"skill_lines": [{"category": "Tools", "items": ["SQL", "Inkscape"]}]}
        proposal = {**self.proposal("restore-supported", "Original evidence"),
                    "strategy": "restore_inline_skill", "skills": expected, "skills_added": ["Inkscape"],
                    "density_skill_credits": {"Inkscape": 1500}}
        self.fit["layout_geometry"]["pages"][0]["skill_categories"] = {"Tools": {"line_count": 1}}
        native_verify = self.verify

        def verify(fit):
            result = native_verify(fit)
            selected_base = deepcopy(self.analysis)
            selected_base["canonical_requirements"][0].update(match_label="none", evidence_strength=0)
            result["selected_base_analysis"] = {"stable_analysis": selected_base}
            result["approval_ready"] = True
            return result

        def render(projects, skills, _):
            fit = self.make_fit("restored-skills", projects, 2)
            path = Path(fit["docx_path"])
            write_fitted_fixture_docx(path, {
                "projects": [{"title": "Project Alpha", "bullets": ["Original evidence"]}],
                "skills": {"Tools": ["SQL", "Inkscape"]},
            })
            fit["docx_sha256"] = sha256(path.read_bytes()).hexdigest()
            fit["layout_geometry"]["pages"][0]["skill_categories"] = {"Tools": {"line_count": lines}}
            return {**fit, "tailored_skills_used": skills, "page_density_mode": "maximize",
                    "density_target_max": 0.97, "page_fill_ratio": 0.95}

        with patch.object(self, "render", side_effect=render), patch.object(self, "verify", side_effect=verify):
            lines = 2
            blocked = self.run_review(lambda *_: [proposal], maximum=1,
                                      final_density_restoration=True, page_density_mode="maximize")
            self.assertEqual(blocked["probes"][0]["reason"], "final_density_skills_wrapped")
            self.assertIsNone(blocked["best_feasible"])
            vertical = {**proposal, 'strategy': 'restore_vertical_skill', 'density_vertical_skill': True}
            held = self.run_review(lambda *_: [vertical], maximum=1,
                                   final_density_restoration=True, page_density_mode='maximize')
            self.assertEqual(held['probes'][0]['reason'], 'final_density_vertical_skill_no_meaningful_gain')
            self.assertIsNone(held['best_feasible'])
            lines = 1
            passed = self.run_review(lambda *_: [proposal], maximum=1,
                                     final_density_restoration=True, page_density_mode="maximize")
        self.assertIsNotNone(passed["best_feasible"])
        self.assertTrue(passed["best_feasible"]["final_density_verified"]["horizontal_lines_preserved"])
        self.assertEqual(passed["best_feasible"]["native"]["score_delta"], 0)

    def test_density_reuses_latest_verified_slate_and_skips_rejected_addition(self):
        from hashlib import sha256
        from pathlib import Path
        from unittest.mock import patch

        from tests.fitted_resume_test_support import write_fitted_fixture_docx

        self.analysis.update(required_core_coverage_score=50, preferred_coverage_score=0, evidence_strength_score=40)
        self.fit["layout_geometry"]["pages"][0]["skill_categories"] = {"Tools": {"line_count": 1}}
        native_verify = self.verify

        def move(current, addition, quality):
            existing = current["tailored_skills_used"]["skill_lines"][0]["items"]
            proposal = self.proposal(addition, "Original evidence")
            return {**proposal, "strategy": "restore_inline_skill",
                    "skills": {"skill_lines": [{"category": "Tools", "items": [*existing, addition]}]},
                    "skills_added": [addition], "density_skill_credits": {addition: quality}}

        def screen(pool, source, current, *_):
            labels = current["tailored_skills_used"]["skill_lines"][0]["items"]
            if labels == ["SQL"]:
                return [move(current, "Inkscape", 2000), move(current, "Git", 1500)]
            if labels == ["SQL", "Git"]:
                return [move(current, "Docker", 1700)]
            return []

        def verify(fit):
            result = native_verify(fit)
            selected_base = deepcopy(self.analysis)
            selected_base["canonical_requirements"][0].update(match_label="none", evidence_strength=0)
            result["selected_base_analysis"] = {"stable_analysis": selected_base}
            result["approval_ready"] = True
            return result

        def render(projects, skills, _):
            labels = skills["skill_lines"][0]["items"]
            name = labels[-1]
            fit = self.make_fit(name, projects, 2)
            path = Path(fit["docx_path"])
            write_fitted_fixture_docx(path, {"projects": [{"title": "Project Alpha",
                                                         "bullets": ["Original evidence"]}],
                                            "skills": {"Tools": labels}})
            fit["docx_sha256"] = sha256(path.read_bytes()).hexdigest()
            fit["layout_geometry"]["pages"][0]["skill_categories"] = {
                "Tools": {"line_count": 2 if name == "Inkscape" else 1}
            }
            return {**fit, "tailored_skills_used": skills, "page_density_mode": "maximize",
                    "density_target_max": 0.97, "page_fill_ratio": 0.95}

        with patch.object(self, "render", side_effect=render), patch.object(self, "verify", side_effect=verify):
            receipt = self.run_review(screen, maximum=5, final_density_restoration=True, page_density_mode="maximize")
        self.assertEqual(receipt["probes"][0]["reason"], "final_density_skills_wrapped")
        self.assertEqual(receipt["best_feasible"]["retained_skills"], [("Tools", ("SQL", "Git", "Docker"))])
        self.assertEqual(receipt["best_feasible"]["rank"][-1], (1700, 1500))
        self.assertEqual(receipt["stop_reason"], "candidate_space_exhausted")
        self.assertEqual(receipt["density_frontiers_screened"], 3)

    def test_progresses_past_equivalent_rounds_with_unexplored_combinations(self):
        def propose(*_):
            return [self.proposal(str(i), f"equivalent{i}") for i in range(7)] + [
                self.proposal("winner", "combined")]
        receipt = self.run_review(propose, maximum=8)
        self.assertEqual(receipt["best_feasible"]["signature"], "winner")
        self.assertEqual(len(self.requests), 8)
        self.assertEqual(receipt["stop_reason"], "render_budget_exhausted")

    def test_strong_equivalent_base_with_no_gain_avoids_renders_and_db_access(self):
        from unittest.mock import patch

        self.analysis["deterministic_alignment_score"] = 90
        self.analysis["canonical_requirements"][0].update(match_label="direct", evidence_strength=5)
        with patch("sqlite3.connect", side_effect=AssertionError("joint review attempted a database connection")):
            receipt = self.run_review(lambda *_: [])
        self.assertEqual(receipt["stop_reason"], "no_promising_candidates")
        self.assertEqual(receipt["render_requests_used"], 0)
        self.assertEqual(self.requests, [])
        self.assertIsNone(receipt["best_feasible"])

    def test_exact_base_readback_recovers_unlisted_visible_skill_and_rejects_wrong_hash(self):
        from hashlib import sha256
        from docx import Document
        from tailoring.b228h_evidence_pool import build_source_pool

        path = self.root / "exact-source.docx"
        document = Document()
        document.add_paragraph("Technical Skills")
        document.add_paragraph("Tools: Linux CLI, SQL")
        document.save(path)
        digest = sha256(path.read_bytes()).hexdigest()
        sources = build_source_pool(base_path=path, base_sha256=digest, resume_profile={}, evidence_items=[])
        self.assertEqual(sources["base_profile"]["skills"], {"Tools": ["Linux CLI", "SQL"]})
        with self.assertRaisesRegex(ValueError, "identity_mismatch"):
            build_source_pool(base_path=path, base_sha256="0" * 64, resume_profile={}, evidence_items=[])

    def test_screening_timeout_preserves_opt_in_profile(self):
        import os
        from unittest.mock import patch
        from tailoring.fit_execution_control import FitInterrupted

        def interrupted(*args):
            raise FitInterrupted("elapsed_time_budget_exhausted")

        with patch.dict(os.environ, {"JOB_AI_B35_SCREENING_PROFILE": "1"}):
            result = self.run_review(interrupted)
        self.assertEqual(result["stop_reason"], "elapsed_time_budget_exhausted")
        self.assertEqual(result["constructed_candidate_count"], 0)
        self.assertEqual(result["render_requests_used"], 0)
        attempt = result["b35_screening_profile"]["attempts"][0]
        self.assertEqual(attempt["outcome"], "FitInterrupted")
        self.assertTrue(attempt["top_cumulative"])

    def test_deadline_reaches_renderer_and_skips_verification_after_expiry(self):
        from unittest.mock import patch

        calls = []
        clock = [100.0]
        verify = self.verify

        def render(projects, skills, header, *, control):
            self.assertEqual(control.deadline, 105.0)
            clock[0] = 106.0
            return {}

        def track(fit):
            calls.append(fit)
            return verify(fit)

        self.render, self.verify = render, track
        with patch("tailoring.fit_execution_control.perf_counter", side_effect=lambda: clock[0]), \
             patch("tailoring.joint_gap_campaign_b228d5.perf_counter", side_effect=lambda: clock[0]):
            result = self.run_review(lambda *_: [self.proposal("late", "combined")],
                                     seconds=5, joint_controlled_render=True)
        self.assertEqual(len(calls), 1)
        self.assertIsNone(result["best_feasible"])
        self.assertEqual(result["stop_reason"], "elapsed_time_budget_exhausted")
        self.assertEqual(result["probes"][0]["status"], "interrupted")

    def test_expensive_screening_deferred_when_no_trial_can_finish(self):
        from tailoring.fit_execution_control import JointExecutionBudget
        budget = JointExecutionBudget(30)
        def impossible(*_):
            self.fail("screening admitted without sufficient trial time")
        result = self.run_review(impossible, seconds=30, joint_execution_budget=budget)
        self.assertEqual(result["stop_reason"], "insufficient_operation_time")
        self.assertEqual(self.requests, [])
        self.assertFalse(result["joint_scheduling"]["decisions"][0]["admitted"])

    def test_measured_reservation_preserves_verified_winner(self):
        from tailoring.fit_execution_control import JointExecutionBudget
        from unittest.mock import patch
        clock = [100.0]
        render, verify = self.render, self.verify
        self.fit["page_density_mode"] = "maximize"
        def timed_render(*args, **kwargs):
            clock[0] += 15
            return render(*args, **kwargs)
        def timed_verify(fit):
            clock[0] += 10
            return verify(fit)
        self.render, self.verify = timed_render, timed_verify
        with patch("tailoring.fit_execution_control.perf_counter", side_effect=lambda: clock[0]), \
             patch("tailoring.joint_gap_campaign_b228d5.perf_counter", side_effect=lambda: clock[0]):
            budget = JointExecutionBudget(120)
            result = self.run_review(lambda *_: [self.proposal("winner", "combined"), self.proposal("next", "other")],
                                     seconds=120, maximum=3, joint_execution_budget=budget,
                                     joint_restoration_available=True, page_density_mode="maximize")
        self.assertEqual(result["best_feasible"]["signature"], "winner")
        self.assertEqual(result["stop_reason"], "restoration_time_reserved")
        self.assertGreater(result["joint_scheduling"]["restoration_reservation_seconds"], 0)
        self.assertEqual(self.requests, ["combined"])
        self.assertGreater(budget.remaining(), 0)
        reserved = budget.reservation
        budget.reserve(False)
        self.assertEqual(budget.receipt()["released_reservation_seconds"], round(reserved, 3))

    def test_cancellation_preserves_verified_candidate_and_leaves_inflight_retryable(self):
        from threading import Event
        from tailoring.optimizer_search_checkpoint import SearchCheckpoint

        cancelled = Event()
        checkpoint = SearchCheckpoint(self.root / "cancelled.db", "cancelled")
        render = self.render
        first, second = self.proposal("verified", "combined"), self.proposal("cancelled", "other")

        def stop_during_second(projects, skills, header, *, control):
            if self.requests:
                cancelled.set()
                control.check()
            return render(projects, skills, header)

        self.render = stop_during_second
        result = self.run_review(lambda *_: [first, second], checkpoint=checkpoint,
                                 cancel_requested=cancelled.is_set, joint_controlled_render=True)
        self.assertEqual(result["stop_reason"], "cancelled")
        self.assertEqual(result["status"], "review_available")
        self.assertEqual(result["best_feasible"]["status"], "verified_feasible")
        interrupted = result["probes"][-1]
        self.assertEqual(interrupted["status"], "interrupted")
        stored = checkpoint.load()
        self.assertNotIn(interrupted["signature"], stored)
        self.assertIn(interrupted["signature"], {move["signature"] for move in stored["search"]["pending"]})

    def test_elapsed_budget_and_foreign_document_are_fail_closed(self):
        propose = lambda *_: [self.proposal("winner", "combined")]
        limit = self.run_review(propose, seconds=0)
        self.assertEqual(limit["stop_reason"], "elapsed_time_budget_exhausted")
        self.assertEqual(self.requests, [])
        verified = self.verify

        def foreign(fit):
            result = verified(fit)
            if fit is not self.fit:
                result["generation_id"] = "foreign"
            return result

        self.verify = foreign
        rejected = self.run_review(propose)
        self.assertEqual(rejected["stop_reason"], "verification_or_artifact_integrity_failure")
        self.assertIsNone(rejected["best_feasible"])
        self.assertEqual(rejected["status"], "hold_incumbent")


class JointSettingsTests(unittest.TestCase):
    def test_legacy_settings_keep_old_fingerprint_inputs_and_opt_in_is_bounded(self):
        from database.phase9f_tailoring_execution_manager import _canonical_fit_settings
        from tailoring.b228h_settings import joint_budget

        legacy = _canonical_fit_settings({"joint_optimization_effort": "thorough"})
        self.assertNotIn("joint_screening_mode", legacy)
        self.assertNotIn("joint_max_render_limit", legacy)
        self.assertEqual(joint_budget("thorough"), (15, 15, None))
        self.assertEqual(joint_budget("fast", complete=True), (0, 0, None))
        for effort, limits in (("balanced", (9, 20)), ("thorough", (15, 50)), ("extended", (50, 200))):
            settings = _canonical_fit_settings({"joint_optimization_effort": effort, "joint_screening_mode": "complete"})
            self.assertEqual((settings["joint_initial_render_limit"], settings["joint_max_render_limit"]), limits)
            self.assertEqual(settings, _canonical_fit_settings(settings))
        custom = _canonical_fit_settings({"joint_optimization_effort": "custom", "joint_custom_render_limit": 30})
        self.assertEqual(custom["joint_max_render_limit"], 30)
        with self.assertRaisesRegex(ValueError, "integer"):
            joint_budget("custom", custom_limit=True)
        with self.assertRaises(ValueError):
            joint_budget("custom", custom_limit=201)

    def test_recorded_settings_read_without_touching_stored_generation(self):
        from tailoring.phase9f_working_settings_v312b214 import saved_settings, widget_values

        generation = {"generation_settings": {"phase9f_f_normal_lifecycle": {"fit": {"settings": {
            "joint_optimization_effort": "custom", "joint_screening_mode": "complete",
            "joint_custom_render_limit": 30}}}}}
        before = deepcopy(generation)
        values = widget_values(saved_settings(generation))
        self.assertEqual(values, {"b228_joint_effort": "custom", "b228_joint_complete": True,
                                  "b228_joint_custom_limit": 30})
        self.assertEqual(generation, before)

