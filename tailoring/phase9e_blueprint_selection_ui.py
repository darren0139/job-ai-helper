"""Application Sessions UI for Phase 9E blueprint selection and binding."""

from __future__ import annotations

import json
from analysis_stability.requirement_presentation import score_text, score_value, unavailable_score_reason

from copy import deepcopy
from typing import Any

import streamlit as st

from analysis_stability.stable_evidence_scoring import SCORING_VERSION
from tailoring.capability_taxonomy import get_default_taxonomy
from taxonomy_discovery.technology_registry import get_default_registry

from database.application_blueprint_manager import (
    evaluate_and_bind_application_blueprint,
    export_application_blueprint_decision,
    get_phase9e_base_resume_starting_snapshot,
    list_application_blueprint_decisions,
    preview_application_blueprint_decision,
    resolve_current_phase9e_generation_context,
    set_application_blueprint_workflow_action,
)
from database.application_resume_result_manager import (
    create_or_reuse_current_application_result,
    create_or_reuse_phase9e_editable_action_draft,
    get_current_application_resume_result,
    list_application_resume_results,
)
from tailoring.generation_controls_ui import restore_generation_to_session
from database.global_blueprint_manager import list_reusable_global_blueprints
from database.jd_library_manager import get_exact_job_description_for_application
from database.phase9f_application_execution_manager import (
    get_phase9f_application_execution,
)
from database.phase9f_tailoring_execution_manager import (
    get_phase9f_tailoring_execution,
)
from tailoring.phase9e_blueprint_selection import (
    DECISION_LABELS,
    Phase9EDecisionError,
    build_original_resume_starting_snapshot,
    recommend_active_blueprint,
)
from tailoring.phase9e_tailoring_base_visual_preview import (
    build_tailoring_base_visual_preview,
)
from tailoring.phase9f_application_confirmation import (
    phase9f_d_execution_state,
)


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split()).strip()


def _score_suffix(comparison: dict[str, Any] | None) -> str:
    if not isinstance(comparison, dict):
        return ""
    return (
        " · Job Match "
        f"{score_text(score_value(comparison, 'deterministic_alignment_score'), '')}"
        " · Core "
        f"{score_text(score_value(comparison, 'required_core_coverage_score'), '%')}"
        " · Pref "
        f"{score_text(score_value(comparison, 'preferred_coverage_score'), '%')}"
        " · Evidence "
        f"{score_text(score_value(comparison, 'evidence_strength_score'), '%')}"
    )


def _blueprint_label(
    blueprint: dict[str, Any],
    *,
    recommended: bool,
    comparison: dict[str, Any] | None = None,
    role_family_match: bool = True,
) -> str:
    prefix = "Recommended — " if recommended else ""
    variant = _clean(blueprint.get("variant_label")) or "Primary"
    mismatch = "" if role_family_match else " · Different family"
    return (
        f"{prefix}{_clean(blueprint.get('display_name')) or _clean(blueprint.get('role_family_label'))} "
        f"· {variant} variant "
        f"· {_clean(blueprint.get('role_family_label'))} "
        f"· v{int(blueprint.get('version_number', 0) or 0)}"
        f"{_score_suffix(comparison)}{mismatch}"
    )


def _ordered_tailoring_base_options(
    source_rankings: list[dict[str, Any]],
    *,
    recommended_blueprint_id: str = "",
) -> tuple[list[str], dict[str, dict[str, Any] | None]]:
    # Preserve the exact diagnostic rank order shown in the comparison table.
    recommended_blueprint_id = _clean(recommended_blueprint_id)
    options: list[str] = []
    option_rows: dict[str, dict[str, Any] | None] = {}
    seen: set[str] = set()

    for ranking in source_rankings:
        if not isinstance(ranking, dict):
            continue
        source_type = _clean(ranking.get("source_type"))
        if source_type == "original_resume":
            key = "original_resume"
            row: dict[str, Any] | None = None
        elif source_type == "base_resume":
            key = "base_resume"
            row = ranking
        elif source_type == "global_blueprint":
            blueprint = ranking.get("blueprint") or {}
            blueprint_id = _clean(blueprint.get("blueprint_id"))
            if not blueprint_id:
                continue
            key = (
                f"recommended:{blueprint_id}"
                if blueprint_id == recommended_blueprint_id
                else f"manual:{blueprint_id}"
            )
            row = blueprint
        else:
            continue

        if key in seen:
            continue
        seen.add(key)
        options.append(key)
        option_rows[key] = row

    return options, option_rows


def _base_resume_label(
    ranking: dict[str, Any],
    *,
    recommended: bool,
) -> str:
    base = ranking.get("base_resume") or {}
    prefix = "Recommended — " if recommended else ""
    display_name = _clean(base.get("source_display_name"))
    source_name = (
        f"Master résumé — {display_name}"
        if display_name
        else "Master résumé"
    )
    return (
        f"{prefix}{source_name} "
        f"· v{int(base.get('source_version', 0) or 0)}"
        f"{_score_suffix(ranking.get('comparison'))}"
    )


def _tailoring_base_snapshot_preview_payload(
    *,
    selected_source: str,
    baseline_report: dict[str, Any],
    base_resume_starting_snapshot: dict[str, Any] | None,
    selected_blueprint: dict[str, Any] | None,
) -> dict[str, str]:
    if selected_source == "original_resume":
        snapshot = build_original_resume_starting_snapshot(baseline_report)
        return {
            "label": "Application source résumé",
            "source_fidelity": _clean(snapshot.get("source_fidelity")),
            "representation": _clean(
                snapshot.get("resume_text_representation_method")
            ),
            "resume_text": str(snapshot.get("resume_text_snapshot") or ""),
        }

    if selected_source == "base_resume":
        snapshot = (
            base_resume_starting_snapshot
            if isinstance(base_resume_starting_snapshot, dict)
            else {}
        )
        identity = snapshot.get("source_identity") or {}
        display_name = _clean(identity.get("source_display_name"))
        return {
            "label": (
                f"Master résumé — {display_name}"
                if display_name
                else "Master résumé"
            ),
            "source_fidelity": _clean(snapshot.get("source_fidelity")),
            "representation": _clean(
                snapshot.get("resume_text_representation_method")
            ),
            "resume_text": str(snapshot.get("resume_text_snapshot") or ""),
        }

    blueprint = (
        selected_blueprint
        if isinstance(selected_blueprint, dict)
        else {}
    )
    frozen = (
        (blueprint.get("blueprint_snapshot") or {})
        .get("frozen_resume_snapshot")
        or {}
    )
    return {
        "label": (
            _clean(blueprint.get("display_name"))
            or _clean(blueprint.get("role_family_label"))
            or "Selected Global Blueprint"
        ),
        "source_fidelity": "immutable_blueprint_snapshot",
        "representation": "frozen_resume_text_snapshot",
        "resume_text": str(frozen.get("resume_text_snapshot") or ""),
    }


