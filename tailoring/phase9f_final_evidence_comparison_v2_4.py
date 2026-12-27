"""Read-only Phase 8 final-fitted-DOCX bullet audit, scoped to confirmed Phase 9F sources.

This is a source/retention audit, NOT an optimizer or a proof of globally best
bullets. It never modifies DOCX, evidence, scoring, or SQLite.
"""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
from zipfile import BadZipFile
from typing import Any


def _txt(value: Any) -> str:
    return " ".join(str(value or "").split())


def _key(value: Any) -> str:
    return _txt(value).casefold()


def _docx_path(fit: dict[str, Any], root: Path, application_id: int) -> tuple[Path | None, str]:
    raw = str(fit.get("docx_path") or "").strip()
    if not raw:
        return None, "Saved fitted DOCX path is absent."
    root = root.resolve()
    path = Path(raw)
    if not path.is_absolute():
        path = root / path
    path = path.resolve()
    try:
        path.relative_to((root / "outputs" / "tailored_resumes").resolve())
    except ValueError:
        return None, "Saved fitted DOCX is outside the expected generated-output directory."
    if path.suffix.casefold() != ".docx" or not path.name.casefold().startswith(f"app_{int(application_id)}_"):
        return None, "Saved fitted DOCX filename does not match this Application Session."
    if not path.is_file():
        return None, "Fitted DOCX is absent from this workspace."
    if path.stat().st_size > 12 * 1024 * 1024:
        return None, "Fitted DOCX exceeds the audit size limit."
    return path, ""


_PROJECT_BULLET_MARKER = re.compile(r"^\s*(?:[•●▪‣·]\s*|-\s+)")


def _is_project_bullet(paragraph: Any) -> bool:
    style = _key(getattr(getattr(paragraph, "style", None), "name", ""))
    ppr = getattr(getattr(paragraph, "_p", None), "pPr", None)
    has_native_numbering = ppr is not None and ppr.numPr is not None
    return bool(_PROJECT_BULLET_MARKER.match(paragraph.text) or "bullet" in style or has_native_numbering)


def _project_bullet_text(paragraph: Any) -> str:
    return _txt(_PROJECT_BULLET_MARKER.sub("", paragraph.text, count=1))


def _project_bullet_paragraphs(document: Any, titles: list[str], *,
                               strict_layout: bool = False,
                               require_all_titles: bool = True) -> tuple[dict[str, list[Any]], str]:
    """Resolve project heading ownership and bullet paragraphs for audit and writing."""
    name_map = {_key(title): title for title in titles}
    if len(name_map) != len(titles) or not all(name_map):
        return {}, "Generated project identities are ambiguous."
    found: dict[str, list[Any]] = {}
    if strict_layout:
        from tailoring.project_title_resolution_v1 import resolve_project

        known = [{"title": title} for title in titles]
    in_projects = False
    current = None
    allow_metadata = False
    section_count = 0
    for paragraph in document.paragraphs:
        raw = str(paragraph.text or "").strip()
        if not raw:
            continue
        section = _key(raw)
        if section == "projects":
            section_count += 1
            in_projects = True
            current = None
            allow_metadata = False
            continue
        if section in {"skills", "technical skills", "certifications", "additional information"}:
            in_projects = False
        if not in_projects:
            continue
        if _is_project_bullet(paragraph):
            if current is None:
                return {}, "Fitted PROJECTS section has bullets without a verified project heading."
            found[current].append(paragraph)
            allow_metadata = False
            continue
        matched = []
        for normalized, title in name_map.items():
            if section.startswith(normalized):
                suffix = raw[len(title):]
                if not suffix or suffix[0] in "\t |":
                    matched.append(title)
        if strict_layout and len(matched) != 1:
            header = re.split(r"\t|\s+\|\s+", raw, maxsplit=1)[0]
            match, _ = resolve_project({"title": header}, known)
            if match:
                matched = [match["title"]]
        if len(matched) != 1:
            if current is not None and allow_metadata:
                allow_metadata = False  # One project tools/team metadata paragraph.
                continue
            if strict_layout:
                return {}, "The Base PROJECTS section contains text outside a recognized project."
            current = None
            continue
        current = matched[0]
        if current in found:
            return {}, "A project heading occurs twice in the fitted document."
        found[current] = []
        allow_metadata = True
    if section_count != 1 or not found:
        return {}, "Fitted DOCX has no unique, recognizable PROJECTS section."
    if strict_layout and require_all_titles and set(found) != set(titles):
        return {}, "The Base project headings differ from the frozen source profile."
    return found, ""


