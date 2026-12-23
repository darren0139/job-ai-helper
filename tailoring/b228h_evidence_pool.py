"""Build the joint search pool from authenticated sources, before fit shortlists."""
from __future__ import annotations

from collections import Counter
from contextlib import nullcontext
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from analysis_stability import b229_recognition
from tailoring.combined_project_bullet_sources_v2_7 import source_bullet_records
from tailoring.document_grounded_analysis import represented_profile
from tailoring.joint_gap_campaign_b228d5 import HARD, RANK, _gap_hits, _key, _meta
from tailoring.project_section_tailor import build_project_candidate_pool
from tailoring.project_title_resolution_v1 import clean, full_title, mutually_resolve_project, parts, title_key
from tailoring.stable_tailoring_ranking import build_deterministic_skills_result


# Scope persistence to the data-activity matcher on substantial source bullets.
# Short skill labels and other cheap checks keep the existing evaluator memo.
_PERSISTENT_DATA_KINDS = frozenset({"integration", "etl", "pipeline", "pipeline_operations"})
_MIN_PERSISTENT_BULLET_CHARS = 120


def build_source_pool(*, base_path, base_sha256, resume_profile, evidence_items, evidence_cache=None, control=None):
    """Read the original DOCX and copy the caller's authorized frozen Library rows."""
    from copy import deepcopy
    from docx import Document
    from tailoring.phase9f_final_evidence_comparison_v2_4 import _read_exact_docx_bullets

    if control is not None:
        control.check()
    data = Path(base_path).read_bytes()
    if not base_sha256 or sha256(data).hexdigest() != base_sha256:
        raise ValueError("joint_selected_base_identity_mismatch")
    document = Document(BytesIO(data))
    paragraphs = [clean(p.text) for p in document.paragraphs if p.text.strip()]
    profile = represented_profile(resume_profile, "\n".join(paragraphs))
    limitations = []
    titles = [full_title(row) for row in resume_profile.get("projects", []) if isinstance(row, dict)]
    if titles:
        actual, reason = _read_exact_docx_bullets(BytesIO(data), titles, strict_layout=True)
        if not reason:
            originals = [row for row in resume_profile["projects"] if isinstance(row, dict)]
            profile["projects"] = [{**row, "bullets": actual[full_title(row)]}
                                   for row in originals]
        else:
            limitations.append("base_project_readback_used_literal_frozen_profile")
    headings = [i for i, line in enumerate(paragraphs) if line.casefold() in {"skills", "technical skills"}]
    if len(headings) == 1:
        skills = {}
        for line in paragraphs[headings[0] + 1:]:
            if line.casefold() in {"certifications", "additional information", "education", "experience", "work experience"}:
                break
            category, sep, text = line.partition(":")
            if not sep or not category.strip() or not text.strip():
                skills = {}
                break
            skills.setdefault(category.strip(), []).extend(item.strip() for item in text.split(",") if item.strip())
        if skills:
            profile["skills"] = skills
        else:
            limitations.append("base_skills_readback_used_literal_frozen_profile")
    else:
        limitations.append("base_skills_readback_used_literal_frozen_profile")
    library = deepcopy(evidence_items)
    return {
        "base_sha256": base_sha256,
        "base_profile": profile,
        "library": library,
        "projects": build_project_candidate_pool(resume_profile=profile, evidence_items=library,
                                                 evidence_cache=evidence_cache, base_sha256=base_sha256,
                                                 control=control),
        "limitations": limitations,
    }


def _scope_rows(analysis):
    return {
        row["requirement_id"]: row for row in analysis.get("canonical_requirements", [])
        if row.get("requirement_id") and row.get("score_eligible") is not False
        and row.get("evidence_eligible") is not False
    }


def screen_pool(pool, fit, normal, base, source_projects, settings, *, control=None):
    """Screen all authorized source rows. Potential coverage is a retrieval signal."""
    cache = settings.get("requirement_screening_cache")
    with cache.execution() if cache is not None else nullcontext():
        return _screen_pool(pool, fit, normal, base, source_projects, settings, cache, control)


