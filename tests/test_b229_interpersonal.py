"""B2.29d contextual evidence across native, project and shortlist consumers."""
import unittest

from analysis_stability import b229_recognition
from analysis_stability.b229_interpersonal import VERSION
from tailoring.phase6d_ranking_adapter import match_requirement_to_candidate
from tailoring.phase9f_scoring_policy_registry_v312b2190 import (
    B229C, B229D, NATIVE_POLICY_ACTIVE, POLICY_ONLY_EDGES, changes_jd_scope, policy_path,
)
from tailoring.stable_tailoring_ranking import _apply_deterministic_requirement_overrides, _bullet_supports_requirement_match
from tests.test_b229_recognition import native

TEAM = "Good communication and teamwork skills"
TECHNICAL = (
    "Implemented rules allowing only required tier-to-tier communication.",
    "Implemented UDP/TCP communication over sockets.",
    "Enabled communication between distributed services.",
    "Implemented inter-process communication with a shared queue.",
    "Engineered API communication and authenticated API clients.",
    "Coordinated data exchange between software components.",
    "Coordinated batch processes and integrated services.",
    "Communicated with clients over TCP.",
)
HUMAN = (
    "Collaborated with a game designer.",
    "Coordinated development with another engineer.",
    "Communicated technical findings to stakeholders.",
    "Worked with cross-functional teams.",
    "Participated in team-based development.",
    "Presented results to colleagues or clients.",
    "Explained network integration risks to the design team.",
)


def row_for(text):
    return {"text": text, "importance": "core", "requirement_id": "behavior"}


@unittest.skipUnless(NATIVE_POLICY_ACTIVE, "explicit rollback runtime")
class InterpersonalEvidenceTests(unittest.TestCase):
    def label(self, req, text, *, experience=True):
        scope = b229_recognition.evidence_requirement(row_for(req))
        self.assertIsNotNone(scope)
        hit = b229_recognition.evaluate(scope, text, experience=experience)
        return hit[0] if hit else 'none'

    def test_registered_successor_does_not_change_jd_scope(self):
        self.assertEqual(policy_path(B229C, B229D), (B229C, B229D))
        self.assertIn((B229C, B229D), POLICY_ONLY_EDGES)
        self.assertFalse(changes_jd_scope(policy_path(B229C, B229D)))
        self.assertIsNone(policy_path(B229D, B229C))

    def test_technical_and_human_communication_are_distinguished(self):
        for text in TECHNICAL:
            with self.subTest(text=text):
                self.assertEqual(self.label(TEAM, text), 'none')
                self.assertEqual(self.label('Cross-functional teamwork', text), 'none')
                self.assertEqual(self.label('Written and verbal communication', text), 'none')
        for text in HUMAN:
            with self.subTest(text=text):
                self.assertEqual(self.label(TEAM, text), 'transferable')
        both = 'Collaborated with network engineers and presented UDP integration results to stakeholders.'
        self.assertEqual(self.label(TEAM, both), 'direct')
        self.assertEqual(self.label(TEAM, both, experience=False), 'none')
        self.assertIsNone(b229_recognition.evidence_requirement(row_for('Experience with UDP network communication protocols')))

    def test_membership_teamwork_stakeholders_and_responsibility_stay_distinct(self):
        self.assertEqual(self.label('Teamwork skills', 'Member of a team of eight.'), 'weak')
        self.assertEqual(self.label('Team membership', 'Member of a team of eight.'), 'direct')
        self.assertEqual(self.label('Teamwork skills', 'C++, Team of 8'), 'none')
        self.assertEqual(self.label('Teamwork skills', HUMAN[0]), 'direct')
        self.assertEqual(self.label('Cross-functional teamwork', HUMAN[0]), 'weak')
        self.assertEqual(self.label('Cross-functional teamwork', HUMAN[3]), 'direct')
        self.assertEqual(self.label('Cross-functional collaboration', TECHNICAL[5]), 'none')
        self.assertEqual(self.label('Cross-functional collaboration', HUMAN[0]), 'weak')
        self.assertEqual(self.label('Collaborate with business analysts and data scientists', HUMAN[0]), 'weak')
        self.assertEqual(self.label('Collaborate with engineers', HUMAN[1]), 'direct')
        self.assertEqual(self.label('Stakeholder communication skills', HUMAN[2]), 'direct')
        self.assertEqual(self.label('Stakeholder communication skills', HUMAN[0]), 'none')
        self.assertEqual(self.label('Team leadership skills', 'Led four engineers during delivery.'), 'direct')
        self.assertEqual(self.label('Team leadership skills', 'Managed a cross-functional team.'), 'direct')
        self.assertEqual(self.label('Team leadership skills', 'Managed incident queues for engineers.'), 'none')
        self.assertEqual(self.label('Team leadership skills', 'Owned delivery of the reporting pipeline.'), 'none')
        self.assertEqual(self.label('Take ownership', 'Owned delivery of the reporting pipeline.'), 'direct')
        self.assertEqual(self.label('Take ownership', 'Led four engineers during delivery.'), 'none')
        self.assertEqual(self.label('Teamwork skills', 'Did not collaborate with the engineering team.'), 'none')

    def test_compound_innovation_initiative_and_teamwork_need_distinct_evidence(self):
        compound = 'Innovative, proactive and a strong team player'
        self.assertEqual(
            self.label(compound, 'Collaborated with a custom-engine team to integrate systems.'),
            'transferable',
        )
        self.assertEqual(
            self.label(compound, 'Proactively introduced a novel workflow and collaborated with the engine team.'),
            'direct',
        )

    def test_native_reselects_authoritative_witness_and_rejects_injected_proposals(self):
        injected = {'present': [{'keyword': TEAM, 'match_type': 'direct', 'evidence_type': 'direct',
                                 'matched_resume_term': TECHNICAL[0], 'found_in': 'projects'}], 'missing': []}
        for bullets, label in ((TECHNICAL, 'none'), ((*TECHNICAL, HUMAN[0]), 'transferable')):
            report = native('Requirements\n' + TEAM, bullets=bullets, injected=injected)
            target = next(r for r in report['canonical_requirements'] if r['text'] == TEAM)
            self.assertEqual(target['match_label'], label)
            self.assertEqual(target['b229_recognition']['version'], VERSION)
            self.assertEqual([r['text'] for r in target['evidence']], [] if label == 'none' else [HUMAN[0]])

    def test_project_rank_bullet_priority_and_generic_adapter_share_scoped_decision(self):
        req = row_for(TEAM)
        good, bad = HUMAN[0], TECHNICAL[0]
        records = [{'kind': 'bullet', 'source': 'evidence_library', 'evidence_id': str(i), 'text': text}
                   for i, text in enumerate((bad, good))]
        matches = {"behavior": {"match_label": "direct"}}
        _apply_deterministic_requirement_overrides(matches=matches, candidate={}, requirements={"behavior": req},
                                                    project_profile={'evidence_records': records})
        hit = matches["behavior"]
        self.assertEqual(hit["match_label"], "transferable")
        self.assertEqual(hit["evidence_snippets"], [good])
        self.assertTrue(_bullet_supports_requirement_match(good, hit))
        self.assertFalse(_bullet_supports_requirement_match(bad, hit))
        self.assertEqual(match_requirement_to_candidate(requirement=req, candidate_evidence_text=bad)["label"], "none")