def _read_exact_docx_bullets(path: Path | BytesIO, titles: list[str], *, present_only: bool = False,
                            strict_layout: bool = False,
                            require_all_titles: bool = True) -> tuple[dict[str, list[str]], str]:
    """Extract exact rendered project wording while preserving project order."""
    try:
        from docx import Document

        document = Document(str(path) if isinstance(path, Path) else path)
        locations, error = _project_bullet_paragraphs(document, titles, strict_layout=strict_layout,
                                                     require_all_titles=require_all_titles)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, BadZipFile) as exc:
        return {}, f"DOCX could not be opened: {exc}"
    if error:
        return {}, error
    return {
        name: [_project_bullet_text(paragraph) for paragraph in locations.get(name, ())]
        for name in (locations if present_only else titles)
    }, ""


def _expected_final_counts(fit: dict[str, Any], titles: list[str], *,
                           verify_heading_absence: bool = False) -> tuple[dict[str, int] | None, dict[str, list[dict]], str]:
    prepared = (((fit.get("fitting_input_snapshot") or {}).get("prepared_initial_state") or {}).get("projects") or {}).get("recommended_projects")
    reductions = fit.get("remaining_active_reductions")
    if not isinstance(prepared, list) or not isinstance(reductions, list):
        return None, {}, "Saved fitter starting bullets or active reduction history is unavailable."
    initial = {}
    bykey = {_key(x): x for x in titles}
    for row in prepared:
        if not isinstance(row, dict):
            return None, {}, "Fitter starting project is malformed."
        title = bykey.get(_key(row.get("display_title") or row.get("title")))
        bullets = row.get("draft_bullets")
        if not title or title in initial or not isinstance(bullets, list) or not all(isinstance(x, str) for x in bullets):
            return None, {}, "Fitter starting project identity/bullets could not be verified."
        initial[title] = len(bullets)
    if set(initial) != set(titles):
        return None, {}, "Fitter starting project set differs from the generated-project set."
    events = {name: [] for name in titles}
    counts = dict(initial)
    for event in reductions:
        if not isinstance(event, dict):
            return None, {}, "Invalid active fitting event."
        kind = _txt(event.get("change_type"))
        section = _key(event.get("section"))
        if kind == "bullet_fusion" and section != "projects":
            return None, {}, "Saved active bullet fusion has an invalid section."
        if section in {"skills", "layout", "education", "experience"} or kind in {"reduce_skill", "remove_skill"}:
            continue
        title = bykey.get(_key(event.get("project")))
        if title is None or kind not in {"remove_bullet", "remove_project", "compact_rewrite", "shorten", "compact", "bullet_fusion"}:
            return None, {}, "An active fitting event cannot be matched to a known project."
        # phase9f-v39-bullet-fusion-final-evidence-audit-v1
        # A vetted fitting fusion replaces two adjacent bullets with one.
        # Validate its saved shape before allowing the count delta.
        if kind == "bullet_fusion":
            indexes = event.get("source_bullet_indexes")
            sources = event.get("source_bullets")
            first = indexes[0] if isinstance(indexes, list) and len(indexes) == 2 else None
            second = indexes[1] if isinstance(indexes, list) and len(indexes) == 2 else None
            valid_indexes = (type(first) is int and type(second) is int
                             and first >= 0 and second == first + 1)
            if (section not in {"", "projects"}
                    or not valid_indexes or second >= counts[title]
                    or type(event.get("merged_bullet_index")) is not int
                    or event["merged_bullet_index"] != first
                    or type(event.get("source_bullet_count")) is not int
                    or event["source_bullet_count"] != 2
                    or type(event.get("merged_bullet_count")) is not int
                    or event["merged_bullet_count"] != 1
                    or not isinstance(sources, list) or len(sources) != 2
                    or any(not isinstance(value, str) or not _txt(value) for value in sources)
                    or not isinstance(event.get("merged_bullet"), str)
                    or not _txt(event["merged_bullet"])):
                return None, {}, "Saved active bullet fusion is malformed or cannot fit the project bullet count."
        events[title].append(event)
        if kind in {"remove_bullet", "bullet_fusion"}:
            counts[title] -= 1
        if kind == "remove_project":
            if not verify_heading_absence:
                return None, {}, "Project-removal evidence requires a separately verified heading-absence audit."
            counts[title] = 0
        if counts[title] < 0:
            return None, {}, "Saved active fitting reductions remove more bullets than available."
    return counts, events, ""


