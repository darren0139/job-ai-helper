"""Explicitly registered document scoring upgrades; never a prefix-based trust rule.

Registration is not activation. Future releases add a reviewed exact edge and tests.
The historical B2.15 event shape remains unchanged.
"""
import os

NATIVE_POLICY_ENV = "JOB_AI_HELPER_V312A17_NATIVE_FULLSTACK_POLICY"
NATIVE_POLICY_TOKEN = "v312a17_fullstack_single_row"
NATIVE_POLICY_ACTIVE = os.environ.get(NATIVE_POLICY_ENV, NATIVE_POLICY_TOKEN).strip() == NATIVE_POLICY_TOKEN

LEGACY = frozenset({'stable-evidence-v1.16-phase6d20', 'stable-evidence-v1.16-phase6d20-v312a17-fullstack-single-row'})
B215 = 'stable-evidence-v1.16-phase6d20-v312b215-jd-eligibility-v312a17-fullstack-single-row'
B219A = B215 + '-v312b219a-software-testing-v1'
# Policy-only edges are exact and scope-preserving. Legacy eligibility correction
# is a separately reviewed removal-only edge. An unused registration is inert.
B219B = B219A + '-v312b219b-technology-database-v1'
GENERAL_SOFTWARE_TESTING_VERSION = 'v312b222d1-general-software-testing-v1'
B222D1 = B219B + '-' + GENERAL_SOFTWARE_TESTING_VERSION
APPLICATION_DEVELOPMENT_VERSION = 'v312b219c-application-development-v1'
B219C = B222D1 + '-' + APPLICATION_DEVELOPMENT_VERSION
B229A0 = B219C + '-v312b229a0-ci-cd-single-witness-v1'
B229A1 = B229A0 + '-v312b229a1-jd-context-v1'
B229B = B229A1 + '-v312b229b-linux-unix-v1'
B229C = B229B + '-v312b229c-data-activity-v1'
B229D = B229C + "-v312b229d-interpersonal-evidence-v1"
P3C2A = B229D + "-p3c2a-qualification-duration-v1"
P3C2_CONTEXT_STACK = P3C2A + "-p3c2-context-stack-v1"
P3C2D = P3C2_CONTEXT_STACK + "+p3c2d-v1"
P3C2D1 = P3C2_CONTEXT_STACK + "+p3c2d-v1.1"
P3C2D2 = P3C2D1 + "+language-implementation-witness-v1"
P3C2D3 = P3C2D2 + "+experience-and-test-witness-v1"
P3C2D4 = P3C2D3 + "+interpersonal-evidence-v2"
DEFAULT_NATIVE_SCORER = P3C2D4
ROLLBACK_SCORER = 'stable-evidence-v1.16-phase6d20-v312b219a-software-testing-v1'
POLICY_ONLY_EDGES = frozenset({
    (B215, B219A), (B219A, B219B), (B219B, B222D1), (B222D1, B219C), (B219C, B229A0),
    (P3C2_CONTEXT_STACK, P3C2D), (P3C2D, P3C2D1), (P3C2D1, P3C2D2), (P3C2D2, P3C2D3),
    (P3C2D3, P3C2D4),
    (B229A1, B229B), (B229B, B229C), (B229C, B229D), (B229D, P3C2A), (P3C2A, P3C2_CONTEXT_STACK),
})
JD_SCOPE_EDGES = frozenset({(B229A0, B229A1)})

# B2.54f corrected JD section inference and can legitimately change canonical
# requirement scope while the exact saved JD text remains unchanged. Keep this
# migration separately registered from scoring-only edges so unrelated parser
# changes cannot silently acquire scope-migration semantics.
B254F_JD_STRUCTURE_PREVIOUS = "jd-structure-inference-v1.0.3"
B254F_JD_STRUCTURE_CURRENT = "jd-structure-inference-v1.0.4"
JD_EXTRACTION_SCOPE_EDGES = frozenset({
    (B254F_JD_STRUCTURE_PREVIOUS, B254F_JD_STRUCTURE_CURRENT),
})

def policy_path(old, new):
    if not isinstance(old,str) or not isinstance(new,str) or old == new:
        return None
    edges = POLICY_ONLY_EDGES | JD_SCOPE_EDGES | frozenset((x,B215) for x in LEGACY)
    queue = [(old,)]
    while queue:
        path = queue.pop(0)
        for a,b in sorted(edges):
            if a != path[-1] or b in path:
                continue
            extended = path + (b,)
            if b == new:
                return extended
            queue.append(extended)
    return None

def changes_jd_scope(path):
    return bool(path and any(edge in JD_SCOPE_EDGES for edge in zip(path, path[1:])))


def changes_jd_extraction_scope(previous_version, current_version):
    return (previous_version, current_version) in JD_EXTRACTION_SCOPE_EDGES


def needs_exact_recheck(decision, active):
    stable = (decision.get('effective_starting_comparison') or decision.get('comparison') or {}).get('stable_analysis_snapshot') or {}
    old = stable.get('scoring_version')
    # Preserve the existing B2.15 runtime semantics. Subsequent upgrades must
    # not silently use a historical frozen score, even if the JD IDs agree.
    scoped_identity = stable.get('matching_policy_identity')
    same_runtime = old == active or (isinstance(scoped_identity,str) and bool(scoped_identity) and old == active + '+' + scoped_identity)
    return bool(not same_runtime and active not in LEGACY | {B215})

def enforce_fresh_receipt(active):
    # Keep the explicit pre-A1.7 legacy rollback behaviour only for its exact
    # original version; known and future nonlegacy versions require freshness.
    return active != 'stable-evidence-v1.16-phase6d20'
