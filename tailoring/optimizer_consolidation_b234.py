"""B2.34 bounded, source-grounded consolidation proposals; never grants score/approval.

Only authenticated current project text is considered. The existing Phase 6C
metadata merger and CAR gate remain authoritative for proposal construction;
the joint native campaign owns adoption. No model or database access here.
"""
from copy import deepcopy
from itertools import combinations
import re

from tailoring.phase9f_bullet_redundancy import achievement_relationship, partial_overlap, preserves_achievement

VERSION = 'b234-native-consolidation-v1'
PROOF = 'b234_consolidation_trials'
# Specific repeated clause patterns, not project names or application IDs.
_TEAM = re.compile(r"^Integrated team members['’] code into a working (?P<target>build|Android application)(?P<tail> and implemented [^.;:]+|, supporting collaboration across a \d+-person project)?\.$", re.I)
_CI = re.compile(r"^(?P<action>(?:Built|Added|Implemented|Developed) [^.;:]+?) and GitHub Actions CI across (?P<os>Windows/Ubuntu|Ubuntu/Windows|Ubuntu and Windows|Windows and Ubuntu)(?P<tail> to validate [^.;:]+|, running [^.;:]+)\.$", re.I)


_CI_OPERATION = re.compile(
    r"^(?P<action>(?:Automated|Built|Added|Implemented|Developed|Created) [^.;:]+?) "
    r"(?:(?:and|with) (?:cross-platform CI with GitHub Actions|GitHub Actions CI) (?:on|across) "
    r"(?P<platforms>Windows/Ubuntu|Ubuntu/Windows|Ubuntu and Windows|Windows and Ubuntu))"
    r"(?P<tail> to validate [^.;:]+|, running [^.;:]+)\.$", re.I,
)


def _consolidate_ci_operations(a, b):
    """Combine separate performed tests and the two purposes of the same workflow."""
    first, second = _CI_OPERATION.fullmatch(a), _CI_OPERATION.fullmatch(b)
    if not (first and second):
        return None
    validator, runner = (first, second) if first['tail'].startswith(' to validate ') else (second, first)
    if not (validator['tail'].startswith(' to validate ') and runner['tail'].startswith(', running ')):
        return None
    # Keep test execution and its toolchain together for native evidence
    # recognition, then preserve the separate regression action and purpose.
    wording = runner[0][:-1] + '; ' + _lower_initial(validator['action']) + validator['tail'] + '.'
    return wording if _shorter(a, b, wording) else None


def _lower_initial(text):
    return text[:1].lower() + text[1:]


def _shorter(a, b, merged):
    return bool(merged and merged not in (a, b) and len(merged) + 8 <= len(a) + len(b)
                and len(merged.split()) <= 65)


def candidate_wording(a, b):
    """Remove only a proven shared clause; carry each distinct source clause verbatim.

    Narrow grammars intentionally leave unknown paraphrases to the existing
    safe fusion builder. No project-specific strings, guessed facts or numbers.
    """
    activity = partial_overlap(a, b)
    if activity == 'enemy_navigation':
        from tailoring.phase9f_bullet_redundancy import _ENGINE_PATHFINDING, _norm

        lead, detail = (a, b) if _ENGINE_PATHFINDING.fullmatch(_norm(a)) else (b, a)
        # Literal clauses keep both claims without asserting that one caused the other.
        merged = lead.rstrip('.') + '; ' + _lower_initial(detail)
        if (lead.endswith('.') and detail.endswith('.') and len(merged.split()) <= 65
                and ';' not in lead + detail):
            return merged, activity
    if activity == 'containerized_deployment':
        from tailoring.candidate_quality_b241b_b239g import deployment_wording
        merged = deployment_wording(a, b)
        if _shorter(a, b, merged):
            return merged, activity
    if activity == 'team_code_integration':
        x, y = _TEAM.fullmatch(a), _TEAM.fullmatch(b)
        if x and y:
            tails = [m['tail'] or '' for m in (x, y)]
            actions = [t for t in tails if t.lower().startswith(' and implemented ')]
            outcomes = [t for t in tails if t.lower().startswith(', supporting collaboration ')]
            if len(actions) == len(outcomes) == 1:
                target = next((m['target'] for m in (x, y) if m['target'].casefold() == 'android application'), x['target'])
                merged = "Integrated team members' code into a working " + target + outcomes[0] + ',' + actions[0] + '.'
                if _shorter(a, b, merged):
                    return merged, activity
    elif activity == 'ci_testing_validation':
        x, y = _CI.fullmatch(a), _CI.fullmatch(b)
        if x and y:
            validate = next((m for m in (x, y) if m['tail'].lower().startswith(' to validate ')), None)
            running = next((m for m in (x, y) if m['tail'].lower().startswith(', running ')), None)
            if validate and running and validate is not running:
                # Keep the original validation clause and associate the second
                # checks with CI, not with an unrelated unit-test claim.
                merged = validate[0][:-1] + '; ' + _lower_initial(running['action']) + ', with CI' + running['tail'][1:] + '.'
                if _shorter(a, b, merged):
                    return merged, activity
        merged = _consolidate_ci_operations(a, b)
        if merged:
            return merged, activity
    return None


