import tempfile
import unittest
from pathlib import Path
from copy import deepcopy
from hashlib import sha256
from tailoring.b228_live_joint import run_live_joint

class LiveJoint(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.base=self.fit('base');self.challenger=self.fit('trial');self.calls=[]
        self.settings={'allow_skills_compaction':True}
    def fit(self,name):
        d=self.root/(name+'.docx');p=self.root/(name+'.pdf');d.write_bytes(name.encode());p.write_bytes((name+'pdf').encode())
        return {'docx_path':str(d),'pdf_path':str(p),'fit_one_page':True,'page_count':1,
                'fitting_input_fingerprint':name,'fitting_input_snapshot':{'fitting_input_fingerprint':name}}
    def render(self,*args):self.calls.append(args);return deepcopy(self.challenger)
    def campaign(self,**kw):
        self.assertEqual(kw['limit'],9);f=kw['render']({}, {}, 'stacked')
        return {'status':'review_available','incumbent_rank':[37], 'best_feasible':{'status':'verified_feasible','rank':[40],
            'normal_fit_comparison': {'status':'improved'}, 'selected_base_comparison': {'status':'improved'},
            'final_approval_floor': {'ready':True},
            **{k:f[k] for k in ('docx_path','pdf_path')},'docx_sha256':sha256(Path(f['docx_path']).read_bytes()).hexdigest(),
            'pdf_sha256':sha256(Path(f['pdf_path']).read_bytes()).hexdigest()}}
    def run_joint(self,campaign=None,**kwargs):
        return run_live_joint(source_projects={},incumbent_fit=self.base,render=self.render,verify=None,bonus=None,
                              settings=kwargs.pop('settings',self.settings),effort=kwargs.pop('effort','balanced'),
                              campaign=campaign or self.campaign,**kwargs)
    def test_adopt_exact_artifact_and_snapshot(self):
        fit,r=self.run_joint();self.assertEqual(fit,self.challenger);self.assertTrue(r['adopted']);self.assertEqual(self.base['fitting_input_fingerprint'],'base')

    def test_campaign_uses_live_requirement_screening_cache_and_counters(self):
        from tailoring.evidence_intelligence_cache import RequirementScreeningCache

        cache = RequirementScreeningCache(path=self.root / "evidence.sqlite", profile="test", policy="test")

        def campaign(**kwargs):
            owner = kwargs["settings"]["requirement_screening_cache"]
            self.assertIs(owner, cache)
            with owner.execution():
                owner.evaluate("requirement", "evidence", "text", True, "scorer", True,
                               lambda: (False, None))
            return {"status": "hold_incumbent"}

        self.run_joint(campaign, settings={**self.settings, "requirement_screening_cache": cache})
        self.assertEqual(cache.stats["stores"], 1)
    def test_adopted_candidate_gets_a_second_pass_with_requested_density(self):
        from unittest.mock import patch

        enriched = {**self.fit("restored"), "page_density_mode": "maximize"}
        restored_modes = []

        def restore_render(projects, skills, header, mode):
            restored_modes.append(mode)
            return enriched

        def restoration_campaign(**kwargs):
            self.assertEqual(kwargs["incumbent_fit"]["docx_path"], self.challenger["docx_path"])
            self.assertTrue(kwargs["settings"]["final_density_restoration"])
            self.assertIsNone(kwargs["settings"]["joint_checkpoint"])
            restored = kwargs["render"]({}, {}, "stacked")
            return {"status": "review_available", "incumbent_rank": [40], "best_feasible": {
                "status": "verified_feasible", "rank": [40, 1],
                "normal_fit_comparison": {"status": "equivalent"},
                "score_neutral_quality_improvement": True,
                "selected_base_comparison": {"status": "improved"},
                "final_approval_floor": {"ready": True},
                **{k: restored[k] for k in ("docx_path", "pdf_path")},
                "docx_sha256": sha256(Path(restored["docx_path"]).read_bytes()).hexdigest(),
                "pdf_sha256": sha256(Path(restored["pdf_path"]).read_bytes()).hexdigest(),
            }}

        with patch("tailoring.joint_gap_campaign_b228d5.review", side_effect=restoration_campaign):
            fit, receipt = self.run_joint(settings={**self.settings, "page_density_mode": "maximize",
                                                    "joint_source_pool": {"base_sha256": "source"}},
                                          restore_render=restore_render)
        self.assertEqual(fit, enriched)
        self.assertEqual(restored_modes, ["maximize"])
        self.assertEqual(receipt["adopted_docx_sha256"], sha256(Path(fit["docx_path"]).read_bytes()).hexdigest())
        self.assertEqual(receipt["final_restoration"]["effective_render_mode"], "maximize")

    def test_nested_restoration_inherits_shared_deadline(self):
        from tailoring.fit_execution_control import JointExecutionBudget
        from unittest.mock import patch
        clock = [100.0]
        with patch("tailoring.fit_execution_control.perf_counter", side_effect=lambda: clock[0]):
            budget = JointExecutionBudget(120)
            def outer(**kwargs):
                self.assertIs(kwargs["settings"]["joint_execution_budget"], budget)
                result = self.campaign(**kwargs)
                clock[0] += 35
                return result
            def restoration(**kwargs):
                self.assertIs(kwargs["settings"]["joint_execution_budget"], budget)
                self.assertEqual(budget.control.deadline, 220)
                self.assertEqual(kwargs["settings"]["joint_elapsed_limit_seconds"], 120)
                clock[0] += 5
                return {"status": "hold_incumbent", "stop_reason": "no_promising_candidates"}
            settings = {**self.settings, "joint_screening_mode": "complete", "joint_max_render_limit": 9,
                        "joint_elapsed_limit_seconds": 120, "joint_execution_budget": budget,
                        "page_density_mode": "maximize", "joint_source_pool": {"base_sha256": "source"}}
            with patch("tailoring.joint_gap_campaign_b228d5.review", side_effect=restoration) as nested:
                fit, receipt = self.run_joint(outer, settings=settings, restore_render=self.render)
        self.assertEqual(nested.call_count, 1)
        self.assertEqual(fit, self.challenger)
        self.assertEqual(receipt["joint_scheduling"]["elapsed_seconds"], 40)
        self.assertEqual(receipt["joint_scheduling"]["restoration_elapsed_seconds"], 5)

    def test_shared_deadline_cancellation_prevents_restoration(self):
        from threading import Event
        from unittest.mock import patch
        from tailoring.fit_execution_control import JointExecutionBudget
        cancelled = Event()
        budget = JointExecutionBudget(120, cancelled.is_set)
        def outer(**kwargs):
            result = self.campaign(**kwargs)
            cancelled.set()
            return result
        settings = {**self.settings, "joint_screening_mode": "complete", "joint_max_render_limit": 9,
                    "joint_elapsed_limit_seconds": 120, "joint_execution_budget": budget,
                    "page_density_mode": "maximize", "joint_source_pool": {"base_sha256": "source"}}
        with patch("tailoring.joint_gap_campaign_b228d5.review") as nested:
            fit, receipt = self.run_joint(outer, settings=settings, restore_render=self.render)
        nested.assert_not_called()
        self.assertEqual(fit, self.challenger)
        self.assertEqual(receipt["final_restoration"]["reason"], "cancelled")

    def test_intentionally_disabled_density_keeps_exact_joint_document(self):
        def unexpected(*args):
            self.fail("Disabled density must not render again")

        fit, receipt = self.run_joint(settings={**self.settings, "page_density_mode": "none"},
                                      restore_render=unexpected)
        self.assertEqual(fit, self.challenger)
        self.assertEqual(receipt["final_restoration"]["reason"], "density_disabled")
        self.assertEqual(receipt["final_restoration"]["render_requests"], 0)

    def test_post_repair_density_rejects_reintroduced_duplicates_and_wrong_generation(self):
        from docx import Document
        from unittest.mock import patch
        from tailoring.b228_live_joint import restore_unique_fit_density

        def document_fit(name, bullets, generation="same"):
            fit = {**self.fit(name), "generation_id": generation}
            document = Document()
            document.add_paragraph("Projects")
            document.add_paragraph("Example")
            for bullet in bullets:
                document.add_paragraph(bullet, style="List Bullet")
            document.add_paragraph("Skills")
            document.save(fit["docx_path"])
            fit["docx_sha256"] = sha256(Path(fit["docx_path"]).read_bytes()).hexdigest()
            return fit

        incumbent = document_fit("repaired", ["Built a parser."])
        duplicate = document_fit("duplicate", ["Built a parser.", "Built a parser."])
        wrong = document_fit("wrong", ["Built a parser."], generation="other")
        good = document_fit("good", ["Built a parser.", "Implemented an editor."])
        for challenger in (duplicate, wrong, good):
            with self.subTest(challenger=challenger["docx_path"]):
                with patch("tailoring.b228_live_joint.restore_live_joint_winner",
                           return_value=(challenger, {"adopted": True})):
                    selected, receipt = restore_unique_fit_density(incumbent_fit=incumbent)
                self.assertEqual(receipt["adopted"], challenger is good)
                self.assertIs(selected, good if challenger is good else incumbent)
                if challenger is not good:
                    self.assertEqual(receipt['final_docx_sha256'], sha256(Path(incumbent['docx_path']).read_bytes()).hexdigest())
                    self.assertEqual(receipt['final_pdf_sha256'], sha256(Path(incumbent['pdf_path']).read_bytes()).hexdigest())
                    self.assertIsNone(receipt['adopted_docx_sha256'])

    def test_verified_historical_incumbent_can_receive_a_missing_density_pass(self):
        from unittest.mock import patch

        self.base["page_density_mode"] = "none"
        enriched = {**self.fit("historic-restored"), "page_density_mode": "maximize"}
        digest = sha256(Path(enriched["docx_path"]).read_bytes()).hexdigest()
        restored = {"adopted": True, "reason": "verified", "adopted_docx_sha256": digest,
                    "adopted_pdf_sha256": sha256(Path(enriched["pdf_path"]).read_bytes()).hexdigest()}
        with patch("tailoring.b228_live_joint.restore_live_joint_winner",
                   return_value=(enriched, restored)) as replay:
            fit, receipt = self.run_joint(
                lambda **kwargs: {"status": "hold_incumbent"},
                settings={**self.settings, "page_density_mode": "maximize"}, restore_render=self.render)
        self.assertEqual(replay.call_args.kwargs["incumbent_fit"], self.base)
        self.assertEqual(fit, enriched)
        self.assertEqual(receipt["adopted_docx_sha256"], digest)

    def test_fast_and_locked_never_render(self):
        for kw in ({'effort':'fast'},{'settings':{'allow_skills_compaction':True,'lock_skills':True}}):
            f,r=self.run_joint(**kw);self.assertEqual(f,self.base);self.assertFalse(r['adopted'])
        self.assertEqual(self.calls,[])
    def test_hold_without_verified_winner(self):
        f,r=self.run_joint(lambda **kw:{'status':'hold_incumbent','stop_reason':'no_candidates'});self.assertEqual(f,self.base);self.assertEqual(r['reason'],'no_candidates')
    def test_reject_fake_hash_and_snapshot(self):
        def wrong(**kw):
            r=self.campaign(**kw);r['best_feasible']['docx_sha256']='wrong';return r
        f,r=self.run_joint(wrong);self.assertEqual(f,self.base);self.assertFalse(r['adopted'])
        self.challenger['fitting_input_snapshot']={}
        f,r=self.run_joint();self.assertEqual(f,self.base);self.assertFalse(r['adopted'])
    def test_challenger_better_than_fitted_draft_but_below_base_is_not_adopted(self):
        def below_base(**kw):
            result = self.campaign(**kw)
            result['best_feasible']['selected_base_comparison']['status'] = 'regressed'
            return result
        fit, receipt = self.run_joint(below_base)
        self.assertEqual(fit, self.base)
        self.assertFalse(receipt['adopted'])
        self.assertEqual(receipt['error'], 'winner_not_strictly_verified_improvement')

    def test_thorough_budget_and_progress(self):
        messages=[]
        def campaign(**kw):
            self.assertEqual(kw['limit'],15);kw['render']({}, {}, 'stacked');return {'status':'hold_incumbent'}
        f,r=self.run_joint(campaign,effort='thorough',progress=messages.append);self.assertEqual(f,self.base);self.assertTrue(any('1 of at most 15' in x for x in messages))
    def test_failure_falls_back(self):
        def bad(**kw):raise ValueError('native unavailable')
        f,r=self.run_joint(bad);self.assertEqual(f,self.base);self.assertFalse(r['adopted'])
    def test_incumbent_changed_is_not_safe_fallback(self):
        def bad(**kw):Path(self.base['docx_path']).write_bytes(b'changed');raise ValueError('bad renderer')
        with self.assertRaises(RuntimeError):self.run_joint(bad)

    def test_b34c_interrupted_adoption_preserves_exact_winner(self):
        for reason in ("elapsed_time_budget_exhausted", "cancelled"):
            with self.subTest(reason=reason):
                def interrupted(**kwargs):
                    result = self.campaign(**kwargs)
                    result["stop_reason"] = reason
                    return result

                def unexpected(*args, **kwargs):
                    self.fail("Interrupted campaign must not start restoration")

                fit, receipt = self.run_joint(interrupted, restore_render=unexpected)
                self.assertTrue(receipt["adopted"])
                self.assertEqual(fit, self.challenger)
                for kind in ("docx", "pdf"):
                    self.assertEqual(receipt["adopted_" + kind + "_sha256"],
                                     sha256(Path(fit[kind + "_path"]).read_bytes()).hexdigest())
                self.assertEqual(receipt["campaign"]["stop_reason"], reason)

    def test_b34c_adoption_does_not_inherit_incumbent_diagnostics(self):
        keys = ("b231a_horizontal_packing", "b254e_marginal_quality_restoration")
        for key in keys:
            self.base[key] = {"sentinel": "incumbent"}
            self.challenger[key] = {"sentinel": "challenger"}
        fit, receipt = self.run_joint()
        self.assertTrue(receipt["adopted"])
        for key in keys:
            self.assertEqual(fit[key], {"sentinel": "challenger"})
        for kind in ("docx", "pdf"):
            self.assertEqual(receipt["adopted_" + kind + "_sha256"],
                             sha256(Path(fit[kind + "_path"]).read_bytes()).hexdigest())
        for key in keys:
            del self.challenger[key]
        fit, receipt = self.run_joint()
        self.assertTrue(receipt["adopted"])
        for key in keys:
            self.assertNotIn(key, fit)

    def test_b34c_retained_fit_preserves_diagnostics(self):
        self.base["b231a_horizontal_packing"] = {"sentinel": "incumbent"}
        self.base["b254e_marginal_quality_restoration"] = {"sentinel": "incumbent"}
        fit, receipt = self.run_joint(lambda **kwargs: {"status": "hold_incumbent"})
        self.assertFalse(receipt["adopted"])
        self.assertEqual(fit, self.base)

    def test_b34c_rejected_restoration_keeps_verified_winner(self):
        from unittest.mock import patch
        with patch("tailoring.b228_live_joint.restore_live_joint_winner",
                   return_value=(deepcopy(self.challenger),
                                 {"adopted": False, "reason": "no_verified_challenger"})) as restore:
            fit, receipt = self.run_joint(restore_render=self.render)
        self.assertEqual(restore.call_count, 1)
        self.assertEqual(restore.call_args.kwargs["incumbent_fit"], self.challenger)
        self.assertEqual(fit, self.challenger)
        self.assertTrue(receipt["adopted"])
        self.assertFalse(receipt["final_restoration"]["adopted"])
        for kind in ("docx", "pdf"):
            self.assertEqual(receipt["adopted_" + kind + "_sha256"],
                             sha256(Path(fit[kind + "_path"]).read_bytes()).hexdigest())