def build_final_evidence_audit(
    projects: dict[str, Any] | None,
    fit: dict[str, Any] | None,
    candidates: Any,
    *,
    repo_root: Path,
    application_id: int,
    expected_generation_id: str = "",
) -> dict[str, Any]:
    """Fail closed unless the final DOCX, source list and fitting receipts agree."""
    def withheld(reason: str) -> dict[str, Any]:
        return {"projects": [], "notice": "Final evidence audit withheld: " + reason, "verified": False}

    if not isinstance(projects, dict) or not isinstance(fit, dict):
        return withheld("Saved project and fitting results are required.")
    if fit.get("fit_one_page") is not True or fit.get("page_count") != 1 or fit.get("fit_status") != "verified_one_page":
        return withheld("An exactly verified one-page fitting receipt is required.")
    saved_gen = _txt(fit.get("generation_id"))
    if expected_generation_id and saved_gen != _txt(expected_generation_id):
        return withheld("Selected generation does not match the saved fitting receipt.")
    from tailoring.phase9f_project_bullet_sources_v2_3 import build_project_bullet_source_view
    source = build_project_bullet_source_view(projects, candidates)
    sources = source.get("projects") or []
    if not sources:
        return withheld(source.get("notice") or "Frozen source comparison unavailable.")
    names = [row["project"] for row in sources]
    counts, events, reason = _expected_final_counts(fit, names)
    if counts is None:
        return withheld(reason)
    path, error = _docx_path(fit, repo_root, application_id)
    if path is None:
        return withheld(error)
    actual, error = _read_exact_docx_bullets(path, names, present_only=True)
    if error:
        return withheld(error)
    if any(len(actual.get(name, ())) != counts[name] for name in names):
        return withheld("The actual DOCX bullet counts disagree with saved active fitting reductions.")
    results = []
    for row in sources:
        name = row["project"]
        bullets = actual.get(name, [])
        base = row["base_bullets"]
        library = row["library_bullets"]
        draft = row["draft_bullets"]
        exact_base = {_key(x["Base Resume bullet"]) for x in base}
        exact_library = {_key(x["Evidence Library bullet"]) for x in library}
        draft_lookup = {_key(x["Generated draft bullet"]): x for x in draft}
        new_policy = (row.get("bullet_source_policy_version")
                      == "phase9f-combined-project-bullet-sources-v2.7")
        selected_library = {_key(x["Evidence Library bullet"]) for x in library if x["Canonical selection"] == "Selected"}
        final_rows = []
        for n, bullet in enumerate(bullets, 1):
            k = _key(bullet)
            base_exact, library_exact = k in exact_base, k in exact_library
            if base_exact and library_exact:
                lineage = "Exact wording exists in both sources; which source caused selection is not proven."
            elif library_exact:
                lineage = ("Exact Library wording in a mixed-source V2.7 selection."
                           if new_policy else "Exact canonical Evidence Library wording; library was preferred by legacy policy.")
            elif base_exact:
                lineage = ("Exact Base wording in a mixed-source V2.7 selection."
                           if new_policy else "Exact Base wording; generation route cannot be inferred from text equality.")
            else:
                lineage = "Changed wording; no exact source-to-final attribution available."
            from_draft = draft_lookup.get(k)
            final_rows.append({
                "number": n, "text": bullet, "exact_base": base_exact, "exact_library": library_exact,
                "exact_generated_draft": bool(from_draft), "lineage": lineage,
                "jd_requirement_ids": (from_draft or {}).get("Saved JD requirement IDs") or "",
                "saved_evidence_priority": (from_draft or {}).get("Saved evidence priority"),
                "fit_protected": (from_draft or {}).get("Protected for fitting?") or "Not established",
            })
        outcome_base = [
            {"number": r["#"], "text": r["Base Resume bullet"], "exact_final": _key(r["Base Resume bullet"]) in {_key(x) for x in bullets},
             "reason": ("Base bullets were eligible in V2.7; selection is shown by the saved allocation receipt."
                        if new_policy else "Base bullets were comparison evidence; they were not direct canonical writer candidates by legacy policy.")}
            for r in base
        ]
        outcome_library = [
            {"number": r["#"], "text": r["Evidence Library bullet"], "exact_final": _key(r["Evidence Library bullet"]) in {_key(x) for x in bullets},
             "selected": r["Canonical selection"] == "Selected",
             "reason": ("Selected for generation; any later shortening/removal must be checked against the fitting receipt."
                        if r["Canonical selection"] == "Selected" else "Available in canonical pool but not selected for the draft.")}
            for r in library
        ]
        changes = []
        for event in events.get(name, []):
            kind = _txt(event.get("change_type"))
            if kind == "remove_bullet":
                changes.append({"action": "Removed during fitting", "text": _txt(event.get("removed_bullet")),
                                "reason": _txt(event.get("evidence_loss_reason")) or "Saved removal reason not available",
                                "saved_evidence_value": event.get("evidence_value")})
            elif kind == "bullet_fusion":
                changes.append({
                    "action": "Fused two bullets into one during fitting",
                    "text": _txt(event.get("merged_bullet")),
                    "reason": "Saved fitter fusion, not a separate pre-fit deduplication or an individual JD score. Later fitting actions may further change the wording.",
                    "saved_evidence_value": None,
                    "source_bullets": [_txt(x) for x in event.get("source_bullets", [])],
                })
            elif kind == "remove_project":
                changes.append({"action": "Project removed during fitting", "text": "", "reason": "Saved project-removal event", "saved_evidence_value": None})
            elif kind in {"compact_rewrite", "shorten", "compact"}:
                changes.append({"action": "Compaction/rewording action", "text": "", "reason": "Saved fitting action, not an independent bullet-quality result", "saved_evidence_value": None})
        results.append({"project": name, "present_in_docx": name in actual, "base": outcome_base, "library": outcome_library,
                        "final": final_rows, "changes": changes, "base_count": len(base),
                        "library_count": len(library), "final_count": len(final_rows),
                        "selection_source": row["source"], "rank": row["rank"]})
    digest = sha256(path.read_bytes()).hexdigest()
    return {
        "verified": True, "projects": results,
        "docx_sha256": digest, "generation_id": saved_gen,
        "notice": "Final bullets independently read from the DOCX referenced by the saved one-page fit, cross-checked against active reductions. "
                  "This is NOT proof of globally optimal bullet choice; the selection policy and its evidence are versioned. "
                  "File SHA-256 is computed now; the fit receipt does not contain a pinned DOCX digest.",
    }


