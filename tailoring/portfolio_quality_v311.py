"""Opt-in, deterministic portfolio PROJECT selection, using saved evidence only.

Pre-fit portfolio utility is NOT a native Job Match score or a page-fit guarantee.
No AI calls, database IO, fitter calls, document writes, or approval changes.
"""
from __future__ import annotations
from copy import deepcopy
from itertools import combinations
from math import isfinite
from typing import Any

VERSION = 'portfolio-quality-selection-v312b55-explainable-marginal-v2-scope'
QUALIFICATION_VERSION = 'portfolio-quality-selection-v312b55-qualification-explainable-v2-scope'
LEGACY_HARD = frozenset({'required', 'core'})
DIRECT = frozenset({'direct', 'transferable'})
HARD = frozenset({'required', 'core', 'deal_breaker'})
_LANE_RANK = {'deal_breaker': 6, 'required': 5, 'core': 4, 'preferred': 3, 'supporting': 2, 'unknown': 1}
MAX_POOL = 8
MAX_SHOW = 5
SCORING_WEIGHTS = {
    'jd_relevance': 0.35,
    'complementary_evidence': 0.25,
    'technical_depth_evidence_strength': 0.20,
    'recency': 0.15,
    'space_efficiency': 0.05,
}
WEIGHT_CALIBRATION = 'provisional; representative comparisons required before treating as optimal'


def _key(row: dict[str, Any]) -> str:
    pid = str(row.get('project_id') or '').strip().casefold()
    if pid:
        return 'id:' + pid
    title = ' '.join(str(row.get('title') or row.get('display_title') or '').casefold().split())
    return 'title:' + title if title else ''


