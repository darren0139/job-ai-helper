import unittest
from tailoring.full_pool_guard_b231a1 import seed_supported_rows, full_pool_horizontal_keys, compatible_draft, should_retain_previous

class FullPoolTests(unittest.TestCase):
    def rows(self, n):
        return [{'skill': f'Skill{i}', 'category': 'Tools', 'evidence_strength': 5, 'resume_support': True} for i in range(n)]

    def test_all_500_screened(self):
        rows = self.rows(500)
        self.assertEqual(len(full_pool_horizontal_keys(rows, [r['skill'] for r in rows], [], str, project_support_verified=False)), 500)

    def test_seed_not_fixed_18(self):
        rows = self.rows(131)
        self.assertEqual(len(seed_supported_rows(rows, [{'category':'Tools','items':[r['skill'] for r in rows]}])), 131)

    def test_small_seed_minimum(self):
        self.assertEqual(len(seed_supported_rows(self.rows(131), [])), 8)

    def test_late_high_relevance(self):
        rows = self.rows(350)
        rows[-1]['selection_relevance_band'] = 4
        self.assertIn(rows[-1], seed_supported_rows(rows, []))

    def test_legacy_seed_budget_is_accounted_in_rendered_categories(self):
        rows = [
            {'skill': 'Database design', 'category': 'Backend & Database', 'selection_relevance_band': 1},
            {'skill': 'FastAPI', 'category': 'Backend & Database', 'selection_relevance_band': 4},
            {'skill': 'PostgreSQL', 'category': 'Backend & Database', 'selection_relevance_band': 1},
            *[{'skill': label, 'category': 'Programming', 'selection_relevance_band': 4}
              for label in ('Python', 'Java', 'C++', 'C#', 'Rust', 'Kotlin', 'Lua', 'TypeScript')],
        ]
        seed = [{'category': 'Backend & Database', 'items': ['FastAPI', 'PostgreSQL']}]
        selected = seed_supported_rows(rows, seed)
        self.assertIn(rows[2], selected)
        self.assertNotIn(rows[0], selected)
        self.assertIn(rows[1], selected)

    def test_support_and_admission(self):
        rows = self.rows(4)
        rows[0]['resume_support'] = False
        rows[0]['fit_selected_project_support'] = True
        rows[0]['evidence_strength'] = 3
        rows[0]['supporting_project_evidence'] = [{'fit_selected_project': {'title': 'Selected'},
                                                   'evidence_id': 9, 'content_fingerprint': 'fp'}]
        rows[1]['evidence_strength'] = 1
        rows[3]['resume_support'] = False
        args = rows, ['Skill0','Skill1','Skill2','Skill3'], ['Skill2'], str
        self.assertEqual(full_pool_horizontal_keys(*args, project_support_verified=False), {'Skill1'})
        self.assertEqual(full_pool_horizontal_keys(*args, project_support_verified=True), {'Skill0','Skill1'})

    def test_horizontal_admits_band_zero_authenticated_retained_project_skill(self):
        useful = {'skill':'PostgreSQL', 'selection_relevance_band':0, 'evidence_strength':3,
                  'resume_support':False, 'fit_selected_project_support':True,
                  'supporting_project_evidence':[{'fit_selected_project':{'title':'Service'},
                      'evidence_id':44,'content_fingerprint':'abc'}]}
        unsupported = {'skill':'Unrelated', 'selection_relevance_band':0, 'evidence_strength':5,
                       'resume_support':False, 'fit_selected_project_support':False,
                       'supporting_project_evidence':[]}
        weak_link = {'skill':'Incidental', 'selection_relevance_band':0, 'evidence_strength':5,
                     'resume_support':False, 'fit_selected_project_support':True,
                     'supporting_project_evidence':[{'fit_selected_project':{'title':'Service'}}]}
        keys = full_pool_horizontal_keys([useful, unsupported, weak_link],
            ['PostgreSQL','Unrelated','Incidental'], [], lambda value:value,
            project_support_verified=True)
        self.assertEqual(keys, {'PostgreSQL'})

    def test_band_zero_without_verified_retained_project_is_excluded(self):
        row = {'skill':'PostgreSQL','evidence_strength':5,'resume_support':False,
               'fit_selected_project_support':True,'supporting_project_evidence':[
                   {'fit_selected_project':{'title':'Service'},'evidence_id':44,'content_fingerprint':'abc'}]}
        self.assertEqual(full_pool_horizontal_keys([row],['PostgreSQL'],[],lambda value:value,
            project_support_verified=False), set())

