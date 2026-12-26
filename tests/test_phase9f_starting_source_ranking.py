from __future__ import annotations

from tests.b213_policy_support import (
    EXPECTED_SCORING_VERSION, DEFAULT_NATIVE_SCORER, P3C2D4, P3C2D3, P3C2D2, P3C2_CONTEXT_STACK, B229C, ACTIVE_B219B, ACTIVE_B222D1, ACTIVE_B219C, ROLLBACK_B219A,
)

import copy
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fitz
from docx import Document

from analysis_stability.stable_evidence_scoring import SCORING_VERSION
from database import tailoring_version_manager as base_manager
from database.global_blueprint_manager import (
    init_global_blueprint_registry,
    list_active_global_blueprints_read_only,
)
from rag.jd_identity import source_version_id
from tailoring.capability_taxonomy import get_default_taxonomy
from tailoring.phase9c_blueprint_evaluation import _target_analysis
from tailoring.phase9f_jd_intake import build_transient_exact_jd_snapshot
from tailoring.phase9f_starting_source_artifacts import (
    Phase9FBArtifactError,
    resolve_starting_source_artifacts,
)
from tailoring.phase9f_exact_verified_reuse import (
    PHASE9F_BLUEPRINT_ARTIFACT_POLICY_VERSION,
    build_exact_verified_reuse_proof,
    ineligible_exact_verified_reuse,
)
from tailoring.phase9f_starting_source_ranking import (
    BASE_RESUME_CONTENT_POLICY_VERSION,
    BASE_RESUME_FORMAT_VERSION,
    BASE_RESUME_VERSION_POLICY_VERSION,
    BLUEPRINT_FORMAT_VERSION,
    BLUEPRINT_IDENTITY_POLICY_VERSION,
    PHASE9F_B_EVIDENCE_POLICY_VERSION,
    PHASE9F_B_RANKING_POLICY_VERSION,
    ROLE_FAMILY_NEAR_TIE_TOLERANCES,
    canonical_json,
    fingerprint_value,
    normalize_active_blueprint_source,
    order_scored_candidates,
    prepare_ranking_context,
    rank_prepared_context,
    rank_starting_resume_sources,
    score_normalized_source,
    validate_ranked_candidate_analysis_snapshot,
)


REPO_ROOT = Path(__file__).resolve().parents[1]
GOLDEN = REPO_ROOT / "ci_fixtures" / (
    "phase9f_starting_source_ranking_golden.json"
)
PINNED_IDENTITY = REPO_ROOT / "ci_fixtures" / (
    "phase9f_b_ranking_identity_pinned_v11.json"
)

# Original V1.16 fixture was reproduced in native commit 9271dba81391.
# Successor pins were independently replayed in committed 7e221dbf77e2,
# under both startup settings; the historical fixture itself is unchanged.
_HISTORICAL_RANKING_PIN = {'fixture_version': 'phase9f-b-ranking-identity-pinned-v11',
 'ranking_input_fingerprint': '9b8401d5a36148035d7d47bdbefda49f87107fefaeefb833fd041122fd789f3c',
 'ranking_fingerprint': '7adec8157cae180226b828f3b46aab405c6017a6ef0d10a58d4fe9bfa07720e3',
 'winner': 'd58dae699b288f9e9ae18c8156a5d3baa21e6cce3636b03e71040e00fc0b409d',
 'candidate_order': ['d58dae699b288f9e9ae18c8156a5d3baa21e6cce3636b03e71040e00fc0b409d',
                     '37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25'],
 'candidate_metrics': [{'normalized_source_fingerprint': 'd58dae699b288f9e9ae18c8156a5d3baa21e6cce3636b03e71040e00fc0b409d',
                        'deterministic_alignment_score': 93,
                        'required_core_coverage_score': 92,
                        'preferred_coverage_score': 100,
                        'evidence_strength_score': 94,
                        'important_gap_count': 0,
                        'deal_breaker_gap_count': 0},
                       {'normalized_source_fingerprint': '37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25',
                        'deterministic_alignment_score': 0,
                        'required_core_coverage_score': 0,
                        'preferred_coverage_score': 0,
                        'evidence_strength_score': 0,
                        'important_gap_count': 6,
                        'deal_breaker_gap_count': 0}],
 'comparison_result_fingerprints': ['2440ebf57a7243a7c1691d9a6fc62f04c3c01b3b36ab7df6935b53b5df6aa415',
                                    '0b73c180da1d7a67476056636cdb7aeb19000e9511772fc1aa9fb915936240b6']}
