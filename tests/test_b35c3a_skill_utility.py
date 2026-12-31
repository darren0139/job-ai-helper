import unittest
from copy import deepcopy
from tailoring.b35_skill_utility import assess_skill_utility
from tailoring.skill_selection_relevance import VERSION


def row(skill, kind='exact_named_jd_technology', ids=('r',), **extra):
    return dict(skill=skill, skill_sources=['evidence_library.tool'],
                skill_relevance_policy_version=VERSION, relevance_classification=kind,
                selection_requirement_associations=[dict(requirement_id=i, classification=kind) for i in ids],
                **extra)


class SkillUtilityTests(unittest.TestCase):
    def setUp(self):
        self.analysis = {'canonical_requirements': [dict(requirement_id='r', importance='core')]}

    def assess(self, item, others=(), visible=()):
        return assess_skill_utility(item, stable_analysis=self.analysis,
                                    candidate_rows=[item, *others], visible_skill_keys=set(visible))

    def test_exact_and_unrelated_are_distinct_but_eligible(self):
        exact = self.assess(row('Python'))
        unrelated = self.assess(row('Google Play', 'unrelated_supported_skill', ()))
        self.assertTrue(exact['usable'] and unrelated['usable'])
        self.assertGreater(exact['relevance_band'], unrelated['relevance_band'])
        self.assertEqual(exact['incremental_core_requirement_ids'], ['r'])

    def test_alternative_coverage_not_counted_twice(self):
        item = row('Python', 'accepted_alternative_technology')
        other = row('Java', 'accepted_alternative_technology')
        result = self.assess(item, [other], ['java'])
        self.assertEqual(result['incremental_requirement_ids'], [])
        self.assertEqual(result['relevance_band'], 5)
        self.assertEqual(self.assess(item, [other])['incremental_requirement_ids'], ['r'])

    def test_alias_duplicate(self):
        item = row('PostgreSQL', technology_id='postgres')
        other = row('Postgres', technology_id='postgres')
        result = self.assess(item, [other], ['postgres'])
        self.assertTrue(result['duplicate_technology'])
        self.assertFalse(result['usable'])

    def test_project_change_and_immutability(self):
        item = row('Python')
        self.assertEqual(self.assess(item)['incremental_requirement_ids'], ['r'])
        self.analysis['canonical_requirements'][0].update(match_label='direct', evidence=[dict(section='Projects', source='project')])
        before = deepcopy((item, self.analysis))
        result = self.assess(item)
        self.assertEqual(result['incremental_requirement_ids'], [])
        self.assertEqual(result, self.assess(item))
        self.assertEqual((item, self.analysis), before)

    def test_sparse_jd_preserves_eligibility(self):
        self.analysis = {}
        result = self.assess(row('Python', 'selected_project_supporting_skill', (), fit_selected_project_support=True))
        self.assertTrue(result['sparse_jd'] and result['usable'] and result['selected_project_support'])

    def test_stale_and_unsupported_are_not_usable(self):
        item = row('Python')
        item['skill_relevance_policy_version'] = 'old'
        self.assertFalse(self.assess(item)['usable'])
        item = row('Python')
        item['skill_sources'] = []
        self.assertFalse(self.assess(item)['usable'])

    def test_credential_and_ineligible_requirements_excluded(self):
        self.analysis['canonical_requirements'][0]['credential_policy'] = True
        self.assertEqual(self.assess(row('Python'))['incremental_requirement_ids'], [])


class SelectionPriorityTests(unittest.TestCase):
    def test_incremental_core_precedes_band_and_support(self):
        from tailoring.b35_skill_utility import selection_priority
        base = dict(usable=True, incremental_core_requirement_ids=[],
                    incremental_requirement_ids=[], relevance_band=6,
                    selected_project_support=True)
        self.assertGreater(selection_priority(dict(base, relevance_band=3,
            incremental_core_requirement_ids=["r"], incremental_requirement_ids=["r"])),
            selection_priority(base))
        self.assertEqual(selection_priority(dict(base, usable=False)), (0, 0, 0, 0))


class SlatePriorityTests(unittest.TestCase):
    def test_shared_requirement_is_counted_once(self):
        from tailoring.b35_skill_utility import slate_priority
        analysis = {"canonical_requirements": [dict(requirement_id="r", importance="core")]}
        rows = [row("Python"), row("Java")]
        self.assertEqual(slate_priority(rows, stable_analysis=analysis,
                         visible_skill_keys={"python", "java"}), (1, 1, 12, 0))
        analysis["canonical_requirements"][0].update(match_label="direct", evidence=[dict(section="Projects", source="project")])
        self.assertEqual(slate_priority(rows, stable_analysis=analysis,
                         visible_skill_keys={"python", "java"}), (0, 0, 12, 0))

    def test_prepared_slates_reuse_contributions_and_preserve_order(self):
        from unittest.mock import patch
        from tailoring import b35_skill_utility as utility
        from itertools import combinations
        analysis = {"canonical_requirements": [dict(requirement_id="r", importance="core")]}
        rows = [row("Python"), row("Java"), row("PostgreSQL", technology_id="pg"),
                row("Postgres", technology_id="pg")]
        slates = [set(items) for n in range(5) for items in combinations(
            ["python", "java", "postgresql", "postgres"], n)]
        expected = [utility.slate_priority(rows, stable_analysis=analysis,
                    visible_skill_keys=keys) for keys in slates]
        with patch.object(utility, "assess_skill_utility", wraps=utility.assess_skill_utility) as assess:
            prepared = utility.prepare_slate_priority(rows, stable_analysis=analysis)
            self.assertEqual([prepared(keys) for keys in slates], expected)
            self.assertEqual([prepared(keys) for keys in reversed(slates)], expected[::-1])
            self.assertEqual(assess.call_count, len(rows))
        analysis["canonical_requirements"][0].update(match_label="direct", evidence=[dict(section="Projects", source="project")])
        fresh = utility.prepare_slate_priority(rows, stable_analysis=analysis)
        self.assertEqual(fresh({"python"}), (0, 0, 6, 0))

    def test_key_cache_preserves_unicode_and_large_input(self):
        from tailoring.technology_first_skill_admission import _key, _cached_key
        _cached_key.cache_clear()
        for text in ("C++", "C#", "Straße", "İ / SQL", "x" * 300):
            expected = "".join(c.casefold() for c in text if c.isalnum() or c in "+#")
            self.assertEqual(_key({"skill": text}), expected)
            self.assertEqual(_key({"skill_key": text}), expected)
        self.assertEqual(_cached_key.cache_info().currsize, 4)
        self.assertEqual(_cached_key.cache_info().hits, 4)