def _render_bullet(st: Any, prefix: str, bullet: str, reason: str) -> None:
    with st.container(border=True):
        st.write("**" + prefix + "**")
        st.write(bullet)
        st.caption(reason)


def render_final_evidence_audit(
    st: Any, *, application_id: int, projects: dict[str, Any] | None,
    fit: dict[str, Any] | None, execution: dict[str, Any] | None,
    decision: dict[str, Any] | None, generation_id: str, repo_root: Path,
    baseline_report: dict[str, Any] | None = None, raw_jd_text: str = "",
    native_score: dict[str, Any] | None = None, optimizer_context: dict[str, Any] | None = None,
    saved_generation: dict[str, Any] | None = None, exact_jd_text: str = "",
) -> bool:
    """Render the saved comparison and load supporting diagnostics on demand."""

    if baseline_report is not None:
        st.markdown("### Résumé Changes & Selection Decisions")
        if saved_generation is not None:
            from tailoring.phase9f_base_final_aggregate_ui import render_saved_comparison

            render_saved_comparison(
                st, application_id=application_id, generation_id=generation_id,
                generation=saved_generation, execution=execution, decision=decision,
                baseline_report=baseline_report, raw_jd=exact_jd_text,
                native_score=native_score, repo_root=repo_root,
            )
    panel = st.expander("Project bullet sources and scoring details", expanded=False,
                        key=f"final_project_details_{application_id}_{generation_id}", on_change="rerun")
    if not panel.open:
        return False
    with panel:
        return _render_project_details(
            st, application_id=application_id, projects=projects, fit=fit, execution=execution,
            decision=decision, generation_id=generation_id, repo_root=repo_root,
            baseline_report=baseline_report, raw_jd_text=raw_jd_text, native_score=native_score,
            optimizer_context=optimizer_context,
        )