_CURRENT_RANKING_PINS = {
    P3C2D4: {'ranking_input_fingerprint': '691b1cbb8be1118488885d2328557b58e9def5caacd1bc57ddb0e84a278c0c7d',
     'ranking_fingerprint': '390c74276f09c3ec17568760df750c00748018ba5f1382ea2020a19a5e08db47',
     'winner': '263501d6d8549610501db8de7eecc0d815aa24388966dfe8ef91075c53de6555',
     'candidate_order': ['263501d6d8549610501db8de7eecc0d815aa24388966dfe8ef91075c53de6555',
                         '37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25'],
     'candidate_metrics': [{'normalized_source_fingerprint': '263501d6d8549610501db8de7eecc0d815aa24388966dfe8ef91075c53de6555',
                            'deterministic_alignment_score': 93,
                            'required_core_coverage_score': 92,
                            'preferred_coverage_score': 100,
                            'evidence_strength_score': 94,
                            'important_gap_count': 0,
                            'deal_breaker_gap_count': 0},
                           {'normalized_source_fingerprint': '37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25',
                            'deterministic_alignment_score': 0,
                            'required_core_coverage_score': 0,
                            'preferred_coverage_score': 0,
                            'evidence_strength_score': 0,
                            'important_gap_count': 6,
                            'deal_breaker_gap_count': 0}],
     'comparison_result_fingerprints': ['2440ebf57a7243a7c1691d9a6fc62f04c3c01b3b36ab7df6935b53b5df6aa415',
                                        '0b73c180da1d7a67476056636cdb7aeb19000e9511772fc1aa9fb915936240b6']},
    P3C2D3: {'ranking_input_fingerprint': '827b05c8fb8b0e6c63aafd9c2492e09bdef032f6ce2284946d43e3171f386d5a',
     'ranking_fingerprint': '70eda30da7e9acb41d4e301d0c6ae86266fd63b30242c97ba39f56e3054f2b99',
     'winner': '4c3587f0cbdb43118ed35b8e31377e1fb9a56edd9bedf7f6a6fd2da9b0abb33e',
     'candidate_order': ['4c3587f0cbdb43118ed35b8e31377e1fb9a56edd9bedf7f6a6fd2da9b0abb33e',
                         '37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25'],
     'candidate_metrics': [{'normalized_source_fingerprint': '4c3587f0cbdb43118ed35b8e31377e1fb9a56edd9bedf7f6a6fd2da9b0abb33e',
                            'deterministic_alignment_score': 93,
                            'required_core_coverage_score': 92,
                            'preferred_coverage_score': 100,
                            'evidence_strength_score': 94,
                            'important_gap_count': 0,
                            'deal_breaker_gap_count': 0},
                           {'normalized_source_fingerprint': '37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25',
                            'deterministic_alignment_score': 0,
                            'required_core_coverage_score': 0,
                            'preferred_coverage_score': 0,
                            'evidence_strength_score': 0,
                            'important_gap_count': 6,
                            'deal_breaker_gap_count': 0}],
     'comparison_result_fingerprints': ['2440ebf57a7243a7c1691d9a6fc62f04c3c01b3b36ab7df6935b53b5df6aa415',
                                        '0b73c180da1d7a67476056636cdb7aeb19000e9511772fc1aa9fb915936240b6']},
    P3C2D2: {'ranking_input_fingerprint': 'a130b3cdf272d93656fc9a4a3a54d5dd050df89ada583fd8311b3ea7d32489a4',
     'ranking_fingerprint': '7f9b3649ee00b418d6a87ceda1e789915321f5ec6a03097b8dad8267fa527d72',
     'winner': '89b17e44bd5071eb280940abcdc550983376eee436754426f807f2414b4eb4d6',
     'candidate_order': ['89b17e44bd5071eb280940abcdc550983376eee436754426f807f2414b4eb4d6',
                         '37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25'],
     'candidate_metrics': [{'normalized_source_fingerprint': '89b17e44bd5071eb280940abcdc550983376eee436754426f807f2414b4eb4d6',
                            'deterministic_alignment_score': 93,
                            'required_core_coverage_score': 92,
                            'preferred_coverage_score': 100,
                            'evidence_strength_score': 94,
                            'important_gap_count': 0,
                            'deal_breaker_gap_count': 0},
                           {'normalized_source_fingerprint': '37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25',
                            'deterministic_alignment_score': 0,
                            'required_core_coverage_score': 0,
                            'preferred_coverage_score': 0,
                            'evidence_strength_score': 0,
                            'important_gap_count': 6,
                            'deal_breaker_gap_count': 0}],
     'comparison_result_fingerprints': ['2440ebf57a7243a7c1691d9a6fc62f04c3c01b3b36ab7df6935b53b5df6aa415',
                                        '0b73c180da1d7a67476056636cdb7aeb19000e9511772fc1aa9fb915936240b6']},
    'stable-evidence-v1.16-phase6d20-v312b215-jd-eligibility-v312a17-fullstack-single-row-v312b219a-software-testing-v1-v312b219b-technology-database-v1-v312b222d1-general-software-testing-v1-v312b219c-application-development-v1-v312b229a0-ci-cd-single-witness-v1-v312b229a1-jd-context-v1-v312b229b-linux-unix-v1-v312b229c-data-activity-v1-v312b229d-interpersonal-evidence-v1-p3c2a-qualification-duration-v1-p3c2-context-stack-v1+p3c2d-v1.1': {'ranking_input_fingerprint': '260718e168484a4ecacc6947c02c1634749f20d80c489e40d19459e380d4065e', 'ranking_fingerprint': '139ae932837d2745b752c3e2a3b75ad84944f304c4e5de8fd79b6f000969aa4d', 'winner': 'a2b12c63d9dc419b25984eeb9b07a987e828dede9eb53c9513bac30c2afef7a7', 'candidate_order': ['a2b12c63d9dc419b25984eeb9b07a987e828dede9eb53c9513bac30c2afef7a7', '37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25'], 'candidate_metrics': [{'normalized_source_fingerprint': 'a2b12c63d9dc419b25984eeb9b07a987e828dede9eb53c9513bac30c2afef7a7', 'deterministic_alignment_score': 93, 'required_core_coverage_score': 92, 'preferred_coverage_score': 100, 'evidence_strength_score': 94, 'important_gap_count': 0, 'deal_breaker_gap_count': 0}, {'normalized_source_fingerprint': '37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25', 'deterministic_alignment_score': 0, 'required_core_coverage_score': 0, 'preferred_coverage_score': 0, 'evidence_strength_score': 0, 'important_gap_count': 6, 'deal_breaker_gap_count': 0}], 'comparison_result_fingerprints': ['2440ebf57a7243a7c1691d9a6fc62f04c3c01b3b36ab7df6935b53b5df6aa415', '0b73c180da1d7a67476056636cdb7aeb19000e9511772fc1aa9fb915936240b6']},
    # Exact replay; unchanged candidate metrics and native comparisons.
    P3C2_CONTEXT_STACK: {
        "ranking_input_fingerprint": "40380afa193346714bf58af00565d5f6ee91300683b12c81ca3c5fba82d3cfb2",
        "ranking_fingerprint": "f681f2ffc3c4d4f1131e889fdc02a002444359817c863b382a6780fbd291a1df",
        "winner": "d548f2a25ec036189f59d24382218973e6c0eb36560704ec2f77e7804f8e1ce3",
        "candidate_order": [
            "d548f2a25ec036189f59d24382218973e6c0eb36560704ec2f77e7804f8e1ce3",
            "37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25"
        ],
        "candidate_metrics": [
            {
                "normalized_source_fingerprint": "d548f2a25ec036189f59d24382218973e6c0eb36560704ec2f77e7804f8e1ce3",
                "deterministic_alignment_score": 93,
                "required_core_coverage_score": 92,
                "preferred_coverage_score": 100,
                "evidence_strength_score": 94,
                "important_gap_count": 0,
                "deal_breaker_gap_count": 0
            },
            {
                "normalized_source_fingerprint": "37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25",
                "deterministic_alignment_score": 0,
                "required_core_coverage_score": 0,
                "preferred_coverage_score": 0,
                "evidence_strength_score": 0,
                "important_gap_count": 6,
                "deal_breaker_gap_count": 0
            }
        ],
        "comparison_result_fingerprints": [
            "2440ebf57a7243a7c1691d9a6fc62f04c3c01b3b36ab7df6935b53b5df6aa415",
            "0b73c180da1d7a67476056636cdb7aeb19000e9511772fc1aa9fb915936240b6"
        ]
    },
    B229C: {
        "ranking_input_fingerprint": "25a7ab62dcab04bf1131127c668f37f309233918f90a3b1a4ebe962b5703d2f7",
        "ranking_fingerprint": "f686489cd408abeb91a6024d2eefc843c560723c56eea6369ae3e08565935ada",
        "winner": "c525245f6bf6275fe13e49a75fed979781ccbbd4677861e2302432e53bbb9185",
        "candidate_order": [
            "c525245f6bf6275fe13e49a75fed979781ccbbd4677861e2302432e53bbb9185",
            "37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25"
        ],
        "candidate_metrics": [
            {
                "normalized_source_fingerprint": "c525245f6bf6275fe13e49a75fed979781ccbbd4677861e2302432e53bbb9185",
                "deterministic_alignment_score": 93,
                "required_core_coverage_score": 92,
                "preferred_coverage_score": 100,
                "evidence_strength_score": 94,
                "important_gap_count": 0,
                "deal_breaker_gap_count": 0
            },
            {
                "normalized_source_fingerprint": "37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25",
                "deterministic_alignment_score": 0,
                "required_core_coverage_score": 0,
                "preferred_coverage_score": 0,
                "evidence_strength_score": 0,
                "important_gap_count": 6,
                "deal_breaker_gap_count": 0
            }
        ],
        "comparison_result_fingerprints": [
            "2440ebf57a7243a7c1691d9a6fc62f04c3c01b3b36ab7df6935b53b5df6aa415",
            "0b73c180da1d7a67476056636cdb7aeb19000e9511772fc1aa9fb915936240b6"
        ]
    },
    ACTIVE_B219C: {
        "ranking_input_fingerprint": "73724ed88092a0bfdca8368c5d1d2a6318227844495a6d5b945f186a0506e85f",
        "ranking_fingerprint": "5971b4d600468c71537c5b29d159a1282696f64234c06df0b31e8b993fc7e5c6",
        "winner": "3f32806c24cb75fa18e8724f014c865e714799088028f7bacfe0ec34baa2a4be",
        "candidate_order": [
            "3f32806c24cb75fa18e8724f014c865e714799088028f7bacfe0ec34baa2a4be",
            "37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25"
        ],
        "candidate_metrics": [
            {
                "normalized_source_fingerprint": "3f32806c24cb75fa18e8724f014c865e714799088028f7bacfe0ec34baa2a4be",
                "deterministic_alignment_score": 93,
                "required_core_coverage_score": 92,
                "preferred_coverage_score": 100,
                "evidence_strength_score": 94,
                "important_gap_count": 0,
                "deal_breaker_gap_count": 0
            },
            {
                "normalized_source_fingerprint": "37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25",
                "deterministic_alignment_score": 0,
                "required_core_coverage_score": 0,
                "preferred_coverage_score": 0,
                "evidence_strength_score": 0,
                "important_gap_count": 6,
                "deal_breaker_gap_count": 0
            }
        ],
        "comparison_result_fingerprints": [
            "2440ebf57a7243a7c1691d9a6fc62f04c3c01b3b36ab7df6935b53b5df6aa415",
            "0b73c180da1d7a67476056636cdb7aeb19000e9511772fc1aa9fb915936240b6"
        ]
    },
    ACTIVE_B222D1: {
        "ranking_input_fingerprint": "a143c23d0efbb09f9cc05ef98b9bd1105ee934ebf605a376dd5789abb3a04b73",
        "ranking_fingerprint": "40f3f16b98670655faf945b454e7b9c3d95b24344c4220da9787748a99835e9a",
        "winner": "1fa032699a8f55fcc7610017d67f85940d730f2d01c5995e4731132643ca127a",
        "candidate_order": [
            "1fa032699a8f55fcc7610017d67f85940d730f2d01c5995e4731132643ca127a",
            "37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25"
        ],
        "candidate_metrics": [
            {
                "normalized_source_fingerprint": "1fa032699a8f55fcc7610017d67f85940d730f2d01c5995e4731132643ca127a",
                "deterministic_alignment_score": 93,
                "required_core_coverage_score": 92,
                "preferred_coverage_score": 100,
                "evidence_strength_score": 94,
                "important_gap_count": 0,
                "deal_breaker_gap_count": 0
            },
            {
                "normalized_source_fingerprint": "37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25",
                "deterministic_alignment_score": 0,
                "required_core_coverage_score": 0,
                "preferred_coverage_score": 0,
                "evidence_strength_score": 0,
                "important_gap_count": 6,
                "deal_breaker_gap_count": 0
            }
        ],
        "comparison_result_fingerprints": [
            "2440ebf57a7243a7c1691d9a6fc62f04c3c01b3b36ab7df6935b53b5df6aa415",
            "0b73c180da1d7a67476056636cdb7aeb19000e9511772fc1aa9fb915936240b6"
        ]
    },
    ACTIVE_B219B: {'ranking_input_fingerprint': 'c39f0562714fe68b15ec638f434ec83acd6acfb0ea7a4a5e309fe374a718656d',
 'ranking_fingerprint': '8f2b6150724aac277173784a937e50498f74c95ac1dced74d5809bdaee2e61e6',
 'winner': 'ea4efff1504e0910161ad63d41b46d966e81f19806540f1cb602407108b87725',
 'candidate_order': ['ea4efff1504e0910161ad63d41b46d966e81f19806540f1cb602407108b87725',
                     '37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25'],
 'candidate_metrics': [{'normalized_source_fingerprint': 'ea4efff1504e0910161ad63d41b46d966e81f19806540f1cb602407108b87725',
                        'deterministic_alignment_score': 93,
                        'required_core_coverage_score': 92,
                        'preferred_coverage_score': 100,
                        'evidence_strength_score': 94,
                        'important_gap_count': 0,
                        'deal_breaker_gap_count': 0},
                       {'normalized_source_fingerprint': '37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25',
                        'deterministic_alignment_score': 0,
                        'required_core_coverage_score': 0,
                        'preferred_coverage_score': 0,
                        'evidence_strength_score': 0,
                        'important_gap_count': 6,
                        'deal_breaker_gap_count': 0}],
 'comparison_result_fingerprints': ['2440ebf57a7243a7c1691d9a6fc62f04c3c01b3b36ab7df6935b53b5df6aa415',
                                    '0b73c180da1d7a67476056636cdb7aeb19000e9511772fc1aa9fb915936240b6']},
    ROLLBACK_B219A: {'ranking_input_fingerprint': '0bd341f4d5e816427051c451b806b01dd1ce45cb9600ad26cc1dd0e875b8596b',
 'ranking_fingerprint': '124587a452d4c4aaa2c53dcf5578f53eea43df49febf1b3a2a952fb69a7544c0',
 'winner': '5ed25ebe85246f3ab1c52c7600f92ebb11e1d662f71892042c5b3eadd828757d',
 'candidate_order': ['5ed25ebe85246f3ab1c52c7600f92ebb11e1d662f71892042c5b3eadd828757d',
                     '37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25'],
 'candidate_metrics': [{'normalized_source_fingerprint': '5ed25ebe85246f3ab1c52c7600f92ebb11e1d662f71892042c5b3eadd828757d',
                        'deterministic_alignment_score': 93,
                        'required_core_coverage_score': 92,
                        'preferred_coverage_score': 100,
                        'evidence_strength_score': 94,
                        'important_gap_count': 0,
                        'deal_breaker_gap_count': 0},
                       {'normalized_source_fingerprint': '37ac1958a4ebe8265cd4557f4c1e84425cedc1ff341e828d01ead65c190d0c25',
                        'deterministic_alignment_score': 0,
                        'required_core_coverage_score': 0,
                        'preferred_coverage_score': 0,
                        'evidence_strength_score': 0,
                        'important_gap_count': 6,
                        'deal_breaker_gap_count': 0}],
 'comparison_result_fingerprints': ['2440ebf57a7243a7c1691d9a6fc62f04c3c01b3b36ab7df6935b53b5df6aa415',
                                    '0b73c180da1d7a67476056636cdb7aeb19000e9511772fc1aa9fb915936240b6']},
}


