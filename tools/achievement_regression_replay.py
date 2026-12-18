"""Load public uniqueness fixtures or extract a private, reviewable replay packet."""
from __future__ import annotations

import argparse
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import os
from itertools import combinations
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory

from tools import b247a_cross_profile_benchmark as benchmark
from tools.b247a_cross_profile_benchmark import emit, load, outside, require, scope, sha
from tailoring.claim_observations_b250a import analyze_project
from tailoring.final_uniqueness_b249d import audit_bytes
from tailoring.phase9f_bullet_redundancy import achievement_relationship

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "ci_fixtures" / "b250c6_achievement_regressions.json"


def load_fixture(path=FIXTURE):
    fixture = load(path)
    require(fixture.get("schema_version") == 1, "Unknown achievement fixture schema")
    require({"navigation", "web", "cross_profile"} <= fixture.get("cases", {}).keys(),
            "Required achievement regression cases are missing")
    navigation = fixture["cases"]["navigation"]
    require(all(navigation.get(field) for field in ("project", "base", "library", "complement", "requirements", "recorded")),
            "Navigation case lacks source, JD or fitting inputs")
    return fixture


PRIVATE_ROOT = ROOT / ".private-replay"


def private_path(path):
    """Contain sensitive output in the ignored tier and reject tracked paths."""
    resolved = Path(path).resolve()
    require(resolved.is_relative_to(PRIVATE_ROOT) and resolved != PRIVATE_ROOT,
            "Use a child of the repository's .private-replay directory")
    relative = resolved.relative_to(ROOT).as_posix()
    tracked = subprocess.check_output(["git", "ls-files", "-z", "--", relative], cwd=ROOT)
    ignore = subprocess.run(["git", "check-ignore", "--no-index", "-q", "--", relative],
                            cwd=ROOT, capture_output=True, check=False)
    require(not tracked and ignore.returncode == 0, "Private replay path is tracked or is not Git-ignored")
    return resolved


def replay_allocation(selected_pairs, mode, maximum):
    from tailoring.deterministic_bullet_allocation import build_deterministic_bullet_allocation

    return build_deterministic_bullet_allocation(
        selected_pairs=selected_pairs, allocation_mode=mode, max_bullets_per_project=maximum,
    )


def replay_prefit(projects, *, locked=False):
    from tailoring.phase9f_prefit_dedupe_v39 import dedupe_prepared_projects

    return dedupe_prepared_projects(projects, enabled=not locked)


def _fields(source, fields):
    return {key: source[key] for key in fields if key in source}


def _minimized_bundle(bundle):
    """Keep exact replay inputs and discard unrelated diagnostic sections."""
    original_report = bundle["analysis_report"]
    report = _fields(original_report, (
        "raw_jd_text", "jd_profile", "resume_profile", "stable_analysis", "frozen_initial_resume_report",
    ))
    report["meta"] = _fields(original_report.get("meta") or {}, (
        "phase9f_b_document_score_provenance", "jd_user_inputs", "document_analysis",
    ))
    original_fit = bundle["one_page_fitting_result"]
    fit = _fields(original_fit, (
        "generation_id", "fit_one_page", "page_count", "tailored_projects_used",
        "tailored_skills_used", "section_locks", "layout_geometry", "project_header_layout_used",
    ))
    snapshot = original_fit["fitting_input_snapshot"]
    fit["fitting_input_snapshot"] = {
        "source_artifact": _fields(snapshot["source_artifact"], ("artifact_type", "sha256", "byte_size")),
        "fitter_invocation": snapshot.get("fitter_invocation", {}),
    }
    decision = (original_fit.get("b228_base_preservation") or {}).get("fitted_candidate_vs_selected_base")
    if decision:
        fit["b228_base_preservation"] = {"fitted_candidate_vs_selected_base": _fields(decision, (
            "application_id", "generation_id", "candidate_docx_sha256", "base_docx_sha256",
            "jd_sha256", "before_score", "after_score",
        ))}
    return {
        "debug_meta": _fields(bundle["debug_meta"], ("application_id",)),
        "analysis_report": report,
        "one_page_fitting_result": fit,
        "project_tailoring_inputs": _fields(bundle["project_tailoring_inputs"], ("evidence_items",)),
        **_fields(bundle, ("tailored_projects_result", "tailored_skills_result",
                           "generation_settings_provenance_v312b214")),
    }