def _render_tailoring_base_snapshot_preview(
    *,
    application_id: int,
    selection_key: str,
    selected_source: str,
    baseline_report: dict[str, Any],
    base_resume_starting_snapshot: dict[str, Any] | None,
    selected_blueprint: dict[str, Any] | None,
) -> None:
    payload = _tailoring_base_snapshot_preview_payload(
        selected_source=selected_source,
        baseline_report=baseline_report,
        base_resume_starting_snapshot=base_resume_starting_snapshot,
        selected_blueprint=selected_blueprint,
    )
    with st.expander("Preview selected résumé", expanded=False):
        st.caption(
            "Read-only preview of the selected Tailoring Base. "
            "The Visual résumé tab uses the same shared PDF-to-image renderer "
            "as Build & Fit and Résumé Workspace. Previewing does not bind, "
            "modify, score, or persist the application."
        )

        visual_tab, scoring_tab, details_tab = st.tabs(
            [
                "Visual résumé",
                "Exact scoring text",
                "Source details",
            ]
        )

        with visual_tab:
            visual = build_tailoring_base_visual_preview(
                selected_source=selected_source,
                resume_text=payload["resume_text"],
                application_id=application_id,
                base_resume_starting_snapshot=(
                    base_resume_starting_snapshot
                ),
            )
            if visual.get("note"):
                if visual.get("mode") == "derived_scoring_text":
                    st.info(visual["note"])
                else:
                    st.caption(visual["note"])
            download_data = visual.get("download_bytes")
            if isinstance(download_data, (bytes, bytearray)) and download_data:
                st.download_button(
                    label=str(
                        visual.get("download_label")
                        or "Download source résumé"
                    ),
                    data=bytes(download_data),
                    file_name=str(
                        visual.get("download_name")
                        or "resume"
                    ),
                    mime=str(
                        visual.get("download_mime")
                        or "application/octet-stream"
                    ),
                    key=(
                        f"phase9e_tailoring_base_download_"
                        f"{application_id}_{selection_key}"
                    ),
                    width="stretch",
                )

            html = str(visual.get("html") or "")
            if html:
                st.markdown(
                    html,
                    unsafe_allow_html=True,
                )
            else:
                st.info(
                    "A visual résumé preview is unavailable for this source. "
                    "The exact scoring text remains available in the next tab."
                )

        with scoring_tab:
            st.caption(
                "This is the exact text representation used by deterministic "
                "Tailoring Base scoring."
            )
            if payload["resume_text"].strip():
                st.text_area(
                    "Exact scoring snapshot",
                    value=payload["resume_text"],
                    height=420,
                    disabled=True,
                    key=(
                        f"phase9e_tailoring_base_snapshot_{application_id}_"
                        f"{selection_key}"
                    ),
                )
            else:
                st.info(
                    "No text snapshot is available for this source."
                )

        with details_tab:
            st.write(f"**Source:** {payload['label']}")
            if payload["source_fidelity"]:
                st.write(
                    "**Fidelity:** "
                    + payload["source_fidelity"]
                )
            if payload["representation"]:
                st.write(
                    "**Representation:** "
                    + payload["representation"]
                )
            if payload["source_fidelity"] == "persisted_profile_only":
                st.info(
                    "This Application source résumé is reconstructed from the "
                    "saved structured résumé profile. It is not the raw "
                    "originally uploaded DOCX/PDF text."
                )
            if visual.get("mode"):
                st.write(
                    "**Visual preview mode:** "
                    + str(visual["mode"])
                )
            if visual.get("source_kind"):
                st.write(
                    "**Visual source:** "
                    + str(visual["source_kind"])
                )
            if visual.get("artifact_name"):
                st.write(
                    "**Visual artifact:** "
                    + str(visual["artifact_name"])
                )
            if visual.get("download_name"):
                st.write(
                    "**Download artifact:** "
                    + str(visual["download_name"])
                )


def _ranking_report_snapshot(
    baseline_report: dict[str, Any],
) -> dict[str, Any]:
    """Keep only source inputs that can affect read-only Tailoring Base scores."""
    report = baseline_report if isinstance(baseline_report, dict) else {}
    meta = report.get("meta") or {}
    if meta.get('document_analysis'):
        return deepcopy(report)
    return {
        "resume_profile": report.get("resume_profile") or {},
        "raw_resume_text": str(report.get("raw_resume_text") or ""),
        "meta": {
            "jd_user_inputs": (meta.get("jd_user_inputs") or {}),
        },
    }


def _tailoring_base_resolution_identity(raw_jd_text: str = "") -> dict[str, str]:
    """Return current deterministic resolver identities used to salt UI caches."""
    from analysis_stability.reviewed_jd_exclusions import active_requirement_scope, effective_scoring_version
    scope = active_requirement_scope(raw_jd_text)
    return {
        "scoring_version": effective_scoring_version(str(SCORING_VERSION), scope["policy_identity"] if scope else ""),
        **({"effective_requirement_scope_sha256": scope["effective_requirement_scope_sha256"]} if scope else {}),
        "capability_taxonomy_version": str(
            get_default_taxonomy().version
        ),
        "technology_registry_version": str(
            get_default_registry().version
        ),
    }


@st.cache_data(show_spinner=False, max_entries=64)
def _cached_blueprint_recommendation(
    exact_jd: dict[str, Any],
    active_blueprints: list[dict[str, Any]],
    ranking_report: dict[str, Any],
    base_resume_starting_snapshot: dict[str, Any] | None,
    resolution_identity: dict[str, str],
) -> dict[str, Any]:
    """Cache only while scorer/taxonomy/registry identity remains unchanged."""
    _ = resolution_identity
    return recommend_active_blueprint(
        exact_jd,
        active_blueprints,
        application_report=ranking_report,
        base_resume_starting_snapshot=base_resume_starting_snapshot,
    )


def _provisional(blueprint: dict[str, Any]) -> bool:
    snapshot = blueprint.get("blueprint_snapshot") or {}
    evaluation = snapshot.get("phase9c_evaluation_snapshot") or {}
    aggregate = evaluation.get("aggregate_result") or {}
    return aggregate.get("provisional") is True


def _is_active_current_binding(decision: dict[str, Any] | None) -> bool:
    return bool(
        isinstance(decision, dict)
        and decision.get("scope_activation_status") == "active"
        and decision.get("current_scope_status") == "current"
    )


def _selection_identity(decision: dict[str, Any] | None) -> tuple[Any, ...]:
    if not isinstance(decision, dict):
        return ()
    selection = decision.get("selection") or {}
    source = _clean(selection.get("selected_source"))
    mode = _clean(selection.get("selection_mode"))
    if source == "original_resume":
        return (source, mode)
    if source == "base_resume":
        source_identity = ((decision.get("starting_snapshot") or {}).get("source_identity") or {})
        return (
            source, mode,
            _clean(source_identity.get("source_id")),
            _clean(source_identity.get("source_fingerprint")),
            _clean(source_identity.get("source_content_fingerprint")),
        )
    blueprint = selection.get("selected_blueprint") or {}
    return (
        source,
        mode,
        _clean(blueprint.get("blueprint_id")),
        _clean(blueprint.get("blueprint_fingerprint")),
        int(blueprint.get("version_number", 0) or 0),
    )


