"""Disposable fixtures, synchronization and queue checks for the B2.54 browser harness."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import threading
from time import monotonic, sleep, time

THREE_MODES = ("three-controlled", "three-native", "three-mixed", "three-representative", "three-status")
REPRESENTATIVE = "three-representative"


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, default=str), encoding="utf-8")


def seed(root):
    """Create three independently confirmed applications using synthetic test evidence."""
    from unittest.mock import patch
    from tests import phase9f_e_test_support as support
    from database import phase9f_tailoring_execution_manager as manager
    from tests.network_guard_support import block_external_network_allow_loopback

    root = Path(root).resolve()
    if not (root / ".b254-disposable").is_file():
        raise ValueError("Disposable marker required.")
    (root / "data").mkdir()
    (root / "blueprint-artifacts").mkdir()
    db = root / "data/applications.db"
    with (block_external_network_allow_loopback(),
          patch("llm.completion", side_effect=AssertionError("Provider calls are disabled"))):
        first = support.create_d_reuse_session(
            db, source_type="global_blueprint", artifact_root=root / "blueprint-artifacts",
            confirmed_intensity="full",
        )
        apps = [first["application_id"]]
        confirm = support.confirm_phase9f_application_session
        for number in (2, 3):
            def distinct_confirmation(**kwargs):
                return confirm(**{**kwargs, "application_intent_id": f"b254-fixture-{number}"})
            with (patch.object(support, "insert_authoritative_pdf_base", return_value=first["base"]),
                  patch.object(support, "make_executable_blueprint", return_value=first["blueprint"]),
                  patch.object(support, "save_exact_jd", return_value=first["persisted_jd"]),
                  patch.object(support, "confirm_phase9f_application_session", side_effect=distinct_confirmation)):
                item = support.create_d_reuse_session(
                    db, source_type="global_blueprint", artifact_root=root / "blueprint-artifacts",
                    confirmed_intensity="full",
                )
                apps.append(item["application_id"])
        drafts = {}
        for app in apps:
            execution = manager.prepare_or_reuse_phase9f_tailoring_execution(application_id=app)["execution"]
            if not manager.is_phase9f_normal_lifecycle_execution(execution):
                raise ValueError(f"App {app}: current normal execution required.")
            result = manager.run_phase9f_normal_generation(
                application_id=app, generation_model="synthetic-fixture",
                projects_writer=lambda **kw: support._sections(kw["resume_profile"])[0],
                skills_writer=lambda **kw: support.phase9f_skills_for_document_verification(kw["resume_profile"]),
            )
            generation = result["generation"]
            if (not manager._normal_generation_matches_context(execution=execution, generation=generation)
                    or not generation.get("projects") or not generation.get("skills")):
                raise ValueError(f"App {app}: generated draft is not eligible for fitting.")
            drafts[app] = generation["generation_id"]
    if len(set(apps)) != 3 or len(set(drafts.values())) != 3:
        raise AssertionError("Three distinct application and draft identities required.")
    write_json(root / "three-fixtures.json", {"applications": apps, "drafts": drafts,
               "fixture": "synthetic shared evidence, distinct confirmed applications"})


def install_barriers(root, mode):
    """Install only in the disposable Streamlit child, never in production."""
    from database import phase9f_tailoring_execution_manager as manager
    from tailoring.fit_execution_control import FitInterrupted

    root = Path(root).resolve()
    if not (root / ".b254-disposable").is_file() or mode not in THREE_MODES:
        raise ValueError("Explicit disposable three-application mode required.")
    manifest = json.loads((root / "three-fixtures.json").read_text(encoding="utf-8"))
    apps = manifest["applications"]
    original_fit = manager.run_phase9f_normal_fit
    original_generation = manager.run_phase9f_normal_generation
    gate = root / "barriers"
    gate.mkdir(exist_ok=True)

    def wait_at_boundary(app, cancelled):
        if app not in apps:
            raise ValueError("Unexpected application in disposable replay.")
        (gate / f"{app}.arrived").touch()
        end = monotonic() + int(os.environ.get("B254_BARRIER_TIMEOUT", "3600"))
        event = threading.Event()
        while not (gate / f"{app}.release").exists():
            if cancelled():
                raise FitInterrupted("cancelled")
            if monotonic() >= end:
                raise TimeoutError("Disposable fitting barrier timed out.")
            event.wait(.1)

    def fit(**kwargs):
        if mode == REPRESENTATIVE and kwargs.get("generation_id") != manifest["drafts"].get(str(kwargs["application_id"])):
            raise ValueError("Representative fitting must use the preflighted saved draft.")
        wait_at_boundary(kwargs["application_id"], kwargs.get("cancel_requested") or (lambda: False))
        if mode == "three-status" and kwargs["application_id"] == apps[2]:
            raise ValueError("Disposable acceptance fixture failure.")
        if mode in ("three-controlled", "three-mixed", "three-status"):
            from tests.phase9f_e_test_support import write_phase9f_document_verification_fit
            source = root / "blueprint-artifacts/approved.docx"
            out = root / "controlled"
            out.mkdir(exist_ok=True)
            app = kwargs["application_id"]
            def fixture_writer(**inputs):
                return write_phase9f_document_verification_fit(
                    source, out / f"{app}.docx", out / f"{app}.pdf", **inputs,
                )
            kwargs["fit_writer"] = fixture_writer
        result = original_fit(**kwargs)
        if mode == REPRESENTATIVE:
            fit = result.get("attempted_fit_result") or result["generation"]["fit_result"]
            write_json(root / f"fit-observation-{kwargs['application_id']}.json", {
                "requested_generation": kwargs["generation_id"],
                "final_generation": result["generation"]["generation_id"],
                "fit_outcome": result.get("cache_status"),
                **fit_metrics(fit),
            })
        return result

    def generate(**kwargs):
        app = kwargs["application_id"]
        if mode == REPRESENTATIVE:
            raise AssertionError("Representative replay cannot start generation.")
        if mode == "three-mixed" and app == apps[1]:
            # Replay an already persisted synthetic generation without a provider request.
            kwargs["check_boundary"]()
            (gate / f"{app}.arrived").touch()
            end = monotonic() + int(os.environ.get("B254_BARRIER_TIMEOUT", "3600"))
            while not (gate / f"{app}.release").exists():
                kwargs["check_boundary"]()
                if monotonic() >= end:
                    raise TimeoutError("Disposable generation barrier timed out.")
                sleep(.1)
            kwargs["check_boundary"]()
            generation = manager.get_tailoring_generation(app, manifest["drafts"][str(app)])
            if not generation or generation.get("fit_result"):
                raise ValueError("Missing unfitted synthetic generation.")
            with kwargs["publication_scope"]() as check:
                check()
            return {"generation": generation}
        return original_generation(**kwargs)

    manager.run_phase9f_normal_fit = fit
    manager.run_phase9f_normal_generation = generate


def preflight_representative(root, drafts):
    """Authenticate drafts in the staged workspace before starting its server."""
    from database import phase9f_tailoring_execution_manager as manager
    from database.tailoring_generation_control import get_tailoring_generation
    from tailoring.adaptive_skill_selection_v2 import supported_skill_options

    root = Path(root).resolve()
    if root != Path.cwd().resolve() or not (root / ".b254-disposable").is_file():
        raise ValueError("Run preflight from the staged disposable workspace.")
    cases, errors = [], []
    for app, gid in drafts.items():
        try:
            prepared = manager.prepare_phase9f_tailoring_execution(app)
            execution = manager.get_phase9f_tailoring_execution(app)
            draft = get_tailoring_generation(app, gid)
            if (not manager.is_phase9f_normal_lifecycle_execution(execution)
                    or not draft or draft.get("status") != "draft"
                    or not manager._normal_generation_is_complete(draft)
                    or not manager._normal_generation_matches_context(execution=execution, generation=draft)):
                raise ValueError("Expected an editable, complete draft bound to the current execution.")
            scope = execution["section_scope"]
            projects = (draft.get("projects") or {}).get("recommended_projects") or []
            bullets = sum(len(project.get("draft_bullets") or []) for project in projects)
            skill_count = len(supported_skill_options(draft["skills"]))
            if len(projects) < 2 or bullets <= len(projects) or not skill_count:
                raise ValueError("Expected multiple projects, multiple bullets and a supported Skills ranking.")
            if not scope.get("projects_addressable") or not scope.get("skills_addressable"):
                raise ValueError("Both generated sections must be addressable.")
            cases.append({"application": app, "generation": gid, "projects": len(projects),
                          "bullets": bullets, "supported_skills": skill_count,
                          "jd_identity": execution["exact_jd_identity_fingerprint"],
                          "shared_pool": execution["evidence_snapshot_fingerprint"],
                          "draft_evidence_scope": manager.fingerprint_value({
                              "projects": [{"title": project.get("title"), "bullets": project.get("draft_bullets")}
                                           for project in projects],
                              "skills": draft["skills"].get("skill_lines"),
                          }),
                          "live_execution_identity": prepared["execution_fingerprint"]})
        except (RuntimeError, ValueError, KeyError, OSError, sqlite3.Error) as exc:
            errors.append({"application": app, "code": getattr(exc, "code", type(exc).__name__)})
    if not errors and (len({case["jd_identity"] for case in cases}) != 3
                       or len({case["draft_evidence_scope"] for case in cases}) != 3):
        errors.append({"code": "distinct_jds_and_evidence_required"})
    write_json(root / "representative-preflight.json", {"cases": cases, "errors": errors})
    if errors:
        raise ValueError(f"Representative preflight rejected {errors}.")
    write_json(root / "three-fixtures.json", {"applications": list(drafts), "drafts": drafts,
                                            "fixture": REPRESENTATIVE})


def fit_metrics(fit):
    joint = fit.get("b228_live_joint") or {}
    campaign = joint.get("campaign") or {}
    admission = campaign.get("admission") or campaign.get("pool_admission") or {}
    counters = ("constructed_candidate_count", "cheap_evaluation_count", "shortlisted_candidate_count",
                "duplicate_candidate_count", "eligible_skill_count", "screened_skill_count",
                "actual_renders", "native_verifications", "challenger_native_verifications",
                "verified_feasible_candidates", "distinct_rendered_candidate_count",
                "unexplored_shortlist_count", "candidate_cache_hits", "persisted_candidates_reused")
    cache = fit.get("b230_native_render_cache") or {}
    return {
        "joint_optimizer": {key: joint[key] for key in
                            ("effort", "status", "reason", "adopted", "render_requests") if key in joint},
        "candidate_counts": {key: admission.get(key, campaign.get(key)) for key in counters},
        "stop_reason": campaign.get("stop_reason"),
        "screening_mode": campaign.get("screening_mode"),
        "optimizer_seconds": campaign.get("elapsed_seconds"),
        "native_fit_seconds": fit.get("fitting_elapsed_seconds"),
        "render_cache": {key: value for key, value in cache.items() if type(value) in (int, bool)},
        "evidence_cache": joint.get("evidence_intelligence_cache"),
    }


def stress(root, count=16):
    """Exercise the production queue with synthetic requests in a disposable database."""
    from database.phase9f_background_jobs import BackgroundJobs, BackgroundJobStopped
    root = Path(root).resolve()
    if not (root / ".b254-disposable").is_file():
        raise ValueError("Disposable marker required.")
    (root / "data").mkdir(exist_ok=True)
    queue = BackgroundJobs(root / "data/applications.db")
    timeline = []
    def record(event, **data):
        timeline.append({"event": event, "time": time(), **data})
    ids = []
    for app in range(1, count + 1):
        job, created = queue.submit(app, {"application_id": app})
        assert created
        assert queue.submit(app, {"application_id": app}) == (job, False)
        ids.append(job)
    assert queue.cancel(3, ids[2]) == "cancelled"
    record("queued_cancel", job=ids[2])
    barrier = threading.Barrier(8)
    def claim():
        barrier.wait(timeout=15)
        return queue.claim()
    with ThreadPoolExecutor(max_workers=8) as pool:
        claims = list(pool.map(lambda _: claim(), range(8)))
    active = [job for job in claims if job]
    assert len(active) == 1 and active[0]["id"] == ids[0]
    job = active[0]
    record("concurrent_claim", job=job["id"], owner=job["owner"])
    assert queue.cancel(1, job["id"]) == "cancellation_requested"
    assert queue.stop_requested(job)
    queue.finish(job, status="cancelled")
    seen = []
    while (job := queue.claim()) is not None:
        seen.append(job["id"])
        wrong = {**job, "owner": "not-the-owner"}
        try:
            queue.finish(wrong, status="completed", result="wrong")
        except BackgroundJobStopped:
            pass
        else:
            raise AssertionError("A different owner finished the job.")
        queue.finish(job, status="completed", result=f"generation-{job['application_id']}")
        record("completed", job=job["id"], application=job["application_id"])
    assert seen == [job for n, job in enumerate(ids) if n not in (0, 2)]
    submit_barrier = threading.Barrier(8)
    def submit_same():
        submit_barrier.wait(timeout=15)
        return queue.submit(count + 1, {"application_id": count + 1})
    with ThreadPoolExecutor(max_workers=8) as pool:
        submissions = list(pool.map(lambda _: submit_same(), range(8)))
    assert len({job_id for job_id, _ in submissions}) == 1
    assert sum(created for _, created in submissions) == 1
    extra = queue.claim()
    assert extra["id"] == submissions[0][0]
    queue.finish(extra, status="completed", result=f"generation-{count + 1}")
    record("concurrent_submission", job=extra["id"], attempts=len(submissions))
    with closing(sqlite3.connect(queue.path)) as con:
        rows = con.execute("SELECT application_id,status,result_generation_id FROM jobs ORDER BY sequence").fetchall()
    assert all(result == f"generation-{app}" for app, status, result in rows if status == "completed")
    write_json(root / "queue-stress.json", {"status": "passed", "rows": rows, "timeline": timeline})


def verify_outputs(root, *, require_joint=False, representative=False):
    """Read back published artifacts and the actual Phase 8 receipts from the clone."""
    import fitz
    root = Path(root).resolve()
    if not (root / ".b254-disposable").is_file():
        raise ValueError("Disposable marker required.")
    def read_only(path):
        return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    def artifact(value):
        path = Path(value)
        path = (path if path.is_absolute() else root / path).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("Artifact is missing or outside the disposable workspace.")
        return path
    db = root / "data/applications.db"
    with (closing(read_only(db)) as con,
          closing(read_only(db.with_suffix(db.suffix + ".tailoring-jobs.sqlite3"))) as queue):
        jobs = queue.execute("SELECT application_id,status,result_generation_id,request,"
                             "submitted,started,ended,stage_seconds,partial_usage FROM jobs ORDER BY sequence").fetchall()
        assert len(jobs) == 3 and len({j[0] for j in jobs}) == 3
        results = []
        for app, status, gid, request, submitted, started, ended, stage_seconds, usage in jobs:
            assert status == "completed" and gid
            request = json.loads(request)
            row = con.execute("SELECT fit_result_json,docx_path,pdf_path FROM application_tailoring_versions "
                              "WHERE application_id=? AND generation_id=?", (app, gid)).fetchone()
            assert row, f"App {app}: published generation missing"
            if request["generate_only"]:
                assert not row[0] and not row[1], f"App {app}: generation-only result unexpectedly fitted"
                results.append({"application": app, "generation": gid, "kind": "generated"})
                continue
            fit = json.loads(row[0] or "{}")
            assert fit.get("fit_one_page") is True and fit.get("page_count") == 1
            observation_path = root / f"fit-observation-{app}.json"
            observation = json.loads(observation_path.read_text(encoding="utf-8")) if representative else None
            if representative:
                assert observation["final_generation"] == gid
                assert observation["requested_generation"] == request["generation_id"]
                assert not usage, f"App {app}: unexpected provider usage receipt"
            elif require_joint:
                assert "b228_live_joint" in fit, f"App {app}: joint optimizer receipt missing"
            docx, pdf = artifact(row[1]), artifact(row[2])
            digest = sha256(docx.read_bytes()).hexdigest()
            with fitz.open(pdf) as rendered:
                assert len(rendered) == 1, f"App {app}: PDF is not one page"
            receipt = con.execute("SELECT result_json FROM application_tailoring_verifications "
                                  "WHERE application_id=? AND generation_id=? ORDER BY id DESC LIMIT 1",
                                  (app, gid)).fetchone()
            assert receipt, f"App {app}: Phase 8 receipt missing"
            verification = json.loads(receipt[0])
            assert verification["document_analysis"]["final_document_sha256"] == digest
            assert verification["comparison_valid"] is True
            scores = verification["after_stable_analysis"]
            bestof = []
            if con.execute("SELECT 1 FROM sqlite_master WHERE name='phase9f_bestof_display_receipts'").fetchone():
                for mode, payload in con.execute(
                    "SELECT run_mode,result_json FROM phase9f_bestof_display_receipts "
                    "WHERE application_id=? AND generation_id=? AND docx_sha256=? "
                    "AND context NOT LIKE 'b214b3-cache:%'", (app, gid, digest),
                ):
                    receipt = json.loads(payload)
                    bestof.append({"mode": mode, "status": receipt.get("status"),
                                   "winner": receipt.get("winner"),
                                   "incumbent_score": receipt.get("a_score"),
                                   "challenger_score": receipt.get("b_score"),
                                   "recorded_trials": (len(receipt["v35_trial_receipts"])
                                                       if "v35_trial_receipts" in receipt else None)})
            results.append({
                "application": app, "generation": gid, "kind": "fitted", "docx_sha256": digest,
                "pdf_sha256": sha256(pdf.read_bytes()).hexdigest(), "pages": 1,
                "job_match": verification["job_match_ab"]["tailored"]["score"],
                "core_match": scores["required_core_coverage_score"],
                "preferred_coverage": scores.get("preferred_coverage_score"),
                "evidence_strength": scores.get("evidence_strength_score"),
                "optimizer": fit.get("fitting_optimization_version"),
                **fit_metrics(fit), "requested_fit": observation,
                "elapsed_seconds": round(ended - started, 3),
                "queue_wait_seconds": round(started - submitted, 3),
                "stage_seconds": json.loads(stage_seconds or "{}"),
                "bestof_receipt": bool(bestof), "bestof_outcomes": bestof,
                "approval_ready": verification.get("approval_ready"),
            })
    write_json(root / "three-output-validation.json", results)
    if representative:
        assert any(result["requested_fit"]["fit_outcome"] != "exact_normal_fit_reused"
                   and (result["requested_fit"]["joint_optimizer"].get("render_requests") or 0) > 0
                   for result in results), "Representative workload produced no new native joint challenger requests"
    return results


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("seed", "stress", "verify", "preflight"))
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    if args.operation == "preflight":
        drafts = json.loads((args.root / "representative-inputs.json").read_text(encoding="utf-8"))
        preflight_representative(args.root, {int(app): gid for app, gid in drafts.items()})
    else:
        {"seed": seed, "stress": stress, "verify": verify_outputs}[args.operation](args.root)