def _minimized_receipt(receipt):
    subset = _fields(receipt, ("application_id", "generation_id", "comparison_valid", "fit_one_page", "page_count"))
    document = receipt.get("document_analysis") or {}
    subset["document_analysis"] = {
        **_fields(document, ("final_document_sha256",)),
        "final": _fields(document.get("final") or {}, ("jd_text_sha256",)),
    }
    subset["starting_document_contract"] = _fields(
        receipt.get("starting_document_contract") or {}, ("selected_base_docx_sha256",),
    )
    return subset


def freeze_private(spec_paths, destination):
    """Capture independently replayable B2.47a cases without copying debug bundles."""
    destination = private_path(destination)
    require(not destination.exists(), "Choose a new private packet directory")
    packets = []
    for spec in spec_paths:
        spec = Path(spec).resolve()
        inventory = load(spec)
        require(inventory.get("version") == benchmark.VERSION, "Unexpected case inventory version")
        for case in inventory["cases"]:
            def read_artifact(key):
                return benchmark.source_path(case[key], spec.parent).read_bytes()

            bundle = json.loads(read_artifact("bundle").decode("utf-8-sig"))
            content = {key: read_artifact(key) for key in ("base_docx", "final_docx")}
            receipt = json.loads(read_artifact("phase8").decode("utf-8-sig")) if case.get("phase8") else None
            identity = benchmark.validate(case, bundle, content["base_docx"], content["final_docx"], receipt, allow_additional=True)
            minimized = _minimized_bundle(bundle)
            reduced_receipt = _minimized_receipt(receipt) if receipt is not None else None
            require(benchmark.validate(case, minimized, content["base_docx"], content["final_docx"], reduced_receipt,
                                       allow_additional=True)
                    == identity, "Minimization changed an authenticated case identity")
            content["bundle"] = benchmark.canonical(minimized)
            if reduced_receipt is not None:
                content["phase8"] = benchmark.canonical(reduced_receipt)
            packets.append((case, identity, content))

    case_ids = [case["case_id"] for case, _, _ in packets]
    require(case_ids and len(set(case_ids)) == len(case_ids), "Missing or repeated exact cases")
    destination.mkdir(parents=True, exist_ok=False)
    cases = []
    for case, identity, content in packets:
        folder = destination / case["case_id"]
        folder.mkdir()
        files = {}
        for kind, data in content.items():
            suffix = ".docx" if kind.endswith("docx") else ".json"
            file = folder / (kind + suffix)
            with file.open("xb") as stream:
                stream.write(data)
            files[kind] = {"path": file.relative_to(destination).as_posix(), "sha256": sha(data), "size": len(data)}
        cases.append({**_fields(case, ("case_id", "profile", "application_id", "generation_id")),
                      "protected_claims": case.get("protected_claims", []),
                      "protected_skills": case.get("protected_skills", []),
                      "files": files, "identity": identity})
    emit(destination / "manifest.json", benchmark.seal({
        "version": benchmark.VERSION, "cases": cases, "complete": set(case_ids) == set(benchmark.REQUIRED),
    }))
    benchmark.packet_cases(destination, allow_additional=True)
    return case_ids


def replay_private(packet):
    """Run production allocation, preparation, optimizer screening and exact DOCX verification."""
    _, cases = benchmark.packet_cases(private_path(packet), allow_additional=True)
    results = []
    with TemporaryDirectory(prefix="fixed-replay-") as folder, benchmark.native_guard():
        from tailoring.project_section_tailor import build_project_candidate_pool, _select_candidates_from_ranking

        for case, bundle, content in cases:
            path = Path(folder) / case["case_id"]
            path.mkdir()
            result = benchmark.evaluate(case, bundle, content, path, with_screen=True)
            require(result["screening"]["status"] == "screened_fixed_frontier", "Private optimizer screening failed")
            saved = bundle["tailored_projects_result"]
            selection = saved["selection_debug"]
            allocation_settings = saved["deterministic_rule_debug"]["bullet_allocation"]
            pool = build_project_candidate_pool(
                resume_profile=bundle["analysis_report"]["resume_profile"],
                evidence_items=bundle["project_tailoring_inputs"]["evidence_items"],
            )
            pairs = _select_candidates_from_ranking(
                ranked_rows=saved["candidate_project_ranking"], project_candidates=pool,
                selected_count=selection["selected_project_count"],
            )
            allocation = replay_allocation(pairs, allocation_settings["allocation_mode"],
                                          allocation_settings["max_bullets_per_project"])
            require(len(allocation["projects"]) == selection["selected_project_count"],
                    "Private candidate allocation no longer matches the frozen project count")
            fit = bundle["one_page_fitting_result"]
            projects = replay_prefit(saved, locked=bool((fit.get("section_locks") or {}).get("lock_projects")))
            audit = audit_bytes(content["final_docx"])
            require(audit["status"] == "checked" or result["fresh_approval_ready"] is False,
                    "Production Phase 8 allowed a historical DOCX that failed uniqueness")
            results.append({
                "case": case["case_id"], "allocation_projects": len(allocation["projects"]),
                "prefit": projects["_v39_auto_dedupe"]["status"], "saved_docx_audit": audit["status"],
                "saved_docx_duplicates": len(audit["confirmed"]), "saved_pages": result["saved_page_count"],
                "claim_review_count": result["claim_review_required_count"],
                "phase8_approval_ready": result["fresh_approval_ready"],
                "scores": result["final"]["metrics"],
            })
    return results