def _preview_matches_active_binding(
    preview: dict[str, Any] | None,
    current: dict[str, Any] | None,
) -> bool:
    """Return whether a read-only preview selects the exact active source."""
    return bool(
        _is_active_current_binding(current)
        and _selection_identity(preview)
        and _selection_identity(preview) == _selection_identity(current)
    )


def _show_blueprint_identity(blueprint: dict[str, Any]) -> None:
    columns = st.columns(4)
    columns[0].metric("Version", int(blueprint.get("version_number", 0) or 0))
    columns[1].metric(
        "Source status",
        "Provisional" if _provisional(blueprint) else "Non-provisional",
    )
    columns[2].metric("Role family", _clean(blueprint.get("role_family_label")))
    columns[3].metric("Status", _clean(blueprint.get("status")).title())
    st.write(f"**Display name:** {_clean(blueprint.get('display_name'))}")
    st.code(_clean(blueprint.get("blueprint_id")), language=None)
    st.caption(f"Fingerprint: {_clean(blueprint.get('blueprint_fingerprint'))}")


def _show_decision(decision: dict[str, Any], *, heading: str) -> None:
    st.write(f"#### {heading}")
    comparison = decision.get("comparison") or {}
    score_prefix = "Historical " if decision.get("current_scope_status") == "stale" else ""
    decision_label = (
        _clean(decision.get("recommended_tailoring_label"))
        or DECISION_LABELS.get(
            _clean(decision.get("recommended_tailoring")),
            _clean(decision.get("recommended_tailoring")),
        )
    )
    st.caption("Recommended workflow")
    st.write(f"**{decision_label}**")
    if score_value(comparison) is None:
        st.caption(unavailable_score_reason(comparison))
    metrics = st.columns(4)
    metrics[0].metric(
        score_prefix + "Job Match",
        score_text(score_value(comparison)),
    )
    metrics[1].metric(
        score_prefix + "Required/Core",
        score_text(score_value(comparison, "required_core_coverage_score"), "%"),
    )
    metrics[2].metric(
        score_prefix + "Preferred",
        score_text(score_value(comparison, "preferred_coverage_score"), "%"),
    )
    metrics[3].metric(
        score_prefix + "Evidence strength",
        score_text(score_value(comparison, "evidence_strength_score"), "%"),
    )
    st.caption(
        "The numeric values below are a visible-résumé diagnostic. "
        "Exact approved-source reuse is controlled by immutable approval provenance."
    )
    for reason in decision.get("decision_reasons") or []:
        st.write(f"- {reason}")
    gaps = comparison.get("important_gaps") or []
    if gaps:
        st.warning(
            f"Important gaps: {len(gaps)} · deal-breakers: "
            f"{comparison.get('deal_breaker_gap_count', 0)}"
        )
        st.dataframe(gaps, hide_index=True, width="stretch")
    else:
        st.success("No unsupported important or deal-breaker requirements.")
    scope = decision.get("section_lock_scope") or {}
    st.caption(
        "Locked: "
        + ", ".join(scope.get("locked_sections") or [])
        + " · Tailorable: "
        + (", ".join(scope.get("tailorable_sections") or []) or "none")
    )
    starting = decision.get("starting_snapshot") or {}
    if starting.get("source_fidelity") == "persisted_profile_only":
        st.info(
            "This legacy original-résumé decision uses the authoritative "
            "persisted profile and the deterministic profile-to-text scoring "
            "representation. It is not the original uploaded raw text."
        )


def _show_active_binding(
    *,
    application_id: int,
    current: dict[str, Any],
    generation_context: dict[str, Any],
    actor_label: str,
) -> None:
    selection = current.get("selection") or {}
    selected_source = _clean(selection.get("selected_source"))
    if selected_source == "global_blueprint":
        blueprint = selection.get("selected_blueprint") or {}
        source_label = (
            _clean(selection.get("selected_blueprint_display_name"))
            or _clean(blueprint.get("blueprint_id"))
            or "Global blueprint"
        )
        source_details = (
            f"Blueprint {_clean(blueprint.get('blueprint_id'))} · "
            f"v{int(blueprint.get('version_number', 0) or 0)} · "
            f"{_clean(blueprint.get('role_family_label'))}"
        )
    elif selected_source == "base_resume":
        source = (current.get("starting_snapshot") or {}).get(
            "source_identity"
        ) or {}
        source_label = (
            _clean(source.get("source_display_name")) or "Base Resume"
        )
        source_details = (
            "Immutable Base Resume · "
            f"v{int(source.get('source_version') or 0)}"
        )
    else:
        source_label = "Application source résumé"
        source_details = "Saved Application source résumé snapshot"

    phase9f_d_state = phase9f_d_execution_state(current)
    if phase9f_d_state is not None:
        confirmed_intensity = _clean(
            phase9f_d_state.get("confirmed_intensity")
        ).lower()
        is_reuse = confirmed_intensity == "reuse"
        execution = (
            get_phase9f_application_execution(application_id)
            if is_reuse
            else get_phase9f_tailoring_execution(application_id)
        )
        execution_status = _clean((execution or {}).get("status")) or "not_started"
        execution_stage = _clean((execution or {}).get("current_stage"))

        st.success("Exact Phase 9F-D Tailoring Base is bound.")
        if current.get("scoring_policy_transition"):
            adopted = current["scoring_policy_transition"]
            transition = adopted["transition"]
            st.caption(f"Updated scoring scope accepted: {transition['previous_count']} → {transition['current_count']} requirements. Original source and historical decision retained.")
        st.write(f"**Active tailoring base:** {source_label}")
        st.caption(source_details)
        st.write(
            "**Confirmed tailoring intensity:** "
            f"{phase9f_d_state['confirmed_intensity_label']}"
        )
        st.caption(
            "Execution status: "
            f"{execution_status.replace('_', ' ')}"
        )

        if execution_status == "not_started":
            st.info(
                "Tailoring execution has not started yet. "
                f"Next action: {phase9f_d_state['next_action']}."
            )
        elif execution_status in {"preparing", "running"}:
            stage_suffix = f" at `{execution_stage}`" if execution_stage else ""
            st.info(
                f"{'Reuse' if is_reuse else 'Tailoring'} execution is "
                f"{execution_status}{stage_suffix}. "
                "The exact Phase 9F-D Tailoring Base remains bound."
            )
        elif execution_status == "failed":
            message = _clean((execution or {}).get("last_error_message"))
            st.warning(
                ("Reuse" if is_reuse else "Tailoring")
                + " execution failed safely"
                + (f" at `{execution_stage}`" if execution_stage else "")
                + (f": {message}" if message else ".")
                + (
                    " Retry from Phase 9F-E;"
                    if is_reuse
                    else " Retry from Phase 9F-F;"
                )
                + " the exact Phase 9F-D binding "
                "remains intact."
            )
        elif execution_status == "completed":
            st.info(
                (
                    "Reuse execution is complete. Review the immutable résumé "
                    "result, current-JD Phase 8 verification, downloads, and "
                    "source lineage below."
                    if is_reuse
                    else "Tailoring execution is complete. Review the changed "
                    "approved résumé, Phase 8 verification, and source lineage below."
                )
            )
        else:
            st.info(
                "A durable Phase 9F-"
                + ("E" if is_reuse else "F")
                + " execution record exists with status "
                f"`{execution_status}`. Review the matching execution below."
            )

        with st.expander(
            "View current Phase 9E decision diagnostics",
            expanded=False,
        ):
            _show_decision(current, heading="Current bound decision")
        return

    workflow = generation_context.get("workflow_action") or {}
    workflow_state = _clean(workflow.get("workflow_action")) or "not selected"

    st.success(
        "A current immutable Phase 9E tailoring base is bound for generation."
    )
    st.write(f"**Active tailoring base:** {source_label}")
    st.caption(source_details)
    st.caption(f"Current workflow state: {workflow_state.replace('_', ' ')}")
    with st.expander(
        "View current Phase 9E decision diagnostics",
        expanded=False,
    ):
        _show_decision(current, heading="Current bound decision")
    current_result = get_current_application_resume_result(
        application_id, validate_artifacts=False
    )
    if (
        current_result is not None
        and (current_result.get("state") or {}).get("active_output_mode")
        == "immutable_result"
        and current_result.get("phase9e_decision_fingerprint")
        == current.get("decision_fingerprint")
    ):
        st.success(
            "The unchanged workflow action is already materialized as the "
            "current immutable application result."
        )
        return
    _render_workflow_actions(
        application_id=application_id,
        decision=current,
        actor_label=actor_label,
    )