JD_TEXT = """AI Full-Stack Software Engineer

Responsibilities
- Build full-stack user-facing software applications with Python and React.
- Design secure backend APIs and relational database workflows.

Requirements
- Python backend API development.
- React frontend application development.
- PostgreSQL relational database design.
- Authentication workflows and secure database access.

Preferred Qualifications
- Row-Level Security policies and PostgREST integration.
"""

JD_PROFILE = {
    "job_title": "AI Full-Stack Software Engineer",
    "company": "Synthetic Product Lab",
    "location": "Singapore",
    "experience_level": "Junior",
    "responsibilities": [
        "Build full-stack user-facing software applications with Python and React.",
        "Design secure backend APIs and relational database workflows.",
    ],
    "required_skills": [
        "Python backend API development",
        "React frontend application development",
        "PostgreSQL relational database design",
        "Authentication workflows and secure database access",
    ],
    "preferred_skills": [
        "Row-Level Security policies and PostgREST integration"
    ],
    "tools_technologies": [
        "Python",
        "React",
        "PostgreSQL",
        "PostgREST",
    ],
    "soft_skills": [],
    "buzzwords": [],
    "deal_breakers": [],
}


def make_exact_jd(
    *,
    source_type: str = "pasted",
    library_jd_id: int = 0,
    preferred_requirements: list[str] | None = None,
) -> dict:
    return build_transient_exact_jd_snapshot(
        raw_text=JD_TEXT,
        jd_profile=copy.deepcopy(JD_PROFILE),
        source_type=source_type,
        source_url=(
            "https://example.test/saved" if source_type == "saved" else ""
        ),
        library_jd_id=library_jd_id or None,
        saved_source_version_id=(
            source_version_id(JD_TEXT) if source_type == "saved" else ""
        ),
        model_calls=[],
        preferred_requirements=preferred_requirements,
    )


def resume_profile(*, strong: bool, marker: str = "") -> dict:
    bullet = (
        "Built full-stack user-facing React applications with Python backend "
        "APIs, PostgreSQL database design, authentication workflows, "
        "PostgREST, Row-Level Security policies, and secure database access."
        if strong
        else "Documented internal operational workflows and status updates."
    )
    skills = (
        {
            "languages": ["Python", "JavaScript"],
            "frameworks": ["React"],
            "tools": ["PostgreSQL", "PostgREST"],
            "concepts": ["Authentication", "Row-Level Security"],
            "platforms": [],
        }
        if strong
        else {
            "languages": ["C"],
            "frameworks": [],
            "tools": [],
            "concepts": ["Documentation"],
            "platforms": [],
        }
    )
    return {
        "name": f"Synthetic Candidate {marker}",
        "contact": {
            "email": "candidate@example.test",
            "phone": "",
            "linkedin": "",
            "github": "",
            "portfolio": "",
        },
        "summary": "Builds reliable software products.",
        "education": [
            {
                "school": "Example University",
                "degree": "BSc Computer Science",
                "graduation_date": "2026",
                "courses": [],
            }
        ],
        "experience": [
            {
                "title": "Software Engineer",
                "company": "Example Co",
                "date": "2025",
                "bullets": [bullet],
            }
        ],
        "projects": [
            {
                "title": "QueryAI" if strong else "Operations Notes",
                "date": "2026",
                "bullets": [bullet],
            }
        ],
        "skills": skills,
    }


def resume_text(profile: dict) -> str:
    lines = [str(profile.get("name") or "")]
    for section in ("experience", "projects"):
        for row in profile.get(section, []) or []:
            lines.append(str(row.get("title") or ""))
            lines.extend(str(value) for value in row.get("bullets", []) or [])
    for values in (profile.get("skills") or {}).values():
        lines.extend(str(value) for value in values or [])
    return "\n".join(lines)


def write_resume_artifacts(root: Path, text: str) -> tuple[Path, Path]:
    docx_path = root / "approved.docx"
    document = Document()
    for line in text.splitlines():
        document.add_paragraph(line)
    document.save(docx_path)

    pdf_path = root / "approved.pdf"
    pdf = fitz.open()
    try:
        page = pdf.new_page(width=612, height=792)
        inserted = page.insert_textbox(
            fitz.Rect(40, 40, 572, 752),
            text,
            fontsize=7,
        )
        if inserted < 0:
            raise AssertionError("Synthetic test resume did not fit the PDF page.")
        pdf.save(pdf_path)
    finally:
        pdf.close()
    return docx_path, pdf_path


