"""V3.9 automatic, auditable same-work deduplication BEFORE the actual DOCX fit.

Applies to fresh fits, never edits historical files.  This is a wording-selection
policy (not a native score verdict); the ordinary fitter and Phase 8 subsequently
score the actual saved DOCX. Specific achievements can match within a single
source. Broader activity matches remain candidates for authenticated consolidation.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from itertools import combinations
from pathlib import Path
from typing import Any

from tailoring.phase9f_bullet_redundancy import (
    VERSION as RELATIONSHIP_VERSION,
    achievement_detail,
    achievement_relationship,
    preserves_achievement,
    compare_project_bullets,
    repeated_achievements,
    same_achievement,
    partial_overlap,
)

VERSION = 'phase9f-v39-pre-fit-dedupe-v4+' + RELATIONSHIP_VERSION
SUPPORTED_RECEIPT_VERSIONS = {VERSION, 'phase9f-v39-pre-fit-dedupe-v1',
                              'phase9f-v39-pre-fit-dedupe-v2', 'phase9f-v39-pre-fit-dedupe-v3',
                              'phase9f-v39-pre-fit-dedupe-v4+project-achievement-relationships-v2',
                              'phase9f-v39-pre-fit-dedupe-v4+project-achievement-relationships-v3',
                              'phase9f-v39-pre-fit-dedupe-v4+project-achievement-relationships-v4',
                              'phase9f-v39-pre-fit-dedupe-v4+project-achievement-relationships-v5',
                              'phase9f-v39-pre-fit-dedupe-v4+project-achievement-relationships-v6',
                              'phase9f-v39-pre-fit-dedupe-v4+project-achievement-relationships-v7'}


def _key(value: Any) -> str:
    return ' '.join(str(value or '').split()).casefold()


def _source_name(tags: Any) -> list[str]:
    out = set()
    for tag in tags if isinstance(tags, (list, tuple, set)) else []:
        label = _key(tag)
        if label in ('base', 'selected base', 'base resume', 'resume'):
            out.add('Base Resume')
        if label in ('library', 'evidence library', 'evidence_library'):
            out.add('Evidence Library')
        if label in ('master', 'master resume', 'master résumé', 'master snapshot'):
            out.add('Master Resume')
        if label in ('blueprint', 'global blueprint', 'resume blueprint'):
            out.add('Blueprint')
        if label in ('generated', 'rewrite', 'synthesis', 'rewritten'):
            out.add('Generated Wording')
    return sorted(out)


def _metadata(project: dict[str, Any], bullets: list[str], *, native_trial: bool = False) -> list[dict[str, Any]]:
    choices = {}
    identities = {}
    for item in project.get('bullet_decision_receipts') or []:
        if isinstance(item, dict) and item.get('bullet'):
            key = _key(item['bullet'])
            choices.setdefault(key, set()).update(_source_name(item.get('sources')))
            if item.get('bullet_id'):
                identities.setdefault(key, set()).add(str(item['bullet_id']))
    originals = project.get('selected_blueprint_bullets') or []
    labels = project.get('selected_bullet_sources') or []
    if isinstance(originals, list) and isinstance(labels, list) and len(originals) == len(labels):
        for text, sources in zip(originals, labels):
            choices.setdefault(_key(text), set()).update(_source_name(sources))
    for item in project.get('evidence_records') or []:
        if isinstance(item, dict) and item.get('text'):
            source = item.get('source')
            choices.setdefault(_key(item['text']), set()).update(
                _source_name(source if isinstance(source, (list, tuple, set)) else [source])
            )
    scores = {}
    for item in project.get('bullet_evidence_priorities') or []:
        if not isinstance(item, dict) or not item.get('bullet_text'):
            continue
        key = _key(item['bullet_text'])
        if key in scores: continue
        try:
            points = float(item.get('evidence_value') or 0.0)
            if not (-1e9 < points < 1e9): points = 0.0
        except (TypeError, ValueError, OverflowError):
            points = 0.0
        protected_ids = set(item.get('protected_requirement_ids') or [])
        protected = bool(item.get('protect_during_fitting'))
        if native_trial and protected_ids:
            frozen_only = {rid for rid, origin in (item.get('b249b_protection_attribution') or {}).items()
                           if origin == 'frozen_base_only'}
            protected_ids -= frozen_only
            protected = protected and bool(protected_ids or item.get('lead_first_policy_version')
                                           or item.get('unique_required_core_count'))
        scores[key] = {
            'saved_evidence_points': round(max(0.0, points), 6),
            'unique_required_core_count': max(0, int(item.get('unique_required_core_count') or 0)),
            'supported_requirement_count': len(item.get('supported_requirement_ids') or []),
            'requirement_ids': set(item.get('supported_requirement_ids') or [])
            | protected_ids,
            'protected': protected,
        }
    rows = []
    for index, text in enumerate(bullets):
        key = _key(text)
        rows.append({'index': index, 'text': text, 'sources': sorted(choices.get(key, ())),
                     'source_bullet_ids': sorted(identities.get(key, ())),
                     **scores.get(key, {'saved_evidence_points': None,
                                         'unique_required_core_count': 0,
                                         'supported_requirement_count': 0,
                                         'requirement_ids': set(),
                                         'protected': False})})
    return rows


def _rank(row: dict[str, Any]) -> tuple:
    # Strong protected native/fitter evidence is preferred; only *recorded*
    # JD-related points take part.  Library is a stable tie break, NOT a score.
    return (int(row['protected']), row['unique_required_core_count'],
            float(row['saved_evidence_points'] or 0.0), row['supported_requirement_count'],
            achievement_detail(row['text']), int('Evidence Library' in row['sources']), -row['index'])


def _same_work(a: dict, b: dict, classification=None) -> tuple[bool, str]:
    relationship = classification(a, b) if classification is not None else None
    confirmed = (same_achievement(a['text'], b['text']) if relationship is None else
                 relationship in {'equivalent', 'left_subsumes', 'right_subsumes'})
    if not confirmed:
        return False, 'unconfirmed'
    return True, compare_project_bullets(a['text'], b['text'], confirmed_relationship=relationship)['status']


def _preserves_evidence(kept: dict, removed: dict) -> bool:
    if _key(kept['text']) == _key(removed['text']):
        return True
    return (removed['requirement_ids'] <= kept['requirement_ids']
            and kept['unique_required_core_count'] >= removed['unique_required_core_count']
            and (kept['protected'] or not removed['protected'])
            and achievement_detail(kept['text']) >= achievement_detail(removed['text']))


def dedupe_prepared_projects(
    payload: dict[str, Any], *, enabled: bool = True, native_trial: bool = False,
    relationship_cache=None, base_sha256: str | None = None, control=None,
) -> dict[str, Any]:
    """Copy and remove confidently overlapping *prepared* draft bullets.

    This runs in prepare_fitting_input_snapshot, before the fitter freezes its
    prepared-state hash. Only the copied prepared payload changes. This policy
    intentionally does NOT require a projected native increase; native Phase 8
    measures the actual resulting DOCX later. Removed/kept facts are logged.
    """
    if not isinstance(payload, dict):
        return payload
    out = deepcopy(payload)
    projects = out.get('recommended_projects')
    receipt = {'version': VERSION, 'status': 'not_applicable',
               'policy': 'automatic_project_same_work_before_fit',
               'note': ('Saved JD evidence points rank wording candidates. They are not native '
                        'Job Match points; Phase 8 must score the actual fitted document.'),
               'removals': [], 'unresolved': [], 'project_scores': []}
    if not isinstance(projects, list):
        receipt['status'] = 'no_project_list'
    else:
        receipt['status'] = 'checked_no_duplicates'
        for project in projects:
            if not isinstance(project, dict):
                continue
            title = str(project.get('display_title') or project.get('title') or 'Project').strip()
            bullets = project.get('draft_bullets')
            if not isinstance(bullets, list) or not all(isinstance(b, str) and b.strip() for b in bullets):
                receipt['project_scores'].append({'project': title, 'status': 'invalid_draft_bullets'})
                continue
            rows = _metadata(project, bullets, native_trial=native_trial)
            project_context = {key: project[key] for key in (
                'project_id', 'title', 'subtitle', 'display_title', 'period', 'canonical_tools'
            ) if key in project}

            def classification(left, right):
                if control is not None:
                    control.check()
                evidence = [{key: row[key] for key in ('text', 'sources', 'source_bullet_ids')}
                            for row in (left, right)]
                # Bind the source artifact for Base wording. Unknown provenance
                # stays on the authoritative uncached path.
                context = dict(project_context)
                if any('Base Resume' in row['sources'] for row in evidence):
                    context['base_sha256'] = base_sha256
                if (relationship_cache is None
                        or not all(row['source_bullet_ids'] or row['sources'] for row in evidence)
                        or ('base_sha256' in context and not base_sha256)):
                    return achievement_relationship(left['text'], right['text'])
                return relationship_cache.compare(*evidence, project=context, control=control)

            cached_classification = classification if relationship_cache is not None else None
            keep = set(range(len(rows)))
            for a in range(len(rows)):
                for b in range(a + 1, len(rows)):
                    if a not in keep or b not in keep:
                        continue
                    conflict, reason = _same_work(rows[a], rows[b], cached_classification)
                    if not conflict or not enabled:
                        continue
                    retained, removed = (a, b) if _rank(rows[a]) >= _rank(rows[b]) else (b, a)
                    def safe(kept, gone):
                        return (_preserves_evidence(kept, gone)
                                and (preserves_achievement(kept['text'], gone['text']) if cached_classification is None
                                     else classification(kept, gone) in {'equivalent', 'left_subsumes'}))
                    if not safe(rows[retained], rows[removed]):
                        retained, removed = removed, retained
                        if not safe(rows[retained], rows[removed]):
                            continue
                    keep.remove(removed)
                    kept, gone = rows[retained], rows[removed]
                    explanation = ('Greater recorded JD evidence / protection rank' if
                                   _rank(kept)[:4] != _rank(gone)[:4]
                                   else 'Retained specific achievement details, then used source and order as tie breakers')
                    removal = {
                        'project': title, 'removed': gone['text'], 'retained': kept['text'],
                        'removed_sources': gone['sources'], 'retained_sources': kept['sources'],
                        'removed_source_bullet_ids': gone['source_bullet_ids'],
                        'retained_source_bullet_ids': kept['source_bullet_ids'],
                        'removed_saved_evidence_points': gone['saved_evidence_points'],
                        'retained_saved_evidence_points': kept['saved_evidence_points'],
                        'match_reason': reason, 'selection_reason': explanation,
                        'relationship': classification(kept, gone),
                        'recorded_at_stage': 'pre_fitting',
                    }
                    receipt['removals'].append(removal)
                    # Keep each exact original attached to its own source label
                    # and ID. The retained wording gains no new source claim.
                    project.setdefault('achievement_source_alternatives', []).append(deepcopy(removal))
            survivors = [rows[i] for i in range(len(rows)) if i in keep]
            if len(survivors) != len(rows):
                from resume_builder.evidence_aware_fitting import remove_project_bullet

                compact = project.get('compact_bullets')
                for index in sorted(set(range(len(rows))) - keep, reverse=True):
                    remove_project_bullet(project, bullet_index=index)
                project['compact_bullets'] = (
                    [compact[i] for i in sorted(keep)] if isinstance(compact, list) and len(compact) == len(rows) else []
                )
            for first, second in combinations(survivors, 2):
                conflict, reason = _same_work(first, second, cached_classification)
                if conflict:
                    receipt['unresolved'].append({
                        'project': title, 'bullets': [first['text'], second['text']],
                        'relationship': classification(first, second),
                        'reason': reason, 'disposition': ('retained_for_evidence_preservation'
                                                          if enabled else 'explicit_or_exact_render_lock'),
                    })
            receipt['project_scores'].append({
                'project': title, 'status': 'checked', 'prepared_bullet_count': len(survivors),
                'bullets': [{'text': row['text'],
                             'saved_evidence_points': row['saved_evidence_points'],
                             'source': row['sources']} for row in survivors]
            })
        if not enabled:
            receipt['status'] = 'projects_locked'
        elif receipt['unresolved']:
            receipt['status'] = 'unresolved_duplicates'
        elif receipt['removals']:
            receipt['status'] = 'removed_before_fit'
    out['_v39_auto_dedupe'] = receipt
    return out


def repair_fitted_projects(fit, *, prepared_projects, locked, render, verify,
                           allow_consolidation=True, bonus=None):
    """Try at most three replacements to resolve actual duplicates and preserve selected details."""
    from tailoring.b228_base_preservation import compare_native_evidence
    from tailoring.final_uniqueness_b249d import audit_fit
    from tailoring.optimizer_consolidation_b234 import propose_project_consolidations
    from tailoring.phase9f_v361_approval_floor import assess_phase9f_approval_floor
    from tailoring.project_narrative_b239b import component_floors
    from tailoring.project_title_resolution_v1 import full_title

    audit = audit_fit(fit)
    decision = {"status": audit["status"], "actual": audit, "trials": []}
    if locked or fit.get("fit_one_page") is not True or audit["status"] not in {"checked", "confirmed_duplicates"}:
        if audit["status"] == "confirmed_duplicates" and locked:
            decision["status"] = "unresolved_projects_locked"
            decision["correction"] = "requires_separate_project_edit_or_unlocked_fit"
        return fit, decision

    incumbent = fit.get("tailored_projects_used") or {}
    source = {}
    for key in ("recommended_projects", "adaptive_fit_original_projects"):
        for row in (prepared_projects or {}).get(key, []):
            source.setdefault(full_title(row), []).append(row)
    affected = {item["project"] for item in audit["confirmed"]}
    detail_projects = set()
    expanded = deepcopy(incumbent)
    for i, row in enumerate(expanded.get("recommended_projects", [])):
        name = full_title(row)
        visible = set(row["draft_bullets"])
        originals = [
            option for option in source.get(name, [])
            if visible <= set(option.get("draft_bullets", []))
        ]
        if not originals:
            continue
        alternative = max(originals, key=lambda option: len(option["draft_bullets"]))
        original = set(alternative["draft_bullets"])
        related = {extra for extra in original - visible
                   if any(partial_overlap(text, extra) == "enemy_navigation" for text in visible)}
        if not related or (not allow_consolidation and name not in affected):
            continue
        detail_projects.add(name)
        from resume_builder.evidence_aware_fitting import remove_project_bullet

        restored = deepcopy(alternative)
        for index in reversed(range(len(restored["draft_bullets"]))):
            if restored["draft_bullets"][index] not in visible | related:
                remove_project_bullet(restored, bullet_index=index)
        restored["compact_bullets"] = []
        expanded["recommended_projects"][i] = restored

    if not (affected or detail_projects):
        return fit, decision
    detailed = dedupe_prepared_projects(expanded, native_trial=True)
    alternatives = [("preserve_project_details", detailed)] if affected else []
    if allow_consolidation:
        consolidated = deepcopy(detailed)
        replaced = False
        for i, row in enumerate(consolidated.get("recommended_projects", [])):
            if full_title(row) not in affected | detail_projects:
                continue
            texts = row.get("draft_bullets") or []
            rows = _metadata(row, texts)
            eligible = {r["text"] for r in rows if r["sources"]}
            candidate = next(((variant, proof) for variant, proof in propose_project_consolidations(row, eligible)
                              if proof.get("shared_activity") == "enemy_navigation"), None)
            if candidate:
                consolidated["recommended_projects"][i] = candidate[0]
                replaced = True
        if replaced:
            alternatives.append(("consolidate_project_details", consolidated))
    if affected:
        alternatives.append(("retain_printed_unique_claims", dedupe_prepared_projects(incumbent, native_trial=True)))

    tried = set()
    before = None
    for strategy, proposal in alternatives:
        prefit = proposal["_v39_auto_dedupe"]
        key = tuple(tuple(row["draft_bullets"]) for row in proposal.get("recommended_projects", []))
        if (affected and not prefit["removals"]) or prefit["unresolved"] or key in tried:
            continue
        tried.add(key)
        trial = {"strategy": strategy, "status": "unverified", "removals": prefit["removals"]}
        decision["trials"].append(trial)
        try:
            if before is None:
                verification, before_jd = verify(fit)
                if verification.get("comparison_valid") is not True:
                    raise ValueError("Incumbent canonical comparison unavailable")
                before = verification
            candidate = render(proposal, fit["tailored_skills_used"], fit["project_header_layout_used"])
            actual = audit_fit(candidate)
            trial["audit_status"] = actual["status"]
            trial["page_count"] = candidate.get("page_count")
            if actual["status"] != "checked" or candidate.get("page_count") != 1:
                raise ValueError("Repair did not verify uniqueness on one page")
            verified, after_jd = verify(candidate)
            floor = assess_phase9f_approval_floor(
                verified, generation_id=fit["generation_id"], docx_sha256=actual["document_sha256"],
            )
            if not floor["ready"]:
                raise ValueError(floor["reason"])
            if (verified.get("application_id") != before.get("application_id")
                    or candidate.get("generation_id") != fit["generation_id"]
                    or before_jd != after_jd):
                raise ValueError("Repair did not preserve application, generation and JD identity")
            if bonus is not None:
                from tailoring.phase9f_native_bonus_v312b220 import preserves_native_bonus

                before_bonus = bonus(before, fit, before_jd)
                after_bonus = bonus(verified, candidate, after_jd)
                if not preserves_native_bonus(before_bonus, after_bonus):
                    raise ValueError("Repair native bonus floor was not verified")
                trial["native_bonus_lanes"] = after_bonus["lanes"]
            prior = before["after_stable_analysis"]
            after = verified["after_stable_analysis"]
            comparison = compare_native_evidence(prior, after)
            trial["native_comparison"] = comparison
            component_loss = component_floors(prior, prior, after)
            if comparison["status"] not in {"equivalent", "improved"} or component_loss:
                raise ValueError(component_loss or comparison["reason"])
            candidate["v39_auto_dedupe"] = deepcopy(prefit)
            candidate["v39_auto_dedupe"]["verified_native_repair"] = True
            trial["status"] = "verified"
            status = "verified_repair" if affected else "verified_detail_preservation"
            return candidate, {**decision, "status": status, "actual": actual, "before": audit}
        except (KeyError, OSError, RuntimeError, TypeError, ValueError) as exc:
            trial["reason"] = str(exc)
    return fit, {**decision, "status": "unresolved_duplicates" if affected else "checked"}


def verify_saved_fit_removals(fit: dict[str, Any], *, repo_root: Path,
                               application_id: int) -> dict[str, Any]:
    """Verify readback of exact saved DOCX; never infer success from proposal."""
    receipt = fit.get('v39_auto_dedupe') if isinstance(fit, dict) else None
    if not isinstance(receipt, dict) or receipt.get('version') not in SUPPORTED_RECEIPT_VERSIONS:
        return {'status': 'unavailable', 'reason': 'No V3.9 pre-fit receipt'}
    if fit.get('fit_one_page') is not True:
        return {'status': 'unverified', 'reason': 'Fitted one-page receipt is missing', 'receipt': receipt}
    from tailoring.phase9f_final_evidence_comparison_v2_4 import _docx_path, _read_exact_docx_bullets
    path, reason = _docx_path(fit, Path(repo_root), int(application_id))
    if path is None:
        return {'status': 'unverified', 'reason': reason, 'receipt': receipt}
    projects = (fit.get('tailored_projects_used') or {}).get('recommended_projects') or []
    names = [str(p.get('display_title') or p.get('title') or '') for p in projects]
    names = [name for name in names if name] or [
        p['project'] for p in receipt.get('project_scores') or [] if p.get('status') == 'checked'
    ]
    try:
        content = path.read_bytes()
    except OSError:
        return {'status': 'unverified', 'reason': 'Fitted DOCX is unreadable', 'receipt': receipt}
    digest = sha256(content).hexdigest()
    expected_digest = fit.get('docx_sha256') or (fit.get('portfolio_quality_b1_final_audit') or {}).get('docx_sha256')
    if expected_digest and expected_digest != digest:
        return {'status': 'unverified', 'reason': 'Fitted DOCX identity changed', 'receipt': receipt}
    if not names:
        return {'status': 'verified_no_project_scores', 'receipt': receipt, 'docx_sha256': digest}
    actual, reason = _read_exact_docx_bullets(BytesIO(content), names, present_only=True)
    if reason or (projects and set(actual) != set(names)):
        return {'status': 'unverified', 'reason': reason or 'Fitted project headings differ', 'receipt': receipt}
    remaining = [
        {'project': name, 'wordings': list(pair)}
        for name, bullets in actual.items()
        for pair in repeated_achievements(bullets)
    ]
    overlaps = [
        {'project': name, 'wordings': [a, b], 'shared_activity': partial_overlap(a, b)}
        for name, bullets in actual.items() for a, b in combinations(bullets, 2)
        if partial_overlap(a, b)
    ]
    from tailoring.optimizer_consolidation_b234 import PROOF, _proof_valid
    consolidations = []
    for project in projects:
        name = str(project.get('display_title') or project.get('title') or '')
        texts = actual.get(name, [])
        for proof in project.get(PROOF, []):
            consolidations.append({**proof, 'project': name,
                                   'present_in_exact_docx': _proof_valid(proof, texts)})
    keys = {name: {_key(b) for b in bullets} for name, bullets in actual.items()}
    checked = []
    for item in receipt.get('removals') or []:
        project = item['project']
        removed_key = _key(item['removed'])
        if removed_key == _key(item['retained']):
            removed_absent = sum(_key(text) == removed_key for text in actual.get(project, [])) == 1
        else:
            removed_absent = removed_key not in keys.get(project, set())
        retained_present = (_key(item['retained']) in keys.get(project, set())
                            or any(proof['project'] == project and proof['present_in_exact_docx']
                                   and item['retained'] in proof.get('sources', [])
                                   for proof in consolidations))
        checked.append({**item, 'removed_absent_from_docx': removed_absent,
                        'retained_present_in_docx': retained_present,
                        'verified': removed_absent and retained_present})
    from tailoring.canonical_achievement_b235 import covered_pairs
    canonical_overlaps = [{'project': name, 'canonical': a, 'alternative': b}
                          for name, texts in actual.items() for a,b in covered_pairs(texts)]
    return {'status': 'verified' if not remaining and not canonical_overlaps and all(row['verified'] for row in checked) else 'partial',
            'b235_canonical_overlaps': canonical_overlaps,
            'b234_consolidations': consolidations,
            'remaining_achievements': remaining, 'partial_overlaps': overlaps,
            'removals': checked, 'receipt': receipt,
            'docx_sha256': digest,
            'actual_project_bullets': actual}


def render_v39_dedupe_receipt(st: Any, *, fit_result: Any, repo_root: Path,
                               application_id: int) -> None:
    """Read-only status beside the real fitted DOCX; no approval or DB changes."""
    if not isinstance(fit_result, dict) or not isinstance(fit_result.get('v39_auto_dedupe'), dict):
        return
    receipt = fit_result['v39_auto_dedupe']
    with st.expander('Automatic deduplication — actual fitted résumé', expanded=False):
        result = verify_saved_fit_removals(fit_result, repo_root=repo_root,
                                           application_id=application_id)
        if result['status'] == 'unverified':
            st.warning('Deduplication document verification unavailable: ' + result.get('reason', ''))
        elif result['status'] == 'partial':
            st.warning('The actual DOCX contains a repeated achievement or differs from the pre-fit removals.')
            for pair in result.get('remaining_achievements', []):
                st.write(pair['project'] + ' · ' + ' / '.join(pair['wordings']))
        elif result['status'] == 'verified':
            st.success(str(len(result['removals'])) + ' pre-fit duplicate(s) removed and verified in the actual DOCX.')
        else:
            st.caption('No qualifying same-work bullets were removed in this fit.')
        if receipt.get('status') == 'projects_locked':
            st.info('Projects were frozen for this render (user lock or exact candidate verification); pre-fit rewriting was skipped for this render only.')
        for pair in result.get('b235_canonical_overlaps', []):
            st.warning('Consolidated wording and related alternative both printed: ' + pair['project'])
            st.write(pair['alternative'])
        for decision in result.get('b234_consolidations', []):
            st.caption(('Automatic consolidation present in actual DOCX: ' if decision['present_in_exact_docx']
                        else 'Consolidation no longer present in actual DOCX: ') + decision['project'])
            st.write(decision['retained'])
        for pair in result.get('partial_overlaps', []):
            st.caption('Overlapping work retained for evidence review: ' + pair['project'] + ' · ' + pair['shared_activity'])
            st.write(' / '.join(pair['wordings']))
        for row in result.get('removals') or receipt.get('removals') or []:
            st.write('**Project:** ' + row['project'])
            st.write('Removed: ' + row['removed'])
            st.write('Kept: ' + row['retained'])
            st.caption('Saved JD evidence points · removed ' + str(row.get('removed_saved_evidence_points')) +
                       ' · kept ' + str(row.get('retained_saved_evidence_points')) +
                       '. ' + row['selection_reason'])
        if result.get('actual_project_bullets'):
            for project, bullets in result['actual_project_bullets'].items():
                st.write('**Final DOCX · ' + project + '**')
                scores = { _key(item['text']): item['saved_evidence_points']
                           for info in receipt.get('project_scores') or []
                           if info.get('project') == project
                           for item in info.get('bullets') or [] }
                for text in bullets:
                    points = scores.get(_key(text))
                    st.caption('JD evidence points: ' + (str(points) if points is not None else 'unavailable') + ' · ' + text)
        st.caption('Scores are saved bullet evidence points, not native per-bullet Job Match. '
                   'The normal Phase 8 result scores this exact final DOCX.')