def _preview_source_label(decision: dict[str, Any]) -> str:
    selection = decision.get("selection") or {}
    source = _clean(selection.get("selected_source"))
    if source == "original_resume":
        return "Application source résumé"
    if source == "base_resume":
        source_identity = ((decision.get("starting_snapshot") or {}).get("source_identity") or {})
        return _clean(source_identity.get("source_display_name")) or "Base Resume"
    blueprint = selection.get("selected_blueprint") or {}
    return (
        _clean(selection.get("selected_blueprint_display_name"))
        or _clean(blueprint.get("display_name"))
        or _clean(blueprint.get("role_family_label"))
        or "Selected Global Blueprint"
    )


def _render_scope_transition_summary(
    *,
    preview: dict[str, Any],
    generation_context: dict[str, Any],
) -> None:
    """Separate the current legacy scope from the proposed Phase 9E scope."""
    with st.container(border=True):
        st.write("#### Workflow transition")
        current_col, proposed_col, status_col = st.columns(3)
        current_col.caption("Current workflow")
        current_col.write("**Legacy generation scope**")
        proposed_col.caption("Proposed Phase 9E source")
        proposed_col.write(
            f"**{_preview_source_label(preview)}**"
        )
        status_col.caption("Status")
        status_col.write("**Waiting for confirmation**")
        st.caption(
            generation_context.get("legacy_notice")
            or (
                "The current legacy generation, approval, fitting, "
                "verification, and export scope remains active until "
                "the replacement is explicitly confirmed."
            )
        )



def _render_active_original_source_guidance(
    application_id: int,
    *,
    decision: dict[str, Any],
) -> None:
    # Do not tell the user to regenerate when a working draft is already open.
    workspace: dict[str, Any] = {}
    try:
        from tailoring.phase9e1_resume_workspace_ui import (
            _get_resume_workspace_context_for_decision,
        )

        workspace = _get_resume_workspace_context_for_decision(
            int(application_id), decision
        ) or {}
    except (ImportError, OSError, RuntimeError, ValueError):
        workspace = {}

    working = (
        workspace.get("loaded_generation")
        if workspace.get("loaded_mode") == "working_draft"
        else None
    )

    if isinstance(working, dict):
        working_id = _clean(working.get("generation_id"))[:8] or "draft"
        fit_result = working.get("fit_result") or {}
        page_count_raw = fit_result.get("page_count")
        try:
            page_count = (
                int(page_count_raw)
                if page_count_raw not in (None, "")
                else None
            )
        except (TypeError, ValueError):
            page_count = None

        if page_count == 1:
            st.info(
                f"Working draft {working_id} is already generated and fitted "
                "to one page. Continue with review and approval below; after "
                "approval, run Phase 8 verification. The persisted original "
                "résumé remains the immutable starting source if you choose "
                "to regenerate."
            )
            return

        if page_count is not None:
            st.info(
                f"Working draft {working_id} is already generated but is "
                f"currently {page_count} pages. Continue Build/Fit until it "
                "fits one page, then approve and run Phase 8. The persisted "
                "original résumé remains the immutable starting source if "
                "you choose to regenerate."
            )
            return

        st.info(
            f"Working draft {working_id} is already active. Continue editing "
            "and Build/Fit this draft below; regenerate only if you intend to "
            "create a new tailored version. The persisted original résumé "
            "remains the immutable starting source if you choose to regenerate."
        )
        return

    previous_scope_approved = workspace.get(
        "previous_scope_approved_generation"
    )
    if isinstance(previous_scope_approved, dict):
        previous_scope_id = _clean(
            previous_scope_approved.get("generation_id")
        )[:8] or "result"
        st.info(
            "The current Tailoring Base is ready, but approved résumé "
            f"{previous_scope_id} belongs to a previous Tailoring Base. "
            "Before generating, use Start new résumé from current Tailoring Base "
            "in Tailor Résumé Content. The previous approved result remains "
            "preserved until you make that explicit transition."
        )
        return

    st.info(
        "The Application source résumé is the active starting source. "
        "Use Generate Projects + Skills below to create the first tailored "
        "working draft; Education and Work Experience remain protected."
    )


def _render_active_base_resume_guidance(application_id: int) -> None:
    st.info(
        "The immutable Master résumé is the active starting source. "
        "Use Generate Projects + Skills below to create a JD-specific working "
        "draft from this Master résumé; Education and Work Experience remain "
        "protected. The Master résumé itself is never mutated by this workflow."
    )


def _render_decision_history(application_id: int) -> None:
    history = list_application_blueprint_decisions(application_id)
    if not history:
        return
    with st.expander("Phase 9E decision history and JSON", expanded=False):
        st.dataframe(
            [
                {
                    "Status": row.get("binding_status"),
                    "Decision": row.get("recommended_tailoring"),
                    "Source": (row.get("selection") or {}).get(
                        "selected_source"
                    ),
                    "Decision ID": row.get("decision_id"),
                    "Created": row.get("created_at"),
                }
                for row in history
            ],
            hide_index=True,
            width="stretch",
        )
        inspect_id = st.selectbox(
            "Inspect Phase 9E decision",
            options=[row["decision_id"] for row in history],
            key=f"phase9e_inspect_{application_id}",
        )
        export = export_application_blueprint_decision(inspect_id)
        st.json(export)
        st.download_button(
            "Download Phase 9E decision JSON",
            data=json.dumps(export, indent=2, ensure_ascii=False),
            file_name=f"phase9e_{inspect_id[:12]}.json",
            mime="application/json",
            key=f"phase9e_export_{application_id}_{inspect_id}",
        )


