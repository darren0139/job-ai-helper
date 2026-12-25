from __future__ import annotations

import unittest

from analysis_stability.stable_evidence_scoring import (
    JD_SEMANTIC_ELIGIBILITY_VERSION,
    canonicalise_requirements,
    classify_jd_statement_semantics,
)
from analysis_stability.jd_knowledge_preview import build_jd_knowledge
from tailoring.phase6d6_structured_matching import technology_requirement_structure
from tailoring.production_requirement_resolver import resolve_requirement_with_production_knowledge


class App163RequirementInterpretation(unittest.TestCase):
    def test_programme_training_benefits_do_not_become_core_responsibilities(self):
        benefit = (
            "Through HAP, you will get access to challenging projects, on-the-job learning and "
            "a series of online-based classroom training and be supported with a development framework."
        )
        decision = classify_jd_statement_semantics(
            "get access to challenging projects, on-the-job learning and classroom training",
            source="raw_jd.unheaded_explicit_role_obligation",
            source_context=benefit,
        )
        self.assertEqual(JD_SEMANTIC_ELIGIBILITY_VERSION, decision["semantic_eligibility_version"])
        self.assertEqual("training_outcome", decision["semantic_type"])
        self.assertFalse(decision["score_eligible"])
        benefit_view = build_jd_knowledge("Job Description\n" + benefit)["requirements"]
        self.assertTrue(benefit_view)
        self.assertFalse(benefit_view[0]["score_eligible"])

    def test_in_role_heading_and_unbulleted_action_groups_are_extracted(self):
        raw = """In this role you will:

Identify Requirement

Support discussions with stakeholders to understand business needs and user requirements
Support the requirements analysis and participate in technical design

Develop Applications

Support the development of application concepts and architecture
Support the development of program logic for new features
Use prescribed guidelines or policies to analyse and resolve problems

Implement Applications

Support testing of the developed applications
Deploy applications according to specifications
Investigate issues and conduct root cause analysis
Apply bug-fixes
Document implementation procedures

About you

Graduating in Dec 2026

Good technical knowledge and experience in object-oriented programming, .Net 4.0 and above, C#, SQL Server and / or ASP
"""
        rows = canonicalise_requirements({}, raw)["requirements"]
        texts = {row["text"] for row in rows}
        self.assertNotIn("Identify Requirement", texts)
        self.assertNotIn("Develop Applications", texts)
        self.assertNotIn("Implement Applications", texts)
        self.assertNotIn("About you", texts)
        self.assertIn("Graduating in Dec 2026", texts)
        self.assertIn("Support discussions with stakeholders to understand business needs and user requirements", texts)
        self.assertIn("Support testing of the developed applications", texts)
        self.assertIn("Deploy applications according to specifications", texts)
        self.assertIn("Investigate issues and conduct root cause analysis", texts)

    def test_unresolved_compound_preserves_recognized_technology_terms(self):
        raw = (
            "Requirements\n"
            "Good technical knowledge and experience in object-oriented programming, .Net 4.0 and above, "
            "C#, SQL Server and / or ASP"
        )
        requirement = canonicalise_requirements({}, raw)["requirements"][0]
        structure = technology_requirement_structure(requirement)
        self.assertEqual("native_scoped_terms_unresolved", structure["source"])
        self.assertEqual("unresolved", structure["mode"])
        resolution = resolve_requirement_with_production_knowledge(requirement)
        self.assertEqual("UNRESOLVED", resolution["knowledge_status"])
        self.assertFalse(resolution["identity_scope"]["identity_resolved"])
        view = build_jd_knowledge(raw)["requirements"][0]
        self.assertEqual("UNRESOLVED", view["status"])
        self.assertTrue(view["score_eligible"])
        self.assertIn(".NET", view["technologies"])
        self.assertIn("C#", view["technologies"])
        self.assertEqual("MIXED_SCOPE", view["technology_scope_status"])
        self.assertFalse(view["compound"]["complete"])


if __name__ == "__main__":
    unittest.main()
