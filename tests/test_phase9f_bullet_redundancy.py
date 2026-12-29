"""Distinct contribution controls for conservative same-activity warnings."""
import unittest
from tailoring.phase9f_bullet_redundancy import compare_project_bullets


class BulletRedundancyTests(unittest.TestCase):
    BASE='Built 30-job corpus regression/audit tooling and GitHub Actions CI across Windows/Ubuntu to validate scoring, taxonomy resolution, sessions, and UI workflows.'
    LIBRARY='Added automated unit tests and GitHub Actions CI across Ubuntu and Windows, running dependency checks, compilation, the full test suite, and a Streamlit startup health check.'

    def test_ci_testing_is_likely_same_work_despite_low_jaccard(self):
        result=compare_project_bullets(self.BASE,self.LIBRARY)
        self.assertEqual(result['status'],'likely_same_work')
        self.assertIn('ci_pipeline',result['shared_activities'])
        self.assertIn('testing_validation',result['shared_activities'])

    def test_one_keyword_does_not_merge_distinct_activity(self):
        self.assertNotEqual(compare_project_bullets(
            'Used React to build an accessibility dashboard.',
            'Built React authentication for an account service.')['status'],'likely_same_work')
        self.assertNotEqual(compare_project_bullets(
            'Set up the React and Supabase project environment and connected the frontend to the PostgreSQL-backed service.',
            'Implemented backend data access through PostgREST and applied Row-Level Security policies to secure database operations.')['status'],'likely_same_work')

    def test_ui_plus_delivery_is_not_automatically_a_duplicate(self):
        x=compare_project_bullets(
            'Implemented user-facing UI features including sliders and level-locking screens to support player progression.',
            'Built gameplay and UI features in a small team, contributing to a completed mobile game released on Google Play.')
        self.assertNotEqual(x['status'],'likely_same_work')

    def test_project_isolation_and_exact_wording(self):
        self.assertEqual(compare_project_bullets(self.BASE,self.BASE)['status'],'same_wording')
        self.assertEqual(compare_project_bullets(self.BASE,self.LIBRARY,same_project=False)['status'],'different_projects')


if __name__ == '__main__':unittest.main()


class CollectiveCIRestorationTests(unittest.TestCase):
    def test_ci_summary_requires_both_witnesses_and_no_extra_detail(self):
        from tailoring.phase9f_bullet_redundancy import restoration_coverage
        summary = 'Built GitHub Actions regression testing and validation for the project.'
        first = 'Created an automated regression testing suite for the project.'
        second = 'Integrated GitHub Actions CI to validate the project changes.'
        self.assertEqual(restoration_coverage(summary, [first, second]), 'collectively_covered')
        self.assertFalse(restoration_coverage(summary, [first]))
        self.assertFalse(restoration_coverage(summary, [second]))
        self.assertFalse(restoration_coverage(summary, [first, second.replace('GitHub Actions', 'GitLab')]))
        self.assertFalse(restoration_coverage(summary.rstrip('.') + ' across Windows and Ubuntu.', [first, second]))


class RestDeliveryRelationshipTests(unittest.TestCase):
    def test_closed_delivery_equivalence_and_restoration(self):
        from tailoring.phase9f_bullet_redundancy import achievement_relationship, restoration_coverage
        left = 'Developed REST APIs for request management.'
        right = 'Implemented REST endpoints for request management.'
        self.assertEqual(achievement_relationship(left, right), 'equivalent')
        self.assertEqual(achievement_relationship(right, left), 'equivalent')
        self.assertEqual(restoration_coverage(left, [right]), 'subsumed')
        self.assertEqual(compare_project_bullets(left, right, same_project=False)['status'], 'different_projects')

    def test_distinct_or_qualified_claims_are_not_equivalent(self):
        from tailoring.phase9f_bullet_redundancy import same_achievement, restoration_coverage
        base = 'Developed REST APIs for request management.'
        for other in (
            'Implemented REST endpoints for user management.',
            'Tested REST endpoints for request management.',
            'Implemented REST endpoints for request management using FastAPI.',
            'Implemented REST endpoints for request management with RBAC.',
            'Implemented REST endpoints for request management and audit logging.',
            'Implemented REST endpoints for request management; integrated PostgreSQL.',
            'Planned REST endpoints for request management.',
            'Implemented REST endpoints for request management without authentication.',
        ):
            with self.subTest(other=other):
                self.assertFalse(same_achievement(base, other))
                self.assertFalse(restoration_coverage(other, [base]))
