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
from tailoring.phase9f_v364_document_reverify import build_frozen_selected_base_document_report
from tailoring.portfolio_quality_v312b1 import audit_fitted_portfolio_docx
from tailoring.portfolio_quality_v312b14 import review_skill_bullet_refinements
from tailoring.stable_tailoring_ranking import build_deterministic_skills_result


def digest(data):
    return sha256(data).hexdigest()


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


def replay(bundle, output, database, historical_docx, modes, *, joint_review=False):
    report = bundle["analysis_report"]
    stable = report["stable_analysis"]
    old_fit = bundle["one_page_fitting_result"]
    snapshot = old_fit["fitting_input_snapshot"]
    exact_source = snapshot["source_artifact"]
    projects = deepcopy(bundle["tailored_projects_result"])
    selected = {row["title"]: row for row in projects.get("recommended_projects", [])}
    projects.update(snapshot["caller_input"]["projects"])
    projects["recommended_projects"] = [
        {**selected.get(row["title"], {}), **row}
        for row in projects["recommended_projects"]
    ]
    saved = bundle["tailored_skills_result"]
    recomputed = build_deterministic_skills_result(
        raw_result=saved,
        resume_profile=report["resume_profile"],
        evidence_items=bundle["project_tailoring_inputs"]["evidence_items"],
        stable_analysis=stable,
        selected_projects_result=projects,
    )
    results = {
        "generation_id": old_fit["generation_id"],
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
            phase8_baseline = report if (report.get("meta") or {}).get("document_analysis") else (
                build_frozen_selected_base_document_report(
                    baseline_report=report, jd_text=report["raw_jd_text"],
                    source_artifact={**exact_source, "artifact_bytes": source[0]},
                )[0]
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
                            return build_phase8_verification(
                                baseline_report=phase8_baseline, raw_jd_text=report["raw_jd_text"],
                                generation_state={
                                    "generation_id": fitted["generation_id"], "fit_result": candidate,
                                    "projects": projects, "skills": skills,
                                },
                            )

                        try:
                            verification = verify(fitted)
                            result["phase8"] = {
                                "comparison_valid": verification.get("comparison_valid"),
                                "docx_bound": (verification.get("document_analysis") or {}).get("final_document_sha256")
                                                == result["fit"]["docx_sha256"],
                                "after": document_outcomes(verification["after_stable_analysis"]),
                            }
                            with (run_dir / "phase8.json").open("w", encoding="utf-8") as file:
                                json.dump(verification, file, ensure_ascii=False, indent=2)
                            if joint_review:
                                def render_joint(joint_projects, joint_skills):
                                    trial = generate_tailored_resume_copy_fit_one_page(
                                        saved_resume_docx_path=source_file, source_artifact_identity=exact_source,
                                        tailored_projects=joint_projects, tailored_skills=joint_skills,
                                        application_id=bundle["debug_meta"]["application_id"],
                                        generation_id=old_fit["generation_id"],
                                        **{**settings, "lock_projects": True, "lock_skills": True,
                                           "page_density_mode": "none", "allow_margin_compaction": False,
                                           "project_header_layout": fitted["project_header_layout_used"]},
                                    )
                                    trial["portfolio_quality_b1_final_audit"] = audit_fitted_portfolio_docx(trial)
                                    return trial

                                fitted["portfolio_quality_b1_final_audit"] = audit_fitted_portfolio_docx(fitted)
                                result["joint_review"] = review_skill_bullet_refinements(
                                    source_projects=projects, incumbent_fit=fitted, render=render_joint, verify=verify,
                                )
                        except (ValueError, TypeError, KeyError, OSError) as error:
                            result["phase8_error"] = str(error)
            finally:
                os.chdir(previous_dir)
        results["modes"][mode] = result
        (output / "comparison.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--database", type=Path, help="Optional read-only database containing the frozen DOCX")
    parser.add_argument("--historical-docx", type=Path)
    parser.add_argument("--modes", nargs="+", default=["jd_focused", "balanced", "preserve_supported"])
    parser.add_argument("--joint-review", action="store_true")
    args = parser.parse_args()
    bundle_bytes = args.bundle.read_bytes()
    output = args.output.resolve()
    output.mkdir(parents=True)
    results = replay(json.loads(bundle_bytes), output, args.database.resolve() if args.database else None,
                     args.historical_docx, args.modes, joint_review=args.joint_review)
    results["bundle_sha256"] = digest(bundle_bytes)
    (output / "comparison.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
