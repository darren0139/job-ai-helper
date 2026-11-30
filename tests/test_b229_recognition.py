"""Scoped JD and document recognition with no provider calls."""
import unittest
from unittest.mock import patch

from analysis_stability import b229_recognition as recognition
from analysis_stability import stable_evidence_scoring as scorer
from tailoring.fresh_target_evidence_scoring import apply_fresh_taxonomy_evidence_rediscovery
from tailoring.phase9f_scoring_policy_registry_v312b2190 import (
    B229A0, B229A1, B229B, B229C, DEFAULT_NATIVE_SCORER, JD_SCOPE_EDGES,
    NATIVE_POLICY_ACTIVE, POLICY_ONLY_EDGES, ROLLBACK_SCORER, changes_jd_scope, policy_path,
)
from tailoring.skill_selection_relevance import recognize_skill_relevance
from tailoring.stable_tailoring_ranking import (
    _apply_deterministic_requirement_overrides, _bullet_supports_requirement_match, _skill_requirement_relevance,
)

INTEGRATION = 'Build and support data integration from databases, APIs, and files.'
WAREHOUSE = 'Understanding of databases and data warehousing concepts'
LINUX = 'Familiarity with Linux/Unix environments'
WAREHOUSE_JD = '\n'.join([
    'Responsibilities', INTEGRATION, 'Develop and maintain data pipelines and ETL/ELT workflows.',
    '', 'Requirements', 'Experience building AI systems', WAREHOUSE, LINUX,
    'Knowledge of SQL', 'Experience with Python',
    '', 'Additional Information', 'Only shortlisted candidates will be contacted.',
])


def canonical(jd):
    return scorer.canonicalise_requirements({}, jd)


def native(jd, *, bullets=(), skills=(), injected=None):
    scope = canonical(jd)
    raw_resume = '\n'.join([*bullets, *skills])
    profile = {'projects': [{'title': 'Delivery Platform', 'bullets': list(bullets)}],
               'skills': {'Technologies': list(skills)}}
    keyword = (injected if injected is not None else scorer.build_deterministic_keyword_match(
        requirements=scope['requirements'], acronym_map=scope['acronym_map'],
        resume_profile=profile, raw_resume_text=raw_resume,
    ))
    return scorer.build_stable_analysis(jd_profile={}, keyword_match=keyword, raw_jd_text=jd,
                                        raw_resume_text=raw_resume, resume_profile=profile,
                                        retrieval_mode_override='lexical')