def replay_command(args):
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    if not args or args[0] not in {"public", "pack", "private"}:
        return None
    parser = argparse.ArgumentParser(prog="achievement_regression_replay")
    sub = parser.add_subparsers(dest="tier", required=True)
    public = sub.add_parser("public", help="Run the synthetic CI replay")
    public.add_argument("--native", action="store_true")
    pack = sub.add_parser("pack", help="Freeze minimized exact inputs into the ignored private tier")
    pack.add_argument("--spec", type=Path, action="append", required=True)
    pack.add_argument("--packet", type=Path, required=True)
    private = sub.add_parser("private", help="Run offline exact-DOCX and fixed-frontier replay")
    private.add_argument("--packet", type=Path, required=True)
    options = parser.parse_args(args)
    if options.tier == "public":
        modules = ["tests.test_b250c6_achievement_regressions"]
        if options.native:
            modules.append("tests.native_achievement_regressions")
        import unittest

        suite = unittest.defaultTestLoader.loadTestsFromNames(modules)
        return int(not unittest.TextTestRunner().run(suite).wasSuccessful())
    # Imported private datasets can contain sensitive exception text. Avoid console disclosure.
    try:
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            result = (freeze_private(options.spec, options.packet) if options.tier == "pack"
                      else replay_private(options.packet))
    except benchmark.Blocked:
        parser.exit(2, "Private replay blocked by input, integrity, or production verification checks.\n")
    except (KeyError, OSError, ValueError, TypeError):
        parser.exit(2, "Private replay could not load or verify an exact input. Review the local packet.\n")
    print(json.dumps(result, indent=2))
    return 0