def _render_project_details(st, *, application_id, projects, fit, execution, decision,
                            generation_id, repo_root, baseline_report, raw_jd_text, native_score,
                            optimizer_context):
    from tailoring.phase9f_project_bullet_sources_v2_3 import _bound_candidate_sources

    candidates, msg = _bound_candidate_sources(execution, decision)
    if candidates is None:
        st.caption("Saved source comparison withheld: " + msg)
        return False
    result = build_final_evidence_audit(
        projects, fit, candidates, repo_root=repo_root,
        application_id=application_id, expected_generation_id=generation_id,
    )
    if not result.get("verified"):
        st.info(result.get("notice") or "The actual final document was not verified.")
        return False
    if baseline_report is not None:
        from tailoring.phase9f_resume_changes import render_resume_changes

        render_resume_changes(st, application_id=application_id, generation_id=generation_id,
                              projects=projects, fit=fit, audit=result, candidates=candidates,
                              execution=execution, decision=decision, baseline_report=baseline_report,
                              raw_jd_text=raw_jd_text, native_score=native_score,
                              optimizer_context=optimizer_context)
    with st.container(border=True):
            st.markdown("**Final vs Selected Base — project-bullet JD coverage (diagnostic)**")
            st.caption("This proxy measures saved links in the project-bullet section.")
            from tailoring.phase9f_final_base_coverage_check_v1 import build_final_vs_base_project_coverage
            comparison = build_final_vs_base_project_coverage(result, projects or {})
            if comparison["status"] != "comparable_project_proxy":
                st.info("Comparable project evidence unavailable: " + comparison["reason"])
            else:
                st.caption(comparison["notice"])
                p1, p2, p3 = st.columns(3)
                p1.metric("Base JD proxy", comparison["base_points"])
                p2.metric("Final JD proxy", comparison["final_points"], delta=comparison["delta"])
                p3.metric("Project bullet words", comparison["final_words"],
                          delta=comparison["final_words"] - comparison["base_words"])
                st.write("**Proxy verdict:** " + comparison["verdict"].replace("_", " "))
                from tailoring.phase9f_v365_jd_evidence import requirement_catalog
                labels = requirement_catalog(None, projects)
                for title, field in (("New saved links", "gained_ids"), ("Lost saved links", "lost_ids")):
                    for rid in comparison[field]:
                        st.write(title + " · " + labels.get(rid, {}).get("text", "Requirement text unavailable"))
                if comparison["lost_required_core_ids"]:
                    st.warning("Required/Core saved-link coverage declined.")
                st.info("This project-only proxy cannot verify overall résumé improvement. "
                        "Review Phase 8's actual final-DOCX Job Match comparison for Initial / Selected Base, "
                        "and Decision Explorer for the existing fitted résumé and optimized alternative.")
    advanced = st.expander("Fitting and source audit (advanced)", expanded=False,
                           key=f'phase9f_final_source_audit_{application_id}_{generation_id}',
                           on_change='rerun')
    if not advanced.open:
        return True
    with advanced:
        st.caption("Actual final DOCX verified as one page. Source selection belongs in the pre-generation stage; this section audits the result.")
        st.caption(result["notice"])
        from tailoring.phase9f_multi_project_evidence_v36 import render_multi_project_evidence
        render_multi_project_evidence(
            st, application_id=application_id, generation_id=generation_id,
            final_audit=result,
        )
        with st.expander('Historical single-project source receipt (V2.8)', expanded=False):
            from tailoring.phase9f_decision_explorer_v28 import render_decision_explorer
            render_decision_explorer(
                st, application_id=application_id, projects=projects,
                candidates=candidates, final_audit=result,
            )
        if st.checkbox("Show advanced — original bullet tables, fitting details and coverage diagnostics",
                       value=False, key=f"phase9f_v28_advanced_{application_id}_{generation_id}"):
            rows = result["projects"]
            import pandas as pd
            summary = [
                {"Project": row["project"], "Base": row["base_count"],
                 "Library": row["library_count"], "Final DOCX": row["final_count"],
                 "Fitting actions": len(row["changes"])}
                for row in rows
            ]
            st.dataframe(pd.DataFrame(summary), hide_index=True, width="stretch")
            choices = st.multiselect(
                "Inspect final project bullets (optional)",
                options=list(range(len(rows))),
                format_func=lambda i: rows[i]["project"],
                key=f"phase9f_v27_final_inspect_{int(application_id)}",
            )
            for i in choices:
                chosen = rows[i]
                st.write("**" + chosen["project"] + "**")
                for row in chosen["final"]:
                    _render_bullet(st, "Existing fitted résumé bullet", row["text"], row["lineage"])
                with st.expander("Original evidence and saved fitting actions", expanded=False):
                    st.caption("These are source alternatives, not additional generation choices.")
                    for row in chosen["base"]:
                        _render_bullet(st, "Base bullet", row["text"], row["reason"])
                    for row in chosen["library"]:
                        _render_bullet(st, "Library bullet", row["text"], row["reason"])
                    for row in chosen["changes"]:
                        _render_bullet(st, row["action"], row["text"] or "Fitting record", row["reason"])
                with st.expander("Optional JD coverage shadow (read-only)", expanded=False):
                    st.caption("Diagnostic only: no bullet selection, optimizer, saved result or fitted document changes.")
                    from tailoring.phase9f_bullet_quality_shadow_v2_5 import render_shadow_bullet_quality_trial
                    render_shadow_bullet_quality_trial(
                        st, audit_project=chosen, projects=projects, application_id=application_id,
                    )
        with st.popover("Audit provenance"):
            st.code("Saved generation: " + result["generation_id"] + "\nDOCX SHA-256: " + result["docx_sha256"])
    return True