@unittest.skipUnless(NATIVE_POLICY_ACTIVE, 'explicit rollback runtime')
class CanonicalRecognitionTests(unittest.TestCase):
    def test_current_identity_and_explicit_migration_edges(self):
        self.assertEqual(scorer.SCORING_VERSION, DEFAULT_NATIVE_SCORER)
        path = policy_path(B229A0, B229C)
        self.assertEqual(path, (B229A0, B229A1, B229B, B229C))
        self.assertEqual(JD_SCOPE_EDGES.intersection(POLICY_ONLY_EDGES), set())
        self.assertTrue(changes_jd_scope(path))
        self.assertFalse(changes_jd_scope(policy_path(B229A1, B229C)))
        self.assertIsNone(policy_path(B229A0, B229C + '.unregistered'))
        self.assertIsNone(policy_path(B229C, ROLLBACK_SCORER))

    def test_heading_is_not_inferred_acronym_expansion(self):
        current = canonical(WAREHOUSE_JD)
        with scorer.pre_b229_jd_scope():
            prior = canonical(WAREHOUSE_JD)
        self.assertEqual(prior['acronym_map']['ai'], 'additional information')
        self.assertNotIn('ai', current['acronym_map'])
        self.assertEqual(scorer.learn_acronym_map(['Research Artificial Intelligence (AI)']), {'ai': 'artificial intelligence'})
        self.assertNotIn('ai', scorer.learn_acronym_map(['Additional Information (AI)', 'Build AI systems']))
        self.assertNotIn('ai', scorer.learn_acronym_map(['AI', 'Artificial Intelligence', 'Adaptive Interfaces']))
        self.assertEqual(scorer.learn_acronym_map(['Service level agreement (SLA)'])['sla'], 'service level agreement')

    def test_understanding_restores_statement_and_preserves_section_context(self):
        old_context = scorer.pre_b229_jd_scope()
        with old_context:
            prior = canonical(WAREHOUSE_JD)
        self.assertFalse(any(row['text'] == WAREHOUSE for row in prior['requirements']))
        result = {row['text']: row for row in canonical(WAREHOUSE_JD)['requirements']}
        self.assertIn(WAREHOUSE, result)
        self.assertIn(LINUX, result)
        self.assertEqual(result['Knowledge of SQL']['importance'], 'core')
        self.assertTrue(result[WAREHOUSE]['source_provenance'])
        self.assertNotIn('Additional Information', result)

        other = canonical('\n'.join([
            'Helpful background', '- Familiarity with TypeScript', '- Understanding of browser rendering',
            '- Experience with frontend development',
            '', 'Preferred Qualifications', 'A solid understanding of asynchronous messaging',
            'Familiarity with distributed services', 'Knowledge of event processing',
        ]))
        values = {row['text']: row['importance'] for row in other['requirements']}
        self.assertNotIn('Helpful background', values)
        self.assertEqual(values['A solid understanding of asynchronous messaging'], 'preferred')
        self.assertEqual(values['Familiarity with distributed services'], 'preferred')

    def test_nested_responsibility_heading_and_understanding_remain_distinct(self):
        rows = canonical('Responsibilities\nApplication Security\n'
                         '- Build customer application safeguards for credential rotation workflows.\n'
                         'Understanding of service authentication\n'
                         '- Implement secure credential rotation for existing web services.')['requirements']
        text = {r['text'] for r in rows}
        self.assertNotIn('Application Security', text)
        self.assertIn('Understanding of service authentication', text)

    def test_scope_transition_requires_the_exact_historical_parser(self):
        from tailoring.phase9f_policy_transition_v312b215c import classify_transition
        from tests.test_v312b215c_policy_transition import _decision, _snapshot

        with scorer.pre_b229_jd_scope():
            prior = canonical(WAREHOUSE_JD)['requirements']
        current = canonical(WAREHOUSE_JD)['requirements']
        previous_snapshot = _snapshot(prior, WAREHOUSE_JD)
        current_snapshot = _snapshot(current, WAREHOUSE_JD)
        decision = _decision(previous_snapshot)
        decision['comparison']['stable_analysis_snapshot']['scoring_version'] = B229A0
        result = classify_transition(decision=decision, current_jd=current_snapshot, active_scorer=B229C)
        self.assertEqual(set(result['added_requirement_ids']),
                         set(current_snapshot['canonical_requirement_ids']) - set(previous_snapshot['canonical_requirement_ids']))
        self.assertTrue(result['added_requirement_ids'])

        for row in prior:
            if row['text'] == LINUX:
                row['group_weight_fraction'] = 0.5
        tampered = _decision(_snapshot(prior, WAREHOUSE_JD))
        tampered['comparison']['stable_analysis_snapshot']['scoring_version'] = B229A0
        with self.assertRaisesRegex(ValueError, 'frozen requirement geometry'):
            classify_transition(decision=tampered, current_jd=current_snapshot, active_scorer=B229C)

    def test_parent_atoms_keep_one_allocation_and_source_context(self):
        rows = canonical(WAREHOUSE_JD)['requirements']
        group = [row for row in rows if row['parent_text'] == INTEGRATION.rstrip('.')]
        self.assertEqual(len(group), 4)
        self.assertEqual(sum(r['group_weight_fraction'] for r in group), 1)
        self.assertTrue(all(r['source_provenance'] for r in group))
        self.assertEqual({recognition.requirement(r).sources for r in group}, {(), ('database',), ('api',), ('files',)})
        self.assertEqual(len({r['requirement_id'] for r in rows}), len(rows))


