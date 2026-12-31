"""Deterministic bounded combination search over the complete eligible pool."""
from __future__ import annotations

from tailoring.b35_evidence_profile_reuse import evidence_profile_scope
from tailoring.technology_display import registry_preparation_scope

from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations, product
import json
from time import perf_counter

from tailoring.joint_gap_campaign_b228d5 import HARD, _geometry, _key, _meta, _remap, _skill_lines
from tailoring.phase9f_bullet_redundancy import same_achievement, partial_overlap, restoration_coverage
from tailoring.project_title_resolution_v1 import full_title, title_key

VERSION = "b228h-complete-pool-search-v35-cost-aware-reinvestment"
# Limits only the number of moves combined per frontier. All individual moves
# can compete for a native render, including those outside the combination beam.
BEAM_WIDTH = 16
_HEADER_FIELDS = ("title", "display_title", "subtitle", "period", "date", "canonical_tools",
                  "resume_header_tools", "resume_header_context")


def signature(projects, skills, header):
    slate = [[*[row.get(key) for key in _HEADER_FIELDS], row["draft_bullets"]]
             for row in projects.get("recommended_projects", [])]
    return sha256(json.dumps([VERSION, slate, _skill_lines(skills), header],
                             ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _hits_key(hits):
    unique = {}
    for hit in hits:
        rid = hit["requirement_id"]
        value = (bool(hit["restores_base"]), hit["reason"] != "retrieval_signal", hit["importance"] in HARD)
        unique[rid] = max(value, unique.get(rid, (False, False, False)))
    return (
        -sum(restore and hard for restore, _, hard in unique.values()),
        -sum(restore for restore, _, _ in unique.values()),
        -sum((3 if exact else 1) * (3 if hard else 1) for _, exact, hard in unique.values()),
    )


def reconsideration_probes(pending, fit, source_projects, analysis, settings, probes, limit):
    """Reserve bounded native competition for excluded, admitted projects.

    Measure incumbent capacity and reuse the complete pool's authenticated
    additive proposals. Never substitute a project, drop a witness, or grant
    native acceptance here. One probe per excluded project across the campaign.
    """
    if (settings.get("adaptive_projects_mode") != "portfolio_quality"
            or settings.get("lock_projects") or settings.get("lock_skills")
            or settings.get("adaptive_skills_mode") == "manual"
            or settings.get("page_density_mode") not in {"balanced", "maximize"}
            or limit <= 0 or fit.get("page_count") != 1):
        return []
    free = _geometry(fit)
    if free is None or free < 36:  # Room for two heading lines and one achievement.
        return []
    retained = {title_key(full_title(row)) for row in fit["tailored_projects_used"].get("recommended_projects", [])}
    titles = {title_key(full_title(row)) for row in source_projects.get("adaptive_fit_original_projects", [])} - retained
    attempted = {title_key(p.get("project_added")) for p in probes if p.get("portfolio_reconsideration")}
    from tailoring.unified_content_quality_b243 import quality, regression
    profile = (settings.get("joint_source_pool") or {}).get("base_profile") or {}
    incumbent = quality(fit["tailored_projects_used"], fit["tailored_skills_used"], analysis, resume_profile=profile)
    best = {}
    for candidate in pending:
        title = title_key(candidate.get("project_added"))
        if (candidate["strategy"] != "add_project" or title not in titles - attempted
                or candidate["layout_line_estimate_delta"] * 12 > free):
            continue
        value = quality(candidate["projects"], candidate["skills"], analysis, resume_profile=profile)
        if regression(incumbent, value):
            continue
        priority = (value, tuple(-x for x in _hits_key(candidate["gap_hits"])),
                    -candidate["layout_line_estimate_delta"], candidate["signature"])
        if title not in best or priority > best[title][0]:
            best[title] = (priority, candidate)
    selected = sorted(best.values(), key=lambda pair: pair[0], reverse=True)[:min(2, limit)]
    return [{**candidate, "portfolio_reconsideration": True} for _, candidate in selected]


def _skill_variant(skills, item=None, removed=None, compact=False):
    out = {**skills}
    lines = [{"category": cat, "items": [text for text in values if _key(text) != removed]}
             for cat, values in _skill_lines(skills)]
    if item:
        category = item["category"]
        line = next((row for row in lines if row["category"] == category), None)
        if line is None:
            lines.append({"category": category, "items": [item["text"]]})
        else:
            line["items"].append(item["text"])
    lines = [line for line in lines if line["items"]]
    from tailoring.technology_display import skill_lines

    out["skill_lines"] = skill_lines(lines)
    if item:
        # Keep existing ranked records for prior visible claims, while attaching
        # the fresh source ranking for a newly displayed skill.
        prior = [row for row in skills.get("deterministic_skill_ranking", [])
                 if _key(row.get("skill")) != item["key"]]
        out["deterministic_skill_ranking"] = [*prior, item["ranking"]]
    return out


def _project_variant(projects, rows, position, metadata, texts, records):
    changed = _remap(rows[position], texts, metadata)
    changed["evidence_records"] = [
        *rows[position].get("evidence_records", []),
        *({"text": item["text"], "source": "resume" if "base" in item["sources"] else "evidence_library",
           "kind": "bullet"} for item in records),
    ]
    return {**projects, "recommended_projects": [*rows[:position], changed, *rows[position + 1:]]}


def _geometry_cost(projects, skills, header):
    # Conservative line estimate for ordering only. Native PDF geometry owns fit.
    bullet_lines = sum((len(text) + 105) // 106 for project in projects["recommended_projects"]
                       for text in project["draft_bullets"])
    skill_lines = sum((len(cat) + 2 + len(", ".join(values)) + 105) // 106
                      for cat, values in _skill_lines(skills))
    headings = len(projects["recommended_projects"]) * (2 if header == "stacked" else 1)
    return bullet_lines + skill_lines + headings


def _restore_density(fit, admission, ranking, normal, settings, trial):
    """Offer additive moves using existing source admission and measured packing."""
    from resume_builder.adaptive_skill_restoration import worthwhile_skill, normalized_skill_addition
    from resume_builder.horizontal_skill_packing_b231a import propose_horizontal_packs, supported_horizontal_keys
    from resume_builder.pdf_layout_geometry import (estimate_skill_line_cost, measured_project_line_pitch,
                                                     estimate_project_line_recovery)
    from tailoring.adaptive_skill_selection_v2 import _key as adaptive_key
    from tailoring.canonical_achievement_b235 import introduced_conflicts
    from tailoring.optimizer_consolidation_b234 import reintroduced_sources
    from tailoring.space_aware_marginal_b239g1 import activity, protected_proof_texts, scope

    projects, skills = fit["tailored_projects_used"], fit["tailored_skills_used"]
    rows = projects["recommended_projects"]
    layout = fit.get("layout_geometry") or {}
    free = _geometry(fit)
    pitch = measured_project_line_pitch(layout)

    def costed(move, lines):
        lines = max(0, lines)
        cost = 0.0 if lines == 0 else round(lines * pitch, 2) if pitch is not None else None
        move['density_cost_hint'] = {'estimated_lines': lines, 'measured_line_pitch_pt': pitch,
                                     'estimated_cost_pt': cost, 'available_pt': free,
                                     'affordability': ('unavailable' if cost is None or free is None
                                                       else 'within_measured_slack' if cost <= free
                                                       else 'exceeds_measured_slack')}
        return move

    def cost_order(move):
        return ({'within_measured_slack': 0, 'unavailable': 1, 'exceeds_measured_slack': 2}
                [move['density_cost_hint']['affordability']],
                *_hits_key(move['gap_hits']), move['density_cost_hint']['estimated_lines'])

    selection = skills.get("adaptive_fit_selection") or {}
    saved_eligible = set(selection.get("restoration_eligible_skill_keys") or [])
    unrestricted = settings.get("adaptive_skills_mode") == "full_pool_optimized"
    skill_items = [item for item in admission["skills"] if item["admission"] == "eligible"
                   and (unrestricted or adaptive_key(ranking[item["key"]].get("skill_key")
                                                   or item["text"]) in saved_eligible)]
    relevant = {item["key"] for item in skill_items if worthwhile_skill(ranking[item["key"]])}
    supported = supported_horizontal_keys(
        [ranking[item["key"]] for item in skill_items], {item["key"] for item in skill_items}, relevant, _key,
    )
    options, items, ordinary_skills = [], [], []
    for item in skill_items:
        if item["key"] not in relevant | supported:
            continue
        item = {**item, "ranking": ranking[item["key"]]}
        variant, addition = normalized_skill_addition(skills, _skill_variant(skills, item))
        if addition is None:
            continue
        category, label = addition
        line_cost = estimate_skill_line_cost(layout, category, label)
        priority = (int(item["selection_relevance_band"] or 0) * 1000
                    + int(item["ranking"].get("evidence_strength") or 0) * 100
                    + int(item["priority"] or 0))
        if line_cost != 0:
            # Only useful, admitted evidence may compete for a measured new
            # line. Support-only additions remain horizontal-only.
            if line_cost == 1 and pitch is not None and free is not None and item['key'] in relevant:
                ordinary_skills.append(costed(trial('restore_vertical_skill', s=variant, hits=item['hits'],
                    edit_count=1, skills_added=[label], density_skill_credits={label: priority},
                    density_vertical_skill=True, horizontal_fit_hint=1), 1))
            continue
        options.append({"change_index": len(items), "change_key": item["key"], "quality_gain": priority,
                        "estimated_additional_skill_lines": 0, "skills": variant,
                        "quality_requirement_ids": sorted({hit['requirement_id'] for hit in item['hits']}),
                        "change_applied": {"restored_skill": label, "category": category}})
        items.append(item)

    def apply_item(payload, index):
        item = items[index]
        restored, addition = normalized_skill_addition(payload, _skill_variant(payload, item))
        return restored, addition == (options[index]['change_applied']['category'],
                                     options[index]['change_applied']['restored_skill'])

    packs, packing = propose_horizontal_packs(options, layout, apply_item)
    horizontal = [costed(trial("restore_inline_skill", s=option["skills"], hits=item["hits"], edit_count=1,
                        skills_added=[option['change_applied']['restored_skill']], horizontal_fit_hint=0,
                        density_skill_credits={option['change_applied']['restored_skill']: option['quality_gain']}), 0)
                  for option, item in zip(options, items)]
    for pack in packs:
        indices = pack["change_indices"]
        horizontal.append(costed(trial("restore_inline_skill_pack", s=pack["skills"],
                                hits=[hit for index in indices for hit in items[index]["hits"]],
                                edit_count=len(indices), skills_added=pack["change_applied"]["restored_skills"],
                                horizontal_fit_hint=0,
                                density_skill_credits={options[index]['change_applied']['restored_skill']: options[index]['quality_gain']
                                                       for index in indices}), 0))
    horizontal.sort(key=lambda c: (*_hits_key(c["gap_hits"]),
                                   tuple(sorted(-p for p in c["density_skill_credits"].values())), c["signature"]))

    vertical = []
    active = scope(normal)
    max_bullets = int(settings.get("max_bullets_per_project") or 30)
    for position, row in enumerate(rows):
        texts = row["draft_bullets"]
        metadata = _meta(row)
        if metadata is None or len(texts) >= max_bullets:
            continue
        visible_facets = set().union(*(activity(text) for text in texts))
        protected = protected_proof_texts(row)
        for item in admission["bullets"]:
            text = item["text"]
            if (item["admission"] != "eligible" or item.get("current_project") != full_title(row)
                    or not item.get("sources") or text in protected
                    or restoration_coverage(text, texts)):
                continue
            facets = activity(text) & active - visible_facets
            if not item["hits"] and not facets:
                continue
            candidate = _project_variant(projects, rows, position, {**metadata, text: item["metadata"]},
                                         [*texts, text], [item])
            if introduced_conflicts(projects, candidate) or reintroduced_sources(candidate):
                continue
            move = trial("restore_distinct_achievement", p=candidate, hits=item["hits"], edit_count=1,
                         project=full_title(row), bullet_added=text, density_new_activity=sorted(facets))
            vertical.append(costed(move, max(1, move['layout_line_estimate_delta'])))
    vertical.sort(key=lambda c: (*cost_order(c), -len(c["density_new_activity"]), c["signature"]))
    ordinary_skills.sort(key=lambda c: (*cost_order(c), c['signature']))

    # A complete pool is screened above. Only a small cross-product of the
    # best horizontal and vertical moves competes for the final native budget.
    # Test a single strongest skill in mixed trials. A full pack also
    # competes alone, so rejection cannot exclude its individual evidence.
    inline = next((c for c in horizontal if c["strategy"] == "restore_inline_skill"), None)
    combined = []
    if inline:
        for move in vertical[:2]:
            combined.append(costed(trial("restore_achievement_and_inline_skills",
                                  p=move["projects"], s=inline["skills"],
                                  hits=move["gap_hits"] + inline["gap_hits"],
                                  edit_count=1 + inline["edit_count"], project=move["project"],
                                  bullet_added=move["bullet_added"], skills_added=inline["skills_added"],
                                  density_skill_credits=inline["density_skill_credits"],
                                  density_new_activity=move["density_new_activity"], horizontal_fit_hint=0),
                                  move['density_cost_hint']['estimated_lines']))

    # Reuse the same authenticated short-tail construction on the exact final
    # frontier. Compaction alone is not an additive density restoration.
    if settings.get('allow_bullet_fusion') is True:
        from tailoring.project_narrative_b239b import propose as propose_narrative, reintroduced as narrative_reintroduced
        compactors = []
        for position, row in enumerate(rows):
            authorized = [item for item in admission['bullets'] if item.get('current_project') == full_title(row)]
            for alternative, method, _, _ in propose_narrative(row, authorized):
                if method != 'compact_parallel_action':
                    continue
                old = [t for t in row['draft_bullets'] if t not in alternative['draft_bullets']]
                new = [t for t in alternative['draft_bullets'] if t not in row['draft_bullets']]
                hint = estimate_project_line_recovery(layout, old[0], new[0]) if len(old) == len(new) == 1 else None
                if hint is not None:
                    compactors.append((position, alternative, method, hint))
        for position, alternative, method, hint in compactors[:2]:
            compacted = {**projects, 'recommended_projects': [*rows[:position], alternative, *rows[position+1:]]}
            if inline:
                combined.append(costed(trial('restore_compaction_and_inline_skill', p=compacted, s=inline['skills'],
                    hits=inline['gap_hits'], edit_count=2, skills_added=inline['skills_added'],
                    density_skill_credits=inline['density_skill_credits'], horizontal_fit_hint=0,
                    b239b_method=method, native_wrap_opportunity=hint), 0))
            for move in vertical[:2]:
                selected = move['projects']['recommended_projects']
                bullet = move['bullet_added']
                if move['project'] == full_title(rows[position]):
                    if restoration_coverage(bullet, alternative['draft_bullets']):
                        continue
                    metadata = _meta(alternative)
                    if metadata is None:
                        continue
                    added = next(item for item in admission['bullets'] if item.get('current_project') == move['project']
                                 and item['text'] == bullet)
                    p = _project_variant(compacted, compacted['recommended_projects'], position,
                                         {**metadata, bullet: added['metadata']}, [*alternative['draft_bullets'], bullet], [added])
                else:
                    p = {**move['projects'], 'recommended_projects': [*selected[:position], alternative, *selected[position+1:]]}
                if introduced_conflicts(projects, p) or reintroduced_sources(p) or narrative_reintroduced(p):
                    continue
                combined.append(costed(trial('restore_compaction_and_achievement', p=p, hits=move['gap_hits'],
                    edit_count=2, project=move['project'], bullet_added=bullet,
                    density_new_activity=move['density_new_activity'], b239b_method=method,
                    native_wrap_opportunity=hint), move['density_cost_hint']['estimated_lines']-1))
    moves = {move["signature"]: move for move in [*combined, *vertical, *horizontal, *ordinary_skills]}
    admission.update(constructed_candidate_count=len(moves), cheap_evaluation_count=len(moves),
                     shortlisted_candidate_count=len(moves),
                     candidate_families=dict(Counter(move["strategy"] for move in moves.values())),
                     density_horizontal_packing=packing,
                     density_affordability_counts=dict(Counter(move['density_cost_hint']['affordability'] for move in moves.values())))
    return list(moves.values()), admission


@evidence_profile_scope()
@registry_preparation_scope()
def propose_complete(pool, source_projects, fit, normal, base, settings, *, control=None):
    """Build deterministic proposals within the current campaign's execution limits."""
    def check():
        if control is not None:
            control.check()

    check()
    from tailoring.b228h_evidence_pool import screen_pool

    from tailoring.phase9f_scoring_policy_registry_v312b2190 import NATIVE_POLICY_ACTIVE
    metadata_started = perf_counter()
    if NATIVE_POLICY_ACTIVE and not settings.get("lock_projects") and settings.get("adaptive_projects_mode") != "manual":
        from tailoring.technical_metadata_refresh_p3c2c2 import refresh_projects
        # Only the search view is changed. The incumbent receipt and exact
        # fitting snapshot retain their original bytes and identity.
        fit = {**fit, "tailored_projects_used": refresh_projects(fit["tailored_projects_used"], normal)}
    metadata_seconds = perf_counter() - metadata_started
    screen_started = perf_counter()
    admission, ranking = screen_pool(pool, fit, normal, base, source_projects, settings, control=control)
    build_started = perf_counter()
    timing = {"initial_metadata_seconds": metadata_seconds,
              "evidence_screening_seconds": build_started - screen_started,
              "candidate_trial_calls": 0, "trial_metadata_seconds": 0.0,
              "trial_geometry_seconds": 0.0, "trial_signature_seconds": 0.0,
              "candidate_order_calls": 0,
              "candidate_order_seconds": 0.0}

    def finish(moves, diagnostic):
        diagnostic["search_timing"] = {**timing, "candidate_construction_seconds": perf_counter() - build_started}
        return moves, diagnostic
    check()
    projects, skills = fit["tailored_projects_used"], fit["tailored_skills_used"]
    rows = projects["recommended_projects"]
    if (settings.get("lock_projects") or settings.get("lock_skills")
            or settings.get("adaptive_projects_mode") == "manual"
            or settings.get("adaptive_skills_mode") == "manual"
            or (skills.get("adaptive_fit_selection") or {}).get("mode") == "manual"):
        admission.update(constructed_candidate_count=0, cheap_evaluation_count=0,
                         shortlisted_candidate_count=0, candidate_families={}, reason="locked_or_manual")
        return finish([], admission)
    from tailoring.b35_joint_skill_admission import assess_additions
    ranked_rows = list(ranking.values())
    incumbent_lines = tuple(_skill_lines(skills))
    same_project_admission = {}
    admission["b35c2_same_project_admission_blocked"] = 0

    def admission_compatible(move):
        # Unchanged projects may reuse the verified frontier's non-Skills
        # evidence. Changed projects require their own native analysis.
        proposed_lines = tuple(_skill_lines(move["skills"]))
        if proposed_lines == incumbent_lines or move["projects"] != projects:
            return True
        if proposed_lines not in same_project_admission:
            decisions = assess_additions(skills, move["skills"], ranked_rows, normal)
            same_project_admission[proposed_lines] = all(d["eligible"] for d in decisions)
        allowed = same_project_admission[proposed_lines]
        if not allowed:
            admission["b35c2_same_project_admission_blocked"] += 1
        return allowed

    header = fit.get("project_header_layout_used") or "stacked"
    from resume_builder.pdf_layout_geometry import project_vertical_opportunities
    vertical_layout = project_vertical_opportunities(
        fit.get('layout_geometry'), projects, fit.get('b246_format_fidelity'),
        metadata_style=settings.get('project_metadata_style') or 'pipes')
    header_authorized = (settings.get('project_header_layout') == 'auto' and header == 'stacked'
                         and fit.get('project_header_layout_requested') not in {'stacked', 'inline'})
    if vertical_layout is not None:
        admission['vertical_layout_opportunities'] = {**vertical_layout,
                                                      'header_alternative_authorized': header_authorized}
    initial_key = signature(projects, skills, header)
    initial_cost = _geometry_cost(projects, skills, header)
    def trial(family, p=projects, s=skills, h=header, hits=(), *, edit_count=0, **details):
        check()
        timing["candidate_trial_calls"] += 1
        step_started = perf_counter()
        if NATIVE_POLICY_ACTIVE and p is not projects:
            p = refresh_projects(p, normal)
        timing["trial_metadata_seconds"] += perf_counter() - step_started
        step_started = perf_counter()
        cost = _geometry_cost(p, s, h) - initial_cost
        if details.get('native_wrap_opportunity') and edit_count == 1:
            # The measured one-line opportunity corrects, rather than adds
            # to, the old character-based estimate for the same wording edit.
            cost = min(cost, -1)
        if h == 'inline' and header == 'stacked' and vertical_layout is not None and p == projects:
            estimated = vertical_layout['estimated_inline_recovered_rows']
            if estimated is not None:
                cost += len(rows) - estimated
        timing["trial_geometry_seconds"] += perf_counter() - step_started
        step_started = perf_counter()
        candidate_signature = signature(p, s, h)
        timing["trial_signature_seconds"] += perf_counter() - step_started
        return {
            "strategy": family, "projects": p, "skills": s, "header_layout": h,
            "gap_hits": list(hits), "layout_line_estimate_delta": cost,
            "signature": candidate_signature, "edit_count": edit_count, **details,
        }

    if settings.get("final_density_restoration") is True:
        moves, diagnostic = _restore_density(fit, admission, ranking, normal, settings, trial)
        moves = [move for move in moves if admission_compatible(move)]
        diagnostic.update(shortlisted_candidate_count=len(moves),
                          candidate_families=dict(Counter(move["strategy"] for move in moves)))
        return finish(moves, diagnostic)

    minimum_skills = int(settings.get("minimum_total_skills") or 0)
    max_bullets = int(settings.get("max_bullets_per_project") or 30)
    max_projects = int(settings.get("max_projects") or len(rows))
    visible_skills = {_key(item): item for _, items in _skill_lines(skills) for item in items}
    protected_skills = {_key(item) for item in (skills.get("adaptive_fit_selection") or {}).get("protected_skill_keys", [])}
    witnesses = {str(ev.get("text") or "").strip() for requirement in normal["canonical_requirements"]
                 if requirement.get("match_label") != "none" for ev in requirement.get("evidence", [])}
    full_pool = settings.get("adaptive_skills_mode") == "full_pool_optimized"
    if full_pool:
        from tailoring.technology_display import display_key
        from tailoring.unified_content_quality_b243 import skill_relevance
    else:
        display_key = _key
    ranked_by_display = {display_key(row["skill"]): row for row in ranking.values()}
    visible_ranking = {key: ranked_by_display.get(display_key(text)) for key, text in visible_skills.items()}
    witness_keys = {display_key(text) for text in witnesses}
    skill_donors = sorted(
        ((key, text) for key, text in visible_skills.items()
         if visible_ranking[key] and key not in protected_skills and display_key(text) not in witness_keys),
        key=lambda item: (visible_ranking[item[0]]["jd_relevance"], -len(item[1]), item[0]),
    )
    outgoing_relevance = {key: skill_relevance(text, skills, normal) for key, text in skill_donors} if full_pool else {}
    coverage = Counter(rid for row in rows for meta in (_meta(row) or {}).values()
                       for rid in meta.get("supported_requirement_ids", []))
    bullet_donors = {}
    for pos, row in enumerate(rows):
        check()
        metadata = _meta(row)
        if not metadata:
            # Exact incumbent bullets may be preserved when older metadata is
            # missing, but the search cannot authorize their removal.
            bullet_donors[pos] = []
            continue
        bullet_donors[pos] = sorted(
            (text for i, (text, meta) in enumerate(metadata.items())
             if i and text not in witnesses and not meta.get("protect_during_fitting")
             and not meta.get("protected_requirement_ids") and not meta.get("unique_required_core_count")
             and all(coverage[rid] > 1 for rid in meta.get("supported_requirement_ids", []))),
            key=lambda text: (float(metadata[text].get("evidence_value") or 0), -len(text), text),
        )

    from tailoring.project_narrative_b239b import quality_priority, overlap_regression

    from tailoring.b35_skill_utility import assess_skill_utility, selection_priority
    from tailoring.b35_joint_skill_admission import visible_ranking_keys
    utility_cache = {}

    def utility_priority(row, slate):
        visible = frozenset(visible_ranking_keys(slate, ranked_rows))
        cache_key = (row["skill"], visible)
        if cache_key not in utility_cache:
            utility_cache[cache_key] = selection_priority(assess_skill_utility(
                row, stable_analysis=normal, candidate_rows=ranked_rows,
                visible_skill_keys=visible))
        return utility_cache[cache_key]

    from tailoring.b35_skill_utility import prepare_slate_priority
    from tailoring.b35_joint_skill_admission import rank_authenticated_skills
    from functools import lru_cache

    timing.update(b35_project_context_builds=0, b35_slate_evaluations=0,
                  b35_slate_cache_hits=0, b35_utility_seconds=0.0)

    @lru_cache(maxsize=32)
    def project_context(project_key):
        timing["b35_project_context_builds"] += 1
        candidate_projects = json.loads(project_key)
        if candidate_projects == projects:
            analysis, ranked = normal, ranked_rows
            priority = prepare_slate_priority(ranked, stable_analysis=analysis)
            return ranked, priority, priority(visible_ranking_keys(skills, ranked))
        # Do not carry removed project witnesses into a speculative slate.
        # New project credit remains the responsibility of native verification.
        texts = {text for row in candidate_projects.get("recommended_projects", [])
                 for text in row.get("draft_bullets", [])}
        analysis = {**normal, "canonical_requirements": [
            {**req, "evidence": [ev for ev in req.get("evidence", [])
                if str(ev.get("section") or "").casefold() != "projects"
                or ev.get("text") in texts]}
            for req in normal.get("canonical_requirements", [])]}
        check()
        ranked = rank_authenticated_skills(pool, candidate_projects, analysis, settings)
        priority = prepare_slate_priority(ranked, stable_analysis=analysis)
        return ranked, priority, priority(visible_ranking_keys(skills, ranked))

    @lru_cache(maxsize=512)
    def slate_delta(project_key, lines):
        timing["b35_slate_evaluations"] += 1
        check()
        ranked, priority, before = project_context(project_key)
        proposed = {"skill_lines": [{"category": category, "items": items}
                                    for category, items in lines]}
        after = priority(visible_ranking_keys(proposed, ranked))
        return tuple(a - b for a, b in zip(before, after))

    def order(candidate):
        step_started = perf_counter()
        cost = candidate["layout_line_estimate_delta"]
        hits = _hits_key(candidate["gap_hits"])
        # Exact Base recovery remains first. Reserve early attention for
        # source-grounded redundancy consolidation ahead of speculative gains.
        priority = quality_priority(projects, candidate) if full_pool and settings.get("allow_bullet_fusion") is True else ()
        utility_order = (0, 0, 0, 0)
        lines = tuple(_skill_lines(candidate["skills"]))
        if full_pool and lines != incumbent_lines:
            utility_started = perf_counter()
            hits_before = slate_delta.cache_info().hits
            utility_order = slate_delta(json.dumps(candidate["projects"], sort_keys=True), lines)
            timing["b35_slate_cache_hits"] += slate_delta.cache_info().hits - hits_before
            timing["b35_utility_seconds"] += perf_counter() - utility_started
            candidate["b35c3b2_slate_order"] = utility_order
        packing_priority = -int(bool(candidate.get('native_wrap_opportunity')))
        result = (*hits[:2], *priority, packing_priority, int(not (candidate.get("b234_consolidation") or candidate.get("b239b_method") or candidate.get("strategy") in {"remove_canonical_redundancy", "improve_project_narrative"})), int(candidate.get("narrative_method") != "consolidate_lead_details" and not candidate.get("b239b_method")), {"combined_space_saving_edits": -1, "combined_quality_edits": 0, "consolidate_unprinted_source_and_vary_verb": 0, "reorder_introduction": 1, "consolidate_unprinted_source": 2, "literal_shared_clause_fusion": 2, "replace_broad_with_specific": 3, "trim_repeated_publication_context": 4, "vary_source_opening_verb": 5}.get(candidate.get("b239b_method"), 2), hits[2], *utility_order, int(candidate.get("horizontal_fit_hint") != 0),
                max(0, cost), cost,
                candidate.get("edit_count", 0), candidate["signature"])
        timing["candidate_order_calls"] += 1
        timing["candidate_order_seconds"] += perf_counter() - step_started
        return result

    from resume_builder.pdf_layout_geometry import estimate_skill_line_cost, estimate_project_line_recovery
    from resume_builder.adaptive_skill_restoration import normalized_skill_addition

    skill_moves, project_moves, standalone, jointly = [], [], [], []
    consolidation_moves = []
    narrative_diagnostics = []
    b239b_diagnostics = []
    from tailoring.canonical_achievement_b235 import covered_pairs, introduced_conflicts
    if full_pool and settings.get("allow_bullet_fusion") is True:
        # A prior consolidation (including a promoted Library wording) may
        # already coexist with another alternative. Offer a native-verified
        # removal rather than silently modifying the incumbent or its sources.
        for pos, row in enumerate(rows):
            metadata = _meta(row)
            if not metadata:
                continue
            for canonical, other in covered_pairs(row["draft_bullets"]):
                if other == row["draft_bullets"][0] or metadata[other].get("lead_first_policy_version"):
                    continue
                p = _project_variant(projects, rows, pos, metadata,
                                     [t for t in row["draft_bullets"] if t != other], [])
                consolidation_moves.append(trial("remove_canonical_redundancy", p=p,
                    project=full_title(row), bullet_removed=other, canonical_retained=canonical,
                    density_improvement=True, edit_count=1))
    if full_pool and settings.get("allow_bullet_fusion") is True:
        from tailoring.optimizer_consolidation_b234 import propose_project_consolidations
        for pos, row in enumerate(rows):
            authorized = {item["text"] for item in admission["bullets"]
                          if item.get("current_project") == full_title(row)
                          and item.get("admission") in {"already_visible", "eligible"} and item.get("sources")}
            for alternative, proof in propose_project_consolidations(row, authorized):
                p = {**projects, "recommended_projects": [*rows[:pos], alternative, *rows[pos+1:]]}
                consolidation_moves.append(trial("auto_consolidate_project_bullets", p=p,
                    project=full_title(row), b234_consolidation=[proof], density_improvement=True, edit_count=1))
        from tailoring.project_narrative_b236 import propose as propose_narrative
        for pos, row in enumerate(rows):
            items = [item for item in admission['bullets'] if item.get('current_project') == full_title(row)
                     and item.get('admission') in {'eligible', 'already_visible'} and item.get('sources')]
            narrative_attempts = []
            narrative_proposals = propose_narrative(row, {item['text'] for item in items},
                                                          [item for item in items if item['admission']=='eligible'],
                                                          diagnostics=narrative_attempts)
            narrative_diagnostics.extend({'project': full_title(row), **entry} for entry in narrative_attempts)
            for alternative, method in narrative_proposals:
                if len(alternative['draft_bullets']) > max_bullets:
                    continue
                p = {**projects, 'recommended_projects': [*rows[:pos], alternative, *rows[pos+1:]]}
                consolidation_moves.append(trial('improve_project_narrative', p=p, project=full_title(row),
                    narrative_method=method, density_improvement=True, edit_count=1))
        # Active general quality candidates use all authorized sources, even
        # when the individual bullet has no predicted JD score gain.
        from tailoring.project_narrative_b239b import propose as propose_general
        for pos, row in enumerate(rows):
            items = [item for item in admission['bullets'] if item.get('current_project') == full_title(row)
                     and item.get('admission') in {'eligible', 'already_visible'} and item.get('sources')]
            attempts = []
            for alternative, method, added, proof in propose_general(row, items, diagnostics=attempts):
                if len(alternative['draft_bullets']) > max_bullets:
                    continue
                p = {**projects, 'recommended_projects': [*rows[:pos], alternative, *rows[pos+1:]]}
                hits = [hit for item in added for hit in item.get('hits', [])]
                details = {'b234_consolidation': [proof]} if proof else {}
                if method == 'compact_parallel_action':
                    old, new = ([text for text in row['draft_bullets'] if text not in alternative['draft_bullets']],
                                [text for text in alternative['draft_bullets'] if text not in row['draft_bullets']])
                    if len(old) != 1 or len(new) != 1:
                        continue
                    opportunity = estimate_project_line_recovery(fit.get('layout_geometry'), old[0], new[0])
                    if opportunity is None:
                        continue
                    details['native_wrap_opportunity'] = opportunity
                consolidation_moves.append(trial('general_project_narrative', p=p, hits=hits,
                    project=full_title(row), b239b_method=method, bullets_added=[i['text'] for i in added],
                    density_improvement=True, edit_count=1, **details))
            b239b_diagnostics.extend({'project':full_title(row), **a} for a in attempts)
        # Two bounded cumulative slates. The first combines independent
        # space-saving/neutral edits, including established B234/B236 moves;
        # the second may reinvest that space into unprinted source details.
        def combine_quality(moves, method):
            by_project = {}
            for move in sorted(moves, key=order):
                by_project.setdefault(move['project'], move)
            selected = list(by_project.values())
            if len(selected) < 2: return
            changed_rows = {move['project']: next(r for r in move['projects']['recommended_projects']
                            if full_title(r)==move['project']) for move in selected}
            p = {**projects, 'recommended_projects':[changed_rows.get(full_title(r),r) for r in rows]}
            proofs = [proof for move in selected for proof in move.get('b234_consolidation', [])]
            jointly.append(trial('combined_general_project_narrative', p=p,
                hits=[hit for move in selected for hit in move['gap_hits']],
                b239b_method=method, density_improvement=True,
                b239b_combined_methods=[move.get('b239b_method') or move.get('narrative_method') or move['strategy'] for move in selected],
                bullets_added=[t for move in selected for t in move.get('bullets_added', [])],
                edit_count=len(selected), **({'b234_consolidation':proofs} if proofs else {})))
        # Same-project merge-and-reinvest: combine a proof-bearing consolidation
        # with one authenticated complementary bullet before any native render.
        from tailoring.candidate_quality_b241b_b239g import reinvest_items
        from tailoring.project_narrative_b239b import visible_literal_fusion_sources
        literal_sources = {}
        for move in consolidation_moves:
            if move.get('b239b_method') != 'literal_shared_clause_fusion':
                continue
            title = move.get('project')
            originals = [r for r in rows if full_title(r) == title]
            changed = [r for r in move['projects']['recommended_projects'] if full_title(r) == title]
            if len(originals) == len(changed) == 1:
                sources = visible_literal_fusion_sources(originals[0], changed[0])
                if sources:
                    literal_sources[move['signature']] = sources
        for move in sorted((c for c in consolidation_moves
                            if (c.get('b234_consolidation') or c['signature'] in literal_sources)
                            and c.get('project')), key=order)[:4]:
            changed_rows = move['projects']['recommended_projects']
            positions = [i for i, r in enumerate(changed_rows) if full_title(r) == move['project']]
            if len(positions) != 1:
                continue
            pos = positions[0]
            changed = changed_rows[pos]
            metadata = _meta(changed)
            if not metadata or len(changed['draft_bullets']) >= max_bullets:
                continue
            visible = changed['draft_bullets']
            removed = {text for proof in move.get('b234_consolidation', []) for text in proof.get('sources', [])}
            removed.update(literal_sources.get(move['signature'], ()))
            items = [item for item in admission['bullets'] if item.get('current_project') == move['project']]
            for item, facets in reinvest_items(items, visible, removed, normal['canonical_requirements']):
                text = item['text']
                if restoration_coverage(text, visible):
                    continue
                p = _project_variant(move['projects'], changed_rows, pos,
                                     {**metadata, text: item['metadata']}, [*visible, text], [item])
                jointly.append(trial('merge_and_reinvest', p=p,
                    hits=move['gap_hits']+item.get('hits', []), project=move['project'],
                    **({'b234_consolidation': move['b234_consolidation']} if move.get('b234_consolidation') else
                       {'b239b_method': 'literal_shared_clause_fusion'}),
                    b239g_distinct_activity_hints=sorted(facets), bullet_added=text,
                    bullets_added=[text], density_improvement=True, edit_count=2))
        quality_moves = [c for c in consolidation_moves if c.get('project')]
        combine_quality([c for c in quality_moves if c['layout_line_estimate_delta'] <= 0], 'combined_space_saving_edits')
        combine_quality(quality_moves, 'combined_quality_edits')
        # Explicit bounded reinvestment: pair a compacting project with a
        # different expanding project, preserving each exact derived row.
        compactors = sorted((c for c in quality_moves if c['layout_line_estimate_delta']<0),key=order)[:4]
        expansions = sorted((c for c in quality_moves if c.get('b239b_method') in {
            'compact_ci_consolidation','compact_specific_integration_detail','compact_specific_feature_replacement',
            'consolidate_unprinted_source_and_vary_verb','restore_specific_integration_detail'}),key=order)[:6]
        for left in compactors:
            for right in expansions:
                if left['project']==right['project']: continue
                lrows={full_title(r):r for r in left['projects']['recommended_projects']}
                p={**projects,'recommended_projects':[lrows[left['project']] if full_title(r)==left['project'] else r for r in right['projects']['recommended_projects']]}
                proofs=left.get('b234_consolidation',[])+right.get('b234_consolidation',[])
                jointly.append(trial('compact_narrative_space_reinvestment',p=p,hits=left['gap_hits']+right['gap_hits'],
                    b239b_method='compact_joint_reinvestment',density_improvement=True,
                    b239b_combined_methods=[left.get('b239b_method') or left['strategy'],right.get('b239b_method') or right['strategy']],
                    bullets_added=left.get('bullets_added',[])+right.get('bullets_added',[]),edit_count=2,
                    **({'b234_consolidation':proofs} if proofs else {})))
        # One independent pair across projects can save enough space to avoid
        # an intermediate render. Singles remain candidates if the pair fails.
        preferred = sorted((c for c in consolidation_moves if c.get("b234_consolidation")), key=order)[:BEAM_WIDTH]
        for left, right in combinations(preferred, 2):
            a, b = left["project"], right["project"]
            if a == b:
                continue
            left_rows = {full_title(r): r for r in left["projects"]["recommended_projects"]}
            p = {**projects, "recommended_projects": [left_rows[a] if full_title(r)==a else r
                 for r in right["projects"]["recommended_projects"]]}
            jointly.append(trial("auto_consolidate_two_projects", p=p,
                b234_consolidation=left["b234_consolidation"] + right["b234_consolidation"],
                **({"b239b_method": "combined_source_consolidations"} if left.get("b239b_method") or right.get("b239b_method") else {}),
                density_improvement=True, edit_count=2))
    skill_items = [item for item in admission["skills"] if item["admission"] == "eligible"
                   and (item["hits"] or (full_pool and (item["selection_associations"]
                        or int(ranking[item["key"]].get("evidence_strength") or 0) >= 4)))]
    for item in skill_items:
        check()
        row = ranking[item["key"]]
        item = {**item, "ranking": row}
        incoming_relevance = skill_relevance(
            item["text"], {"deterministic_skill_ranking": [row]}, normal
        ) if full_pool else 0
        _, addition = normalized_skill_addition(skills, _skill_variant(skills, item))
        fit_cost = (estimate_skill_line_cost(fit.get('layout_geometry') or {}, *addition)
                    if addition is not None else None)
        donors = skill_donors if item["hits"] else [
            (key, text) for key, text in skill_donors if incoming_relevance > outgoing_relevance.get(key, 0)
        ] if full_pool else []
        if full_pool:
            # Compare both alternatives against the same retained slate. Keep
            # native gap-recovery proposals even when selection utility is lower.
            donors = [(key, text) for key, text in skill_donors
                      if item["hits"] or utility_priority(row, _skill_variant(skills, removed=key))
                      > utility_priority(visible_ranking[key], _skill_variant(skills, removed=key))]
        for key, text in [(None, None), *donors]:
            # A support-only addition can compete for a compatible line. A
            # standalone addition that would consume a line needs JD value.
            if full_pool and not (key or item["hits"] or incoming_relevance > 1 or fit_cost == 0):
                continue
            for compact in (False, True) if item["hits"] and settings.get("allow_skills_compaction") else (False,):
                result = _skill_variant(skills, item, key, compact)
                if len({_key(x) for _, values in _skill_lines(result) for x in values}) < minimum_skills:
                    continue
                utility_order = (0, 0, 0, 0)
                if full_pool:
                    incoming = utility_priority(row, result)
                    outgoing = utility_priority(visible_ranking[key], skills) if key else (0, 0, 0, 0)
                    utility_order = tuple(b - a for a, b in zip(incoming, outgoing))
                skill_moves.append(trial("exchange_skill" if key else "restore_skill", s=result,
                                         hits=item["hits"], skill_added=item["text"], skill_removed=text,
                                         skill_compacted=compact, edit_count=1 + bool(key),
                                         **({"b35c3b_utility_order": utility_order} if full_pool else {}),
                                         density_improvement=full_pool,
                                         horizontal_fit_hint=fit_cost if full_pool and key is None else None))
    for key, text in skill_donors:
        check()
        if len(visible_skills) > minimum_skills:
            standalone.append(trial("trim_skill", s=_skill_variant(skills, removed=key),
                                    skill_removed=text, edit_count=1))
    if full_pool and settings.get("allow_skills_compaction"):
        from tailoring.adaptive_skill_selection_v2 import full_pool_skill_identity
        alias_groups = defaultdict(list)
        for key, text in visible_skills.items():
            alias_groups[full_pool_skill_identity(text)].append((key, text))
        for group in alias_groups.values():
            if len(group) < 2 or len(visible_skills) <= minimum_skills:
                continue
            for key, text in group:
                if key in protected_skills:
                    continue
                # Both alternatives can compete; native evidence decides which spelling is safe.
                standalone.append(trial("remove_equivalent_skill_alias", s=_skill_variant(skills, removed=key),
                                        skill_removed=text, density_improvement=True, edit_count=1))
    if settings.get("allow_skills_compaction"):
        standalone.append(trial("consolidate_skill_categories", s=_skill_variant(skills, compact=True)))
    if header_authorized:
        estimated = (vertical_layout or {}).get('estimated_inline_recovered_rows')
        from resume_builder.docx_projects_skills_replacer import _auto_inline_project_header_budget_allows
        if estimated not in (0, None) or (estimated is None and _auto_inline_project_header_budget_allows(
                projects, metadata_style=settings.get('project_metadata_style') or 'pipes')):
            standalone.append(trial('compact_project_headers', h='inline', edit_count=1,
                                    density_improvement=bool(estimated),
                                    estimated_header_recovered_rows=estimated))

    for pos, row in enumerate(rows):
        check()
        metadata = _meta(row)
        if metadata is None:
            continue
        available = [item for item in admission["bullets"] if item.get("current_project") == full_title(row)
                     and item["admission"] == "eligible" and item["hits"]]
        available.sort(key=lambda item: (*_hits_key(item["hits"]), len(item["text"]), item["text"]))
        for item in available:
            text = item["text"]
            for donor in [None, *bullet_donors[pos]]:
                texts = [t for t in row["draft_bullets"] if t != donor] + [text]
                if len(texts) > max_bullets or restoration_coverage(text, texts[:-1]):
                    continue
                p = _project_variant(projects, rows, pos, {**metadata, text: item["metadata"]}, texts, [item])
                project_moves.append(trial("exchange_bullet" if donor else "restore_bullet", p=p, hits=item["hits"],
                                           bullet_added=text, bullet_removed=donor, project=full_title(row),
                                           edit_count=1 + bool(donor)))
        if full_pool:
            from tailoring.phase9f_prefit_dedupe_v39 import dedupe_prepared_projects

            deduped = dedupe_prepared_projects(
                {"recommended_projects": [row]}, relationship_cache=settings.get("relationship_cache"),
                base_sha256=pool.get("base_sha256"), control=control,
            )["recommended_projects"][0]
            if deduped["draft_bullets"] != row["draft_bullets"]:
                p = _project_variant(projects, rows, pos, metadata, deduped["draft_bullets"], [])
                project_moves.append(trial("remove_repeated_achievement", p=p, project=full_title(row),
                                           density_improvement=True, edit_count=1))
        for donor in bullet_donors[pos]:
            p = _project_variant(projects, rows, pos, metadata,
                                 [t for t in row["draft_bullets"] if t != donor], [])
            standalone.append(trial("trim_project_depth", p=p, bullet_removed=donor,
                                    project=full_title(row), edit_count=1))
        # The single-project beam also covers two distinct requirements in
        # complementary bullets without rendering an intermediate first.
        for left, right in combinations(available[:BEAM_WIDTH], 2):
            if {h["requirement_id"] for h in left["hits"]} == {h["requirement_id"] for h in right["hits"]}:
                continue
            texts = [*row["draft_bullets"], left["text"], right["text"]]
            if (len(texts) > max_bullets
                    or any(restoration_coverage(texts[index], texts[:index] + texts[index+1:])
                           for index in (len(texts) - 2, len(texts) - 1))):
                continue
            p = _project_variant(projects, rows, pos, {**metadata, **{x["text"]: x["metadata"] for x in (left, right)}},
                                 texts, [left, right])
            project_moves.append(trial("restore_complementary_bullets", p=p, hits=left["hits"] + right["hits"],
                                       project=full_title(row), bullets_added=[left["text"], right["text"]], edit_count=2))

    substitutable = {row["title"] for row in admission["projects"] if row["admission"] == "eligible_substitution"}
    for source in pool["projects"]:
        check()
        title = full_title(source)
        if title not in substitutable:
            continue
        available = [item for item in admission["bullets"] if item["project"] == title and item["admission"] == "eligible"]
        available.sort(key=lambda item: (*_hits_key(item["hits"]), len(item["text"]), item["text"]))
        distinct_work = []
        for item in available:
            if not any(same_achievement(item["text"], other["text"]) for other in distinct_work):
                distinct_work.append(item)
        for depth in (1, 2, 3):
            subset = distinct_work[:min(depth, max_bullets)]
            if not subset or len(subset) < depth or not any(item["hits"] for item in subset):
                continue
            texts = [item["text"] for item in subset]
            row = {key: source[key] for key in _HEADER_FIELDS if key in source}
            row["project_id"] = "joint_" + sha256(title_key(title).encode()).hexdigest()[:12]
            row["evidence_records"] = [{"text": item["text"], "kind": "bullet",
                                        "source": "resume" if "base" in item["sources"] else "evidence_library"}
                                       for item in subset]
            row = _remap(row, texts, {text: {} for text in texts})
            for pos in [*range(len(rows)), *([len(rows)] if len(rows) < max_projects else [])]:
                outgoing = rows[pos] if pos < len(rows) else {}
                if any(text in witnesses for text in outgoing.get("draft_bullets", [])):
                    continue
                # A removed project with saved required coverage cannot be
                # replaced before the native comparison proves retention.
                if any(meta.get("protect_during_fitting") or meta.get("protected_requirement_ids")
                       or meta.get("unique_required_core_count") for meta in (_meta(outgoing) or {}).values()):
                    continue
                p = {**projects, "recommended_projects": [*rows[:pos], row, *rows[pos + 1:]]}
                project_moves.append(trial("substitute_project" if outgoing else "add_project", p=p,
                                           hits=[hit for item in subset for hit in item["hits"]],
                                           project_added=title, project_removed=full_title(outgoing),
                                           bullets_added=texts, edit_count=depth))

    # Deduplicate each primitive set before allocating the beam so a single
    # witness cannot consume the combination slots through repeated layouts.
    def beam(moves, key):
        selected = {}
        for move in sorted(moves, key=order):
            selected.setdefault(key(move), move)
        return list(selected.values())[:BEAM_WIDTH]

    def combine(a, b, *, s=None, h=None, family="joint_skill_and_project"):
        candidate = trial(family, p=b["projects"], s=s or a["skills"], h=h or header,
                          hits=a["gap_hits"] + b["gap_hits"], edit_count=a["edit_count"] + b["edit_count"])
        for key in ("skill_added", "skill_removed", "skills_added", "skills_removed", "project", "bullet_added", "bullet_removed",
                    "project_added", "project_removed", "bullets_added", "skill_compacted"):
            if key in a or key in b:
                candidate[key] = (a if key in a else b)[key]
        return candidate

    skill_beam = beam(skill_moves, lambda c: (c.get("skill_added"), c.get("skill_removed")))
    project_beam = beam(project_moves, lambda c: (c.get("bullet_added"), c.get("bullet_removed"), c.get("project_added"), c.get("project_removed"), tuple(c.get("bullets_added", []))))
    multi_skill = []
    by_skill = {item["text"]: {**item, "ranking": ranking[item["key"]]} for item in skill_items}
    for left, right in combinations(skill_beam, 2):
        check()
        a, b = left["skill_added"], right["skill_added"]
        left_drop, right_drop = left.get("skill_removed"), right.get("skill_removed")
        if a == b or (left_drop and left_drop == right_drop):
            continue
        horizontal_pack = full_pool and left.get("horizontal_fit_hint") == right.get("horizontal_fit_hint") == 0
        if not horizontal_pack and {hit["requirement_id"] for hit in left["gap_hits"]} == {hit["requirement_id"] for hit in right["gap_hits"]}:
            continue
        second = _skill_variant(left["skills"], by_skill[b], _key(right_drop) if right_drop else None,
                                right.get("skill_compacted", False))
        if len({_key(x) for _, values in _skill_lines(second) for x in values}) >= minimum_skills:
            multi_skill.append(trial("restore_complementary_skills", s=second,
                                    hits=left["gap_hits"] + right["gap_hits"], skills_added=[a, b],
                                    skills_removed=[x for x in (left_drop, right_drop) if x],
                                    edit_count=left["edit_count"] + right["edit_count"],
                                    density_improvement=horizontal_pack, horizontal_fit_hint=0 if horizontal_pack else None))
    for a, b in product([*skill_beam, *sorted(multi_skill, key=order)[:BEAM_WIDTH]], project_beam):
        check()
        if (len({hit["requirement_id"] for hit in a["gap_hits"] + b["gap_hits"]}) > 1
                or (full_pool and a.get("density_improvement") and b.get("density_improvement"))):
            combined = combine(a, b)
            if full_pool and (a.get("density_improvement") or b.get("density_improvement")):
                combined["density_improvement"] = True
            jointly.append(combined)
    for layout in standalone:
        check()
        if layout["signature"] != initial_key and layout["strategy"] in {"consolidate_skill_categories", "compact_project_headers"}:
            for b in project_beam:
                jointly.append(combine(layout, b, h=layout["header_layout"], family="layout_and_project"))
            if layout['strategy'] == 'compact_project_headers':
                # Layout and proven content packing are independent decisions.
                # Retain content proofs and account for their estimated cost
                # once, while the exact combined render decides feasibility.
                compaction_beam = beam([move for move in consolidation_moves
                                        if move.get('native_wrap_opportunity')],
                                       lambda move: move['signature'])[:4]
                for move in compaction_beam:
                    combined = combine(layout, move, h=layout['header_layout'], family='layout_and_compaction')
                    for field in ('b239b_method', 'b234_consolidation', 'native_wrap_opportunity'):
                        if field in move:
                            combined[field] = move[field]
                    combined['density_improvement'] = True
                    combined['layout_line_estimate_delta'] = (layout['layout_line_estimate_delta']
                                                              + move['layout_line_estimate_delta'])
                    jointly.append(combined)
                for move in [c for c in skill_beam if c.get('horizontal_fit_hint') == 0][:4]:
                    combined = combine(move, layout, h=layout['header_layout'], family='layout_and_inline_skill')
                    combined['density_improvement'] = move.get('density_improvement', False)
                    combined['horizontal_fit_hint'] = 0
                    jointly.append(combined)
    for left, right in combinations(project_beam, 2):
        check()
        a, b = left.get("project"), right.get("project")
        if not a or not b or a == b or left["gap_hits"] == right["gap_hits"]:
            continue
        alternate = {full_title(row): row for row in left["projects"]["recommended_projects"]}
        p = {**projects, "recommended_projects": [alternate[a] if full_title(row) == a else row
                                                     for row in right["projects"]["recommended_projects"]]}
        jointly.append(trial("joint_project_evidence", p=p, hits=left["gap_hits"] + right["gap_hits"],
                             bullets_added=[t for c in (left, right) for t in c.get("bullets_added", [c.get("bullet_added")]) if t],
                             edit_count=left["edit_count"] + right["edit_count"]))

    # A literal lost Base witness is more important than speculative additive
    # gains. Offer bounded cross-project substitutions before rendering.
    # Never remove a lead, an exact incumbent witness, or protected metadata.
    if full_pool:
        donors = []
        for pos, row in enumerate(rows):
            for text in bullet_donors[pos]:
                overlap = any(partial_overlap(text, other) for other in row["draft_bullets"] if other != text)
                donors.append((not overlap, -len(text), pos, text))
        donors.sort()
        for move in project_moves:
            if not any(h.get("restores_base") and h.get("reason") == "literal_base_witness" for h in move["gap_hits"]):
                continue
            if move.get("bullet_removed") or move.get("strategy") != "restore_bullet":
                continue
            for _, _, pos, donor in donors[:BEAM_WIDTH]:
                row = rows[pos]
                if full_title(row) == move.get("project"):
                    continue
                moved_rows = move["projects"]["recommended_projects"]
                if full_title(moved_rows[pos]) != full_title(row):
                    continue
                p = _project_variant(move["projects"], moved_rows, pos, _meta(row),
                                     [t for t in row["draft_bullets"] if t != donor], [])
                jointly.append(trial("recover_base_with_cross_project_swap", p=p, hits=move["gap_hits"],
                                     project=move.get("project"), bullet_added=move.get("bullet_added"),
                                     bullet_removed=donor, donor_project=full_title(row), edit_count=2))
    # B2.39g.1/B2.41b.1: use recovered space for distinct literal activities,
    # even when the incumbent already satisfies the native requirement.
    marginal_trials = 0
    if full_pool and settings.get("allow_bullet_fusion") is True:
        from tailoring.space_aware_marginal_b239g1 import scope as marginal_scope, variants as marginal_variants, delta as marginal_delta
        active_facets = marginal_scope(normal)
        # Current (including previously merged) frontier, then a few existing
        # proof-bearing consolidations. Never reword a historical proof.
        contexts = [(projects, [])] + [
            (c["projects"], c["b234_consolidation"])
            for c in sorted((c for c in consolidation_moves if c.get("b234_consolidation")), key=order)[:3]
        ]
        donors = [(pos, text) for pos, texts in bullet_donors.items() for text in texts]
        for working, proofs in contexts:
            for move in marginal_variants(
                projects=working, skills=skills, header=header, admission=admission,
                allowed_donors=donors, active=active_facets, witnesses=witnesses,
                max_bullets=max_bullets, geometry_cost=_geometry_cost, meta_reader=_meta,
                project_variant=_project_variant, title=full_title, same_achievement=same_achievement,
                max_results=12 if not proofs else 4,
            ):
                item = move["item"]
                gain = marginal_delta(projects, move["projects"], active_facets)
                if gain[0] <= 0:
                    continue
                # Existing trial filter and actual page geometry remain authoritative.
                details = {"b234_consolidation": proofs} if proofs else {}
                donor = move["donor"]
                jointly.append(trial("merge_and_reinvest", p=move["projects"],
                    hits=item.get("hits", []), project=move["project"],
                    b239b_method="compact_marginal_reinvestment", b239g1_marginal=True,
                    b241b1_quality_delta=list(gain), b241b1_new_facets=move["new_facets"],
                    bullet_added=item["text"], bullets_added=[item["text"]],
                    bullet_removed=donor[1] if donor else None,
                    donor_project=full_title(working["recommended_projects"][donor[0]]) if donor else None,
                    density_improvement=True, edit_count=1 + bool(donor) + len(proofs), **details))
                marginal_trials += 1
    content_trials = 0
    if full_pool and settings.get("allow_bullet_fusion") is True:
        from tailoring.content_refinement_b239 import quality as content_quality, representative_items
        from tailoring.space_aware_marginal_b239g1 import protected_proof_texts
        for pos,row in enumerate(rows):
            metadata = _meta(row)
            available = [i for i in admission["bullets"] if i.get("current_project") == full_title(row)]
            for item in representative_items(row, available, metadata, witnesses, protected_proof_texts(row)):
                text = item["text"]
                old = row["draft_bullets"][0]
                p = _project_variant(projects, rows, pos, {**metadata, text:item["metadata"]}, [text], [item])
                jointly.append(trial("representative_project_exchange", p=p, hits=item.get("hits", []),
                    bullet_added=text, bullet_removed=old, project=full_title(row),
                    b239_content=True, density_improvement=True, edit_count=2))
                content_trials += 1
        # Header repetition alone never constructs a skill-removal trial.
        # Existing trim/exchange moves remain subject to native tradeoff checks.
    if full_pool:
        # All evidence has been screened above. Pair the existing evidence
        # moves with a bounded set of line-saving, lower-relevance Skills edits.
        savings = beam(
            [move for move in [*standalone, *skill_moves]
             if move["layout_line_estimate_delta"] < 0 and move.get("skill_removed")
             and outgoing_relevance.get(_key(move["skill_removed"])) == 1],
            lambda move: (move["skill_removed"], move.get("skill_added")),
        )
        evidence_moves = beam(
            [move for move in [*project_moves, *jointly]
             if move["skills"] is skills and (move["gap_hits"] or move.get("b239g1_marginal"))],
            lambda move: (move.get("project"), move.get("project_added"), move.get("bullet_added"),
                          tuple(move.get("bullets_added", [])), move.get("bullet_removed")),
        )
        for saving, evidence in product(savings, evidence_moves):
            combined = combine(saving, evidence, family="reinvest_skill_space")
            combined["density_improvement"] = True
            for field in ("b234_consolidation", "b239g1_marginal", "b239b_method",
                          "b241b1_quality_delta", "b241b1_new_facets", "donor_project"):
                if field in evidence:
                    combined[field] = evidence[field]
            jointly.append(combined)
        compactors = beam(
            [move for move in consolidation_moves if move["layout_line_estimate_delta"] < 0],
            lambda move: move.get("project"),
        )
        for addition, compactor in product(skill_beam, compactors):
            if not (addition["gap_hits"] or any(
                item["selection_associations"] for item in skill_items if item["text"] == addition["skill_added"]
            )):
                continue
            combined = combine(addition, compactor, family="reinvest_project_space")
            combined["density_improvement"] = True
            for field in ("b234_consolidation", "b239b_method", "narrative_method"):
                if field in compactor:
                    combined[field] = compactor[field]
            jointly.append(combined)
    pair_diagnostics = {"constructed": 0, "coverage_losses": 0}
    from tailoring.paired_witness_p3c2d1b import requirements, pairs, losses
    pair_scope = requirements(normal) if NATIVE_POLICY_ACTIVE else []
    for pos, row in enumerate(rows):
        check()
        metadata = _meta(row)
        if not metadata or not pair_scope:
            continue
        title = full_title(row)
        if sum(full_title(r)==title for r in rows)!=1:
            continue
        visible = list(row["draft_bullets"])
        items = [i for i in admission["bullets"] if i.get("current_project")==title
                 and i.get("admission") in {"eligible", "already_visible"} and i.get("sources")]
        if len({i.get("project") for i in items})!=1:
            continue
        by_text = {i["text"]:i for i in items}
        for req in pair_scope:
            if req.get("match_label")=="direct":
                continue
            for a,b in pairs(req, by_text):
                added = [t for t in (a,b) if t not in visible]
                if not added or any(same_achievement(t,v) for t in added for v in visible if v not in (a,b)):
                    continue
                need = max(0,len(visible)+len(added)-max_bullets)
                donors = [t for t in bullet_donors[pos] if t not in (a,b)]
                for removed in combinations(donors,need):
                    texts = [t for t in visible if t not in removed]+added
                    if len(texts)>max_bullets: continue
                    p = _project_variant(projects,rows,pos,{**metadata, **{t:by_text[t]["metadata"] for t in added}},texts,[by_text[t] for t in added])
                    jointly.append(trial("same_project_test_pair",p=p,hits=[{"requirement_id":req["requirement_id"],"importance":req["importance"],"restores_base":False,"reason":"same_project_test_authorship_and_ci_execution","proposed_label":"direct"}],project=title,bullets_added=added,edit_count=len(added)+len(removed),paired_witnesses=[a,b]))
                    pair_diagnostics["constructed"]+=1
    admission["p3c2d1b_pairs"] = pair_diagnostics
    raw = [*consolidation_moves, *jointly, *multi_skill, *skill_moves, *project_moves, *standalone]
    if full_pool and settings.get("allow_bullet_fusion") is True:
        before_content = content_quality(projects, skills, normal)
        for candidate in raw:
            after_content = content_quality(candidate["projects"], candidate["skills"], normal)
            changes = [b-a for a,b in zip(before_content, after_content)]
            candidate["b239_content_quality_delta"] = changes[:5] + changes[6:]
            if tuple(candidate["b239_content_quality_delta"]) > (0,) * len(candidate["b239_content_quality_delta"]):
                candidate["b239_content"] = True
                candidate["density_improvement"] = True
                if candidate.get("b239b_method") or candidate.get("strategy") in {
                        "representative_project_exchange","trim_redundant_unrequested_skill"}:
                    candidate["b243_priority"] = True
    distinct = {}
    from tailoring.optimizer_consolidation_b234 import reintroduced_sources
    from tailoring.project_narrative_b236 import reintroduced as narrative_reintroduced
    from tailoring.project_narrative_b239b import reintroduced as general_reintroduced
    refinement_blocks = Counter()
    from tailoring.same_work_reinsertion_b249c import VERSION as same_work_policy, introduced as same_work_introduced
    same_work_blocks = Counter()
    admission["b249c_reinsertion"] = {"policy": same_work_policy, "blocked": 0, "strategies": {}}
    for candidate in sorted(raw, key=order):
        check()
        if not admission_compatible(candidate):
            continue
        if same_work_introduced(projects, candidate["projects"]):
            same_work_blocks[str(candidate.get("strategy", "unknown"))] += 1
            admission["b249c_reinsertion"]["blocked"] += 1
            admission["b249c_reinsertion"]["strategies"] = dict(same_work_blocks)
            continue
        is_refinement = candidate.get("b239b_method") == "compact_generic_migration_overlap"
        if is_refinement:
            refinement_blocks["constructed"] += 1
        if reintroduced_sources(candidate["projects"]) or narrative_reintroduced(candidate['projects']) or general_reintroduced(candidate['projects']):
            if is_refinement: refinement_blocks["source_reintroduced"] += 1
            continue
        if full_pool and settings.get("allow_bullet_fusion") is True and introduced_conflicts(projects, candidate["projects"]):
            if is_refinement: refinement_blocks["introduced_conflict"] += 1
            continue
        if full_pool and settings.get("allow_bullet_fusion") is True and not candidate["gap_hits"] and overlap_regression(projects, candidate["projects"]):
            if is_refinement: refinement_blocks["legacy_overlap_regression"] += 1
            continue
        lost_pairs = losses(pair_scope, [r["draft_bullets"] for r in rows], [r["draft_bullets"] for r in candidate["projects"]["recommended_projects"]])
        if lost_pairs:
            pair_diagnostics["coverage_losses"] += 1
            continue
        if candidate["signature"] != initial_key:
            distinct.setdefault(candidate["signature"], candidate)
    # Defer only oversized estimates. Keep two lines of slack for wrap error,
    # and rescreen from actual PDF geometry when a neutral layout frees room.
    free = _geometry(fit)
    line_allowance = 2 + int(free // 10) if free is not None else None
    if full_pool and free is not None:
        # Existing native geometry is authoritative for the incumbent. The
        # estimate is still coarse; retain one line of exploration tolerance.
        from resume_builder.pdf_layout_geometry import measured_project_line_pitch
        pitch = measured_project_line_pitch(fit.get('layout_geometry')) or 12
        line_allowance = 1 + max(0, int(free // pitch))
    useful, deferred = [], []
    dominated_deferred = 0
    from tailoring.performance_b238_b241 import dominated_estimate
    for move in distinct.values():
        check()
        if full_pool and settings.get("allow_bullet_fusion") is True and dominated_estimate(move):
            dominated_deferred += 1
            deferred.append(move)
            continue
        if not move["gap_hits"] and not move.get("density_improvement"):
            continue
        if line_allowance is not None and move["layout_line_estimate_delta"] > line_allowance:
            deferred.append(move)
        else:
            useful.append(move)
    if useful or deferred:
        useful.extend(c for c in distinct.values() if not c["gap_hits"] and not c.get("density_improvement")
                      and c["layout_line_estimate_delta"] < 0)
    shortlisted = Counter(c["strategy"] for c in useful)
    membership = defaultdict(set)
    layout_deferred = set()
    for moves, is_deferred in ((useful, False), (deferred, True)):
        check()
        for move in moves:
            family = move["strategy"]
            for kind, single, multiple in (("skills", "skill_added", "skills_added"),
                                           ("bullets", "bullet_added", "bullets_added"),
                                           ("projects", "project_added", "")):
                values = move.get(multiple) or [move.get(single)]
                for value in values:
                    if value:
                        if is_deferred:
                            layout_deferred.add((kind, value))
                        else:
                            membership[kind, value].add(family)
            if move.get("project") and not is_deferred:
                membership["projects", move["project"]].add(family)
    for group in ("skills", "bullets", "projects"):
        check()
        for item in admission[group]:
            name = item.get("text") or item.get("title")
            families = sorted(membership[group, name])
            item["candidate_families"] = families
            item["shortlisted"] = bool(families)
            item["shortlist_reason"] = (
                "candidate_constructed" if families else
                item["admission"] if item["admission"] not in {"eligible", "eligible_substitution", "retained_project"}
                else "deferred_by_current_page_space_estimate" if (group, name) in layout_deferred
                else "no_current_requirement_gain_or_base_recovery_signal" if not item["hits"]
                else "no_move_within_constraints_or_combination_beam"
            )
    # Counts are per screening pass, not unique campaign-wide candidates.
    admission["b35_literal_fusion_counts"] = {
        stage: {kind: sum(c.get("b239b_method") == "literal_shared_clause_fusion"
                         and (c.get("strategy") == "merge_and_reinvest") == (kind == "reinvestment")
                         for c in rows)
                for kind in ("standalone", "reinvestment")}
        for stage, rows in (("constructed", raw), ("shortlisted", useful), ("deferred", deferred))
    }
    admission.update(constructed_candidate_count=len(raw), cheap_evaluation_count=len(raw),
                     duplicate_candidate_count=len(raw) - len(distinct), shortlisted_candidate_count=len(useful),
                     candidate_families=dict(shortlisted), combination_beam_width=BEAM_WIDTH,
                     layout_deferred_candidate_count=len(deferred), layout_line_allowance=line_allowance,
                     b241_dominated_estimates_deferred=dominated_deferred,
                     b2431_refinement_pipeline={**dict(refinement_blocks),
                         "shortlisted":sum(c.get("b239b_method")=="compact_generic_migration_overlap" for c in useful),
                         "deferred":sum(c.get("b239b_method")=="compact_generic_migration_overlap" for c in deferred)},
                     b243_quality_priority_shortlisted=sum(bool(c.get("b243_priority")) for c in useful),
                     b239_content_trials=content_trials,
                     b239_content_shortlisted=sum(bool(c.get("b239_content")) for c in useful),
                     b239g1_marginal_candidates_constructed=marginal_trials,
                     b239g1_marginal_candidates_shortlisted=sum(bool(c.get("b239g1_marginal")) for c in useful),
                     b239g1_marginal_candidates_deferred=sum(bool(c.get("b239g1_marginal")) for c in deferred),
                     b234_consolidation_candidates=sum(bool(c.get("b234_consolidation")) for c in consolidation_moves),
                     b235_canonical_trim_candidates=sum(c.get("strategy") == "remove_canonical_redundancy" for c in consolidation_moves),
                     b236a_narrative_diagnostics=narrative_diagnostics,
                     b239b2_compact_shortlisted=sum(str(c.get("b239b_method", "")).startswith("compact_") for c in useful),
                     b239b2_compact_deferred=sum(str(c.get("b239b_method", "")).startswith("compact_") for c in deferred),
                     b239b_narrative_diagnostics=b239b_diagnostics,
                     b239b_narrative_shortlisted=sum(bool(c.get("b239b_method")) for c in useful),
                     b239b_narrative_deferred=sum(bool(c.get("b239b_method")) for c in deferred),
                     b236a_narrative_shortlisted=sum(c.get("narrative_method") == "consolidate_lead_details" for c in useful),
                     candidate_space="complete_individual_pool_with_bounded_combinations")
    return finish(useful, admission)