def _render_application_result_history(application_id: int) -> None:
    results = list_application_resume_results(
        application_id, validate_artifacts=False
    )
    if not results:
        return
    with st.expander("Immutable application-result history", expanded=False):
        st.info(
            "Previous immutable results remain historical and inspectable when "
            "the Phase 9E source scope changes."
        )
        st.dataframe(
            [
                {
                    "Result": row.get("application_result_id"),
                    "Status": row.get("initial_status"),
                    "Blueprint": row.get("blueprint_id"),
                    "Decision": row.get("phase9e_decision_id"),
                    "Created": row.get("created_at"),
                }
                for row in results
            ],
            hide_index=True,
            width="stretch",
        )


def _record_workflow_action(
    *,
    application_id: int,
    workflow_action: str,
    actor_label: str,
    acknowledgement: bool = False,
    reason: str = "",
    rerun_after_action: bool = True,
) -> None:
    action_result = set_application_blueprint_workflow_action(
        application_id=application_id,
        workflow_action=workflow_action,
        acknowledgement=acknowledgement,
        reason=reason,
        actor_label=actor_label,
    )
    if workflow_action in {
        "use_blueprint_unchanged",
        "use_blueprint_unchanged_override",
    }:
        materialized = create_or_reuse_current_application_result(
            application_id=application_id,
            actor_label=actor_label,
        )
        result = materialized["application_result"]
        st.session_state[f"phase9e_flash_{application_id}"] = (
            "Persisted the Phase 9E action and "
            f"{('reused' if materialized['cache_status'] == 'hit' else 'created')} "
            "one immutable application result "
            f"({result['application_result_id'][:12]})."
        )
    else:
        editable = create_or_reuse_phase9e_editable_action_draft(
            application_id=application_id
        )
        generation = editable["generation"]
        restore_generation_to_session(application_id, generation)
        st.session_state[f"phase9e_flash_{application_id}"] = (
            "Persisted the Phase 9E workflow action and "
            f"{('reused' if editable['cache_status'] == 'hit' else 'created')} "
            "one editable action draft. Content is still unchanged until the "
            "supported tailoring action runs."
        )
    if rerun_after_action:
        st.rerun()


def _reuse_blueprint_unchanged(application_id: int) -> None:
    """Persist reuse before the render; backend checks still validate currentness."""
    try:
        _record_workflow_action(
            application_id=application_id,
            workflow_action="use_blueprint_unchanged",
            actor_label=st.session_state.get(
                f"phase9e_actor_{application_id}", "Local user"
            ),
            rerun_after_action=False,
        )
    except (Phase9EDecisionError, ValueError, RuntimeError) as exc:
        st.session_state[f"phase9e_action_error_{application_id}"] = str(exc)


def _render_workflow_actions(
    *,
    application_id: int,
    decision: dict[str, Any],
    actor_label: str,
) -> None:
    outcome = _clean(decision.get("recommended_tailoring"))
    st.write("#### Choose how to continue")
    try:
        if outcome == "optional_polish":
            st.info(
                "Optional polish is not required. The approved frozen blueprint "
                "remains usable and exportable unchanged with every section locked."
            )
            unchanged, polish = st.columns(2)
            if unchanged.button(
                "Use blueprint unchanged",
                key=f"phase9e_use_unchanged_{application_id}",
                width="stretch",
            ):
                _record_workflow_action(
                    application_id=application_id,
                    workflow_action="use_blueprint_unchanged",
                    actor_label=actor_label,
                )
            if polish.button(
                "Apply optional polish",
                key=f"phase9e_optional_polish_{application_id}",
                width="stretch",
            ):
                _record_workflow_action(
                    application_id=application_id,
                    workflow_action="apply_optional_polish",
                    actor_label=actor_label,
                )
        elif outcome == "targeted_retailor":
            st.warning(
                "Targeted retargeting is recommended for Projects and Skills, "
                "but it is not mandatory."
            )
            if st.button(
                "Apply targeted retargeting",
                type="primary",
                key=f"phase9e_targeted_{application_id}",
                width="stretch",
            ):
                _record_workflow_action(
                    application_id=application_id,
                    workflow_action="apply_targeted_retargeting",
                    actor_label=actor_label,
                )
            acknowledgement = st.checkbox(
                "I understand that important gaps will remain if I use the blueprint unchanged.",
                value=False,
                key=f"phase9e_targeted_override_ack_{application_id}",
            )
            reason = st.text_area(
                "Reason for using the blueprint unchanged",
                key=f"phase9e_targeted_override_reason_{application_id}",
            )
            if st.button(
                "Use blueprint unchanged anyway",
                key=f"phase9e_targeted_override_{application_id}",
                width="stretch",
            ):
                _record_workflow_action(
                    application_id=application_id,
                    workflow_action="use_blueprint_unchanged_override",
                    actor_label=actor_label,
                    acknowledgement=acknowledgement,
                    reason=reason,
                )
        elif outcome == "full_regeneration":
            selected_source = _clean(
                (decision.get("selection") or {}).get("selected_source")
            )
            if selected_source == "original_resume":
                _render_active_original_source_guidance(
                    application_id, decision=decision
                )
            elif selected_source == "base_resume":
                _render_active_base_resume_guidance(application_id)
            else:
                st.warning(
                    "The selected blueprint is unsuitable. Restart from the persisted "
                    "original résumé; Education and Work Experience remain protected."
                )
                if st.button(
                    "Regenerate from original résumé",
                    type="primary",
                    key=f"phase9e_regenerate_original_{application_id}",
                    width="stretch",
                ):
                    _record_workflow_action(
                        application_id=application_id,
                        workflow_action="regenerate_from_original_resume",
                        actor_label=actor_label,
                    )
        else:
            st.success(
                "The frozen blueprint can be used unchanged with all sections locked."
            )
            st.button(
                "Use blueprint unchanged",
                key=f"phase9e_reuse_unchanged_{application_id}",
                width="stretch",
                on_click=_reuse_blueprint_unchanged,
                args=(application_id,),
            )
    except (Phase9EDecisionError, ValueError, RuntimeError) as exc:
        st.error(str(exc))


def _set_change_source_mode(change_key: str, enabled: bool) -> None:
    """Set preview mode before rendering, without an extra script rerun."""
    st.session_state[change_key] = enabled


def _bind_tailoring_base(
    application_id: int,
    selection_key: str,
    selected_source: str,
    selected_id: str,
    selected_base_resume_id: str,
    selection_mode: str,
    mismatch: bool,
) -> None:
    """Bind before rendering; revalidate persisted inputs in the backend."""
    try:
        if st.session_state.get(f"phase9e_selection_{application_id}") != selection_key:
            raise Phase9EDecisionError(
                "The selected tailoring base changed. Review its preview before binding."
            )
        result = evaluate_and_bind_application_blueprint(
            application_id=application_id,
            scope_replacement_confirmed=st.session_state.get(
                f"phase9e_scope_replacement_ack_{application_id}", False
            ),
            selected_source=selected_source,
            selected_blueprint_id=selected_id,
            selected_base_resume_id=selected_base_resume_id,
            selection_mode=selection_mode,
            mismatch_acknowledged=bool(mismatch and st.session_state.get(
                f"phase9e_mismatch_ack_{application_id}_{selected_id}", False
            )),
            actor_label=st.session_state.get(f"phase9e_actor_{application_id}", "Local user"),
        )
        messages = {
            "miss": "Persisted and bound a new immutable Phase 9E decision.",
            "hit_current": "Exactly reused the already-current Phase 9E decision.",
            "hit_rebound": "Rebound the exact historical Phase 9E decision.",
        }
        st.session_state[f"phase9e_change_source_mode_{application_id}"] = False
        st.session_state[f"phase9e_flash_{application_id}"] = messages[result["cache_status"]]
    except (Phase9EDecisionError, ValueError, RuntimeError) as exc:
        st.session_state[f"phase9e_action_error_{application_id}"] = str(exc)