@unittest.skipUnless(NATIVE_POLICY_ACTIVE, 'explicit rollback runtime')
class DataActivityTests(unittest.TestCase):
    def test_false_proposals_and_taxonomy_do_not_rescue_unrelated_witnesses(self):
        false_examples = (
            'Integrated A* pathfinding into a C++ engine to support dynamic navigation for enemy AI.',
            'Developed a content browser for navigating game assets and importing asset files.',
            'Used SSH and WinSCP for file transfer, editing and log administration.',
            'Designed REST APIs for role-based access control and user login.',
        )
        maliciously_broad_proposal = {'present': [{'keyword': INTEGRATION, 'matched_resume_term': false_examples[0],
                                                  'match_type': 'direct'}], 'missing': []}
        report = native(WAREHOUSE_JD, bullets=false_examples, skills=('Pandas', 'Python'),
                        injected=maliciously_broad_proposal)
        activity = [row for row in report['canonical_requirements'] if row['parent_text'] == INTEGRATION.rstrip('.')]
        self.assertEqual({row['match_label'] for row in activity}, {'none'})
        etl = next(row for row in report['canonical_requirements'] if 'ETL/ELT' in row['text'])
        self.assertEqual(etl['match_label'], 'weak')
        with patch('tailoring.fresh_target_evidence_scoring._best_taxonomy_support',
                   return_value=({'label': 'direct'}, {'section': 'projects', 'source': 'p', 'text': false_examples[0]})):
            checked, _ = apply_fresh_taxonomy_evidence_rediscovery(activity, resume_profile={})
        self.assertEqual(checked, activity)

    def test_real_db_api_file_and_pipeline_witnesses(self):
        bullets = (
            'Deployed PostgreSQL databases on Amazon RDS and verified persistence across service restarts.',
            'Fetched records from REST APIs and normalized JSON payloads for analytics.',
            'Ingested PDF and Markdown documents, indexed their contents, and retrieved relevant passages.',
            'Implemented ETL workflows that extracted CSV rows, transformed product records and loaded PostgreSQL tables.',
        )
        rows = native(WAREHOUSE_JD, bullets=bullets)['canonical_requirements']
        group = {row['atomic_focus']: row for row in rows if row['parent_text'] == INTEGRATION.rstrip('.')}
        self.assertTrue(all(row['match_label'] == 'direct' for row in group.values()))
        self.assertIn(group['files']['evidence'][0]['text'], (bullets[2], bullets[3]))
        etl = next(row for row in rows if 'ETL/ELT' in row['text'])
        self.assertEqual(etl['match_label'], 'direct')
        warehouse = next(row for row in rows if row['text'] == WAREHOUSE)
        self.assertEqual(warehouse['match_label'], 'transferable')

    def test_data_flow_on_an_api_is_not_generic_api_construction(self):
        spec = recognition.requirement({'text': 'Integrate data from APIs'})
        self.assertIsNone(recognition.evaluate(spec, 'Built REST APIs for account authentication.'))
        self.assertEqual(recognition.evaluate(spec, 'Collected telemetry records and transmitted JSON payloads via REST APIs.')[0], 'direct')
        compound = recognition.requirement({'text': 'Integrate data from APIs and databases'})
        self.assertEqual(recognition.evaluate(compound, 'Fetched records from REST APIs and parsed JSON.')[0], 'transferable')
        self.assertEqual(recognition.evaluate(compound, 'Fetched records from REST APIs and stored data in a PostgreSQL database.')[0], 'direct')

    def test_database_deployment_is_related_and_migration_is_integration(self):
        spec = recognition.Requirement('integration', ('database',))
        self.assertEqual(recognition.evaluate(spec, 'Deployed a PostgreSQL database on Amazon RDS.')[0], 'transferable')
        self.assertEqual(recognition.evaluate(spec, 'Migrated data from an existing PostgreSQL database to Neon.')[0], 'direct')
        self.assertIsNone(recognition.evaluate(spec, 'PostgreSQL', experience=False))
        self.assertIsNone(recognition.evaluate(spec, 'Did not migrate data from the PostgreSQL database.'))

    def test_frozen_skill_ranking_cannot_restore_an_old_direct_etl_label(self):
        analysis = native('Responsibilities\nDevelop and maintain ETL pipelines.', skills=('Pandas',))
        row, = analysis['canonical_requirements']
        saved = {'skill': 'Pandas', 'jd_relevance': 5, 'requirement_match_details': [{
            'requirement_id': row['requirement_id'], 'match_label': 'direct',
            'strategy': 'frozen_baseline_exact_selected_skill_v1',
        }]}
        ranked, = recognize_skill_relevance([saved], analysis)
        self.assertEqual(ranked['selection_relevance_band'], 0)
        self.assertEqual(ranked['selection_requirement_associations'], [])

    def test_schema_migrations_and_implementation_have_distinct_relationships(self):
        database = recognition.Requirement('integration', ('database',))
        schema_only = 'Implemented PostgreSQL schema migrations for application releases.'
        self.assertEqual(recognition.evaluate(database, schema_only)[0], 'transferable')
        pipeline = recognition.requirement({'text': 'Monitor data pipelines and troubleshoot data quality issues'})
        implemented = 'Implemented an ingestion data pipeline for warehouse records.'
        operated = 'Monitored data pipelines and diagnosed data quality issues in incoming records.'
        self.assertEqual(recognition.evaluate(pipeline, implemented)[0], 'transferable')
        self.assertEqual(recognition.evaluate(pipeline, operated)[0], 'direct')

    def test_project_rank_and_bullet_priority_share_native_context(self):
        reqs = {r['requirement_id']: r for r in canonical(WAREHOUSE_JD)['requirements']
                if r['parent_text'] == INTEGRATION.rstrip('.')}
        good = 'Ingested PDF documents and indexed content for semantic retrieval.'
        bad = 'Implemented a content browser for navigating game assets.'
        records = [{'kind': 'bullet', 'source': 'resume', 'evidence_id': str(i), 'text': b}
                   for i, b in enumerate([bad, good])]
        matches = {rid: {'match_label': 'direct'} for rid in reqs}
        _apply_deterministic_requirement_overrides(matches=matches, candidate={}, requirements=reqs,
                                                    project_profile={'evidence_records': records})
        files_id = next(rid for rid, row in reqs.items() if row['text'] == 'files')
        self.assertEqual(matches[files_id]['evidence_snippets'], [good])
        self.assertTrue(_bullet_supports_requirement_match(good, matches[files_id]))
        self.assertFalse(_bullet_supports_requirement_match(bad, matches[files_id]))


