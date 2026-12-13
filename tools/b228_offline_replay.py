"""Replay saved, evidence-backed fitting inputs without generation or application writes."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import inspect
import json
import os
from pathlib import Path
import sqlite3

from parse import read_resume_docx
from resume_builder.docx_projects_skills_replacer import generate_tailored_resume_copy_fit_one_page
from tailoring.adaptive_skill_selection_v2 import apply_adaptive_skill_selection
from tailoring.document_grounded_analysis import analyze_actual_resume_against_jd, document_outcomes
from tailoring.phase8_verification import build_phase8_verification
from tailoring.phase9f_native_bonus_v312b220 import phase8_native_bonus
from tailoring.phase9f_v364_document_reverify import build_frozen_selected_base_document_report
from tailoring.portfolio_quality_v312b1 import audit_fitted_portfolio_docx
from tailoring.portfolio_quality_v312b14 import review_skill_bullet_refinements
from tailoring.stable_tailoring_ranking import build_deterministic_skills_result


def digest(data):
    return sha256(data).hexdigest()


def saved_application_bundle(database, application_id):
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        row = db.execute(
            "SELECT a.job_title, a.report_json, v.generation_id, v.projects_json, v.skills_json, "
            "v.fit_result_json, v.project_inputs_json FROM applications a "
            "JOIN application_tailoring_versions v ON v.application_id=a.id "
            "WHERE a.id=? AND v.fit_result_json IS NOT NULL AND v.skills_json IS NOT NULL "
            "ORDER BY v.id DESC LIMIT 1",
            (application_id,),
        ).fetchone()
    if not row:
        raise ValueError("No fitted generation with saved Skills was found for this application")
    title, report, generation_id, projects, skills, fit, inputs = row
    result = {
        "debug_meta": {"application_id": application_id, "job_title": title},
        "analysis_report": json.loads(report),
        "tailored_projects_result": json.loads(projects),
        "tailored_skills_result": json.loads(skills),
        "one_page_fitting_result": json.loads(fit),
        "project_tailoring_inputs": json.loads(inputs or "{}"),
    }
    result["one_page_fitting_result"]["generation_id"] = generation_id
    return result


def summarize(result):
    projects = (result.get("tailored_projects_used") or {}).get("recommended_projects", [])
    skills = (result.get("tailored_skills_used") or {}).get("skill_lines", [])
    summary = {key: result.get(key) for key in (
        "page_count", "fit_status", "fitting_search_algorithm_version", "page_fill_ratio",
        "fitting_elapsed_seconds", "render_budget_used", "restoration_candidates_rendered",
        "restored_change_count", "fitting_input_fingerprint", "layout_geometry",
    )}
    summary.update(
        project_count=len(projects),
        project_bullet_count=sum(len(project.get("draft_bullets") or []) for project in projects),
        skill_count=sum(len(line["items"]) for line in skills),
        skill_lines=skills,
    )
    return summary


def replay(bundle, output, database, historical_docx, modes, *, joint_review=False, joint_campaign=False):
    report = bundle["analysis_report"]
    stable = report["stable_analysis"]
    old_fit = bundle["one_page_fitting_result"]
    snapshot = old_fit["fitting_input_snapshot"]
    exact_source = snapshot["source_artifact"]
    projects = deepcopy(bundle["tailored_projects_result"])
    selected = {row["title"]: row for row in projects.get("recommended_projects", [])}
    caller_projects = snapshot["caller_input"]["projects"]
    # The canonical snapshot carries rendering fields only. Keep archived
    # allocation IDs and source receipts for Phase 8 lineage verification.
    projects.setdefault("deterministic_rule_debug", caller_projects.get("deterministic_rule_debug") or {})
    projects["recommended_projects"] = [
        {**selected.get(row["title"], {}), **row}
        for row in caller_projects["recommended_projects"]
    ]
    saved = bundle["tailored_skills_result"]
    recomputed = build_deterministic_skills_result(
        raw_result=saved,
        resume_profile=report["resume_profile"],
        evidence_items=bundle["project_tailoring_inputs"].get("evidence_items") or [],
        stable_analysis=stable,
        selected_projects_result=projects,
    )
    results = {
        "generation_id": old_fit["generation_id"],
        "application_id": bundle["debug_meta"]["application_id"],
        "job_title": bundle["debug_meta"].get("job_title") or report.get("jd_profile", {}).get("job_title"),
        "jd_sha256": digest(report["raw_jd_text"].encode("utf-8")),
        "scoring_version": stable["scoring_version"],
        "source_artifact": exact_source,
        "fitter_invocation": snapshot["fitter_invocation"],
        "project_policy": projects.get("adaptive_fit_selection"),
        "paid_api_calls": 0,
        "historical": summarize(old_fit),
        "saved_skill_pool": len(saved["deterministic_skill_ranking"]),
        "saved_fit_selected_support": Counter(str(row["selected_project_support"])
                                              for row in saved["deterministic_skill_ranking"]),
        "recomputed_fit_selected_support": Counter(str(row["selected_project_support"])
                                                    for row in recomputed["deterministic_skill_ranking"]),
        "modes": {},
    }
    if historical_docx:
        if historical_docx.name != Path(old_fit["docx_path"]).name:
            raise ValueError("Historical document name does not match the saved generation")
        results["historical"]["docx_sha256"] = digest(historical_docx.read_bytes())
    source_file = None
    phase8_baseline = None
    starting_contract = None
    if database:
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            source = db.execute(
                "SELECT artifact_bytes FROM global_master_resume_artifacts WHERE sha256=? AND authoritative=1",
                (exact_source["sha256"],),
            ).fetchone()
        if not source or digest(source[0]) != exact_source["sha256"] or len(source[0]) != exact_source["byte_size"]:
            raise ValueError("Exact source DOCX is unavailable")
        source_file = output / "frozen-source.docx"
        with source_file.open("xb") as file:
            file.write(source[0])
        try:
            if (report.get("meta") or {}).get("document_analysis"):
                phase8_baseline = report
            else:
                phase8_baseline, starting_contract = build_frozen_selected_base_document_report(
                    baseline_report=report, jd_text=report["raw_jd_text"],
                    source_artifact={**exact_source, "artifact_bytes": source[0]},
                )
        except (TypeError, ValueError) as error:
            results["phase8_baseline_unavailable"] = str(error)
    for mode in modes:
        # Preserve the selected Projects and the recorded fitter settings.
        # Later versions optionally recompute Skills support from these Projects.
        options = inspect.signature(apply_adaptive_skill_selection).parameters
        kwargs = {}
        if "fit_projects" in options:
            kwargs["fit_projects"] = projects
        if "stable_analysis" in options:
            kwargs["stable_analysis"] = stable
        if "allow_skills_compaction" in options:
            kwargs["allow_skills_compaction"] = snapshot["fitter_invocation"]["allow_skills_compaction"]
        skills = apply_adaptive_skill_selection(saved, mode=mode, **kwargs)
        result = {"selection": skills.get("adaptive_fit_selection"), "initial_skill_lines": skills["skill_lines"],
                  "ranking": skills["deterministic_skill_ranking"]}
        if source_file:
            acceptable = inspect.signature(generate_tailored_resume_copy_fit_one_page).parameters
            settings = {key: value for key, value in snapshot["fitter_invocation"].items() if key in acceptable}
            for key in ("max_projects", "max_bullets_per_project", "project_header_layout"):
                settings[key] = snapshot["fitter_invocation"]["requested_" + key]
            run_dir = output / mode
            run_dir.mkdir()
            previous_dir = Path.cwd()
            try:
                os.chdir(run_dir)
                fitted = generate_tailored_resume_copy_fit_one_page(
                    saved_resume_docx_path=source_file, source_artifact_identity=exact_source,
                    tailored_projects=deepcopy(projects), tailored_skills=skills,
                    application_id=bundle["debug_meta"]["application_id"],
                    generation_id=old_fit["generation_id"], **settings,
                )
                result["fit"] = summarize(fitted)
                result["attempts"] = fitted.get("attempts")
                result["skill_fit_receipt"] = fitted.get("skill_fit_receipt")
                for key in ("docx_path", "pdf_path"):
                    if fitted.get(key):
                        path = Path(fitted[key]).resolve()
                        result["fit"][key] = str(path)
                        result["fit"][key.replace("_path", "_sha256")] = digest(path.read_bytes())
                if fitted.get("fit_one_page"):
                    with Path(fitted["docx_path"]).open("rb") as file:
                        text = read_resume_docx(file, preserve_complete_text=True)
                    actual = analyze_actual_resume_against_jd(
                        resume_text=text, jd_text=report["raw_jd_text"], jd_profile=report["jd_profile"],
                        resume_profile=report["resume_profile"],
                    )["stable_analysis"]
                    result["native_document_readback"] = document_outcomes(actual)
                    if phase8_baseline:
                        def verify(candidate):
                            verification = build_phase8_verification(
                                baseline_report=phase8_baseline, raw_jd_text=report["raw_jd_text"],
                                generation_state={
                                    "generation_id": fitted["generation_id"], "fit_result": candidate,
                                    "projects": projects, "skills": skills,
                                },
                            )
                            # Every candidate uses the same authenticated frozen Selected Base.
                            # Do not construct or infer a new binding from challenger data.
                            if starting_contract:
                                verification["starting_document_contract"] = deepcopy(starting_contract)
                            return verification

                        try:
                            verification = verify(fitted)
                            if starting_contract:
                                verification["starting_document_contract"] = starting_contract
                            result["phase8"] = {
                                "comparison_valid": verification.get("comparison_valid"),
                                "docx_bound": (verification.get("document_analysis") or {}).get("final_document_sha256")
                                                == result["fit"]["docx_sha256"],
                                "after": document_outcomes(verification["after_stable_analysis"]),
                            }
                            result["phase8"]["native_bonus"] = phase8_native_bonus(
                                verification, raw_jd=report["raw_jd_text"], final_path=Path(fitted["docx_path"]),
                                selected_base_sha256=exact_source["sha256"],
                            )
                            with (run_dir / "phase8.json").open("w", encoding="utf-8") as file:
                                json.dump(verification, file, ensure_ascii=False, indent=2, default=str)
                            if joint_review or joint_campaign:
                                def render_joint(joint_projects, joint_skills, header_layout=None):
                                    trial = generate_tailored_resume_copy_fit_one_page(
                                        saved_resume_docx_path=source_file, source_artifact_identity=exact_source,
                                        tailored_projects=joint_projects, tailored_skills=joint_skills,
                                        application_id=bundle["debug_meta"]["application_id"],
                                        generation_id=old_fit["generation_id"],
                                        **{**settings, "lock_projects": True, "lock_skills": True,
                                           "page_density_mode": "none", "allow_margin_compaction": False,
                                           "project_header_layout": header_layout or fitted["project_header_layout_used"]},
                                    )
                                    trial["portfolio_quality_b1_final_audit"] = audit_fitted_portfolio_docx(trial)
                                    return trial

                                fitted["portfolio_quality_b1_final_audit"] = audit_fitted_portfolio_docx(fitted)
                                if joint_campaign:
                                    from tailoring.joint_gap_campaign_b228d5 import review
                                    def bonus_for_candidate(verification, candidate):
                                        return phase8_native_bonus(
                                            verification, raw_jd=report["raw_jd_text"],
                                            final_path=Path(candidate["docx_path"]),
                                            selected_base_sha256=exact_source["sha256"],
                                        )
                                    result["joint_campaign"] = review(
                                        source_projects=projects, incumbent_fit=fitted,
                                        render=render_joint, verify=verify, bonus=bonus_for_candidate,
                                        settings=settings,
                                    )
                                else:
                                    result["joint_review"] = review_skill_bullet_refinements(
                                        source_projects=projects, incumbent_fit=fitted, render=render_joint, verify=verify,
                                    )
                        except (ValueError, TypeError, KeyError, OSError) as error:
                            result["phase8_error"] = str(error)
            finally:
                os.chdir(previous_dir)
        results["modes"][mode] = result
        (output / "comparison.json").write_text(
            json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8",
        )
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--database", type=Path, help="Optional read-only database containing the frozen DOCX")
    parser.add_argument("--historical-docx", type=Path)
    parser.add_argument("--modes", nargs="+", default=["jd_focused", "balanced", "preserve_supported"])
    parser.add_argument("--joint-review", action="store_true")
    parser.add_argument("--joint-campaign", action="store_true", help="Run the bounded B2.28d5 offline joint gap and layout review")
    parser.add_argument("--saved-application", type=int,
                        help="Read the specified application's latest fit from the positional SQLite database")
    args = parser.parse_args()
    bundle_bytes = (
        json.dumps(saved_application_bundle(args.bundle, args.saved_application), sort_keys=True).encode("utf-8")
        if args.saved_application is not None else args.bundle.read_bytes()
    )
    output = args.output.resolve()
    output.mkdir(parents=True)
    results = replay(json.loads(bundle_bytes), output, args.database.resolve() if args.database else None,
                     args.historical_docx, args.modes, joint_review=args.joint_review, joint_campaign=args.joint_campaign)
    results["bundle_sha256"] = digest(bundle_bytes)
    (output / "comparison.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8",
    )


if __name__ == "__main__":
    main()