def _pool(payload: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        raise ValueError('Projects result must be a mapping')
    result = payload.get('adaptive_fit_original_projects')
    if result is None:
        result = payload.get('recommended_projects')
    if not isinstance(result, list) or not (1 <= len(result) <= MAX_POOL):
        raise ValueError('Saved generated project pool is missing or oversized')
    seen = set()
    for p in result:
        if not isinstance(p, dict) or not _key(p) or _key(p) in seen:
            raise ValueError('Project identity is missing or duplicated')
        b = p.get('draft_bullets')
        if not isinstance(b, list) or not b or any(not isinstance(s, str) or not s.strip() for s in b):
            raise ValueError('Project lacks validated saved draft bullets')
        seen.add(_key(p))
    return result


def _evidence(project: dict[str, Any], *, qualification_first=True) -> tuple[dict[str, str], bool]:
    """Count one independently identified requirement at most once; weak is never credit."""
    found: dict[str, str] = {}
    had_unknown = False
    matches = project.get('requirement_matches')
    if not isinstance(matches, list):
        return found, True
    for m in matches:
        if not isinstance(m, dict):
            had_unknown = True
            continue
        label = str(m.get('match_label') or '').strip().casefold()
        if label not in DIRECT:
            continue
        rid = str(m.get('requirement_id') or '').strip()
        if not rid:
            had_unknown = True
            continue
        importance = str(m.get('importance') or m.get('requirement_importance') or '').strip().casefold()
        if (importance not in _LANE_RANK or importance == 'unknown'
                or (not qualification_first and importance == 'deal_breaker')):
            had_unknown = True
            if qualification_first:
                continue
            importance = 'unknown'
        if _LANE_RANK[importance] > _LANE_RANK.get(found.get(rid), 0):
            found[rid] = importance
    return found, had_unknown


def _fit_score(project: dict[str, Any]) -> float:
    try:
        n = float(project.get('project_fit_score') or 0)
        return max(0.0, min(100.0, n)) if isfinite(n) else 0.0
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _importance_weight(value: Any) -> float:
    lane = str(value or 'unknown').strip().casefold()
    return {'deal_breaker': 5.0, 'required': 4.0, 'core': 3.0,
            'preferred': 1.5, 'supporting': 0.75, 'unknown': 0.5}.get(lane, 0.5)


def _numeric(value: Any) -> float | None:
    try:
        result = float(value)
        return result if isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _match_strength(match: dict[str, Any]) -> float:
    label = str(match.get('match_label') or '').strip().casefold()
    if label == 'direct':
        base = 1.0
    elif label == 'transferable':
        base = 0.65
    else:
        return 0.0
    explicit = _numeric(match.get('evidence_strength'))
    if explicit is not None:
        if explicit > 1.0:
            explicit = explicit / 3.0
        base = min(1.0, max(base, explicit))
    return base


def _requirement_catalog(pool, analysis, *, qualification_first=True):
    catalog: dict[str, dict[str, Any]] = {}
    for row in (analysis or {}).get('canonical_requirements') or []:
        if not isinstance(row, dict):
            continue
        rid = str(row.get('requirement_id') or row.get('id') or '').strip()
        if not rid:
            continue
        importance = str(row.get('importance') or row.get('lane') or 'unknown').casefold()
        if not qualification_first and importance == 'deal_breaker':
            importance = 'unknown'
        eligible = not any(row.get(flag) is False for flag in
                           ('score_eligible', 'evidence_eligible', 'tailoring_eligible'))
        explicit = _numeric(row.get('importance_weight') or row.get('coverage_points'))
        catalog[rid] = {
            'requirement_id': rid,
            'text': str(row.get('text') or row.get('atomic_focus') or '').strip(),
            'importance': importance,
            'weight': (min(5.0, max(0.25, explicit)) if explicit is not None else _importance_weight(importance)) if eligible else 0.0,
            'eligible': eligible,
            'source': 'canonical_analysis',
        }
    for project in pool:
        for match in project.get('requirement_matches') or []:
            if not isinstance(match, dict):
                continue
            rid = str(match.get('requirement_id') or '').strip()
            if not rid:
                continue
            importance = str(match.get('importance') or match.get('requirement_importance') or 'unknown').casefold()
            if not qualification_first and importance == 'deal_breaker':
                importance = 'unknown'
            catalog.setdefault(rid, {
                'requirement_id': rid,
                'text': str(match.get('requirement_text') or match.get('text') or '').strip(),
                'importance': importance,
                'weight': _importance_weight(importance),
                'source': 'authenticated_project_link',
            })
    return catalog


def _baseline_requirement_strength(analysis):
    baseline: dict[str, dict[str, Any]] = {}
    for row in (analysis or {}).get('canonical_requirements') or []:
        if not isinstance(row, dict):
            continue
        rid = str(row.get('requirement_id') or row.get('id') or '').strip()
        if not rid:
            continue
        for evidence in row.get('evidence') or []:
            if not isinstance(evidence, dict):
                continue
            section = str(evidence.get('section') or '').casefold()
            if section not in {'experience', 'skills'}:
                continue
            label = str(evidence.get('match_label') or '').casefold()
            if label == 'direct':
                strength = 1.0
            elif label == 'transferable':
                strength = 0.65
            else:
                similarity = _numeric(evidence.get('evidence_similarity'))
                strength = min(1.0, max(0.35, similarity)) if similarity is not None else 0.5
            current = baseline.get(rid)
            if current is None or strength > current['strength']:
                baseline[rid] = {
                    'strength': strength,
                    'section': section,
                    'source': str(evidence.get('source') or evidence.get('evidence_id') or 'saved_analysis'),
                }
    return baseline


def _project_requirement_evidence(project, *, qualification_first=True):
    found: dict[str, dict[str, Any]] = {}
    for match in project.get('requirement_matches') or []:
        if not isinstance(match, dict):
            continue
        rid = str(match.get('requirement_id') or '').strip()
        strength = _match_strength(match)
        if not rid or strength <= 0:
            continue
        importance = str(match.get('importance') or match.get('requirement_importance') or 'unknown').casefold()
        if not qualification_first and importance == 'deal_breaker':
            continue
        row = {
            'requirement_id': rid,
            'importance': importance,
            'strength': strength,
            'match_label': str(match.get('match_label') or '').casefold(),
            'source': str(match.get('evidence_id') or match.get('source_evidence_id') or project.get('project_id') or project.get('title') or ''),
        }
        if rid not in found or strength > found[rid]['strength']:
            found[rid] = row
    return found


def _project_fit_value(project):
    for key in ('project_fit_score', 'project_relevance'):
        if key in project:
            value = _numeric(project.get(key))
            if value is not None:
                return min(100.0, max(0.0, value)), key
    return None, None


def _relevance_scope_mismatches(pool, analysis):
    """A recorded full ranking scope must agree with current tailoring eligibility."""
    from tailoring.stable_tailoring_ranking import _requirement_index

    if not (analysis or {}).get('canonical_requirements'):
        return []
    current = set(_requirement_index(analysis))
    mismatches = []
    for row in pool:
        metadata = row.get('project_relevance') or {}
        relationships = metadata.get('requirement_relationships') if isinstance(metadata, dict) else None
        if not isinstance(relationships, list) or not relationships:
            continue
        if any(not isinstance(relation, dict) or not isinstance(relation.get('requirement_id'), str)
               or not relation['requirement_id'] for relation in relationships):
            continue
        recorded = {relation['requirement_id'] for relation in relationships}
        if recorded != current:
            mismatches.append({'project_id': _key(row), 'recorded_requirement_count': len(recorded),
                               'current_requirement_count': len(current),
                               'added_requirement_ids': sorted(current - recorded),
                               'removed_requirement_ids': sorted(recorded - current)})
    return mismatches


def _period_month(project):
    from resume_builder.source_template_fidelity_b246 import parse_period, date_fact
    match = parse_period(project.get('period') or project.get('date') or project.get('date_range'))
    if not match:
        return None
    try:
        month, year = date_fact(match['b'])
        return year * 12 + (month or 12) if year else None
    except (KeyError, TypeError, ValueError):
        return None


def _registered_header_technologies(project):
    from taxonomy_discovery.technology_registry import get_default_registry, normalise
    terms = list(project.get('resume_header_tools') or [])
    if not terms:
        for context in project.get('resume_header_context') or []:
            if isinstance(context, str):
                terms.extend(part.strip() for part in context.split(',') if part.strip())
    result = set()
    for raw in terms:
        if not isinstance(raw, str) or not raw.strip():
            continue
        normal = normalise(raw)
        for entry in get_default_registry().entries:
            aliases = {normalise(value) for value in (entry.get('label'), *(entry.get('aliases') or []))
                       if isinstance(value, str)}
            if normal and normal in aliases:
                result.add(str(entry.get('label') or raw).strip())
                break
    return result


def _native_space_score(native_fit):
    from tailoring.unified_content_quality_b243 import layout_utilization
    layout = layout_utilization(native_fit)
    if layout.get('status') != 'measured_native_geometry':
        return None, layout
    if layout.get('page_count') != 1:
        return 0.0, layout
    horizontal = min(1.0, max(0.0, float(layout.get('mean_horizontal_line_utilization') or 0)))
    extent = max(0.0, float(layout.get('text_extent_pt') or 0))
    remainder = max(0.0, float(layout.get('remaining_bottom_body_pt') or 0))
    vertical = extent / (extent + remainder) if extent + remainder else 0.0
    return round(100 * (0.55 * horizontal + 0.45 * vertical), 3), layout


def _score_portfolio(pool, indices, *, qualification_first=True, resume_profile=None,
                     skills=None, analysis=None, native_fit=None):
    selected = [pool[i] for i in indices]
    catalog = _requirement_catalog(pool, analysis or {}, qualification_first=qualification_first)
    baseline = _baseline_requirement_strength(analysis or {})
    evidence_by_project = [_project_requirement_evidence(row, qualification_first=qualification_first)
                           for row in selected]
    selected_by_requirement: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    for project_index, evidence in enumerate(evidence_by_project):
        for rid, detail in evidence.items():
            selected_by_requirement.setdefault(rid, []).append((project_index, detail))
            catalog.setdefault(rid, {
                'requirement_id': rid, 'text': '', 'importance': detail['importance'],
                'weight': _importance_weight(detail['importance']), 'source': 'authenticated_project_link',
            })

    total_requirement_weight = sum(max(0.25, float(row['weight'])) for row in catalog.values()
                                   if row.get('eligible') is not False)
    marginal_points = 0.0
    corroboration_points = 0.0
    requirement_rows = []
    for rid, requirement in catalog.items():
        matches = selected_by_requirement.get(rid, [])
        selected_strength = max((detail['strength'] for _, detail in matches), default=0.0)
        base_strength = float((baseline.get(rid) or {}).get('strength') or 0.0)
        marginal_strength = max(0.0, selected_strength - base_strength)
        importance_weight = (max(0.25, float(requirement['weight']))
                             if requirement.get('eligible') is not False else 0.0)
        marginal_points += marginal_strength * importance_weight
        distinct_projects = {index for index, detail in matches if detail['strength'] > 0}
        # Independent authenticated project links add a small bounded corroboration
        # bonus for important requirements without giving full duplicate coverage.
        corroboration_strength = min(0.20, max(0, len(distinct_projects) - 1) * 0.08)
        if selected_strength > base_strength:
            corroboration_points += corroboration_strength * importance_weight
        requirement_rows.append({
            **requirement,
            'baseline_strength': round(base_strength, 3),
            'selected_strength': round(selected_strength, 3),
            'marginal_strength': round(marginal_strength, 3),
            'corroborating_project_count': len(distinct_projects),
            'marginal_points': round(marginal_strength * importance_weight, 3),
            'project_indices': [index for index, _ in matches],
        })
    complementary = (100.0 * min(1.0, (marginal_points + corroboration_points) / total_requirement_weight)
                     if total_requirement_weight else 0.0 if requirement_rows else None)

    fit_rows = [_project_fit_value(row) for row in selected]
    fit_rows = [(score, field) for score, field in fit_rows if score is not None]
    saved_mean_relevance = (sum(score for score, _ in fit_rows) / len(fit_rows)) if fit_rows else None
    relevance_scope_mismatches = _relevance_scope_mismatches(pool, analysis)
    # Withhold the factor for every competing slate when the saved ranking
    # scope is stale. Comparing a partial refresh would bias slate selection.
    relevance = None if relevance_scope_mismatches else saved_mean_relevance

    from tailoring.unified_content_quality_b243 import audit as content_audit
    candidate_projects = {'recommended_projects': [deepcopy(row) for row in selected]}
    content = content_audit(candidate_projects, skills or {}, analysis or {}, resume_profile=resume_profile)
    contribution = content['project_contribution']
    contribution_by_title = {str(entry.get('project') or ''): entry
                             for entry in contribution.get('projects') or []}
    header_only_technologies = {}
    for project in selected:
        title = str(project.get('display_title') or project.get('title') or '')
        bullet_technologies = set((contribution_by_title.get(title) or {}).get('registered_concrete_technologies') or [])
        header_technologies = _registered_header_technologies(project)
        if header_technologies - bullet_technologies:
            header_only_technologies[title] = sorted(header_technologies - bullet_technologies)
    header_technology_bonus = min(15.0, 4.0 * sum(min(3, len(values)) for values in header_only_technologies.values()))
    depth_score = min(100.0, float(contribution.get('technical_depth') or 0.0) * 2.5
                      + header_technology_bonus)
    strengths = [detail['strength'] for evidence in evidence_by_project for detail in evidence.values()]
    evidence_strength_score = 100.0 * sum(strengths) / len(strengths) if strengths else None
    if evidence_strength_score is None:
        technical = depth_score
        technical_source = 'shared B2.43 text depth plus registered technologies from authenticated project headers; requirement evidence links unavailable'
    else:
        technical = 0.55 * evidence_strength_score + 0.45 * depth_score
        technical_source = 'authenticated requirement-link strength plus shared B2.43 depth and registered project-header technologies'

    dates = [_period_month(row) for row in pool]
    newest = max((value for value in dates if value is not None), default=None)
    recency_values = []
    for row in selected:
        month = _period_month(row)
        if newest is not None and month is not None:
            years_behind = max(0.0, (newest - month) / 12.0)
            recency_values.append(max(15.0, 100.0 - 8.0 * years_behind))
    recency = sum(recency_values) / len(recency_values) if recency_values else None

    native_space, native_layout = _native_space_score(native_fit) if native_fit else (None, None)
    word_cost = sum(len(' '.join(str(b).split()).split()) for row in selected
                    for b in (row.get('draft_bullets') or []) if isinstance(b, str))
    word_cost += 18 * len(selected)  # estimated project heading/header cost, not native geometry
    unique_activity = int(contribution.get('marginal_activity_facets') or 0)
    marginal_requirement_count = sum(row['marginal_strength'] > 0 for row in requirement_rows)
    efficiency_rate = (unique_activity + 2 * marginal_requirement_count + 0.5 * len(selected)) / max(1, word_cost)
    estimated_space = min(100.0, 1000.0 * efficiency_rate)
    space = native_space if native_space is not None else estimated_space
    space_source = 'measured_native_geometry' if native_space is not None else 'pre-fit text and contribution estimate'
    if native_layout:
        native_extent = max(0.0, float(native_layout.get('text_extent_pt') or 0))
        native_remainder = max(0.0, float(native_layout.get('remaining_bottom_body_pt') or 0))
        native_vertical = 100.0 * native_extent / (native_extent + native_remainder) if native_extent + native_remainder else 0.0
        space_components = {
            'horizontal_line_utilization_score': round(100.0 * float(native_layout.get('mean_horizontal_line_utilization') or 0), 3),
            'vertical_body_fill_score': round(native_vertical, 3),
            'formula': '0.55 * horizontal line utilization + 0.45 * vertical body fill; multi-page candidates score 0',
        }
    else:
        space_components = {
            'unique_activity_facets': unique_activity,
            'marginal_requirement_count': marginal_requirement_count,
            'estimated_word_cost': word_cost,
            'formula': '1000 * (unique facets + 2 * marginal requirements + 0.5 * project count) / estimated words, capped at 100',
        }

    factor_values = {
        'jd_relevance': relevance,
        'complementary_evidence': complementary,
        'technical_depth_evidence_strength': technical,
        'recency': recency,
        'space_efficiency': space,
    }
    applied_weight_total = sum(SCORING_WEIGHTS[key] for key, value in factor_values.items() if value is not None)
    contributions = {
        key: round(float(value) * SCORING_WEIGHTS[key], 3)
        for key, value in factor_values.items() if value is not None
    }
    composite = sum(contributions.values()) if contributions else 0.0

    project_breakdown = []
    for project_index, project in enumerate(selected):
        own_evidence = evidence_by_project[project_index]
        reasons = []
        project_marginal = []
        for rid, detail in own_evidence.items():
            peers = [other[rid]['strength'] for idx, other in enumerate(evidence_by_project) if idx != project_index and rid in other]
            rest_strength = max([float((baseline.get(rid) or {}).get('strength') or 0.0), *peers], default=0.0)
            requirement = catalog.get(rid, {})
            text = str(requirement.get('text') or rid)
            if requirement.get('eligible') is False:
                reasons.append(f"no project-selection credit: canonical requirement is ineligible under frozen policy: {text}")
                project_marginal.append({'requirement_id': rid, 'text': text,
                                         'marginal_strength': 0.0,
                                         'reason': 'canonical requirement is ineligible'})
                continue
            marginal_strength = max(0.0, detail['strength'] - rest_strength)
            if marginal_strength > 0:
                base_section = str((baseline.get(rid) or {}).get('section') or '')
                if rest_strength > 0 and base_section == 'experience':
                    reason = 'provides stronger evidence than retained professional experience'
                elif rest_strength > 0:
                    reason = 'strengthens existing retained Experience/Skills/project evidence'
                else:
                    reason = 'adds authenticated requirement coverage'
                reasons.append(f"{reason}: {requirement.get('importance', detail['importance'])} — {text}")
                project_marginal.append({'requirement_id': rid, 'text': text,
                                         'importance': requirement.get('importance', detail['importance']),
                                         'marginal_strength': round(marginal_strength, 3),
                                         'reason': reason})
            else:
                reasons.append(f"repeated requirement evidence with reduced marginal value: {text}")
                project_marginal.append({'requirement_id': rid, 'text': text,
                                         'marginal_strength': 0.0,
                                         'reason': 'existing Experience/Skills/project evidence is equal or stronger'})
            if peers and detail['strength'] > 0:
                reasons.append(f"independently corroborates this qualification with {len(peers)} other selected project evidence link(s); corroboration receives bounded credit")
        row_fit, fit_field = _project_fit_value(project)
        if row_fit is not None:
            reasons.append(f"saved {fit_field} is {row_fit:.1f}/100")
            pool_fit = [_project_fit_value(row)[0] for row in pool]
            pool_fit = [value for value in pool_fit if value is not None]
            if pool_fit:
                mean_fit = sum(pool_fit) / len(pool_fit)
                comparison = 'higher' if row_fit > mean_fit else 'lower' if row_fit < mean_fit else 'at'
                reasons.append(f"saved JD relevance is {comparison} the candidate-pool mean ({mean_fit:.1f}/100)")
        month = _period_month(project)
        if newest is not None and month is not None:
            years_behind = max(0.0, (newest - month) / 12.0)
            if years_behind <= 1.0:
                reasons.append('recent authenticated project dates increase the bounded recency factor')
            elif years_behind >= 5.0:
                reasons.append(f"older by about {years_behind:.1f} years; retained for its marginal evidence and depth")
        contribution_row = next((entry for entry in contribution.get('projects', [])
            if entry.get('project') == str(project.get('display_title') or project.get('title') or '')), {})
        unique_facets = contribution_row.get('unique_activity_facets') or []
        concrete = sorted(set(contribution_row.get('registered_concrete_technologies') or [])
                          | _registered_header_technologies(project))
        header_only = header_only_technologies.get(str(project.get('display_title') or project.get('title') or ''), [])
        if unique_facets:
            reasons.append('distinct technical/application contribution: ' + ', '.join(unique_facets[:5]))
        if concrete:
            reasons.append('authenticated concrete technologies add technical depth: ' + ', '.join(concrete[:5]))
        if header_only:
            reasons.append('registered technologies authenticated in the project header: ' + ', '.join(header_only[:5]))
        reasons.append('native scores are not changed by this project selection utility')
        project_breakdown.append({
            'project_id': _key(project),
            'title': str(project.get('display_title') or project.get('title') or ''),
            'date': str(project.get('period') or project.get('date') or project.get('date_range') or ''),
            'saved_jd_relevance': row_fit,
            'jd_relevance_source': fit_field,
            'marginal_requirements': project_marginal,
            'unique_activity_facets': unique_facets,
            'registered_technologies': concrete,
            'header_supported_technologies': header_only,
            'estimated_word_cost': len(' '.join(' '.join(project.get('draft_bullets') or []).split()).split()) + 18,
            'estimated_marginal_value_per_word': round((len(unique_facets) + 2 * sum(
                item.get('marginal_strength', 0) > 0 for item in project_marginal)) /
                max(1, len(' '.join(' '.join(project.get('draft_bullets') or []).split()).split()) + 18), 5),
            'reasons': reasons,
        })

    if len(project_breakdown) > 1 and native_space is None:
        ordered_efficiency = sorted(row['estimated_marginal_value_per_word'] for row in project_breakdown)
        middle = len(ordered_efficiency) // 2
        median_efficiency = (ordered_efficiency[middle] if len(ordered_efficiency) % 2
                             else (ordered_efficiency[middle - 1] + ordered_efficiency[middle]) / 2)
        for row in project_breakdown:
            relation = 'higher' if row['estimated_marginal_value_per_word'] > median_efficiency else 'lower'
            row['reasons'].append(f"estimated space efficiency is {relation} the selected-slate median; native geometry is not available for individual alternatives")

    reasons = []
    if relevance_scope_mismatches:
        reasons.append('JD relevance factor unavailable: saved ranking requirement scope differs from current eligibility')
    elif relevance is None:
        reasons.append('JD relevance factor unavailable: saved project_fit_score/project_relevance is absent')
    else:
        reasons.append(f"saved project relevance averages {relevance:.1f}/100")
    if not any(evidence_by_project):
        reasons.append('no authenticated project-to-requirement links; requirement coverage receives no credit')
    else:
        reasons.append(f"marginal requirement coverage score is {complementary:.1f}/100 after retained Experience/Skills and portfolio evidence")
    reasons.append(f"technical depth/evidence factor uses {technical_source}")
    if applied_weight_total < 1.0:
        reasons.append(f"only {applied_weight_total:.0%} of provisional factor weight has evidence; unavailable factors receive no score and remaining weights are not redistributed")
    if recency is None:
        reasons.append('recency factor unavailable because authenticated project dates are missing')
    else:
        reasons.append(f"bounded recency factor is {recency:.1f}/100 relative to the saved candidate pool")
    if native_space is not None:
        reasons.append(f"measured native space efficiency is {native_space:.1f}/100 across {native_layout.get('page_count')} rendered page(s)")
    else:
        reasons.append(f"space factor uses {space_source}")

    return {
        'version': VERSION,
        'weights': dict(SCORING_WEIGHTS),
        'weight_calibration': WEIGHT_CALIBRATION,
        'factor_scores': {key: (round(float(value), 3) if value is not None else None)
                          for key, value in factor_values.items()},
        'weighted_contributions': contributions,
        'saved_mean_jd_relevance': (round(saved_mean_relevance, 3) if saved_mean_relevance is not None else None),
        'relevance_scope_mismatches': relevance_scope_mismatches,
        'applied_weight_total': round(applied_weight_total, 3),
        'available_weight_not_redistributed': True,
        'weighted_score': round(composite, 3),
        'available_factors': [key for key, value in factor_values.items() if value is not None],
        'unavailable_factors': [key for key, value in factor_values.items() if value is None],
        'requirement_breakdown': requirement_rows,
        'project_breakdown': project_breakdown,
        'reasons': reasons,
        'space_efficiency': {
            'score': round(float(space), 3), 'source': space_source,
            'estimated_word_cost': word_cost, 'efficiency_rate': round(efficiency_rate, 5),
            'components': space_components, 'native_layout': native_layout,
        },
        'shared_whole_resume_contribution': contribution,
        'native_job_match_changed': False,
        'native_core_or_evidence_score_changed': False,
    }


def _candidate(pool: list[dict[str, Any]], indices: tuple[int, ...], required_set: set[str],
               *, qualification_first=True, resume_profile=None, skills=None, analysis=None) -> dict[str, Any]:
    covered: dict[str, str] = {}
    missing_metadata = False
    for i in indices:
        evidence, unknown = _evidence(pool[i], qualification_first=qualification_first)
        missing_metadata |= unknown
        for rid, importance in evidence.items():
            if _LANE_RANK[importance] > _LANE_RANK.get(covered.get(rid), 0):
                covered[rid] = importance
    hard_lanes = HARD if qualification_first else LEGACY_HARD
    protected = {rid for rid, importance in covered.items() if importance in hard_lanes}
    hard_loss = sorted(required_set - protected)
    weights = {'deal_breaker':40.0,'required':40.0,'core':40.0,'preferred':10.0,'supporting':3.0,'unknown':1.0}
    coverage = sum(weights[kind] for kind in covered.values())
    depth = sum(2.0 * min(3, len(pool[i]['draft_bullets'])) for i in indices)
    from tailoring.unified_content_quality_b243 import audit as content_audit
    candidate_projects = {'recommended_projects': [deepcopy(pool[i]) for i in indices]}
    content = content_audit(candidate_projects, skills or {}, analysis or {}, resume_profile=resume_profile)
    scoring = _score_portfolio(pool, indices, qualification_first=qualification_first,
                               resume_profile=resume_profile,
                               skills=skills, analysis=analysis)
    marginal = scoring['shared_whole_resume_contribution']
    utility = float(scoring['weighted_score'])
    sparse = [i for i in indices if len(pool[i]['draft_bullets']) == 1]
    return dict(
        indices=list(indices), selected_keys=[_key(pool[i]) for i in indices],
        selected_count=len(indices), verified_requirement_count=len(covered),
        hard_required_core_covered=len(protected), hard_required_core_lost=len(hard_loss),
        coverage_units=round(coverage,3), depth_units=round(depth,3),
        proxy_utility=round(utility,4), one_bullet_projects=len(sparse),
        whole_resume_marginal_quality=content['quality'], project_contribution=marginal,
        score_breakdown=scoring,
        selection_reasons=scoring['reasons'],
        score_kind='provisional_weighted_portfolio_proxy_not_native_job_match',
        uncertain_evidence=missing_metadata,
    )


def explain_candidate_portfolio(projects: dict[str, Any], *, resume_profile=None, skills=None,
                                analysis=None, native_fit=None) -> dict[str, Any]:
    """Return the authoritative project's factor breakdown for diagnostics/UI.

    A native fit, when supplied, replaces estimated space efficiency with the
    fitter's measured geometry. The function never changes score or approval.
    """
    if not isinstance(projects, dict):
        raise ValueError('Projects result must be a mapping')
    source_pool = projects.get('adaptive_fit_original_projects') or projects.get('recommended_projects')
    pool = _pool({'recommended_projects': source_pool})
    selected = projects.get('recommended_projects') or pool
    selected_keys = {_key(row) for row in selected if isinstance(row, dict)}
    if (not selected_keys or len(selected_keys) != len(selected)
            or not selected_keys.issubset({_key(row) for row in pool})):
        raise ValueError('Selected portfolio is not a subset of the saved generated project pool')
    indices = tuple(index for index, row in enumerate(pool) if _key(row) in selected_keys)
    selected_by_key = {_key(row): row for row in selected if isinstance(row, dict)}
    evaluation_pool = [deepcopy(selected_by_key.get(_key(row), row)) for row in pool]
    result = _score_portfolio(evaluation_pool, indices, resume_profile=resume_profile,
                              skills=skills, analysis=analysis, native_fit=native_fit)
    result['selected_project_ids'] = [_key(evaluation_pool[index]) for index in indices]
    result['status'] = ('native_geometry_measured' if result['space_efficiency']['source'] == 'measured_native_geometry'
                        else 'pre_fit_estimate')
    return result


def optimize_portfolio_projects(projects: dict[str, Any], *, minimum: int=2,
                                maximum: int=5, resume_profile=None, skills=None,
                                analysis=None) -> dict[str, Any]:
    """Explore bounded temporary combinations and return ONE selected fitted input.

    Existing normal fit lifecycle persists at most its single chosen generation.
    Never delete or rewrite the input; current V3.9/3.10 fitter owns bullet changes.
    """
    if type(minimum) is not int or type(maximum) is not int or minimum != 2 or maximum != 5:
        raise ValueError('V3.11 supports default minimum=2 and maximum=5 only')
    pool = _pool(projects)
    scope_values = [p.get('qualification_first_scope_sha256') or projects.get('qualification_first_scope_sha256') for p in pool]
    bound_scopes = {scope for scope in scope_values if scope}
    qualification_first = bool(bound_scopes)
    if qualification_first and (len(bound_scopes) != 1 or any(not scope for scope in scope_values)):
        raise ValueError('Cannot compare portfolios from different qualification scopes')
    version = QUALIFICATION_VERSION if qualification_first else VERSION
    all_evidence = [_evidence(p, qualification_first=qualification_first) for p in pool]
    hard_lanes = HARD if qualification_first else LEGACY_HARD
    hard = {rid for evidence, _ in all_evidence for rid, kind in evidence.items() if kind in hard_lanes}
    if not any(evidence for evidence,_ in all_evidence):
        raise ValueError('Portfolio quality held: no independently linked direct/transferable JD evidence')
    start = min(minimum, len(pool))
    end = min(maximum, len(pool))
    candidates = [_candidate(pool, indices, hard, qualification_first=qualification_first,
                             resume_profile=resume_profile, skills=skills, analysis=analysis)
                  for count in range(start, end+1)
                  for indices in combinations(range(len(pool)), count)]
    allowed = [c for c in candidates if c['hard_required_core_lost'] == 0]
    if not allowed:
        raise ValueError('Portfolio quality held: no 2–5 project slate preserves all recorded Required/Core project coverage')
    # Stable order and smaller slates win exact ties, but no unverified JD match gets credit.
    winner = max(allowed, key=lambda c: (c['proxy_utility'], tuple(c['whole_resume_marginal_quality']),
                                         -c['selected_count'], -c['one_bullet_projects'],
                                         tuple(-i for i in c['indices'])))
    chosen = set(winner['indices'])
    out = deepcopy(projects)
    out['adaptive_fit_original_projects'] = deepcopy(pool)
    out['recommended_projects'] = [deepcopy(p) for i,p in enumerate(pool) if i in chosen]
    excluded = [i for i in range(len(pool)) if i not in chosen]
    uncertainty = sum(1 for _, flag in all_evidence if flag)
    out['portfolio_quality_selection'] = {
        'version': version, 'mode': 'portfolio_quality', 'status': 'proxy_selected_not_native_verified',
        'input_project_count': len(pool), 'candidate_count': len(candidates),
        'hard_floor_candidate_count': len(allowed),
        'selected_project_ids': winner['selected_keys'],
        'excluded_project_ids': [_key(pool[i]) for i in excluded],
        'selected_count': winner['selected_count'],
        'minimum_rule': ('one_project_exception_only_saved_project' if len(pool)==1 else 'at_least_two'),
        'target_supporting_bullet_depth': 2,
        'one_bullet_selected': winner['one_bullet_projects'],
        'jd_linked_evidence_unknown_projects': uncertainty,
        'score_kind': 'selection_proxy_not_native_job_match',
        'provisional_utility': winner['proxy_utility'],
        'score_weights': dict(SCORING_WEIGHTS),
        'weight_calibration': WEIGHT_CALIBRATION,
        'selection_score_breakdown': deepcopy(winner['score_breakdown']),
        'selection_reasons': list(winner['selection_reasons']),
        'baseline': _candidate(pool, tuple(range(len(pool))), hard, qualification_first=qualification_first,
                               resume_profile=resume_profile, skills=skills, analysis=analysis),
        'winner': deepcopy(winner),
        'top_candidates': [deepcopy(c) for c in sorted(
            candidates, key=lambda c: (-int(c['hard_required_core_lost']==0),
                                       -c['proxy_utility'], tuple(-x for x in c['whole_resume_marginal_quality']),
                                       c['selected_count'], tuple(c['indices'])))[:6]],
        'note': ('The 35/25/20/15/5 factors are provisional project-selection estimates, '
                 'not calibrated optimal weights or native Job Match. '
                 'Candidate comparisons use saved evidence and pre-fit space estimates only. '
                 'No independent DOCX fit/native Job Match is performed for each candidate. '
                 'The selected slate must pass normal one-page fitting, actual DOCX readback, '
                 'native Phase 8 and Required/Core verification before approval.'),
        'no_new_content_or_job_match_credit': True,
        'whole_resume_quality_policy': 'shared_b243_project_marginal_contribution',
        'requirement_marginal_policy': 'canonical_requirement_importance_against_retained_experience_skills_and_selected_projects',
        'space_factor_policy': 'pre_fit_estimate_until_actual_native_geometry_is_available',
        'contribution_is_not_native_job_match': True,
        'no_candidate_generations_persisted': True,
    }
    out['adaptive_fit_selection'] = {
        'policy_version': version, 'mode': 'portfolio_quality',
        'selected_project_ids': winner['selected_keys'],
        'excluded_project_ids': [_key(pool[i]) for i in excluded],
        'original_generated_count':len(pool), 'selected_count':len(chosen),
        'source':'saved_generated_project_bullets_only',
        'no_new_content_or_job_match_credit': True,
    }
    return out