def render_phase9e_blueprint_selection(
    *,
    application_id: int,
    baseline_report: dict[str, Any],
) -> dict[str, Any]:
    """Render Phase 9E and return the fail-closed generation context."""
    # Binding remains persistence-authoritative. The supplied report is used
    # only for read-only source ranking so application-local preferred
    # requirements are scored consistently with the eventual preview.
    st.divider()
    st.header("Tailoring Base")
    st.caption(
        "Choose the immutable résumé base that future JD-specific tailoring "
        "should start from for this application. Phase 9E only binds the base; "
        "it does not generate, approve, or overwrite résumé content."
    )

    flash = st.session_state.pop(f"phase9e_flash_{application_id}", "")
    if flash:
        st.success(flash)
    action_error = st.session_state.pop(f"phase9e_action_error_{application_id}", "")
    if action_error:
        st.error(action_error)

    generation_context = resolve_current_phase9e_generation_context(
        application_id
    )
    # Resolution already validates the bound decision against current knowledge
    # and source identities. Reuse that exact decision within this render only.
    current = generation_context.get("decision")
    # B2.15c: an explicit historical actual-document recheck is distinct from
    # currentness of the source decision. Never unlock generation/approval here.
    if generation_context.get("status") == "stale" and isinstance(current, dict):
        st.warning(
            "The bound Tailoring Base is historical/stale. Generation remains blocked until currentness is restored."
        )
        from tailoring.phase9f_policy_transition_v312b215c import render_transition_preview
        render_transition_preview(st, application_id=application_id, decision=current)
        with st.expander("Historical bound decision"):
            _show_decision(current, heading="Historical bound decision")
        _render_decision_history(application_id)
        _render_application_result_history(application_id)
        return generation_context
    with st.expander("Binding audit details", expanded=False):
        actor_label = st.text_input(
            "Binding actor label",
            value="Local user",
            key=f"phase9e_actor_{application_id}",
            help="Audit metadata only; excluded from Phase 9E identity.",
        )
    change_key = f"phase9e_change_source_mode_{application_id}"
    changing_source = bool(st.session_state.get(change_key, False))
    active_current = _is_active_current_binding(current)

    if active_current:
        _show_active_binding(
            application_id=application_id,
            current=current,
            generation_context=generation_context,
            actor_label=actor_label,
        )
        if phase9f_d_execution_state(current) is not None:
            # Phase 9E replacement would create a legacy generation outside the
            # normal Phase 9F approval floor. Keep the frozen handoff intact until
            # a versioned Phase 9F reconfirmation contract is available.
            from tailoring.phase9f_session_handoff import render_phase9f_source_comparison
            render_phase9f_source_comparison(st, application_id)
            from tailoring.phase9f_application_confirmation_ui import render_phase9f_source_revision
            render_phase9f_source_revision(application_id=application_id)
            _render_decision_history(application_id)
            return generation_context
        if not changing_source:
            st.button(
                "Change tailoring base",
                key=f"phase9e_change_source_{application_id}",
                on_click=_set_change_source_mode,
                args=(change_key, True),
            )
            _render_decision_history(application_id)
            return generation_context

        st.warning(
            "You are previewing a possible replacement starting source. The "
            "current binding remains active until you explicitly confirm and bind "
            "a different source; the prior approved generation will remain "
            "historical and inspectable."
        )
        st.button(
            "Keep current tailoring base",
            key=f"phase9e_cancel_change_source_{application_id}",
            on_click=_set_change_source_mode,
            args=(change_key, False),
        )
        st.write("### Preview a replacement tailoring base")

    try:
        exact_jd = get_exact_job_description_for_application(application_id)
        if exact_jd is None:
            raise Phase9EDecisionError(
                "Analyze this application so its exact JD version is persisted."
            )
        active = list_reusable_global_blueprints()
        base_resume_starting_snapshot = get_phase9e_base_resume_starting_snapshot()
        resolution_identity = _tailoring_base_resolution_identity(exact_jd["raw_text"])
        recommendation = _cached_blueprint_recommendation(
            exact_jd,
            active,
            _ranking_report_snapshot(baseline_report),
            base_resume_starting_snapshot,
            resolution_identity,
        )
    except (Phase9EDecisionError, ValueError, RuntimeError) as exc:
        st.error(str(exc))
        if 'Frozen document receipt is incompatible with current JD/scope/versions' in str(exc):
            from tailoring.receipt_currentness_ui import compare_receipt_identity, receipt_refresh_guidance
            from tailoring.document_grounded_analysis import validate_document_report
            from tailoring.job_match_ab_analysis import current_ab_identity
            try:
                authority = validate_document_report(baseline_report)
                saved_identity = authority.get('identity') or {}
                current_identity = current_ab_identity(exact_jd.get('raw_text') or '')
                comparison = compare_receipt_identity(saved_identity, current_identity)
            except (ValueError, KeyError, TypeError):
                comparison = {'status': 'unavailable', 'mismatched_fields': [], 'missing_fields': []}
            st.warning(receipt_refresh_guidance(comparison))
            if comparison['mismatched_fields'] or comparison['missing_fields']:
                st.caption('Saved-vs-current receipt identity fields: ' +
                           ', '.join(comparison['mismatched_fields'] + comparison['missing_fields']))
            st.caption('Selection remains blocked until the current receipt is verified. No historical binding was modified.')
        return {
            "status": "blocked",
            "can_generate": False,
            "reasons": [str(exc)],
        }

    excluded_blueprints = recommendation.get("excluded_blueprints") or []
    if excluded_blueprints:
        st.warning(
            f"Excluded {len(excluded_blueprints)} Blueprint source(s) whose "
            "currentness or document authority could not be established. "
            "Review the exact reasons below."
        )
        with st.expander("Excluded Blueprint sources", expanded=False):
            st.dataframe(
                [
                    {
                        "Blueprint": (
                            _clean(row.get("display_name"))
                            or _clean(row.get("blueprint_id"))
                        ),
                        "Variant": _clean(row.get("variant_id")) or "primary",
                        "Reason": _clean(row.get("reason")),
                    }
                    for row in excluded_blueprints
                ],
                hide_index=True,
                width="stretch",
            )

    classification = recommendation["classification"]
    st.write(
        f"**JD role family:** {_clean(classification.get('role_family'))} "
        f"· confidence {_clean(classification.get('confidence')).title()}"
    )
    matched = classification.get("matched_terms") or []
    if matched:
        st.caption("Matched deterministic title terms: " + ", ".join(matched))

    recommended = recommendation.get("recommended_blueprint")
    recommended_source = _clean(recommendation.get("recommended_source"))
    source_rankings = recommendation.get("source_rankings") or []
    ranking_by_blueprint_id = {
        _clean(row.get("blueprint_id")): row
        for row in source_rankings
        if isinstance(row, dict)
        and row.get("source_type") == "global_blueprint"
        and _clean(row.get("blueprint_id"))
    }
    base_ranking = next((row for row in source_rankings if isinstance(row, dict) and row.get("source_type") == "base_resume"), None)
    original_ranking = next((row for row in source_rankings if isinstance(row, dict) and row.get("source_type") == "original_resume"), None)

    if isinstance(recommended, dict):
        st.success("The highest-ranked reusable same-family Blueprint variant is recommended for this JD.")
        _show_blueprint_identity(recommended)
    elif recommended_source == "base_resume" and isinstance(base_ranking, dict):
        base = base_ranking.get("base_resume") or {}
        st.success("No reusable same-family Blueprint variant exists. The current immutable Master résumé is the strongest safe neutral starting source for this JD.")
        st.write("**Master résumé:** " + (_clean(base.get("source_display_name")) or "Base Resume"))
        st.caption(f"Version {int(base.get('source_version', 0) or 0)} · {_clean(base.get('source_id'))}")
    elif recommendation.get("neutral_exact_tie"):
        st.info(
            "No reusable same-family Blueprint variant exists. The Base Resume "
            "and Original résumé are exactly tied on the deterministic comparison. "
            "The Application source résumé is selected by the compatibility-preserving "
            "neutral-source tie-break; Master résumé remains available manually."
        )
    else:
        st.warning("No reusable same-family Blueprint variant exists. The Application source résumé is the strongest available safe neutral starting source; cross-family Blueprints remain visible but are not selected automatically.")
    st.write("**Recommendation confidence:** " + _clean(recommendation.get("recommendation_confidence")).title())
    for reason in recommendation.get("reasons") or []:
        st.write(f"- {reason}")

    if source_rankings:
        st.write("#### Tailoring base comparison")
        st.dataframe(
            [
                {
                    "Rank": row.get("diagnostic_rank"),
                    "Source": (
                        "Application source résumé" if row.get("source_type") == "original_resume"
                        else ("Master résumé — " + (_clean((row.get("base_resume") or {}).get("source_display_name")) or "current master")) if row.get("source_type") == "base_resume"
                        else (_clean((row.get("blueprint") or {}).get("display_name")) or _clean((row.get("blueprint") or {}).get("role_family_label")))
                    ),
                    "Variant": "—" if row.get("source_type") in {"original_resume", "base_resume"} else (_clean((row.get("blueprint") or {}).get("variant_label")) or "Primary"),
                    "Family": "Application source" if row.get("source_type") == "original_resume" else "Neutral master source" if row.get("source_type") == "base_resume" else _clean((row.get("blueprint") or {}).get("role_family_label")),
                    "Job Match": score_text(score_value(row.get("comparison"), "deterministic_alignment_score")),
                    "Analysis source": (row.get("comparison") or {}).get("analysis_source") or 'Legacy profile/text comparison',
                    "Required/Core": f"{score_text(score_value(row.get('comparison'), 'required_core_coverage_score'), '%')}",
                    "Preferred": f"{score_text(score_value(row.get('comparison'), 'preferred_coverage_score'), '%')}",
                    "Evidence": f"{score_text(score_value(row.get('comparison'), 'evidence_strength_score'), '%')}",
                    "Important gaps": int((row.get("comparison") or {}).get("important_gap_count", 0) or 0),
                    "Recommended": "Yes" if row.get("recommended") else "",
                }
                for row in source_rankings
            ],
            hide_index=True, width="stretch",
        )
        st.caption(
            "Resolver context · "
            f"scorer {resolution_identity['scoring_version']} · "
            f"taxonomy {resolution_identity['capability_taxonomy_version']} · "
            f"registry {resolution_identity['technology_registry_version']}"
        )
        st.caption("Comparable source analyses use this session's exact JD. An exact Application résumé reuses its frozen initial document receipt; Master résumé is analyzed independently. Legacy sources without document authority are excluded from document comparisons.")

    recommended_id = _clean((recommended or {}).get("blueprint_id"))
    original_key = "original_resume"
    base_key = "base_resume" if isinstance(base_ranking, dict) else ""
    options, option_rows = _ordered_tailoring_base_options(
        source_rankings,
        recommended_blueprint_id=recommended_id,
    )

    # Defensive fallbacks should only matter for incomplete historical rows.
    if original_key not in options:
        options.append(original_key)
        option_rows[original_key] = None
    if base_key and base_key not in options:
        options.append(base_key)
        option_rows[base_key] = base_ranking
    for blueprint in recommendation["active_blueprints"]:
        blueprint_id = _clean(blueprint.get("blueprint_id"))
        if not blueprint_id:
            continue
        recommended_key = f"recommended:{blueprint_id}"
        manual_key = f"manual:{blueprint_id}"
        if recommended_key in options or manual_key in options:
            continue
        key = recommended_key if blueprint_id == recommended_id else manual_key
        options.append(key)
        option_rows[key] = blueprint

    recommended_option_key = (
        f"recommended:{recommended_id}"
        if recommended_id
        else base_key
        if recommended_source == "base_resume" and base_key
        else original_key
    )
    recommended_option_index = (
        options.index(recommended_option_key)
        if recommended_option_key in options
        else 0
    )

    selection_widget_key = f"phase9e_selection_{application_id}"
    # A newly registered immutable source must not retain the old option label
    # or confirmation through a widget with the same generic 'base_resume' ID.
    import hashlib
    options_scope = hashlib.sha256(json.dumps([
        (base_resume_starting_snapshot or {}).get('source_identity'), options,
    ],sort_keys=True,default=str).encode()).hexdigest()
    options_scope_key = selection_widget_key+'_options_scope'
    if st.session_state.get(options_scope_key) not in (None, options_scope):
        st.session_state.pop(selection_widget_key,None)
        st.session_state.pop(f'phase9e_scope_replacement_ack_{application_id}',None)
    st.session_state[options_scope_key] = options_scope
    if active_current and selection_widget_key not in st.session_state:
        current_selection = (current or {}).get("selection") or {}
        current_source = _clean(current_selection.get("selected_source"))
        if current_source == "original_resume":
            st.session_state[selection_widget_key] = original_key
        elif current_source == "base_resume" and base_key:
            st.session_state[selection_widget_key] = base_key
        else:
            current_blueprint_id = _clean((current_selection.get("selected_blueprint") or {}).get("blueprint_id"))
            current_option = next((key for key, row in option_rows.items() if key not in {original_key, base_key} and isinstance(row, dict) and _clean(row.get("blueprint_id")) == current_blueprint_id), "")
            if current_option:
                st.session_state[selection_widget_key] = current_option

    selection_key = st.selectbox(
        "Tailoring base",
        options=options,
        index=(
            recommended_option_index
            if selection_widget_key not in st.session_state
            else None
        ),
        format_func=lambda value: (
            (("Recommended — " if recommended_source == "original_resume" and not recommended_id else "") + "Application source résumé" + _score_suffix((original_ranking or {}).get("comparison") if isinstance(original_ranking, dict) else None))
            if value == original_key
            else _base_resume_label(base_ranking or {}, recommended=(recommended_source == "base_resume" and not recommended_id))
            if value == base_key
            else _blueprint_label(
                option_rows[value] or {},
                recommended=value.startswith("recommended:"),
                comparison=ranking_by_blueprint_id.get(_clean((option_rows[value] or {}).get("blueprint_id")), {}).get("comparison"),
                role_family_match=bool(ranking_by_blueprint_id.get(_clean((option_rows[value] or {}).get("blueprint_id")), {}).get("role_family_match")),
            )
        ),
        key=selection_widget_key,
        help="Choose the immutable résumé base used before JD-specific tailoring. Changing this dropdown only previews the choice; the base is not rebound until you explicitly confirm below.",
    )
    selected_source = "original_resume" if selection_key == original_key else "base_resume" if selection_key == base_key else "global_blueprint"
    selected_blueprint = option_rows[selection_key] if selected_source == "global_blueprint" else None
    selected_id = _clean((selected_blueprint or {}).get("blueprint_id"))

    _render_tailoring_base_snapshot_preview(
        application_id=application_id,
        selection_key=selection_key,
        selected_source=selected_source,
        baseline_report=baseline_report,
        base_resume_starting_snapshot=base_resume_starting_snapshot,
        selected_blueprint=selected_blueprint,
    )
    selected_base_resume_id = ""
    if selected_source == "base_resume":
        selected_base_resume_id = _clean(((base_ranking or {}).get("base_resume") or {}).get("source_id"))
    selection_mode = (
        "recommended" if selected_source == recommended_source and (selected_source != "global_blueprint" or selection_key.startswith("recommended:"))
        else "original_resume" if selected_source == "original_resume"
        else "manual"
    )
    current_selection = (current or {}).get("selection") or {}
    current_source = _clean(current_selection.get("selected_source"))
    current_blueprint_id = _clean((current_selection.get("selected_blueprint") or {}).get("blueprint_id"))
    current_base_resume_id = ""
    if current_source == "base_resume":
        current_base_resume_id = _clean((((current or {}).get("starting_snapshot") or {}).get("source_identity") or {}).get("source_id"))
    selected_source_id = selected_base_resume_id if selected_source == "base_resume" else selected_id
    current_source_id = current_base_resume_id if current_source == "base_resume" else current_blueprint_id
    if active_current and selected_source == current_source and selected_source_id == current_source_id:
        selection_mode = _clean(current_selection.get("selection_mode"))

    mismatch = bool(
        selected_blueprint
        and _clean(selected_blueprint.get("role_family_id"))
        != _clean(classification.get("role_family_id"))
    )
    mismatch_acknowledged = False
    if mismatch:
        st.error(
            "The selected active blueprint belongs to a different role family. "
            "Phase 9E will recommend restarting from the Application source résumé."
        )
        mismatch_acknowledged = st.checkbox(
            "I explicitly choose this different-family blueprint and accept the mismatch warning.",
            value=False,
            key=f"phase9e_mismatch_ack_{application_id}_{selected_id}",
        )

    preview: dict[str, Any] | None = None
    preview_matches_current = False
    if not mismatch or mismatch_acknowledged:
        try:
            preview = preview_application_blueprint_decision(
                application_id=application_id,
                selected_source=selected_source,
                selected_blueprint_id=selected_id,
                selected_base_resume_id=selected_base_resume_id,
                selection_mode=selection_mode,
                mismatch_acknowledged=mismatch_acknowledged,
            )
            preview_matches_current = _preview_matches_active_binding(
                preview, current
            )
            if preview_matches_current:
                st.info(
                    "This preview selects the already-active immutable starting "
                    "source. Keep the current binding or choose a different source."
                )
            else:
                if (
                    generation_context.get("status") == "legacy"
                    and not active_current
                ):
                    _render_scope_transition_summary(
                        preview=preview,
                        generation_context=generation_context,
                    )
                    with st.expander(
                        "Review proposed source diagnostics",
                        expanded=False,
                    ):
                        _show_decision(
                            preview,
                            heading="Tailoring base decision",
                        )
                else:
                    _show_decision(
                        preview,
                        heading=(
                            "Proposed replacement decision"
                            if active_current
                            else "Tailoring base decision"
                        ),
                    )
        except (Phase9EDecisionError, ValueError, RuntimeError) as exc:
            st.error(str(exc))

    if preview is not None and not preview_matches_current:
        ack_scope_key=f'phase9e_replacement_ack_scope_{application_id}'
        ack_scope=_clean(preview.get('decision_fingerprint'))
        if st.session_state.get(ack_scope_key) not in (None,ack_scope):
            st.session_state.pop(f'phase9e_scope_replacement_ack_{application_id}',None)
        st.session_state[ack_scope_key]=ack_scope
        replacement_confirmed = st.checkbox(
            "I confirm replacing the current application scope. Any prior approved "
            "generation and Phase 8 verification will remain historical and inspectable.",
            value=False,
            key=f"phase9e_scope_replacement_ack_{application_id}",
        )
        st.caption(
            "Until this is confirmed, the existing generation, approval, fitting, "
            "export, Phase 8, and Phase 9B scope remains current."
        )
        action_label = (
            "Use Application source résumé as tailoring base"
            if selected_source == "original_resume"
            else "Use Master résumé as tailoring base"
            if selected_source == "base_resume"
            else "Use selected Blueprint as tailoring base"
        )
        st.button(
            action_label,
            type="primary",
            width="stretch",
            key=f"phase9e_bind_{application_id}",
            disabled=not replacement_confirmed,
            on_click=_bind_tailoring_base,
            args=(application_id, selection_key, selected_source, selected_id,
                  selected_base_resume_id, selection_mode, mismatch),
        )

    if active_current:
        pass
    elif current is None:
        if generation_context.get("status") == "legacy":
            st.info(
                "Phase 9E is optional for this legacy session. Its existing generation "
                "scope remains current until a new starting source is explicitly confirmed."
            )
        else:
            st.warning(
                "No Phase 9E tailoring base is active. Generation is blocked "
                "until a source is explicitly confirmed."
            )
    elif current.get("scope_activation_status") != "active":
        if generation_context.get("status") == "legacy":
            st.info(
                "This saved Phase 9E decision is not active because scope replacement "
                "was not explicitly confirmed under the legacy-compatibility policy. "
                "The legacy generation scope remains current."
            )
        else:
            st.warning(
                "This Phase 9E decision is awaiting explicit scope replacement "
                "confirmation, so generation remains blocked."
            )
        with st.expander(
            "View saved unconfirmed Phase 9E decision",
            expanded=False,
        ):
            _show_decision(current, heading="Unconfirmed Phase 9E decision")
    elif current.get("current_scope_status") == "stale":
        st.error(
            "The bound Phase 9E decision is historical/stale. It remains "
            "inspectable, but generation is blocked until the current scope is rebound."
        )
        for reason in current.get("stale_reasons") or []:
            st.write(f"- {reason}")
        _show_decision(current, heading="Historical bound decision")
    _render_decision_history(application_id)
    _render_application_result_history(application_id)

    return generation_context
