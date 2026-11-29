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


def replay(bundle, output, database, historical_docx, modes):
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
    for mode in modes:
        # Preserve the selected Projects and the recorded fitter settings.
        # Later versions optionally recompute Skills support from these Projects.
        options = inspect.signature(apply_adaptive_skill_selection).parameters
        kwargs = {}
        if "fit_projects" in options:
            kwargs["fit_projects"] = projects
        if "stable_analysis" in options:
            kwargs["stable_analysis"] = stable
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
    args = parser.parse_args()
    bundle_bytes = args.bundle.read_bytes()
    output = args.output.resolve()
    output.mkdir(parents=True)
    results = replay(json.loads(bundle_bytes), output, args.database.resolve() if args.database else None,
                     args.historical_docx, args.modes)
    results["bundle_sha256"] = digest(bundle_bytes)
    (output / "comparison.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