def compact_ci_wording(a, b, *, styled=False):
    """Shorter grammatical variant of a proven CI fusion; retain all clauses."""
    original = candidate_wording(a,b)
    if not original or original[1] != 'ci_testing_validation': return None
    x,y = _CI.fullmatch(a), _CI.fullmatch(b)
    if not x or not y: return None
    validate = next((m for m in (x,y) if m['tail'].lower().startswith(' to validate ')),None)
    running = next((m for m in (x,y) if m['tail'].lower().startswith(', running ')),None)
    if not validate or not running or running['action'].casefold() != 'added automated unit tests': return None
    action = validate['action']
    if styled:
        if not action.startswith('Built '): return None
        action = 'Developed ' + action[6:]
    result = (action + ' and automated unit tests; GitHub Actions CI on ' + validate['os']
              + ' validates ' + validate['tail'][13:] + ', running ' + running['tail'][10:] + '.')
    # Keep all validation targets/checks; only remove duplicate CI scaffolding.
    return result if len(result) < len(original[0]) else None


def _safe_original_choice(a, b, ma, mb):
    """Literal subsumption only: a complete original plus a separate conjunction.

    Require the removed source to have no extra saved coverage/protection.
    Native comparisons still decide whether its wording may disappear.
    """
    if not partial_overlap(a, b):
        return False
    if (mb.get('protect_during_fitting') or mb.get('protected_requirement_ids')
            or mb.get('unique_required_core_count') or mb.get('fusion_source_count', 1) not in (None, 1)):
        return False
    if not set(mb.get('supported_requirement_ids') or []) <= set(ma.get('supported_requirement_ids') or []):
        return False
    # Only allow a complete source sentence whose retained alternative starts
    # with that entire assertion followed by an explicit positive action.
    if not a.endswith('.') or not b.endswith('.'):
        return False
    extra = a[len(b)-1:] if a.startswith(b[:-1]) else ''
    return bool(re.fullmatch(r' and (?:implemented|added|built|developed) [^.;:]+\.', extra, re.I)
                and not re.search(r'\b(?:not|never|instead|without|removed|replaced)\b', extra, re.I))


def _metadata(row):
    texts, metas = row.get('draft_bullets'), row.get('bullet_evidence_priorities')
    if (not isinstance(texts, list) or not isinstance(metas, list) or len(texts) != len(metas)
            or any(not isinstance(t, str) or not t.strip() for t in texts) or len(set(texts)) != len(texts)):
        return None
    if any(not isinstance(m, dict) or m.get('bullet_index') != i or m.get('bullet_text') != t
           for i, (t, m) in enumerate(zip(texts, metas))):
        return None
    return metas


def _proof_valid(record, texts):
    if not isinstance(record, dict) or record.get('version') != VERSION:
        return False
    src, out = record.get('sources'), record.get('retained')
    if (not isinstance(src, list) or len(src) != 2 or any(not isinstance(t, str) for t in src)
            or len(set(src)) != 2 or out not in texts
            or any(t in texts for t in src if t != out)):
        return False
    if record.get('method') == 'shared_clause_fusion':
        replaced = record.get('replaced_wordings', src)
        if (not isinstance(replaced, list) or len(replaced) != 2
                or any(not isinstance(text, str) or achievement_relationship(text, source) != 'equivalent'
                       for text, source in zip(replaced, src))):
            return False
        proposal = candidate_wording(*src)
        if not proposal:
            return False
        from tailoring.project_narrative_b236 import ci_style_variant
        return proposal[0] == out or (proposal[1] == 'ci_testing_validation' and ci_style_variant(proposal[0]) == out)
    if record.get('method') == 'compact_deployment_shared_clause':
        from tailoring.content_refinement_b239 import compact_deployment_wording
        proposal = candidate_wording(*src)
        return bool(proposal and proposal[1] == 'containerized_deployment'
                    and compact_deployment_wording(proposal[0]) == out)
    if record.get('method') == 'compact_shared_clause_fusion':
        return out in {compact_ci_wording(*src), compact_ci_wording(*src, styled=True)}
    if record.get('method') == 'literal_original_selection':
        return out in src and _safe_original_choice(out, next(t for t in src if t != out), {}, {})
    return False


def consolidation_credit(projects):
    """Quality tiebreak, not requirement evidence. Count only retained decisions."""
    count = 0
    for row in projects.get('recommended_projects', []):
        texts = row.get('draft_bullets', [])
        records = row.get(PROOF, [])
        count += len({tuple(r['sources']) for r in records if _proof_valid(r, texts)})
    return count


def reintroduced_sources(projects):
    for row in projects.get('recommended_projects', []):
        texts = row.get('draft_bullets', [])
        for record in row.get(PROOF, []):
            retained = record.get('retained')
            if retained not in texts:
                continue
            if any(preserves_achievement(retained, text)
                   or any(achievement_relationship(text, source) == 'equivalent'
                          for source in record.get('sources', []) if source != retained)
                   for text in texts if text != retained):
                return True
    return False