@unittest.skipUnless(NATIVE_POLICY_ACTIVE, 'explicit rollback runtime')
class EnvironmentRecognitionTests(unittest.TestCase):
    def test_linux_cli_and_unix_each_satisfy_familiarity_alternative(self):
        jd = 'Requirements\n' + LINUX
        for skill in ('Linux CLI', 'FreeBSD command line'):
            with self.subTest(skill=skill):
                rows = native(jd, skills=(skill,))['canonical_requirements']
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]['match_label'], 'direct')
                self.assertEqual(rows[0]['evidence'][0]['text'], skill)
                self.assertEqual(rows[0]['b229_recognition']['version'], recognition.ENVIRONMENT_VERSION)

    def test_explicit_both_and_advanced_operation_have_stricter_floors(self):
        both = recognition.requirement({'text': 'Familiarity with both Linux and Unix environments'})
        self.assertEqual(recognition.evaluate(both, 'Linux CLI', experience=False)[0], 'transferable')
        self.assertEqual(recognition.evaluate(both, 'Linux and FreeBSD CLI', experience=False)[0], 'direct')
        both_row, = native('Requirements\nFamiliarity with both Linux/Unix environments',
                           skills=('Linux CLI', 'Unix shells'))['canonical_requirements']
        self.assertEqual(both_row['match_label'], 'direct')
        self.assertEqual({row['text'] for row in both_row['evidence']}, {'Linux CLI', 'Unix shells'})
        admin = recognition.requirement({'text': 'Administer Linux servers in production'})
        self.assertEqual(recognition.evaluate(admin, 'Linux CLI', experience=False)[0], 'weak')
        self.assertEqual(recognition.evaluate(admin, 'Administered Linux servers in a test lab.')[0], 'transferable')
        self.assertEqual(recognition.evaluate(admin, 'Administered and patched Linux servers in production.')[0], 'direct')
        troubleshooting = recognition.requirement({'text': 'Diagnose faults on Unix systems'})
        self.assertEqual(recognition.evaluate(troubleshooting, 'Linux CLI', experience=False), None)
        self.assertEqual(recognition.evaluate(troubleshooting, 'Diagnosed network failures on Solaris servers.')[0], 'direct')
        self.assertIsNone(recognition.evaluate(admin, 'Windows administration'))

    def test_skill_ranking_and_fit_relevance_recognise_the_same_alternative(self):
        analysis = native('Requirements\n' + LINUX, skills=('Linux CLI',))
        requirements = {r['requirement_id']: r for r in analysis['canonical_requirements']}
        _, _, _, matched, details = _skill_requirement_relevance('Linux CLI', requirements)
        self.assertEqual(matched, list(requirements))
        self.assertEqual(details[0]['strategy'], recognition.ENVIRONMENT_VERSION)
        ranked = recognize_skill_relevance([{'skill':'Linux CLI'}, {'skill':'Windows CLI'}], analysis)
        self.assertEqual(ranked[0]['skill'], 'Linux CLI')
        self.assertEqual(ranked[0]['selection_requirement_associations'][0]['classification'], 'accepted_alternative_technology')
        self.assertFalse(ranked[1]['selection_requirement_associations'])