class GuardTests(unittest.TestCase):
    def setUp(self):
        from copy import deepcopy
        self.old = {'application_id':162,'generation_id':'old','status':'draft',
                    'projects':{'adaptive_fit_original_projects':[1]},'skills':{'adaptive_fit_original_skill_ranking':[2]},
                    'life':{'generation_input_fingerprint':'abc','fit':{'status':'completed','settings':{'adaptive_skills_mode':'preserve_supported'}}}}
        self.new = deepcopy(self.old);self.new['generation_id']='new'
        self.decision = {k:'same' for k in ('base_docx_sha256','jd_sha256','canonical_requirement_fingerprint','native_identity')}
        self.decision['eligible'] = True

    def compatible(self, context=True):
        return compatible_draft(self.old,self.new,context_matches=context,lifecycle=lambda g:g['life'])

    def test_exact_context(self): self.assertTrue(self.compatible())
    def test_changed_context(self): self.assertFalse(self.compatible(False))
    def test_cross_app(self):
        self.new['application_id']=163;self.assertFalse(self.compatible())
    def test_changed_settings(self):
        self.new['life']['fit']['settings']['spacing_mode']='other';self.assertFalse(self.compatible())
    def test_changed_ranking(self):
        self.new['skills']['adaptive_fit_original_skill_ranking']=[3];self.assertFalse(self.compatible())
    def test_approval_status_not_changed(self):
        self.old['status']='approved';self.assertFalse(self.compatible())
    def test_regression(self):
        self.assertTrue(should_retain_previous(self.decision,self.decision,{'status':'regressed'}))
    def test_ineligible(self):
        self.assertTrue(should_retain_previous(self.decision,{**self.decision,'eligible':False},{'status':'equivalent'}))
    def test_improvement_and_equivalence_allowed(self):
        for status in ('improved','equivalent','unavailable'):
            self.assertFalse(should_retain_previous(self.decision,self.decision,{'status':status}))
    def test_policy_mismatch(self):
        self.assertFalse(should_retain_previous(self.decision,{**self.decision,'native_identity':'changed'},{'status':'regressed'}))
    def test_prior_not_eligible(self):
        self.assertFalse(should_retain_previous({**self.decision,'eligible':False},self.decision,{'status':'regressed'}))


class FullPoolOptimizedPolicyTests(unittest.TestCase):
    def test_screens_dynamic_pools_and_deduplicates_only_equivalent_skill_names(self):
        from tailoring.adaptive_skill_selection_v2 import apply_adaptive_skill_selection, full_pool_skill_identity

        programming = ["C", "C#", "C++", "Python", "Kotlin"]
        labels = [*programming, "GitHub", "GitHub Actions", "GitHub Actions (CI)"]
        for count in (71, 131, 256, 500, 641):
            with self.subTest(count=count):
                names = labels + [f"Skill {i}" for i in range(count - len(labels))]
                pool = [{"skill": label, "category": "Tools", "resume_support": True,
                         "selection_relevance_band": 2 if label in labels else 1,
                         "evidence_strength": 5, "skill_sources": ["evidence_library.tool"]} for label in names]
                skills = {"skill_lines": [{"category": "Tools", "items": list(labels[:-1])}],
                          "deterministic_skill_ranking": pool}
                chosen = apply_adaptive_skill_selection(skills, mode="full_pool_optimized")
                receipt = chosen["adaptive_fit_selection"]
                self.assertEqual(receipt["screened_skill_count"], count)
                self.assertEqual(receipt["eligible_skill_count"], count - 1)
                self.assertEqual(len(receipt["restoration_eligible_skill_keys"]), count - 1)
                self.assertEqual(receipt["exclusion_reasons"], [{
                    "skill": "GitHub Actions (CI)",
                    "reason": "equivalent_alias",
                    "retained_label": "GitHub Actions",
                }])
                selected = [item for line in chosen["skill_lines"] for item in line["items"]]
                self.assertCountEqual(selected, [*labels[:-1], "Skill 0"])
                self.assertCountEqual(
                    [item for line in chosen["skill_lines"] if line["category"] == "Programming"
                     for item in line["items"]],
                    programming,
                )
                self.assertCountEqual(
                    [item for line in chosen["skill_lines"] if line["category"] == "Tools & Platforms"
                     for item in line["items"]],
                    ["GitHub", "GitHub Actions", "Skill 0"],
                )
                self.assertEqual(len({full_pool_skill_identity(label) for label in selected}), len(selected))