def resolved_blueprint_provenance(
    *,
    generation_id: str,
    artifact_hash_records: list[dict] | None = None,
) -> dict:
    return {
        "chain_status": "resolved",
        "source_resume_result_or_generation": {
            "source_generation": {
                "resolved": True,
                "approval_resolved": True,
                "fit_identity_match": True,
                "generation_id": generation_id,
            },
            "immutable_artifact_hash_records": artifact_hash_records or [],
        },
        "phase8_verification": {
            "resolved": True,
            "blueprint_ready": True,
        },
    }


def make_base(*, strong: bool, display_name: str = "Base Resume", artifact_bytes: bytes | None = None) -> tuple[dict, dict]:
    profile = resume_profile(strong=strong, marker="Base")
    text = resume_text(profile)
    if artifact_bytes is None:
        artifact_bytes = b"synthetic-base-resume-docx"
    artifact_sha = hashlib.sha256(artifact_bytes).hexdigest()
    semantic = {
        "format_version": BASE_RESUME_FORMAT_VERSION,
        "content_policy_version": BASE_RESUME_CONTENT_POLICY_VERSION,
        "artifact": {
            "artifact_sha256": artifact_sha,
            "artifact_type": "docx",
            "artifact_size_bytes": len(artifact_bytes),
        },
        "resume_text": {
            "resume_text_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "resume_text_char_count": len(text),
        },
        "structured_profile_fingerprint": fingerprint_value(profile),
        "profile_contract": {
            "extraction_policy_version": "synthetic",
            "resume_profile_prompt_sha256": "synthetic",
            "resume_profile_stability_version": "synthetic",
        },
    }
    content_fingerprint = fingerprint_value(semantic)
    version_identity = {
        "format_version": BASE_RESUME_FORMAT_VERSION,
        "version_policy_version": BASE_RESUME_VERSION_POLICY_VERSION,
        "master_content_fingerprint": content_fingerprint,
        "version_number": 1,
        "predecessor": {
            "master_version_id": "",
            "master_version_fingerprint": "",
        },
    }
    version_fingerprint = fingerprint_value(version_identity)
    version_id = version_fingerprint[:32]
    snapshot = {
        "format_version": BASE_RESUME_FORMAT_VERSION,
        "master_version_id": version_id,
        "master_version_fingerprint": version_fingerprint,
        "master_content_fingerprint": content_fingerprint,
        "version_number": 1,
        "predecessor": copy.deepcopy(version_identity["predecessor"]),
        "artifact": {
            "artifact_sha256": artifact_sha,
            "artifact_type": "docx",
            "artifact_size_bytes": len(artifact_bytes),
            "original_filename": "base.docx",
            "media_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        },
        "resume_text": text,
        "resume_text_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "resume_text_char_count": len(text),
        "structured_profile": copy.deepcopy(profile),
        "structured_profile_fingerprint": fingerprint_value(profile),
        "semantic_identity": copy.deepcopy(semantic),
        "version_identity": copy.deepcopy(version_identity),
        "extraction_provenance": {"call_count": 0},
    }
    row = {
        "master_version_id": version_id,
        "master_version_fingerprint": version_fingerprint,
        "master_content_fingerprint": content_fingerprint,
        "format_version": BASE_RESUME_FORMAT_VERSION,
        "content_policy_version": BASE_RESUME_CONTENT_POLICY_VERSION,
        "version_policy_version": BASE_RESUME_VERSION_POLICY_VERSION,
        "version_number": 1,
        "artifact_sha256": artifact_sha,
        "artifact_type": "docx",
        "artifact_size_bytes": len(artifact_bytes),
        "original_filename": "base.docx",
        "media_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "resume_text_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "resume_text_char_count": len(text),
        "resume_text": text,
        "structured_profile_fingerprint": fingerprint_value(profile),
        "structured_profile": profile,
        "semantic_identity": semantic,
        "version_identity": version_identity,
        "master_snapshot": snapshot,
        "display_name": display_name,
        "created_at": "2026-08-15T00:00:00",
    }
    artifact = {
        "artifact_id": "base-artifact",
        "master_version_id": version_id,
        "artifact_kind": "original",
        "media_type": row["media_type"],
        "filename": "base.docx",
        "sha256": artifact_sha,
        "byte_size": len(artifact_bytes),
        "authoritative": True,
        "artifact_bytes": artifact_bytes,
        "created_at": "2026-08-15T00:00:00",
    }
    return row, artifact


def make_blueprint(
    *,
    strong: bool,
    role_family_id: str,
    role_family_label: str,
    marker: str,
    display_name: str | None = None,
    historical_score: int = 1,
    status: str = "active",
) -> dict:
    profile = resume_profile(strong=strong, marker=marker)
    text = resume_text(profile)
    frozen = {
        "resume_profile_snapshot": profile,
        "resume_text_snapshot": text,
    }
    semantic = {
        "phase9d_version": BLUEPRINT_FORMAT_VERSION,
        "fingerprint_policy_version": BLUEPRINT_IDENTITY_POLICY_VERSION,
        "role_family": {
            "role_family_id": role_family_id,
            "role_family_label": role_family_label,
        },
        "candidate": {
            "candidate_id": f"candidate-{marker}",
            "candidate_fingerprint": f"candidate-fingerprint-{marker}",
            "phase9b_version": "phase9b-blueprint-candidate-v3",
        },
        "evaluation": {
            "evaluation_id": f"evaluation-{marker}",
            "evaluation_fingerprint": f"evaluation-fingerprint-{marker}",
            "phase9c_version": "phase9c-cross-jd-evaluation-v1",
            "policy_version": "phase9c-same-family-explicit-scope-v3",
            "evidence_link_version": "phase9c-full-snapshot-evidence-v2",
            "scoring_version": SCORING_VERSION,
            "taxonomy_version": get_default_taxonomy().version,
        },
        "resume_snapshot": {
            "complete_snapshot_fingerprint": fingerprint_value(frozen),
            "resume_profile_snapshot_fingerprint": fingerprint_value(profile),
            "resume_text_snapshot_sha256": hashlib.sha256(text.encode()).hexdigest(),
        },
        "stable_input_provenance": [],
    }
    blueprint_fingerprint = fingerprint_value(semantic)
    blueprint_id = blueprint_fingerprint[:32]
    snapshot = {
        "phase9d_version": BLUEPRINT_FORMAT_VERSION,
        "fingerprint_policy_version": BLUEPRINT_IDENTITY_POLICY_VERSION,
        "blueprint_id": blueprint_id,
        "blueprint_fingerprint": blueprint_fingerprint,
        "role_family_id": role_family_id,
        "role_family_label": role_family_label,
        "semantic_identity": semantic,
        "frozen_resume_snapshot": frozen,
        "phase9b_candidate_semantic_snapshot": {},
        "phase9c_evaluation_snapshot": {
            "evaluation_id": f"evaluation-{marker}",
            "aggregate_result": {
                "provisional": False,
                "mean_score": historical_score,
            },
        },
        "phase9c_semantic_identity": {},
        "provenance": {},
    }
    return {
        "blueprint_id": blueprint_id,
        "blueprint_fingerprint": blueprint_fingerprint,
        "phase9d_version": BLUEPRINT_FORMAT_VERSION,
        "fingerprint_policy_version": BLUEPRINT_IDENTITY_POLICY_VERSION,
        "role_family_id": role_family_id,
        "role_family_label": role_family_label,
        "version_number": 1,
        "status": status,
        "candidate_id": f"candidate-{marker}",
        "candidate_fingerprint": f"candidate-fingerprint-{marker}",
        "evaluation_id": f"evaluation-{marker}",
        "evaluation_fingerprint": f"evaluation-fingerprint-{marker}",
        "semantic_identity": semantic,
        "blueprint_snapshot": snapshot,
        "display_name": display_name or f"{marker} Blueprint",
        "notes": "",
        "created_at": "2026-08-15T00:00:00",
    }


def attach_valid_exact_verified_reuse_proof(blueprint: dict) -> dict:
    """Attach a compact proof fixture; persistence proof resolution is tested separately."""
    source_id = blueprint["blueprint_id"]
    source_fingerprint = blueprint["blueprint_fingerprint"]
    proof = build_exact_verified_reuse_proof(
        {
            "blueprint": {
                "id": source_id,
                "fingerprint": source_fingerprint,
                "version": int(blueprint["version_number"]),
            },
            "current_jd": {
                "canonical_jd_id": "exact-jd",
                "source_version_id": "exact-version",
                "raw_jd_sha256": "exact-raw",
                "canonical_requirement_fingerprint": "exact-requirements",
                "canonical_requirement_ids": ["req-a"],
            },
            "source_jd": {
                "canonical_jd_id": "exact-jd",
                "source_version_id": "exact-version",
                "raw_jd_sha256": "exact-raw",
                "canonical_requirement_fingerprint": "exact-requirements",
                "canonical_requirement_ids": ["req-a"],
            },
            "source_generation": {
                "application_id": 106,
                "generation_id": "approved-generation",
            },
            "phase8_verification": {
                "verification_id": "phase8-verification",
                "verification_fingerprint": "phase8-fingerprint",
                "score": 19,
            },
            "phase9c_source_parity": {
                "evaluation_id": "phase9c-evaluation",
                "evaluation_fingerprint": "phase9c-fingerprint",
                "accepted": True,
            },
            "artifact_identity": {
                "policy_version": PHASE9F_BLUEPRINT_ARTIFACT_POLICY_VERSION,
                "artifacts": [
                    {
                        "artifact_kind": "docx",
                        "sha256": "docx-hash",
                        "byte_size": 1,
                    },
                    {
                        "artifact_kind": "pdf",
                        "sha256": "pdf-hash",
                        "byte_size": 1,
                    },
                ],
            },
        }
    )
    blueprint["exact_verified_reuse_proof"] = proof
    return blueprint


def metric_candidate(name: str, relationship: str, values: dict, confidence: str) -> dict:
    return {
        "source_type": "global_blueprint",
        "source_id": name,
        "source_version": 1,
        "source_fingerprint": f"source-{name}",
        "source_content_fingerprint": f"content-{name}",
        "normalized_source_fingerprint": hashlib.sha256(name.encode()).hexdigest(),
        "source_display_name": name,
        "source_role_family_id": name,
        "source_role_family_label": name,
        "role_family_relationship": relationship,
        "role_family_prior_eligible": bool(
            relationship == "same_family" and confidence in {"medium", "high"}
        ),
        "role_family_prior_applied": False,
        "ranking_reason": "canonical_metrics_order",
        "deterministic_alignment_score": values["overall"],
        "required_core_coverage_score": values["required_core"],
        "preferred_coverage_score": values["preferred"],
        "evidence_strength_score": values["evidence"],
        "important_gap_count": values["important_gaps"],
        "deal_breaker_gap_count": values["deal_breaker_gaps"],
        "stable_input_fingerprint": f"input-{name}",
        "comparison_result_fingerprint": f"result-{name}",
    }


class Phase9FStartingSourceRankingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.jd = make_exact_jd()
        self.base, self.base_artifact = make_base(strong=False)
        self.same_family = make_blueprint(
            strong=True,
            role_family_id="ai_fullstack_software_engineering",
            role_family_label="AI & Full-Stack Software Engineering",
            marker="same",
        )

    def test_pinned_ranking_identity_contract(self):
        pinned = json.loads(PINNED_IDENTITY.read_text(encoding="utf-8"))
        base, artifact = make_base(strong=False)
        blueprint = make_blueprint(
            strong=True,
            role_family_id="ai_fullstack_software_engineering",
            role_family_label="AI & Full-Stack Software Engineering",
            marker="identity-pin",
        )
        result = rank_starting_resume_sources(
            exact_jd=make_exact_jd(),
            current_base_resume=base,
            current_base_artifact=artifact,
            global_blueprints=[blueprint],
        )
        actual = {
            "ranking_input_fingerprint": result[
                "ranking_input_fingerprint"
            ],
            "ranking_fingerprint": result["ranking_fingerprint"],
            "winner": result["recommended_source"][
                "normalized_source_fingerprint"
            ],
            "candidate_order": [
                row["normalized_source_fingerprint"]
                for row in result["ranked_candidates"]
            ],
            "candidate_metrics": [
                {
                    key: row[key]
                    for key in (
                        "normalized_source_fingerprint",
                        "deterministic_alignment_score",
                        "required_core_coverage_score",
                        "preferred_coverage_score",
                        "evidence_strength_score",
                        "important_gap_count",
                        "deal_breaker_gap_count",
                    )
                }
                for row in result["ranked_candidates"]
            ],
            "comparison_result_fingerprints": [
                row["comparison_result_fingerprint"]
                for row in result["ranked_candidates"]
            ],
        }
        # Current legacy startup retains B2.19a; it cannot execute the original
        # V1.16 scorer. Keep historical bytes and exact current pins distinct.
        self.assertEqual(pinned, _HISTORICAL_RANKING_PIN)
        legacy = {key: value for key, value in pinned.items() if key != "fixture_version"}
        self.assertEqual(SCORING_VERSION, EXPECTED_SCORING_VERSION)
        self.assertIn(SCORING_VERSION, _CURRENT_RANKING_PINS)
        self.assertEqual(actual, _CURRENT_RANKING_PINS[SCORING_VERSION])
        self.assertEqual(result["semantic_identity"]["scoring"]["scoring_version"], EXPECTED_SCORING_VERSION)
        self.assertEqual(actual["ranking_input_fingerprint"], fingerprint_value(result["semantic_identity"]))
        from tailoring.phase9f_starting_source_ranking import validate_ranked_result_contract
        validate_ranked_result_contract(result, expected_ranking_input_fingerprint=actual["ranking_input_fingerprint"])
        self.assertNotEqual(actual["ranking_input_fingerprint"], legacy["ranking_input_fingerprint"])
        self.assertNotEqual(actual["ranking_fingerprint"], legacy["ranking_fingerprint"])
        def metrics(rows):
            return [{k:v for k,v in row.items() if k != "normalized_source_fingerprint"} for row in rows]
        self.assertEqual(metrics(actual["candidate_metrics"]), metrics(legacy["candidate_metrics"]))
        self.assertEqual(actual["comparison_result_fingerprints"], legacy["comparison_result_fingerprints"])
        repeated = rank_starting_resume_sources(exact_jd=make_exact_jd(),
            current_base_resume=base, current_base_artifact=artifact, global_blueprints=[blueprint])
        self.assertEqual(repeated["ranking_input_fingerprint"], actual["ranking_input_fingerprint"])
        self.assertEqual(repeated["ranking_fingerprint"], actual["ranking_fingerprint"])
        self.assertEqual(
            result["recommended_source"]["source_type"],
            "global_blueprint",
        )
        self.assertEqual(
            [row["source_type"] for row in result["ranked_candidates"]],
            ["global_blueprint", "base_resume"],
        )

    def test_complete_candidate_analysis_snapshot_is_retained_and_valid(self):
        result = self.rank()
        for candidate in result["ranked_candidates"]:
            validated = validate_ranked_candidate_analysis_snapshot(candidate)
            self.assertEqual(
                validated["candidate_analysis_snapshot_fingerprint"],
                candidate["candidate_analysis_snapshot_fingerprint"],
            )
            snapshot = validated["candidate_analysis_snapshot"]
            self.assertEqual(
                snapshot["stable_analysis_snapshot"][
                    "deterministic_alignment_score"
                ],
                candidate["deterministic_alignment_score"],
            )

    def test_candidate_analysis_snapshot_tampering_fails_closed(self):
        candidate = copy.deepcopy(self.rank()["recommended_source"])
        candidate["candidate_analysis_snapshot"]["resume_text_snapshot"] += (
            " tampered"
        )
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            validate_ranked_candidate_analysis_snapshot(candidate)

    def rank(self, *, base=True, blueprints=None, jd=None):
        return rank_starting_resume_sources(
            exact_jd=jd or self.jd,
            current_base_resume=self.base if base else None,
            current_base_artifact=self.base_artifact if base else None,
            global_blueprints=(
                [self.same_family] if blueprints is None else blueprints
            ),
        )

    def test_semantically_identical_jd_provenance_does_not_change_ranking(self):
        pasted = make_exact_jd(source_type="pasted")
        saved = make_exact_jd(source_type="saved", library_jd_id=42)
        first = self.rank(jd=pasted)
        second = self.rank(jd=saved)
        self.assertEqual(first["status"], "ranked")
        self.assertEqual(first["ranking_input_fingerprint"], second["ranking_input_fingerprint"])
        self.assertEqual(first["ranking_fingerprint"], second["ranking_fingerprint"])
        self.assertNotEqual(first["jd_provenance"], second["jd_provenance"])

    def test_corrupt_current_base_fails_complete_ranking_closed(self):
        corrupt = copy.deepcopy(self.base)
        corrupt["resume_text"] += " corrupt"
        result = rank_starting_resume_sources(
            exact_jd=self.jd,
            current_base_resume=corrupt,
            current_base_artifact=self.base_artifact,
            global_blueprints=[self.same_family],
        )
        self.assertEqual(result["status"], "integrity_failed")
        self.assertIsNone(result["recommended_source"])
        self.assertEqual(result["ranked_candidates"], [])
        self.assertTrue(any("base_resume" == row["source_type"] for row in result["integrity_issues"]))

    def test_corrupt_active_blueprint_fails_complete_ranking_closed(self):
        corrupt = copy.deepcopy(self.same_family)
        corrupt["blueprint_snapshot"]["frozen_resume_snapshot"]["resume_text_snapshot"] += " corrupt"
        result = self.rank(blueprints=[corrupt])
        self.assertEqual(result["status"], "integrity_failed")
        self.assertIsNone(result["recommended_source"])
        self.assertTrue(any("global_blueprint" == row["source_type"] for row in result["integrity_issues"]))

    def test_missing_base_is_valid_absence(self):
        result = self.rank(base=False)
        self.assertEqual(result["status"], "ranked")
        self.assertEqual(result["recommended_source"]["source_type"], "global_blueprint")

    def test_blueprint_can_beat_a_weaker_base(self):
        result = self.rank()
        self.assertEqual(result["status"], "ranked")
        self.assertEqual(
            result["recommended_source"]["source_id"],
            self.same_family["blueprint_id"],
        )

    def test_base_can_beat_a_weaker_blueprint(self):
        strong_base, strong_artifact = make_base(strong=True)
        weak_blueprint = make_blueprint(
            strong=False,
            role_family_id="ai_fullstack_software_engineering",
            role_family_label="AI & Full-Stack Software Engineering",
            marker="weak-same-family",
        )
        result = rank_starting_resume_sources(
            exact_jd=self.jd,
            current_base_resume=strong_base,
            current_base_artifact=strong_artifact,
            global_blueprints=[weak_blueprint],
        )
        self.assertEqual(result["status"], "ranked")
        self.assertEqual(
            result["recommended_source"]["source_type"],
            "base_resume",
        )

    def test_no_eligible_sources_is_explicit_and_has_no_winner(self):
        result = self.rank(base=False, blueprints=[])
        self.assertEqual(result["status"], "no_eligible_sources")
        self.assertIsNone(result["recommended_source"])
        self.assertEqual(result["ranked_candidates"], [])

    def test_superseded_blueprint_is_intentionally_excluded(self):
        superseded = copy.deepcopy(self.same_family)
        superseded["status"] = "superseded"
        result = self.rank(blueprints=[superseded])
        self.assertEqual(result["status"], "ranked")
        self.assertEqual(result["recommended_source"]["source_type"], "base_resume")
        self.assertEqual(result["excluded_sources"][0]["reason"], "superseded_or_inactive_blueprint")

    def test_historical_approval_scores_do_not_influence_current_jd_winner(self):
        weak_high_history = make_blueprint(
            strong=False,
            role_family_id="frontend_software_engineering",
            role_family_label="Frontend Software Engineering",
            marker="weak-history",
            historical_score=100,
        )
        strong_low_history = make_blueprint(
            strong=True,
            role_family_id="backend_cloud_software_engineering",
            role_family_label="Backend & Cloud Software Engineering",
            marker="strong-history",
            historical_score=1,
        )
        result = self.rank(base=False, blueprints=[weak_high_history, strong_low_history])
        self.assertEqual(result["recommended_source"]["source_id"], strong_low_history["blueprint_id"])

    def test_exact_verified_blueprint_precedes_higher_fresh_base_without_score_mutation(self):
        strong_base, strong_artifact = make_base(strong=True)
        exact_weak = attach_valid_exact_verified_reuse_proof(
            make_blueprint(
                strong=False,
                role_family_id="operations",
                role_family_label="Operations",
                marker="Exact weak",
            )
        )
        result = rank_starting_resume_sources(
            exact_jd=self.jd,
            current_base_resume=strong_base,
            current_base_artifact=strong_artifact,
            global_blueprints=[exact_weak],
        )
        self.assertEqual(result["recommended_source"]["source_id"], exact_weak["blueprint_id"])
        self.assertEqual(
            result["recommended_source"]["ranking_reason"],
            "exact_verified_reuse_precedence",
        )
        base_candidate = next(
            row for row in result["ranked_candidates"] if row["source_type"] == "base_resume"
        )
        self.assertLess(
            result["recommended_source"]["deterministic_alignment_score"],
            base_candidate["deterministic_alignment_score"],
        )
        self.assertTrue(result["recommended_source"]["exact_verified_reuse_eligible"])

    def test_multiple_exact_verified_blueprints_use_stable_immutable_identity_tie_break(self):
        first = attach_valid_exact_verified_reuse_proof(
            make_blueprint(
                strong=False,
                role_family_id="family-one",
                role_family_label="Family One",
                marker="Exact A",
            )
        )
        second = attach_valid_exact_verified_reuse_proof(
            make_blueprint(
                strong=True,
                role_family_id="family-two",
                role_family_label="Family Two",
                marker="Exact B",
            )
        )
        forward = rank_starting_resume_sources(
            exact_jd=self.jd,
            current_base_resume=None,
            current_base_artifact=None,
            global_blueprints=[first, second],
        )
        reverse = rank_starting_resume_sources(
            exact_jd=self.jd,
            current_base_resume=None,
            current_base_artifact=None,
            global_blueprints=[second, first],
        )
        self.assertEqual(
            forward["recommended_source"]["source_id"],
            reverse["recommended_source"]["source_id"],
        )
        self.assertEqual(
            [row["source_id"] for row in forward["ranked_candidates"]],
            [row["source_id"] for row in reverse["ranked_candidates"]],
        )

    def test_ineligible_exact_reuse_reason_is_diagnostic_not_ranking_semantic(self):
        first_blueprint = copy.deepcopy(self.same_family)
        second_blueprint = copy.deepcopy(self.same_family)
        first_blueprint["exact_verified_reuse_proof"] = (
            ineligible_exact_verified_reuse(
                "exact_verified_reuse_proof_missing",
                blueprint_id=first_blueprint["blueprint_id"],
                blueprint_fingerprint=first_blueprint["blueprint_fingerprint"],
            )
        )
        second_blueprint["exact_verified_reuse_proof"] = (
            ineligible_exact_verified_reuse(
                "legacy_missing_immutable_artifact_provenance",
                blueprint_id=second_blueprint["blueprint_id"],
                blueprint_fingerprint=second_blueprint["blueprint_fingerprint"],
            )
        )

        first = self.rank(blueprints=[first_blueprint])
        second = self.rank(blueprints=[second_blueprint])

        self.assertFalse(
            first["recommended_source"]["exact_verified_reuse_eligible"]
        )
        self.assertFalse(
            second["recommended_source"]["exact_verified_reuse_eligible"]
        )
        self.assertNotEqual(
            first["recommended_source"]["exact_verified_reuse_reason_code"],
            second["recommended_source"]["exact_verified_reuse_reason_code"],
        )
        self.assertEqual(
            first["ranking_input_fingerprint"],
            second["ranking_input_fingerprint"],
        )
        self.assertEqual(
            first["ranking_fingerprint"],
            second["ranking_fingerprint"],
        )

    def test_fresh_blueprint_score_matches_phase9c_target_semantics(self):
        normalized = normalize_active_blueprint_source(self.same_family)
        context = prepare_ranking_context(
            exact_jd=self.jd,
            current_base_resume=None,
            current_base_artifact=None,
            global_blueprints=[self.same_family],
        )
        scored = score_normalized_source(normalized, context["_exact_jd"])
        candidate = {
            "resume_profile_snapshot": copy.deepcopy(
                normalized["resume_profile_snapshot"]
            ),
            "resume_text_snapshot": normalized["resume_text_snapshot"],
        }
        phase9c = _target_analysis(
            candidate,
            self.jd,
            self.jd["canonicalisation"],
        )
        for field in (
            "deterministic_alignment_score",
            "required_core_coverage_score",
            "preferred_coverage_score",
            "evidence_strength_score",
        ):
            self.assertEqual(scored[field], int(phase9c[field]))
        self.assertEqual(
            scored["canonical_requirement_scope_fingerprint"],
            self.jd["canonical_requirement_fingerprint"],
        )

    def test_tailor_resume_supplement_reaches_fresh_target_scoring_without_shared_jd_mutation(self):
        requirement = "Experience with Android app development and Kotlin"
        exact_jd = make_exact_jd(preferred_requirements=[requirement])
        normalized = normalize_active_blueprint_source(self.same_family)
        context = prepare_ranking_context(
            exact_jd=exact_jd,
            current_base_resume=None,
            current_base_artifact=None,
            global_blueprints=[self.same_family],
        )
        scored = score_normalized_source(normalized, context["_exact_jd"])

        local_rows = [
            row
            for row in scored["candidate_analysis_snapshot"][
                "stable_analysis_snapshot"
            ]["canonical_requirements"]
            if row.get("application_requirement_scope") == "application_local"
        ]
        self.assertEqual(
            [row["text"] for row in local_rows],
            ["Experience with Android app development", "Experience with Kotlin"],
        )
        self.assertEqual(len({row["atomic_group_id"] for row in local_rows}), 1)
        self.assertEqual(sum(row["group_weight_fraction"] for row in local_rows), 1.0)
        for row in local_rows:
            self.assertEqual(row["parent_text"], requirement)
            self.assertEqual(row["importance"], "preferred")
            self.assertEqual(row["importance_source"], "user_supplied")
            self.assertFalse(row["canonical_shared"])
        self.assertEqual(
            scored["candidate_analysis_snapshot"]["jd_profile_snapshot"],
            JD_PROFILE,
        )
        self.assertEqual(
            scored["candidate_analysis_snapshot"]["raw_jd_text_snapshot"],
            JD_TEXT.strip(),
        )
        self.assertEqual(
            scored["canonical_requirement_scope_fingerprint"],
            exact_jd["canonical_requirement_fingerprint"],
        )

    def test_distinct_visible_evidence_changes_canonical_outcomes(self):
        weak_blueprint = make_blueprint(
            strong=False,
            role_family_id="backend_cloud_software_engineering",
            role_family_label="Backend & Cloud Software Engineering",
            marker="distinct-weak",
        )
        context = prepare_ranking_context(
            exact_jd=self.jd,
            current_base_resume=None,
            current_base_artifact=None,
            global_blueprints=[self.same_family, weak_blueprint],
        )
        scored = [
            score_normalized_source(source, context["_exact_jd"])
            for source in context["_normalized_sources"]
        ]
        by_id = {row["source_id"]: row for row in scored}
        strong = by_id[self.same_family["blueprint_id"]]
        weak = by_id[weak_blueprint["blueprint_id"]]
        self.assertNotEqual(
            strong["canonical_requirement_results"],
            weak["canonical_requirement_results"],
        )
        self.assertNotEqual(
            strong["comparison_result_fingerprint"],
            weak["comparison_result_fingerprint"],
        )

    def test_golden_calibration_cases_and_selected_tolerances(self):
        fixture = json.loads(GOLDEN.read_text(encoding="utf-8"))
        self.assertEqual(fixture["selected_tolerances"], ROLE_FAMILY_NEAR_TIE_TOLERANCES)
        for case in fixture["cases"]:
            with self.subTest(case=case["name"]):
                rows = [
                    metric_candidate(
                        "cross_family",
                        "cross_family",
                        case["cross_family"],
                        case["jd_confidence"],
                    ),
                    metric_candidate(
                        "same_family",
                        "same_family",
                        case["same_family"],
                        case["jd_confidence"],
                    ),
                ]
                ordered = order_scored_candidates(rows)
                self.assertEqual(ordered[0]["source_id"], case["expected_winner"])
                self.assertEqual(ordered[0]["role_family_prior_applied"], case["prior_applied"])

    def test_materially_stronger_cross_family_blueprint_wins(self):
        cross = make_blueprint(
            strong=True,
            role_family_id="backend_cloud_software_engineering",
            role_family_label="Backend & Cloud Software Engineering",
            marker="cross-strong",
        )
        same_weak = make_blueprint(
            strong=False,
            role_family_id="ai_fullstack_software_engineering",
            role_family_label="AI & Full-Stack Software Engineering",
            marker="same-weak",
        )
        result = self.rank(base=False, blueprints=[same_weak, cross])
        self.assertEqual(result["recommended_source"]["source_id"], cross["blueprint_id"])
        self.assertFalse(result["recommended_source"]["role_family_prior_applied"])

    def test_reverse_enumeration_is_order_independent(self):
        cross = make_blueprint(
            strong=False,
            role_family_id="backend_cloud_software_engineering",
            role_family_label="Backend & Cloud Software Engineering",
            marker="cross",
        )
        first = self.rank(blueprints=[self.same_family, cross])
        second = self.rank(blueprints=[cross, self.same_family])
        self.assertEqual(first["ranking_input_fingerprint"], second["ranking_input_fingerprint"])
        self.assertEqual(first["ranking_fingerprint"], second["ranking_fingerprint"])
        self.assertEqual(
            [row["source_id"] for row in first["ranked_candidates"]],
            [row["source_id"] for row in second["ranked_candidates"]],
        )

    def test_display_name_does_not_change_semantic_identity(self):
        renamed_base = copy.deepcopy(self.base)
        renamed_base["display_name"] = "Renamed Base"
        renamed_blueprint = copy.deepcopy(self.same_family)
        renamed_blueprint["display_name"] = "Renamed Blueprint"
        first = self.rank()
        second = rank_starting_resume_sources(
            exact_jd=self.jd,
            current_base_resume=renamed_base,
            current_base_artifact=self.base_artifact,
            global_blueprints=[renamed_blueprint],
        )
        self.assertEqual(first["ranking_input_fingerprint"], second["ranking_input_fingerprint"])
        self.assertEqual(first["ranking_fingerprint"], second["ranking_fingerprint"])

    def test_changed_semantic_inputs_make_cached_result_stale(self):
        first_context = prepare_ranking_context(
            exact_jd=self.jd,
            current_base_resume=self.base,
            current_base_artifact=self.base_artifact,
            global_blueprints=[self.same_family],
        )
        first = rank_prepared_context(first_context)
        changed = make_blueprint(
            strong=False,
            role_family_id="backend_cloud_software_engineering",
            role_family_label="Backend & Cloud Software Engineering",
            marker="new-active",
        )
        second_context = prepare_ranking_context(
            exact_jd=self.jd,
            current_base_resume=self.base,
            current_base_artifact=self.base_artifact,
            global_blueprints=[self.same_family, changed],
        )
        self.assertNotEqual(
            first["ranking_input_fingerprint"],
            second_context["ranking_input_fingerprint"],
        )

    def test_zero_cost_and_no_input_mutation(self):
        original_jd = canonical_json(self.jd)
        original_base = canonical_json(self.base)
        original_blueprint = canonical_json(self.same_family)
        module_source = (REPO_ROOT / "tailoring" / "phase9f_starting_source_ranking.py").read_text(encoding="utf-8")
        self.assertNotIn("import llm", module_source)
        self.assertNotIn("jd_chroma_rag", module_source)
        self.assertNotIn("global_blueprint_manager", module_source)
        self.assertNotIn("global_master_resume_manager", module_source)
        with patch("database.tailoring_version_manager._connect", side_effect=AssertionError("persistence access")):
            result = self.rank()
        self.assertEqual(
            result["zero_cost_diagnostics"],
            {
                "model_call_count": 0,
                "embedding_call_count": 0,
                "chroma_read_count": 0,
                "chroma_write_count": 0,
                "persistence_write_count": 0,
            },
        )
        self.assertEqual(canonical_json(self.jd), original_jd)
        self.assertEqual(canonical_json(self.base), original_base)
        self.assertEqual(canonical_json(self.same_family), original_blueprint)

    def test_policy_and_evidence_versions_are_in_semantic_identity(self):
        result = self.rank()
        semantic = result["semantic_identity"]
        self.assertEqual(
            semantic["ranking_policy"]["policy_version"],
            PHASE9F_B_RANKING_POLICY_VERSION,
        )
        self.assertEqual(
            semantic["scoring"]["evidence_policy_version"],
            PHASE9F_B_EVIDENCE_POLICY_VERSION,
        )
        self.assertEqual(
            semantic["scoring"]["scoring_version"],
            SCORING_VERSION,
        )

    def test_active_blueprint_loader_succeeds_with_sqlite_query_only(self):
        with tempfile.TemporaryDirectory() as temporary:
            old_path = base_manager.DB_PATH
            base_manager.DB_PATH = Path(temporary) / "phase9f_b.sqlite"
            try:
                init_global_blueprint_registry()
                connection = sqlite3.connect(base_manager.DB_PATH)
                connection.row_factory = sqlite3.Row
                connection.execute("PRAGMA query_only = ON")
                with patch(
                    "database.global_blueprint_manager._connect",
                    return_value=connection,
                ):
                    self.assertEqual(
                        list_active_global_blueprints_read_only(),
                        [],
                    )
            finally:
                base_manager.DB_PATH = old_path

    def test_blueprint_artifacts_resolve_from_immutable_fit_provenance(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            blueprint = copy.deepcopy(self.same_family)
            frozen = blueprint["blueprint_snapshot"]["frozen_resume_snapshot"]
            docx_path, pdf_path = write_resume_artifacts(
                root,
                frozen["resume_text_snapshot"],
            )
            candidate = blueprint["blueprint_snapshot"][
                "phase9b_candidate_semantic_snapshot"
            ]
            candidate.update(
                {
                    "source_generation_id": "approved-generation",
                    "source_verification_fingerprint": "phase8-fingerprint",
                    "fit_result": {
                        "generation_id": "bound-fit-result-generation",
                        "fit_one_page": True,
                        "page_count": 1,
                        "docx_path": str(docx_path),
                        "pdf_path": str(pdf_path),
                    },
                }
            )
            context = prepare_ranking_context(
                exact_jd=self.jd,
                current_base_resume=None,
                current_base_artifact=None,
                global_blueprints=[blueprint],
            )
            result = rank_prepared_context(context)
            resolved = resolve_starting_source_artifacts(
                ranked_candidate=result["recommended_source"],
                normalized_source=context["_normalized_sources"][0],
                current_base_artifact=None,
                current_base_preview_artifact=None,
                global_blueprints=[blueprint],
                blueprint_provenance=resolved_blueprint_provenance(
                    generation_id="approved-generation"
                ),
            )
            self.assertEqual(
                [row["artifact_type"] for row in resolved["artifacts"]],
                ["docx", "pdf"],
            )
            self.assertEqual(
                resolved["preview_pdf"]["artifact_bytes"],
                pdf_path.read_bytes(),
            )
            self.assertTrue(
                all(
                    row["verification_method"]
                    == "frozen_snapshot_token_multiset_v1"
                    for row in resolved["artifacts"]
                )
            )

    def test_changed_blueprint_artifact_fails_frozen_snapshot_verification(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            blueprint = copy.deepcopy(self.same_family)
            frozen = blueprint["blueprint_snapshot"]["frozen_resume_snapshot"]
            docx_path, pdf_path = write_resume_artifacts(
                root,
                frozen["resume_text_snapshot"],
            )
            document = Document()
            document.add_paragraph(
                "Unrelated replacement resume content " * 20
            )
            document.save(docx_path)
            candidate = blueprint["blueprint_snapshot"][
                "phase9b_candidate_semantic_snapshot"
            ]
            candidate.update(
                {
                    "source_generation_id": "approved-generation",
                    "source_verification_fingerprint": "phase8-fingerprint",
                    "fit_result": {
                        "generation_id": "fit-generation",
                        "fit_one_page": True,
                        "page_count": 1,
                        "docx_path": str(docx_path),
                        "pdf_path": str(pdf_path),
                    },
                }
            )
            context = prepare_ranking_context(
                exact_jd=self.jd,
                current_base_resume=None,
                current_base_artifact=None,
                global_blueprints=[blueprint],
            )
            result = rank_prepared_context(context)
            with self.assertRaisesRegex(
                Phase9FBArtifactError,
                "could not be safely verified",
            ):
                resolve_starting_source_artifacts(
                    ranked_candidate=result["recommended_source"],
                    normalized_source=context["_normalized_sources"][0],
                    current_base_artifact=None,
                    current_base_preview_artifact=None,
                    global_blueprints=[blueprint],
                    blueprint_provenance=resolved_blueprint_provenance(
                        generation_id="approved-generation"
                    ),
                )

    def test_authoritative_blueprint_hash_rejects_byte_change(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            blueprint = copy.deepcopy(self.same_family)
            frozen = blueprint["blueprint_snapshot"]["frozen_resume_snapshot"]
            docx_path, pdf_path = write_resume_artifacts(
                root,
                frozen["resume_text_snapshot"],
            )
            candidate = blueprint["blueprint_snapshot"][
                "phase9b_candidate_semantic_snapshot"
            ]
            candidate.update(
                {
                    "source_generation_id": "approved-generation",
                    "source_verification_fingerprint": "phase8-fingerprint",
                    "fit_result": {
                        "generation_id": "fit-generation",
                        "fit_one_page": True,
                        "page_count": 1,
                        "docx_path": str(docx_path),
                        "pdf_path": str(pdf_path),
                    },
                }
            )
            records = [
                {
                    "artifact_kind": kind,
                    "artifact_sha256": hashlib.sha256(
                        path.read_bytes()
                    ).hexdigest(),
                    "artifact_size": path.stat().st_size,
                }
                for kind, path in (("docx", docx_path), ("pdf", pdf_path))
            ]
            context = prepare_ranking_context(
                exact_jd=self.jd,
                current_base_resume=None,
                current_base_artifact=None,
                global_blueprints=[blueprint],
            )
            result = rank_prepared_context(context)
            provenance = resolved_blueprint_provenance(
                generation_id="approved-generation",
                artifact_hash_records=records,
            )
            resolved = resolve_starting_source_artifacts(
                ranked_candidate=result["recommended_source"],
                normalized_source=context["_normalized_sources"][0],
                current_base_artifact=None,
                current_base_preview_artifact=None,
                global_blueprints=[blueprint],
                blueprint_provenance=provenance,
            )
            self.assertTrue(
                all(
                    row["verification_method"]
                    == "authoritative_immutable_application_result_sha256"
                    for row in resolved["artifacts"]
                )
            )

            docx_path.write_bytes(docx_path.read_bytes() + b"changed")
            with self.assertRaisesRegex(
                Phase9FBArtifactError,
                "could not be safely verified",
            ):
                resolve_starting_source_artifacts(
                    ranked_candidate=result["recommended_source"],
                    normalized_source=context["_normalized_sources"][0],
                    current_base_artifact=None,
                    current_base_preview_artifact=None,
                    global_blueprints=[blueprint],
                    blueprint_provenance=provenance,
                )

    def test_missing_blueprint_artifact_fails_read_only(self):
        blueprint = copy.deepcopy(self.same_family)
        candidate = blueprint["blueprint_snapshot"][
            "phase9b_candidate_semantic_snapshot"
        ]
        candidate.update(
            {
                "source_generation_id": "approved-generation",
                "source_verification_fingerprint": "phase8-fingerprint",
                "fit_result": {
                    "generation_id": "fit-generation",
                    "fit_one_page": True,
                    "page_count": 1,
                    "docx_path": "missing-approved.docx",
                    "pdf_path": "missing-approved.pdf",
                },
            }
        )
        context = prepare_ranking_context(
            exact_jd=self.jd,
            current_base_resume=None,
            current_base_artifact=None,
            global_blueprints=[blueprint],
        )
        result = rank_prepared_context(context)
        with self.assertRaisesRegex(
            Phase9FBArtifactError,
            "No approved fitted Blueprint artifact",
        ):
            resolve_starting_source_artifacts(
                ranked_candidate=result["recommended_source"],
                normalized_source=context["_normalized_sources"][0],
                current_base_artifact=None,
                current_base_preview_artifact=None,
                global_blueprints=[blueprint],
                blueprint_provenance=resolved_blueprint_provenance(
                    generation_id="approved-generation"
                ),
            )

    def test_base_resume_artifact_still_uses_authoritative_stored_hash(self):
        context = prepare_ranking_context(
            exact_jd=self.jd,
            current_base_resume=self.base,
            current_base_artifact=self.base_artifact,
            global_blueprints=[],
        )
        result = rank_prepared_context(context)
        resolved = resolve_starting_source_artifacts(
            ranked_candidate=result["recommended_source"],
            normalized_source=context["_normalized_sources"][0],
            current_base_artifact=self.base_artifact,
            current_base_preview_artifact=None,
            global_blueprints=[],
        )
        self.assertEqual(
            resolved["artifacts"][0]["sha256"],
            self.base_artifact["sha256"],
        )

        changed = copy.deepcopy(self.base_artifact)
        changed["artifact_bytes"] += b"changed"
        with self.assertRaisesRegex(
            Phase9FBArtifactError,
            "failed hash or size validation",
        ):
            resolve_starting_source_artifacts(
                ranked_candidate=result["recommended_source"],
                normalized_source=context["_normalized_sources"][0],
                current_base_artifact=changed,
                current_base_preview_artifact=None,
                global_blueprints=[],
            )


if __name__ == "__main__":
    unittest.main()
