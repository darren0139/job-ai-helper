"""
app.py — Streamlit of the Job AI Helper capstone app.

Run locally:
    streamlit run app.py
"""

from __future__ import annotations

from tailoring.ui_timing import finish_ui_timing, profiled_ui_scope, start_ui_timing, timed_ui_call
from tailoring.phase9f_navigation_state import bind_workspace_view, view_expander, view_tabs

_ui_startup = start_ui_timing("script_startup")
_ui_imports = start_ui_timing("startup_imports_and_definitions")

import json
import sqlite3
import os
import tempfile
import uuid
from analysis_stability.requirement_presentation import saved_overall_score, score_text, score_value, unavailable_score_reason

from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

# Load local .env before project modules read configuration.
load_dotenv()

import pandas as pd
import streamlit as st
from analysis_stability.analysis_cache_mode import (
    ANALYSIS_CACHE_MODE_OPTIONS,
    resolve_analysis_cache_mode,
)
from pypdf import PdfReader
# ---------------------------------------------------------------------------
# Streamlit Cloud secrets -> environment variables
# ---------------------------------------------------------------------------
# llm.py reads environment variables when it is imported.
# Therefore, copy st.secrets into os.environ BEFORE importing analyzer.py / llm.py.
try:
    for key in (
        "MODEL",
        "ANALYSIS_MODEL",
        "CHAT_MODEL",
        "LOCAL_LLM_MODEL",
        "REPHRASE_MODEL",
        "REASONING_EFFORT",
        "ANALYSIS_REASONING_EFFORT",
        "CHAT_REASONING_EFFORT",
        "REPHRASE_REASONING_EFFORT",
        "LLM_SEED",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "OLLAMA_API_BASE",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "GROQ_API_KEY",
        "CAPABILITY_RAG_MODE",
        "CAPABILITY_RAG_TOP_K",
        "CAPABILITY_RAG_VECTOR_THRESHOLD",
    ):
        if key in st.secrets and key not in os.environ:
            os.environ[key] = str(st.secrets[key])
except Exception:
    # Local development without Streamlit secrets is fine.
    # llm.py can still read your local .env through python-dotenv.
    pass


from tailoring.skills_section_tailor import tailor_skills_section, skill_lines_to_plain_text
from tailoring.adaptive_skill_selection_v2 import (
    apply_adaptive_skill_selection,
    supported_skill_options,
)
from tailoring.adaptive_project_selection_v3 import (
    apply_adaptive_project_selection,
    generated_project_options,
    select_auto_project_count,
)

from resume_builder.project_header_format import project_evidence_preview

from resume_builder.docx_projects_skills_replacer import (
    DEFAULT_MINIMUM_TOTAL_SKILLS,
    save_uploaded_docx_for_editing,
    get_latest_saved_docx_for_application,
    generate_tailored_resume_copy_fit_one_page,
    resolve_effective_fitting_bullet_ceiling,
    resolve_fitting_bullet_allocation_mode,
    generate_tailored_resume_copy,
    extract_docx_preview_text,
    convert_docx_to_pdf_if_possible,
    pdf_to_preview_html,
    cleanup_old_tailored_outputs_for_application,
    cleanup_application_resume_files,
)
from resume_builder.fitting_provenance import (
    PHASE6C_SEARCH_ALGORITHM_VERSION,
)

from parse import read_resume_pdf, read_resume_docx, _MIN_JD_CHARS


from database.user_profile_manager import (
    init_user_profile_library,
    create_evidence_item,
    get_evidence_items,
    delete_evidence_item,
    update_evidence_item,
    clear_evidence_library,
    get_resume_format_preferences,
    update_resume_format_preferences,
    migrate_legacy_project_titles_to_structured_metadata,
)

from tailoring.application_profile_ui import render_application_profile
from tailoring.browser_capture_ui import render_browser_capture_inbox
from browser_integration.streamlit_runtime import ensure_streamlit_browser_bridge

from tailoring.project_section_tailor import (
    tailor_projects_section,
    estimate_project_section_length,
    build_project_candidate_pool,
)
from tailoring.combined_project_bullet_sources_v2_7 import (
    POLICY_VERSION as COMBINED_BULLET_POLICY_VERSION,
)
from tailoring.stable_tailoring_ranking import (
    build_project_selection_preview,
)





from analyzer import (
    extract_resume_profile,
    extract_jd_profile,
    analyse_keyword_match,
    analyse_bullets,
    analyse_jargon,
    analyse_structure,
    analyse_degree_alignment,
    summarise_overall,
    compute_overall_score,
)
from analysis_stability import build_stable_analysis
from tailoring.document_grounded_analysis import DOCUMENT_ANALYSIS_VERSION
from tailoring.jd_user_input_overrides import (
    PREFERRED_REQUIREMENTS_HELP,
    PREFERRED_REQUIREMENTS_LABEL,
    apply_application_session_jd_user_inputs,
    canonical_jd_profile_for_application_session,
    normalise_requirement_override_lines,
    preferred_requirement_override_cache_identity,
    refresh_application_session_analysis_report,
)
from database.db_manager import (
    init_db,
    create_empty_application_session,
    save_application,
    update_application_report,
    update_application_cover_letter,
    rename_application_session,
    delete_application_session,
    get_recent_applications,
    get_application_by_id,
)
from database.application_tracking_manager import (
    delete_application_tracking,
    init_application_tracking_schema,
)
from database.analysis_cache_manager import (
    ANALYSIS_CACHE_VERSION,
    activate_analysis_snapshot,
    build_analysis_input_fingerprint,
    delete_application_analysis_versions,
    find_cached_analysis,
    find_reusable_analysis,
    init_analysis_cache,
    prepare_reusable_analysis_report,
    persist_explicit_application_analysis,
)
from database.application_blueprint_manager import (
    delete_application_blueprint_decisions,
    init_application_blueprint_decisions,
)
from database.phase9f_application_confirmation_manager import (
    delete_phase9f_application_confirmation,
    init_phase9f_application_confirmation_schema,
)
from database.phase9f_application_execution_manager import (
    delete_phase9f_application_execution,
    init_phase9f_application_execution_schema,
)
from database.phase9f_tailoring_execution_manager import (
    create_application_jd_rephrase_batch_generation,
    create_application_jd_rephrase_generation,
    delete_phase9f_tailoring_execution,
    get_phase9f_tailoring_execution,
    run_phase9f_normal_fit,
    run_phase9f_normal_generation,
    run_phase9f_tailoring_fit,
    run_phase9f_tailoring_projects_skills,
)
from database.global_blueprint_manager import init_global_blueprint_registry
from database.application_resume_result_manager import (
    delete_application_resume_results,
    get_current_application_resume_result,
    init_application_resume_results,
)
from database.application_cover_letter_manager import (
    delete_application_cover_letters,
    init_application_cover_letters,
)
from database.tailoring_version_manager import (
    TAILORING_PERSISTENCE_VERSION,
    delete_application_tailoring_generations,
    get_restorable_application_tailoring,
    init_application_tailoring_versions,
    save_application_tailoring_generation,
)
from database.tailoring_verification_manager import (
    delete_application_tailoring_verifications,
    init_tailoring_verifications,
)
from database.evidence_opportunity_manager import (
    delete_application_evidence_opportunities,
)
from database.tailoring_generation_control import (
    clear_low_confidence_project_selection_override,
    delete_application_generation_control,
    ensure_mutable_tailoring_generation,
    find_cached_tailoring_generation,
    get_application_generation_control,
    get_low_confidence_project_selection_override,
    get_tailoring_generation,
    list_tailoring_generations,
    init_tailoring_generation_control,
    record_generation_metadata,
    set_low_confidence_project_selection_override,
)
from tailoring.tailoring_generation_fingerprint import (
    build_generation_action_plan,
    build_tailoring_input_fingerprint,
    constrain_generation_control_to_phase9e,
    get_effective_generation_sections,
    resolve_locked_sections,
    stable_content_fingerprint,
)
from tailoring.phase9b_blueprint_ui import (
    render_blueprint_candidate_promotion,
)
from tailoring.phase9c_blueprint_evaluation_ui import (
    render_phase9c_blueprint_evaluation,
)
from tailoring.phase9d_global_blueprint_ui import (
    render_phase9d_global_blueprints,
)
from tailoring.blueprint_tag_library_ui import (
    render_blueprint_tag_library,
)
from tailoring.phase9e_blueprint_selection_ui import (
    render_phase9e_blueprint_selection,
)
from database.global_master_resume_manager import (
    init_global_master_resume_registry,
)
from tailoring.phase9f_orchestrator_ui import render_phase9f_jd_intake
from tailoring.phase9f_master_resume_ui import render_phase9f_master_resume
from tailoring.phase9f_application_confirmation import (
    PHASE9F_D_EXECUTION_NOT_STARTED_STATUS,
)
from tailoring.phase9f_application_execution_ui import (
    render_phase9f_reuse_execution,
)
from tailoring.phase9f_tailoring_execution_ui import (
    render_phase9f_tailoring_execution,
    render_phase9f_tailoring_execution_status,
)
from tailoring.tailoring_debug_ui import (
    render_lazy_fitting_debug,
    render_lazy_full_debug_bundle,
)
from tailoring.phase9f_tailoring_execution import (
    build_execution_debug_summary,
    generation_controls_are_locked,
    has_durable_generation_settings_binding,
)
from tailoring.phase9f_preview_state import (
    resolve_phase9f_preview_generation,
)
from tailoring.jd_specific_rephrase_preview import (
    build_jd_score_optimization_review,
    build_rephrase_batch_contexts,
    build_rephrase_preview_context,
    build_rephrased_generation_candidate,
    build_rephrase_fresh_score_comparison,
    evaluate_rephrase_candidate,
    suggest_jd_specific_rephrase,
    suggest_jd_specific_rephrases_batch,
)
from tailoring.phase9e_application_result_ui import (
    render_phase9e_application_result,
)
from tailoring.phase9e1_resume_workspace_ui import (
    get_resume_workspace_context,
    should_clear_phase9e_session_state,
    start_new_resume_from_current_tailoring_base,
    workspace_requires_edit_draft,
)
from tailoring.phase9e1_workflow_ui import (
    render_application_workflow_overview,
    render_current_legacy_resume_result,
)
from tailoring.phase9e1_blueprint_lifecycle_ui import (
    load_blueprint_lifecycle_state,
    render_state_aware_blueprint_lifecycle,
)
from tailoring.application_output_integrations_ui import (
    render_application_output_cover_letter,
)
from tailoring.application_tracker_ui import render_application_tracker
from tailoring.phase9a_evidence_opportunity_ui import (
    render_evidence_opportunity_analysis,
)
from tailoring.phase8_verification_ui import (
    render_phase8_verification,
)
from tailoring.generation_controls_ui import (
    render_tailoring_generation_controls,
    render_tailoring_section_update_scope,
    restore_generation_to_session,
)

from database.jd_library_manager import (
    init_jd_library,
    save_or_link_job_description_for_application,
    save_or_update_job_description_for_application,
    get_recent_job_descriptions,
    get_job_description_by_id,
    get_job_description_by_application_id,
    get_exact_job_description_for_application,
    delete_job_description,
    delete_job_description_by_application_id,
    unlink_job_description_from_application,
)

from database.chat_history_manager import (
    init_chat_history,
    add_application_chat_message,
    get_application_chat_messages,
    clear_application_chat_history,
    add_rag_chat_message,
    get_rag_chat_messages,
    clear_rag_chat_history,
)

from rag.jd_chroma_rag import (
    index_job_description_to_chroma,
    delete_job_description_from_chroma,
    rebuild_chroma_index,
    get_chroma_index_count,
    get_common_jd_terms,
    compare_resume_to_common_market_skills,
    answer_jd_library_question_chroma,
)


from tailoring.canonical_bullet_suggester import (
    suggest_canonical_project_bullets,
    canonical_bullets_to_description,
)


from database.job_discovery_manager import init_job_discovery_schema
from job_discovery.ui import render_job_finder
from taxonomy_discovery.review_ui import render_capability_discovery_review
from taxonomy_discovery.maintenance_ui import render_taxonomy_maintenance

from report import render_markdown
from api_cost import (
    summarise_api_calls,
    summarise_api_calls_by_action,
)
from llm import (
    ask_text,
    drain_call_ledger,
    get_active_model,
    get_model_options,
    reset_call_ledger,
    set_runtime_model,
)

from prompts import COVER_LETTER_PROMPT, COVER_LETTER_REVISION_PROMPT
from tailoring.ollama_performance_settings import is_local_ollama_model as _ollama_perf_is_local_model


# Start/reuse the localhost browser bridge only under Streamlit.
_browser_bridge_resource = ensure_streamlit_browser_bridge()

VALID_DEGREES = ["RTIS", "IMGD", "UXGD", "BFA"]
ATS_PASS_THRESHOLD = 60


ANALYSIS_QA_PROMPT = """
Instruction:
Answer the user's question about the resume-job analysis report.

Context:
You are an AI job application assistant. The user has already analysed a resume
against a job description. Use the analysis report to explain the result and give
practical improvement advice.

Constraints:
- Use only the provided analysis report.
- Do not invent resume experience, companies, skills, or achievements.
- If the report does not contain enough information, say so clearly.
- Give practical advice that is honest and suitable for a student or junior applicant.
- Do not rewrite the full resume.
- Keep the answer concise and easy to understand.

Output:
Return a clear plain-text answer.
"""


# ---------------------------------------------------------------------------
# Session-state helpers
# ---------------------------------------------------------------------------

def init_session_state() -> None:
    """Initialize Streamlit session-state keys used by the app."""
    st.session_state.setdefault("input_reset_counter", 0)
    st.session_state.setdefault("revision_history", [])
    st.session_state.setdefault("analysis_chat", [])
    st.session_state.setdefault("rag_resume_profile", None)
    st.session_state.setdefault("rag_resume_source", "")


def _api_usage_key(application_id: int | None) -> str:
    suffix = (
        str(application_id)
        if application_id is not None
        else "unsaved"
    )
    return f"api_usage_calls_{suffix}"


def _seed_api_calls_from_report(
    report: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    if not isinstance(report, dict):
        return []
    summary = report.get("api_cost_summary", {}) or {}
    return [
        dict(call)
        for call in summary.get("calls", []) or []
        if isinstance(call, dict)
    ]


def _last_action_event_key(
    application_id: int | None,
    action: str,
) -> str:
    suffix = (
        str(application_id)
        if application_id is not None
        else "unsaved"
    )
    return f"last_api_action_event_{suffix}_{action}"


def record_zero_cost_action_event(
    *,
    application_id: int | None,
    action: str,
    note: str,
) -> None:
    st.session_state[
        _last_action_event_key(application_id, action)
    ] = {
        "action": action,
        "captured_at": datetime.now().isoformat(timespec="seconds"),
        "call_count": 0,
        "input_tokens": 0,
        "cached_input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "elapsed_seconds": 0.0,
        "estimated_total_cost_usd": 0.0,
        "unknown_cost_call_count": 0,
        "cost_estimate_complete": True,
        "note": str(note or ""),
        "source": "cache_or_local",
    }



def _arm_jd_score_optimizer_for_generation(
    *,
    application_id: int,
    generation_id: str | None,
) -> None:
    """Arm one optimization pass for one explicit combined Generate action."""
    pending_key = (
        "jd_score_optimizer_pending_generation_"
        f"{application_id}"
    )
    enabled_key = (
        "jd_score_optimizer_enabled_"
        f"{application_id}"
    )
    cleaned_generation_id = str(
        generation_id or ""
    ).strip()

    if (
        bool(
            st.session_state.get(
                enabled_key,
                False,
            )
        )
        and cleaned_generation_id
    ):
        st.session_state[pending_key] = (
            cleaned_generation_id
        )
    else:
        st.session_state.pop(
            pending_key,
            None,
        )


def append_api_usage(
    *,
    application_id: int | None,
    action: str,
    report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    calls = drain_call_ledger()
    captured_at = datetime.now().isoformat(timespec="seconds")
    for index, call in enumerate(calls, start=1):
        call["action"] = action
        call["action_call_index"] = index
        call["captured_at"] = captured_at

    key = _api_usage_key(application_id)
    existing = st.session_state.get(key)
    if not isinstance(existing, list):
        existing = _seed_api_calls_from_report(report)

    existing.extend(calls)
    st.session_state[key] = existing

    action_summary = summarise_api_calls(calls)
    st.session_state[
        _last_action_event_key(application_id, action)
    ] = {
        **action_summary,
        "action": action,
        "captured_at": captured_at,
        "note": "",
        "source": "api",
    }

    summary = summarise_api_calls(existing)
    if isinstance(report, dict):
        report["api_cost_summary"] = summary
    return summary


def render_ai_action_subtotal(
    *,
    application_id: int | None,
    actions: list[str],
    label: str = "Last use subtotal",
) -> None:
    events = [
        st.session_state.get(
            _last_action_event_key(application_id, action)
        )
        for action in actions
    ]
    events = [
        event
        for event in events
        if isinstance(event, dict)
    ]
    if not events:
        return

    call_count = sum(
        int(event.get("call_count", 0) or 0)
        for event in events
    )
    total_tokens = sum(
        int(event.get("total_tokens", 0) or 0)
        for event in events
    )
    cost = sum(
        float(event.get("estimated_total_cost_usd", 0.0) or 0.0)
        for event in events
    )
    notes = [
        str(event.get("note") or "").strip()
        for event in events
        if str(event.get("note") or "").strip()
    ]

    st.caption(
        f"**{label}:** ${cost:.6f} USD · "
        f"{call_count} model call(s) · {total_tokens:,} tokens"
    )
    for note in dict.fromkeys(notes):
        st.caption(note)


def get_api_usage_summary(
    application_id: int | None,
    report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    key = _api_usage_key(application_id)
    calls = st.session_state.get(key)
    if not isinstance(calls, list):
        calls = _seed_api_calls_from_report(report)
        if calls:
            st.session_state[key] = calls
    return summarise_api_calls(
        calls if isinstance(calls, list) else []
    )


def reset_current_application() -> None:
    """Clear the current in-memory application and reset input widgets."""
    st.session_state.pop("latest_report", None)
    st.session_state.pop("cover_letter", None)
    st.session_state.pop("resume_filename", None)
    st.session_state.pop("current_application_id", None)
    st.session_state["revision_history"] = []
    st.session_state["analysis_chat"] = []

    # Changing widget keys forces Streamlit to show fresh upload/text inputs.
    st.session_state["input_reset_counter"] += 1


# ---------------------------------------------------------------------------
# LLM feature functions
# ---------------------------------------------------------------------------

def generate_cover_letter(report: dict) -> str:
    """Generate a tailored cover letter using the completed resume analysis report."""
    resume_profile = report.get("resume_profile", {})
    jd_profile = report.get("jd_profile", {})
    keyword_match = report.get("keyword_match", {})
    degree_alignment = report.get("degree_alignment", {})
    summary = report.get("summary", "")

    user_prompt = f"""
RÉSUMÉ PROFILE:
{json.dumps(resume_profile, indent=2, ensure_ascii=False)}

JOB DESCRIPTION PROFILE:
{json.dumps(jd_profile, indent=2, ensure_ascii=False)}

KEYWORD MATCH ANALYSIS:
{json.dumps(keyword_match, indent=2, ensure_ascii=False)}

DEGREE ALIGNMENT:
{json.dumps(degree_alignment, indent=2, ensure_ascii=False)}

ANALYSIS SUMMARY:
{summary}

TASK:
Write a tailored cover letter for this job application.
"""

    cover_letter = ask_text(
        COVER_LETTER_PROMPT,
        user_prompt,
        temperature=0.4,
        max_tokens=900,
    ).strip()

    if not cover_letter:
        raise RuntimeError("The AI returned an empty cover letter.")

    return cover_letter


def revise_cover_letter(
    report: dict,
    current_letter: str,
    revision_request: str,
) -> str:
    """Revise the current cover letter based on the user's follow-up request."""
    if not current_letter.strip():
        raise ValueError("There is no existing cover letter to revise.")

    if not revision_request.strip():
        raise ValueError("Please enter a revision request first.")

    resume_profile = report.get("resume_profile", {})
    jd_profile = report.get("jd_profile", {})

    user_prompt = f"""
RÉSUMÉ PROFILE:
{json.dumps(resume_profile, indent=2, ensure_ascii=False)}

JOB DESCRIPTION PROFILE:
{json.dumps(jd_profile, indent=2, ensure_ascii=False)}

CURRENT COVER LETTER:
{current_letter}

USER REVISION REQUEST:
{revision_request}

TASK:
Revise the cover letter according to the user's request.
"""

    revised_letter = ask_text(
        COVER_LETTER_REVISION_PROMPT,
        user_prompt,
        temperature=0.4,
        max_tokens=900,
    ).strip()

    if not revised_letter:
        raise RuntimeError("The AI returned an empty revised cover letter.")

    return revised_letter


def answer_analysis_question(report: dict, question: str) -> str:
    """Answer a follow-up question about the current analysis report."""
    if not question.strip():
        raise ValueError("Please enter a question first.")

    user_prompt = f"""
ANALYSIS REPORT:
{json.dumps(report, indent=2, ensure_ascii=False)}

USER QUESTION:
{question}
"""

    answer = ask_text(
        ANALYSIS_QA_PROMPT,
        user_prompt,
        temperature=0.3,
        max_tokens=1000,
        route="chat",
    ).strip()

    if not answer:
        raise RuntimeError("The AI returned an empty answer.")

    return answer


def render_application_analysis_chat(
    *,
    application_id: int | None,
    analysis_report: dict[str, Any],
    persisted_report: dict[str, Any],
) -> None:
    """Render the existing persistent application-analysis chat.

    Immutable Phase 9E application results short-circuit the legacy tailoring
    workflow with ``st.stop()``. Rendering this shared component before that
    stop keeps the existing application-scoped chat available without creating
    or mutating a résumé draft.
    """
    st.divider()
    st.header("Ask About This Analysis")

    if application_id is None:
        st.info(
            "Save or load an application session before using saved chat."
        )
        return

    st.caption("Chat history is saved for this application session.")

    saved_analysis_messages = get_application_chat_messages(application_id)

    if saved_analysis_messages:
        for message in saved_analysis_messages:
            if message["role"] == "user":
                st.markdown(f"**You:** {message['content']}")
            else:
                st.markdown(f"**AI:** {message['content']}")
    else:
        st.caption("No questions asked for this session yet.")

    analysis_question = st.text_input(
        "Ask a question about the analysis",
        placeholder="Example: What should I improve first?",
        key=f"analysis_question_{application_id}",
    )

    chat_col, clear_col = st.columns([0.75, 0.25])

    with chat_col:
        if st.button(
            "Ask AI About Analysis",
            width="stretch",
            key=f"ask_analysis_ai_{application_id}",
        ):
            try:
                reset_call_ledger()
                with st.spinner("Answering question..."):
                    answer = answer_analysis_question(
                        analysis_report,
                        analysis_question,
                    )

                add_application_chat_message(
                    application_id,
                    "user",
                    analysis_question,
                )
                add_application_chat_message(
                    application_id,
                    "assistant",
                    answer,
                )

                append_api_usage(
                    application_id=application_id,
                    action="ask_analysis_ai",
                    report=persisted_report,
                )
                st.session_state["latest_report"] = persisted_report
                update_application_report(
                    application_id=application_id,
                    resume_filename=st.session_state.get(
                        "resume_filename",
                        "",
                    ),
                    report=persisted_report,
                )
                st.rerun()

            except ValueError as exc:
                st.warning(str(exc))
            except RuntimeError as exc:
                st.error(f"LLM/API error: {exc}")
            except Exception as exc:
                st.error(
                    "Unexpected error while answering question: "
                    f"{exc}"
                )

        render_ai_action_subtotal(
            application_id=application_id,
            actions=["ask_analysis_ai"],
            label="Ask AI About Analysis subtotal",
        )

    with clear_col:
        if st.button(
            "Clear Chat",
            width="stretch",
            key=f"clear_analysis_chat_{application_id}",
        ):
            clear_application_chat_history(application_id)
            st.rerun()


def render_application_analysis_details(
    *,
    report: dict[str, Any],
    current_application_id: int | None,
) -> None:
    """Render diagnostic analysis, reports, and usage as secondary details."""
    stable_analysis = report.get("stable_analysis", {}) or {}

    if stable_analysis:
        stable_score = score_value(stable_analysis)
        if stable_score is None:
            st.info(f"Role alignment: Unavailable. {unavailable_score_reason(stable_analysis)}")
        else:
            stable_band = str(stable_analysis.get("alignment_band") or "not classified")
            st.info(f"Role alignment: {stable_score}/100 — {stable_band.title()}")
            st.caption(
                "This evidence-linked score uses fixed Python weights and "
                "constrained match labels. It is an alignment estimate, "
                "not an ATS acceptance probability."
            )

        resolver_context = (
            (report.get("meta") or {})
            .get("stable_analysis_currentness")
            or {}
        )
        if resolver_context.get("stale_requires_refresh"):
            st.warning("Saved analysis is stale after a knowledge change. Saved JD/evidence inputs are unavailable; restore them and use Analyze Resume to refresh. Historical analysis is retained.")
        st.caption(
            "Deterministic resolver context · "
            f"scorer {stable_analysis.get('scoring_version', 'unknown')} · "
            f"taxonomy {stable_analysis.get('capability_taxonomy_version', 'unknown')} · "
            f"registry {stable_analysis.get('technology_registry_version', 'unknown')}"
        )
        if resolver_context:
            mode = str(
                resolver_context.get("mode")
                or "unknown"
            )
            rebuilt = bool(
                resolver_context.get("rebuilt")
            )
            st.caption(
                "Currentness · "
                f"{mode} · rebuilt {'yes' if rebuilt else 'no'}"
            )
        boundary_status = (
            stable_analysis.get("boundary_status", {}) or {}
        )
        if boundary_status.get("is_borderline"):
            st.warning(
                "This result is close to an alignment-band boundary. "
                "Review the requirement evidence instead of treating a "
                "small point difference as pass/fail."
            )

        stable_col1, stable_col2, stable_col3, stable_col4 = st.columns(4)
        stable_col1.metric(
            "Required/Core Coverage",
            f"{score_text(score_value(stable_analysis, 'required_core_coverage_score'), '%')}",
        )
        stable_col2.metric(
            "Preferred Coverage",
            f"{score_text(score_value(stable_analysis, 'preferred_coverage_score'), '%')}",
        )
        stable_col3.metric(
            "Credited Requirements",
            (
                f"{stable_analysis.get('credited_requirement_count', 0)}"
                f"/{stable_analysis.get('requirement_count', 0)}"
                if stable_score is not None else "Unavailable"
            ),
        )
        stable_col4.metric(
            "Strength of Credited Evidence",
            f"{score_text(score_value(stable_analysis, 'evidence_strength_score'), '%')}",
        )

        with st.expander(
            "Evidence-linked requirement breakdown",
            expanded=False,
        ):
            show_result_table(
                stable_analysis.get(
                    "canonical_requirements",
                    [],
                ),
                "No canonical requirements were created.",
            )

            warnings = stable_analysis.get(
                "validation_warnings",
                [],
            )
            if warnings:
                st.write("### Validation warnings")
                show_result_table(
                    warnings,
                    "No validation warnings.",
                )

        st.subheader("Role Alignment Summary")
        st.markdown(build_stable_alignment_summary(report))

        st.subheader("Résumé Quality")
        quality_col1, quality_col2, quality_col3, quality_col4 = st.columns(4)
        quality_col1.metric(
            "Bullet Quality",
            report.get("bullets", {}).get("bullet_quality_avg", 0),
        )
        quality_col2.metric(
            "Structure",
            report.get("structure", {}).get("structure_score", 0),
        )
        quality_col3.metric(
            "Jargon Clarity",
            report.get("jargon", {}).get("jargon_score", 0),
        )
        quality_col4.metric(
            "Degree Relevance",
            report.get("degree_alignment", {}).get(
                "degree_alignment_score",
                0,
            ),
        )

        with st.expander(
            "Legacy AI-assisted comparison (development only)",
            expanded=False,
        ):
            legacy_col1, legacy_col2 = st.columns(2)
            legacy_col1.metric(
                "Legacy Composite",
                f"{score_text(overall_score, '/100')}",
            )
            legacy_col2.metric(
                "AI Keyword Diagnostic",
                report.get("keyword_match", {}).get(
                    "keyword_match_score",
                    0,
                ),
            )
            st.caption(
                "This older composite is retained only for development "
                "comparison. It is not an ATS pass/fail result."
            )
            st.markdown(
                report.get(
                    "summary",
                    "_No legacy summary returned._",
                )
            )
    else:
        if passed:
            st.success(
                f"Score: {score_text(overall_score, '/100')} "
                f"({score_label(overall_score)})"
            )
        else:
            st.error(
                f"Score: {score_text(overall_score, '/100')} "
                f"({score_label(overall_score)})"
            )

        col1, col2, col3, col4, col5 = st.columns(5)
        col1.metric("Keyword Match", report.get("keyword_match", {}).get("keyword_match_score", 0))
        col2.metric("Bullet Quality", report.get("bullets", {}).get("bullet_quality_avg", 0))
        col3.metric("Structure", report.get("structure", {}).get("structure_score", 0))
        col4.metric("Jargon", report.get("jargon", {}).get("jargon_score", 0))
        col5.metric("Degree Fit", report.get("degree_alignment", {}).get("degree_alignment_score", 0))

        st.subheader("Executive Summary")
        st.markdown(report.get("summary", "_No summary returned._"))

    tab_keywords, tab_bullets, tab_structure, tab_jargon, tab_degree, tab_raw = st.tabs(
        ["Keywords", "Bullets", "Structure", "Jargon", "Degree Fit", "Raw JSON"]
    )

    with tab_keywords:
        st.write("### Present Keywords")
        present = report.get("keyword_match", {}).get("present", [])
        show_result_table(present, "No present keywords returned.")
        # if present:
        #     st.dataframe(present, width="stretch")
        # else:
        #     st.info("No present keywords returned.")

        st.write("### Missing Keywords")
        missing = report.get("keyword_match", {}).get("missing", [])
        # if missing:
        #     st.dataframe(missing, width="stretch")
        # else:
        #     st.success("No missing keywords returned.")
        show_result_table(missing, "No missing keywords returned.")

    with tab_bullets:
        st.write("### Bullet Quality Audit")
        bullet_rows = report.get("bullets", {}).get("bullets", [])
        # if bullet_rows:
        #     st.dataframe(bullet_rows, width="stretch")
        # else:
        #     st.info("No bullet audit rows returned.")
        show_result_table(bullet_rows, "No missing keywords returned.")

    with tab_structure:
        st.write("### Three-Thirds / ATS Structure")
        st.json(report.get("structure", {}))

    with tab_jargon:
        st.write("### Jargon Flags")
        flags = report.get("jargon", {}).get("flags", [])
        # if flags:
        #     st.dataframe(flags, width="stretch")
        # else:
        #     st.success("No jargon flags returned.")
        show_result_table(flags, "No jargon flags returned.")

    with tab_degree:
        st.write("### Degree Alignment")
        st.json(report.get("degree_alignment", {}))

    with tab_raw:
        st.write("### Full Report JSON")
        st.json(report)

    usage_summary = get_api_usage_summary(
        current_application_id,
        report,
    )
    if usage_summary.get("call_count", 0):
        st.subheader("Application API Total and Breakdown")
        st.caption(
            "Each AI button shows its latest-use subtotal nearby. "
            "This section is the cumulative application total."
        )

        fitting_result_exists = bool(
            current_application_id is not None
            and st.session_state.get(
                "tailored_resume_fit_result_"
                f"{current_application_id}"
            )
        )

        zero_actions = []
        if fitting_result_exists:
            zero_actions.append(
                {
                    "action": (
                        "generate_and_fit_tailored_resume"
                    ),
                    "label": (
                        "Generate and Fit Tailored Resume"
                    ),
                    "note": (
                        "Local deterministic DOCX/PDF fitting; "
                        "no model API call."
                    ),
                }
            )

        stage_rows = summarise_api_calls_by_action(
            usage_summary.get("calls", []) or [],
            action_order=[
                "analyse_resume",
                "generate_projects",
                "generate_skills",
                "generate_projects_and_skills",
                "generate_and_fit_tailored_resume",
            ],
            action_labels={
                "analyse_resume": "Analyse Resume",
                "generate_projects": "Generate Projects",
                "generate_skills": "Generate Skills",
                "generate_projects_and_skills": (
                    "Generate Projects + Skills (legacy)"
                ),
                "generate_and_fit_tailored_resume": (
                    "Generate and Fit Tailored Resume"
                ),
            },
            zero_actions=zero_actions,
        )

        st.write("#### Total breakdown by AI action")
        st.dataframe(
            [
                {
                    "Stage": row.get("label", ""),
                    "Calls": row.get("call_count", 0),
                    "Input tokens": row.get(
                        "input_tokens",
                        0,
                    ),
                    "Output tokens": row.get(
                        "output_tokens",
                        0,
                    ),
                    "Total tokens": row.get(
                        "total_tokens",
                        0,
                    ),
                    "Estimated cost (USD)": (
                        "${:.6f}".format(
                            float(
                                row.get(
                                    "estimated_total_cost_usd",
                                    0.0,
                                )
                                or 0.0
                            )
                        )
                    ),
                    "Notes": row.get("note", ""),
                }
                for row in stage_rows
            ],
            hide_index=True,
            width="stretch",
        )

        st.write("#### Application total")
        usage_col1, usage_col2, usage_col3 = st.columns(3)
        usage_col1.metric(
            "Estimated API Cost",
            "${:.6f}".format(
                float(
                    usage_summary.get(
                        "estimated_total_cost_usd",
                        0.0,
                    )
                    or 0.0
                )
            ),
        )
        usage_col2.metric(
            "Tracked API Calls",
            usage_summary.get("call_count", 0),
        )
        usage_col3.metric(
            "Total Tokens",
            f"{usage_summary.get('total_tokens', 0):,}",
        )

        st.caption(
            "Estimated from provider-reported usage and the local "
            "price catalogue. DOCX/PDF fitting is deterministic "
            "local processing and has no model-token charge."
        )

        if not usage_summary.get(
            "cost_estimate_complete",
            True,
        ):
            st.warning(
                "Some tracked models are missing from the local "
                "price catalogue, so the cost is partial."
            )

        with st.expander(
            "API usage details",
            expanded=False,
        ):
            st.json(usage_summary)

    st.subheader("Download Reports")

    json_bytes = json.dumps(report, indent=2, ensure_ascii=False).encode("utf-8")
    markdown_text, markdown_filename = create_markdown_report(report)

    download_col1, download_col2 = st.columns(2)

    with download_col1:
        st.download_button(
            "Download JSON Report",
            data=json_bytes,
            file_name=f"match_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
            mime="application/json",
            width="stretch",
        )

    with download_col2:
        st.download_button(
            "Download Markdown Report",
            data=markdown_text,
            file_name=markdown_filename,
            mime="text/markdown",
            width="stretch",
        )

    if current_application_id is not None:
        tailored_projects_key = f"tailored_projects_result_{current_application_id}"
        tailored_fit_key = f"tailored_projects_fit_{current_application_id}"
        tailored_skills_key = f"tailored_skills_result_{current_application_id}"
        tailored_docx_key = f"tailored_resume_copy_path_{current_application_id}"
        tailored_fit_result_key = f"tailored_resume_fit_result_{current_application_id}"
        saved_docx_key = f"saved_resume_docx_path_{current_application_id}"
        tailored_generation_id_key = (
            f"tailored_generation_id_{current_application_id}"
        )


# ---------------------------------------------------------------------------
# File and report helpers
# ---------------------------------------------------------------------------

def create_full_debug_bundle(
    *,
    application_id: int | None,
    resume_filename: str,
    report: dict[str, Any] | None,
    candidate_pool: list[dict[str, Any]] | None,
    project_inputs: dict[str, Any] | None,
    project_result: dict[str, Any] | None,
    skills_result: dict[str, Any] | None,
    fit_estimate: dict[str, Any] | None,
    fit_result: dict[str, Any] | None,
) -> tuple[bytes, str]:
    """
    Combine all analysis and resume-tailoring debug data
    into one downloadable JSON file.

    API keys and Streamlit secrets are intentionally excluded.
    """
    final_projects_used: list[dict[str, Any]] = []

    if isinstance(fit_result, dict):
        tailored_projects_used = fit_result.get(
            "tailored_projects_used",
            {},
        )

        if isinstance(tailored_projects_used, dict):
            final_projects_used = (
                tailored_projects_used.get(
                    "recommended_projects",
                    [],
                )
                or []
            )

    # active_model = os.getenv(
    #     "MODEL",
    #     "openai/gpt-4o-mini",
    # )

    active_model = get_active_model("analysis")

    chat_model = get_active_model("chat")

    workspace_provenance_debug: dict[str, Any] = {}
    phase9f_execution_debug: dict[str, Any] = {}
    if application_id is not None:
        try:
            ws = get_resume_workspace_context(int(application_id))
            control = get_application_generation_control(int(application_id))
            binding = ws.get("phase9e_binding") or {}
            current_fp = str(binding.get("decision_fingerprint") or "")
            raw_approved = control.get("approved_generation")
            previous_approved = ws.get(
                "previous_scope_approved_generation"
            )
            from tailoring.generation_view_reads import display_generations

            generation_rows = []
            for row in display_generations(application_id, full_reader=list_tailoring_generations):
                if not isinstance(row, dict):
                    continue
                row_fp = str(
                    row.get("phase9e_decision_fingerprint") or ""
                )
                generation_rows.append(
                    {
                        "generation_id": str(
                            row.get("generation_id") or ""
                        ),
                        "status": str(row.get("status") or ""),
                        "generation_kind": str(
                            row.get("generation_kind") or ""
                        ),
                        "phase9e_decision_fingerprint": row_fp,
                        "matches_current_phase9e": (
                            bool(
                                current_fp
                                and row_fp
                                and row_fp == current_fp
                            )
                            if row_fp
                            else None
                        ),
                    }
                )
            workspace_provenance_debug = {
                "current_phase9e": {
                    "decision_id": str(
                        binding.get("decision_id") or ""
                    ),
                    "decision_fingerprint": current_fp,
                    "selected_source": str(
                        (binding.get("selection") or {}).get(
                            "selected_source"
                        )
                        or binding.get("selected_source")
                        or ""
                    ),
                    "starting_snapshot_fingerprint": str(
                        (binding.get("starting_snapshot") or {}).get("starting_snapshot_fingerprint")
                        or binding.get("starting_snapshot_fingerprint")
                        or binding.get("source_snapshot_fingerprint")
                        or ""
                    ),
                },
                "workspace": {
                    "loaded_mode": str(ws.get("loaded_mode") or ""),
                    "loaded_generation_id": str((ws.get("loaded_generation") or {}).get("generation_id") or ""),
                    "accepted_generation_id": str((binding.get("scoring_policy_transition") or {}).get("generation_id") or ""),
                    "accepted_verification_id": str((binding.get("scoring_policy_transition") or {}).get("verification_id") or ""),
                    "restore_reason": st.session_state.get(f"b216c2_restore_reason_{application_id}", ""),
                    "current_score_hold_reason": st.session_state.get(f"b216c2_score_reason_{application_id}", ""),
                    "current_approved_generation_id": str(
                        (ws.get("approved_generation") or {}).get(
                            "generation_id"
                        )
                        or ""
                    ),
                    "application_approved_generation_id": str(
                        (raw_approved or {}).get("generation_id") or ""
                    ),
                    "previous_scope_approved_generation_id": str(
                        (previous_approved or {}).get("generation_id")
                        or ""
                    ),
                },
                "generation_control": {
                    "approved_generation_id": str(
                        (raw_approved or {}).get("generation_id") or ""
                    ),
                    "approved_phase9e_decision_fingerprint": str(
                        (raw_approved or {}).get(
                            "phase9e_decision_fingerprint"
                        )
                        or ""
                    ),
                },
                "generations": generation_rows,
            }
        except Exception as exc:
            workspace_provenance_debug = {"error": str(exc)}
        try:
            execution = get_phase9f_tailoring_execution(int(application_id))
            if isinstance(execution, dict):
                phase9f_execution_debug = build_execution_debug_summary(execution)
        except Exception as exc:
            phase9f_execution_debug = {"error": str(exc)}

    low_confidence_project_selection_debug = {
        "persisted_application_override": {},
        "pre_generation_preview": deepcopy(
            st.session_state.get(
                f"low_confidence_project_selection_preview_{application_id}",
                {},
            )
            if application_id is not None
            else {}
        ),
        "current_projects_result": deepcopy(
            (project_result or {}).get(
                "low_confidence_selection",
                {},
            )
            if isinstance(project_result, dict)
            else {}
        ),
    }
    if application_id is not None:
        try:
            low_confidence_project_selection_debug[
                "persisted_application_override"
            ] = get_low_confidence_project_selection_override(
                int(application_id)
            )
        except Exception as exc:
            low_confidence_project_selection_debug[
                "persisted_application_override"
            ] = {"error": str(exc)}

    debug_bundle = {
        "debug_meta": {
            "created_at": datetime.now().isoformat(
                timespec="seconds"
            ),
            "application_id": application_id,
            "resume_filename": resume_filename,
            "active_model": active_model,
            "chat_model": chat_model,
            # "reasoning_effort": os.getenv(

            #     "REASONING_EFFORT",
            #     "provider_default",
            # ),

            "reasoning_effort": os.getenv(
            "ANALYSIS_REASONING_EFFORT",
            os.getenv("REASONING_EFFORT",
                "provider_default",),
            ),
        },
        "analysis_report": report or {},
        "workspace_provenance_debug": workspace_provenance_debug,
        "phase9f_tailoring_execution_debug": phase9f_execution_debug,
        "low_confidence_project_selection_debug": (
            low_confidence_project_selection_debug
        ),
        "api_cost_summary": get_api_usage_summary(
            application_id,
            report,
        ),
        "combined_project_candidate_pool": (
            candidate_pool or []
        ),
        "project_tailoring_inputs": (
            project_inputs or {}
        ),
        "project_length_estimate": (
            fit_estimate or {}
        ),
        "tailored_projects_result": (
            project_result or {}
        ),
        "tailored_skills_result": (
            skills_result or {}
        ),
        "one_page_fitting_result": (
            fit_result or {}
        ),
        "final_projects_used_in_docx": (
            final_projects_used
        ),
    }

    jd_score_optimizer_reviews = []
    jd_score_optimizer_debug = {
        "available": False,
        "review_count": 0,
        "pending_generation_id": "",
        "enabled": False,
        "model_source": "",
        "reviews": [],
    }
    if application_id is not None:
        optimizer_prefix = (
            "jd_score_optimizer_review_"
            f"{int(application_id)}_"
        )
        for optimizer_session_key, optimizer_value in (
            st.session_state.items()
        ):
            if (
                isinstance(optimizer_session_key, str)
                and optimizer_session_key.startswith(
                    optimizer_prefix
                )
                and isinstance(optimizer_value, dict)
            ):
                jd_score_optimizer_reviews.append(
                    {
                        "session_key": (
                            optimizer_session_key
                        ),
                        "review": deepcopy(
                            optimizer_value
                        ),
                    }
                )

        jd_score_optimizer_reviews.sort(
            key=lambda row: str(
                row.get("session_key")
                or ""
            )
        )
        jd_score_optimizer_debug = {
            "available": bool(
                jd_score_optimizer_reviews
            ),
            "review_count": len(
                jd_score_optimizer_reviews
            ),
            "pending_generation_id": str(
                st.session_state.get(
                    "jd_score_optimizer_pending_generation_"
                    f"{int(application_id)}",
                    "",
                )
                or ""
            ),
            "enabled": bool(
                st.session_state.get(
                    "jd_score_optimizer_enabled_"
                    f"{int(application_id)}",
                    False,
                )
            ),
            "model_source": str(
                st.session_state.get(
                    "jd_score_optimizer_model_source_"
                    f"{int(application_id)}",
                    "",
                )
                or ""
            ),
            "reviews": jd_score_optimizer_reviews,
        }

    if application_id:
        from tailoring.phase9f_working_settings_v312b214 import saved_settings, working_values, recorded_optimizer
        loaded_id = str(st.session_state.get(f"tailored_generation_id_{application_id}") or "")
        try:
            loaded_generation = get_tailoring_generation(application_id, loaded_id) if loaded_id else None
        except Exception:
            loaded_generation = None
        debug_bundle["generation_settings_provenance_v312b214"] = {
            "recorded": saved_settings(loaded_generation),
            "working_controls": deepcopy(working_values(st, application_id)),
            "optimizer_request": deepcopy(st.session_state.get(f"phase9f_auto_bestof_run_mode_{application_id}")),
            "historical_optimizer": recorded_optimizer(application_id, loaded_generation),
        }
    debug_bundle["jd_score_optimizer_debug"] = (
        jd_score_optimizer_debug
    )
    json_bytes = json.dumps(
        debug_bundle,
        indent=2,
        ensure_ascii=False,
        default=str,
    ).encode("utf-8")

    model_slug = (
        active_model
        .replace("/", "_")
        .replace(":", "_")
    )

    app_label = (
        str(application_id)
        if application_id is not None
        else "unsaved"
    )

    timestamp = datetime.now().strftime(
        "%Y%m%d_%H%M%S"
    )

    filename = (
        f"app_{app_label}_{model_slug}_"
        f"debug_bundle_{timestamp}.json"
    )

    return json_bytes, filename

def _markdown_escape(value: Any) -> str:
    """Escape table separators and line breaks for Markdown output."""
    return (
        str(value or "")
        .replace("|", "\\|")
        .replace("\n", " ")
        .strip()
    )


def build_stable_alignment_summary(report: dict[str, Any]) -> str:
    stable = report.get("stable_analysis", {}) or {}
    if score_value(stable) is None:
        return f"- **Role alignment:** Unavailable. {unavailable_score_reason(stable)}"
    rows = stable.get("canonical_requirements", []) or []

    credited = [
        row
        for row in rows
        if row.get("match_label") != "none"
    ]
    gaps = [
        row
        for row in rows
        if row.get("match_label") == "none"
        and row.get("importance") in {"deal_breaker", "required", "core"}
    ]

    importance_order = {
        "deal_breaker": 5,
        "required": 4,
        "core": 3,
        "supporting": 2,
        "preferred": 1,
    }
    label_order = {
        "direct": 3,
        "transferable": 2,
        "weak": 1,
        "none": 0,
    }

    credited.sort(
        key=lambda row: (
            importance_order.get(str(row.get("importance")), 0),
            label_order.get(str(row.get("match_label")), 0),
            int(row.get("evidence_strength", 0)),
        ),
        reverse=True,
    )
    gaps.sort(
        key=lambda row: importance_order.get(
            str(row.get("importance")),
            0,
        ),
        reverse=True,
    )

    lines = [
        (
            f"- **Role alignment:** {score_text(score_value(stable), '/100')} "
            f"— {str(stable.get('alignment_band', 'not classified')).title()}."
        )
    ]

    if credited:
        strongest = "; ".join(
            f"{row.get('text', '')} ({row.get('match_label', 'none')})"
            for row in credited[:3]
        )
        lines.append(f"- **Strongest credited matches:** {strongest}.")
    else:
        lines.append("- **Strongest credited matches:** No supported matches were credited.")

    if gaps:
        gap_text = "; ".join(
            str(row.get("text", ""))
            for row in gaps[:4]
        )
        lines.append(f"- **Important requirements — evidence review pending:** {gap_text}.")

    lines.append(
        "- Review the evidence-linked requirement rows rather than treating "
        "the number as an ATS acceptance probability."
    )
    return "\n".join(lines)


def create_markdown_report(report: dict) -> tuple[str, str]:
    """Create a stable-first Markdown report without writing to outputs/."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"match_report_{timestamp}.md"

    stable = report.get("stable_analysis", {}) or {}
    resume_profile = report.get("resume_profile", {}) or {}
    jd_profile = report.get("jd_profile", {}) or {}
    bullets = report.get("bullets", {}) or {}
    structure = report.get("structure", {}) or {}
    jargon = report.get("jargon", {}) or {}
    degree = report.get("degree_alignment", {}) or {}
    keyword_match = report.get("keyword_match", {}) or {}

    lines: list[str] = [
        "# Résumé Analysis Report",
        "",
        f"**Candidate:** {_markdown_escape(resume_profile.get('name', ''))}",
        (
            f"**Target role:** {_markdown_escape(jd_profile.get('job_title', ''))}"
            f" @ {_markdown_escape(jd_profile.get('company', ''))}"
        ),
        f"**Generated:** {datetime.now().isoformat(timespec='seconds')}",
        "",
    ]

    if stable:
        lines.extend(
            [
                "## Role Alignment",
                "",
                (
                    f"**Deterministic score:** "
                    f"{score_text(score_value(stable), '/100')} "
                    f"— {str(stable.get('alignment_band') or 'not classified').title()}"
                    if score_value(stable) is not None
                    else f"**Deterministic score:** Unavailable. {unavailable_score_reason(stable)}"
                ),
                "",
                (
                    "This is an evidence-linked résumé-to-JD alignment estimate, "
                    "not an ATS acceptance probability."
                ),
                "",
                f"- Required/Core coverage: **{score_text(score_value(stable, 'required_core_coverage_score'), '%')}**",
                f"- Preferred coverage: **{score_text(score_value(stable, 'preferred_coverage_score'), '%')}**",
                (
                    f"- Credited requirements: **{stable.get('credited_requirement_count', 0)}"
                    f" of {stable.get('requirement_count', 0)}**"
                    if score_value(stable) is not None
                    else "- Credited requirements: **Unavailable**"
                ),
                (
                    f"- Strength of credited evidence: "
                    f"**{score_text(score_value(stable, 'evidence_strength_score'), '%')}**"
                ),
                "",
                "## Role Alignment Summary",
                "",
                build_stable_alignment_summary(report),
                "",
                "## Evidence-Linked Requirement Breakdown",
                "",
                "| Importance | Requirement | Label | Evidence |",
                "|---|---|---|---|",
            ]
        )

        for row in stable.get("canonical_requirements", []) or []:
            evidence_text = "; ".join(
                str(item.get("text", ""))
                for item in row.get("evidence", []) or []
                if isinstance(item, dict)
            ) or "—"
            lines.append(
                "| "
                + " | ".join(
                    [
                        _markdown_escape(row.get("importance", "")),
                        _markdown_escape(row.get("text", "")),
                        _markdown_escape(row.get("match_label", "none")),
                        _markdown_escape(evidence_text),
                    ]
                )
                + " |"
            )

        warnings = stable.get("validation_warnings", []) or []
        if warnings:
            lines.extend(["", "### Validation Warnings", ""])
            for warning in warnings:
                lines.append(
                    f"- `{_markdown_escape(warning.get('code', 'warning'))}`: "
                    f"{_markdown_escape(warning.get('message', ''))}"
                )

    lines.extend(
        [
            "",
            "## Résumé Quality",
            "",
            f"- Bullet quality: **{bullets.get('bullet_quality_avg', 0)}/100**",
            f"- Structure: **{structure.get('structure_score', 0)}/100**",
            f"- Jargon clarity: **{jargon.get('jargon_score', 0)}/100**",
            f"- Degree relevance: **{degree.get('degree_alignment_score', 0)}/100**",
            "",
            "## Legacy AI-Assisted Comparison",
            "",
            (
                "This development-only comparison is retained while the stable "
                "scoring system is validated. It is not a pass/fail ATS result."
            ),
            "",
            f"- Legacy composite: **{score_text(saved_overall_score(report), '/100')}**",
            f"- AI keyword diagnostic: **{keyword_match.get('keyword_match_score', 0)}/100**",
            "",
            "### Legacy AI Summary",
            "",
            report.get("summary", "_No legacy summary returned._"),
        ]
    )

    return "\n".join(lines).strip() + "\n", filename


def validate_jd_text(jd_text: str) -> str:
    """Validate job description text pasted into the Streamlit text area."""
    cleaned = jd_text.strip()

    if len(cleaned) < _MIN_JD_CHARS:
        raise ValueError(
            f"Job description text is too short ({len(cleaned)} chars). "
            f"Expected at least {_MIN_JD_CHARS} chars. "
            "Paste the full job description before analysing."
        )

    return cleaned


def read_uploaded_resume(uploaded_file: Any) -> str:
    """Read an uploaded resume file. Supports text-based PDF and DOCX files."""
    file_name = uploaded_file.name.lower()

    if file_name.endswith(".pdf"):
        suffix = ".pdf"
    elif file_name.endswith(".docx"):
        suffix = ".docx"
    else:
        raise ValueError("Unsupported file type. Please upload a PDF or DOCX resume.")

    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp_file:
        tmp_file.write(uploaded_file.getbuffer())
        tmp_path = tmp_file.name

    try:
        if suffix == ".pdf":
            return read_resume_pdf(tmp_path)
        return read_resume_docx(tmp_path)
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass


def calculate_uploaded_resume_page_count(
    uploaded_file: Any,
) -> int | None:
    """
    Calculate the rendered page count of an uploaded PDF or DOCX.

    PDF:
        Count its pages directly using pypdf.

    DOCX:
        Convert a temporary copy to PDF using LibreOffice,
        then count the PDF pages.

    Returns None when page counting is unavailable.
    """
    if uploaded_file is None:
        return None

    filename = str(
        getattr(uploaded_file, "name", "")
    ).lower()

    if filename.endswith(".pdf"):
        suffix = ".pdf"
    elif filename.endswith(".docx"):
        suffix = ".docx"
    else:
        return None

    temporary_path: Path | None = None
    generated_pdf_path: Path | None = None

    try:
        with tempfile.NamedTemporaryFile(
            delete=False,
            suffix=suffix,
        ) as temporary_file:
            temporary_file.write(
                uploaded_file.getbuffer()
            )
            temporary_path = Path(
                temporary_file.name
            )

        # A PDF already has an explicit page structure.
        if suffix == ".pdf":
            reader = PdfReader(
                str(temporary_path)
            )
            return len(reader.pages)

        # A DOCX must be rendered before its page count is known.
        generated_pdf_path = (
            convert_docx_to_pdf_if_possible(
                temporary_path
            )
        )

        if generated_pdf_path is None:
            return None

        reader = PdfReader(
            str(generated_pdf_path)
        )

        return len(reader.pages)

    except Exception:
        # Page counting should not prevent the main analysis
        # from running.
        return None

    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                pass

        if generated_pdf_path is not None:
            try:
                generated_pdf_path.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                pass


def run_resume_analysis(
    resume_text: str,
    jd_text: str,
    degree: str,
    *,
    actual_page_count: int | None = None,
) -> dict:
    """Run the full resume-job analysis pipeline and return the report dict."""
    progress = st.progress(0)
    log = st.container()

    log.write("[1/8] Reading resume and job description...")
    progress.progress(12)

    log.write("[2/8] Extracting resume profile...")
    resume_profile = extract_resume_profile(resume_text)
    progress.progress(25)

    log.write("[3/8] Extracting job description profile...")
    jd_profile = extract_jd_profile(jd_text)
    progress.progress(37)

    log.write("[4/8] Analysing keyword match...")
    keyword_match = analyse_keyword_match(resume_profile, jd_profile, resume_text, jd_text,)
    progress.progress(50)

    log.write("[5/8] Analysing bullet quality...")
    bullets = analyse_bullets(resume_profile)
    progress.progress(62)

    log.write("[6/8] Auditing jargon...")
    jargon = analyse_jargon(resume_profile, degree, jd_profile, jd_text)
    progress.progress(75)

    log.write("[7/8] Auditing resume structure...")
    # structure = analyse_structure(resume_text)
    structure = analyse_structure(
    resume_text,
    actual_page_count=actual_page_count,
    resume_profile=resume_profile,
    )
    progress.progress(87)

    log.write("[8/8] Analysing degree alignment...")
    degree_alignment = analyse_degree_alignment(jd_profile, degree)
    progress.progress(95)

    report = {
        "meta": {
            "created_at": datetime.now().isoformat(timespec="seconds"),
            # "model": os.getenv("MODEL", "openai/gpt-4o-mini"),
            "model": get_active_model("analysis"),
            "degree": degree,
            "ats_pass_threshold": ATS_PASS_THRESHOLD,
            "actual_page_count": (actual_page_count),
        },
        "resume_profile": resume_profile,
        "jd_profile": jd_profile,
        "keyword_match": keyword_match,
        "bullets": bullets,
        "jargon": jargon,
        "structure": structure,
        "degree_alignment": degree_alignment,
    }

    log.write("[Final] Computing deterministic evidence-linked alignment...")
    from tailoring.document_grounded_analysis import analyze_actual_resume_against_jd
    document = analyze_actual_resume_against_jd(resume_text=resume_text, jd_text=jd_text,
        jd_profile=jd_profile, resume_profile=resume_profile)
    report.update({k: v for k, v in document.items() if k != "document_analysis"})
    report['ai_keyword_diagnostic'] = deepcopy(keyword_match)
    # Preserve the existing legacy ATS arithmetic diagnostic. The document
    # scorer consumes the native present/missing rows, not this model grade.
    report['keyword_match']['keyword_match_score'] = keyword_match.get('keyword_match_score', 0)
    report["meta"]["document_analysis"] = document["document_analysis"]

    log.write("[Final] Computing legacy score and summary...")
    from analysis_stability.requirement_presentation import report_for_score_publication, score_value
    if score_value(report["stable_analysis"]) is None:
        report = report_for_score_publication(report)
    else:
        overall_score = compute_overall_score(report)
        report["overall_score"] = overall_score
        report["passes_ats_threshold"] = overall_score >= ATS_PASS_THRESHOLD
        report["summary"] = summarise_overall(report)

    progress.progress(100)

    return report


# def run_resume_analysis(resume_text: str, jd_text: str, degree: str) -> dict:
#     """Run the full resume-job analysis pipeline and return the report dict."""
#     progress = st.progress(0)
#     log = st.container()

#     log.write("[1/8] Reading resume and job description...")
#     progress.progress(12)

#     log.write("[2/8] Extracting resume profile...")
#     resume_profile = extract_resume_profile(resume_text)
#     progress.progress(25)

#     log.write("[3/8] Extracting job description profile...")
#     jd_profile = extract_jd_profile(jd_text)
#     progress.progress(37)

#     log.write("[4/8] Analysing keyword match...")
#     keyword_match = analyse_keyword_match(resume_profile, jd_profile, resume_text, jd_text,)
#     progress.progress(50)

#     log.write("[5/8] Analysing bullet quality...")
#     bullets = analyse_bullets(resume_profile)
#     progress.progress(62)

#     log.write("[6/8] Auditing jargon...")
#     jargon = analyse_jargon(resume_profile, degree, jd_profile)
#     progress.progress(75)

#     log.write("[7/8] Auditing resume structure...")
#     structure = analyse_structure(resume_text)
#     progress.progress(87)

#     log.write("[8/8] Analysing degree alignment...")
#     degree_alignment = analyse_degree_alignment(jd_profile, degree)
#     progress.progress(95)

#     report = {
#         "meta": {
#             "created_at": datetime.now().isoformat(timespec="seconds"),
#             "model": os.getenv("MODEL", "openai/gpt-4o-mini"),
#             "degree": degree,
#             "ats_pass_threshold": ATS_PASS_THRESHOLD,
#         },
#         "resume_profile": resume_profile,
#         "jd_profile": jd_profile,
#         "keyword_match": keyword_match,
#         "bullets": bullets,
#         "jargon": jargon,
#         "structure": structure,
#         "degree_alignment": degree_alignment,
#     }

#     log.write("[Final] Computing overall score and summary...")
#     overall_score = compute_overall_score(report)
#     report["overall_score"] = overall_score
#     report["passes_ats_threshold"] = overall_score >= ATS_PASS_THRESHOLD
#     report["summary"] = summarise_overall(report)

#     progress.progress(100)

#     return report


def score_label(score: int | None) -> str:
    if score is None:
        return "Unavailable"
    """Return PASS/FAIL label for the ATS threshold."""
    if score >= ATS_PASS_THRESHOLD:
        return f"PASS — above {ATS_PASS_THRESHOLD}% ATS threshold"
    return f"FAIL — below {ATS_PASS_THRESHOLD}% ATS threshold"


def show_result_table(rows: Any, empty_message: str) -> None:
    """Display AI result rows safely without Streamlit dataframe rendering issues."""
    if not rows:
        st.info(empty_message)
        return

    try:
        if isinstance(rows, list):
            df = pd.json_normalize(rows)
        elif isinstance(rows, dict):
            df = pd.json_normalize([rows])
        else:
            df = pd.DataFrame(rows)

        if df.empty:
            st.info(empty_message)
            return

        # Convert nested/list values into readable strings.
        for column in df.columns:
            df[column] = df[column].apply(
                lambda value: json.dumps(value, ensure_ascii=False)
                if isinstance(value, (dict, list))
                else value
            )

        st.table(df.astype(str))

    except Exception:
        st.write(rows)


def _restore_application_tailoring_to_session(
    application_id: int,
) -> bool:
    """
    Restore the latest structured tailoring generation for an application.

    Sessions created before persistence was added can still recover their latest
    generated DOCX/PDF file when it remains on disk.
    """
    state = get_restorable_application_tailoring(
        application_id
    )
    if not isinstance(state, dict):
        return False

    prefix_values = {
        f"project_candidate_pool_{application_id}": state.get(
            "candidate_pool"
        ),
        f"debug_project_tailor_inputs_{application_id}": state.get(
            "project_inputs"
        ),
        f"tailored_projects_fit_{application_id}": state.get(
            "fit_estimate"
        ),
        f"tailored_projects_result_{application_id}": state.get(
            "projects"
        ),
        f"tailored_skills_result_{application_id}": state.get(
            "skills"
        ),
        f"tailored_resume_fit_result_{application_id}": state.get(
            "fit_result"
        ),
    }

    for key, value in prefix_values.items():
        if value is not None:
            st.session_state[key] = value

    generation_id = str(
        state.get("generation_id") or ""
    ).strip()
    if generation_id:
        st.session_state[
            f"tailored_generation_id_{application_id}"
        ] = generation_id

    docx_path = str(
        state.get("docx_path") or ""
    ).strip()
    if docx_path and Path(docx_path).exists():
        st.session_state[
            f"tailored_resume_copy_path_{application_id}"
        ] = docx_path

    settings = state.get(
        "generation_settings"
    )
    restored_settings_key = (
        f"restored_tailoring_settings_{application_id}"
    )

    if isinstance(settings, dict):
        # Keep persisted values separate from Streamlit widget keys. Writing a
        # restored value directly into a widget key and also supplying that
        # widget's `value`/`index` argument causes Streamlit's duplicate-default
        # warning on the next rerun.
        st.session_state[restored_settings_key] = dict(settings)
    else:
        st.session_state[restored_settings_key] = {}

    # Loading a session should recreate these widgets from the restored
    # defaults on the next rerun. Remove any values left by the previously
    # selected application so they cannot leak into this one.
    widget_keys = [
        f"max_projects_{application_id}",
        f"max_bullets_{application_id}",
        f"use_compact_before_delete_{application_id}",
        f"allow_bullet_fusion_{application_id}",
        f"prefer_balanced_bullets_{application_id}",
        f"allow_skills_compaction_{application_id}",
        f"page_density_mode_{application_id}",
        f"allow_margin_compaction_{application_id}",
        f"spacing_mode_{application_id}",
        f"spacing_before_first_project_{application_id}",
        f"project_spacing_pt_{application_id}",
        f"after_projects_spacing_pt_{application_id}",
        f"blank_lines_between_projects_{application_id}",
        f"blank_lines_after_projects_{application_id}",
    ]

    for widget_key in widget_keys:
        st.session_state.pop(widget_key, None)

    return True


def _persist_current_tailoring_state(
    *,
    application_id: int,
    generation_id: str,
    generation_settings: dict[str, Any] | None = None,
    fit_result: dict[str, Any] | None = None,
    input_fingerprint: str = "",
    generation_kind: str = "",
) -> None:
    """Persist the current session-state tailoring payload."""
    save_application_tailoring_generation(
        application_id=application_id,
        generation_id=generation_id,
        candidate_pool=st.session_state.get(
            f"project_candidate_pool_{application_id}"
        ),
        project_inputs=st.session_state.get(
            f"debug_project_tailor_inputs_{application_id}"
        ),
        fit_estimate=st.session_state.get(
            f"tailored_projects_fit_{application_id}"
        ),
        projects=st.session_state.get(
            f"tailored_projects_result_{application_id}"
        ),
        skills=st.session_state.get(
            f"tailored_skills_result_{application_id}"
        ),
        fit_result=fit_result,
        generation_settings=generation_settings,
        docx_path=(
            fit_result.get("docx_path")
            if isinstance(fit_result, dict)
            else None
        ),
        pdf_path=(
            fit_result.get("pdf_path")
            if isinstance(fit_result, dict)
            else None
        ),
    )
    stored_generation = get_tailoring_generation(application_id, generation_id)
    effective_settings = (
        generation_settings
        if isinstance(generation_settings, dict)
        else (stored_generation or {}).get("generation_settings") or {}
    )
    phase9e_generation_binding = (
        effective_settings.get("phase9e_binding")
        if isinstance(effective_settings, dict)
        else {}
    ) or {}
    base_content_fingerprint = str(
        (stored_generation or {}).get("base_content_fingerprint") or ""
        or effective_settings.get("phase9e_base_content_fingerprint")
        or ""
    )
    current_content_fingerprint = ""
    content_changed = None
    if base_content_fingerprint:
        current_content_fingerprint = stable_content_fingerprint(
            {
                "projects": st.session_state.get(
                    f"tailored_projects_result_{application_id}"
                ),
                "skills": st.session_state.get(
                    f"tailored_skills_result_{application_id}"
                ),
            }
        )
        content_changed = current_content_fingerprint != base_content_fingerprint
    record_generation_metadata(
        application_id=application_id,
        generation_id=generation_id,
        input_fingerprint=input_fingerprint,
        generation_kind=generation_kind,
        base_content_fingerprint=base_content_fingerprint,
        content_fingerprint=current_content_fingerprint,
        content_changed=content_changed,
        phase9e_decision_fingerprint=str(
            phase9e_generation_binding.get("decision_fingerprint") or ""
        ),
    )


# ---------------------------------------------------------------------------
# Streamlit app
# ---------------------------------------------------------------------------

finish_ui_timing("startup_imports_and_definitions", _ui_imports)
st.set_page_config(
    page_title="Job AI Helper",
    page_icon="📄",
    layout="wide",
)

with profiled_ui_scope("startup_schema_and_session"):
    init_db()
    init_application_tracking_schema()
    init_application_tailoring_versions()
    init_tailoring_generation_control()
    init_analysis_cache()
    init_tailoring_verifications()
    init_global_blueprint_registry()
    init_application_blueprint_decisions()
    init_application_resume_results()
    init_application_cover_letters()
    init_global_master_resume_registry()
    init_phase9f_application_confirmation_schema()
    init_phase9f_application_execution_schema()

    init_jd_library()
    init_chat_history()
    init_job_discovery_schema()
    init_session_state()
    init_user_profile_library()

st.title("📄 Job AI Helper")
st.caption("Analyze resume-job fit, save application sessions, and generate tailored cover letters.")

flash_message = st.session_state.pop("flash_message", "")
from tailoring.generation_view_reads import begin_generation_view_reads
from database.tailoring_version_manager import DB_PATH as navigation_workspace_db

if bind_workspace_view(st.session_state, navigation_workspace_db):
    st.session_state.clear()
    init_session_state()
    bind_workspace_view(st.session_state, navigation_workspace_db)
begin_generation_view_reads()
if flash_message:
    st.success(flash_message)


# Default values used by the Application Sessions page.
page = "Application Sessions"
degree = VALID_DEGREES[VALID_DEGREES.index("IMGD")]
show_debug_text = False
show_debug_details = False

CATEGORY_OPTIONS = [
    "Project",
    "Internship",
    "Work Experience",
    "Coursework",
    "Certification",
    "Skill",
    "Achievement",
    "Other",
]




def _delete_application_session_from_ui(app_id: int, delete_local_files: bool) -> str:
    """Shared full-session deletion; preserve existing cleanup order and scope."""
    # Remove only this session's link to the canonical JD.
    # Delete shared SQLite/Chroma data only when no sessions remain.
    try:
        unlink_result = unlink_job_description_from_application(app_id)
        if unlink_result.get("deleted_canonical_job"):
            delete_job_description_from_chroma(
                unlink_result.get("job_description_id"),
                canonical_jd_id=unlink_result.get("canonical_jd_id"),
            )
    except Exception:
        # Deleting the application session should still work even if RAG cleanup fails.
        pass

    delete_application_analysis_versions(
        app_id
    )
    delete_application_tailoring_verifications(
        app_id
    )
    delete_application_evidence_opportunities(
        app_id
    )
    delete_application_generation_control(
        app_id
    )
    delete_application_tailoring_generations(
        app_id
    )
    delete_phase9f_tailoring_execution(app_id)
    delete_phase9f_application_execution(app_id)
    delete_phase9f_application_confirmation(app_id)
    delete_application_blueprint_decisions(
        app_id
    )
    delete_application_resume_results(app_id)
    delete_application_cover_letters(app_id)
    delete_application_tracking(app_id)
    delete_application_session(app_id)

    cleanup_summary = {}
    if delete_local_files:
        cleanup_summary = cleanup_application_resume_files(
            app_id,
            delete_saved_resume=True,
            delete_generated_outputs=True,
            delete_libreoffice_profiles=True,
        )

    if st.session_state.get("current_application_id") == app_id:
        reset_current_application()

    st.session_state.pop("pending_delete_application_id", None)

    deleted_count = int(
        cleanup_summary.get("deleted_file_count", 0)
    )
    if delete_local_files:
        message = (
            "Session deleted. "
            f"Removed {deleted_count} local résumé file(s)."
        )
    else:
        message = (
            "Session deleted. Local résumé files were kept."
        )
    return message


active_score_projection = None  # B2.16c: ephemeral display only; never session or DB authority.
finish_ui_timing("script_startup", _ui_startup)
_ui_sidebar = start_ui_timing("sidebar")
with st.sidebar:
    with st.expander("Capture", expanded=False):
        st.markdown("**Job Capture**")
        st.caption("Existing extension capture and JD inbox remain unchanged.")
        st.divider()
        from tailoring.ui_review_capture_ui import render_ui_review_capture
        render_ui_review_capture()
    st.header("Navigation")

    if st.session_state.get("navigation_page") == "Global Blueprints":
        st.session_state["navigation_page"] = "Blueprint Library"

    pending_navigation_page = st.session_state.pop(
        "_pending_navigation_page",
        "",
    )
    if pending_navigation_page == "Global Blueprints":
        pending_navigation_page = "Blueprint Library"
    if pending_navigation_page:
        st.session_state["navigation_page"] = pending_navigation_page

    page = st.radio(
        "Go to",
        [
            "Tailor Resume",
            "Application Sessions",
            "Application Tracker",
            "Cache & Evidence Intelligence",
            "Blueprint Library",
            "Tag Library",
            "Profile & Evidence",
            "Job Finder",
            "Capability Discovery",
            "Job Market Insights",
            "Taxonomy Maintenance",
            "Bullet-Choice Benchmark Lab",
        ],
        key="navigation_page",
        label_visibility="collapsed",
    )

    st.divider()

    st.subheader("AI Models")

    model_options = get_model_options()
    model_labels = list(model_options.keys())

    current_analysis_model = get_active_model("analysis")
    current_chat_model = get_active_model("chat")
    current_rephrase_model = get_active_model("rephrase")

    def _model_default_index(model_id: str) -> int:
        return next(
            (
                index
                for index, label in enumerate(model_labels)
                if model_options[label] == model_id
            ),
            0,
        )

    analysis_model_label = st.selectbox(
        "Analysis model",
        model_labels,
        index=_model_default_index(current_analysis_model),
        key="analysis_model_selector",
        help=(
            "Used for resume analysis, JD extraction, project scoring, "
            "bullet writing and cover-letter generation. Local Ollama "
            "models can also be selected here."
        ),
    )

    chat_model_label = st.selectbox(
        "Chatbot model",
        model_labels,
        index=_model_default_index(current_chat_model),
        key="chat_model_selector",
        help=(
            "Used for analysis questions and the Job Market Insights RAG "
            "chatbot. Local Ollama models can also be selected here."
        ),
    )

    rephrase_model_label = st.selectbox(
        "Rephrase model",
        model_labels,
        index=_model_default_index(current_rephrase_model),
        key="rephrase_model_selector",
        help=(
            "Used when Step 2 polish provider is Current Rephrase model. "
            "GitHub Copilot is selected separately inside Step 2 and uses its "
            "own signed-in Copilot account. Deterministic evidence, scoring, "
            "claim-lineage checks, and Apply remain authoritative."
        ),
    )

    set_runtime_model(
        model_options[analysis_model_label],
        route="analysis",
    )
    set_runtime_model(
        model_options[chat_model_label],
        route="chat",
    )
    set_runtime_model(
        model_options[rephrase_model_label],
        route="rephrase",
    )

    st.caption("Active analysis model")
    st.code(get_active_model("analysis"))
    st.caption("Active chatbot model")
    st.code(get_active_model("chat"))
    st.caption("Active rephrase model")
    st.code(get_active_model("rephrase"))

    st.divider()

    if page == "Application Sessions":
        st.subheader("Settings")

        degree = st.selectbox(
            "Degree programme",
            VALID_DEGREES,
            index=VALID_DEGREES.index("IMGD"),
            help="Used for the degree-alignment score.",
        )

        from tailoring.ui_diagnostics_settings import render_debug_diagnostics

        show_debug_details, show_debug_text = render_debug_diagnostics(st)

        st.divider()

        if st.button("➕ New Application Session", width="stretch"):
            application_id = create_empty_application_session(degree=degree)

            reset_current_application()
            st.session_state["current_application_id"] = application_id
            st.session_state["flash_message"] = (
                f"Started new application session #{application_id}. "
                "Upload a resume and paste a job description."
            )

            st.rerun()

        st.subheader("Application Sessions")

        application_session_display = st.selectbox(
            "Application sessions shown",
            options=[5, 10, 20, 40, 50, 100, "All"],
            index=2,
            key="application_session_display_limit_v2",
            help="Limit the sidebar to recently updated sessions, or show every stored session.",
        )
        show_all_application_sessions = application_session_display == "All"
        # SQLite's LIMIT -1 means no limit; unlike the previous 1000-row cap,
        # "All" really includes every stored application session.
        application_session_limit = -1 if show_all_application_sessions else int(application_session_display)
        recent_applications = timed_ui_call(
            "application_list_read", get_recent_applications, limit=application_session_limit
        )
        current_application_id = st.session_state.get("current_application_id")
        from tailoring.phase9f_current_score_v312b216c import load_active_score, sidebar_score_label
        # Validate only the loaded workspace, not every historical sidebar row.
        score_display_diagnostics = {}
        if current_application_id is not None:
            try:
                from tailoring.phase9f_workspace_restore_v312b216c2 import restore_accepted_workspace
                score_workspace = timed_ui_call("sidebar_workspace_restore", restore_accepted_workspace, st, int(current_application_id),
                    timed_ui_call("workspace_context_read", get_resume_workspace_context, int(current_application_id)))
                active_score_projection = timed_ui_call("saved_score_projection", load_active_score, int(current_application_id),
                    score_workspace, score_display_diagnostics)
            except Exception:
                active_score_projection = None
                score_display_diagnostics['reason'] = 'Current workspace could not be validated.'
        if current_application_id is not None:
            st.session_state[f"b216c2_score_reason_{current_application_id}"] = score_display_diagnostics.get('reason', '')
        st.caption("The active session shows its verified fitted score when current; other sessions show saved scores. Draft verification is not approval.")
        if current_application_id is not None and not active_score_projection and score_display_diagnostics.get('reason'):
            st.caption('Active score: ' + score_display_diagnostics['reason'])
        if active_score_projection:
            from tailoring.phase9f_v37_bonus_view import native_bonus_line

            active_bonus = native_bonus_line(active_score_projection.get('native_bonus'), 'after')
            if active_bonus:
                st.caption(active_bonus + ' · Verified coverage units')

        if show_all_application_sessions:
            st.caption(f"Showing all {len(recent_applications)} stored application sessions.")
        else:
            st.caption(
                f"Showing {len(recent_applications)} most recently updated sessions "
                f"(Top {application_session_display}). Choose All to see older sessions."
            )

        if not recent_applications:
            st.caption("No application sessions yet.")
        else:
            for app_id, session_name, job_title, company, score, has_report, updated_at in recent_applications:
                is_current = current_application_id == app_id

                if has_report:
                    display_name = session_name or job_title or f"Application {app_id}"

                    score_label_v312b216c = sidebar_score_label(score, active_score_projection if is_current else None)
                    label = f"{display_name} — {score_label_v312b216c}" if score_label_v312b216c else display_name

                    if is_current:
                        label = f"✅ {label}"
                    else:
                        label = f"📄 {label}"
                else:
                    display_name = session_name or f"Application {app_id}"
                    label = f"✅ {display_name} (Draft)" if is_current else f"📝 {display_name} (Draft)"

                if show_all_application_sessions:
                    label = f"App #{app_id} · {label}"

                row_col, menu_col = st.columns([0.82, 0.18])

                with row_col:
                    if st.button(label, key=f"load_app_{app_id}", width="stretch"):
                        saved = timed_ui_call("application_record_read", get_application_by_id, app_id)

                        if saved:
                            if saved.get("report") is None:
                                st.session_state.pop("latest_report", None)
                            else:
                                st.session_state["latest_report"] = saved["report"]

                            st.session_state["cover_letter"] = saved.get("cover_letter", "")
                            st.session_state["resume_filename"] = saved.get("resume_filename", "")
                            st.session_state["current_application_id"] = app_id
                            st.session_state["revision_history"] = []
                            st.session_state["analysis_chat"] = []
                            timed_ui_call(
                                "saved_session_restore", _restore_application_tailoring_to_session, app_id
                            )

                            # Clear upload/JD inputs when switching sessions.
                            # Saved sessions restore the report, not the original uploaded file.
                            st.session_state["input_reset_counter"] += 1

                            st.session_state["flash_message"] = f"Loaded application session #{app_id}."
                            st.rerun()

                with menu_col:
                    with st.popover("⋯", width="stretch"):
                        st.write(f"**{display_name}**")

                        new_name = st.text_input(
                            "Rename session",
                            value=display_name,
                            key=f"session_name_{app_id}",
                        )

                        if st.button("Rename", key=f"rename_app_{app_id}", width="stretch"):
                            cleaned_name = new_name.strip()

                            if cleaned_name:
                                rename_application_session(app_id, cleaned_name)
                                st.session_state["flash_message"] = "Session renamed."
                                st.rerun()
                            else:
                                st.warning("Session name cannot be empty.")

                        st.divider()

                        if st.button("Delete", key=f"delete_app_{app_id}", width="stretch"):
                            st.session_state["pending_delete_application_id"] = app_id
                            st.rerun()

                pending_delete_id = st.session_state.get("pending_delete_application_id")

                if pending_delete_id == app_id:
                    st.warning(f"Delete '{display_name}'? This cannot be undone.")

                    delete_local_files = st.checkbox(
                        "Also delete this session's saved résumé and generated DOCX/PDF files",
                        value=True,
                        key=f"delete_local_files_{app_id}",
                        help=(
                            "Deletes only app-owned files whose names begin with "
                            f"app_{app_id}_. Files you already downloaded elsewhere "
                            "are not affected."
                        ),
                    )

                    confirm_col, cancel_col = st.columns(2)

                    with confirm_col:
                        if st.button("Confirm", key=f"confirm_delete_{app_id}", width="stretch"):
                            st.session_state["flash_message"] = _delete_application_session_from_ui(
                                app_id, delete_local_files
                            )

                            st.rerun()

                    with cancel_col:
                        if st.button("Cancel", key=f"cancel_delete_{app_id}", width="stretch"):
                            st.session_state.pop("pending_delete_application_id", None)
                            st.rerun()

        st.divider()

        st.write("**How to use**")
        st.write("1. Click **New Application Session** to start a blank session.")
        st.write("2. Upload a PDF or DOCX resume.")
        st.write("3. Paste the target job description.")
        st.write("4. Click **Analyze Resume**.")
        st.write("5. Optionally generate or revise a cover letter.")

    elif page == "Tailor Resume":
        st.subheader("Tailor Resume")
        st.caption(
            "Analyse a job description without creating an Application Session."
        )
    elif page == "Application Tracker":
        st.subheader("Application Tracker")
        st.caption(
            "Review submission status, progress charts, and Excel export."
        )
    elif page == "Cache & Evidence Intelligence":
        st.subheader("Cache & Evidence Intelligence")
        st.caption("Inspect and maintain the workspace cache.")
    elif page == "Job Finder":
        st.subheader("Job Finder")
        st.caption(
            "Fetch and search normalized Singapore job postings, then hand a selected JD into a new Application Session."
        )
    elif page == "Capability Discovery":
        st.subheader("Capability Discovery")
        st.caption(
            "Review unresolved deterministic taxonomy observations, record human triage decisions, and prepare genuine research candidates for TQ-D3."
        )
    elif page == "Job Market Insights":
        st.subheader("Job Market Insights")
        st.caption(
            "This page aggregates job descriptions from all previous Analyze Resume runs."
        )

        try:
            index_count = get_chroma_index_count()
            st.metric("Indexed Chunks", index_count)
        except Exception:
            st.metric("Indexed Chunks", 0)

        saved_jd_count = len(get_recent_job_descriptions(limit=200))
        st.metric("Analyzed JDs", saved_jd_count)

        st.info(
            "Run Analyze Resume on one or more jobs first. Then this page can answer questions across those analyzed job descriptions."
        )
    elif page == "Blueprint Library":
        st.subheader("Blueprint Library")
        st.caption(
            "Approve and inspect immutable reusable role-family blueprint versions."
        )
    elif page == "Tag Library":
        st.subheader("Tag Library")
        st.caption(
            "Manage Blueprint tag vocabulary and lane-tag metadata."
        )
    else:
        st.subheader("Profile & Evidence")
        st.caption("Manage truthful reusable profile evidence.")


finish_ui_timing("sidebar", _ui_sidebar)
if page != "Cache & Evidence Intelligence":
    for _cache_key in list(st.session_state):
        if _cache_key == "cache_capacity_preview" or (_cache_key.startswith("cache_") and _cache_key.endswith("_pending")):
            st.session_state.pop(_cache_key, None)
if page != "Application Sessions":
    st.session_state.pop("_ui_diagnostic_download", None)
    if st.session_state.get("_application_cache_scope"):
        from tailoring.evidence_cache_management_ui import reset_application_cache_state

        reset_application_cache_state(st)
    for _workspace_action_key in list(st.session_state):
        if _workspace_action_key.startswith("phase9e1_workspace_confirm_"):
            st.session_state.pop(_workspace_action_key, None)
if page == "Tailor Resume":
    render_phase9f_jd_intake()

elif page == "Application Tracker":
    render_application_tracker(delete_session=_delete_application_session_from_ui)

elif page == "Cache & Evidence Intelligence":
    from database.tailoring_version_manager import DB_PATH as evidence_cache_workspace_db
    from tailoring.evidence_cache_management_ui import render_cache_management

    render_cache_management(st, evidence_cache_workspace_db)

elif page == "Application Sessions":
    _ui_saved_session = start_ui_timing("application_session_render")
    _ui_inputs = start_ui_timing("session_inputs_and_report")
    previous_cache_scope = st.session_state.get("_application_cache_scope")
    if previous_cache_scope and str(previous_cache_scope[1]) != str(st.session_state.get("current_application_id")):
        from tailoring.evidence_cache_management_ui import reset_application_cache_state

        reset_application_cache_state(st)
    st.header("Application workflow")
    from tailoring.session_section_navigation import SectionNavigation, section_bookmark, skill_evidence_details
    section_navigation = SectionNavigation(st.session_state.get("current_application_id"))
    if st.session_state.get("current_application_id") is not None:
        from tailoring.initial_analysis_explainer_ui import render_application_bound_jd
        section_navigation.add("bound-job", "Job requirements and description", marker=True)
        timed_ui_call("session_bound_jd", render_application_bound_jd, st, int(st.session_state["current_application_id"]))
    input_suffix = st.session_state["input_reset_counter"]

    has_loaded_application_report = bool(
        st.session_state.get("current_application_id") is not None
        and isinstance(st.session_state.get("latest_report"), dict)
    )
    input_panel = (
        st.expander(
            "Replace résumé or job description",
            expanded=False,
        )
        if has_loaded_application_report
        else st.container()
    )
    with input_panel:
        uploaded_resume = st.file_uploader(
            "Upload resume",
            type=["pdf", "docx"],
            key=f"resume_upload_{input_suffix}",
            help="Upload a text-based PDF or DOCX resume. Scanned PDFs may not parse correctly.",
        )

        uploaded_resume_is_docx = bool(
            uploaded_resume is not None
            and str(uploaded_resume.name).lower().endswith(".docx")
        )

        if uploaded_resume is None:
            save_resume_docx_for_editing = False
            st.caption(
                "Upload a DOCX when you want the app to generate an edited "
                "Word-document copy. PDFs can still be analysed."
            )
        elif uploaded_resume_is_docx:
            save_resume_docx_for_editing = st.checkbox(
                "Save this DOCX so the app can generate an edited resume copy",
                value=True,
                key=f"save_resume_docx_{input_suffix}",
                help=(
                    "The app saves a session-owned local copy. The uploaded "
                    "original is not overwritten."
                ),
            )
        else:
            save_resume_docx_for_editing = False
            st.info(
                "This PDF can be analysed, but tailored Word-document generation "
                "requires a DOCX source. Upload the DOCX version in a new or "
                "re-analysed session when you need an edited copy."
            )

        jd_text_input = st.text_area(
            "Paste job description",
            height=260,
            key=f"jd_text_{input_suffix}",
            placeholder=(
                "Paste the full job description here, including responsibilities, "
                "requirements, tools, technologies, and soft skills..."
            ),
        )

        with st.expander("Optional JD metadata", expanded=False):
            jd_company_input = st.text_input(
                "Company",
                key=f"jd_company_{input_suffix}",
            )
            jd_job_title_input = st.text_input(
                "Job title / Role",
                key=f"jd_job_title_{input_suffix}",
            )
            jd_location_input = st.text_input(
                "Location",
                key=f"jd_location_{input_suffix}",
            )
            jd_source_url_input = st.text_input(
                "Source URL",
                key=f"jd_source_url_{input_suffix}",
            )
            st.caption(
                "These fields help label and save the application. They do not "
                "create résumé evidence."
            )

        with st.expander("Optional JD requirement overrides", expanded=False):
            jd_preferred_requirements_input = st.text_area(
                PREFERRED_REQUIREMENTS_LABEL,
                height=120,
                key=f"jd_preferred_requirements_{input_suffix}",
                placeholder=(
                    "Paste one full requirement per line, ideally using the "
                    "exact wording from the JD."
                ),
                help=PREFERRED_REQUIREMENTS_HELP,
            )
            st.caption(
                "Explicit user input has highest importance precedence. Matching "
                "is deterministic and conservative: no fuzzy requirement "
                "reclassification."
            )

        analyze_clicked = st.button("Analyze Resume", type="primary", width="stretch")

        analysis_cache_mode = st.radio(
            "Analysis mode",
            options=ANALYSIS_CACHE_MODE_OPTIONS,
            index=0,
            horizontal=True,
            key=f"analysis_cache_mode_{input_suffix}",
            help=(
                "Choose exactly one mode. Reuse loads an exact saved analysis "
                "when available. Force fresh bypasses the cache and incurs normal "
                "model usage."
            ),
        )
        reuse_exact_analysis_cache, force_fresh_analysis = (
            resolve_analysis_cache_mode(analysis_cache_mode)
        )
        st.caption(
            "Reuse exact saved analysis avoids model calls on an exact cache hit. "
            "Force fresh AI analysis always runs the analysis pipeline again."
        )

    if analyze_clicked:
        if uploaded_resume is None:
            st.error("Please upload a resume first.")
            st.stop()

        if not jd_text_input.strip():
            st.error("Please paste a job description first.")
            st.stop()

        try:
            with st.status("Reading resume...", expanded=True) as status:
                resume_text = read_uploaded_resume(uploaded_resume)

                if show_debug_text:
                    with st.expander(
                        "Debug: Extracted resume text",
                        expanded=True,
                    ):
                        st.text(resume_text[-3000:])

                st.write(
                    f"Extracted {len(resume_text)} characters from resume."
                )
                actual_page_count = (
                    calculate_uploaded_resume_page_count(uploaded_resume)
                )
                if actual_page_count is None:
                    st.write(
                        "Rendered page count could not be determined. "
                        "Structure analysis will treat it as unknown."
                    )
                else:
                    st.write(
                        f"Detected {actual_page_count} rendered résumé page(s)."
                    )

                jd_text = validate_jd_text(jd_text_input)
                st.write(
                    f"Read {len(jd_text)} characters from job description."
                )
                preferred_requirement_overrides = (
                    normalise_requirement_override_lines(
                        jd_preferred_requirements_input
                    )
                )
                override_cache_identity = (
                    preferred_requirement_override_cache_identity(
                        preferred_requirement_overrides
                    )
                )

                application_id = st.session_state.get(
                    "current_application_id"
                )
                if application_id is None:
                    application_id = create_empty_application_session(
                        degree=degree
                    )
                    st.session_state[
                        "current_application_id"
                    ] = application_id

                analysis_fingerprint = build_analysis_input_fingerprint(
                    resume_text=resume_text,
                    jd_text=jd_text,
                    degree=degree,
                    actual_page_count=actual_page_count,
                    model_id=get_active_model("analysis"),
                    retrieval_config={
                        "capability_rag_mode": os.getenv(
                            "CAPABILITY_RAG_MODE",
                            "lexical",
                        ),
                        "capability_rag_top_k": os.getenv(
                            "CAPABILITY_RAG_TOP_K",
                            "5",
                        ),
                        "capability_rag_vector_threshold": os.getenv(
                            "CAPABILITY_RAG_VECTOR_THRESHOLD",
                            "0.30",
                        ),
                        "jd_user_override_identity": override_cache_identity,
                        "document_authority": DOCUMENT_ANALYSIS_VERSION,
                    },
                )

                cached_analysis = None
                cross_application_cache_hit = False
                if (
                    reuse_exact_analysis_cache
                    and not force_fresh_analysis
                ):
                    cached_analysis = find_cached_analysis(
                        application_id=application_id,
                        input_fingerprint=analysis_fingerprint,
                    )
                    if not isinstance(cached_analysis, dict):
                        cached_analysis = find_reusable_analysis(
                            input_fingerprint=analysis_fingerprint,
                            exclude_application_id=application_id,
                        )
                        cross_application_cache_hit = isinstance(
                            cached_analysis,
                            dict,
                        )

                # The cache key alone does not prove current taxonomy,
                # registry, or scorer identity. Do not re-seal an outdated
                # native score under a new identity on explicit re-analysis.
                if isinstance(cached_analysis, dict):
                    from tailoring.document_grounded_analysis import validate_document_report
                    from tailoring.job_match_ab_analysis import current_ab_identity
                    cached_report = cached_analysis.get("report") or {}
                    try:
                        cached_authority = validate_document_report(cached_report)
                        cached_is_current = (
                            cached_authority.get("identity") == current_ab_identity(jd_text)
                        )
                    except (ValueError, KeyError, TypeError):
                        cached_is_current = False
                    if not cached_is_current:
                        cached_analysis = None
                        cross_application_cache_hit = False

                analysis_cache_hit = isinstance(
                    cached_analysis,
                    dict,
                )
                if analysis_cache_hit:
                    if cross_application_cache_hit:
                        report = prepare_reusable_analysis_report(
                            cached_analysis
                        )
                        # The source Application Session's historical model
                        # usage belongs to that session only.
                        report["api_cost_summary"] = summarise_api_calls([])
                        cache_analysis_id = ""
                    else:
                        activated = cached_analysis
                        report = deepcopy(
                            activated.get("report") or {}
                        )
                        cache_analysis_id = activated.get(
                            "analysis_id",
                            "",
                        )

                    report["raw_jd_text"] = jd_text
                    cache_debug = {
                        "status": "hit",
                        "input_fingerprint": analysis_fingerprint,
                        "analysis_id": cache_analysis_id,
                        "cache_version": ANALYSIS_CACHE_VERSION,
                    }
                    if cross_application_cache_hit:
                        cache_debug.update(
                            {
                                "reuse_scope": "cross_application",
                                "source_application_id": cached_analysis.get(
                                    "application_id"
                                ),
                                "source_analysis_id": cached_analysis.get(
                                    "analysis_id",
                                    "",
                                ),
                            }
                        )

                    report.setdefault("meta", {})[
                        "analysis_cache"
                    ] = cache_debug
                    record_zero_cost_action_event(
                        application_id=application_id,
                        action="analyse_resume",
                        note=(
                            (
                                "Exact cross-application analysis cache hit; "
                                "the résumé/JD analysis AI was not called."
                            )
                            if cross_application_cache_hit
                            else (
                                "Exact persistent analysis cache hit; "
                                "the résumé/JD analysis AI was not called."
                            )
                        ),
                    )
                    status.update(
                        label=(
                            "Loaded exact saved analysis from another "
                            "application."
                            if cross_application_cache_hit
                            else "Loaded exact saved analysis."
                        ),
                        state="complete",
                    )
                else:
                    status.update(
                        label="Running AI analysis...",
                        state="running",
                    )
                    reset_call_ledger()
                    report = run_resume_analysis(
                        resume_text,
                        jd_text,
                        degree,
                        actual_page_count=actual_page_count,
                    )
                    report["raw_jd_text"] = jd_text
                    report.setdefault("meta", {})[
                        "analysis_cache"
                    ] = {
                        "status": (
                            "forced_refresh"
                            if force_fresh_analysis
                            else "miss"
                        ),
                        "input_fingerprint": analysis_fingerprint,
                        "analysis_id": "",
                        "cache_version": ANALYSIS_CACHE_VERSION,
                    }
                    status.update(
                        label="Analysis complete.",
                        state="complete",
                    )

            application_id = int(
                st.session_state["current_application_id"]
            )
            report = apply_application_session_jd_user_inputs(
                report,
                raw_jd_text=jd_text,
                raw_resume_text=resume_text,
                company=jd_company_input,
                job_title=jd_job_title_input,
                location=jd_location_input,
                source_url=jd_source_url_input,
                preferred_requirements=preferred_requirement_overrides,
            )
            # User-input normalization affects metadata/requirement policy;
            # the authoritative receipt retains the exact analyzed JD text.
            report["raw_jd_text"] = jd_text
            report["raw_resume_text"] = resume_text
            from tailoring.document_grounded_analysis import seal_document_report
            seal_document_report(report)

            snapshot = persist_explicit_application_analysis(
                application_id=application_id,
                input_fingerprint=analysis_fingerprint,
                resume_filename=uploaded_resume.name,
                report=report,
                analysis_model=get_active_model("analysis"),
                raw_jd_text=jd_text,
                reused_snapshot=cached_analysis if analysis_cache_hit else None,
            )
            report.setdefault("meta", {})["analysis_cache"]["analysis_id"] = snapshot["analysis_id"]

            # A fresh analysis or a newly attached cross-application snapshot
            # replaces what is currently displayed, but historical approved/draft
            # generations and their output files remain persisted for comparison
            # and restoration.
            if not analysis_cache_hit or cross_application_cache_hit:
                for key in [
                    f"tailored_projects_result_{application_id}",
                    f"tailored_projects_fit_{application_id}",
                    f"tailored_skills_result_{application_id}",
                    f"tailored_resume_copy_path_{application_id}",
                    f"tailored_resume_fit_result_{application_id}",
                    f"debug_project_tailor_inputs_{application_id}",
                    f"project_candidate_pool_{application_id}",
                    f"project_tailor_debug_path_{application_id}",
                    f"project_tailor_input_fingerprint_{application_id}",
                ]:
                    st.session_state.pop(key, None)

            if save_resume_docx_for_editing:
                if uploaded_resume.name.lower().endswith(".docx"):
                    saved_resume_docx_path = (
                        save_uploaded_docx_for_editing(
                            uploaded_resume,
                            application_id=application_id,
                        )
                    )
                    st.session_state[
                        "saved_resume_docx_path"
                    ] = str(saved_resume_docx_path)
                    st.session_state[
                        f"saved_resume_docx_path_{application_id}"
                    ] = str(saved_resume_docx_path)
                else:
                    st.warning(
                        "Analysis was saved, but editable résumé-copy "
                        "generation requires a DOCX file."
                    )

            jd_library_message = ""
            try:
                jd_profile_for_library = (
                    canonical_jd_profile_for_application_session(report)
                )
                jd_save_result = (
                    save_or_link_job_description_for_application(
                        application_id=application_id,
                        raw_text=jd_text,
                        jd_profile=jd_profile_for_library,
                        title=jd_profile_for_library.get(
                            "job_title",
                            "",
                        ),
                        company=jd_profile_for_library.get(
                            "company",
                            "",
                        ),
                        location=jd_profile_for_library.get(
                            "location",
                            "",
                        ),
                        source_type="application_session",
                        # Source URL belongs to this report's 2.3a provenance,
                        # not to a shared canonical JD row reused by another
                        # application.
                        source_url=None,
                    )
                )
                orphaned_canonical_id = jd_save_result.get(
                    "orphaned_canonical_jd_id"
                )
                if orphaned_canonical_id:
                    delete_job_description_from_chroma(
                        jd_save_result.get(
                            "orphaned_job_description_id"
                        ),
                        canonical_jd_id=orphaned_canonical_id,
                    )
                if jd_save_result.get("needs_chroma_index"):
                    chunk_count = index_job_description_to_chroma(
                        int(jd_save_result["job_description_id"])
                    )
                    jd_library_message = (
                        " Indexed canonical JD into Chroma with "
                        f"{chunk_count} chunks."
                    )
                else:
                    jd_library_message = (
                        " Reused the existing canonical JD; no duplicate "
                        "embeddings were created."
                    )
            except Exception as rag_exc:
                jd_library_message = (
                    f" RAG indexing skipped: {rag_exc}"
                )

            if cross_application_cache_hit or not analysis_cache_hit:
                if not analysis_cache_hit:
                    append_api_usage(
                        application_id=application_id,
                        action="analyse_resume",
                        report=report,
                    )

            st.session_state["latest_report"] = report
            st.session_state["resume_filename"] = uploaded_resume.name
            st.session_state[
                "current_application_id"
            ] = application_id
            st.session_state.pop("cover_letter", None)
            st.session_state["revision_history"] = []
            st.session_state["analysis_chat"] = []
            st.session_state["flash_message"] = (
                f"Saved application session #{application_id}."
                f"{jd_library_message}"
            )
            st.rerun()

        except ValueError as exc:
            st.error(f"Input error: {exc}")
            st.stop()
        except RuntimeError as exc:
            st.error(f"LLM/API error: {exc}")
            st.info(
                "Check your .env file locally, or Streamlit Cloud "
                "secrets after deployment."
            )
            st.stop()
        except Exception as exc:
            st.error(f"Unexpected error: {exc}")
            st.stop()

    render_ai_action_subtotal(
        application_id=st.session_state.get(
            "current_application_id"
        ),
        actions=["analyse_resume"],
        label="Analyse Resume subtotal",
    )


    persisted_application_report = st.session_state.get("latest_report")
    current_analysis_report = (
        refresh_application_session_analysis_report(
            persisted_application_report
        )
        if isinstance(persisted_application_report, dict)
        else persisted_application_report
    )
    report = current_analysis_report
    current_application_id = st.session_state.get("current_application_id")
    finish_ui_timing("session_inputs_and_report", _ui_inputs)
    _ui_saved_views = start_ui_timing("session_saved_views_and_base")
    _ui_tailoring_controls = _ui_saved_results = None

    if current_application_id is not None and not report:
        section_navigation.add("saved-analysis", "Initial résumé analysis", marker=True)
        st.subheader("Step 1 — Initial Résumé Analysis")
        from tailoring.initial_analysis_explainer_ui import render_application_initial_analysis, render_discovery_history
        render_application_initial_analysis(st, int(current_application_id), resume_only=True, show_comparison=False)
        render_discovery_history(st, int(current_application_id))
    if report:
        overall_score = saved_overall_score(report)
        section_navigation.add("saved-analysis", "Saved analysis", marker=True)
        passed = bool(report.get("passes_ats_threshold", False))

        st.divider()
        if current_application_id is not None:
            timed_ui_call("session_workflow_overview", render_application_workflow_overview,
                application_id=int(current_application_id), baseline_report=report,
            )
            # session_tables_v2_global_control
            from tailoring.session_table_ui_v2 import render_session_table_controls
            render_session_table_controls(st, application_id=current_application_id)
            # Label the baseline from its authoritative entry path, not its score.
            from tailoring.phase9f_explainer_stage_v2_1 import confirmed_phase9f_session
            if (not (report.get("meta") or {}).get("document_analysis")
                    and confirmed_phase9f_session(int(current_application_id))):
                from tailoring.phase9f_session_handoff import render_phase9f_selected_source_analysis
                if active_score_projection and active_score_projection['application_id'] == int(current_application_id):
                    from tailoring.phase9f_current_score_v312b216c import render_current_base
                    st.subheader("Step 1 — Selected Base Résumé Analysis")
                    render_current_base(st, active_score_projection)
                    with st.expander("Historical Selected Base confirmation and requirement evidence"):
                        timed_ui_call("session_saved_base_analysis", render_phase9f_selected_source_analysis, st, int(current_application_id))
                else:
                    st.subheader("Step 1 — Historical Selected Base Résumé Analysis")
                    st.caption("Frozen confirmation-time score. No matching current fitted-document verification is available to this display yet; inspect Phase 8 when available.")
                    timed_ui_call("session_saved_base_analysis", render_phase9f_selected_source_analysis, st, int(current_application_id))
            else:
                st.subheader("Step 1 — Initial Résumé Analysis")
                from tailoring.initial_analysis_explainer_ui import render_application_initial_analysis
                render_application_initial_analysis(st, int(current_application_id), resume_only=True, show_comparison=False)
            from tailoring.initial_analysis_explainer_ui import render_discovery_history
            timed_ui_call("session_discovery_history", render_discovery_history, st, int(current_application_id))
            from tailoring.reviewed_analysis_selection_ui import render_reviewed_analysis_selection
            timed_ui_call("session_reviewed_analysis", render_reviewed_analysis_selection, st, int(current_application_id))
            from tailoring.initial_analysis_explainer_ui import render_tailoring_evidence_opportunities
            st.subheader("Step 2 — Evidence available for tailoring")
            timed_ui_call("session_evidence_opportunities", render_tailoring_evidence_opportunities, st, report)

        has_current_legacy_result = False
        if current_application_id is not None:
            st.caption(f"Current application session: #{current_application_id}")
            has_current_legacy_result = (
                timed_ui_call("session_legacy_result", render_current_legacy_resume_result,
                    application_id=int(current_application_id),
                )
            )
            if not has_current_legacy_result:
                from tailoring.phase9f_workspace_restore_v312b216c2 import show_unapproved_workspace
                recovery_workspace = timed_ui_call("session_recovery_workspace", get_resume_workspace_context, int(current_application_id))
                if show_unapproved_workspace(int(current_application_id), recovery_workspace):
                    from tailoring.phase9e1_resume_workspace_ui import render_resume_workspace
                    render_resume_workspace(application_id=int(current_application_id))

        phase9a_jd_record: dict[str, Any] = {}
        if current_application_id is not None:
            phase9a_jd_record = (
                get_exact_job_description_for_application(
                    int(current_application_id)
                )
                or {}
            )

        # The authoritative document receipt renders its taxonomy accounting once.

        # `persisted_application_report` remains the historical DB/session
        # payload. `current_analysis_report` is the deterministic current view.
        phase9e_context: dict[str, Any] = {
            "status": "unbound",
            "can_generate": False,
            "reasons": [
                "Bind a current Phase 9E starting source before tailoring."
            ],
        }
        if current_application_id is not None:
            st.subheader("Step 3 — Tailoring base decision")
            section_navigation.add("tailoring-base", "Tailoring base decision", marker=True)
            # b251_source_synchronization_ui: passive preview + guarded explicit revision
            from tailoring.source_synchronization_ui_b251 import render_source_synchronization
            timed_ui_call("session_source_synchronization", render_source_synchronization, st, application_id=int(current_application_id))
            source_comparison_report = timed_ui_call("session_copy_saved_report", deepcopy, persisted_application_report)
            try:
                from tailoring.initial_analysis_explainer import load_frozen_document_report
                source_comparison_report['frozen_initial_resume_report'] = timed_ui_call(
                    "session_frozen_report_read", load_frozen_document_report, int(current_application_id))
            except (ValueError, sqlite3.Error):
                pass
            if has_current_legacy_result:
                with st.expander(
                    "Optional Phase 9E source migration",
                    expanded=False,
                ):
                    phase9e_context = (
                        timed_ui_call("session_blueprint_currentness", render_phase9e_blueprint_selection,
                            application_id=int(current_application_id),
                            baseline_report=source_comparison_report,
                        )
                    )
            else:
                phase9e_context = timed_ui_call("session_blueprint_currentness", render_phase9e_blueprint_selection,
                    application_id=int(current_application_id),
                    baseline_report=source_comparison_report,
                )
            selected_report = phase9e_context.get("effective_report")
            st.subheader("Step 4 — Selected base")
            selected_decision = phase9e_context.get("decision") or {}
            if (not selected_report and selected_decision.get("current_scope_status") == "current"
                    and selected_decision.get("scope_activation_status") == "active"):
                # A bound source can be displayed before explicit execution.
                # Reuse its frozen native receipt, without starting tailoring.
                from tailoring.phase9e_blueprint_selection import build_effective_tailoring_report
                try:
                    selected_report = build_effective_tailoring_report(source_comparison_report, selected_decision)
                except (ValueError, KeyError, TypeError) as exc:
                    st.caption("Selected receipt unavailable — " + str(exc))
            step4_current_score = (active_score_projection if active_score_projection
                and active_score_projection['application_id'] == int(current_application_id)
                and selected_decision.get('current_scope_status') == 'current'
                and selected_decision.get('scope_activation_status') == 'active'
                and selected_decision.get('decision_fingerprint') == active_score_projection['decision_fingerprint'] else None)
            if step4_current_score:
                from tailoring.phase9f_current_score_v312b216c import render_current_base
                render_current_base(st, step4_current_score)
            # Preserve the previous source/evidence view, including its original scores.
            from contextlib import nullcontext
            with (st.expander("Historical / original Selected Base analysis") if step4_current_score else nullcontext()):
                if (selected_decision.get("current_scope_status") == "current" and isinstance(selected_report, dict)
                        and (selected_report.get("meta") or {}).get("document_analysis")):
                    from tailoring.initial_analysis_explainer_ui import render_selected_base_analysis
                    render_selected_base_analysis(st, selected_report)
                else:
                    # Phase 9F-D already saved a truthful exact-JD starting-source
                    # score, even when no uploaded-document receipt was established.
                    from tailoring.phase9f_session_handoff import load_confirmed_source_view
                    try:
                        bound_view = load_confirmed_source_view(int(current_application_id))
                    except (ValueError, KeyError, TypeError) as exc:
                        st.warning("Confirmed starting-source receipt unavailable — " + str(exc))
                        bound_view = None
                    if bound_view:
                        bound = bound_view["selected"]
                        st.write("**Confirmed starting source:** " + str(bound.get("source_display_name") or "Immutable resume"))
                        st.metric("Historical confirmed source Job Match", int(bound.get("deterministic_alignment_score") or 0))
                        st.caption("Saved Phase 9F exact-JD source analysis, not an uploaded Application résumé document receipt. No analysis was rerun; see the frozen source comparison above.")
                    else:
                        st.caption("Bind a current document-authoritative tailoring base to view Selected Base Analysis.")
                # Read the confirmed Phase 9F-B receipt and saved Phase 8 result only.
                # This is distinct from a frozen Initial Resume Analysis.
                from tailoring.phase9f_base_vs_tailored_explainer import render_selected_base_vs_tailored
                # Step 4 shows the source analysis; the saved delta belongs in Phase 8.
                timed_ui_call("session_base_final_comparison", render_selected_base_vs_tailored,
                    st, int(current_application_id), preview_only=True,
                    historical=(selected_decision.get("current_scope_status") == "stale"
                                or bool(selected_decision.get("scoring_policy_transition"))),
                )
            st.subheader("Step 5 — Tailor résumé")
            if (
                phase9e_context.get("status")
                == PHASE9F_D_EXECUTION_NOT_STARTED_STATUS
                and phase9e_context.get("confirmed_intensity") == "reuse"
            ):
                render_phase9f_reuse_execution(
                    application_id=int(current_application_id),
                    phase9e_context=phase9e_context,
                )
                st.stop()
            if (
                phase9e_context.get("status")
                == PHASE9F_D_EXECUTION_NOT_STARTED_STATUS
                and phase9e_context.get("confirmed_intensity") in {"minor", "full"}
            ):
                render_phase9f_tailoring_execution(
                    application_id=int(current_application_id),
                    phase9e_context=phase9e_context,
                )
                st.stop()
            if str(phase9e_context.get("confirmed_intensity") or "").lower() in {
                "minor",
                "full",
            }:
                timed_ui_call("session_execution_status", render_phase9f_tailoring_execution_status,
                    application_id=int(current_application_id),
                )
            try:
                current_application_result = (
                    timed_ui_call("session_current_resume_result", get_current_application_resume_result,
                        int(current_application_id)
                    )
                )
            except (ValueError, RuntimeError) as exc:
                st.error(str(exc))
                st.stop()
            if (
                current_application_result is not None
                and (
                    current_application_result.get("state") or {}
                ).get("active_output_mode") == "immutable_result"
                and current_application_result.get(
                    "phase9e_decision_fingerprint"
                )
                == (
                    phase9e_context.get("decision") or {}
                ).get("decision_fingerprint")
                and phase9e_context.get("status") == "current"
            ):
                render_phase9e_application_result(
                    application_id=int(current_application_id),
                    result=current_application_result,
                )
                phase9a_raw_jd_text = str(
                    phase9a_jd_record.get("raw_text")
                    or persisted_application_report.get("raw_jd_text")
                    or ""
                )
                render_evidence_opportunity_analysis(
                    application_id=int(current_application_id),
                    baseline_report=current_analysis_report,
                    raw_jd_text=phase9a_raw_jd_text,
                    evidence_items=(
                        []
                        if isinstance(
                            phase9e_context.get("phase9f_f_execution"),
                            dict,
                        )
                        else get_evidence_items(limit=100)
                    ),
                    collapsed=True,
                    frozen_phase9f_scope=(
                        phase9e_context.get("phase9f_f_execution")
                        if isinstance(
                            phase9e_context.get("phase9f_f_execution"),
                            dict,
                        )
                        else None
                    ),
                )
                with st.expander(
                    "Match, scores, reports, and API usage",
                    expanded=False,
                ):
                    render_application_analysis_details(
                        report=current_analysis_report,
                        current_application_id=current_application_id,
                    )
                render_application_analysis_chat(
                    application_id=int(current_application_id),
                    analysis_report=current_analysis_report,
                    persisted_report=persisted_application_report,
                )
                st.stop()

        if current_application_id is not None:
            phase9a_raw_jd_text = str(
                phase9a_jd_record.get("raw_text")
                or persisted_application_report.get("raw_jd_text")
                or ""
            )
            phase9a_decision = (
                phase9e_context.get("decision") or {}
            ).get("recommended_tailoring")
            phase9a_decision_fingerprint = str(
                (
                    phase9e_context.get("binding_identity") or {}
                ).get("decision_fingerprint")
                or (
                    phase9e_context.get("decision") or {}
                ).get("decision_fingerprint")
                or ""
            )
            phase9a_lifecycle_state = load_blueprint_lifecycle_state(
                application_id=int(current_application_id),
                current_phase9e_decision_fingerprint=(
                    phase9a_decision_fingerprint
                ),
            )
            phase9a_lifecycle_stage = str(
                (
                    phase9a_lifecycle_state.get("summary") or {}
                ).get("current_stage")
                or ""
            )
            phase9a_workspace_state = get_resume_workspace_context(
                int(current_application_id)
            )
            phase9a_has_working_draft = bool(
                phase9a_workspace_state.get("loaded_mode")
                == "working_draft"
                and isinstance(
                    phase9a_workspace_state.get("loaded_generation"),
                    dict,
                )
            )
            render_evidence_opportunity_analysis(
                application_id=int(current_application_id),
                baseline_report=current_analysis_report,
                raw_jd_text=phase9a_raw_jd_text,
                evidence_items=(
                    []
                    if isinstance(
                        phase9e_context.get("phase9f_f_execution"),
                        dict,
                    )
                    else get_evidence_items(limit=100)
                ),
                collapsed=(
                    (phase9a_has_working_draft or (phase9a_decision in {
                        "reuse_approved_source",
                        "reuse_unchanged",
                    }
                    or phase9a_lifecycle_stage in {
                        "phase9b",
                        "phase9c",
                        "phase9d",
                        "phase9e",
                    }))
                ),
                frozen_phase9f_scope=(
                    phase9e_context.get("phase9f_f_execution")
                    if isinstance(
                        phase9e_context.get("phase9f_f_execution"),
                        dict,
                    )
                    else None
                ),
            )

        with st.expander(
            "Match, scores, reports, and API usage",
            expanded=False,
        ):
            render_application_analysis_details(
                report=current_analysis_report,
                current_application_id=current_application_id,
            )

        phase9e_ready = bool(phase9e_context.get("can_generate"))
        phase9e_enforced = bool(phase9e_context.get("phase9e_enforced"))
        phase9f_d_execution_waiting = (
            phase9e_context.get("status")
            == PHASE9F_D_EXECUTION_NOT_STARTED_STATUS
        )
        phase9f_f_execution = (
            deepcopy(phase9e_context.get("phase9f_f_execution"))
            if isinstance(phase9e_context.get("phase9f_f_execution"), dict)
            else None
        )
        phase9f_f_active = bool(
            isinstance(phase9f_f_execution, dict)
            and str(
                phase9f_f_execution.get("confirmed_intensity") or ""
            ).lower() in {"minor", "full"}
        )
        phase9f_f_blocked = bool(
            phase9f_f_active
            and str(phase9f_f_execution.get("status") or "") == "blocked"
        )
        phase9f_f_section_scope = (
            deepcopy(phase9f_f_execution.get("section_scope") or {})
            if phase9f_f_active
            else {}
        )
        phase9f_f_stage_outputs = (
            deepcopy(phase9f_f_execution.get("stage_outputs") or {})
            if phase9f_f_active
            else {}
        )
        phase9f_f_legacy_private_execution = bool(
            phase9f_f_active
            and (
                any(
                    key in phase9f_f_stage_outputs
                    for key in (
                        "generation_settings",
                        "projects",
                        "skills",
                        "fitting",
                        "fitting_attempts",
                    )
                )
                or (
                    phase9f_f_stage_outputs.get(
                        "normal_lifecycle_adapter_version"
                    ) != "phase9f-f-normal-generation-lifecycle-v1"
                    and str(
                        phase9f_f_execution.get("generation_id") or ""
                    ).strip()
                )
            )
        )
        phase9f_f_normal_lifecycle = bool(
            phase9f_f_active and not phase9f_f_legacy_private_execution
        )
        phase9f_f_generation_snapshot = (
            deepcopy(phase9f_f_stage_outputs.get("generation_settings") or {})
            if phase9f_f_legacy_private_execution
            else {}
        )
        phase9f_f_generation_settings_locked = bool(
            phase9f_f_legacy_private_execution
            and has_durable_generation_settings_binding(phase9f_f_execution)
        )
        phase9f_f_fit_stage = (
            deepcopy(phase9f_f_stage_outputs.get("fitting") or {})
            if phase9f_f_legacy_private_execution
            else {}
        )
        phase9f_f_fit_settings_locked = bool(
            phase9f_f_legacy_private_execution
            and phase9f_f_fit_stage.get("status") == "completed"
        )
        phase9f_d_intensity_label = str(
            phase9e_context.get("confirmed_intensity_label") or ""
        ).strip()
        phase9e_binding = deepcopy(
            phase9e_context.get("binding_identity") or {}
        )
        phase9e_base_content_fingerprint = (
            stable_content_fingerprint(
                phase9e_context.get("starting_sections") or {}
            )
            if phase9e_enforced and phase9e_ready
            else ""
        )
        phase9e_section_scope = deepcopy(
            phase9e_context.get("section_lock_scope")
            or (
                phase9e_context.get("decision") or {}
            ).get("section_lock_scope")
            or {}
        )
        phase9e_projects_locked = bool(
            phase9e_section_scope.get("projects_locked")
        )
        phase9e_skills_locked = bool(
            phase9e_section_scope.get("skills_locked")
        )
        if phase9e_ready:
            report = deepcopy(phase9e_context["effective_report"])
            if phase9e_enforced:
                binding_marker = str(
                    phase9e_binding.get("decision_fingerprint") or ""
                )
                binding_marker += ":" + str(
                    phase9e_binding.get("workflow_action_fingerprint") or ""
                )
            else:
                binding_marker = f"legacy:{current_application_id}"
        elif phase9f_d_execution_waiting:
            report = deepcopy(current_analysis_report)
            binding_marker = (
                "phase9f-d-bound:"
                + str(phase9e_binding.get("decision_fingerprint") or "")
                + ":not_started"
            )
        else:
            report = deepcopy(current_analysis_report)
            binding_marker = f"blocked:{phase9e_context.get('status', 'unknown')}"

        if current_application_id is not None:
            marker_key = f"phase9e_session_binding_{current_application_id}"
            previous_marker = st.session_state.get(marker_key)
            if should_clear_phase9e_session_state(
                previous_marker=previous_marker,
                binding_marker=binding_marker,
                phase9e_enforced=phase9e_enforced,
            ):
                # An accepted policy can change the marker without changing the frozen draft.
                # Preserve only the exact current decision + snapshot + workflow-action owner.
                from tailoring.phase9f_workspace_restore_v312b216c2 import draft_to_preserve
                retained_draft = (draft_to_preserve(int(current_application_id),
                    get_resume_workspace_context(int(current_application_id)), phase9e_binding, phase9f_f_execution)
                    if phase9e_ready else None)
                for key in (
                    f"tailored_projects_result_{current_application_id}",
                    f"tailored_projects_fit_{current_application_id}",
                    f"tailored_skills_result_{current_application_id}",
                    f"tailored_resume_copy_path_{current_application_id}",
                    f"tailored_resume_fit_result_{current_application_id}",
                    f"tailored_generation_id_{current_application_id}",
                    f"debug_project_tailor_inputs_{current_application_id}",
                    f"project_candidate_pool_{current_application_id}",
                ):
                    st.session_state.pop(key, None)
                if retained_draft is not None:
                    restore_generation_to_session(int(current_application_id), retained_draft)
            st.session_state[marker_key] = binding_marker

        st.divider()
        finish_ui_timing("session_saved_views_and_base", _ui_saved_views)
        _ui_saved_views = None
        _ui_tailoring_controls = start_ui_timing("session_tailoring_controls")
        st.header("Tailor Résumé Content")
        st.caption(
            "Phase 6B uses canonical requirement IDs and fixed Python weights "
            "for Project selection and Skills priorities. AI numeric scores are "
            "diagnostic only."
        )

        workspace_edit_required = False
        workspace_message_context: dict[str, Any] = {}
        previous_scope_message_approved: dict[str, Any] | None = None
        if current_application_id is not None:
            workspace_edit_required = timed_ui_call("session_edit_draft_status", workspace_requires_edit_draft,
                int(current_application_id)
            )
            workspace_message_context = (
                timed_ui_call("session_tailoring_workspace", get_resume_workspace_context,
                    int(current_application_id)
                )
                or {}
            )
            candidate_previous_scope = workspace_message_context.get(
                "previous_scope_approved_generation"
            )
            if isinstance(candidate_previous_scope, dict):
                previous_scope_message_approved = candidate_previous_scope

        if workspace_edit_required:
            if isinstance(previous_scope_message_approved, dict):
                previous_scope_generation_id = str(
                    previous_scope_message_approved.get("generation_id")
                    or ""
                )
                previous_scope_short_id = previous_scope_generation_id[:8]
                st.info(
                    "Approved résumé "
                    f"{previous_scope_short_id or 'result'} belongs to a previous "
                    "Tailoring Base and is read-only. Its approved result and "
                    "earlier Phase 8 / Blueprint lineage remain preserved. "
                    "Start a new résumé from the current Tailoring Base below "
                    "before generating new Projects or Skills."
                )
                if st.button(
                    "Start new résumé from current Tailoring Base",
                    key=(
                        "phase9e1_inline_start_current_base_"
                        f"{current_application_id}_{previous_scope_short_id}"
                    ),
                    type="primary",
                    width="stretch",
                ):
                    transition = start_new_resume_from_current_tailoring_base(
                        application_id=int(current_application_id),
                        previous_scope_generation_id=previous_scope_generation_id,
                    )
                    if not transition.get("ok"):
                        st.error(
                            str(
                                transition.get("message")
                                or "Could not start from the current Tailoring Base."
                            )
                        )
                    else:
                        st.success(
                            str(
                                transition.get("message")
                                or "Current Tailoring Base is ready."
                            )
                        )
                        st.rerun()
            else:
                st.info(
                    "The current approved résumé is read-only. Use "
                    "Revise approved résumé from the Résumé Workspace "
                    "to remove the approval and continue normal editing, "
                    "or Create alternative copy to experiment while "
                    "keeping the approved result active."
                )

        if current_application_id is None:
            st.info("Save or load an application session before tailoring the resume.")
        else:
            if phase9f_f_active:
                lock_projects = not bool(
                    phase9f_f_section_scope.get("projects_addressable")
                )
                lock_skills = not bool(
                    phase9f_f_section_scope.get("skills_addressable")
                )
                update_scope_dirty = False
                st.write("#### Frozen tailoring scope")
                st.caption(
                    f"Projects: {'Will tailor' if not lock_projects else 'Skipped'} · "
                    f"Skills: {'Will tailor' if not lock_skills else 'Skipped'} · "
                    f"Intensity: {str(phase9f_f_execution.get('confirmed_intensity') or '').title()}"
                )
            elif phase9f_d_execution_waiting:
                st.success("Exact starting source is bound.")
                st.info(
                    f"{phase9f_d_intensity_label or 'Confirmed'} tailoring "
                    "has not started yet. The future Phase 9F execution "
                    "router will begin the confirmed path without changing "
                    "the immutable starting source."
                )
            elif not phase9e_ready:
                st.error(
                    "Résumé generation is blocked until the current Phase 9E "
                    "scope is explicitly evaluated and bound."
                )
                for reason in phase9e_context.get("reasons") or []:
                    st.write(f"- {reason}")
            elif phase9e_enforced:
                source = phase9e_context["decision"]["selection"].get(
                    "effective_starting_source"
                ) or phase9e_context["decision"]["selection"][
                    "selected_source"
                ]
                st.success(
                    "All downstream tailoring inputs are using a deep copy of "
                    f"the current immutable Phase 9E {source.replace('_', ' ')} snapshot."
                )
            else:
                st.info(
                    phase9e_context.get("legacy_notice")
                    or "The existing legacy generation scope remains current."
                )
            tailored_projects_key = f"tailored_projects_result_{current_application_id}"
            tailored_fit_key = f"tailored_projects_fit_{current_application_id}"
            tailored_skills_key = f"tailored_skills_result_{current_application_id}"
            tailored_docx_key = f"tailored_resume_copy_path_{current_application_id}"
            tailored_fit_result_key = f"tailored_resume_fit_result_{current_application_id}"
            saved_docx_key = f"saved_resume_docx_path_{current_application_id}"
            tailored_generation_id_key = (
                f"tailored_generation_id_{current_application_id}"
            )

            # Durable F outputs are restored into the ordinary Application
            # Session widgets after a restart.  This touches Streamlit session
            # state only; it never recomputes, writes, or substitutes the
            # frozen execution inputs.
            if phase9f_f_active:
                phase9f_stage_outputs = (
                    phase9f_f_execution.get("stage_outputs") or {}
                )
                phase9f_projects_stage = phase9f_stage_outputs.get("projects") or {}
                phase9f_skills_stage = phase9f_stage_outputs.get("skills") or {}
                if isinstance(phase9f_projects_stage.get("result"), dict):
                    st.session_state[tailored_projects_key] = deepcopy(
                        phase9f_projects_stage["result"]
                    )
                if isinstance(phase9f_skills_stage.get("result"), dict):
                    st.session_state[tailored_skills_key] = deepcopy(
                        phase9f_skills_stage["result"]
                    )
                phase9f_generation_id = str(
                    phase9f_f_execution.get("generation_id") or ""
                )
                selected_generation_id = str(
                    st.session_state.get(tailored_generation_id_key) or ""
                )
                preview_resolution = resolve_phase9f_preview_generation(
                    session_generation_id=selected_generation_id,
                    durable_generation_id=phase9f_generation_id,
                    generation_loader=lambda generation_id: (
                        get_tailoring_generation(
                            current_application_id,
                            generation_id,
                        )
                    ),
                )
                preview_generation = preview_resolution.get("generation")
                if isinstance(preview_generation, dict):
                    restore_generation_to_session(
                        current_application_id,
                        preview_generation,
                    )
                elif phase9f_f_normal_lifecycle and not selected_generation_id:
                    from tailoring.phase9f_generation_recovery_ui import render_unloaded_recovery
                    render_unloaded_recovery(st,int(current_application_id),phase9f_f_execution)

            from tailoring.phase9f_working_settings_v312b214 import (
                settings_widget as _b214_settings_widget, persist_working as _b214_persist,
                saved_settings as _b214_saved_settings,
            )
            restored_settings = st.session_state.get(
                f"restored_tailoring_settings_{current_application_id}",
                {},
            )
            if not isinstance(restored_settings, dict):
                restored_settings = {}
            phase9f_generation_defaults = (
                phase9f_f_generation_snapshot.get("settings")
                if phase9f_f_generation_settings_locked
                else {}
            )
            if not isinstance(phase9f_generation_defaults, dict):
                phase9f_generation_defaults = {}
            # Normal lifecycle settings are generation-owned, not legacy execution defaults.
            _b214_recorded = _b214_saved_settings({"generation_settings": restored_settings})
            generation_control_defaults = {
                **restored_settings,
                **_b214_recorded["generation"],
                **phase9f_generation_defaults,
            }
            phase9f_fit_defaults: dict[str, Any] = {}
            if phase9f_f_active:
                phase9f_fit_snapshot = (
                    phase9f_f_fit_stage.get("fit_settings") or {}
                )
                if not isinstance(phase9f_fit_snapshot, dict):
                    phase9f_fit_snapshot = {}
                if not phase9f_fit_snapshot:
                    fit_attempts = phase9f_f_stage_outputs.get("fitting_attempts") or []
                    if isinstance(fit_attempts, list) and fit_attempts:
                        phase9f_fit_snapshot = (
                            fit_attempts[-1].get("fit_settings") or {}
                            if isinstance(fit_attempts[-1], dict)
                            else {}
                        )
                if isinstance(phase9f_fit_snapshot.get("settings"), dict):
                    phase9f_fit_defaults = phase9f_fit_snapshot["settings"]
            resume_format_preferences = get_resume_format_preferences()
            fit_control_defaults = {
                **resume_format_preferences,
                **restored_settings,
                **phase9f_fit_defaults,
                **(_b214_recorded["fitting"] if phase9f_f_normal_lifecycle else {}),
            }

            phase7_control = get_application_generation_control(
                current_application_id
            )
            if phase9e_enforced:
                phase7_control = constrain_generation_control_to_phase9e(
                    phase7_control,
                    phase9e_binding,
                )
            phase7_flash = st.session_state.pop(
                f"phase7_flash_{current_application_id}",
                "",
            )
            if phase7_flash:
                st.success(phase7_flash)

            if phase9f_d_execution_waiting:
                lock_projects = True
                lock_skills = True
                update_scope_dirty = False
                st.write("#### Section update scope")
                st.caption(
                    "The future Phase 9F execution router will configure the "
                    "supported section scope when the confirmed tailoring "
                    "path begins. No editable working copy exists yet."
                )
            elif phase9f_f_active:
                # The F-owned scope summary above is authoritative.  Do not
                # render the legacy editable/disabled duplicate scope widget.
                update_scope_dirty = False
            else:
                (
                    lock_projects,
                    lock_skills,
                    update_scope_dirty,
                ) = render_tailoring_section_update_scope(
                    application_id=current_application_id,
                    required_phase9e_binding=(
                        phase9e_binding
                        if phase9e_enforced
                        else None
                    ),
                    disabled=(
                        workspace_edit_required
                        or not phase9e_ready
                    ),
                )
            project_controls_disabled = generation_controls_are_locked(
                phase9f_execution_active=phase9f_f_active,
                workspace_edit_required=workspace_edit_required,
                projects_addressable=not lock_projects,
                phase9e_projects_locked=phase9e_projects_locked,
                update_scope_dirty=update_scope_dirty,
                generation_settings_durably_bound=(
                    phase9f_f_generation_settings_locked
                ),
            )

            # Auto determines a concrete count before explicit Projects generation.
            # Existing frozen generation contracts still receive only max_projects.
            auto_preview_candidates = None
            auto_full_preview = None
            project_count_label = _b214_settings_widget(st, current_application_id, "radio",
                "Project count before generation",
                ["Manual (legacy)", "Auto (up to 5)"],
                horizontal=True,
                index=0,
                key=f"adaptive_project_count_mode_{current_application_id}",
                disabled=project_controls_disabled,
                help=(
                    "Auto evaluates the deterministic project candidate preview "
                    "without AI calls. It considers a fifth project only when "
                    "approved Base/Library evidence establishes complementary breadth. "
                    "The explicit Generate button still controls paid generation."
                ),
            )
            max_projects = _b214_settings_widget(st, current_application_id, "slider",
                "Maximum projects",
                min_value=1,
                max_value=8,
                value=int(generation_control_defaults.get("max_projects", 4)),
                key=f"max_projects_{current_application_id}",
                disabled=(project_controls_disabled or project_count_label == "Auto (up to 5)"),
            )
            if (
                project_count_label == "Auto (up to 5)"
                and not project_controls_disabled
                and phase9e_ready
            ):
                try:
                    auto_candidates = build_project_candidate_pool(
                        resume_profile=report.get("resume_profile", {}),
                        evidence_items=get_evidence_items(limit=100),
                    )
                    auto_preview = build_project_selection_preview(
                        project_candidates=auto_candidates,
                        stable_analysis=report.get("stable_analysis", {}),
                        selected_count=5,
                    )
                    max_projects, auto_reason = select_auto_project_count(
                        auto_candidates, auto_preview, maximum=5,
                    )
                    auto_preview_candidates = auto_candidates
                    auto_full_preview = auto_preview
                    st.caption(
                        f"Auto proposes {max_projects} projects for the next "
                        f"explicit generation. {auto_reason}. "
                        "Final one-page fitting may still remove content."
                    )
                except (ValueError, TypeError, KeyError) as auto_error:
                    st.warning(
                        "Auto project-count preview unavailable; manual count "
                        f"remains effective ({max_projects}). Reason: {auto_error}"
                    )

            saved_bullet_allocation_mode = str(
                    generation_control_defaults.get(
                    "bullet_allocation_mode",
                    "all_canonical_before_fitting",
                )
            ).strip().lower()

            bullet_allocation_options = [
                "Adaptive",
                "Prefer available evidence",
                "Fit from all eligible evidence",
            ]
            if (
                saved_bullet_allocation_mode
                == "all_canonical_before_fitting"
            ):
                bullet_allocation_index = 2
            elif (
                saved_bullet_allocation_mode
                == "prefer_available_evidence"
            ):
                bullet_allocation_index = 1
            else:
                bullet_allocation_index = 0

            bullet_allocation_label = _b214_settings_widget(st, current_application_id, "radio",
                "Bullet allocation",
                bullet_allocation_options,
                index=bullet_allocation_index,
                horizontal=True,
                key=f"bullet_allocation_mode_{current_application_id}",
                disabled=project_controls_disabled,
                help=(
                    "Adaptive starts compact and expands only when evidence gates "
                    "justify another bullet. Prefer available evidence includes "
                    "truthful Base and Library bullets up to the Bullet limit per project. "
                    "Fit from all eligible evidence sends every available truthful "
                    "eligible Base or Library bullet from each selected project into fitting, where "
                    "lower-value content is removed only if needed for one page."
                ),
            )
            if (
                bullet_allocation_label
                == "Fit from all eligible evidence"
            ):
                bullet_allocation_mode = (
                    "all_canonical_before_fitting"
                )
            elif (
                bullet_allocation_label
                == "Prefer available evidence"
            ):
                bullet_allocation_mode = (
                    "prefer_available_evidence"
                )
            else:
                bullet_allocation_mode = "adaptive"

            max_bullets = _b214_settings_widget(st, current_application_id, "slider",
                "Bullet limit per project",
                min_value=1,
                max_value=4,
                value=int(generation_control_defaults.get("max_bullets", 3)),
                key=f"max_bullets_{current_application_id}",
                disabled=(
                    project_controls_disabled
                    or bullet_allocation_mode
                    == "all_canonical_before_fitting"
                ),
                help=(
                    "Adaptive and Prefer available evidence use this as a "
                    "pre-fit per-project ceiling. Fit from all eligible evidence "
                    "ignores this ceiling and lets the one-page fitter determine "
                    "the final retained bullet count."
                ),
            )
            if (
                bullet_allocation_mode
                == "all_canonical_before_fitting"
            ):
                st.caption(
                    "Bullet limit is disabled in this mode. All available "
                    "truthful eligible Base/Library bullets enter fitting; the fitter then "
                    "compacts or removes lower-value evidence only when needed."
                )
            if phase9f_f_active and phase9f_f_generation_settings_locked:
                st.caption(
                    "Generation settings are frozen from the first paid "
                    "Projects/Skills request for safe reuse or recovery: "
                    f"{phase9f_f_generation_snapshot.get('settings_fingerprint', '')[:12]}."
                )

            _b214_persist(st, current_application_id)
            generation_plan = build_generation_action_plan(
                lock_projects=lock_projects,
                lock_skills=lock_skills,
                approved_generation=phase7_control.get(
                    "approved_generation"
                ),
            )
            if phase9f_d_execution_waiting:
                generation_plan = {
                    "mode": "phase9f_d_execution_not_started",
                    "button_label": (
                        f"Begin {phase9f_d_intensity_label or 'confirmed'} "
                        "tailoring"
                    ),
                    "requires_project_ai": False,
                    "requires_skills_ai": False,
                    "creates_draft": False,
                    "note": (
                        "The exact starting source is bound. Tailoring "
                        "execution has not started; Phase 9F-E/F will route "
                        "the confirmed intensity through the existing "
                        "application workflow."
                    ),
                }
            elif phase9f_f_active:
                generation_plan = {
                    "mode": (
                        "phase9f_f_normal_projects_skills"
                        if phase9f_f_normal_lifecycle
                        else "phase9f_f_projects_skills"
                    ),
                    "button_label": "Generate Projects + Skills",
                    "requires_project_ai": bool(
                        phase9f_f_section_scope.get("projects_addressable")
                    ),
                    "requires_skills_ai": bool(
                        phase9f_f_section_scope.get("skills_addressable")
                    ),
                    "creates_draft": phase9f_f_normal_lifecycle,
                    "note": (
                        "The immutable Phase 9F context supplies the exact "
                        "source, JD, and frozen evidence. This action creates "
                        "a normal Application Session generation; Build and Fit "
                        "remains a separate next step."
                        if phase9f_f_normal_lifecycle
                        else "The durable Phase 9F scope controls this normal "
                        "Projects & Skills stage. Paid model work occurs only "
                        "after the explicit action below; Build and Fit remains "
                        "a separate next step."
                    ),
                }
            elif phase9e_projects_locked and phase9e_skills_locked:
                generation_plan = {
                    "mode": "load_phase9e_starting_snapshot",
                    "button_label": "Load Phase 9E Starting Projects + Skills",
                    "requires_project_ai": False,
                    "requires_skills_ai": False,
                    "creates_draft": True,
                    "note": (
                        "The deterministic decision is Reuse Unchanged. Load "
                        "Projects and Skills from the immutable starting "
                        "snapshot with zero model calls."
                    ),
                }
            st.caption(generation_plan["note"])

            phase9f_f_uncertain_retry = bool(
                phase9f_f_active
                and str(
                    phase9f_f_execution.get("recovery_state") or ""
                ) == "model_attempt_uncertain"
            )
            phase9f_f_paid_acknowledgement = False
            score_optimizer_controls_available = bool(
                phase9e_ready
                and not workspace_edit_required
                and not phase9f_f_blocked
            )
            if score_optimizer_controls_available:
                score_optimizer_enabled_key = (
                    f"jd_score_optimizer_enabled_{current_application_id}"
                )
                score_optimizer_mode_key = (
                    f"jd_score_optimizer_mode_{current_application_id}"
                )

                with st.expander(
                    "Optional: Optimize generated project bullets for JD score",
                    expanded=False,
                ):
                    st.caption(
                        "Configure this before Generate Projects + Skills. When enabled, "
                        "the normal Projects/Skills Draft is generated first, then the "
                        "new Draft automatically enters the separate JD score-optimization "
                        "pass before Build/Fit."
                    )
                    st.caption(
                        "Only alternatives with a strictly positive fresh deterministic "
                        "JD score gain, no important regression, a passing preview guard, "
                        "and passing claim lineage are eligible."
                    )
                    st.warning(
                        "This option may make additional Optimization-model calls after "
                        "Projects/Skills generation completes."
                    )
                    st.checkbox(
                        "Generate JD score-optimized bullet alternatives",
                        value=False,
                        key=score_optimizer_enabled_key,
                    )
                    st.radio(
                        "Replacement mode",
                        options=[
                            "Review before replacing",
                            "Auto-replace safe higher-scoring bullets",
                            "Suggest only — never replace",
                        ],
                        index=0,
                        key=score_optimizer_mode_key,
                        disabled=not bool(
                            st.session_state.get(
                                score_optimizer_enabled_key,
                                False,
                            )
                        ),
                    )
                    score_optimizer_model_source_key = (
                        f"jd_score_optimizer_model_source_{current_application_id}"
                    )
                    score_optimizer_model_sources = [
                        "__current_analysis__",
                        "__current_rephrase__",
                    ]
                    score_optimizer_catalogue = get_model_options()
                    score_optimizer_catalogue_ids = list(
                        dict.fromkeys(score_optimizer_catalogue.values())
                    )
                    for candidate_model_id in score_optimizer_catalogue_ids:
                        if candidate_model_id not in {
                            get_active_model("analysis"),
                            get_active_model("rephrase"),
                        }:
                            score_optimizer_model_sources.append(
                                candidate_model_id
                            )

                    def _score_optimizer_model_label(
                        source: str,
                    ) -> str:
                        if source == "__current_analysis__":
                            return (
                                "Use current Analysis model — "
                                f"{get_active_model('analysis')}"
                            )
                        if source == "__current_rephrase__":
                            return (
                                "Use current Rephrase model — "
                                f"{get_active_model('rephrase')}"
                            )
                        for label, model_id in score_optimizer_catalogue.items():
                            if model_id == source:
                                return label
                        return source

                    score_optimizer_model_source = st.selectbox(
                        "Optimization model",
                        options=score_optimizer_model_sources,
                        index=0,
                        key=score_optimizer_model_source_key,
                        format_func=_score_optimizer_model_label,
                        disabled=not bool(
                            st.session_state.get(
                                score_optimizer_enabled_key,
                                False,
                            )
                        ),
                        help=(
                            "Defaults to the current Analysis model because JD score "
                            "optimization is a reasoning/alignment task. You can switch "
                            "to the Rephrase model or another configured model."
                        ),
                    )

                    if score_optimizer_model_source == "__current_analysis__":
                        resolved_score_optimizer_model = get_active_model(
                            "analysis"
                        )
                    elif score_optimizer_model_source == "__current_rephrase__":
                        resolved_score_optimizer_model = get_active_model(
                            "rephrase"
                        )
                    else:
                        resolved_score_optimizer_model = str(
                            score_optimizer_model_source
                        )

                    st.caption(
                        "Resolved optimization model: "
                        f"`{resolved_score_optimizer_model}`"
                    )
                if phase9f_f_active:
                    st.warning(
                        "Projects & Skills may make paid model calls only for the "
                        "enabled frozen sections. No fitting or approval occurs "
                        "from this action."
                    )
                    if phase9f_f_uncertain_retry:
                        st.error(
                            "A prior paid model response was not proven durable. "
                            "Acknowledge the retry before another paid request."
                        )
                        phase9f_f_paid_acknowledgement = st.checkbox(
                            "I understand this may repeat an uncertain paid model request.",
                            value=False,
                            key=(
                                "phase9f_f_uncertain_retry_acknowledgement_"
                                f"{current_application_id}"
                            ),
                        )
                    else:
                        phase9f_f_paid_acknowledgement = st.checkbox(
                            "I understand this starts paid Projects/Skills generation for the enabled sections.",
                            value=False,
                            key=(
                                "phase9f_f_paid_generation_acknowledgement_"
                                f"{current_application_id}"
                            ),
                        )

            low_confidence_project_selection_ready = True
            if (
                phase9e_ready
                and not project_controls_disabled
                and not lock_projects
                and not phase9f_f_active
            ):
                try:
                    preview_candidates = (
                        auto_preview_candidates
                        if auto_preview_candidates is not None
                        else build_project_candidate_pool(
                            resume_profile=report.get("resume_profile", {}),
                            evidence_items=get_evidence_items(limit=100),
                        )
                    )
                    project_selection_preview = (
                        auto_full_preview
                        if auto_full_preview is not None and max_projects == 5
                        else build_project_selection_preview(
                            project_candidates=preview_candidates,
                            stable_analysis=report.get("stable_analysis", {}),
                            selected_count=max_projects,
                        )
                    )
                    st.session_state[
                        f"low_confidence_project_selection_preview_{current_application_id}"
                    ] = deepcopy(project_selection_preview)
                    preview_low = project_selection_preview.get(
                        "low_confidence_selection", {}
                    ) or {}
                    if preview_low.get("active"):
                        fallback_slots = int(
                            preview_low.get("fallback_slot_count", 0) or 0
                        )
                        candidates = [
                            dict(item)
                            for item in preview_low.get(
                                "eligible_low_confidence_candidates", []
                            ) or []
                            if isinstance(item, dict)
                            and str(item.get("project_id") or "").strip()
                        ]
                        eligible_ids = {
                            str(item.get("project_id") or "").strip()
                            for item in candidates
                        }
                        system_default_ids = [
                            str(value).strip()
                            for value in preview_low.get(
                                "default_low_confidence_project_ids", []
                            ) or []
                            if str(value).strip()
                        ]
                        persisted = get_low_confidence_project_selection_override(
                            current_application_id
                        )
                        persisted_ids = [
                            str(value).strip()
                            for value in persisted.get("project_ids", []) or []
                            if str(value).strip()
                        ]
                        persisted_valid = bool(
                            len(persisted_ids) == fallback_slots
                            and len(set(persisted_ids)) == fallback_slots
                            and set(persisted_ids).issubset(eligible_ids)
                        )
                        effective_saved_ids = (
                            persisted_ids if persisted_valid else system_default_ids
                        )
                        state_token = stable_content_fingerprint(
                            {
                                "preview_fingerprint": project_selection_preview.get(
                                    "preview_fingerprint", ""
                                ),
                                "persisted_ids": persisted_ids,
                                "persisted_updated_at": persisted.get("updated_at", ""),
                            }
                        )[:10]

                        with st.expander(
                            "Project selection before generation — "
                            f"{fallback_slots} low-confidence slot"
                            + ("" if fallback_slots == 1 else "s"),
                            expanded=True,
                        ):
                            strong_projects = [
                                item
                                for item in project_selection_preview.get(
                                    "system_selected_projects", []
                                ) or []
                                if isinstance(item, dict)
                                and item.get("has_proven_jd_coverage")
                            ]
                            if strong_projects:
                                st.markdown("**Proven JD-evidence selections**")
                                for item in strong_projects:
                                    st.caption(
                                        "✓ "
                                        + str(
                                            item.get("display_title")
                                            or item.get("title")
                                            or "Untitled Project"
                                        )
                                        + " · "
                                        + str(
                                            item.get("best_match_label", "none")
                                            or "none"
                                        ).title()
                                    )

                            st.markdown("**Choose the remaining fallback projects**")
                            st.caption(
                                "These candidates have no proven canonical JD coverage. "
                                "Fallback suitability describes evidence quality and "
                                "project scope only; it does not change JD relevance. "
                                "Saving this choice makes zero model calls."
                            )

                            selected_ids: list[str] = []
                            for candidate in candidates:
                                project_id = str(candidate.get("project_id") or "").strip()
                                display_name = str(
                                    candidate.get("display_title")
                                    or candidate.get("title")
                                    or "Untitled Project"
                                )
                                suitability = str(
                                    candidate.get("fallback_suitability", "low") or "low"
                                ).title()
                                checked = st.checkbox(
                                    f"{display_name} — fallback suitability: {suitability}",
                                    value=project_id in effective_saved_ids,
                                    key=(
                                        "pre_generation_low_confidence_project_choice_"
                                        f"{current_application_id}_{state_token}_{project_id}"
                                    ),
                                )
                                if checked:
                                    selected_ids.append(project_id)
                                caption = ["JD coverage: None"]
                                if project_id in system_default_ids:
                                    caption.append("System fallback recommendation")
                                reasons = [
                                    str(value)
                                    for value in candidate.get("fallback_reasons", []) or []
                                    if str(value).strip()
                                ]
                                if reasons:
                                    caption.append("Evidence: " + "; ".join(reasons))
                                st.caption(" · ".join(caption))

                            valid = bool(
                                len(selected_ids) == fallback_slots
                                and len(set(selected_ids)) == fallback_slots
                            )
                            dirty = set(selected_ids) != set(effective_saved_ids)
                            low_confidence_project_selection_ready = valid and not dirty

                            st.caption(
                                f"Selected: {len(selected_ids)} / {fallback_slots}"
                            )
                            if not valid:
                                st.warning(
                                    f"Choose exactly {fallback_slots} project(s)."
                                )
                            elif dirty:
                                st.info(
                                    "Save this project selection before generating."
                                )

                            save_col, reset_col = st.columns(2)
                            with save_col:
                                if st.button(
                                    "Save project selection",
                                    type="primary",
                                    width="stretch",
                                    key=(
                                        "save_pre_generation_project_selection_"
                                        f"{current_application_id}_{state_token}"
                                    ),
                                    disabled=(not valid or not dirty),
                                ):
                                    if set(selected_ids) == set(system_default_ids):
                                        clear_low_confidence_project_selection_override(
                                            current_application_id
                                        )
                                    else:
                                        set_low_confidence_project_selection_override(
                                            application_id=current_application_id,
                                            project_ids=selected_ids,
                                        )
                                    record_zero_cost_action_event(
                                        application_id=current_application_id,
                                        action="project_selection_override",
                                        note=(
                                            "Saved the pre-generation application-local "
                                            "project selection; no model call was made."
                                        ),
                                    )
                                    st.session_state[
                                        f"phase7_flash_{current_application_id}"
                                    ] = (
                                        "Saved the project selection. Generate will use "
                                        "this fallback set after deterministic revalidation. "
                                        "No model call was made."
                                    )
                                    st.rerun()
                            with reset_col:
                                if st.button(
                                    "Use recommended fallback",
                                    width="stretch",
                                    key=(
                                        "reset_pre_generation_project_selection_"
                                        f"{current_application_id}_{state_token}"
                                    ),
                                    disabled=not persisted_ids,
                                ):
                                    clear_low_confidence_project_selection_override(
                                        current_application_id
                                    )
                                    record_zero_cost_action_event(
                                        application_id=current_application_id,
                                        action="project_selection_override",
                                        note=(
                                            "Restored the deterministic pre-generation "
                                            "fallback recommendation; no model call was made."
                                        ),
                                    )
                                    st.session_state[
                                        f"phase7_flash_{current_application_id}"
                                    ] = (
                                        "Restored the deterministic project fallback. "
                                        "No model call was made."
                                    )
                                    st.rerun()
                except Exception as exc:
                    st.warning(
                        "Pre-generation project selection preview is unavailable: "
                        f"{exc}. Generate will use the saved/default deterministic selection."
                    )
                    low_confidence_project_selection_ready = True

            # V2.7: preview only, anchored to frozen sources for confirmed
            # Phase 9F-F execution. Fallback non-F sessions are explicitly
            # labelled as provisional, not authoritative saved decisions.
            if phase9e_ready and not lock_projects and not project_controls_disabled:
                from tailoring.phase9f_pre_generation_combined_ui_v2_7 import (
                    render_combined_evidence_preview,
                )
                if phase9f_f_active:
                    from tailoring.phase9f_project_bullet_sources_v2_3 import (
                        _bound_candidate_sources,
                    )
                    def load_v27_sources():
                        return _bound_candidate_sources(phase9f_f_execution, phase9e_context.get("decision"))
                else:
                    v27_candidates = preview_candidates if 'preview_candidates' in locals() else None
                    def load_v27_sources():
                        return v27_candidates, "Provisional current-session evidence (not a frozen Phase 9F receipt)"
                timed_ui_call(
                    "session_mixed_evidence_preview", render_combined_evidence_preview,
                    st, application_id=int(current_application_id), load_sources=load_v27_sources,
                    stable_analysis=report.get("stable_analysis", {}), selected_count=max_projects,
                    allocation_mode=bullet_allocation_mode, max_bullets_per_project=max_bullets,
                )

            if st.button(
                generation_plan["button_label"],
                type="primary",
                width="stretch",
                key=f"generate_projects_skills_{current_application_id}",
                disabled=(
                    not phase9e_ready
                    or workspace_edit_required
                    or update_scope_dirty
                    or phase9f_f_blocked
                    or not low_confidence_project_selection_ready
                    or (
                        phase9f_f_active
                        and not phase9f_f_paid_acknowledgement
                    )
                ),
            ):
                try:
                    if phase9f_f_active:
                        if phase9f_f_normal_lifecycle:
                            with st.spinner(
                                "Generating Projects and Skills from the frozen application context..."
                            ):
                                normal_generation = run_phase9f_normal_generation(
                                    application_id=int(current_application_id),
                                    acknowledge_uncertain_model_retry=(
                                        phase9f_f_paid_acknowledgement
                                    ),
                                    generation_settings={
                                        "max_projects": max_projects,
                                        "max_bullets": max_bullets,
                                        "bullet_allocation_mode": bullet_allocation_mode,
                                    },
                                    generation_model=get_active_model("analysis"),
                                )
                            generation = normal_generation["generation"]
                            st.session_state[tailored_projects_key] = deepcopy(
                                normal_generation.get("projects") or {}
                            )
                            st.session_state[tailored_skills_key] = deepcopy(
                                normal_generation.get("skills") or {}
                            )
                            st.session_state[tailored_fit_key] = deepcopy(
                                generation.get("fit_estimate") or {}
                            )
                            st.session_state.pop(tailored_docx_key, None)
                            st.session_state.pop(tailored_fit_result_key, None)
                            st.session_state[tailored_generation_id_key] = str(
                                generation.get("generation_id") or ""
                            )
                            st.session_state[f"phase7_flash_{current_application_id}"] = (
                                "Created or restored the exact normal Application "
                                "Session generation. Generation controls remain "
                                "available for a new settings/model combination."
                            )
                            # jd_score_optimizer_arm_after_generate_v2_2s
                            _arm_jd_score_optimizer_for_generation(
                                application_id=int(
                                    current_application_id
                                ),
                                generation_id=st.session_state.get(
                                    tailored_generation_id_key
                                ),
                            )
                            st.rerun()
                        phase9f_sections = run_phase9f_tailoring_projects_skills(
                            application_id=int(current_application_id),
                            acknowledge_uncertain_model_retry=(
                                phase9f_f_paid_acknowledgement
                                if phase9f_f_uncertain_retry
                                else False
                            ),
                            generation_settings={
                                "max_projects": max_projects,
                                "max_bullets": max_bullets,
                                "bullet_allocation_mode": bullet_allocation_mode,
                            },
                            generation_model=get_active_model("analysis"),
                        )
                        phase9f_updated = phase9f_sections.get("execution") or {}
                        if phase9f_updated.get("status") == "blocked":
                            st.warning(
                                "The frozen scope has no semantic content change. "
                                "No fit or draft was created."
                            )
                            st.stop()
                        projects_stage = (
                            phase9f_updated.get("stage_outputs") or {}
                        ).get("projects") or {}
                        skills_stage = (
                            phase9f_updated.get("stage_outputs") or {}
                        ).get("skills") or {}
                        st.session_state[tailored_projects_key] = deepcopy(
                            phase9f_sections.get("projects")
                            or projects_stage.get("result")
                            or {}
                        )
                        st.session_state[tailored_skills_key] = deepcopy(
                            phase9f_sections.get("skills")
                            or skills_stage.get("result")
                            or {}
                        )
                        st.session_state[tailored_fit_key] = estimate_project_section_length(
                            st.session_state[tailored_projects_key],
                            max_projects=max(1, len(
                                st.session_state[tailored_projects_key].get(
                                    "recommended_projects", []
                                ) or []
                            )),
                            max_total_bullets=max(1, sum(
                                len(project.get("draft_bullets", []) or [])
                                for project in (
                                    st.session_state[tailored_projects_key].get(
                                        "recommended_projects", []
                                    ) or []
                                )
                            )),
                        )
                        st.session_state.pop(tailored_docx_key, None)
                        st.session_state.pop(tailored_fit_result_key, None)
                        st.session_state[tailored_generation_id_key] = str(
                            phase9f_updated.get("execution_id") or ""
                        )
                        st.session_state[f"phase7_flash_{current_application_id}"] = (
                            "Projects and Skills are ready in the durable Phase 9F "
                            "execution. Continue to Build and Fit."
                        )
                        # jd_score_optimizer_arm_after_generate_v2_2s
                        _arm_jd_score_optimizer_for_generation(
                            application_id=int(
                                current_application_id
                            ),
                            generation_id=st.session_state.get(
                                tailored_generation_id_key
                            ),
                        )
                        st.rerun()
                    evidence_items = get_evidence_items(limit=100)
                    low_confidence_override_state = (
                        get_low_confidence_project_selection_override(
                            current_application_id
                        )
                    )
                    low_confidence_project_override_ids = [
                        str(value).strip()
                        for value in (
                            low_confidence_override_state.get(
                                "project_ids",
                                [],
                            )
                            or []
                        )
                        if str(value).strip()
                    ]
                    generation_settings = {
                        "bullet_source_policy_version": COMBINED_BULLET_POLICY_VERSION,
                        "max_projects": max_projects,
                        "max_bullets": max_bullets,
                        "bullet_allocation_mode": bullet_allocation_mode,
                        "low_confidence_project_override_ids": list(
                            low_confidence_project_override_ids
                        ),
                        "phase9e_binding": deepcopy(phase9e_binding),
                        "phase9e_base_content_fingerprint": (
                            phase9e_base_content_fingerprint
                        ),
                    }
                    phase7_control = get_application_generation_control(
                        current_application_id
                    )
                    if phase9e_enforced:
                        phase7_control = constrain_generation_control_to_phase9e(
                            phase7_control,
                            phase9e_binding,
                        )
                    approved_generation = phase7_control.get(
                        "approved_generation"
                    )
                    lock_projects = bool(
                        phase7_control.get("lock_projects")
                    )
                    lock_skills = bool(
                        phase7_control.get("lock_skills")
                    )
                    generation_plan = build_generation_action_plan(
                        lock_projects=lock_projects,
                        lock_skills=lock_skills,
                        approved_generation=approved_generation,
                    )
                    if phase9e_projects_locked and phase9e_skills_locked:
                        generation_plan = {
                            "mode": "load_phase9e_starting_snapshot",
                            "button_label": (
                                "Load Phase 9E Starting Projects + Skills"
                            ),
                            "requires_project_ai": False,
                            "requires_skills_ai": False,
                            "creates_draft": True,
                            "note": "Reuse the immutable Phase 9E snapshot.",
                        }

                    if generation_plan["mode"] == "load_phase9e_starting_snapshot":
                        starting_sections = deepcopy(
                            phase9e_context["starting_sections"]
                        )
                        project_result = starting_sections["projects"]
                        skills_result = starting_sections["skills"]
                        fit_estimate = estimate_project_section_length(
                            project_result,
                            max_projects=max_projects,
                            max_total_bullets=(
                                max(
                                    max_projects * max_bullets,
                                    sum(
                                        len(
                                            project.get(
                                                "draft_bullets",
                                                [],
                                            )
                                            or []
                                        )
                                        for project in (
                                            project_result.get(
                                                "recommended_projects",
                                                [],
                                            )
                                            or []
                                        )
                                    ),
                                )
                                if bullet_allocation_mode
                                == "all_canonical_before_fitting"
                                else max_projects * max_bullets
                            ),
                        )
                        input_fingerprint = build_tailoring_input_fingerprint(
                            report=report,
                            evidence_items=[],
                            generation_settings=generation_settings,
                            generation_kind="phase9e_reuse_snapshot",
                            model_id="deterministic-local-reuse",
                            phase9e_binding=phase9e_binding,
                        )
                        st.session_state[tailored_projects_key] = project_result
                        st.session_state[tailored_fit_key] = fit_estimate
                        st.session_state[tailored_skills_key] = skills_result
                        st.session_state.pop(tailored_docx_key, None)
                        st.session_state.pop(tailored_fit_result_key, None)
                        generation_id = uuid.uuid4().hex
                        st.session_state[
                            tailored_generation_id_key
                        ] = generation_id
                        _persist_current_tailoring_state(
                            application_id=current_application_id,
                            generation_id=generation_id,
                            generation_settings=generation_settings,
                            input_fingerprint=input_fingerprint,
                            generation_kind="phase9e_reuse_snapshot",
                        )
                        record_zero_cost_action_event(
                            application_id=current_application_id,
                            action="generate_projects",
                            note=(
                                "Immutable Phase 9E starting Projects loaded; "
                                "no project model call."
                            ),
                        )
                        record_zero_cost_action_event(
                            application_id=current_application_id,
                            action="generate_skills",
                            note=(
                                "Immutable Phase 9E starting Skills loaded; "
                                "no skills model call."
                            ),
                        )
                        st.session_state[
                            f"phase7_flash_{current_application_id}"
                        ] = (
                            "Loaded immutable Phase 9E Projects and Skills. "
                            "No model call was made."
                        )
                        # jd_score_optimizer_arm_after_generate_v2_2s
                        _arm_jd_score_optimizer_for_generation(
                            application_id=int(
                                current_application_id
                            ),
                            generation_id=st.session_state.get(
                                tailored_generation_id_key
                            ),
                        )
                        st.rerun()

                    if generation_plan["mode"] == "load_approved":
                        if not isinstance(approved_generation, dict):
                            raise ValueError(
                                "Approve a generation before locking both "
                                "Projects and Skills."
                            )
                        restore_generation_to_session(
                            current_application_id,
                            approved_generation,
                        )
                        record_zero_cost_action_event(
                            application_id=current_application_id,
                            action="generate_projects",
                            note=(
                                "Approved final Projects were loaded; "
                                "no project model call."
                            ),
                        )
                        record_zero_cost_action_event(
                            application_id=current_application_id,
                            action="generate_skills",
                            note=(
                                "Approved final Skills were loaded; "
                                "no skills model call."
                            ),
                        )
                        st.session_state[
                            f"phase7_flash_{current_application_id}"
                        ] = (
                            "Loaded the approved final Projects and Skills. "
                            "No duplicate Draft and no AI call were created."
                        )
                        st.rerun()

                    input_fingerprint = build_tailoring_input_fingerprint(
                        report=report,
                        evidence_items=evidence_items,
                        generation_settings=generation_settings,
                        generation_kind="projects_skills",
                        model_id=get_active_model("analysis"),
                        approved_generation=approved_generation,
                        lock_projects=lock_projects,
                        lock_skills=lock_skills,
                        phase9e_binding=phase9e_binding,
                    )
                    cached = find_cached_tailoring_generation(
                        application_id=current_application_id,
                        input_fingerprint=input_fingerprint,
                        generation_kind="projects_skills",
                    )
                    if isinstance(cached, dict):
                        restore_generation_to_session(
                            current_application_id,
                            cached,
                        )
                        record_zero_cost_action_event(
                            application_id=current_application_id,
                            action="generate_projects",
                            note=(
                                "Exact Projects/Skills generation cache hit; "
                                "no project model call."
                            ),
                        )
                        record_zero_cost_action_event(
                            application_id=current_application_id,
                            action="generate_skills",
                            note=(
                                "Exact Projects/Skills generation cache hit; "
                                "no skills model call."
                            ),
                        )
                        st.session_state[
                            f"phase7_flash_{current_application_id}"
                        ] = (
                            "Reused an exact persistent generation cache hit; "
                            "no Projects or Skills model call was made."
                        )
                        # A cache hit is still the successful result of the
                        # user's explicit Generate Projects + Skills action.
                        # Preserve the same one-shot optimizer behavior as a
                        # newly generated Draft, bound to the exact restored ID.
                        _arm_jd_score_optimizer_for_generation(
                            application_id=int(
                                current_application_id
                            ),
                            generation_id=st.session_state.get(
                                tailored_generation_id_key
                            ),
                        )
                        st.rerun()

                    st.session_state[
                        f"debug_project_tailor_inputs_{current_application_id}"
                    ] = {
                        "resume_projects": report.get(
                            "resume_profile",
                            {},
                        ).get("projects", []),
                        "evidence_items": evidence_items,
                    }
                    debug_candidate_pool = build_project_candidate_pool(
                        resume_profile=report.get("resume_profile", {}),
                        evidence_items=evidence_items,
                    )
                    st.session_state[
                        f"project_candidate_pool_{current_application_id}"
                    ] = debug_candidate_pool

                    effective_approved = (
                        get_effective_generation_sections(
                            approved_generation
                        )
                    )
                    reset_call_ledger()

                    with st.spinner(
                        "Generating unlocked sections and reusing "
                        "approved final locked sections..."
                    ):
                        if generation_plan["requires_project_ai"]:
                            project_result = tailor_projects_section(
                                resume_profile=report.get(
                                    "resume_profile",
                                    {},
                                ),
                                jd_profile=report.get("jd_profile", {}),
                                evidence_items=evidence_items,
                                max_projects=max_projects,
                                max_bullets_per_project=max_bullets,
                                bullet_allocation_mode=bullet_allocation_mode,
                                keyword_match=report.get(
                                    "keyword_match",
                                    {},
                                ),
                                raw_jd_text=report.get("raw_jd_text", ""),
                                stable_analysis=report.get(
                                    "stable_analysis",
                                    {},
                                ),
                                low_confidence_project_override_ids=(
                                    low_confidence_project_override_ids
                                ),
                            )
                            append_api_usage(
                                application_id=current_application_id,
                                action="generate_projects",
                                report=persisted_application_report,
                            )
                        else:
                            project_result = deepcopy(
                                effective_approved.get("projects")
                            )
                            record_zero_cost_action_event(
                                application_id=current_application_id,
                                action="generate_projects",
                                note=(
                                    "Approved final Projects were reused; "
                                    "no project model call."
                                ),
                            )

                        fit_estimate = estimate_project_section_length(
                            project_result,
                            max_projects=max_projects,
                            max_total_bullets=(
                                max(
                                    max_projects * max_bullets,
                                    sum(
                                        len(
                                            project.get(
                                                "draft_bullets",
                                                [],
                                            )
                                            or []
                                        )
                                        for project in (
                                            project_result.get(
                                                "recommended_projects",
                                                [],
                                            )
                                            or []
                                        )
                                    ),
                                )
                                if bullet_allocation_mode
                                == "all_canonical_before_fitting"
                                else max_projects * max_bullets
                            ),
                        )

                        reset_call_ledger()
                        if generation_plan["requires_skills_ai"]:
                            skills_result = tailor_skills_section(
                                resume_profile=report.get(
                                    "resume_profile",
                                    {},
                                ),
                                jd_profile=report.get("jd_profile", {}),
                                evidence_items=evidence_items,
                                stable_analysis=report.get(
                                    "stable_analysis",
                                    {},
                                ),
                                selected_projects_result=project_result,
                            )
                            append_api_usage(
                                application_id=current_application_id,
                                action="generate_skills",
                                report=persisted_application_report,
                            )
                        else:
                            skills_result = deepcopy(
                                effective_approved.get("skills")
                            )
                            record_zero_cost_action_event(
                                application_id=current_application_id,
                                action="generate_skills",
                                note=(
                                    "Approved final Skills were reused; "
                                    "no skills model call."
                                ),
                            )

                        # Fresh and approved-reuse generation paths share the
                        # same category/technology identity normalization.
                        from tailoring.technology_display import skills_payload

                        skills_result = skills_payload(skills_result)

                    st.session_state["latest_report"] = (
                        persisted_application_report
                    )
                    update_application_report(
                        application_id=current_application_id,
                        resume_filename=st.session_state.get(
                            "resume_filename",
                            "",
                        ),
                        report=persisted_application_report,
                    )
                    st.session_state[tailored_projects_key] = project_result
                    st.session_state[tailored_fit_key] = fit_estimate
                    st.session_state[tailored_skills_key] = skills_result
                    st.session_state.pop(tailored_docx_key, None)
                    st.session_state.pop(
                        tailored_fit_result_key,
                        None,
                    )

                    generation_id = uuid.uuid4().hex
                    st.session_state[
                        tailored_generation_id_key
                    ] = generation_id
                    _persist_current_tailoring_state(
                        application_id=current_application_id,
                        generation_id=generation_id,
                        generation_settings=generation_settings,
                        input_fingerprint=input_fingerprint,
                        generation_kind="projects_skills",
                    )
                    st.session_state[
                        f"phase7_flash_{current_application_id}"
                    ] = (
                        "Created a new Draft for the unlocked generated "
                        "section(s). Locked sections came from the approved "
                        "final fitted output."
                    )
                    # jd_score_optimizer_arm_after_generate_v2_2s
                    _arm_jd_score_optimizer_for_generation(
                        application_id=int(
                            current_application_id
                        ),
                        generation_id=st.session_state.get(
                            tailored_generation_id_key
                        ),
                    )
                    st.rerun()

                except ValueError as exc:
                    st.warning(str(exc))
                except RuntimeError as exc:
                    st.error(f"LLM/API error: {exc}")
                except Exception as exc:
                    st.error(
                        "Unexpected error while tailoring Projects and Skills: "
                        f"{exc}"
                    )

            render_ai_action_subtotal(
                application_id=current_application_id,
                actions=["generate_projects", "generate_skills"],
                label="Projects + Skills subtotal",
            )

            with st.expander(
                "Advanced: Generate sections separately",
                expanded=False,
            ):
                if phase9f_f_active:
                    st.caption(
                        "The Phase 9F frozen scope uses the combined normal "
                        "Projects & Skills action above so durable retry and "
                        "evidence rules cannot be bypassed."
                    )
                col_project, col_skills = st.columns(2)

                with col_project:
                    if st.button(
                        "Generate Tailored Projects Section",
                        type="primary",
                        width="stretch",
                        key=f"generate_projects_{current_application_id}",
                        disabled=(
                            lock_projects
                            or phase9e_projects_locked
                            or not phase9e_ready
                            or workspace_edit_required
                            or update_scope_dirty
                            or phase9f_f_active
                            or not low_confidence_project_selection_ready
                        ),
                    ):
                        try:
                            reset_call_ledger()
                            evidence_items = get_evidence_items(limit=100)
                            low_confidence_override_state = (
                                get_low_confidence_project_selection_override(
                                    current_application_id
                                )
                            )
                            low_confidence_project_override_ids = [
                                str(value).strip()
                                for value in (
                                    low_confidence_override_state.get(
                                        "project_ids",
                                        [],
                                    )
                                    or []
                                )
                                if str(value).strip()
                            ]

                            st.session_state[f"debug_project_tailor_inputs_{current_application_id}"] = {
                                "resume_projects": report.get("resume_profile", {}).get("projects", []),
                                "evidence_items": evidence_items,
                            }

                            debug_candidate_pool = build_project_candidate_pool(
                            resume_profile=report.get("resume_profile", {}),
                            evidence_items=evidence_items,
                            )

                            st.session_state[f"project_candidate_pool_{current_application_id}"] = debug_candidate_pool

                            with st.spinner("Generating tailored projects..."):
                                project_result = tailor_projects_section(
                                    resume_profile=report.get("resume_profile", {}),
                                    jd_profile=report.get("jd_profile", {}),
                                    evidence_items=evidence_items,
                                    max_projects=max_projects,
                                    max_bullets_per_project=max_bullets,
                                    bullet_allocation_mode=bullet_allocation_mode,
                                    keyword_match=report.get("keyword_match", {}),
                                    raw_jd_text=report.get("raw_jd_text","",),
                                    stable_analysis=report.get("stable_analysis", {}),
                                    low_confidence_project_override_ids=(
                                        low_confidence_project_override_ids
                                    ),
                                )

                                fit_estimate = estimate_project_section_length(
                                    project_result,
                                    max_projects=max_projects,
                                    max_total_bullets=(
                                max(
                                    max_projects * max_bullets,
                                    sum(
                                        len(
                                            project.get(
                                                "draft_bullets",
                                                [],
                                            )
                                            or []
                                        )
                                        for project in (
                                            project_result.get(
                                                "recommended_projects",
                                                [],
                                            )
                                            or []
                                        )
                                    ),
                                )
                                if bullet_allocation_mode
                                == "all_canonical_before_fitting"
                                else max_projects * max_bullets
                            ),
                                )

                            append_api_usage(
                                application_id=current_application_id,
                                action="generate_projects",
                                report=persisted_application_report,
                            )
                            st.session_state["latest_report"] = (
                                persisted_application_report
                            )
                            update_application_report(
                                application_id=current_application_id,
                                resume_filename=st.session_state.get(
                                    "resume_filename",
                                    "",
                                ),
                                report=persisted_application_report,
                            )
                            st.session_state[tailored_projects_key] = project_result
                            st.session_state[tailored_fit_key] = fit_estimate
                            st.session_state.pop(tailored_docx_key, None)
                            st.session_state.pop(tailored_fit_result_key, None)
                            generation_id = uuid.uuid4().hex
                            st.session_state[
                                tailored_generation_id_key
                            ] = generation_id
                            _persist_current_tailoring_state(
                                application_id=current_application_id,
                                generation_id=generation_id,
                                generation_settings={
                                    "max_projects": max_projects,
                                    "max_bullets": max_bullets,
                                    "bullet_allocation_mode": bullet_allocation_mode,
                                    "phase9e_binding": deepcopy(
                                        phase9e_binding
                                    ),
                                    "phase9e_base_content_fingerprint": (
                                        phase9e_base_content_fingerprint
                                    ),
                                },
                                input_fingerprint=build_tailoring_input_fingerprint(
                                    report=report,
                                    evidence_items=evidence_items,
                                    generation_settings={
                                        "max_projects": max_projects,
                                        "max_bullets": max_bullets,
                                        "bullet_allocation_mode": bullet_allocation_mode,
                                        "low_confidence_project_override_ids": list(
                                            low_confidence_project_override_ids
                                        ),
                                    },
                                    generation_kind="projects",
                                    model_id=get_active_model("analysis"),
                                    phase9e_binding=phase9e_binding,
                                ),
                                generation_kind="projects",
                            )
                            st.rerun()

                        except ValueError as exc:
                            st.warning(str(exc))
                        except RuntimeError as exc:
                            st.error(f"LLM/API error: {exc}")
                        except Exception as exc:
                            st.error(f"Unexpected error while tailoring projects: {exc}")

                    render_ai_action_subtotal(
                        application_id=current_application_id,
                        actions=["generate_projects"],
                        label="Generate Projects subtotal",
                    )

                with col_skills:
                    if st.button(
                        "Generate Tailored Skills Section",
                        width="stretch",
                        key=f"generate_skills_{current_application_id}",
                        disabled=(
                            lock_skills
                            or phase9e_skills_locked
                            or not phase9e_ready
                            or workspace_edit_required
                            or update_scope_dirty
                            or phase9f_f_active
                        ),
                    ):
                        try:
                            reset_call_ledger()
                            with st.spinner("Generating tailored skills..."):
                                skills_result = tailor_skills_section(
                                    resume_profile=report.get("resume_profile", {}),
                                    jd_profile=report.get("jd_profile", {}),
                                    evidence_items=get_evidence_items(limit=100),
                                    stable_analysis=report.get("stable_analysis", {}),
                                    selected_projects_result=st.session_state.get(
                                        tailored_projects_key
                                    ),
                                )

                            append_api_usage(
                                application_id=current_application_id,
                                action="generate_skills",
                                report=persisted_application_report,
                            )
                            st.session_state["latest_report"] = (
                                persisted_application_report
                            )
                            update_application_report(
                                application_id=current_application_id,
                                resume_filename=st.session_state.get(
                                    "resume_filename",
                                    "",
                                ),
                                report=persisted_application_report,
                            )
                            st.session_state[tailored_skills_key] = skills_result
                            st.session_state.pop(tailored_docx_key, None)
                            st.session_state.pop(tailored_fit_result_key, None)
                            generation_id = uuid.uuid4().hex
                            st.session_state[
                                tailored_generation_id_key
                            ] = generation_id
                            _persist_current_tailoring_state(
                                application_id=current_application_id,
                                generation_id=generation_id,
                                generation_settings={
                                    "max_projects": max_projects,
                                    "max_bullets": max_bullets,
                                    "bullet_allocation_mode": bullet_allocation_mode,
                                    "phase9e_binding": deepcopy(
                                        phase9e_binding
                                    ),
                                    "phase9e_base_content_fingerprint": (
                                        phase9e_base_content_fingerprint
                                    ),
                                },
                                input_fingerprint=build_tailoring_input_fingerprint(
                                    report=report,
                                    evidence_items=get_evidence_items(limit=100),
                                    generation_settings={
                                        "max_projects": max_projects,
                                        "max_bullets": max_bullets,
                                        "bullet_allocation_mode": bullet_allocation_mode,
                                    },
                                    generation_kind="skills",
                                    model_id=get_active_model("analysis"),
                                    phase9e_binding=phase9e_binding,
                                ),
                                generation_kind="skills",
                            )
                            st.rerun()

                        except ValueError as exc:
                            st.warning(str(exc))
                        except RuntimeError as exc:
                            st.error(f"LLM/API error: {exc}")
                        except Exception as exc:
                            st.error(f"Unexpected error while tailoring skills: {exc}")

                    render_ai_action_subtotal(
                        application_id=current_application_id,
                        actions=["generate_skills"],
                        label="Generate Skills subtotal",
                    )

            project_result = st.session_state.get(tailored_projects_key)
            fit_estimate = st.session_state.get(tailored_fit_key)
            skills_result = st.session_state.get(tailored_skills_key)
            
            candidate_pool = st.session_state.get(
                f"project_candidate_pool_{current_application_id}"
            )

            if show_debug_details and candidate_pool:
                panel = st.expander("Debug: Combined project candidate pool", on_change="rerun",
                                    key=f"debug_pool_panel_{current_application_id}")
                if panel.open:
                    panel.json(candidate_pool)

            debug_inputs = st.session_state.get(f"debug_project_tailor_inputs_{current_application_id}")

            if show_debug_details and debug_inputs:
                panel = st.expander("Debug: Project tailoring inputs", on_change="rerun",
                                    key=f"debug_inputs_panel_{current_application_id}")
                if panel.open:
                    panel.json(debug_inputs)

            if project_result:
                st.write("### Recommended Projects Section")

                low_confidence_selection = (
                    project_result.get(
                        "low_confidence_selection",
                        {},
                    )
                    if isinstance(project_result, dict)
                    else {}
                )
                if (
                    isinstance(low_confidence_selection, dict)
                    and low_confidence_selection.get("active")
                ):
                    with st.expander(
                        "Project selection used for this Draft",
                        expanded=False,
                    ):
                        selection_source = str(
                            low_confidence_selection.get(
                                "selection_source", "deterministic_default"
                            )
                            or "deterministic_default"
                        )
                        if selection_source == "user_override":
                            st.info(
                                "This Draft used your application-local "
                                "pre-generation project selection."
                            )
                        else:
                            st.caption(
                                "This Draft used the deterministic fallback recommendation."
                            )

                        system_default = low_confidence_selection.get(
                            "system_default", {}
                        ) or {}
                        final_selection = low_confidence_selection.get(
                            "final_selection", {}
                        ) or {}
                        system_titles = [
                            str(value)
                            for value in system_default.get("titles", []) or []
                            if str(value).strip()
                        ]
                        final_titles = [
                            str(value)
                            for value in final_selection.get("titles", []) or []
                            if str(value).strip()
                        ]
                        if system_titles:
                            st.caption("System default: " + " · ".join(system_titles))
                        if final_titles:
                            st.caption("Final selection: " + " · ".join(final_titles))

                        for item in low_confidence_selection.get("overrides", []) or []:
                            if not isinstance(item, dict):
                                continue
                            removed = str(item.get("removed_title") or "").strip()
                            added = str(item.get("added_title") or "").strip()
                            if removed or added:
                                st.caption(
                                    f"User override: {removed or '—'} → {added or '—'}"
                                )

                if fit_estimate:
                    risk = fit_estimate.get("risk", "unknown")
                    if risk == "low":
                        st.success(f"One-page fit risk: {risk}")
                    elif risk == "medium":
                        st.warning(f"One-page fit risk: {risk}")
                    else:
                        st.error(f"One-page fit risk: {risk}")

                    st.caption(fit_estimate.get("reason", ""))

                for project in project_result.get("recommended_projects", []):
                    display_name = (
                        project.get("display_title")
                        or project.get("title")
                        or "Untitled Project"
                    )

                    st.write(f"#### {display_name}")

                    if project.get("period"):
                        st.write(f"**Period:** {project.get('period')}")

                    st.write(f"**Priority:** {project.get('priority', '')}")
                    st.write(f"**Space action:** {project.get('space_action', '')}")
                    st.write(f"**Action:** {project.get('action', '')}")
                    st.write(f"**Source:** {project.get('source', '')}")
                    st.write(f"**Why relevant:** {project.get('why_relevant', '')}")

                    for bullet in project.get("draft_bullets", []):
                        st.markdown(f"- {bullet}")

                bullet_warnings = project_result.get(
                    "bullet_validation_warnings",
                    [],
                )

                if bullet_warnings:
                    with st.expander(
                        (
                            "Bullet quality warnings "
                            f"({len(bullet_warnings)})"
                        ),
                        expanded=False,
                    ):
                        for warning in bullet_warnings:
                            project_name = warning.get(
                                "project",
                                "Project",
                            )

                            message = warning.get(
                                "message",
                                "Bullet warning detected.",
                            )

                            code = warning.get(
                                "code",
                                "warning",
                            )

                            st.warning(
                                f"**{project_name}** "
                                f"`{code}` — {message}"
                            )
                else:
                    st.success(
                        "Bullet quality validation found no warnings."
                    )

                from tailoring.phase9f_decision_explorer_ui import render_project_tailoring_explorers

                render_project_tailoring_explorers(
                    st, project_result,
                    st.session_state.get(f"project_candidate_pool_{current_application_id}") or [],
                    application_id=current_application_id,
                    generation_id=st.session_state.get(tailored_generation_id_key),
                )
                with st.expander("Unsupported JD skills"):
                    st.json(project_result.get("unsupported_jd_skills", []))

            if skills_result:
                st.write("### Recommended Skills Section")

                skills_preview_fingerprint = (
                    stable_content_fingerprint(
                        skills_result
                    )[:12]
                )
                st.text_area(
                    "Preview skills text",
                    value=skill_lines_to_plain_text(skills_result),
                    height=160,
                    key=(
                        f"skills_preview_{current_application_id}_"
                        f"{skills_preview_fingerprint}"
                    ),
                )

                skill_evidence_details(current_application_id, skills_result)

            if project_result and not workspace_edit_required:
                current_rephrase_generation_id = str(
                    st.session_state.get(tailored_generation_id_key) or ""
                )
                current_rephrase_generation = (
                    get_tailoring_generation(
                        current_application_id,
                        current_rephrase_generation_id,
                    )
                    if current_rephrase_generation_id
                    else None
                )
                if (
                    isinstance(current_rephrase_generation, dict)
                    and str(
                        current_rephrase_generation.get("status") or "draft"
                    ).lower() == "draft"
                ):
                    rephrase_projects = (
                        (current_rephrase_generation.get("projects") or {}).get(
                            "recommended_projects", []
                        )
                        or []
                    )
                    if rephrase_projects:
                        from tailoring.evidence_grounded_bullet_ui import render_grounded_bullet_tailoring

                        def _record_grounded_bullet_usage() -> None:
                            append_api_usage(
                                application_id=current_application_id,
                                action="suggest_grounded_bullet",
                                report=persisted_application_report,
                            )
                            if isinstance(persisted_application_report, dict):
                                st.session_state["latest_report"] = persisted_application_report
                                update_application_report(
                                    application_id=current_application_id,
                                    resume_filename=st.session_state.get(
                                        "resume_filename",
                                        "",
                                    ),
                                    report=persisted_application_report,
                                )

                        grounded_result = render_grounded_bullet_tailoring(
                            application_id=current_application_id,
                            generation=current_rephrase_generation,
                            report=report,
                            model=get_active_model("rephrase"),
                            before_model_call=reset_call_ledger,
                            after_model_call=_record_grounded_bullet_usage,
                        )
                        if grounded_result:
                            grounded_generation = grounded_result["generation"]
                            st.session_state[tailored_generation_id_key] = grounded_generation["generation_id"]
                            st.session_state[f"tailored_projects_result_{current_application_id}"] = grounded_generation["projects"]
                            st.session_state[f"tailored_skills_result_{current_application_id}"] = grounded_generation["skills"]
                            st.success("Created an unfitted draft with the accepted bullet.")
                            st.rerun()
                        render_ai_action_subtotal(
                            application_id=current_application_id,
                            actions=["suggest_grounded_bullet"],
                            label="Grounded bullet subtotal",
                        )
                        # jd_score_optimizer_enabled_guard_v2_2q
                        if bool(
                            st.session_state.get(
                                f"jd_score_optimizer_enabled_{current_application_id}",
                                False,
                            )
                        ):
                            with st.expander(
                                "JD score optimization results",
                                expanded=True,
                            ):
                                st.caption(
                                    "Runs after project generation and before Build/Fit. "
                                    "The selected Optimization model may propose alternatives, "
                                    "but only candidates that pass the existing deterministic "
                                    "preview guard, claim-lineage verification, and produce a "
                                    "strictly positive fresh JD score gain are shown here."
                                )
                                st.caption(
                                    "The original generated Draft is never overwritten. "
                                    "Applying alternatives creates one new unfitted child Draft, "
                                    "so you can keep or return to the original wording."
                                )

                                score_optimizer_enabled_key = (
                                    "jd_score_optimizer_enabled_"
                                    f"{current_application_id}"
                                )
                                score_optimizer_mode_key = (
                                    "jd_score_optimizer_mode_"
                                    f"{current_application_id}"
                                )
                                score_optimizer_enabled = bool(
                                    st.session_state.get(
                                        score_optimizer_enabled_key,
                                        False,
                                    )
                                )
                                score_optimizer_pending_key = (
                                    "jd_score_optimizer_pending_generation_"
                                    f"{current_application_id}"
                                )
                                score_optimizer_pending_generation_id = str(
                                    st.session_state.get(
                                        score_optimizer_pending_key,
                                        "",
                                    )
                                    or ""
                                ).strip()

                                score_optimizer_generation_triggered = bool(
                                    score_optimizer_enabled
                                    and score_optimizer_pending_generation_id
                                    == current_rephrase_generation_id
                                )

                                # The checkbox only arms the NEXT explicit Generate Projects + Skills action.
                                # It must never make an existing Draft run merely because Streamlit rerendered.
                                if score_optimizer_generation_triggered:
                                    st.session_state.pop(
                                        score_optimizer_pending_key,
                                        None,
                                    )
                                elif (
                                    score_optimizer_pending_generation_id
                                    and not score_optimizer_enabled
                                ):
                                    # Unchecking before the generated Draft reaches this panel cancels the
                                    # pending one-shot request.
                                    st.session_state.pop(
                                        score_optimizer_pending_key,
                                        None,
                                    )

                                # Preserve the existing downstream optimizer condition while replacing its
                                # meaning with the one-shot exact-generation trigger.
                                score_optimizer_enabled = (
                                    score_optimizer_generation_triggered
                                )
                                score_optimizer_mode = str(
                                    st.session_state.get(
                                        score_optimizer_mode_key,
                                        "Review before replacing",
                                    )
                                    or "Review before replacing"
                                )

                                score_optimizer_model_source_key = (
                                    "jd_score_optimizer_model_source_"
                                    f"{current_application_id}"
                                )
                                score_optimizer_model_source = str(
                                    st.session_state.get(
                                        score_optimizer_model_source_key,
                                        "__current_analysis__",
                                    )
                                    or "__current_analysis__"
                                )
                                if score_optimizer_model_source == "__current_analysis__":
                                    score_optimizer_model_id = get_active_model(
                                        "analysis"
                                    )
                                elif score_optimizer_model_source == "__current_rephrase__":
                                    score_optimizer_model_id = get_active_model(
                                        "rephrase"
                                    )
                                else:
                                    score_optimizer_model_id = score_optimizer_model_source
                                st.caption(
                                    "Optimization model: "
                                    f"`{score_optimizer_model_id}`"
                                )

                                score_optimizer_key = (
                                    "jd_score_optimizer_review_"
                                    f"{current_application_id}_"
                                    f"{current_rephrase_generation_id}_"
                                    f"{stable_content_fingerprint(score_optimizer_model_id)[:10]}"
                                )
                                score_optimizer_review = st.session_state.get(
                                    score_optimizer_key
                                )
                                if not isinstance(
                                    score_optimizer_review,
                                    dict,
                                ):
                                    score_optimizer_review = None

                                score_optimizer_skip_key = (
                                    "jd_score_optimizer_skip_fingerprint_"
                                    f"{current_application_id}"
                                )
                                score_optimizer_current_fingerprint = (
                                    stable_content_fingerprint(
                                        current_rephrase_generation
                                    )
                                )
                                score_optimizer_skip_fingerprint = (
                                    st.session_state.get(
                                        score_optimizer_skip_key
                                    )
                                )

                                if (
                                    score_optimizer_enabled
                                    and score_optimizer_review is None
                                    and (
                                        score_optimizer_skip_fingerprint
                                        != score_optimizer_current_fingerprint
                                    )
                                ):
                                    reset_call_ledger()
                                    with st.spinner(
                                        "Generating alternatives and verifying "
                                        "fresh deterministic score gains..."
                                    ):
                                        score_optimizer_review = (
                                            build_jd_score_optimization_review(
                                                generation=(
                                                    current_rephrase_generation
                                                ),
                                                baseline_report=report,
                                                model=score_optimizer_model_id,
                                                project_indices=list(
                                                    range(
                                                        len(
                                                            rephrase_projects
                                                        )
                                                    )
                                                ),
                                                attempt_number=1,
                                            )
                                        )
                                    append_api_usage(
                                        application_id=current_application_id,
                                        action="suggest_jd_rephrase",
                                        report=persisted_application_report,
                                    )

                                    score_opportunities = list(
                                        score_optimizer_review.get(
                                            "opportunities"
                                        )
                                        or []
                                    )
                                    if (
                                        score_optimizer_mode
                                        == "Auto-replace safe higher-scoring bullets"
                                        and score_opportunities
                                    ):
                                        accepted_changes = [
                                            deepcopy(
                                                opportunity.get(
                                                    "accepted_change"
                                                )
                                                or {}
                                            )
                                            for opportunity in score_opportunities
                                            if isinstance(
                                                opportunity,
                                                dict,
                                            )
                                        ]
                                        accepted_changes = [
                                            change
                                            for change in accepted_changes
                                            if change.get("accepted_bullet")
                                        ]
                                        accepted = (
                                            create_application_jd_rephrase_batch_generation(
                                                application_id=int(
                                                    current_application_id
                                                ),
                                                source_generation_id=(
                                                    current_rephrase_generation_id
                                                ),
                                                accepted_changes=accepted_changes,
                                                suggestion_model=(
                                                    score_optimizer_model_id
                                                ),
                                                suggestion_payload={
                                                    "mode": (
                                                        "jd_score_optimization"
                                                    ),
                                                    "replacement_mode": (
                                                        score_optimizer_mode
                                                    ),
                                                    "optimization_version": (
                                                        score_optimizer_review.get(
                                                            "optimization_version"
                                                        )
                                                    ),
                                                    "opportunities": deepcopy(
                                                        score_opportunities
                                                    ),
                                                },
                                            )
                                        )
                                        st.session_state[
                                            score_optimizer_skip_key
                                        ] = stable_content_fingerprint(
                                            accepted["generation"]
                                        )
                                        restore_generation_to_session(
                                            current_application_id,
                                            accepted["generation"],
                                        )
                                        record_zero_cost_action_event(
                                            application_id=(
                                                current_application_id
                                            ),
                                            action=(
                                                "accept_jd_score_optimization"
                                            ),
                                            note=(
                                                "Auto-applied "
                                                f"{len(accepted_changes)} safe "
                                                "positive-score bullet alternative(s) "
                                                "into one unfitted child Draft; "
                                                "acceptance made no model or fitting call."
                                            ),
                                        )
                                        st.session_state[
                                            f"phase7_flash_{current_application_id}"
                                        ] = (
                                            "Created one unfitted child Draft with "
                                            f"{len(accepted_changes)} verified "
                                            "positive-score bullet improvement(s)."
                                        )
                                        st.rerun()

                                    st.session_state[
                                        score_optimizer_key
                                    ] = score_optimizer_review
                                    st.rerun()

                                if score_optimizer_review:
                                    opportunities = list(
                                        score_optimizer_review.get(
                                            "opportunities"
                                        )
                                        or []
                                    )
                                    rejected_candidates = [
                                        dict(candidate)
                                        for candidate in (
                                            score_optimizer_review.get(
                                                "rejected_candidates"
                                            )
                                            or []
                                        )
                                        if isinstance(candidate, dict)
                                    ]
                                    rejected_count = len(rejected_candidates)
                                    optimizer_diagnostics = (
                                        score_optimizer_review.get(
                                            "diagnostics"
                                        )
                                        or {}
                                    )
                                    if optimizer_diagnostics:
                                        st.write(
                                            "#### Optimization diagnostic"
                                        )
                                        diagnostic_col1, diagnostic_col2, diagnostic_col3 = (
                                            st.columns(3)
                                        )
                                        diagnostic_col1.metric(
                                            "Bullets reviewed",
                                            int(
                                                optimizer_diagnostics.get(
                                                    "reviewed_bullet_count",
                                                    0,
                                                )
                                                or 0
                                            ),
                                        )
                                        diagnostic_col2.metric(
                                            "Changed proposals",
                                            int(
                                                optimizer_diagnostics.get(
                                                    "changed_proposal_count",
                                                    0,
                                                )
                                                or 0
                                            ),
                                        )
                                        diagnostic_col3.metric(
                                            "Positive improvements",
                                            int(
                                                optimizer_diagnostics.get(
                                                    "positive_opportunity_count",
                                                    0,
                                                )
                                                or 0
                                            ),
                                        )

                                        diagnostic_col4, diagnostic_col5, diagnostic_col6 = (
                                            st.columns(3)
                                        )
                                        diagnostic_col4.metric(
                                            "Unchanged / no-change",
                                            int(
                                                optimizer_diagnostics.get(
                                                    "unchanged_or_no_change_count",
                                                    0,
                                                )
                                                or 0
                                            ),
                                        )
                                        diagnostic_col5.metric(
                                            "Rejected changed proposals",
                                            int(
                                                optimizer_diagnostics.get(
                                                    "rejected_changed_proposal_count",
                                                    0,
                                                )
                                                or 0
                                            ),
                                        )
                                        diagnostic_col6.metric(
                                            "Optimization model calls",
                                            int(
                                                optimizer_diagnostics.get(
                                                    "model_call_count",
                                                    0,
                                                )
                                                or 0
                                            ),
                                        )
                                        st.caption(
                                            "Suggestion rows returned: "
                                            f"{int(optimizer_diagnostics.get('normalized_suggestion_row_count', 0) or 0)}"
                                        )

                                        no_change_details = [
                                            dict(detail)
                                            for detail in (
                                                optimizer_diagnostics.get(
                                                    "no_change_details"
                                                )
                                                or []
                                            )
                                            if isinstance(detail, dict)
                                        ]
                                        if no_change_details:
                                            with st.expander(
                                                "Why bullets were unchanged",
                                                expanded=False,
                                            ):
                                                st.caption(
                                                    "These are concise model-returned reasons when available. "
                                                    "They are diagnostic summaries, not hidden chain-of-thought. "
                                                    "Fallback text is shown when an unchanged/omitted row did "
                                                    "not contain a model reason."
                                                )
                                                for no_change_index, detail in enumerate(
                                                    no_change_details,
                                                    start=1,
                                                ):
                                                    project_title = str(
                                                        detail.get("project_title")
                                                        or (
                                                            "Project "
                                                            f"{int(detail.get('project_index', -1)) + 1}"
                                                        )
                                                    )
                                                    bullet_number = (
                                                        int(detail.get("bullet_index", -1))
                                                        + 1
                                                    )
                                                    reason_source = str(
                                                        detail.get("reason_source")
                                                        or "fallback"
                                                    )
                                                    reason_label = (
                                                        "Model-provided concise reason"
                                                        if reason_source == "model"
                                                        else "Fallback diagnostic"
                                                    )

                                                    st.markdown(
                                                        f"**{no_change_index}. "
                                                        f"{project_title} — bullet "
                                                        f"{bullet_number}**"
                                                    )
                                                    st.write(
                                                        str(
                                                            detail.get("current_bullet")
                                                            or "(missing bullet text)"
                                                        )
                                                    )
                                                    st.caption(
                                                        f"{reason_label}: "
                                                        f"{detail.get('reason') or 'No reason available.'}"
                                                    )

                                                    jd_terms = [
                                                        str(value)
                                                        for value in (
                                                            detail.get("jd_terms_used")
                                                            or []
                                                        )
                                                        if str(value).strip()
                                                    ]
                                                    if jd_terms:
                                                        st.caption(
                                                            "JD terms considered/returned: "
                                                            + ", ".join(jd_terms)
                                                        )

                                                    if no_change_index < len(
                                                        no_change_details
                                                    ):
                                                        st.divider()

                                        changed_count = int(
                                            optimizer_diagnostics.get(
                                                "changed_proposal_count",
                                                0,
                                            )
                                            or 0
                                        )
                                        reviewed_count = int(
                                            optimizer_diagnostics.get(
                                                "reviewed_bullet_count",
                                                0,
                                            )
                                            or 0
                                        )
                                        if (
                                            reviewed_count > 0
                                            and changed_count == 0
                                        ):
                                            st.info(
                                                "The optimizer reviewed the generated "
                                                "bullets but did not produce any "
                                                "meaningfully changed proposal to send "
                                                "through score/safety evaluation."
                                            )

                                    if not opportunities:
                                        st.success(
                                            "No safe positive-score bullet alternative "
                                            "was found. The current generated bullets "
                                            "remain unchanged."
                                        )
                                        if rejected_count:
                                            st.caption(
                                                f"{rejected_count} changed candidate(s) were rejected. "
                                                "Exact deterministic reasons are shown below."
                                            )
                                            st.write("#### Rejected optimization candidates")

                                            rejection_reason_labels = {
                                                "no_positive_score_gain": "No positive JD score gain",
                                                "preview_guard_failed": "Deterministic preview guard failed",
                                                "claim_lineage_failed": "Claim-lineage verification failed",
                                                "fresh_score_unavailable": "Fresh deterministic score unavailable",
                                                "important_regression": "Important JD coverage regression",
                                            }

                                            for rejected_index, rejected in enumerate(
                                                rejected_candidates,
                                                start=1,
                                            ):
                                                project_index = int(
                                                    rejected.get("project_index", -1)
                                                )
                                                bullet_index = int(
                                                    rejected.get("bullet_index", -1)
                                                )

                                                project_title = f"Project {project_index + 1}"
                                                if 0 <= project_index < len(rephrase_projects):
                                                    rejected_project = (
                                                        rephrase_projects[project_index] or {}
                                                    )
                                                    project_title = str(
                                                        rejected_project.get("display_title")
                                                        or rejected_project.get("title")
                                                        or project_title
                                                    )

                                                reason_code = str(
                                                    rejected.get("reason") or "unknown"
                                                )
                                                reason_label = rejection_reason_labels.get(
                                                    reason_code,
                                                    reason_code.replace("_", " ").title(),
                                                )
                                                comparison = (
                                                    rejected.get("fresh_score_comparison") or {}
                                                )

                                                with st.container(border=True):
                                                    st.markdown(
                                                        f"**{rejected_index}. {project_title} — "
                                                        f"bullet {bullet_index + 1}**"
                                                    )
                                                    st.caption(
                                                        f"Rejected: **{reason_label}** "
                                                        f"(`{reason_code}`)"
                                                    )

                                                    before_col, after_col = st.columns(2)
                                                    with before_col:
                                                        st.markdown("**Generated bullet**")
                                                        st.write(
                                                            str(
                                                                rejected.get("before_bullet")
                                                                or "(missing)"
                                                            )
                                                        )
                                                    with after_col:
                                                        st.markdown("**Rejected alternative**")
                                                        st.write(
                                                            str(
                                                                rejected.get("after_bullet")
                                                                or "(missing)"
                                                            )
                                                        )

                                                    if comparison:
                                                        if comparison.get("available"):
                                                            st.caption(
                                                                "Fresh deterministic score: "
                                                                f"{comparison.get('before_score', 0)} "
                                                                "→ "
                                                                f"{comparison.get('after_score', 0)} "
                                                                f"({comparison.get('score_delta', 0):+})."
                                                            )
                                                        else:
                                                            st.caption(
                                                                "Fresh deterministic score comparison "
                                                                "was not available."
                                                            )

                                                    guard_reasons = list(
                                                        rejected.get("guard_reasons") or []
                                                    )
                                                    if guard_reasons:
                                                        st.write("**Preview guard reasons:**")
                                                        for guard_reason in guard_reasons:
                                                            st.write(f"- {guard_reason}")

                                                    lineage_risks = list(
                                                        rejected.get("claim_lineage_risks") or []
                                                    )
                                                    if lineage_risks:
                                                        st.write("**Claim-lineage risks:**")
                                                        for lineage_risk in lineage_risks:
                                                            st.write(f"- {lineage_risk}")

                                                    regressions = list(
                                                        comparison.get("important_regressions") or []
                                                    )
                                                    if regressions:
                                                        st.write("**Important regressions:**")
                                                        for regression in regressions:
                                                            st.write(f"- {regression}")
                                    else:
                                        st.write(
                                            "### Verified score improvements"
                                        )
                                        st.caption(
                                            f"{len(opportunities)} alternative(s) "
                                            "produced a strict positive fresh score "
                                            "gain and passed deterministic safety."
                                        )

                                        selected_score_changes = []
                                        for opportunity in opportunities:
                                            if not isinstance(
                                                opportunity,
                                                dict,
                                            ):
                                                continue
                                            project_index = int(
                                                opportunity.get(
                                                    "project_index",
                                                    -1,
                                                )
                                            )
                                            bullet_index = int(
                                                opportunity.get(
                                                    "bullet_index",
                                                    -1,
                                                )
                                            )
                                            comparison = (
                                                opportunity.get(
                                                    "fresh_score_comparison"
                                                )
                                                or {}
                                            )

                                            st.write(
                                                "#### "
                                                + str(
                                                    opportunity.get(
                                                        "project_title"
                                                    )
                                                    or (
                                                        f"Project "
                                                        f"{project_index + 1}"
                                                    )
                                                )
                                            )
                                            before_col, after_col = st.columns(2)
                                            with before_col:
                                                st.markdown(
                                                    f"**Generated — bullet "
                                                    f"{bullet_index + 1}**"
                                                )
                                                st.write(
                                                    opportunity.get(
                                                        "before_bullet"
                                                    )
                                                    or ""
                                                )
                                            with after_col:
                                                st.markdown(
                                                    f"**Score-optimized alternative "
                                                    f"— bullet {bullet_index + 1}**"
                                                )
                                                st.write(
                                                    opportunity.get(
                                                        "after_bullet"
                                                    )
                                                    or ""
                                                )

                                            st.caption(
                                                "Fresh deterministic score: "
                                                f"{comparison.get('before_score', 0)} "
                                                "→ "
                                                f"{comparison.get('after_score', 0)} "
                                                f"({comparison.get('score_delta', 0):+}). "
                                                "Preview guard: PASS · "
                                                "Claim lineage: PASS · "
                                                "Historical Phase 8 answers used: No."
                                            )

                                            if (
                                                score_optimizer_mode
                                                == "Review before replacing"
                                            ):
                                                use_score_change = st.checkbox(
                                                    "Replace with this "
                                                    "higher-scoring alternative",
                                                    value=True,
                                                    key=(
                                                        "jd_score_optimizer_use_"
                                                        f"{current_application_id}_"
                                                        f"{current_rephrase_generation_id}_"
                                                        f"{project_index}_"
                                                        f"{bullet_index}"
                                                    ),
                                                )
                                                if use_score_change:
                                                    selected_score_changes.append(
                                                        deepcopy(
                                                            opportunity.get(
                                                                "accepted_change"
                                                            )
                                                            or {}
                                                        )
                                                    )
                                            elif (
                                                score_optimizer_mode
                                                == "Suggest only — never replace"
                                            ):
                                                st.info(
                                                    "Suggest-only mode: this "
                                                    "alternative will not be written "
                                                    "into a Draft."
                                                )
                                            st.divider()

                                        if (
                                            score_optimizer_mode
                                            == "Review before replacing"
                                        ):
                                            if st.button(
                                                "Apply selected score improvements",
                                                type="primary",
                                                width="stretch",
                                                disabled=not (
                                                    selected_score_changes
                                                ),
                                                key=(
                                                    "jd_score_optimizer_apply_"
                                                    f"{current_application_id}_"
                                                    f"{current_rephrase_generation_id}"
                                                ),
                                            ):
                                                accepted = (
                                                    create_application_jd_rephrase_batch_generation(
                                                        application_id=int(
                                                            current_application_id
                                                        ),
                                                        source_generation_id=(
                                                            current_rephrase_generation_id
                                                        ),
                                                        accepted_changes=(
                                                            selected_score_changes
                                                        ),
                                                        suggestion_model=(
                                                            score_optimizer_model_id
                                                        ),
                                                        suggestion_payload={
                                                            "mode": (
                                                                "jd_score_optimization"
                                                            ),
                                                            "replacement_mode": (
                                                                score_optimizer_mode
                                                            ),
                                                            "optimization_version": (
                                                                score_optimizer_review.get(
                                                                    "optimization_version"
                                                                )
                                                            ),
                                                            "opportunities": deepcopy(
                                                                opportunities
                                                            ),
                                                        },
                                                    )
                                                )
                                                st.session_state[
                                                    score_optimizer_skip_key
                                                ] = stable_content_fingerprint(
                                                    accepted["generation"]
                                                )
                                                restore_generation_to_session(
                                                    current_application_id,
                                                    accepted["generation"],
                                                )
                                                record_zero_cost_action_event(
                                                    application_id=(
                                                        current_application_id
                                                    ),
                                                    action=(
                                                        "accept_jd_score_optimization"
                                                    ),
                                                    note=(
                                                        "Applied "
                                                        f"{len(selected_score_changes)} "
                                                        "verified positive-score bullet "
                                                        "alternative(s) into one "
                                                        "unfitted child Draft; acceptance "
                                                        "made no model or fitting call."
                                                    ),
                                                )
                                                st.session_state.pop(
                                                    score_optimizer_key,
                                                    None,
                                                )
                                                st.session_state[
                                                    f"phase7_flash_{current_application_id}"
                                                ] = (
                                                    "Created one unfitted child Draft "
                                                    "with selected verified JD score "
                                                    "improvements."
                                                )
                                                st.rerun()

                        with st.expander(
                            "Optional: JD-aware style polish (score increase not guaranteed)",
                            expanded=False,
                        ):
                            st.caption(
                                "Review multiple bullets together before fitting. "
                                "The selected Rephrase model proposes wording in one "
                                "batch call; every proposed bullet is still checked "
                                "individually against stored/frozen evidence and claim "
                                "lineage. Only the changes you keep are written into "
                                "one new unfitted child Draft."
                            )
                            st.caption(
                                "Active rephrase model: "
                                f"`{get_active_model('rephrase')}`"
                            )

                            rephrase_scope = st.radio(
                                "Review scope",
                                options=[
                                    "All recommended projects",
                                    "Current project",
                                ],
                                index=0,
                                horizontal=True,
                                key=(
                                    "jd_rephrase_scope_"
                                    f"{current_application_id}_"
                                    f"{current_rephrase_generation_id}"
                                ),
                            )

                            selected_rephrase_project_index = 0
                            if rephrase_scope == "Current project":
                                selected_rephrase_project_index = st.selectbox(
                                    "Project",
                                    options=list(range(len(rephrase_projects))),
                                    format_func=lambda index: str(
                                        rephrase_projects[index].get("display_title")
                                        or rephrase_projects[index].get("title")
                                        or f"Project {index + 1}"
                                    ),
                                    key=(
                                        "jd_rephrase_project_batch_"
                                        f"{current_application_id}_"
                                        f"{current_rephrase_generation_id}"
                                    ),
                                )
                                rephrase_project_indices = [
                                    int(selected_rephrase_project_index)
                                ]
                            else:
                                rephrase_project_indices = list(
                                    range(len(rephrase_projects))
                                )

                            rephrase_contexts = build_rephrase_batch_contexts(
                                generation=current_rephrase_generation,
                                baseline_report=report,
                                project_indices=rephrase_project_indices,
                            )

                            scope_identity = (
                                "all"
                                if rephrase_scope == "All recommended projects"
                                else f"project_{selected_rephrase_project_index}"
                            )
                            rephrase_model_id = get_active_model("rephrase")
                            suggestion_key = (
                                "jd_rephrase_batch_"
                                f"{current_application_id}_"
                                f"{current_rephrase_generation_id}_"
                                f"{scope_identity}_"
                                f"{stable_content_fingerprint(rephrase_model_id)[:10]}"
                            )
                            batch_suggestion = st.session_state.get(
                                suggestion_key
                            )
                            if not isinstance(batch_suggestion, dict):
                                batch_suggestion = None

                            if st.button(
                                "Generate rephrase suggestions",
                                type="primary",
                                key=(
                                    "jd_rephrase_batch_generate_"
                                    f"{current_application_id}_"
                                    f"{current_rephrase_generation_id}_"
                                    f"{scope_identity}"
                                ),
                                disabled=not rephrase_contexts,
                            ):
                                reset_call_ledger()
                                with st.spinner(
                                    "Generating evidence-preserving wording "
                                    "suggestions..."
                                ):
                                    batch_suggestion = (
                                        suggest_jd_specific_rephrases_batch(
                                            contexts=rephrase_contexts,
                                            model=rephrase_model_id,
                                            attempt_number=1,
                                        )
                                    )
                                append_api_usage(
                                    application_id=current_application_id,
                                    action="suggest_jd_rephrase",
                                    report=persisted_application_report,
                                )
                                st.session_state[suggestion_key] = (
                                    batch_suggestion
                                )
                                st.rerun()

                            if batch_suggestion:
                                st.write("### Before / After review")
                                st.caption(
                                    "Safe changed suggestions start selected. "
                                    "Uncheck anything you do not want. Suggestions "
                                    "that fail a deterministic guard or claim-lineage "
                                    "check cannot be selected."
                                )

                                context_by_key = {
                                    (
                                        int(context.get("project_index", -1)),
                                        int(context.get("bullet_index", -1)),
                                    ): context
                                    for context in rephrase_contexts
                                    if isinstance(context, dict)
                                }
                                selected_changes: list[dict[str, Any]] = []
                                current_project_heading = None

                                for suggestion in (
                                    batch_suggestion.get("suggestions") or []
                                ):
                                    if not isinstance(suggestion, dict):
                                        continue
                                    project_index = int(
                                        suggestion.get("project_index", -1)
                                    )
                                    bullet_index = int(
                                        suggestion.get("bullet_index", -1)
                                    )
                                    context = context_by_key.get(
                                        (project_index, bullet_index)
                                    )
                                    if not isinstance(context, dict):
                                        continue

                                    project_heading = str(
                                        context.get("project_title")
                                        or f"Project {project_index + 1}"
                                    )
                                    if project_heading != current_project_heading:
                                        st.write(f"#### {project_heading}")
                                        current_project_heading = project_heading

                                    before = str(
                                        context.get("current_bullet") or ""
                                    )
                                    after = str(
                                        suggestion.get("suggested_bullet") or ""
                                    )
                                    changed = bool(
                                        after.strip()
                                        and after.strip() != before.strip()
                                    )
                                    preview_guard_safe = bool(
                                        suggestion.get(
                                            "safe_for_lineage_evaluation",
                                            False,
                                        )
                                    )

                                    evaluation = None
                                    if changed and preview_guard_safe:
                                        evaluation = evaluate_rephrase_candidate(
                                            baseline_report=report,
                                            current_generation=(
                                                current_rephrase_generation
                                            ),
                                            project_index=project_index,
                                            bullet_index=bullet_index,
                                            accepted_bullet=after,
                                        )
                                    lineage_safe = bool(
                                        isinstance(evaluation, dict)
                                        and evaluation.get("safe_to_accept")
                                    )
                                    safe_to_select = bool(
                                        changed
                                        and preview_guard_safe
                                        and lineage_safe
                                    )

                                    before_col, after_col = st.columns(2)
                                    with before_col:
                                        st.markdown(
                                            f"**Before — bullet {bullet_index + 1}**"
                                        )
                                        st.write(before)
                                    with after_col:
                                        st.markdown(
                                            f"**After — bullet {bullet_index + 1}**"
                                        )
                                        st.write(after or "(no suggestion returned)")

                                    if suggestion.get("reason"):
                                        st.caption(
                                            "Why: "
                                            + str(suggestion.get("reason") or "")
                                        )

                                    if not changed:
                                        st.info(
                                            "No wording change was proposed for "
                                            "this bullet."
                                        )
                                    elif not preview_guard_safe:
                                        guard_reasons = ", ".join(
                                            str(value)
                                            for value in (
                                                suggestion.get("guard_reasons")
                                                or []
                                            )
                                        )
                                        st.warning(
                                            "Suggestion blocked by preview guard"
                                            + (
                                                f": {guard_reasons}"
                                                if guard_reasons
                                                else "."
                                            )
                                        )
                                    elif not lineage_safe:
                                        st.warning(
                                            "Suggestion blocked by deterministic "
                                            "claim-lineage verification."
                                        )
                                    else:
                                        comparison = (
                                            evaluation.get(
                                                "fresh_score_comparison", {}
                                            )
                                            if isinstance(evaluation, dict)
                                            else {}
                                        )
                                        if comparison.get("available"):
                                            st.caption(
                                                "Fresh deterministic diagnostic: "
                                                f"{comparison.get('before_score', 0)} "
                                                "→ "
                                                f"{comparison.get('after_score', 0)} "
                                                f"({comparison.get('score_delta', 0):+}). "
                                                "Historical Phase 8 answers used: No."
                                            )
                                        else:
                                            st.caption(
                                                "Claim lineage passed. Fresh score "
                                                "comparison was unavailable."
                                            )

                                    use_change = st.checkbox(
                                        "Use this change",
                                        value=safe_to_select,
                                        disabled=not safe_to_select,
                                        key=(
                                            "jd_rephrase_batch_use_"
                                            f"{current_application_id}_"
                                            f"{current_rephrase_generation_id}_"
                                            f"{scope_identity}_"
                                            f"{project_index}_{bullet_index}"
                                        ),
                                    )
                                    if use_change and safe_to_select:
                                        selected_changes.append(
                                            {
                                                "project_index": project_index,
                                                "bullet_index": bullet_index,
                                                "accepted_bullet": after,
                                            }
                                        )
                                    st.divider()

                                accept_col, regenerate_col = st.columns(2)
                                with accept_col:
                                    if st.button(
                                        "Accept selected safe changes",
                                        type="primary",
                                        width="stretch",
                                        disabled=not selected_changes,
                                        key=(
                                            "jd_rephrase_batch_accept_"
                                            f"{current_application_id}_"
                                            f"{current_rephrase_generation_id}_"
                                            f"{scope_identity}"
                                        ),
                                    ):
                                        accepted = (
                                            create_application_jd_rephrase_batch_generation(
                                                application_id=int(
                                                    current_application_id
                                                ),
                                                source_generation_id=(
                                                    current_rephrase_generation_id
                                                ),
                                                accepted_changes=(
                                                    selected_changes
                                                ),
                                                suggestion_model=(
                                                    rephrase_model_id
                                                ),
                                                suggestion_payload={
                                                    "scope": rephrase_scope,
                                                    "attempt_number": int(
                                                        batch_suggestion.get(
                                                            "attempt_number", 1
                                                        )
                                                        or 1
                                                    ),
                                                    "suggestions": deepcopy(
                                                        batch_suggestion.get(
                                                            "suggestions"
                                                        )
                                                        or []
                                                    ),
                                                },
                                            )
                                        )
                                        restore_generation_to_session(
                                            current_application_id,
                                            accepted["generation"],
                                        )
                                        record_zero_cost_action_event(
                                            application_id=(
                                                current_application_id
                                            ),
                                            action="accept_jd_rephrase",
                                            note=(
                                                "Accepted "
                                                f"{len(selected_changes)} "
                                                "verified rephrase change(s) "
                                                "into one unfitted child Draft; "
                                                "no model or fitting call."
                                            ),
                                        )
                                        st.session_state.pop(
                                            suggestion_key, None
                                        )
                                        st.session_state[
                                            f"phase7_flash_{current_application_id}"
                                        ] = (
                                            "Created one unfitted child Draft with "
                                            f"{len(selected_changes)} accepted "
                                            "JD-specific wording change(s)."
                                        )
                                        st.rerun()

                                with regenerate_col:
                                    if st.button(
                                        "Regenerate all suggestions",
                                        width="stretch",
                                        key=(
                                            "jd_rephrase_batch_regenerate_"
                                            f"{current_application_id}_"
                                            f"{current_rephrase_generation_id}_"
                                            f"{scope_identity}"
                                        ),
                                    ):
                                        reset_call_ledger()
                                        next_attempt = int(
                                            batch_suggestion.get(
                                                "attempt_number", 1
                                            )
                                            or 1
                                        ) + 1
                                        with st.spinner(
                                            "Generating another batch of "
                                            "suggestions..."
                                        ):
                                            replacement = (
                                                suggest_jd_specific_rephrases_batch(
                                                    contexts=rephrase_contexts,
                                                    model=rephrase_model_id,
                                                    previous_suggestions=(
                                                        batch_suggestion.get(
                                                            "suggestions"
                                                        )
                                                        or []
                                                    ),
                                                    attempt_number=next_attempt,
                                                )
                                            )
                                        append_api_usage(
                                            application_id=(
                                                current_application_id
                                            ),
                                            action="suggest_jd_rephrase",
                                            report=(
                                                persisted_application_report
                                            ),
                                        )
                                        st.session_state[
                                            suggestion_key
                                        ] = replacement
                                        st.rerun()
                        if _ollama_perf_is_local_model(rephrase_model_id):
                            from tailoring.ollama_performance_settings import (
                                DEFAULT_REPHRASE_BATCH_MAX_BULLETS as _OLLAMA_BATCH_DEFAULT,
                                DEFAULT_REPHRASE_EVIDENCE_MAX_CHARS as _OLLAMA_EVIDENCE_CHARS_DEFAULT,
                                DEFAULT_REPHRASE_EVIDENCE_MAX_ITEMS as _OLLAMA_EVIDENCE_ITEMS_DEFAULT,
                                DEFAULT_REPHRASE_NUM_CTX as _OLLAMA_NUM_CTX_DEFAULT,
                                KV_CACHE_TYPES as _OLLAMA_KV_CACHE_TYPES,
                                apply_rephrase_runtime_settings as _apply_ollama_runtime_settings,
                                persist_ollama_server_settings_windows as _persist_ollama_server_settings,
                                read_positive_int_env as _read_ollama_int_env,
                            )
                            import os as _ollama_ui_os

                            with st.expander("Ollama performance settings", expanded=False):
                                st.caption(
                                    "Per-request settings apply immediately to local rephrase calls. "
                                    "Flash Attention and KV cache are Ollama server settings and need "
                                    "an Ollama restart after saving. A laptop restart is not required."
                                )

                                _ollama_num_ctx = st.selectbox(
                                    "Rephrase context size",
                                    options=[2048, 4096, 6144, 8192],
                                    index=(
                                        [2048, 4096, 6144, 8192].index(
                                            _read_ollama_int_env(
                                                "OLLAMA_REPHRASE_NUM_CTX",
                                                _OLLAMA_NUM_CTX_DEFAULT,
                                            )
                                        )
                                        if _read_ollama_int_env(
                                            "OLLAMA_REPHRASE_NUM_CTX",
                                            _OLLAMA_NUM_CTX_DEFAULT,
                                        )
                                        in [2048, 4096, 6144, 8192]
                                        else 1
                                    ),
                                    key="ollama_rephrase_num_ctx_ui",
                                    help=(
                                        "4096 is the recommended starting point for a 6 GB GPU. "
                                        "Larger contexts use more KV-cache memory."
                                    ),
                                )

                                _ollama_batch_size = int(
                                    st.number_input(
                                        "Bullets per local model call",
                                        min_value=1,
                                        max_value=6,
                                        value=_read_ollama_int_env(
                                            "OLLAMA_REPHRASE_BATCH_MAX_BULLETS",
                                            _OLLAMA_BATCH_DEFAULT,
                                        ),
                                        step=1,
                                        key="ollama_rephrase_batch_max_bullets_ui",
                                        help=(
                                            "3 is the current reliability default. Smaller chunks "
                                            "can help very large/offloaded models but increase the "
                                            "number of calls."
                                        ),
                                    )
                                )

                                _ollama_evidence_items = int(
                                    st.number_input(
                                        "Model-facing evidence items",
                                        min_value=4,
                                        max_value=24,
                                        value=min(
                                            24,
                                            max(
                                                4,
                                                _read_ollama_int_env(
                                                    "OLLAMA_REPHRASE_PROMPT_EVIDENCE_MAX_ITEMS",
                                                    _OLLAMA_EVIDENCE_ITEMS_DEFAULT,
                                                ),
                                            ),
                                        ),
                                        step=1,
                                        key="ollama_rephrase_evidence_items_ui",
                                        help=(
                                            "Only the compact model-facing evidence is reduced. "
                                            "Full frozen evidence remains available to deterministic "
                                            "validation."
                                        ),
                                    )
                                )

                                _ollama_evidence_chars = int(
                                    st.number_input(
                                        "Model-facing evidence character budget",
                                        min_value=1000,
                                        max_value=6000,
                                        value=min(
                                            6000,
                                            max(
                                                1000,
                                                _read_ollama_int_env(
                                                    "OLLAMA_REPHRASE_PROMPT_EVIDENCE_MAX_CHARS",
                                                    _OLLAMA_EVIDENCE_CHARS_DEFAULT,
                                                ),
                                            ),
                                        ),
                                        step=500,
                                        key="ollama_rephrase_evidence_chars_ui",
                                    )
                                )

                                _apply_ollama_runtime_settings(
                                    num_ctx=int(_ollama_num_ctx),
                                    batch_max_bullets=_ollama_batch_size,
                                    evidence_max_items=_ollama_evidence_items,
                                    evidence_max_chars=_ollama_evidence_chars,
                                )

                                st.caption(
                                    "Current Streamlit process: "
                                    f"context={int(_ollama_num_ctx)}, "
                                    f"batch={_ollama_batch_size}, "
                                    f"evidence={_ollama_evidence_items}/"
                                    f"{_ollama_evidence_chars} chars."
                                )

                                st.divider()
                                st.markdown("**Ollama server settings**")

                                _flash_default = (
                                    _ollama_ui_os.getenv(
                                        "OLLAMA_FLASH_ATTENTION",
                                        "1",
                                    ).strip().lower()
                                    not in {"0", "false", "no", "off"}
                                )
                                _ollama_flash_attention = st.checkbox(
                                    "Flash Attention",
                                    value=_flash_default,
                                    key="ollama_flash_attention_ui",
                                )

                                _kv_current = (
                                    _ollama_ui_os.getenv(
                                        "OLLAMA_KV_CACHE_TYPE",
                                        "q8_0",
                                    ).strip().lower()
                                )
                                if _kv_current not in _OLLAMA_KV_CACHE_TYPES:
                                    _kv_current = "q8_0"

                                _ollama_kv_cache_type = st.selectbox(
                                    "KV cache type",
                                    options=list(_OLLAMA_KV_CACHE_TYPES),
                                    index=list(_OLLAMA_KV_CACHE_TYPES).index(
                                        _kv_current
                                    ),
                                    key="ollama_kv_cache_type_ui",
                                    help=(
                                        "q8_0 reduces KV-cache memory compared with f16. "
                                        "This setting belongs to the Ollama server."
                                    ),
                                )

                                if st.button(
                                    "Save Ollama server settings",
                                    key="save_ollama_server_performance_settings",
                                ):
                                    _ollama_save_result = (
                                        _persist_ollama_server_settings(
                                            flash_attention=bool(
                                                _ollama_flash_attention
                                            ),
                                            kv_cache_type=str(
                                                _ollama_kv_cache_type
                                            ),
                                        )
                                    )

                                    if _ollama_save_result.get("ok"):
                                        st.success(
                                            str(
                                                _ollama_save_result.get(
                                                    "message",
                                                    "Ollama settings saved.",
                                                )
                                            )
                                        )
                                    else:
                                        st.error(
                                            str(
                                                _ollama_save_result.get(
                                                    "message",
                                                    "Could not save Ollama settings.",
                                                )
                                            )
                                        )

                                st.info(
                                    "Server-setting restart: quit Ollama completely, confirm "
                                    "`tasklist | findstr /I ollama` returns nothing, then start "
                                    "Ollama again. You do not need to restart Windows."
                                )

            st.divider()
            st.subheader("Build and Fit Résumé Document")

            st.caption(
            "This can change the Skills section, Projects section, or both in a copied DOCX. "
            "Work Experience is not changed."
            )

            saved_resume_docx_path = st.session_state.get(saved_docx_key)

            if workspace_edit_required:
                if isinstance(previous_scope_message_approved, dict):
                    previous_scope_id = str(
                        previous_scope_message_approved.get("generation_id")
                        or ""
                    )[:8]
                    st.info(
                        "Approved résumé "
                        f"{previous_scope_id or 'result'} belongs to a previous "
                        "Tailoring Base and is read-only. Use the "
                        "'Start new résumé from current Tailoring Base' action "
                        "in Tailor Résumé Content above before generating or "
                        "fitting a replacement document."
                    )
                else:
                    active_approved = get_application_generation_control(
                        current_application_id
                    ).get("approved_generation")
                    active_approved_id = str(
                        (active_approved or {}).get("generation_id") or ""
                    )[:8]
                    st.info(
                        "Approved résumé "
                        f"{active_approved_id or 'result'} is already fitted "
                        "and read-only. Revise it or create an alternative "
                        "copy in the Résumé Workspace before generating "
                        "another fitted document."
                    )
            elif not saved_resume_docx_path:
                latest_saved_docx = get_latest_saved_docx_for_application(current_application_id)
                
                if latest_saved_docx:
                    saved_resume_docx_path = str(latest_saved_docx)
                    st.session_state[saved_docx_key] = saved_resume_docx_path

            if (
                not saved_resume_docx_path
                and not isinstance(previous_scope_message_approved, dict)
                and not phase9f_f_active
            ):
                if phase9f_d_execution_waiting:
                    st.info(
                        "Tailoring execution has not started. A working résumé "
                        "document will be prepared from the exact immutable "
                        "starting source when the confirmed tailoring path begins."
                    )
                else:
                    st.info(
                        "No saved DOCX found for this session. Upload a DOCX resume, "
                        "tick the save checkbox, and run Analyze Resume again."
                    )
            elif not project_result and not skills_result:
                recovered_path = st.session_state.get(
                    tailored_docx_key
                )
                if recovered_path and Path(recovered_path).exists():
                    st.info(
                        "This older session did not save structured Projects/Skills, "
                        "but its latest generated tailored résumé is restored below."
                    )
                else:
                    st.info(
                        "Generate a Tailored Projects Section or "
                        "Tailored Skills Section first."
                    )
            else:
                selected_sections = []

                if project_result:
                    selected_sections.append("Projects")

                if skills_result:
                    selected_sections.append("Skills")

                if saved_resume_docx_path:
                    st.success(f"Saved DOCX loaded for this session: {Path(saved_resume_docx_path).name}")
                elif phase9f_f_active:
                    st.caption(
                        "Build and Fit will revalidate and materialize the exact "
                        "immutable DOCX source recorded by the Phase 9F ledger."
                    )
                st.caption(f"Will update: {', '.join(selected_sections)}")
                # Explain the actual saved deterministic project selection,
                # including canonical requirements and supporting evidence.
                if isinstance(project_result, dict) and project_result.get("recommended_projects"):
                    from tailoring.project_selection_explainer_ui import render_project_selection_explainer
                    timed_ui_call("session_project_selection_explainer", render_project_selection_explainer,
                        st, project_result, application_id=int(current_application_id),
                        stable_analysis=(report.get("stable_analysis") if isinstance(report, dict) else None),
                        phase9f_execution=(phase9f_f_execution if phase9f_f_active else None),
                        current_phase9e_decision=(
                            phase9e_context.get("decision")
                            if isinstance(phase9e_context, dict) else None
                        ),
                    )

                if (
                    phase9f_f_normal_lifecycle
                    and st.session_state.get(tailored_generation_id_key)
                    and not st.session_state.get(tailored_docx_key)
                ):
                    st.info(
                        "Projects/Skills content is generated and selected. "
                        "The final DOCX/text document preview will appear after "
                        "the explicit Build and Fit step."
                    )

                # Fit-time project selection uses only ALREADY GENERATED project
                # bullets. An additional ungenerated project requires a new,
                # explicit generation; no source-resume bullet is fabricated.
                adaptive_projects_mode = "legacy"
                adaptive_project_keys = []
                adaptive_project_selection_valid = True
                preview_projects_fit = project_result
                with st.expander("Adaptive Projects selection (no AI calls)", expanded=True):
                    try:
                        generated_project_pool = generated_project_options(project_result)
                    except ValueError as project_pool_error:
                        generated_project_pool = []
                        st.warning("Adaptive Projects unavailable: " + str(project_pool_error))
                    from tailoring.phase9f_session_handoff import normal_fit_selection_lock_reason
                    project_selection_lock_reason = normal_fit_selection_lock_reason(
                        execution_active=phase9f_f_active,
                        normal_lifecycle=phase9f_f_normal_lifecycle,
                        addressable=bool(phase9f_f_section_scope.get("projects_addressable")),
                        fit_frozen=phase9f_f_fit_settings_locked,
                        workspace_edit_required=(workspace_edit_required or (not phase9f_f_active and bool(phase7_control.get("lock_projects")))),
                        legacy_section_locked=phase9e_projects_locked,
                    )
                    project_selection_locked = bool(project_selection_lock_reason)
                    if not generated_project_pool:
                        st.caption(
                            "No complete generated project-bullet pool is available. "
                            "The existing Projects draft is unchanged."
                        )
                    elif project_selection_locked:
                        st.caption("Adaptive Projects unavailable: " + project_selection_lock_reason + ". The saved generated content remains unchanged.")
                    else:
                        project_modes = {
                            "Balanced (up to 5)": "balanced",
                            "Preserve all generated projects": "preserve_generated",
                            "JD-focused": "jd_focused",
                            "Portfolio Quality Optimization (preview)": "portfolio_quality",
                            "Manual": "manual",
                            "Keep generated selection (legacy)": "legacy",
                        }
                        chosen_project_mode = _b214_settings_widget(st, current_application_id, "radio",
                            "Projects policy for this fitted résumé",
                            options=list(project_modes),
                            index=next((i for i, value in enumerate(project_modes.values())
                                        if value == fit_control_defaults.get("adaptive_projects_mode")), 0),
                            key=f"adaptive_project_fit_mode_{current_application_id}",
                            help=(
                                "Fit only: choose from projects already written in this "
                                "generation. To add a fifth project to a four-project "
                                "draft, select Auto before explicit Projects generation."
                            ),
                        )
                        adaptive_projects_mode = project_modes[chosen_project_mode]
                        if adaptive_projects_mode == "manual":
                            project_labels = {
                                entry["key"]: entry["label"]
                                for entry in generated_project_pool
                            }
                            adaptive_project_keys = _b214_settings_widget(st, current_application_id, "multiselect",
                                "Include these generated projects",
                                options=list(project_labels),
                                default=[k for k in fit_control_defaults.get("adaptive_project_keys", list(project_labels)) if k in project_labels],
                                format_func=lambda key: project_labels[key],
                                key=f"adaptive_project_fit_manual_{current_application_id}",
                            )
                        try:
                            preview_projects_fit = apply_adaptive_project_selection(
                                project_result,
                                mode=adaptive_projects_mode,
                                selected_keys=adaptive_project_keys,
                                resume_profile=(report.get("resume_profile") or {}) if isinstance(report, dict) else {},
                                skills=skills_result or {},
                                analysis=(report.get("stable_analysis") or {}) if isinstance(report, dict) else {},
                            )
                            count_projects_fit = len(preview_projects_fit.get("recommended_projects") or [])
                            if adaptive_projects_mode == "portfolio_quality":
                                from tailoring.portfolio_quality_v312b1 import improve_portfolio_fit_input
                                preview_projects_fit = improve_portfolio_fit_input(
                                    preview_projects_fit, mode="portfolio_quality", stage="caller"
                                )
                                pq = preview_projects_fit.get("portfolio_quality_selection") or {}
                                with st.expander("Portfolio quality — provisional project comparisons", expanded=True):
                                    st.caption("Projects are compared using saved JD-linked evidence and document-depth estimates. "
                                               "These are NOT independent native Job Match or one-page DOCX results. "
                                               "Only the chosen slate enters one normal Generate & Fit attempt.")
                                    st.write("Recommended projects: " + ", ".join(
                                        entry["label"] for entry in generated_project_pool
                                        if entry["key"] in set(pq.get("selected_project_ids") or [])))
                                    st.caption(f"{pq.get('candidate_count', 0)} temporary combinations evaluated; "
                                               f"{pq.get('hard_floor_candidate_count', 0)} retained all saved Required/Core project evidence; "
                                               f"{pq.get('one_bullet_selected', 0)} selected projects have only one drafted bullet.")
                                    if pq.get("top_candidates"):
                                        def _portfolio_candidate_ui_row(item):
                                            breakdown = item.get("score_breakdown") or {}
                                            factors = breakdown.get("factor_scores") or {}
                                            names = ", ".join(entry["label"] for entry in generated_project_pool
                                                if entry["key"] in set(item.get("selected_keys") or []))
                                            return {
                                                "Projects": names,
                                                "Weighted estimate": item.get("proxy_utility"),
                                                "JD relevance": factors.get("jd_relevance"),
                                                "New coverage": factors.get("complementary_evidence"),
                                                "Depth / evidence": factors.get("technical_depth_evidence_strength"),
                                                "Recency": factors.get("recency"),
                                                "Space efficiency": factors.get("space_efficiency"),
                                                "Required/Core losses": item.get("hard_required_core_lost"),
                                            }
                                        st.dataframe([_portfolio_candidate_ui_row(item)
                                            for item in pq["top_candidates"]], hide_index=True,
                                                   width="stretch")
                                        with st.expander("Reasons behind the provisional slate comparisons", expanded=False):
                                            st.caption(pq.get("weight_calibration") or "Provisional scoring factors.")
                                            for index, item in enumerate(pq["top_candidates"], start=1):
                                                breakdown = item.get("score_breakdown") or {}
                                                names = ", ".join(entry["label"] for entry in generated_project_pool
                                                    if entry["key"] in set(item.get("selected_keys") or []))
                                                st.markdown(f"**Comparison {index}: {names}**")
                                                for reason in item.get("selection_reasons") or []:
                                                    st.write("• " + str(reason))
                                                for project in breakdown.get("project_breakdown") or []:
                                                    st.caption(str(project.get("title") or "Project"))
                                                    for reason in project.get("reasons") or []:
                                                        st.write("  • " + str(reason))
                                    st.caption(pq.get("note") or "")
                            st.caption(
                                f"{count_projects_fit} of {len(generated_project_pool)} "
                                "previously generated projects enter one-page fitting. "
                                "No AI call and no new Job Match credit."
                            )
                            if len(generated_project_pool) < 5:
                                st.caption(
                                    "A fifth project cannot be added from this saved "
                                    "generation because its bullets were not generated."
                                )
                        except ValueError as project_selection_error:
                            adaptive_project_selection_valid = False
                            st.warning(str(project_selection_error))

                # Select from the saved Python-owned full evidence-backed skill ranking.
                # This runs locally at fitting, without repeating paid generation.
                adaptive_skills_mode = "legacy"
                adaptive_manual_keys = []
                adaptive_selection_valid = True
                with st.expander("Adaptive Skills selection (no AI calls)", expanded=True):
                    try:
                        skill_pool = (
                            supported_skill_options(skills_result)
                            if isinstance(skills_result, dict)
                            else []
                        )
                    except ValueError as adaptive_pool_error:
                        skill_pool = []
                        st.warning(
                            "Adaptive Skills unavailable for this draft: "
                            + str(adaptive_pool_error)
                        )
                    skills_selection_lock_reason = normal_fit_selection_lock_reason(
                        execution_active=phase9f_f_active,
                        normal_lifecycle=phase9f_f_normal_lifecycle,
                        addressable=bool(phase9f_f_section_scope.get("skills_addressable")),
                        fit_frozen=phase9f_f_fit_settings_locked,
                        workspace_edit_required=(workspace_edit_required or (not phase9f_f_active and bool(phase7_control.get("lock_skills")))),
                        legacy_section_locked=phase9e_skills_locked,
                    )
                    adaptive_controls_locked = bool(skills_selection_lock_reason)
                    if not skill_pool:
                        st.caption(
                            "This saved Skills draft has no full deterministic ranking. "
                            "Its existing Skills selection remains unchanged."
                        )
                    elif adaptive_controls_locked:
                        st.caption("Adaptive Skills unavailable: " + skills_selection_lock_reason + ". The saved generated content remains unchanged.")
                    else:
                        adaptive_choices = {
                            "Balanced (recommended)": "balanced",
                            "Preserve all supported": "preserve_supported",
                            "Full-pool optimized": "full_pool_optimized",
                            "JD-focused": "jd_focused",
                            "Manual": "manual",
                            "Keep generated selection (legacy)": "legacy",
                        }
                        saved_adaptive = str(fit_control_defaults.get(
                            "adaptive_skills_mode", "balanced"
                        ))
                        saved_label = next(
                            (label for label, value in adaptive_choices.items()
                             if value == saved_adaptive),
                            "Balanced (recommended)",
                        )
                        adaptive_label = _b214_settings_widget(st, current_application_id, "radio",
                            "Skills policy for this fitted résumé",
                            options=list(adaptive_choices),
                            index=list(adaptive_choices).index(saved_label),
                            key=f"adaptive_skills_mode_{current_application_id}",
                            disabled=adaptive_controls_locked,
                            help=(
                                "The saved evidence-backed ranking supplies the candidates. "
                                "Balanced weighs JD relevance and project evidence. Preserve all "
                                "keeps the supported pool available during fitting. JD-focused "
                                "prioritizes JD relevance. Manual sets exact input skills. "
                                "The Skills section lock protects it against fit changes."
                            ),
                        )
                        adaptive_skills_mode = adaptive_choices[adaptive_label]
                        if adaptive_skills_mode == "manual":
                            label_by_key = {
                                option["key"]: (
                                    f"{option['label']} ({option['category']})"
                                )
                                for option in skill_pool
                            }
                            default_manual = [
                                row.get("skill_key") or "".join(
                                    char.casefold() for char in str(row.get("skill", ""))
                                    if char.isalnum()
                                )
                                for row in skills_result.get("skill_priorities", [])
                                if isinstance(row, dict)
                            ]
                            default_manual = list(dict.fromkeys(
                                value for value in default_manual if value in label_by_key
                            ))
                            adaptive_manual_keys = _b214_settings_widget(st, current_application_id, "multiselect",
                                "Include these supported skills",
                                options=list(label_by_key),
                                default=[k for k in fit_control_defaults.get("adaptive_skill_keys", default_manual) if k in label_by_key],
                                format_func=lambda value: label_by_key[value],
                                key=f"adaptive_skills_manual_{current_application_id}",
                                disabled=adaptive_controls_locked,
                            )
                        try:
                            preview_project_cap = None
                            if phase9f_f_normal_lifecycle and phase9f_f_section_scope.get("projects_addressable"):
                                preview_project_cap = int(_b214_recorded["generation"].get("max_projects") or max_projects)
                            elif not phase9f_f_active and not (phase9e_projects_locked or phase7_control.get("lock_projects")):
                                if adaptive_projects_mode == "legacy":
                                    preview_project_cap = max_projects
                            adaptive_preview = apply_adaptive_skill_selection(
                                skills_result,
                                mode=adaptive_skills_mode,
                                selected_keys=adaptive_manual_keys,
                                fit_projects=preview_projects_fit,
                                fit_max_projects=preview_project_cap,
                                stable_analysis=report.get("stable_analysis"),
                                allow_skills_compaction=bool(st.session_state.get(
                                    f"allow_skills_compaction_{current_application_id}",
                                    fit_control_defaults.get("allow_skills_compaction", True),
                                )),
                            )
                        except ValueError as adaptive_error:
                            adaptive_selection_valid = False
                            st.warning(str(adaptive_error))
                        else:
                            preview_total = sum(
                                len(row.get("items") or [])
                                for row in adaptive_preview.get("skill_lines", [])
                                if isinstance(row, dict)
                            )
                            st.caption(
                                f"{preview_total} skills selected from {len(skill_pool)} "
                                "previously ranked candidates for fitting. "
                                "Selection is not a new Job Match score."
                            )
                            if adaptive_skills_mode == "full_pool_optimized":
                                selection = adaptive_preview["adaptive_fit_selection"]
                                st.caption(
                                    f'{selection["screened_skill_count"]} screened · '
                                    f'{selection["eligible_skill_count"]} eligible · '
                                    f'{len(selection["exclusion_reasons"])} equivalent Skill aliases excluded.'
                                )
                            if adaptive_skills_mode == "preserve_supported":
                                st.caption(
                                    "With Skills compaction enabled, remaining supported "
                                    "skills stay available for fit-time restoration."
                                )

                with st.expander("Fitting strategy", expanded=True):
                    if phase9f_f_active and phase9f_f_fit_settings_locked:
                        st.caption(
                            "The successful Phase 9F fitting attempt is frozen "
                            "with the materialized draft."
                        )
                    elif phase9f_f_active:
                        st.caption(
                            "These normal fitting controls will be captured by the "
                            "next explicit Build and Fit attempt."
                        )
                    project_header_layout_options = [
                        "Auto",
                        "Stacked",
                        "Inline",
                    ]
                    saved_project_header_layout = str(
                        fit_control_defaults.get(
                            "project_header_layout",
                            "stacked",
                        )
                    ).strip().lower()
                    project_header_layout_label = (
                        "Stacked"
                        if saved_project_header_layout == "stacked"
                        else "Inline"
                        if saved_project_header_layout == "inline"
                        else "Auto"
                    )
                    project_header_layout_label = _b214_settings_widget(st, current_application_id, "radio",
                        "Project header layout",
                        project_header_layout_options,
                        index=project_header_layout_options.index(
                            project_header_layout_label
                        ),
                        horizontal=True,
                        key=f"project_header_layout_{current_application_id}",
                        disabled=phase9f_f_fit_settings_locked,
                        help=(
                            "Auto starts with clearer stacked metadata. If that "
                            "causes page overflow, deterministic fitting tries "
                            "inline headers before removing résumé evidence. "
                            "Explicit Stacked or Inline is preserved."
                        ),
                    )
                    project_header_layout = (
                        "stacked"
                        if project_header_layout_label == "Stacked"
                        else "inline"
                        if project_header_layout_label == "Inline"
                        else "auto"
                    )

                    project_metadata_style_options = [
                        "Pipes",
                        "Parentheses (legacy)",
                    ]
                    saved_project_metadata_style = str(
                        fit_control_defaults.get(
                            "project_metadata_style",
                            "pipes",
                        )
                    ).strip().lower()
                    default_project_metadata_style_label = (
                        "Parentheses (legacy)"
                        if saved_project_metadata_style == "parentheses"
                        else "Pipes"
                    )
                    project_metadata_style_label = _b214_settings_widget(st, current_application_id, "radio",
                        "Project metadata style",
                        project_metadata_style_options,
                        index=project_metadata_style_options.index(
                            default_project_metadata_style_label
                        ),
                        horizontal=True,
                        key=f"project_metadata_style_{current_application_id}",
                        disabled=phase9f_f_fit_settings_locked,
                        help=(
                            "Pipes are the current default. Parentheses preserve "
                            "the older visual style. This changes rendering only; "
                            "canonical evidence is unchanged."
                        ),
                    )
                    project_metadata_style = (
                        "parentheses"
                        if project_metadata_style_label
                        == "Parentheses (legacy)"
                        else "pipes"
                    )

                    use_compact_before_delete = _b214_settings_widget(st, current_application_id, "checkbox",
                        "Compact project wording before deleting content",
                        value=bool(
                            fit_control_defaults.get(
                                "use_compact_before_delete",
                                True,
                            )
                        ),
                        key=(
                            "use_compact_before_delete_"
                            f"{current_application_id}"
                        ),
                        disabled=phase9f_f_fit_settings_locked,
                        help=(
                            "Only used when the full résumé exceeds one page. "
                            "The fitter tests truthful compact project bullets "
                            "before deleting a complete bullet."
                        ),
                    )

                    allow_bullet_fusion = _b214_settings_widget(st, current_application_id, "checkbox",
                        "Allow safe bullet fusion",
                        value=bool(
                            fit_control_defaults.get(
                                "allow_bullet_fusion",
                                True,
                            )
                        ),
                        key=(
                            "allow_bullet_fusion_"
                            f"{current_application_id}"
                        ),
                        disabled=phase9f_f_fit_settings_locked,
                        help=(
                            "When fitting needs more space, combine only closely "
                            "related adjacent project bullets that are unprotected, "
                            "share substantial JD evidence, remain readable, and "
                            "preserve their evidence metadata. Enabled by default."
                        ),
                    )

                    prefer_balanced_bullets = _b214_settings_widget(st, current_application_id, "checkbox",
                        "Balance project bullets during deletion",
                        value=bool(
                            fit_control_defaults.get(
                                "prefer_balanced_bullets",
                                False,
                            )
                        ),
                        key=(
                            "prefer_balanced_bullets_"
                            f"{current_application_id}"
                        ),
                        disabled=phase9f_f_fit_settings_locked,
                        help=(
                            "Only affects complete-bullet deletion. Projects with "
                            "more bullets are reduced first, then relevance is used "
                            "as a tie-breaker."
                        ),
                    )

                    allow_skills_compaction = _b214_settings_widget(st, current_application_id, "checkbox",
                        "Allow removal of low-priority Skills",
                        value=bool(
                            fit_control_defaults.get(
                                "allow_skills_compaction",
                                True,
                            )
                        ),
                        key=(
                            "allow_skills_compaction_"
                            f"{current_application_id}"
                        ),
                        disabled=phase9f_f_fit_settings_locked,
                        help=(
                            "The fitter may temporarily remove supported but "
                            "low-priority Skills when their rendered space saving "
                            "is better than reducing project evidence."
                        ),
                    )
                    review_joint_skills = False
                    joint_optimization_effort = "fast"
                    joint_search_controls = {}
                    if phase9f_f_normal_lifecycle:
                        from tailoring.b228h_settings import CUSTOM_MAXIMUM, EFFORTS, joint_budget

                        saved_joint_effort = fit_control_defaults.get("joint_optimization_effort", "fast")
                        joint_controls_disabled = (phase9f_f_fit_settings_locked or not allow_skills_compaction
                                                   or adaptive_projects_mode == "manual"
                                                   or adaptive_skills_mode == "manual")
                        joint_optimization_effort = _b214_settings_widget(
                            st, current_application_id, "selectbox",
                            "Joint Skills and Projects optimization effort", list(EFFORTS),
                            index=EFFORTS.index(saved_joint_effort) if saved_joint_effort in EFFORTS else 0,
                            format_func=str.title,
                            key=f"b228_joint_effort_{current_application_id}",
                            disabled=joint_controls_disabled,
                            help="The search uses frozen evidence and can select a verified one-page challenger for the draft.",
                        )
                        if joint_optimization_effort == "fast":
                            st.caption("Fast uses the normal fit with zero additional live joint renders.")
                            if adaptive_projects_mode == "portfolio_quality":
                                review_joint_skills = _b214_settings_widget(st, current_application_id, "checkbox",
                                    "Review a joint Skills and Projects challenger",
                                    value=bool(fit_control_defaults.get("review_joint_skill_bullet_refinement")),
                                    key=f"review_joint_skill_bullet_refinement_{current_application_id}",
                                    disabled=joint_controls_disabled,
                                    help="Separate review-only comparison with up to three native requests.",
                                )
                        else:
                            required_complete = (joint_optimization_effort in {"extended", "custom"}
                                                 or adaptive_skills_mode == "full_pool_optimized")
                            complete = _b214_settings_widget(
                                st, current_application_id, "checkbox",
                                "Screen the complete eligible evidence pool",
                                value=required_complete or fit_control_defaults.get("joint_screening_mode") == "complete",
                                key=f"b228_joint_complete_{current_application_id}",
                                disabled=joint_controls_disabled or required_complete,
                            ) or required_complete
                            custom_limit = None
                            if joint_optimization_effort == "custom":
                                custom_limit = int(_b214_settings_widget(
                                    st, current_application_id, "number_input", "Maximum challenger requests",
                                    min_value=1, max_value=CUSTOM_MAXIMUM, step=1,
                                    value=int(fit_control_defaults.get("joint_custom_render_limit", 30)),
                                    key=f"b228_joint_custom_limit_{current_application_id}",
                                    disabled=joint_controls_disabled,
                                ))
                                joint_search_controls["joint_custom_render_limit"] = custom_limit
                            initial, maximum, time_limit = joint_budget(
                                joint_optimization_effort, complete=complete, custom_limit=custom_limit
                            )
                            if complete:
                                joint_search_controls["joint_screening_mode"] = "complete"
                                st.caption(f"Complete pool · {initial} initial requests · up to {maximum} requests "
                                           f"or {time_limit // 60} min {time_limit % 60:02d} sec. "
                                           "Search continues while promising candidates remain.")
                            else:
                                st.caption(f"Saved shortlist · up to {maximum} requests. "
                                           "Search can stop after two rounds without a verified improvement.")
                        if joint_controls_disabled and not phase9f_f_fit_settings_locked:
                            st.caption("Joint search requires automatic Projects and Skills selection and Skills compaction.")
                        latest_attempt = st.session_state.get(f"optimizer_latest_attempt_{current_application_id}") or {}
                        latest_fit = latest_attempt.get("fit") or st.session_state.get(tailored_fit_result_key) or {}
                        if latest_attempt.get("generation_id"):
                            active_id = latest_attempt["active_generation_id"]
                            tried_id = latest_attempt["generation_id"]
                            st.caption(f"Latest optimization draft {str(tried_id)[:8]} · "
                                       f"Active after optimization {str(active_id)[:8]}")
                        previous_render_cache = latest_fit.get("b230_native_render_cache") or {}
                        if previous_render_cache:
                            st.caption(
                                f"Last persistent render cache · {previous_render_cache.get('hits', 0)} PDF conversions reused · "
                                f"{previous_render_cache.get('misses', 0)} misses · "
                                f"{previous_render_cache.get('stores', 0)} stored · "
                                f"{previous_render_cache.get('bypassed', 0)} bypassed · "
                                f"{previous_render_cache.get('errors', 0)} cache errors. "
                                "Search and document verification still run normally."
                            )
                            if previous_render_cache.get("layout_hits"):
                                st.caption(f'{previous_render_cache["layout_hits"]} saved layout measurements reused')
                            if previous_render_cache.get("lookup_version"):
                                st.caption(
                                    "Saved native-render receipt · "
                                    f"{previous_render_cache.get('same_application_hits', 0)} same-application hits · "
                                    f"{previous_render_cache.get('cross_application_hits', 0)} cross-application hits · "
                                    f"Cross-application reuse {'enabled' if previous_render_cache.get('cross_application_enabled') else 'disabled'} for that run."
                                )
                                _sources = previous_render_cache.get("cross_application_source_ids") or {}
                                if _sources:
                                    st.caption("Reused from: " + ", ".join(f"App {k}: {v}" for k, v in sorted(_sources.items())))
                                for _label, _field in (("Miss reasons", "miss_reasons"),
                                                       ("Bypass reasons", "bypass_reasons"),
                                                       ("Invalid entries", "invalid_entries")):
                                    _counts = previous_render_cache.get(_field) or {}
                                    if _counts:
                                        st.caption(_label + ": " + ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in sorted(_counts.items())))
                            else:
                                st.caption("Historical B2.30a receipt; cross-application diagnostics not recorded.")
                            st.caption("Whole-fit reuse can restore an older receipt without running native conversion again.")
                        previous_joint = latest_fit.get("b228_live_joint") or {}
                        warm = latest_fit.get("optimizer_warm_start") or {}
                        if warm:
                            st.caption(f'Warm start from {str(warm["source_generation_id"])[:8]} · '
                                       f'verified Job Match {warm["verified_score"]}/100')
                        skill_diagnostics = latest_fit.get("optimizer_skill_diagnostics") or {}
                        if skill_diagnostics:
                            st.caption(
                                f'{skill_diagnostics["available"]} Skills available · '
                                f'{skill_diagnostics["eligible"]} eligible · '
                                f'{skill_diagnostics["screened"]} screened · '
                                f'{skill_diagnostics["initial"]} initially selected · '
                                f'{skill_diagnostics["printed"]} printed'
                            )
                            if skill_diagnostics["exclusions"]:
                                with st.expander("Skill exclusions"):
                                    st.dataframe(skill_diagnostics["exclusions"], hide_index=True)

                        if previous_joint:
                            campaign = previous_joint.get("campaign") or {}
                            counts = [f'{previous_joint.get("render_requests", 0)} challenger requests']
                            if campaign.get("screening_mode") == "complete":
                                counts.extend([f'{campaign.get("cheap_evaluation_count", 0)} candidates screened',
                                               f'{campaign.get("challenger_native_verifications", 0)} verified'])
                            reason = campaign.get("stop_reason") or previous_joint.get("reason") or ""
                            st.caption("Last joint optimization · " + " · ".join([*counts, reason.replace("_", " ")]))
                            if "checkpoint_restored" in campaign:
                                st.caption(
                                    f'{"Checkpoint restored" if campaign["checkpoint_restored"] else "New search"} · '
                                    f'{campaign["persisted_candidates_reused"]} previous outcomes reused · '
                                    f'{campaign["overflow_candidates_avoided"]} known overflows avoided · '
                                    f'{campaign["screening_seconds"]:.2f}s screening · '
                                    f'{campaign["render_seconds"]:.2f}s rendering · '
                                    f'{campaign["verification_seconds"]:.2f}s verification'
                                )

                    page_density_options = [
                        "Fit only",
                        "Balanced",
                        "Maximize relevant content",
                    ]
                    saved_page_density = str(
                        fit_control_defaults.get(
                            "page_density_mode",
                            "maximize",
                        )
                    ).strip().lower()
                    if saved_page_density == "none":
                        default_page_density_label = "Fit only"
                    elif saved_page_density == "maximize":
                        default_page_density_label = "Maximize relevant content"
                    else:
                        default_page_density_label = "Balanced"

                    page_density_label = _b214_settings_widget(st, current_application_id, "radio",
                        "Page density",
                        page_density_options,
                        index=page_density_options.index(
                            default_page_density_label
                        ),
                        horizontal=True,
                        key=f"page_density_mode_{current_application_id}",
                        disabled=phase9f_f_fit_settings_locked,
                        help=(
                            "Fit only reaches one page and then stops; it does not restore "
                            "content just to fill spare space. Balanced restores the "
                            "strongest removed content up to about 92% page fill. "
                            "Maximize relevant content restores more truthful content "
                            "up to about 97%. If the full generated version already "
                            "fits on one page, all three modes keep it unchanged."
                        ),
                    )
                    page_density_mode = (
                        "none"
                        if page_density_label == "Fit only"
                        else "maximize"
                        if page_density_label == "Maximize relevant content"
                        else "balanced"
                    )

                    allow_margin_compaction = _b214_settings_widget(st, current_application_id, "checkbox",
                        "Allow safe margin compaction before deleting content",
                        value=bool(
                            fit_control_defaults.get(
                                "allow_margin_compaction",
                                False,
                            )
                        ),
                        key=(
                            "allow_margin_compaction_"
                            f"{current_application_id}"
                        ),
                        disabled=phase9f_f_fit_settings_locked,
                        help=(
                            "If the full résumé exceeds one page, the fitter may "
                            "reduce larger source margins in conservative steps before "
                            "removing project bullets or Skills. It never expands a "
                            "margin and never reduces any margin below 0.50 in."
                        ),
                    )

                    st.caption(
                        "These options apply only when generating and fitting the "
                        "DOCX. Changing them does not regenerate Projects or Skills."
                    )

                with st.expander("Spacing options", expanded=False):
                    spacing_mode_options = [
                        "Preserve original template spacing",
                        "Paragraph spacing",
                        "Blank line",
                    ]
                    saved_spacing_mode = str(
                        fit_control_defaults.get(
                            "spacing_mode",
                            "source_template",
                        )
                    ).strip().lower()
                    default_spacing_mode_label = (
                        "Blank line"
                        if saved_spacing_mode == "blank_line"
                        else "Paragraph spacing"
                        if saved_spacing_mode == "paragraph_spacing"
                        else "Preserve original template spacing"
                    )

                    spacing_mode_label = _b214_settings_widget(st, current_application_id, "radio",
                        "Spacing mode",
                        spacing_mode_options,
                        index=spacing_mode_options.index(
                            default_spacing_mode_label
                        ),
                        horizontal=True,
                        key=f"spacing_mode_{current_application_id}",
                        disabled=phase9f_f_fit_settings_locked,
                        help=(
                            "Preserve original uses copied source project paragraph "
                            "styles without adding spacing. It does not reproduce "
                            "every original inter-project gap when content is reordered. "
                            "Paragraph spacing adds a chosen value; Blank line "
                            "inserts empty paragraphs."
                        ),
                    )

                    spacing_mode = (
                        "source_template"
                        if spacing_mode_label == "Preserve original template spacing"
                        else "blank_line"
                        if spacing_mode_label == "Blank line"
                        else "paragraph_spacing"
                    )

                    add_spacing_before_first_project = _b214_settings_widget(st, current_application_id, "checkbox",
                        "Add spacing before the first project too",
                        value=bool(
                            fit_control_defaults.get(
                                "add_spacing_before_first_project",
                                False,
                            )
                        ),
                        key=f"spacing_before_first_project_{current_application_id}",
                        disabled=(
                            phase9f_f_fit_settings_locked
                            or spacing_mode == "source_template"
                        ),
                    )
                    if spacing_mode == "source_template":
                        add_spacing_before_first_project = False
                        project_spacing_pt = 0.0
                        after_projects_spacing_pt = 0.0
                        blank_lines_between_projects = 0
                        blank_lines_after_projects = 0
                        st.caption(
                            "Uses the saved DOCX's project title/bullet paragraph "
                            "styles without adding extra spacing. Section content "
                            "is still regenerated; inspect the fitted DOCX."
                        )
                    elif spacing_mode == "paragraph_spacing":
                        project_spacing_pt = _b214_settings_widget(st, current_application_id, "number_input",
                            "Spacing before each next project (pt)",
                            min_value=0.0,
                            max_value=20.0,
                            value=float(
                                fit_control_defaults.get(
                                    "project_spacing_pt",
                                    10,
                                )
                            ),
                            step=0.5,
                            format="%.1f",
                            key=f"project_spacing_pt_{current_application_id}",
                            disabled=phase9f_f_fit_settings_locked,
                        )
                        after_projects_spacing_pt = _b214_settings_widget(st, current_application_id, "number_input",
                            "Spacing after final project / before Skills (pt)",
                            min_value=0.0,
                            max_value=20.0,
                            value=float(
                                fit_control_defaults.get(
                                    "after_projects_spacing_pt",
                                    10,
                                )
                            ),
                            step=0.5,
                            format="%.1f",
                            key=f"after_projects_spacing_pt_{current_application_id}",
                            disabled=phase9f_f_fit_settings_locked,
                        )
                        blank_lines_between_projects = 0
                        blank_lines_after_projects = 0
                    else:
                        blank_lines_between_projects = _b214_settings_widget(st, current_application_id, "number_input",
                            "Blank lines before each project",
                            min_value=0,
                            max_value=3,
                            value=int(
                                fit_control_defaults.get(
                                    "blank_lines_between_projects",
                                    1,
                                )
                            ),
                            step=1,
                            key=f"blank_lines_between_projects_{current_application_id}",
                            disabled=phase9f_f_fit_settings_locked,
                        )
                        blank_lines_after_projects = _b214_settings_widget(st, current_application_id, "number_input",
                            "Blank lines after final project / before Skills",
                            min_value=0,
                            max_value=3,
                            value=int(
                                fit_control_defaults.get(
                                    "blank_lines_after_projects",
                                    1,
                                )
                            ),
                            step=1,
                            key=f"blank_lines_after_projects_{current_application_id}",
                            disabled=phase9f_f_fit_settings_locked,
                        )
                        project_spacing_pt = 0.0
                        after_projects_spacing_pt = 0.0
                    st.caption(
                        "Changing spacing only affects DOCX formatting. "
                        "You can regenerate the DOCX without re-tailoring "
                        "the projects or skills."
                    )

                st.subheader("Fitting and saved results", anchor="fitting-and-saved-results")
                section_navigation.add("fitting-and-saved-results", "Generate & Fit")
                st.info(
                    "Step 3 — Generate & Fit uses the current application draft. "
                    "If you want to improve grounded project bullets, use Step 2 above and Apply "
                    "the changes first. Bullet tailoring is optional; Generate & Fit will not "
                    "silently create or apply bullet rewrites."
                )

                # Select the after-fit optimizer before the action it controls.
                # mark_fit_request snapshots this value on each successful fit.
                from tailoring.phase9f_automatic_bestof_v30_ui import render_optimizer_mode_selector
                render_optimizer_mode_selector(st, int(current_application_id))
                _b214_persist(st, current_application_id)
                with st.expander("Advanced cache controls", expanded=False):
                    bypass_key = f"fit_bypass_evidence_cache_{current_application_id}"
                    bypass_reset_key = f"{bypass_key}_consumed"
                    if st.session_state.pop(bypass_reset_key, False):
                        st.session_state[bypass_key] = False
                    bypass_evidence_cache = st.checkbox(
                        "Bypass persistent Evidence Intelligence for the next fit",
                        key=bypass_key,
                        disabled=not phase9f_f_normal_lifecycle,
                        help="Applies if this action runs a new fit. Native rendering and search checkpoint policies remain independent.",
                    )

                # B1.2: transparent, application-local Step 3 execution receipt.
                # The receipt lives only in Streamlit session state, never in DB.
                v312b12_fit_trace_key = f"v312b12_fit_dispatch_{current_application_id}"
                v312b12_fit_blockers = [
                    reason for reason, blocked in (
                        ("Phase 9E not ready", not phase9e_ready),
                        ("Workspace requires edit draft", workspace_edit_required),
                        ("Section scope has unapplied changes", update_scope_dirty),
                        ("Phase 9F execution blocked", phase9f_f_blocked),
                        ("Phase 9F legacy fitting settings locked", phase9f_f_fit_settings_locked),
                        ("Adaptive skills selection invalid", not adaptive_selection_valid),
                        ("Adaptive projects selection invalid", not adaptive_project_selection_valid),
                    ) if blocked
                ]
                # Passive preflight: never prepare, migrate or rebind a historical generation here.
                if phase9f_f_active and phase9f_f_normal_lifecycle:
                    from database.phase9f_tailoring_execution_manager import (
                        normal_fit_preflight, read_normal_generation_for_inspection,
                    )
                    try:
                        selected_id = str(st.session_state.get(tailored_generation_id_key) or "")
                        selected = read_normal_generation_for_inspection(current_application_id, selected_id)
                        preflight = normal_fit_preflight(execution=phase9f_f_execution, generation=selected)
                        recovery_lineage=((selected or {}).get("generation_settings") or {}).get("generation_recovery")
                        if preflight["ready"] and isinstance(recovery_lineage,dict):
                            st.caption("Authenticated recovery from historical generation " + str(recovery_lineage.get("historical_generation_id") or "")[:12] + ". Current draft " + selected_id[:12] + ".")
                        if not preflight["ready"]:
                            v312b12_fit_blockers.append("Generation context: " + "; ".join(preflight["reasons"]))
                            st.warning("Selected generation cannot be fitted in the current context. Inspect compatibility and recover an authenticated draft, or explicitly generate Projects and Skills after reviewing the current scope. Historical drafts are preserved.")
                            if selected_id:
                                from tailoring.phase9f_generation_recovery_ui import render_recovery
                                render_recovery(st, int(current_application_id), selected_id)
                    except Exception as exc:
                        v312b12_fit_blockers.append("Generation preflight unavailable: " + type(exc).__name__)
                if v312b12_fit_blockers:
                    st.caption("Generate & Fit unavailable: " + "; ".join(v312b12_fit_blockers))
                v312b12_previous = st.session_state.get(v312b12_fit_trace_key)
                if isinstance(v312b12_previous, dict):
                    st.info(
                        "Last Generate & Fit: " + str(v312b12_previous.get("status", "unknown"))
                        + " | route=" + str(v312b12_previous.get("route", "unknown"))
                        + " | mode=" + str(v312b12_previous.get("mode", "unknown"))
                        + " | requested=" + str(v312b12_previous.get("submitted_generation_id", ""))
                        + " | result=" + str(v312b12_previous.get("result_generation_id", ""))
                        + " | requested optimizer=" + str(v312b12_previous.get("requested_optimizer", "not recorded"))
                        + " | cache=" + str(v312b12_previous.get("cache_status", ""))
                        + " | policy=" + str(v312b12_previous.get("render_policy", ""))
                        + " | B1 audit=" + str(v312b12_previous.get("b1_audit_present", ""))
                        + (" | message=" + str(v312b12_previous.get("message", ""))
                           if v312b12_previous.get("message") else "")
                    )
                # B1.7: the last result survives the Streamlit rerun (session only).
                v312b17_last_key = f"v312b17_generate_fit_{current_application_id}"
                v312b17_last = st.session_state.get(v312b17_last_key)
                if isinstance(v312b17_last, dict) and v312b17_last.get("status") in ("completed", "failed"):
                    st.caption(
                        "Last Generate & Fit: " + str(v312b17_last.get("status"))
                        + " | normal Phase 9F | "
                        + str(v312b17_last.get("elapsed_seconds", "?")) + "s"
                        + (" | restored generation=" + str(v312b17_last.get("generation_id", ""))
                           if v312b17_last.get("generation_id") else "")
                        + (" | " + str(v312b17_last.get("message"))
                           if v312b17_last.get("message") else "")
                    )
                if st.button(
                    "Generate and Fit Tailored Resume DOCX",
                    type="primary",
                    width="stretch",
                    key=f"generate_docx_{current_application_id}",
                    disabled=(
                        bool(v312b12_fit_blockers)
                        or not phase9e_ready
                        or workspace_edit_required
                        or update_scope_dirty
                        or phase9f_f_blocked
                        or phase9f_f_fit_settings_locked
                        or not adaptive_selection_valid
                        or not adaptive_project_selection_valid
                    ),
                ):
                    # Capture the click before any fitting/restoration can alter widget state.
                    if bypass_evidence_cache:
                        st.session_state[bypass_reset_key] = True
                    from tailoring.phase9f_automatic_bestof_v30_ui import configured_mode
                    _b214_requested_optimizer = configured_mode(st, int(current_application_id))
                    # This point runs only on an actual button-click event.
                    st.session_state[v312b12_fit_trace_key] = {
                        "status": "clicked",
                        "route": (
                            "normal_phase9f" if phase9f_f_active and phase9f_f_normal_lifecycle
                            else "legacy_phase9f" if phase9f_f_active else "ordinary_fit"
                        ),
                        "mode": str(adaptive_projects_mode),
                        "requested_optimizer": _b214_requested_optimizer,
                        "submitted_generation_id": str(
                            st.session_state.get(tailored_generation_id_key) or ""
                        ),
                    }
                    # B1.7: progress is attached to this click, never a background fit.
                    v312b17_progress_status = None
                    v312b17_progress_started = None
                    try:
                        if phase9f_f_active:
                            if phase9f_f_normal_lifecycle:
                                current_generation_id = str(
                                    st.session_state.get(
                                        tailored_generation_id_key
                                    )
                                    or ""
                                )
                                if not current_generation_id:
                                    raise ValueError(
                                        "Load a completed normal generation before "
                                        "running Build and Fit."
                                    )
                                st.session_state[v312b12_fit_trace_key]["status"] = "dispatched_to_normal_fit"
                                st.session_state[v312b12_fit_trace_key]["submitted_generation_id"] = current_generation_id
                                # B1.7: do not claim percentage or hidden render-stage progress.
                                import time as v312b17_time
                                import inspect as v312b17_inspect
                                v312b17_progress_started = v312b17_time.perf_counter()
                                st.session_state[v312b17_last_key] = {"status": "running"}
                                v312b17_progress_status = st.status(
                                    "Generating and fitting your resume", state="running", expanded=True
                                )
                                v312b17_progress_status.write("1/3  Input validated and generation selected")
                                v312b17_progress_status.write(
                                    "2/3  Building, fitting and checking the one-page DOCX; "
                                    "Word/PDF conversions may take several minutes"
                                )
                                v312b17_spinner_options = (
                                    {"show_time": True}
                                    if "show_time" in v312b17_inspect.signature(st.spinner).parameters
                                    else {}
                                )
                                with v312b17_progress_status:
                                    with st.spinner(
                                        "One-page fitting and document verification are running...",
                                        **v312b17_spinner_options,
                                    ):
                                        normal_fit = run_phase9f_normal_fit(
                                            application_id=int(current_application_id),
                                            generation_id=current_generation_id,
                                            **({"bypass_evidence_cache": True} if bypass_evidence_cache else {}),
                                            **({"joint_progress": v312b17_progress_status.write} if joint_optimization_effort != "fast" else {}),
                                            fit_settings={
                                                "use_compact_before_delete": use_compact_before_delete,
                                                "allow_bullet_fusion": allow_bullet_fusion,
                                                "prefer_balanced_bullets": prefer_balanced_bullets,
                                                "allow_skills_compaction": allow_skills_compaction,
                                                "review_joint_skill_bullet_refinement": review_joint_skills,
                                                **({"joint_optimization_effort": joint_optimization_effort} if joint_optimization_effort != "fast" else {}),
                                                **joint_search_controls,
                                                "adaptive_skills_mode": adaptive_skills_mode,
                                                "adaptive_skill_keys": adaptive_manual_keys,
                                                **({
                                                    "adaptive_projects_mode": adaptive_projects_mode,
                                                    "adaptive_project_keys": adaptive_project_keys,
                                                } if adaptive_projects_mode != "legacy" else {}),
                                                "page_density_mode": page_density_mode,
                                                "allow_margin_compaction": allow_margin_compaction,
                                                "project_header_layout": project_header_layout,
                                                "project_metadata_style": project_metadata_style,
                                                "spacing_mode": spacing_mode,
                                                "add_spacing_before_first_project": add_spacing_before_first_project,
                                                "project_spacing_pt": project_spacing_pt,
                                                "after_projects_spacing_pt": after_projects_spacing_pt,
                                                "blank_lines_between_projects": blank_lines_between_projects,
                                                "blank_lines_after_projects": blank_lines_after_projects,
                                            },
                                        )
                                v312b17_progress_status.write(
                                    "2/3  Fitting returned; restoring the saved draft"
                                )
                                generation = normal_fit["generation"]
                                attempted_fit = normal_fit.get("attempted_fit_result")
                                if attempted_fit:
                                    st.session_state[f"optimizer_latest_attempt_{current_application_id}"] = {
                                        "fit": attempted_fit,
                                        "generation_id": normal_fit.get("new_draft_generation_id") or generation.get("generation_id"),
                                        "active_generation_id": generation.get("generation_id"),
                                    }
                                # Record the native fit handler response BEFORE any
                                # other downstream action or st.rerun can fail.
                                v312b12_fit_result = generation.get("fit_result") or {}
                                v312b12_lifecycle = (
                                    (generation.get("generation_settings") or {})
                                    .get("phase9f_f_normal_lifecycle") or {}
                                )
                                v312b12_fit_state = v312b12_lifecycle.get("fit") or {}
                                v312b12_phase8 = normal_fit.get("phase8_verification") or {}
                                v312b12_phase8_key = (
                                    f"phase8_auto_failure_{int(current_application_id)}_"
                                    f"{generation.get('generation_id') or ''}"
                                )
                                if v312b12_phase8.get("status") == "verified":
                                    st.session_state.pop(v312b12_phase8_key, None)
                                else:
                                    st.session_state[v312b12_phase8_key] = str(
                                        v312b12_phase8.get("reason")
                                        or "Phase 8 did not produce a current receipt."
                                    )
                                st.session_state[v312b12_fit_trace_key].update({
                                    "status": "normal_fit_returned",
                                    "result_generation_id": str(generation.get("generation_id") or ""),
                                    "cache_status": str(normal_fit.get("cache_status") or ""),
                                    "phase8_status": str(v312b12_phase8.get("status") or "unavailable"),
                                    "render_policy": str(v312b12_fit_state.get("render_policy_version") or ""),
                                    "b1_audit_present": bool(v312b12_fit_result.get("portfolio_quality_b1_final_audit")),
                                })
                                restore_generation_to_session(
                                    current_application_id,
                                    generation,
                                )
                                # One automatic actual-DOCX A/B trial after the
                                # existing explicit Build and Fit action.
                                if (v312b12_fit_result.get("fit_one_page") is True
                                        and not v312b12_fit_result.get("retained_selected_base")):
                                    from tailoring.phase9f_automatic_bestof_v30_ui import mark_fit_request
                                    mark_fit_request(st, int(current_application_id), generation.get("generation_id"), requested_mode=_b214_requested_optimizer)
                                # Mark complete only after the generation was restored and
                                # any existing optional best-of request was registered.
                                v312b17_elapsed = round(
                                    v312b17_time.perf_counter() - v312b17_progress_started, 2
                                )
                                phase8_ready = v312b12_phase8.get("status") == "verified"
                                v312b17_progress_status.write(
                                    "3/3  Generation restored; current Phase 8 receipt is ready"
                                    if phase8_ready else
                                    "3/3  Fitted generation restored; Phase 8 needs recovery"
                                )
                                v312b17_progress_status.update(
                                    label=("Generate & Fit completed" if phase8_ready
                                           else "Fit saved — Phase 8 needs recovery"),
                                    state="complete", expanded=False
                                )
                                st.session_state[v312b17_last_key] = {
                                    "status": "completed",
                                    "elapsed_seconds": v312b17_elapsed,
                                    "generation_id": str(generation.get("generation_id") or ""),
                                    "cache_status": str(normal_fit.get("cache_status") or ""),
                                    "phase8_status": str(v312b12_phase8.get("status") or "unavailable"),
                                }
                                st.session_state[f"phase7_flash_{current_application_id}"] = (
                                    "Built or restored the exact deterministic fit and completed current Phase 8 verification. "
                                    "Changed fit settings create a separate fitted draft."
                                    if phase8_ready else
                                    "The fitted résumé was saved, but automatic Phase 8 verification failed. "
                                    "The document is preserved; review the Phase 8 panel for the failure and recovery action."
                                )
                                st.rerun()
                            phase9f_fit = run_phase9f_tailoring_fit(
                                application_id=int(current_application_id),
                                fit_settings={
                                    "use_compact_before_delete": use_compact_before_delete,
                                    "prefer_balanced_bullets": prefer_balanced_bullets,
                                    "allow_skills_compaction": allow_skills_compaction,
                                    "page_density_mode": page_density_mode,
                                    "allow_margin_compaction": allow_margin_compaction,
                                    "project_header_layout": project_header_layout,
                                    "project_metadata_style": project_metadata_style,
                                    "spacing_mode": spacing_mode,
                                    "add_spacing_before_first_project": add_spacing_before_first_project,
                                    "project_spacing_pt": project_spacing_pt,
                                    "after_projects_spacing_pt": after_projects_spacing_pt,
                                    "blank_lines_between_projects": blank_lines_between_projects,
                                    "blank_lines_after_projects": blank_lines_after_projects,
                                },
                            )
                            phase9f_updated = phase9f_fit.get("execution") or {}
                            if phase9f_updated.get("status") == "blocked":
                                st.warning(
                                    "The frozen scope did not create a semantic "
                                    "content change. No draft was created."
                                )
                                st.stop()
                            generation_id = str(
                                phase9f_updated.get("generation_id") or ""
                            )
                            if not generation_id:
                                raise ValueError(
                                    "Build and Fit did not materialize the exact "
                                    "Phase 9F application draft."
                                )
                            generation = get_tailoring_generation(
                                current_application_id,
                                generation_id,
                            )
                            if not isinstance(generation, dict):
                                raise ValueError(
                                    "The fitted Phase 9F application draft could "
                                    "not be restored into the normal preview and "
                                    "approval workflow."
                                )
                            restore_generation_to_session(
                                current_application_id,
                                generation,
                            )
                            if (generation.get("fit_result") or {}).get("fit_one_page") is True:
                                from tailoring.phase9f_automatic_bestof_v30_ui import mark_fit_request
                                mark_fit_request(st, int(current_application_id), generation.get("generation_id"), requested_mode=_b214_requested_optimizer)
                            st.session_state[f"phase7_flash_{current_application_id}"] = (
                                "Built the deterministic fitted draft. Preview and "
                                "approval remain in the normal Application Session "
                                "workflow."
                            )
                            st.rerun()
                        phase7_control = get_application_generation_control(
                            current_application_id
                        )
                        if phase9e_enforced:
                            phase7_control = constrain_generation_control_to_phase9e(
                                phase7_control,
                                phase9e_binding,
                            )
                        fit_lock_projects = bool(
                            phase7_control.get("lock_projects")
                        ) or phase9e_projects_locked
                        fit_lock_skills = bool(
                            phase7_control.get("lock_skills")
                        ) or phase9e_skills_locked
                        projects_for_fit, skills_for_fit = resolve_locked_sections(
                            proposed_projects=project_result,
                            proposed_skills=skills_result,
                            approved_generation=phase7_control.get(
                                "approved_generation"
                            ),
                            lock_projects=fit_lock_projects,
                            lock_skills=fit_lock_skills,
                        )
                        # Fit-only recomposition; never changes the frozen model output.
                        if not fit_lock_projects:
                            projects_for_fit = apply_adaptive_project_selection(
                                projects_for_fit,
                                mode=adaptive_projects_mode,
                                selected_keys=adaptive_project_keys,
                                resume_profile=(report.get("resume_profile") or {}) if isinstance(report, dict) else {},
                                skills=skills_result or {},
                                analysis=(report.get("stable_analysis") or {}) if isinstance(report, dict) else {},
                            )
                        fit_effective_max_projects = (
                            len(projects_for_fit.get("recommended_projects") or [])
                            if projects_for_fit and not fit_lock_projects
                            and adaptive_projects_mode != "legacy"
                            else max_projects
                        )
                        # V3.12-B1: improve the ACTUAL Portfolio fit inputs.
                        # Balanced and other policies retain their original path.
                        if adaptive_projects_mode == "portfolio_quality" and not fit_lock_projects:
                            from tailoring.portfolio_quality_v312b1 import improve_portfolio_fit_input
                            projects_for_fit = improve_portfolio_fit_input(
                                projects_for_fit, mode="portfolio_quality", stage="caller"
                            )
                        if not fit_lock_skills:
                            skills_for_fit = apply_adaptive_skill_selection(
                                skills_for_fit,
                                mode=adaptive_skills_mode,
                                selected_keys=adaptive_manual_keys,
                                fit_projects=projects_for_fit,
                                fit_max_projects=None if fit_lock_projects else fit_effective_max_projects,
                                stable_analysis=report.get("stable_analysis"),
                                allow_skills_compaction=allow_skills_compaction,
                            )

                        fit_max_bullets_per_project = (
                            resolve_effective_fitting_bullet_ceiling(
                                projects_for_fit,
                                configured_max_bullets_per_project=(
                                    max_bullets
                                ),
                            )
                        )
                        fit_bullet_allocation_mode = (
                            resolve_fitting_bullet_allocation_mode(
                                projects_for_fit,
                                fallback_mode=bullet_allocation_mode,
                            )
                        )

                        # Keep the draft record consistent with the exact content
                        # sent to the fitter after approved-section lock resolution.
                        st.session_state[tailored_projects_key] = projects_for_fit
                        st.session_state[tailored_skills_key] = skills_for_fit
                        current_generation_id = str(
                            st.session_state.get(
                                tailored_generation_id_key
                            )
                            or ""
                        )
                        if not current_generation_id:
                            current_generation_id = uuid.uuid4().hex
                            st.session_state[
                                tailored_generation_id_key
                            ] = current_generation_id
                            _persist_current_tailoring_state(
                                application_id=current_application_id,
                                generation_id=current_generation_id,
                                generation_kind="fit_only",
                            )
                        mutable_generation = ensure_mutable_tailoring_generation(
                            application_id=current_application_id,
                            generation_id=current_generation_id,
                        )
                        mutable_generation_id = str(
                            mutable_generation["generation_id"]
                        )
                        st.session_state[
                            tailored_generation_id_key
                        ] = mutable_generation_id

                        fit_result = generate_tailored_resume_copy_fit_one_page(
                            saved_resume_docx_path=saved_resume_docx_path,
                            tailored_projects=projects_for_fit,
                            tailored_skills=skills_for_fit,
                            application_id=current_application_id,
                            max_projects=fit_effective_max_projects,
                            max_bullets_per_project=fit_max_bullets_per_project,
                            spacing_mode=spacing_mode,
                            project_spacing_pt=project_spacing_pt,
                            after_projects_spacing_pt=after_projects_spacing_pt,
                            blank_lines_between_projects=blank_lines_between_projects,
                            blank_lines_after_projects=blank_lines_after_projects,
                            add_spacing_before_first_project=add_spacing_before_first_project,
                            use_compact_before_delete=use_compact_before_delete,
                            allow_bullet_fusion=allow_bullet_fusion,
                            prefer_balanced_bullets=prefer_balanced_bullets,
                            allow_skills_compaction=allow_skills_compaction,
                            minimum_total_skills=DEFAULT_MINIMUM_TOTAL_SKILLS,
                            lock_projects=fit_lock_projects,
                            lock_skills=fit_lock_skills,
                            page_density_mode=page_density_mode,
                            allow_margin_compaction=allow_margin_compaction,
                            project_header_layout=project_header_layout,
                            project_metadata_style=project_metadata_style,
                            generation_id=mutable_generation_id,
                            quality_resume_profile=(
                                current_analysis_report.get("resume_profile")
                                if isinstance(current_analysis_report, dict) else None
                            ),
                            quality_analysis=(
                                current_analysis_report.get("stable_analysis")
                                if isinstance(current_analysis_report, dict) else None
                            ),
                        )

                        # B1 readback observes the exact fitted document; it
                        # never substitutes proxy scores for native Phase 8.
                        if adaptive_projects_mode == "portfolio_quality" and not fit_lock_projects:
                            from tailoring.portfolio_quality_v312b1 import audit_fitted_portfolio_docx
                            fit_result["portfolio_quality_b1_final_audit"] = audit_fitted_portfolio_docx(fit_result)

                        tailored_resume_path = fit_result["docx_path"]

                        st.session_state[tailored_docx_key] = str(tailored_resume_path)
                        st.session_state[tailored_fit_result_key] = fit_result

                        generation_id = str(
                            st.session_state.get(
                                tailored_generation_id_key
                            )
                            or uuid.uuid4().hex
                        )
                        st.session_state[
                            tailored_generation_id_key
                        ] = generation_id
                        fit_generation_settings = {
                            "fitting_search_algorithm_version": (
                                PHASE6C_SEARCH_ALGORITHM_VERSION
                            ),
                            "max_projects": fit_effective_max_projects,
                            "adaptive_projects_mode": adaptive_projects_mode,
                            "adaptive_project_keys": adaptive_project_keys,
                            "max_bullets": max_bullets,
                            "fit_effective_max_bullets": fit_max_bullets_per_project,
                            "bullet_allocation_mode": (
                                fit_bullet_allocation_mode
                            ),
                            "use_compact_before_delete": (
                                use_compact_before_delete
                            ),
                            "allow_bullet_fusion": (
                                allow_bullet_fusion
                            ),
                            "prefer_balanced_bullets": (
                                prefer_balanced_bullets
                            ),
                            "allow_skills_compaction": (
                                allow_skills_compaction
                            ),
                            "minimum_total_skills": DEFAULT_MINIMUM_TOTAL_SKILLS,
                            "adaptive_skills_mode": adaptive_skills_mode,
                            "adaptive_skill_keys": adaptive_manual_keys,
                            "lock_projects": fit_lock_projects,
                            "lock_skills": fit_lock_skills,
                            "page_density_mode": page_density_mode,
                            "allow_margin_compaction": (
                                allow_margin_compaction
                            ),
                            "project_header_layout": project_header_layout,
                            "project_metadata_style": project_metadata_style,
                            "spacing_mode": spacing_mode,
                            "project_spacing_pt": project_spacing_pt,
                            "after_projects_spacing_pt": (
                                after_projects_spacing_pt
                            ),
                            "blank_lines_between_projects": (
                                blank_lines_between_projects
                            ),
                            "blank_lines_after_projects": (
                                blank_lines_after_projects
                            ),
                            "add_spacing_before_first_project": (
                                add_spacing_before_first_project
                            ),
                            "projects_fingerprint": stable_content_fingerprint(
                                projects_for_fit
                            ),
                            "skills_fingerprint": stable_content_fingerprint(
                                skills_for_fit
                            ),
                            "phase9e_binding": deepcopy(phase9e_binding),
                            "phase9e_base_content_fingerprint": (
                                phase9e_base_content_fingerprint
                            ),
                        }
                        _persist_current_tailoring_state(
                            application_id=current_application_id,
                            generation_id=generation_id,
                            generation_settings=fit_generation_settings,
                            fit_result=fit_result,
                            input_fingerprint=build_tailoring_input_fingerprint(
                                report=report,
                                evidence_items=get_evidence_items(limit=100),
                                generation_settings=fit_generation_settings,
                                generation_kind="fit_only",
                                model_id="deterministic-local-fit",
                                approved_generation=phase7_control.get(
                                    "approved_generation"
                                ),
                                lock_projects=fit_lock_projects,
                                lock_skills=fit_lock_skills,
                                phase9e_binding=phase9e_binding,
                            ),
                            generation_kind="fit_only",
                        )

                        if fit_result["fit_one_page"] is True:
                            from tailoring.phase9f_automatic_bestof_v30_ui import mark_fit_request
                            mark_fit_request(st, int(current_application_id), generation_id, requested_mode=_b214_requested_optimizer)
                            st.success("Tailored resume copy generated and fits within one page.")
                        elif fit_result["fit_one_page"] is False:
                            st.warning(fit_result["note"])
                        else:
                            st.warning(fit_result["note"])

                        st.rerun()

                    except ValueError as exc:
                        if v312b17_progress_status is not None:
                            v312b17_elapsed = round(
                                v312b17_time.perf_counter() - v312b17_progress_started, 2
                            )
                            v312b17_progress_status.update(
                                label="Generate & Fit failed", state="error", expanded=True
                            )
                            st.session_state[v312b17_last_key] = {
                                "status": "failed", "elapsed_seconds": v312b17_elapsed,
                                "message": type(exc).__name__ + ": " + str(exc)[:180],
                            }
                        st.session_state[v312b12_fit_trace_key].update({
                            "status": "value_error_before_fit_or_during_fit",
                            "message": str(exc)[:350],
                        })
                        st.warning(str(exc))
                    except Exception as exc:
                        if v312b17_progress_status is not None:
                            v312b17_elapsed = round(
                                v312b17_time.perf_counter() - v312b17_progress_started, 2
                            )
                            v312b17_progress_status.update(
                                label="Generate & Fit failed", state="error", expanded=True
                            )
                            st.session_state[v312b17_last_key] = {
                                "status": "failed", "elapsed_seconds": v312b17_elapsed,
                                "message": type(exc).__name__ + ": " + str(exc)[:180],
                            }
                        st.session_state[v312b12_fit_trace_key].update({
                            "status": "exception_before_fit_or_during_fit",
                            "message": type(exc).__name__ + ": " + str(exc)[:350],
                        })
                        st.error(f"Unexpected error while generating tailored resume copy: {exc}")

            tailored_resume_copy_path = st.session_state.get(tailored_docx_key)
            fit_result = st.session_state.get(tailored_fit_result_key)
            if phase9f_f_active and current_application_id is not None:
                from database.tailoring_version_manager import DB_PATH as evidence_cache_workspace_db
                from tailoring.evidence_cache_management_ui import render_application_cache
                section_navigation.add("execution-cache", "Cache & Evidence Intelligence", marker=True)

                render_application_cache(
                    st, int(current_application_id), fit_result, evidence_cache_workspace_db,
                    job_title=jd_job_title_input, company=jd_company_input,
                )
                from tailoring.canonical_evidence_library_ui_b235 import render_active_fit_promotion
                render_active_fit_promotion(st, application_id=int(current_application_id), fit_result=fit_result)
                from tailoring.evidence_redundancy_audit_ui_b239a import render_redundancy_audit
                render_redundancy_audit(st, application_id=int(current_application_id), fit_result=fit_result, repo_root=Path.cwd(), generation_id=st.session_state.get(tailored_generation_id_key))
            # V3.9: report PRE-FIT duplicate removals against the ACTUAL saved DOCX.
            from tailoring.phase9f_prefit_dedupe_v39 import render_v39_dedupe_receipt
            render_v39_dedupe_receipt(
                st, fit_result=fit_result, repo_root=Path.cwd(),
                application_id=int(current_application_id),
            )
            from tailoring.phase9f_lead_intro_v310 import render_v310_lead_receipt
            render_v310_lead_receipt(
                st, fit_result=fit_result, repo_root=Path.cwd(),
                application_id=int(current_application_id),
            )
            # Show saved *post-fit* project retention separately from the
            # canonical JD ranking rendered before Build and Fit.
            if isinstance(project_result, dict) and project_result.get("recommended_projects"):
                from tailoring.phase9f_explainer_stage_v2_1 import render_project_fit_retention
                render_project_fit_retention(
                    st, project_result, fit_result, application_id=int(current_application_id),
                )

            has_debug_content = phase9e_ready and any(
            (
                report,
                candidate_pool,
                debug_inputs,
                project_result,
                skills_result,
                fit_estimate,
                fit_result,
            )
        )

            render_lazy_full_debug_bundle(
                application_id=current_application_id,
                has_debug_content=has_debug_content,
                create_full_debug_bundle=create_full_debug_bundle,
                bundle_kwargs={
                    "application_id": current_application_id,
                    "resume_filename": st.session_state.get("resume_filename", ""),
                    "report": report,
                    "candidate_pool": candidate_pool,
                    "project_inputs": debug_inputs,
                    "project_result": project_result,
                    "skills_result": skills_result,
                    "fit_estimate": fit_estimate,
                    "fit_result": fit_result,
                },
            )
            render_lazy_fitting_debug(
                application_id=current_application_id,
                fit_result=fit_result if isinstance(fit_result, dict) else None,
            )

            if isinstance(fit_result, dict):
                page_count = fit_result.get("page_count")
                if page_count is not None:
                    st.caption(f"Detected PDF page count: {page_count}")
                selection = fit_result.get("b228_base_preservation") or {}
                outcome = selection.get("outcome")
                uniqueness = fit_result.get("achievement_uniqueness") or {}
                for issue in (uniqueness.get("actual") or {}).get("confirmed", []):
                    st.warning("Repeated achievement remains in " + issue["project"] + ". Approval is blocked while both wordings remain.")
                    for wording in issue["bullets"]:
                        st.write(wording)
                if uniqueness.get("correction") == "requires_separate_project_edit_or_unlocked_fit":
                    st.info("The current project selection is protected. To correct it, create a separate draft, "
                            "enable automatic project editing or revise the repeated wording, and run Build and Fit.")
                if outcome == "retained_original_base":
                    st.info("Retained the original Selected Base. It fits one page and no verified challenger improved it.")
                elif outcome == "equivalent_draft_for_review":
                    st.info("Equivalent fitted draft available for review. No meaningful improvement was verified.")
                elif outcome == "fitted_draft_requires_review":
                    st.warning("Fitted draft requires review. The Selected Base preservation check did not pass.")
                elif outcome == "no_eligible_one_page_candidate":
                    st.warning("No eligible one-page candidate was verified.")
                campaign = (fit_result.get("b228_live_joint") or {}).get("campaign") or {}
                if not campaign:
                    campaign = ((selection.get("replaced_fit_audit") or {}).get("b228_live_joint") or {}).get("campaign") or {}
                if campaign.get("stop_reason") == "render_request_limit_reached":
                    st.caption("Joint search exhausted its render budget.")



            # Render Phase 8 immediately after the fitted result. Approval
            # remains a separate explicit action later in the workflow.
            finish_ui_timing("session_tailoring_controls", _ui_tailoring_controls)
            _ui_tailoring_controls = None
            _ui_saved_results = start_ui_timing("session_saved_results")
            section_navigation.add("saved-results", "Saved results", marker=True)
            phase8_result_rendered_above_approval = False
            score_post_fit_control = timed_ui_call("session_score_generation_control", get_application_generation_control,
                current_application_id
            )
            score_post_fit_approved = score_post_fit_control.get(
                "approved_generation"
            )
            score_session_fit_result = (
                fit_result if isinstance(fit_result, dict) else {}
            )
            score_approved_fit_result = (
                (score_post_fit_approved or {}).get("fit_result") or {}
                if isinstance(score_post_fit_approved, dict)
                else {}
            )
            score_has_fitted_output = bool(
                score_session_fit_result.get("docx_path")
                or score_session_fit_result.get("pdf_path")
                or score_session_fit_result.get("fit_one_page") is not None
                or score_approved_fit_result.get("docx_path")
                or score_approved_fit_result.get("pdf_path")
                or score_approved_fit_result.get("fit_one_page") is not None
            )

            if score_has_fitted_output and phase9e_ready:
                score_workspace_context = timed_ui_call("session_score_workspace", get_resume_workspace_context,
                    int(current_application_id)
                )
                score_workspace_generation = score_workspace_context.get(
                    "loaded_generation"
                )
                score_workspace_is_draft = bool(
                    score_workspace_context.get("loaded_mode")
                    == "working_draft"
                    and isinstance(score_workspace_generation, dict)
                )
                score_previous_scope_approved = score_workspace_context.get(
                    "previous_scope_approved_generation"
                )

                score_approved_for_phase8 = score_post_fit_approved
                score_approved_for_phase8_id = str(
                    (score_approved_for_phase8 or {}).get("generation_id")
                    or ""
                )
                score_previous_scope_phase8_id = str(
                    (score_previous_scope_approved or {}).get(
                        "generation_id"
                    )
                    or ""
                )
                score_approved_is_current_scope = not bool(
                    score_previous_scope_phase8_id
                    and score_approved_for_phase8_id
                    and score_previous_scope_phase8_id
                    == score_approved_for_phase8_id
                )

                score_phase8_jd_record = (
                    get_exact_job_description_for_application(
                        int(current_application_id)
                    )
                    if current_application_id is not None
                    else None
                ) or {}
                score_phase8_raw_jd_text = str(
                    score_phase8_jd_record.get("raw_text")
                    or report.get("raw_jd_text")
                    or ""
                )

                score_lifecycle_state = load_blueprint_lifecycle_state(
                    application_id=int(current_application_id),
                    current_phase9e_decision_fingerprint=str(
                        phase9e_binding.get("decision_fingerprint")
                        or ""
                    ),
                )
                score_lifecycle_stage = str(
                    (
                        score_lifecycle_state.get("summary") or {}
                    ).get("current_stage")
                    or ""
                )

                score_preferred_generation_id = str(
                    (
                        score_workspace_generation
                        if score_workspace_is_draft
                        else score_approved_for_phase8
                        if (
                            isinstance(score_approved_for_phase8, dict)
                            and score_approved_is_current_scope
                        )
                        else {}
                    ).get("generation_id")
                    or st.session_state.get(
                        f"tailored_generation_id_{current_application_id}",
                        "",
                    )
                    or ""
                )

                score_phase8_kwargs = {
                    "application_id": current_application_id,
                    "baseline_report": report,
                    "raw_jd_text": score_phase8_raw_jd_text,
                    "historical_baseline_report": persisted_application_report,
                    "historical_source_decision": (phase9e_context or {}).get("decision"),
                    "phase9f_execution": (
                        phase9f_f_execution
                        if phase9f_f_active
                        else None
                    ),
                    "required_phase9e_binding": (
                        phase9e_binding
                        if phase9e_enforced
                        else None
                    ),
                    "preferred_generation_id": (
                        score_preferred_generation_id
                    ),
                }

                if (
                    isinstance(score_approved_for_phase8, dict)
                    and score_approved_is_current_scope
                    and score_lifecycle_stage in {
                        "phase9c",
                        "phase9d",
                        "phase9e",
                    }
                ):
                    score_force_open = bool(
                        st.session_state.pop(
                            f"phase8_force_open_{current_application_id}",
                            False,
                        )
                    )
                    score_approved_short = str(
                        score_approved_for_phase8.get("generation_id")
                        or ""
                    )[:8]
                    score_complete_label = (
                        "Phase 8 — Approved résumé "
                        f"{score_approved_short or 'result'} · Complete"
                    )
                    score_panel_key = f"phase8_approved_{current_application_id}_{score_approved_for_phase8_id}"
                    if score_force_open:
                        st.session_state[score_panel_key] = True
                    score_panel = view_expander(st, current_application_id, score_complete_label,
                                                key=score_panel_key, preference="score_results")
                    if score_panel.open:
                        with score_panel:
                            render_phase8_verification(**score_phase8_kwargs)
                else:
                    render_phase8_verification(**score_phase8_kwargs)

                phase8_result_rendered_above_approval = True

                # Phase 8 V2.4: read-only audit of actual saved fitted DOCX,
                # against immutable Phase 9F Base + Evidence Library sources.
                from database.phase9f_bestof_review_state import has_bestof_display_receipt
                # A fitted Best-of result is a persisted, read-only display receipt.
                # Reopening the browser must not require Generate and Fit again.
                pending_bestof = bool(st.session_state.get(
                    f"phase9f_auto_bestof_pending_{int(current_application_id)}"))
                try:
                    saved_bestof = has_bestof_display_receipt(
                        int(current_application_id), score_preferred_generation_id)
                except Exception:
                    saved_bestof = False  # Display-only store: never block fitting.
                open_key = f"phase9f_open_bestof_{int(current_application_id)}_{score_preferred_generation_id}"
                st.session_state.setdefault(open_key, bool(pending_bestof))
                bestof_visible = st.checkbox("Open Best-of résumé comparison", key=open_key)
                if saved_bestof and not bestof_visible:
                    st.caption("Saved Best-of results are available to inspect.")
                score_optimizer_context = None
                if st.session_state.get(f"phase9f_auto_bestof_pending_{int(current_application_id)}") or bestof_visible:
                    st.caption("Best-of reads its saved trial receipts. A starting-document comparison missing from that trial "
                               "does not invalidate the separately bound Phase 8 verification above; the receipts are not interchangeable.")
                    from tailoring.phase9f_automatic_bestof_v30_ui import render_automatic_bestof
                    score_optimizer_context = timed_ui_call("session_bestof_comparison", render_automatic_bestof,
                        st,
                        application_id=int(current_application_id),
                        generation_id=str(
                            st.session_state.get(f"phase9f_auto_bestof_pending_{int(current_application_id)}")
                            or score_preferred_generation_id
                        ),
                        projects=project_result if isinstance(project_result, dict) else None,
                        fit=(score_session_fit_result if score_session_fit_result.get("docx_path")
                             else score_approved_fit_result if score_approved_fit_result.get("docx_path")
                             else None),
                        baseline_report=report,
                        raw_jd_text=score_phase8_raw_jd_text,
                        execution=phase9f_f_execution if phase9f_f_active else None,
                        decision=(phase9e_context.get("decision")
                                  if isinstance(phase9e_context, dict) else None),
                        native_score=active_score_projection,
                        repo_root=Path.cwd(),
                    )

                from tailoring.phase9f_final_evidence_comparison_v2_4 import (
                    render_final_evidence_audit,
                )
                timed_ui_call("session_final_evidence_audit", render_final_evidence_audit,
                    st,
                    application_id=int(current_application_id),
                    projects=project_result if isinstance(project_result, dict) else None,
                    fit=(score_session_fit_result if score_session_fit_result.get("docx_path")
                         else score_approved_fit_result if score_approved_fit_result.get("docx_path")
                         else None),
                    execution=phase9f_f_execution if phase9f_f_active else None,
                    decision=(phase9e_context.get("decision")
                              if isinstance(phase9e_context, dict) else None),
                    generation_id=score_preferred_generation_id,
                    repo_root=Path.cwd(),
                    baseline_report=report,
                    raw_jd_text=score_phase8_raw_jd_text,
                    native_score=active_score_projection,
                    optimizer_context=score_optimizer_context,
                    saved_generation=(score_workspace_generation if score_workspace_is_draft
                                      else score_approved_for_phase8 if score_approved_is_current_scope
                                      else None),
                    exact_jd_text=str(score_phase8_jd_record.get("raw_text") or ""),
                )
            elif phase9e_context.get("status") == "stale":
                from tailoring.phase9f_base_final_aggregate_ui import render_historical_comparison

                render_historical_comparison(
                    st,
                    application_id=int(current_application_id),
                    decision=phase9e_context.get("decision"),
                    workspace=workspace_message_context,
                    baseline_report=persisted_application_report,
                    raw_jd=str(phase9a_jd_record.get("raw_text") or ""),
                    repo_root=Path.cwd(),
                )


            if (
                phase9e_ready
                and tailored_resume_copy_path
                and Path(tailored_resume_copy_path).exists()
            ):
                st.write("### Preview")

                preview_text = extract_docx_preview_text(tailored_resume_copy_path)
                preview_key = f"docx_preview_{current_application_id}_{Path(tailored_resume_copy_path).stem}"
                st.text_area(
                    "Text preview",
                    value=preview_text,
                    height=360,
                    #key=f"docx_preview_{current_application_id}",
                    key=preview_key,
                )

                pdf_preview_path = None
                before_fitting_preview_path = None

                if isinstance(fit_result, dict):
                    fitted_pdf_path = fit_result.get(
                        "pdf_path"
                    )
                    if fitted_pdf_path:
                        fitted_pdf = Path(
                            fitted_pdf_path
                        )
                        if fitted_pdf.exists():
                            pdf_preview_path = (
                                fitted_pdf
                            )

                if isinstance(fit_result, dict):
                    before_fitting_path = fit_result.get(
                        "before_fitting_pdf_path"
                    )
                    if before_fitting_path:
                        before_fitting_pdf = Path(
                            before_fitting_path
                        )
                        if before_fitting_pdf.exists():
                            before_fitting_preview_path = (
                                before_fitting_pdf
                            )

                if pdf_preview_path is None:
                    pdf_preview_path = (
                        convert_docx_to_pdf_if_possible(
                            tailored_resume_copy_path
                        )
                    )

                comparison_preview_rendered = False
                if (
                    pdf_preview_path
                    and before_fitting_preview_path
                ):
                    try:
                        st.caption(
                            "Visual comparison of the full generated résumé "
                            "before fitting and the selected fitted result."
                        )
                        from tailoring.phase9f_selected_base_visual_ui import (
                            has_confirmed_selected_base,
                            render_selected_base_visual_tab,
                        )
                        has_selected_base_preview = has_confirmed_selected_base(
                            int(current_application_id)
                        )
                        preview_labels = ["After fitting", "Before fitting"]
                        if has_selected_base_preview:
                            preview_labels.append("Selected Base")
                        preview_tabs = view_tabs(st, current_application_id, preview_labels,
                                                 key=f"saved_preview_tab_{current_application_id}",
                                                 preference="resume_preview")
                        after_tab, before_tab = preview_tabs[:2]
                        if has_selected_base_preview and preview_tabs[2].open:
                            with preview_tabs[2]:
                                render_selected_base_visual_tab(
                                    st, int(current_application_id)
                                )
                        if before_tab.open:
                            with before_tab:
                                st.markdown(timed_ui_call(
                                    "session_before_preview", pdf_to_preview_html, before_fitting_preview_path,
                                    max_width=820, max_pages=5, zoom=1.35, include_download=False,
                                ), unsafe_allow_html=True)
                        if after_tab.open:
                            with after_tab:
                                st.markdown(timed_ui_call(
                                    "session_after_preview", pdf_to_preview_html, pdf_preview_path,
                                    max_width=820, max_pages=5, zoom=1.35, include_download=True,
                                ), unsafe_allow_html=True)
                        comparison_preview_rendered = True
                    except Exception as comparison_exc:
                        st.caption(
                            "Before/after preview unavailable: "
                            f"{comparison_exc}"
                        )

                if pdf_preview_path and not comparison_preview_rendered:
                    try:
                        st.markdown(
                            pdf_to_preview_html(
                                pdf_preview_path,
                                max_width=820,
                                max_pages=5,
                                zoom=1.35,
                                include_download=True,
                            ),
                            unsafe_allow_html=True,
                        )
                    except Exception as preview_exc:
                        st.caption(
                            "The visual PDF preview could not be rendered "
                            f"({preview_exc}). The text preview and DOCX "
                            "download remain available."
                        )
                else:
                    st.caption(
                        "PDF visual preview and page-count checking are unavailable because LibreOffice "
                        "is not installed or conversion failed. DOCX download still works."
                    )

                with open(tailored_resume_copy_path, "rb") as file:
                    st.download_button(
                        "Download Tailored Resume Copy",
                        data=file,
                        file_name=Path(tailored_resume_copy_path).name,
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        width="stretch",
                        key=f"download_tailored_docx_{current_application_id}",
                    )

            st.divider()
            st.subheader("Verify and Approve Résumé")
            section_navigation.add("verify-resume", "Verification and approval", marker=True)
            st.caption(
                "Workflow order: build and fit the document; Phase 8 then "
                "verifies the exact fitted generation automatically. Review "
                "the score and evidence changes, approve that exact verified "
                "generation explicitly, then continue through Phase 9B, "
                "Phase 9C, and Phase 9D."
            )

            post_fit_control = timed_ui_call("session_fitted_generation_control", get_application_generation_control,
                current_application_id
            )
            post_fit_approved = post_fit_control.get(
                "approved_generation"
            )
            session_fit_result = (
                fit_result if isinstance(fit_result, dict) else {}
            )
            approved_fit_result = (
                (post_fit_approved or {}).get("fit_result") or {}
                if isinstance(post_fit_approved, dict)
                else {}
            )
            has_fitted_output = bool(
                session_fit_result.get("docx_path")
                or session_fit_result.get("pdf_path")
                or session_fit_result.get("fit_one_page") is not None
                or approved_fit_result.get("docx_path")
                or approved_fit_result.get("pdf_path")
                or approved_fit_result.get("fit_one_page") is not None
            )

            if not has_fitted_output:
                st.info(
                    "Generate and fit the résumé document before running "
                    "Phase 8 or approving."
                )
            else:
                active_workspace_context = timed_ui_call("session_fitted_workspace", get_resume_workspace_context,
                    int(current_application_id)
                )
                active_workspace_generation = (
                    active_workspace_context.get("loaded_generation")
                )
                active_workspace_is_draft = bool(
                    active_workspace_context.get("loaded_mode")
                    == "working_draft"
                    and isinstance(active_workspace_generation, dict)
                )
                active_previous_scope_approved = (
                    active_workspace_context.get(
                        "previous_scope_approved_generation"
                    )
                )

                approved_for_phase8 = post_fit_approved
                approved_for_phase8_id = str(
                    (approved_for_phase8 or {}).get("generation_id")
                    or ""
                )
                previous_scope_phase8_id = str(
                    (active_previous_scope_approved or {}).get(
                        "generation_id"
                    )
                    or ""
                )
                approved_for_phase8_is_current_scope = not bool(
                    previous_scope_phase8_id
                    and approved_for_phase8_id
                    and previous_scope_phase8_id
                    == approved_for_phase8_id
                )

                phase8_jd_record = (
                    get_exact_job_description_for_application(
                        int(current_application_id)
                    )
                    if current_application_id is not None
                    else None
                ) or {}
                phase8_raw_jd_text = str(
                    phase8_jd_record.get("raw_text")
                    or report.get("raw_jd_text")
                    or ""
                )

                post_fit_lifecycle_state = (
                    load_blueprint_lifecycle_state(
                        application_id=int(current_application_id),
                        current_phase9e_decision_fingerprint=str(
                            phase9e_binding.get(
                                "decision_fingerprint"
                            )
                            or ""
                        ),
                    )
                )
                post_fit_lifecycle_stage = str(
                    (
                        post_fit_lifecycle_state.get("summary") or {}
                    ).get("current_stage")
                    or ""
                )

                preferred_phase8_generation_id = str(
                    (
                        active_workspace_generation
                        if active_workspace_is_draft
                        else approved_for_phase8
                        if (
                            isinstance(approved_for_phase8, dict)
                            and approved_for_phase8_is_current_scope
                        )
                        else {}
                    ).get("generation_id")
                    or st.session_state.get(
                        f"tailored_generation_id_{current_application_id}",
                        "",
                    )
                    or ""
                )

                if phase9e_ready:
                    phase8_kwargs = {
                        "application_id": current_application_id,
                        "baseline_report": report,
                        "raw_jd_text": phase8_raw_jd_text,
                        "historical_baseline_report": persisted_application_report,
                        "historical_source_decision": (phase9e_context or {}).get("decision"),
                        "phase9f_execution": (
                            phase9f_f_execution
                            if phase9f_f_active
                            else None
                        ),
                        "required_phase9e_binding": (
                            phase9e_binding
                            if phase9e_enforced
                            else None
                        ),
                        "preferred_generation_id": (
                            preferred_phase8_generation_id
                        ),
                    }
                    if not phase8_result_rendered_above_approval:
                        if (
                            isinstance(approved_for_phase8, dict)
                            and approved_for_phase8_is_current_scope
                            and post_fit_lifecycle_stage in {
                                "phase9c",
                                "phase9d",
                                "phase9e",
                            }
                        ):
                            phase8_force_open = bool(
                                st.session_state.pop(
                                    f"phase8_force_open_{current_application_id}",
                                    False,
                                )
                            )
                            approved_phase8_short = str(
                                approved_for_phase8.get("generation_id")
                                or ""
                            )[:8]
                            phase8_complete_label = (
                                "Phase 8 — Approved résumé "
                                f"{approved_phase8_short or 'result'} · Complete"
                            )
                            phase8_panel_key = f"phase8_approved_{current_application_id}_{approved_for_phase8_id}"
                            if phase8_force_open:
                                st.session_state[phase8_panel_key] = True
                            phase8_panel = view_expander(st, current_application_id, phase8_complete_label,
                                                        key=phase8_panel_key, preference="verification_results")
                            if phase8_panel.open:
                                with phase8_panel:
                                    render_phase8_verification(**phase8_kwargs)
                        else:
                            render_phase8_verification(**phase8_kwargs)

                    else:
                        st.caption(
                            "Phase 8 verification and score details are "
                            "shown above with the fitted-result section."
                        )

                    timed_ui_call("session_generation_controls", render_tailoring_generation_controls,
                        application_id=current_application_id,
                        required_phase9e_binding=(
                            phase9e_binding
                            if phase9e_enforced
                            else None
                        ),
                        workspace_managed=True,
                        phase9f_execution=(
                            phase9f_f_execution
                            if phase9f_f_active
                            else None
                        ),
                        require_phase8_before_approval=True,
                    )
                else:
                    st.info(
                        "Phase 8 and approval are blocked for an unbound "
                        "or stale Phase 9E scope."
                    )

                render_state_aware_blueprint_lifecycle(
                    application_id=int(current_application_id),
                    baseline_report=report,
                    working_generation=(
                        active_workspace_generation
                        if active_workspace_is_draft
                        else None
                    ),
                    current_phase9e_decision_fingerprint=str(
                        phase9e_binding.get(
                            "decision_fingerprint"
                        )
                        or ""
                    ),
                )

        st.divider()
        st.header("Tailored Cover Letter")
        section_navigation.add("tailored-cover-letter", "Tailored Cover Letter")

        if current_application_id is not None:
            timed_ui_call("session_cover_letter_render", render_application_output_cover_letter,
                application_id=int(current_application_id),
                model_id=get_active_model("analysis"),
                key_prefix="application_session",
            )

        if current_application_id is None and st.button(
            "Generate Cover Letter", type="primary", width="stretch"
        ):
            try:
                reset_call_ledger()
                with st.spinner("Generating tailored cover letter..."):
                    cover_letter = generate_cover_letter(report)

                st.session_state["cover_letter"] = cover_letter
                st.session_state.setdefault("revision_history", [])

                application_id = st.session_state.get("current_application_id")

                if application_id is None:
                    application_id = save_application(
                        resume_filename=st.session_state.get("resume_filename", "uploaded_resume"),
                        report=persisted_application_report,
                        cover_letter=cover_letter,
                    )
                    st.session_state["current_application_id"] = application_id
                else:
                    update_application_cover_letter(application_id, cover_letter)

                append_api_usage(
                    application_id=application_id,
                    action="generate_cover_letter",
                    report=persisted_application_report,
                )
                st.session_state["latest_report"] = persisted_application_report
                update_application_report(
                    application_id=application_id,
                    resume_filename=st.session_state.get(
                        "resume_filename",
                        "",
                    ),
                    report=persisted_application_report,
                )
                st.success("Cover letter saved to the current application session.")

            except RuntimeError as exc:
                st.error(f"LLM/API error: {exc}")

            except Exception as exc:
                st.error(f"Unexpected error while generating cover letter: {exc}")

        if current_application_id is None:
            render_ai_action_subtotal(
                application_id=current_application_id,
                actions=["generate_cover_letter"],
                label="Generate Cover Letter subtotal",
            )

        cover_letter = (
            st.session_state.get("cover_letter", "")
            if current_application_id is None
            else ""
        )

        if cover_letter:
            st.text_area(
                "Generated cover letter",
                value=cover_letter,
                height=360,
            )

            st.download_button(
                "Download Cover Letter (.txt)",
                data=cover_letter,
                file_name=f"cover_letter_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt",
                mime="text/plain",
                width="stretch",
            )

            st.subheader("Ask for a revision")

            revision_request = st.text_input(
                "Revision request",
                placeholder="Example: Make it shorter and more confident.",
            )

            if st.button("Revise Cover Letter", width="stretch"):
                try:
                    reset_call_ledger()
                    with st.spinner("Revising cover letter..."):
                        revised_letter = revise_cover_letter(
                            report,
                            cover_letter,
                            revision_request,
                        )

                    st.session_state.setdefault("revision_history", []).append(
                        {
                            "request": revision_request,
                            "before": cover_letter,
                            "after": revised_letter,
                        }
                    )

                    st.session_state["cover_letter"] = revised_letter

                    application_id = st.session_state.get("current_application_id")
                    if application_id is not None:
                        update_application_cover_letter(application_id, revised_letter)
                    append_api_usage(
                        application_id=application_id,
                        action="revise_cover_letter",
                        report=persisted_application_report,
                    )
                    st.session_state["latest_report"] = (
                        persisted_application_report
                    )
                    if application_id is not None:
                        update_application_report(
                            application_id=application_id,
                            resume_filename=st.session_state.get(
                                "resume_filename",
                                "",
                            ),
                            report=persisted_application_report,
                        )

                    st.rerun()

                except ValueError as exc:
                    st.warning(str(exc))

                except RuntimeError as exc:
                    st.error(f"LLM/API error: {exc}")

                except Exception as exc:
                    st.error(f"Unexpected error while revising cover letter: {exc}")

            render_ai_action_subtotal(
                application_id=current_application_id,
                actions=["revise_cover_letter"],
                label="Revise Cover Letter subtotal",
            )

        st.divider()
        st.header("Ask About This Analysis")

        if current_application_id is None:
            st.info("Save or load an application session before using saved chat.")
        else:
            st.caption("Chat history is saved for this application session.")

            saved_analysis_messages = get_application_chat_messages(current_application_id)

            if saved_analysis_messages:
                for message in saved_analysis_messages:
                    if message["role"] == "user":
                        st.markdown(f"**You:** {message['content']}")
                    else:
                        st.markdown(f"**AI:** {message['content']}")
            else:
                st.caption("No questions asked for this session yet.")

            analysis_question = st.text_input(
                "Ask a question about the analysis",
                placeholder="Example: What should I improve first?",
                key=f"analysis_question_{current_application_id}",
            )

            chat_col, clear_col = st.columns([0.75, 0.25])

            with chat_col:
                if st.button("Ask AI About Analysis", width="stretch"):
                    try:
                        reset_call_ledger()
                        with st.spinner("Answering question..."):
                            answer = answer_analysis_question(report, analysis_question)

                        add_application_chat_message(
                            current_application_id,
                            "user",
                            analysis_question,
                        )
                        add_application_chat_message(
                            current_application_id,
                            "assistant",
                            answer,
                        )

                        append_api_usage(
                            application_id=current_application_id,
                            action="ask_analysis_ai",
                            report=persisted_application_report,
                        )
                        st.session_state["latest_report"] = (
                            persisted_application_report
                        )
                        update_application_report(
                            application_id=current_application_id,
                            resume_filename=st.session_state.get(
                                "resume_filename",
                                "",
                            ),
                            report=persisted_application_report,
                        )

                        st.rerun()

                    except ValueError as exc:
                        st.warning(str(exc))

                    except RuntimeError as exc:
                        st.error(f"LLM/API error: {exc}")

                    except Exception as exc:
                        st.error(f"Unexpected error while answering question: {exc}")

                render_ai_action_subtotal(
                    application_id=current_application_id,
                    actions=["ask_analysis_ai"],
                    label="Ask AI About Analysis subtotal",
                )

            with clear_col:
                if st.button("Clear Chat", width="stretch"):
                    clear_application_chat_history(current_application_id)
                    st.rerun()

    elif current_application_id is not None:
        st.info(
            f"Application session #{current_application_id} is open. "
            "Upload a resume, paste a job description, then click **Analyze Resume**."
        )
    else:
        st.info("Click **New Application Session**, or upload a resume and paste a job description to begin.")

    finish_ui_timing("session_saved_views_and_base", _ui_saved_views)
    finish_ui_timing("session_tailoring_controls", _ui_tailoring_controls)
    finish_ui_timing("session_saved_results", _ui_saved_results)
    finish_ui_timing("application_session_render", _ui_saved_session)
    if current_application_id is not None:
        with section_navigation.sidebar:
            section_bookmark(current_application_id, section_navigation.sections)

elif page == "Job Finder":
    render_job_finder()

elif page == "Capability Discovery":
    render_capability_discovery_review()
elif page == "Taxonomy Maintenance":
    render_taxonomy_maintenance()

elif page == "Bullet-Choice Benchmark Lab":
    from tailoring.bullet_choice_lab_ui import render_page as render_bullet_choice_lab
    render_bullet_choice_lab(st)

elif page == "Blueprint Library":
    st.divider()
    global_blueprint_application_id = st.session_state.get(
        "current_application_id"
    )
    render_phase9d_global_blueprints(
        current_application_id=global_blueprint_application_id
    )

elif page == "Tag Library":
    st.divider()
    render_blueprint_tag_library()

elif page == "Job Market Insights":
    # ---------------------------------------------------------------------------
    # Job Market Insights / Chroma RAG page
    # ---------------------------------------------------------------------------

    st.divider()
    st.header("Job Market Insights from Analyzed Jobs")

    st.caption(
        "This page uses job descriptions from previous **Analyze Resume** runs. "
        "Upload or paste a separate resume here to compare it against the aggregate job market data."
    )

    # -----------------------------------------------------------------------
    # Vector index status
    # -----------------------------------------------------------------------

    st.subheader("Vector Index")

    saved_jds = get_recent_job_descriptions(limit=200)
    saved_jd_count = len(saved_jds)

    try:
        index_count = get_chroma_index_count()
        st.write(f"Analyzed job descriptions: **{saved_jd_count}**")
        st.write(f"Indexed Chroma chunks: **{index_count}**")
    except Exception as exc:
        st.warning(f"Could not read Chroma index count: {exc}")

    if saved_jd_count == 0:
        st.info("No analyzed job descriptions yet. Go to **Application Sessions** and run **Analyze Resume** first.")

    if st.button("Rebuild Chroma Index from Analyzed Jobs", width="stretch"):
        try:
            total_chunks = rebuild_chroma_index(limit=200)
            st.success(f"Rebuilt Chroma index with {total_chunks} chunks.")
            st.rerun()
        except Exception as exc:
            st.error(f"Unexpected error while rebuilding Chroma index: {exc}")

    # -----------------------------------------------------------------------
    # RAG-specific resume input and market-fit score
    # -----------------------------------------------------------------------

    st.divider()
    st.subheader("Resume for Market Comparison")

    st.caption(
        "This resume is only used on the Job Market Insights page. "
        "It is separate from the currently loaded application session."
    )

    rag_resume_upload = st.file_uploader(
        "Upload resume for market comparison",
        type=["pdf", "docx"],
        key="rag_resume_upload",
        help="Upload a PDF or DOCX resume to compare against all analyzed job descriptions.",
    )

    rag_resume_text_input = st.text_area(
        "Or paste resume text for market comparison",
        height=180,
        key="rag_resume_text_input",
        placeholder="Optional: paste resume text here instead of uploading a file.",
    )

    if st.button("Analyze Resume for Market Fit", width="stretch"):
        try:
            reset_call_ledger()
            if rag_resume_upload is not None:
                rag_resume_text = read_uploaded_resume(rag_resume_upload)
                rag_resume_source = rag_resume_upload.name
            elif rag_resume_text_input.strip():
                rag_resume_text = rag_resume_text_input.strip()
                rag_resume_source = "pasted resume text"
            else:
                raise ValueError("Upload a resume or paste resume text first.")

            with st.spinner("Extracting resume profile for market comparison..."):
                rag_resume_profile = extract_resume_profile(rag_resume_text)

            st.session_state["rag_resume_profile"] = rag_resume_profile
            st.session_state["rag_resume_source"] = rag_resume_source
            append_api_usage(
                application_id=None,
                action="analyse_market_resume",
                report=None,
            )

            st.success(f"Resume loaded for market comparison: {rag_resume_source}")
            st.rerun()

        except ValueError as exc:
            st.warning(str(exc))
        except RuntimeError as exc:
            st.error(f"LLM/API error: {exc}")
        except Exception as exc:
            st.error(f"Unexpected error while analyzing market resume: {exc}")

    render_ai_action_subtotal(
        application_id=None,
        actions=["analyse_market_resume"],
        label="Market Resume Analysis subtotal",
    )

    rag_resume_profile = st.session_state.get("rag_resume_profile")

    if rag_resume_profile:
        st.success(f"Using market comparison resume: {st.session_state.get('rag_resume_source', 'resume')}")

        with st.expander("View extracted market resume profile"):
            st.json(rag_resume_profile)

        if saved_jd_count == 0:
            st.info("Analyze at least one job description first before calculating market fit.")
        else:
            try:
                market_fit = compare_resume_to_common_market_skills(
                    rag_resume_profile,
                    top_n=30,
                    min_count=1,
                )

                st.subheader("Overall Market Fit Score")
                st.metric(
                    "Market Fit Against Frequent JD Skills",
                    f"{market_fit.get('market_fit_score', 0)}/100",
                )

                st.caption(
                    "This score compares the uploaded/pasted resume against common skills "
                    "found across analyzed job descriptions. It is separate from the one-job ATS score."
                )

                st.write("### Common Skills Already Shown")
                matched_terms = market_fit.get("matched_common_terms", [])

                if matched_terms:
                    st.dataframe(matched_terms, width="stretch")
                else:
                    st.info("No common terms were strongly matched.")

                st.write("### Common Skills Missing or Weakly Evidenced")
                missing_terms = market_fit.get("missing_common_terms", [])

                if missing_terms:
                    st.dataframe(missing_terms, width="stretch")
                else:
                    st.success("No common missing terms detected.")

                with st.expander("Common JD terms used for scoring"):
                    common_terms = get_common_jd_terms(top_n=20)
                    st.write("Required skills")
                    st.dataframe(common_terms.get("required_skills", []), width="stretch")
                    st.write("Tools and technologies")
                    st.dataframe(common_terms.get("tools_technologies", []), width="stretch")
                    st.write("Preferred skills")
                    st.dataframe(common_terms.get("preferred_skills", []), width="stretch")
                    st.write("Soft skills")
                    st.dataframe(common_terms.get("soft_skills", []), width="stretch")

            except Exception as exc:
                st.warning(f"Could not calculate market fit score: {exc}")
    else:
        st.info("Upload or paste a resume above to calculate your market fit score.")

    # -----------------------------------------------------------------------
    # Analyzed JD records
    # -----------------------------------------------------------------------

    st.divider()
    st.subheader("Analyzed Job Descriptions")

    if not saved_jds:
        st.caption("No analyzed job descriptions saved yet.")
    else:
        for jd_id, application_id, title, company, source_type, created_at in saved_jds[:20]:
            label = f"{title or 'Untitled Job'} @ {company or 'Unknown Company'}"

            with st.expander(label):
                saved_jd = get_job_description_by_id(jd_id)

                if saved_jd:
                    st.write(f"**Linked application session:** {saved_jd.get('application_id', '')}")
                    st.write(f"**Source type:** {saved_jd.get('source_type', '')}")
                    st.write(f"**Created:** {saved_jd.get('created_at', '')}")

                    st.write("**JD Profile**")
                    st.json(saved_jd.get("jd_profile", {}))

                    col_a, col_b = st.columns(2)

                    with col_a:
                        if st.button("Re-index JD", key=f"reindex_jd_{jd_id}", width="stretch"):
                            chunk_count = index_job_description_to_chroma(jd_id)
                            st.success(f"Re-indexed {chunk_count} chunks.")
                            st.rerun()

                    with col_b:
                        if st.button("Remove from RAG Library", key=f"delete_jd_{jd_id}", width="stretch"):
                            delete_job_description_from_chroma(jd_id)
                            delete_job_description(jd_id)
                            st.success("Removed job description and vector chunks from RAG library.")
                            st.rerun()

    # -----------------------------------------------------------------------
    # Persistent RAG chatbot
    # -----------------------------------------------------------------------

    st.divider()
    st.subheader("RAG Chatbot Across Analyzed Jobs")

    st.caption(
        "This chat history is saved globally for the Job Market Insights page. "
        "The chatbot uses all indexed analyzed job descriptions and the market comparison resume if one is loaded."
    )

    rag_messages = get_rag_chat_messages(limit=80)

    if rag_messages:
        for message in rag_messages:
            if message["role"] == "user":
                st.markdown(f"**You:** {message['content']}")
            else:
                st.markdown(f"**AI:** {message['content']}")
    else:
        st.caption("No RAG questions asked yet.")

    rag_question = st.text_input(
        "Ask a market/RAG question",
        placeholder="Example: Based on my uploaded resume, what common skills should I strengthen?",
        key="rag_market_question",
    )

    rag_chat_col, rag_clear_col = st.columns([0.75, 0.25])

    with rag_chat_col:
        if st.button("Ask Chroma RAG", width="stretch"):
            try:
                reset_call_ledger()
                answer = answer_jd_library_question_chroma(
                    rag_question,
                    resume_profile=st.session_state.get("rag_resume_profile"),
                    top_k=6,
                )

                add_rag_chat_message("user", rag_question)
                add_rag_chat_message("assistant", answer)

                append_api_usage(
                    application_id=None,
                    action="ask_chroma_rag",
                    report=None,
                )

                st.rerun()

            except ValueError as exc:
                st.warning(str(exc))
            except RuntimeError as exc:
                st.error(f"LLM/API error: {exc}")
            except Exception as exc:
                st.error(f"Unexpected error while answering Chroma RAG question: {exc}")

        render_ai_action_subtotal(
            application_id=None,
            actions=["ask_chroma_rag"],
            label="Ask Chroma RAG subtotal",
        )

    with rag_clear_col:
        if st.button("Clear RAG Chat", width="stretch"):
            clear_rag_chat_history()
            st.rerun()
elif page == "Profile & Evidence":
    st.divider()
    st.header("Profile & Evidence Library")
    from tailoring.canonical_evidence_library_ui_b235 import render_history
    render_history(st)

    st.caption(
        "Add truthful evidence that may not fit into your current one-page resume. "
        "The app can use this later to recommend which projects or skills to include "
        "without inventing experience."
    )

    render_application_profile()
    render_browser_capture_inbox()

    render_phase9f_master_resume()

    st.divider()

    profile_format_preferences = get_resume_format_preferences()

    st.subheader("Résumé Format Preferences")
    st.caption(
        "These are profile defaults for new renders. Canonical evidence stores "
        "facts only; Python adds separators and chooses one/two-line layout."
    )
    with st.form("resume_format_preferences_form"):
        profile_layout_labels = ["Auto", "Stacked", "Inline"]
        saved_profile_layout = str(
            profile_format_preferences.get("project_header_layout") or "auto"
        ).strip().lower()
        default_profile_layout = (
            "Stacked"
            if saved_profile_layout == "stacked"
            else "Inline"
            if saved_profile_layout == "inline"
            else "Auto"
        )
        profile_layout_label = st.radio(
            "Default project header layout",
            profile_layout_labels,
            index=profile_layout_labels.index(default_profile_layout),
            horizontal=True,
            help=(
                "Auto prefers stacked metadata, then tries inline formatting "
                "before evidence-removing fit changes if one-page fit needs space."
            ),
        )

        profile_style_labels = ["Pipes", "Parentheses (legacy)"]
        saved_profile_style = str(
            profile_format_preferences.get("project_metadata_style") or "pipes"
        ).strip().lower()
        default_profile_style = (
            "Parentheses (legacy)"
            if saved_profile_style == "parentheses"
            else "Pipes"
        )
        profile_style_label = st.radio(
            "Default project metadata style",
            profile_style_labels,
            index=profile_style_labels.index(default_profile_style),
            horizontal=True,
        )

        if st.form_submit_button("Save résumé format preferences"):
            update_resume_format_preferences(
                project_header_layout=(
                    "stacked"
                    if profile_layout_label == "Stacked"
                    else "inline"
                    if profile_layout_label == "Inline"
                    else "auto"
                ),
                project_metadata_style=(
                    "parentheses"
                    if profile_style_label == "Parentheses (legacy)"
                    else "pipes"
                ),
            )
            st.success("Résumé format preferences saved.")
            st.rerun()

    st.caption(
        "Pipe convention: commas stay within a group; pipes separate groups. "
        "Example: CyberSphere | Unity Engine, C# | Team of 2 | "
        "Published on Google Play."
    )

    # profile-evidence-jobfinder-work-v1
    from tailoring.profile_evidence_jobfinder_work_ui import render_job_finder_evidence_quick_add
    render_job_finder_evidence_quick_add()
    st.divider()

    st.subheader("Add Evidence Item")
    st.caption(
        "For Project evidence, bullet order matters. "
        "The first canonical bullet is the project lead and is shown first "
        "in tailored résumés whenever that bullet is selected."
    )

    with st.form("add_evidence_form"):
        category = st.selectbox(
            "Category",
            ["Project", "Internship", "Work Experience", "Coursework", "Certification", "Skill", "Achievement", "Other"],
        )

        title = st.text_input(
            "Title",
            placeholder="Example: Job AI Helper",
            help=(
                "For Projects, enter only the semantic project name here. "
                "Do not include '(Python, Team of 4)' or pipe metadata."
            ),
        )
        subtitle = ""
        resume_header_tools_text = ""
        resume_header_context_text = ""
        if category == "Project":
            subtitle = st.text_input(
                "Project subtitle, optional",
                placeholder="Example: IT Service Request Tracker",
            )
            resume_header_tools_text = st.text_input(
                "Résumé header technologies, comma-separated, optional",
                placeholder=(
                    "Example: React, TypeScript, FastAPI, PostgreSQL, Docker"
                ),
                help=(
                    "This is the compact presentation subset shown in the "
                    "project header. Leave blank to fall back to canonical "
                    "Tools/technologies."
                ),
            )
            resume_header_context_text = st.text_area(
                "Résumé header context groups, one per line, optional",
                height=90,
                placeholder="Team of 2\nPublished on Google Play",
                help=(
                    "Each non-empty line becomes its own metadata group. "
                    "Python inserts pipes between groups."
                ),
            )

        period = st.text_input(
            "Date / Period, optional",
            placeholder="Example: Jun 2024 – Jul 2024",
        )

        description = st.text_area(
            "What did you actually do?",
            height=160,
            placeholder="Describe real work done. Do not include fake experience.",
        )

        skills_text = st.text_input(
            "Supported capabilities, comma-separated",
            placeholder="Example: Python, Streamlit, RAG, prompt engineering",
            help="Supported capabilities map this evidence to internal taxonomy and JD scoring. They do not automatically appear in résumé Skills.",
        )

        tools_text = st.text_input(
            "Tools / technologies used, comma-separated",
            placeholder="Example: OpenAI API, SQLite, ChromaDB",
            help="Record concrete technologies used in this evidence. Authenticated technologies can be considered for résumé Skills; the optional header field controls project-header display.",
        )

        impact = st.text_area(
            "Impact or scope",
            height=90,
            placeholder="Example: Supports resume-job analysis, cover letter generation, and saved sessions.",
        )

        submitted = st.form_submit_button("Save Evidence")

        if submitted:
            try:
                skills = [item.strip() for item in skills_text.split(",") if item.strip()]
                tools = [item.strip() for item in tools_text.split(",") if item.strip()]

                create_evidence_item(
                    category=category,
                    title=title,
                    subtitle=subtitle,
                    description=description,
                    period=period,
                    skills=skills,
                    tools=tools,
                    resume_header_tools=[
                        item.strip()
                        for item in resume_header_tools_text.split(",")
                        if item.strip()
                    ],
                    resume_header_context=[
                        line.strip()
                        for line in resume_header_context_text.splitlines()
                        if line.strip()
                    ],
                    impact=impact,
                    source_type="manual",
                )

                st.success("Evidence item saved.")
                st.rerun()

            except ValueError as exc:
                st.warning(str(exc))
            except Exception as exc:
                st.error(f"Unexpected error while saving evidence: {exc}")


    st.divider()
    st.subheader("Saved Evidence")

    if st.button(
        "Migrate legacy project title metadata",
        key="migrate_legacy_project_title_metadata",
        help=(
            "Moves simple trailing parentheses such as "
            "'CyberSphere (Unity Engine, Team of 2)' into structured header "
            "fields. Evidence IDs, bullets, canonical tools, and provenance "
            "are preserved."
        ),
    ):
        migrated_count = migrate_legacy_project_titles_to_structured_metadata()
        if migrated_count:
            st.success(
                f"Migrated {migrated_count} legacy Project title"
                f"{'s' if migrated_count != 1 else ''}."
            )
            st.rerun()
        else:
            st.info("No unmigrated legacy Project titles were found.")

    evidence_sort_mode = st.selectbox(
    "Evidence display order",
    [
        "Earliest period first",
        "Newest period first",
        "Recently edited first",
    ],
)

    if evidence_sort_mode == "Earliest period first":
        evidence_items = get_evidence_items(
            limit=100,
            sort_by_period=True,
            period_order="earliest_first",
        )
    elif evidence_sort_mode == "Newest period first":
        evidence_items = get_evidence_items(
            limit=100,
            sort_by_period=True,
            period_order="newest_first",
        )
    else:
        evidence_items = get_evidence_items(limit=100)

   # evidence_items = get_evidence_items(limit=100)

    if not evidence_items:
        st.info("No evidence items saved yet.")
    else:
        # saved-evidence-grouped-display-v1
        from tailoring.profile_evidence_saved_groups import (
            ordered_saved_evidence_items,
            saved_evidence_group,
            saved_evidence_group_heading,
            saved_evidence_item_label,
        )
        _visible_saved_evidence_group = None
        for item in ordered_saved_evidence_items(evidence_items):
            _saved_evidence_group = saved_evidence_group(item)
            if _saved_evidence_group != _visible_saved_evidence_group:
                if _visible_saved_evidence_group is not None:
                    st.divider()
                st.markdown("#### " + saved_evidence_group_heading(_saved_evidence_group))
                _visible_saved_evidence_group = _saved_evidence_group
            item_label = saved_evidence_item_label(item)
            if item.get("category") == "Project":
                item_label = project_evidence_preview(
                    item,
                    style=profile_format_preferences.get(
                        "project_metadata_style",
                        "pipes",
                    ),
                )
            # Work/project/skill headings already identify the type.
            _saved_display_label = (
                f"{item['category']}: {item_label}"
                if _saved_evidence_group == "other" else item_label
            )
            with st.expander(_saved_display_label):

                description = str(item.get("description", "")).strip()

                if description:
                    lines = [line.strip() for line in description.splitlines() if line.strip()]

                    if lines:
                        for line_index, line in enumerate(lines):
                            cleaned_line = line.lstrip("•-* ").strip()

                            if cleaned_line:
                                if (
                                    item.get("category") == "Project"
                                    and line_index == 0
                                ):
                                    st.markdown(
                                        f"- **Lead:** {cleaned_line}"
                                    )
                                else:
                                    st.markdown(f"- {cleaned_line}")
                    else:
                        st.write(description)

                if item.get("subtitle"):
                    st.write("**Subtitle:** " + item["subtitle"])

                if item.get("resume_header_tools"):
                    st.write(
                        "**Résumé header technologies:** "
                        + ", ".join(item["resume_header_tools"])
                    )

                if item.get("resume_header_context"):
                    st.write(
                        "**Résumé header context:** "
                        + " | ".join(item["resume_header_context"])
                    )

                if item.get("period"):
                    st.write("**Period:** " + item["period"])

                if item.get("skills"):
                    st.write("**Skills:** " + ", ".join(item["skills"]))

                if item.get("tools"):
                    st.write("**Tools:** " + ", ".join(item["tools"]))

                if item.get("impact"):
                    st.write("**Impact/scope:** " + item["impact"])

                # with st.expander("Debug raw evidence value"):
                #     st.code(item.get("description", ""), language=None)

                st.divider()

                if item.get("category") == "Project":
                    with st.expander("Suggest canonical CAR bullets"):
                        st.caption(
                            "Uses the current Evidence Library description, skills, tools, and impact "
                            "to suggest stable master bullets. Review before saving."
                        )

                        suggestion_key = f"canonical_bullet_suggestion_{item['id']}"

                        if st.button(
                            "Suggest canonical bullets",
                            key=f"suggest_canonical_bullets_{item['id']}",
                            width="stretch",
                        ):
                            try:
                                reset_call_ledger()
                                with st.spinner("Suggesting canonical bullets..."):
                                    suggestion = suggest_canonical_project_bullets(
                                        title=item.get("title", ""),
                                        period=item.get("period", ""),
                                        description=item.get("description", ""),
                                        skills=item.get("skills", []),
                                        tools=item.get("tools", []),
                                        impact=item.get("impact", ""),
                                    )

                                st.session_state[suggestion_key] = suggestion
                                append_api_usage(
                                    application_id=None,
                                    action="suggest_canonical_bullets",
                                    report=None,
                                )
                                st.rerun()

                            except ValueError as exc:
                                st.warning(str(exc))
                            except RuntimeError as exc:
                                st.error(f"LLM/API error: {exc}")
                            except Exception as exc:
                                st.error(f"Unexpected error while suggesting bullets: {exc}")

                        render_ai_action_subtotal(
                            application_id=None,
                            actions=["suggest_canonical_bullets"],
                            label="Canonical Bullet Suggestion subtotal",
                        )

                        suggestion = st.session_state.get(suggestion_key)

                        if suggestion:
                            suggested_description = canonical_bullets_to_description(suggestion)

                            st.write("**Suggested canonical bullets:**")
                            for bullet in suggestion.get("canonical_bullets", []):
                                st.markdown(f"- {bullet}")

                            if suggestion.get("notes"):
                                with st.expander("Suggestion notes"):
                                    st.json(suggestion.get("notes", []))

                            st.text_area(
                                "Suggested Evidence Library description",
                                value=suggested_description,
                                height=180,
                                key=f"suggested_canonical_description_{item['id']}",
                            )

                            if st.button(
                                "Apply suggestion to edit form",
                                key=f"apply_canonical_suggestion_{item['id']}",
                                width="stretch",
                            ):
                                st.session_state[f"edit_evidence_mode_{item['id']}"] = True
                                st.session_state[f"edit_description_{item['id']}"] = suggested_description
                                st.success("Suggestion applied to the edit form. Review it, then click Save Changes.")
                                st.rerun()

                edit_mode = st.checkbox(
                    "Edit evidence",
                    key=f"edit_evidence_mode_{item['id']}",
                )

                if edit_mode:
                    current_category = item.get("category", "Project")

                    if current_category in CATEGORY_OPTIONS:
                        category_index = CATEGORY_OPTIONS.index(current_category)
                    else:
                        category_index = 0

                    with st.form(f"edit_evidence_form_{item['id']}"):
                        edited_category = st.selectbox(
                            "Category",
                            CATEGORY_OPTIONS,
                            index=category_index,
                            key=f"edit_category_{item['id']}",
                        )

                        edited_title = st.text_input(
                            "Title",
                            value=item.get("title", ""),
                            key=f"edit_title_{item['id']}",
                            help=(
                                "For Projects, keep only the semantic project "
                                "name here; display metadata belongs below."
                            ),
                        )

                        edited_subtitle = ""
                        edited_resume_header_tools = ""
                        edited_resume_header_context = ""
                        if edited_category == "Project":
                            edited_subtitle = st.text_input(
                                "Project subtitle, optional",
                                value=item.get("subtitle", ""),
                                key=f"edit_subtitle_{item['id']}",
                            )
                            edited_resume_header_tools = st.text_input(
                                "Résumé header technologies, comma-separated, optional",
                                value=", ".join(
                                    item.get("resume_header_tools", [])
                                ),
                                key=f"edit_resume_header_tools_{item['id']}",
                                help=(
                                    "Leave blank to use canonical Tools/technologies "
                                    "as the render fallback."
                                ),
                            )
                            edited_resume_header_context = st.text_area(
                                "Résumé header context groups, one per line, optional",
                                value="\n".join(
                                    item.get("resume_header_context", [])
                                ),
                                height=90,
                                key=f"edit_resume_header_context_{item['id']}",
                            )

                        edited_period = st.text_input(
                            "Date / Period, optional",
                            value=item.get("period", ""),
                            key=f"edit_period_{item['id']}",
                        )

                        edited_description = st.text_area(
                            "Canonical bullets / master evidence",
                            value=item.get("description", ""),
                            height=180,
                            key=f"edit_description_{item['id']}",
                            help=(
                                "These are the user-approved master bullets. "
                                "The first bullet is the project lead and is shown first "
                                "in tailored résumés when selected. Tailoring should "
                                "select or lightly rephrase from these, not rewrite from scratch."
                            ),
                        )
                        if edited_category == "Project":
                            st.caption(
                                "Lead bullet: put the bullet that best summarizes "
                                "the project or your main contribution first. "
                                "It is shown first whenever it is selected."
                            )

                        edited_skills = st.text_input(
                            "Supported capabilities, comma-separated",
                            value=", ".join(item.get("skills", [])),
                            key=f"edit_skills_{item['id']}",
                            help="Supported capabilities map this evidence to internal taxonomy and JD scoring. They do not automatically appear in résumé Skills.",
                        )

                        edited_tools = st.text_input(
                            "Tools / technologies used, comma-separated",
                            value=", ".join(item.get("tools", [])),
                            key=f"edit_tools_{item['id']}",
                            help="Record concrete technologies used in this evidence. Authenticated technologies can be considered for résumé Skills; the header field controls project display.",
                        )

                        edited_impact = st.text_area(
                            "Impact or scope",
                            value=item.get("impact", ""),
                            height=90,
                            key=f"edit_impact_{item['id']}",
                        )

                        save_changes = st.form_submit_button("Save Changes")

                        if save_changes:
                            try:
                                update_evidence_item(
                                    item["id"],
                                    category=edited_category,
                                    title=edited_title,
                                    subtitle=edited_subtitle,
                                    description=edited_description,
                                    period=edited_period,
                                    skills=[
                                        skill.strip()
                                        for skill in edited_skills.split(",")
                                        if skill.strip()
                                    ],
                                    tools=[
                                        tool.strip()
                                        for tool in edited_tools.split(",")
                                        if tool.strip()
                                    ],
                                    resume_header_tools=[
                                        tool.strip()
                                        for tool in edited_resume_header_tools.split(",")
                                        if tool.strip()
                                    ],
                                    resume_header_context=[
                                        line.strip()
                                        for line in edited_resume_header_context.splitlines()
                                        if line.strip()
                                    ],
                                    impact=edited_impact,
                                    source_type=item.get("source_type", "manual"),
                                )

                                st.success("Evidence updated.")
                                st.rerun()

                            except ValueError as exc:
                                st.warning(str(exc))

                            except Exception as exc:
                                st.error(f"Unexpected error while updating evidence: {exc}")

                st.divider()

                delete_col, spacer_col = st.columns([0.25, 0.75])

                with delete_col:
                    if st.button(
                        "Delete Evidence",
                        key=f"delete_evidence_{item['id']}",
                        width="stretch",
                    ):
                        delete_evidence_item(item["id"])
                        st.success("Evidence deleted.")
                        st.rerun()
        # for item in evidence_items:
        #     with st.expander(f"{item['category']}: {item['title']}"):
        #         st.write(item["description"])

        #         if item.get("skills"):
        #             st.write("**Skills:** " + ", ".join(item["skills"]))

        #         if item.get("tools"):
        #             st.write("**Tools:** " + ", ".join(item["tools"]))

        #         if item.get("impact"):
        #             st.write("**Impact/scope:** " + item["impact"])

        #         if st.button("Delete Evidence", key=f"delete_evidence_{item['id']}", width="stretch"):
        #             delete_evidence_item(item["id"])
        #             st.success("Evidence deleted.")
        #             st.rerun()