def extract(*, database, application_id, base, final, bundle, projects):
    from io import BytesIO

    from docx import Document

    data = load(bundle)
    fit = data["one_page_fitting_result"]
    gid = fit["generation_id"]
    require(data["debug_meta"]["application_id"] == application_id, "Debug bundle refers to a different application")
    final_bytes = final.read_bytes()
    base_bytes = base.read_bytes()
    recorded_base = fit["fitting_input_snapshot"]["source_artifact"]["sha256"]
    db_path = database.resolve(strict=True)
    wal = db_path.with_name(db_path.name + "-wal")
    require(not wal.is_file() or wal.stat().st_size == 0, "Use a consistent database snapshot with an empty WAL")
    uri = db_path.as_uri() + "?mode=ro&immutable=1"
    from contextlib import closing
    from json import loads

    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        rows = db.execute("""
            SELECT v.generation_id, v.projects_json, v.fit_result_json, v.candidate_pool_json,
                   m.status, m.parent_generation_id, m.input_fingerprint
              FROM application_tailoring_versions AS v
              LEFT JOIN application_tailoring_generation_meta AS m
                ON v.application_id = m.application_id AND v.generation_id = m.generation_id
             WHERE v.application_id = ? AND v.projects_json IS NOT NULL
             ORDER BY v.id DESC
        """, (application_id,)).fetchall()
        selected = next((row for row in rows if row[0] == gid), None)
        require(selected, "Missing matching saved Projects selection")
        verification_rows = db.execute("""
            SELECT result_json FROM application_tailoring_verifications
            WHERE application_id = ? AND generation_id = ? ORDER BY id DESC
        """, (application_id, gid)).fetchall()

    digest = sha(final_bytes)
    preservation = (fit.get("b228_base_preservation") or {}).get("fitted_candidate_vs_selected_base") or {}
    receipt_hashes = {(loads(row[0]).get("document_analysis") or {}).get("final_document_sha256")
                      for row in verification_rows}
    require(digest in receipt_hashes or digest == preservation.get("candidate_docx_sha256"),
            "Final DOCX is missing an exact saved verification binding")
    base_paragraphs = {" ".join(p.text.split()) for p in Document(BytesIO(base_bytes)).paragraphs if p.text.strip()}
    final_paragraphs = {" ".join(p.text.lstrip("â€¢ ").split())
                        for p in Document(BytesIO(final_bytes)).paragraphs if p.text.strip()}
    saved = loads(selected[1])
    candidates = loads(selected[3]) if selected[3] else data.get("combined_project_candidate_pool")
    require(isinstance(candidates, list), "Missing saved candidate-ranking inputs")
    relevant = [row for row in saved.get("recommended_projects", []) if row.get("title") in projects]
    require({row["title"] for row in relevant} == set(projects), "One or more requested projects are missing")
    aliases = {row["title"]: f"project-{i}" for i, row in enumerate(relevant, 1)}
    extracted = []
    for row in relevant:
        title = row["title"]
        alias = aliases[title]
        source = next((c for c in candidates if c.get("title") == title), None)
        require(source is not None, f"Missing candidate input for {alias}")
        bullets = row["draft_bullets"]
        source_wording = {}
        for label, field in (("base", "resume_evidence"), ("library", "evidence_library_evidence")):
            source_wording[label] = (source.get(field) or {}).get("bullets") or []
        for wordings in source_wording.values():
            require(isinstance(wordings, list), f"Invalid source wording for {alias}")
        ranking = next((r for r in saved.get("candidate_project_ranking", []) if r.get("title") == title), None)
        require(ranking is not None, f"Missing preselection ranking for {alias}")
        extracted.append({
            "project": alias, "context": row.get("resume_header_context", []),
            "source_wording": source_wording,
            "base_phrase_check": {text: " ".join(text.split()) in base_paragraphs for text in source_wording["base"]},
            "selected": [{"wording": text, "source_ids": [f"{alias}-{label}" for label in source_wording
                                                          if text in source_wording[label]],
                          "printed": " ".join(text.split()) in final_paragraphs} for text in bullets],
            "observations": analyze_project(alias, row.get("resume_header_context", []), bullets),
            "relationships": [{"indexes": [i, j], "relationship": achievement_relationship(bullets[i], bullets[j])}
                              for i, j in combinations(range(len(bullets)), 2)],
            "ranking": {k: ranking[k] for k in ("requirement_matches", "final_score", "source") if k in ranking},
            "fitting_priorities": row.get("bullet_evidence_priorities", []),
        })
    history = [{"generation": f"generation-{i}", "status": r[4], "selected_projects_sha256": sha(r[1].encode()),
                "prefit_status": (loads(r[2]).get("v39_auto_dedupe") or {}).get("status") if r[2] else None}
               for i, r in enumerate(rows, 1) if r[1] == selected[1]]
    stable = data["analysis_report"]["stable_analysis"]
    audit = audit_bytes(final_bytes)
    return {
        "schema_version": 1, "privacy_status": "private_review_required",
        "missing_dependencies": [] if sha(base_bytes) == recorded_base else ["hash-matched frozen Selected Base"],
        "canonical_scope": scope(stable), "scoring_version": stable.get("scoring_version"),
        "recorded_redundancy_policy": (fit.get("v39_auto_dedupe") or {}).get("version"),
        "recorded_document_status": audit["status"], "recorded_document_duplicate_count": len(audit["confirmed"]),
        "fitting": fit["fitting_input_snapshot"]["fitter_invocation"],
        "section_locks": fit.get("section_locks"), "history": history, "projects": extracted,
        "invariants": ["confirmed_alternatives_share_one_slot", "partial_claim_details_survive",
                       "canonical_scope_and_required_core_evidence_are_preserved"],
    }


def main():
    import sys

    replay_status = replay_command(sys.argv[1:])
    if replay_status is not None:
        return replay_status
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--application-id", type=int, required=True)
    parser.add_argument("--project", action="append", required=True)
    for field in ("database", "base", "final", "bundle", "private-output"):
        parser.add_argument("--" + field, type=Path, required=True)
    args = parser.parse_args()
    output = outside(args.private_output, ROOT)
    data = extract(database=args.database, application_id=args.application_id, base=args.base,
                   final=args.final, bundle=args.bundle, projects=args.project)
    emit(output, data)
    print("Private packet written. Review evidence and replace private wording before adding a public fixture.")
    for dependency in data["missing_dependencies"]:
        print("Missing dependency:", dependency)
    return 2 if data["missing_dependencies"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