def _screen_pool(pool, fit, normal, base, source_projects, settings, cache, control):
    projects = fit["tailored_projects_used"]
    skills = fit["tailored_skills_used"]
    current_rows = projects.get("recommended_projects", [])
    originals = source_projects.get("recommended_projects", [])
    full_pool = (settings.get("adaptive_skills_mode") == "full_pool_optimized"
                 or settings.get("final_density_restoration") is True)
    if full_pool:
        from tailoring.adaptive_skill_selection_v2 import full_pool_skill_identity
    else:
        full_pool_skill_identity = _key
    present_skills = {full_pool_skill_identity(item) for group in skills["skill_lines"] for item in group["items"]}
    present_bullets = {clean(text).casefold() for row in current_rows for text in row["draft_bullets"]}
    historical = {_key(item) for item in (skills.get("adaptive_fit_selection") or {}).get("restoration_eligible_skill_keys", [])}
    exclude_skills = {_key(item) for item in settings.get("excluded_skill_keys", [])}
    exclude_projects = {title_key(item) for item in settings.get("excluded_project_keys", [])}
    skill_lock = (settings.get("lock_skills") or settings.get("adaptive_skills_mode") == "manual"
                  or (skills.get("adaptive_fit_selection") or {}).get("mode") == "manual")
    project_lock = settings.get("lock_projects") or settings.get("adaptive_projects_mode") == "manual"
    allow_substitution = not project_lock and settings.get("allow_joint_project_substitution", True)
    normal_rows, base_rows = _scope_rows(normal), _scope_rows(base)
    def check():
        if control is not None:
            control.check()

    check()

    from tailoring.phase9f_scoring_policy_registry_v312b2190 import NATIVE_POLICY_ACTIVE
    from tailoring.technical_metadata_refresh_p3c2c2 import scope_rows, refresh_bullet
    technical_scope = scope_rows(normal) if NATIVE_POLICY_ACTIVE else {}
    lost = {
        rid for rid, row in base_rows.items() if rid in normal_rows
        and (RANK.get(row.get("match_label"), 0), row.get("evidence_strength", 0))
        > (RANK.get(normal_rows[rid].get("match_label"), 0), normal_rows[rid].get("evidence_strength", 0))
    }
    base_witnesses = {
        rid: {clean(ev.get("text")).casefold() for ev in base_rows[rid].get("evidence", [])}
        for rid in lost
    }
    skill_result = build_deterministic_skills_result(
        raw_result={}, resume_profile=pool["base_profile"], evidence_items=pool["library"],
        stable_analysis=normal, selected_projects_result=projects,
    )
    ranked = skill_result["deterministic_skill_ranking"]
    if full_pool:
        from tailoring.skill_project_support import reconcile_skill_project_support
        from tailoring.skill_selection_relevance import recognize_skill_relevance

        ranked = recognize_skill_relevance(reconcile_skill_project_support(skill_result, projects), normal)
    # Current native rules own scoped skill matches. Historical lists are audit data.
    ranked_by_key = {_key(row["skill"]): row for row in ranked}

    from tailoring.performance_b238_b241 import evaluate_native_hint, json_bytes, native_hint, native_hint_memo
    from tailoring.phase9f_scoring_policy_registry_v312b2190 import DEFAULT_NATIVE_SCORER, NATIVE_POLICY_ACTIVE
    # Serialize each exact row once per frontier, not once per bullet/skill.
    serialized_rows = {}
    persist_rows = {}
    for rid,row in normal_rows.items():
        check()
        try:
            serialized_rows[rid] = json_bytes(row)
        except (ValueError,TypeError,OverflowError):
            pass
        else:
            if cache is not None and row.get("b229_context_version"):
                spec = b229_recognition.requirement(row)
                if spec and spec.kind in _PERSISTENT_DATA_KINDS:
                    persist_rows[rid] = sha256(serialized_rows[rid]).hexdigest()
    cache_before = native_hint.cache_info()

    @native_hint_memo
    def persistent_hint(rid, evidence_key, text, experience, base_sha256, project_label, record_id):
        args = serialized_rows[rid], text, experience, DEFAULT_NATIVE_SCORER, NATIVE_POLICY_ACTIVE
        return cache.evaluate(persist_rows[rid], evidence_key, text, experience,
                              DEFAULT_NATIVE_SCORER, NATIVE_POLICY_ACTIVE,
                              lambda: evaluate_native_hint(*args), control=control,
                              jd_sha256=settings.get("evidence_cache_jd_sha256"),
                              base_sha256=base_sha256, label=project_label, record_id=record_id)

    def potential(text, signals, *, experience, evidence_key=None, base_sha256=None, project_label=None, record_id=None):
        hits = {}
        for rid, row in normal_rows.items():
            check()
            if rid in serialized_rows:
                if evidence_key is not None and rid in persist_rows:
                    recognized, hint = persistent_hint(
                        rid, evidence_key, text, experience, base_sha256, project_label, record_id)
                else:
                    recognized, hint = native_hint(serialized_rows[rid], text, experience,
                                                   DEFAULT_NATIVE_SCORER, NATIVE_POLICY_ACTIVE)
                native_match = hint
                if recognized and native_match[0] == "none":
                    continue
            else:
                from tailoring.technical_evidence_linking_p3c2c1 import evaluate as technical_evaluate
                technical = technical_evaluate(row, text, experience=experience) if NATIVE_POLICY_ACTIVE else None
                if technical is not None:
                    if technical[0] == "none":
                        continue
                    native_match = technical
                else:
                    scoped = b229_recognition.evidence_requirement(row)
                    native_match = b229_recognition.evaluate(scoped, text, experience=experience)
            label = (native_match or (signals.get(rid),))[0]
            restore = rid in lost and (
                clean(text).casefold() in base_witnesses[rid]
                or bool(native_match and RANK[native_match[0]] >= RANK.get(base_rows[rid].get("match_label"), 0))
            )
            if restore or RANK.get(label, 0) > RANK.get(row.get("match_label"), 0):
                hits[rid] = {
                    "requirement_id": rid, "importance": row["importance"], "restores_base": restore,
                    "reason": "literal_base_witness" if restore and clean(text).casefold() in base_witnesses[rid]
                    else native_match[1] if native_match else "retrieval_signal",
                    "proposed_label": label,
                }
        return list(hits.values())

    skill_rows = []
    seen_identities = set()
    for row in ranked:
        check()
        key, text = _key(row["skill"]), row["skill"]
        signals = {hit["requirement_id"]: hit["match_label"] for hit in row.get("requirement_match_details", [])}
        hits = potential(text, signals, experience=False)
        identity = full_pool_skill_identity(text)
        reason = ("user_excluded" if key in exclude_skills else "skills_locked" if skill_lock
                  else "equivalent_alias" if full_pool and identity in seen_identities
                  else "already_visible" if identity in present_skills else "eligible")
        if reason in {"already_visible", "eligible"}:
            seen_identities.add(identity)
        skill_rows.append({"key": key, "text": text, "category": row["category"],
                           "sources": row["skill_sources"], "selected_project_support": row["selected_project_support"],
                           "previously_shortlisted": key in historical, "hits": hits, "admission": reason,
                           "selection_relevance_band": row.get("selection_relevance_band"),
                           "selection_associations": row.get("selection_requirement_associations", []),
                           "relevance_classification": row.get("relevance_classification"),
                           "priority": row.get("deterministic_priority_score"),
                           "priority_components": row.get("priority_components"),
                           "project_evidence": row.get("supporting_project_evidence", [])})

    for old in skills.get("deterministic_skill_ranking", []):
        if not old.get("skill"):
            continue
        key = _key(old["skill"])
        if key not in ranked_by_key:
            skill_rows.append({"key": key, "text": old["skill"], "category": old.get("category"),
                               "sources": old.get("skill_sources", []), "previously_shortlisted": key in historical,
                               "hits": [], "admission": "not_in_authenticated_current_sources"})

    bullet_rows, project_rows = [], []
    for source in pool["projects"]:
        check()
        existing, _ = mutually_resolve_project(source, pool["projects"], current_rows)
        original, _ = mutually_resolve_project(source, pool["projects"], originals)
        title = full_title(source)
        reason = ("user_excluded" if title_key(title) in exclude_projects else "projects_locked" if project_lock
                  else "retained_project" if existing else "eligible_substitution" if allow_substitution
                  else "project_substitution_disabled")
        evidence = source_bullet_records(source)
        # An ambiguous title may not produce a second output project by appearing
        # under a different alias of an incumbent project.
        if not existing and reason == "eligible_substitution":
            if any(parts(full_title(row))[0] == parts(title)[0] for row in current_rows):
                reason = "ambiguous_project_ownership"
        info = {"title": title, "admission": reason, "source_bullets": len(evidence), "hits": []}
        project_rows.append(info)
        old_metadata = _meta(original) if original else {}
        old_metadata = old_metadata or {}
        library_owners = []
        if persist_rows and not project_lock and reason != "user_excluded" and source.get("evidence_library_evidence"):
            stem = parts(title)[0]
            library_owners = [row for row in pool["library"]
                              if str(row.get("category", "")).strip().casefold() == "project"
                              and parts(full_title(row))[0] == stem]
        for item in evidence:
            check()
            text = item["text"]
            meta = old_metadata.get(text, {})
            if technical_scope:
                meta = refresh_bullet(text, meta, technical_scope,
                                      original.get("requirement_matches", []) if original else [])
            signals = {hit["requirement_id"]: "direct" for hit in _gap_hits(text, meta, normal_rows.values())}
            evidence_key = None
            record_id = None
            if (persist_rows and len(text) >= _MIN_PERSISTENT_BULLET_CHARS
                    and not project_lock and reason != "user_excluded"
                    and ("library" not in item["sources"] or library_owners)):
                # Exact source provenance, computed once for the bullet. Admission
                # and recovery still use the current fitted slate and settings.
                owners = [source.get("resume_evidence") if "base" in item["sources"] else None,
                          library_owners if "library" in item["sources"] else None]
                try:
                    evidence_key = sha256(json_bytes([
                        title, item, owners, pool.get("base_sha256") if "base" in item["sources"] else None,
                    ])).hexdigest()
                    # Record only a single exact Library dependency included in the key.
                    if owners[1] and len(owners[1]) == 1 and type(owners[1][0].get("id")) is int:
                        record_id = str(owners[1][0]["id"])
                except (TypeError, ValueError, OverflowError):
                    pass
            hits = potential(text, signals, experience=True, evidence_key=evidence_key,
                             base_sha256=pool.get("base_sha256") if "base" in item["sources"] else None,
                             project_label=title[:256], record_id=record_id)
            info["hits"].extend(hit for hit in hits if hit not in info["hits"])
            admission = reason if reason not in {"retained_project", "eligible_substitution"} else (
                "already_visible" if clean(text).casefold() in present_bullets else "eligible")
            bullet_rows.append({
                **item, "project": title, "current_project": full_title(existing) if existing else None,
                "hits": hits, "admission": admission, "previously_shortlisted": text in old_metadata,
                "metadata": meta,
            })

    def count(rows):
        statuses = Counter(row["admission"] for row in rows)
        return {"total": len(rows), "by_admission": dict(statuses),
                "eligible_for_addition": statuses["eligible"] + statuses["eligible_substitution"],
                "with_coverage_potential": sum(bool(row.get("hits")) for row in rows)}

    return {
        "skills": skill_rows, "bullets": bullet_rows, "projects": project_rows,
        "counts": {"skills": count(skill_rows), "bullets": count(bullet_rows), "projects": count(project_rows)},
        "base_recovery_requirement_ids": sorted(lost),
        "base_recoverable_requirement_ids": sorted({
            hit["requirement_id"] for item in [*skill_rows, *bullet_rows] if item["admission"] == "eligible"
            for hit in item["hits"] if hit["restores_base"]
        }),
        "limitations": pool.get("limitations", []),
        "b241_screening_hint_cache": {
            "hits": native_hint.cache_info().hits - cache_before.hits,
            "misses": native_hint.cache_info().misses - cache_before.misses,
            "scope": "exact_row_process_local",
            **({"requirement_screening": {**cache.receipt(),
                "evaluator_memo_hits": persistent_hint.cache_info().hits,
                "evaluator_memo_misses": persistent_hint.cache_info().misses}}
               if cache is not None else {}),
        },
    }, ranked_by_key