def _authenticated_source(text, authorized_texts):
    if text in authorized_texts:
        return text
    return next((source for source in sorted(authorized_texts)
                 if achievement_relationship(text, source) == 'equivalent'), None)


def propose_project_consolidations(row, authorized_texts, *, fuse=None, car=None):
    """Construct independent candidate rows. No in-place edits or unverified adoption.

    Protected technical witnesses may be *proposed* for clause-preserving
    fusion only; the metadata union stays protected, and native per-row floors
    must subsequently pass. V3.10 leads and previously fused rows are excluded.
    """
    metas = _metadata(row)
    if metas is None:
        return []
    texts = row['draft_bullets']
    authenticated = [_authenticated_source(text, authorized_texts) for text in texts]
    results = []
    for i, j in combinations(range(len(texts)), 2):
        a, b = texts[i], texts[j]
        first, second = authenticated[i], authenticated[j]
        if not first or not second or not partial_overlap(first, second):
            continue
        if any(metas[k].get('lead_first_policy_version') or metas[k].get('fusion_source_count', 1) not in (None, 1) for k in (i,j)):
            continue
        variants = []
        for keep, drop in ((i,j),(j,i)):
            if a == first and b == second and _safe_original_choice(texts[keep], texts[drop], metas[keep], metas[drop]):
                variants.append(('literal_original_selection', texts[keep], keep, drop))
        proposal = candidate_wording(first, second)
        if proposal:
            variants.append(('shared_clause_fusion', proposal[0], i, j))
        for method, retained, keep, drop in variants:
            out = deepcopy(row)
            if method == 'shared_clause_fusion':
                if car is None:
                    from resume_builder.car_retention import evaluate_car_retention as car
                if fuse is None:
                    from resume_builder.evidence_aware_fitting import fuse_project_bullets as fuse
                audit = car([first, second], retained)
                if not audit.get('preserves_minimum'):
                    continue
                # Existing metadata merger requires adjacency. Move the second
                # source next to the first only on the temporary candidate row;
                # all untouched bullets retain their relative order.
                order = list(range(len(texts)))
                order.remove(j); order.insert(i+1,j)
                out['draft_bullets'] = [texts[k] for k in order]
                out['bullet_evidence_priorities'] = [{**deepcopy(metas[k]), 'bullet_index': n, 'bullet_text': texts[k]} for n,k in enumerate(order)]
                fuse(out, first_index=i, second_index=i+1, merged_bullet=retained)
                expected = [retained if k==i else t for k,t in enumerate(texts) if k!=j]
            else:
                expected = [t for k,t in enumerate(texts) if k!=drop]
                out['draft_bullets'] = expected
                out['bullet_evidence_priorities'] = [{**deepcopy(metas[k]), 'bullet_index': n, 'bullet_text': texts[k]} for n,k in enumerate(k for k in range(len(texts)) if k!=drop)]
                audit = {'preserves_minimum': True, 'basis': 'literal_original_subsumption'}
            if out.get('draft_bullets') != expected or _metadata(out) is None:
                continue
            if method == 'shared_clause_fusion':
                merged_meta = out['bullet_evidence_priorities'][i]
                for field in ('supported_requirement_ids', 'protected_requirement_ids'):
                    if not (set(metas[i].get(field) or []) | set(metas[j].get(field) or [])) <= set(merged_meta.get(field) or []):
                        break
                else:
                    if (any(metas[k].get('protect_during_fitting') or metas[k].get('protected_requirement_ids') or metas[k].get('unique_required_core_count') for k in (i,j))
                            and not merged_meta.get('protect_during_fitting')):
                        continue
                    if int(merged_meta.get('fusion_source_count') or 0) < 2:
                        continue
                    field = None
                if field is not None:
                    continue
            out['compact_bullets'] = []
            out['allocated_bullet_count'] = len(expected)
            out['protected_bullet_indexes'] = [k for k,m in enumerate(out['bullet_evidence_priorities']) if m.get('protect_during_fitting') or m.get('protected_requirement_ids') or m.get('unique_required_core_count')]
            proof = {'version': VERSION, 'method': method, 'sources': [first, second], 'retained': retained,
                     'shared_activity': partial_overlap(first, second), 'car_retention': audit,
                     'requires_native_verification': True}
            if (a, b) != (first, second):
                proof['replaced_wordings'] = [a, b]
            out[PROOF] = [*out.get(PROOF, []), proof]
            payload = {'recommended_projects': [out]}
            if reintroduced_sources(payload):
                from tailoring.phase9f_prefit_dedupe_v39 import dedupe_prepared_projects

                checked = dedupe_prepared_projects(payload)
                out = checked['recommended_projects'][0]
                if not _proof_valid(proof, out['draft_bullets']) or reintroduced_sources(checked):
                    continue
                out['allocated_bullet_count'] = len(out['draft_bullets'])
            results.append((out,proof))
    return results
