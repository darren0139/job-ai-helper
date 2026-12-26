"""Capture a saved application in the real Streamlit UI using an isolated database copy."""
from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
from time import monotonic, sleep
from urllib.request import urlopen


@dataclass(frozen=True)
class CompletionWaitResult:
    status: str
    elapsed_seconds: float
    progress_updates: int
    reason: str = ""
    final_text: str = ""


def wait_for_generate_fit_completion(
    read_snapshot,
    *,
    timeout_seconds,
    inactivity_timeout_seconds,
    poll_interval_seconds=2.0,
    clock=monotonic,
    pause=sleep,
    progress=print,
):
    """Wait for the UI's terminal receipt while reporting real progress.

    ``read_snapshot`` returns ``{"terminal": None|"completed"|"failed",
    "progress": text, "text": body_text}``. The independent overall and
    inactivity limits distinguish a slow active campaign from a stalled one.
    """
    started = clock()
    last_progress_at = started
    last_progress = ""
    progress_updates = 0
    while True:
        try:
            snapshot = read_snapshot()
        except Exception as error:
            return CompletionWaitResult(
                "browser_locator_failure", round(clock() - started, 3),
                progress_updates, f"{type(error).__name__}: {error}",
            )
        now = clock()
        terminal = snapshot.get("terminal")
        if terminal == "completed":
            return CompletionWaitResult(
                "completed", round(now - started, 3), progress_updates,
                final_text=snapshot.get("text", ""),
            )
        if terminal == "failed" or snapshot.get("production_error"):
            return CompletionWaitResult(
                "production_failure", round(now - started, 3), progress_updates,
                snapshot.get("production_error") or "Generate & Fit reported failed",
                snapshot.get("text", ""),
            )
        progress_text = str(snapshot.get("progress") or "").strip()
        if progress_text and progress_text != last_progress:
            progress_updates += 1
            last_progress = progress_text
            last_progress_at = now
            latest = [line.strip() for line in progress_text.splitlines() if line.strip()]
            progress(f"[Generate & Fit] progress {progress_updates}: "
                     f"{' | '.join(latest[-3:])[:360]}")
        elapsed = now - started
        if elapsed >= timeout_seconds:
            return CompletionWaitResult(
                "overall_timeout", round(elapsed, 3), progress_updates,
                f"No terminal receipt within {timeout_seconds}s",
                snapshot.get("text", ""),
            )
        inactive = now - last_progress_at
        if inactive >= inactivity_timeout_seconds:
            return CompletionWaitResult(
                "stalled_execution", round(elapsed, 3), progress_updates,
                f"No visible optimization progress for {inactivity_timeout_seconds}s",
                snapshot.get("text", ""),
            )
        pause(min(poll_interval_seconds, max(0.0, timeout_seconds - elapsed)))


def _read_generate_fit_snapshot(page):
    """Read the exact saved UI completion caption plus visible status progress."""
    from playwright.sync_api import Error as PlaywrightError

    body = page.locator("body").inner_text(timeout=5000)
    match = re.search(r"Last Generate & Fit:\s*(completed|failed)\b", body, re.IGNORECASE)
    terminal = match.group(1).lower() if match else None
    if page.locator('[data-testid="stException"]').count():
        return {"terminal": "failed", "production_error": "Streamlit displayed an exception",
                "progress": "", "text": body}
    try:
        status_blocks = page.locator('[data-testid="stStatusWidget"]').all_inner_texts()
    except PlaywrightError:
        status_blocks = []
    progress_text = "\n".join(text.strip() for text in status_blocks if text.strip())
    if not progress_text:
        relevant = re.compile(
            r"Joint optimization:|\b[123]/3\b|candidate|screen|render|verify|space|round|"
            r"incumbent|fitting|phase 8|Generate & Fit",
            re.IGNORECASE,
        )
        progress_text = "\n".join(line.strip() for line in body.splitlines() if relevant.search(line))
    return {"terminal": terminal, "progress": progress_text, "text": body}


def open_application_from_sidebar(page, application_id):
    """Prefer the existing session button; otherwise explicitly open the picker."""
    session = page.get_by_role("button", name=re.compile(rf"App #{application_id} ·")).first
    if not session.is_visible():
        widget = page.locator('[data-testid="stSelectbox"]').filter(
            has_text="Application sessions shown",
        )
        picker = widget.get_by_role("combobox")
        picker.wait_for(timeout=35000)
        option = page.get_by_role("option", name="All", exact=True)
        if not option.is_visible():
            # Streamlit's React Aria combobox input can retain its current
            # search filter. The separately labelled Open button expands the
            # list without relying on focus/click behaviour of that input.
            opener = widget.get_by_role("button", name="Open", exact=True)
            if opener.is_visible():
                opener.click(timeout=15000)
            else:
                picker.click(timeout=15000)
        try:
            option.wait_for(timeout=5000)
        except Exception:
            # Keyboard search is a fallback, but only commit an exact option.
            picker.fill("All")
            option.wait_for(timeout=15000)
        option.click(timeout=15000)
    session.wait_for(timeout=35000)
    session.click(timeout=30000)


def capture(args):
    from playwright.sync_api import sync_playwright

    started = monotonic()
    repo = Path(__file__).resolve().parents[1]
    output = args.output.resolve()
    output.mkdir(parents=True)
    workspace = output / "isolated-app"
    db_path = workspace / "data" / "applications.db"
    db_path.parent.mkdir(parents=True)
    with closing(sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as source:
        with closing(sqlite3.connect(db_path)) as destination:
            source.backup(destination)
    shutil.copytree(repo / "assets", workspace / "assets")
    environment = {
        **os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHON_DOTENV_DISABLED": "1",
        "LITELLM_LOCAL_MODEL_COST_MAP": "True", "PYTHONPATH": str(repo),
    }
    url = f"http://127.0.0.1:{args.port}"
    result = {"application_id": args.application_id, "browser_errors": [], "modes": [], "assertions": []}
    with (output / "streamlit.log").open("w", encoding="utf-8") as log:
        server = subprocess.Popen(
            [sys.executable, "-m", "streamlit", "run", str(repo / "app.py"),
             "--server.headless=true", "--server.address=127.0.0.1", f"--server.port={args.port}",
             "--browser.gatherUsageStats=false"],
            cwd=workspace, env=environment, stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            deadline = monotonic() + 30
            while True:
                try:
                    with urlopen(url + "/_stcore/health", timeout=2) as connection:
                        if connection.status == 200:
                            break
                except OSError:
                    if server.poll() is not None or monotonic() > deadline:
                        raise RuntimeError("Isolated Streamlit startup failed. See streamlit.log.")
                    sleep(0.25)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(
                    executable_path=str(args.browser) if args.browser else None, timeout=15000,
                )
                context = browser.new_context(viewport={"width": 1440, "height": 1000})
                context.route("**/*", lambda route: route.continue_()
                              if route.request.url.startswith(url + "/") else route.abort())
                context.tracing.start(screenshots=True, snapshots=True, sources=False)
                page = context.new_page()
                errors = result["browser_errors"]
                page.on("pageerror", lambda error: errors.append(str(error)))
                try:
                    def open_session():
                        page.goto(url, wait_until="domcontentloaded")
                        page.get_by_text("Application Sessions", exact=True).first.click(timeout=35000)
                        open_application_from_sidebar(page, args.application_id)
                        controls = page.get_by_text("Adaptive Skills selection (no AI calls)", exact=True)
                        controls.wait_for(timeout=35000)
                        controls.scroll_into_view_if_needed()
                        return page.get_by_role("radiogroup", name="Skills policy for this fitted résumé")

                    group = open_session()
                    result["adaptive_controls_visible"] = bool(group.count())
                    if result["adaptive_controls_visible"]:
                        result["assertions"].append("adaptive controls visible")
                    page.screenshot(path=output / "application.png")
                    if group.count() and group.get_by_role("radio").first.is_enabled():
                        expected_counts = dict(zip(("Preserve all supported", "JD-focused", "Balanced (recommended)"),
                                                   args.expected_counts or [], strict=False))
                        mode_labels = () if args.fit_only else (
                            "Preserve all supported", "JD-focused", "Balanced (recommended)", "Manual",
                        )
                        if args.fit_only:
                            result["manual_reopened_checked"] = group.get_by_role("radio", name="Manual").is_checked()
                            result["manual_skill_reopened_visible"] = page.get_by_text(
                                "Python (Programming)", exact=True,
                            ).count() > 0
                        for label in mode_labels:
                            group.get_by_text(label, exact=True).click()
                            if label == "Manual":
                                manual = page.locator('[data-testid="stMultiSelect"]').filter(
                                    has_text="Include these supported skills",
                                )
                                manual.wait_for(timeout=35000)
                                warning = page.get_by_text("Select at least one supported Skill in Manual mode", exact=True)
                                if warning.count():
                                    manual.get_by_role("combobox").click()
                                    choice = page.get_by_role("option", name=re.compile(r"^Python\s*\(")).first
                                    choice.click()
                                    page.keyboard.press("Escape")
                                    result["manual_selected"] = "Python"
                            count = str(expected_counts[label]) if label in expected_counts else r"\d+"
                            caption = page.get_by_text(re.compile(rf"{count} skills selected from \d+ previously ranked candidates")).first
                            caption.wait_for(timeout=35000)
                            result["modes"].append({"label": label, "caption": caption.inner_text()})
                            page.screenshot(path=output / (label.split()[0].lower() + ".png"))
                        group.get_by_text("Balanced (recommended)", exact=True).click()
                        if args.expected_counts:
                            balanced_count = args.expected_counts[2]
                            page.get_by_text(re.compile(rf"{balanced_count} skills selected from")).first.wait_for(timeout=35000)
                        group = open_session()
                        result["balanced_reopened_checked"] = group.get_by_role(
                            "radio", name="Balanced (recommended)",
                        ).is_checked()
                        if result["balanced_reopened_checked"]:
                            result["assertions"].append("balanced setting persisted")
                        if args.build_fit:
                            fit_button = page.get_by_role("button", name="Generate and Fit Tailored Resume DOCX")
                            if fit_button.is_enabled():
                                print(
                                    f"[Generate & Fit] App {args.application_id} clicked once; "
                                    f"overall timeout={args.completion_timeout_seconds}s, "
                                    f"inactivity watchdog={args.completion_inactivity_timeout_seconds}s",
                                    flush=True,
                                )
                                fit_button.click()
                                waited = wait_for_generate_fit_completion(
                                    lambda: _read_generate_fit_snapshot(page),
                                    timeout_seconds=args.completion_timeout_seconds,
                                    inactivity_timeout_seconds=args.completion_inactivity_timeout_seconds,
                                )
                                result["completion_wait"] = {
                                    "outcome": waited.status,
                                    "elapsed_seconds": waited.elapsed_seconds,
                                    "progress_updates": waited.progress_updates,
                                    "reason": waited.reason,
                                }
                                if waited.status == "completed":
                                    receipt = page.get_by_text(
                                        re.compile(r"Last Generate & Fit:\s*completed", re.IGNORECASE),
                                    ).first
                                    result["build_fit"] = receipt.inner_text()
                                    result["assertions"].append("Generate & Fit completed")
                                    # Open Phase 8 even when Streamlit groups an earlier approved
                                    # receipt in a collapsed panel.
                                    approved_panel = page.locator("details").filter(
                                        has=page.locator("summary").filter(has_text="Phase 8 — Approved résumé"),
                                    ).first
                                    if approved_panel.count() and approved_panel.get_attribute("open") is None:
                                        approved_panel.locator("summary").click()
                                    verify = page.get_by_role(
                                        "button", name="Re-run Phase 8 verification", exact=True,
                                    ).first
                                    if verify.is_visible():
                                        verify.click(timeout=20000)
                                        result["phase8_ui_action"] = "re-run"
                                    phase8 = page.get_by_text(
                                        re.compile(r"Phase 8 is current for this exact fitted snapshot"),
                                    ).first
                                    try:
                                        phase8.wait_for(timeout=35000)
                                        result["phase8_current"] = True
                                    except Exception:
                                        result["phase8_current"] = False
                                    if result["phase8_current"]:
                                        result["assertions"].append("Phase 8 current for fitted snapshot")
                                        phase8.scroll_into_view_if_needed()
                                        page.screenshot(path=output / "phase8.png")
                                    else:
                                        result["status"] = "incomplete"
                                        result["error"] = "Phase 8 receipt was not current after the UI recovery action"
                                    receipt.scroll_into_view_if_needed()
                                    page.screenshot(path=output / "build-fit.png")
                                else:
                                    result["status"] = (
                                        "failed" if waited.status == "production_failure" else "incomplete"
                                    )
                                    result["error"] = waited.reason or waited.status
                                    page.screenshot(path=output / "build-fit-incomplete.png")
                            else:
                                result["build_fit"] = "disabled"
                    if "status" not in result:
                        result["status"] = "captured"
                except Exception as error:
                    result.update(status="incomplete", error=str(error))
                    page.screenshot(path=output / "browser-incomplete.png")
                finally:
                    (output / "browser.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
                    context.tracing.stop(path=output / "browser-trace.zip")
                    browser.close()
        except Exception as error:
            result.update(status="incomplete", error=f"{type(error).__name__}: {error}")
        finally:
            server.terminate()
            try:
                server.wait(timeout=20)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
    result["elapsed_seconds"] = round(monotonic() - started, 3)
    result["artifact_directory"] = str(output)
    result["exit_code"] = 0 if result.get("status") == "captured" else 1
    (output / "browser.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(
        f"{result.get('status', 'BLOCKED').upper()} App {args.application_id} browser replay · "
        f"exit={result['exit_code']} · {result['elapsed_seconds']}s · "
        f"assertions={len(result['assertions'])} · artifacts={output}",
        flush=True,
    )
    return result["exit_code"]


def phase8_acceptance(output: Path, port: int, browser_path: Path | None = None):
    """Exercise the existing synthetic Streamlit lifecycle surface in a real browser."""
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    from playwright.sync_api import sync_playwright

    repo = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(repo))
    from database import user_profile_manager
    from contextlib import chdir
    from database.tailoring_generation_control import get_tailoring_generation, list_tailoring_generations
    from database.tailoring_verification_manager import get_latest_tailoring_verification
    from tailoring.phase8_auto_verification import phase8_verification_is_current
    from tests.phase9f_d_test_support import configure_database
    from tests.phase9f_e_test_support import create_d_reuse_session
    from hashlib import sha256

    started = monotonic()
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    (output / "sources").mkdir()
    database = output / "synthetic.db"
    configure_database(database)
    user_profile_manager.DB_PATH = database
    user_profile_manager.init_user_profile_library()
    user_profile_manager.create_evidence_item(
        category="Project", title="Synthetic integration",
        description="Built a truthful React and PostgreSQL integration for a target JD.",
        skills=["React", "PostgreSQL"], tools=["PostgREST"],
    )
    state = create_d_reuse_session(database, source_type="global_blueprint",
                                   artifact_root=output / "sources", confirmed_intensity="full")
    blueprint = state["blueprint"]
    frozen = get_tailoring_generation(blueprint["source_application_id"], blueprint["source_generation_id"])
    sections_path = output / "synthetic-sections.json"
    sections_path.write_text(json.dumps({"projects": frozen["projects"], "skills": frozen["skills"]}), encoding="utf-8")
    application = state["application_id"]
    source = output / "source.docx"
    shutil.copyfile(output / "sources" / "approved.docx", source)
    env = {**os.environ, "PYTHONPATH": str(repo), "PYTHON_DOTENV_DISABLED": "1",
           "LITELLM_LOCAL_MODEL_COST_MAP": "True", "PHASE9F_F_TEST_DATABASE": str(database),
           "PHASE9F_F_TEST_APPLICATION_ID": str(application), "PHASE9F_F_TEST_SOURCE_DOCX": str(source),
           "PHASE9F_F_TEST_OUTPUT_DOCX": str(output / "output.docx"),
           "PHASE9F_F_TEST_OUTPUT_PDF": str(output / "output.pdf"),
           "PHASE9F_F_TEST_NATIVE_SECTIONS": str(sections_path),
           "PHASE9F_F_TEST_SURFACE": "settings", "PHASE9F_F_TEST_NATIVE_FIT": "1"}
    url = f"http://127.0.0.1:{port}"
    result = {"status": "FAIL", "application": application, "native_fit": True, "assertions": []}
    server = None
    try:
        with (output / "streamlit.log").open("w", encoding="utf-8") as log:
            server = subprocess.Popen(
                [sys.executable, "-m", "streamlit", "run",
                 str(repo / "tests/phase9f_tailoring_execution_streamlit_harness.py"),
                 "--server.headless=true", "--server.address=127.0.0.1", f"--server.port={port}",
                 "--browser.gatherUsageStats=false"], cwd=output, env=env, stdout=log, stderr=subprocess.STDOUT)
            deadline = monotonic() + 45
            while True:
                try:
                    with urlopen(url + "/_stcore/health", timeout=2) as response:
                        if response.status == 200:
                            break
                except OSError:
                    if server.poll() is not None or monotonic() > deadline:
                        raise RuntimeError("Streamlit startup failed; inspect streamlit.log")
                    sleep(0.25)
            print("RUN synthetic Phase 8 browser acceptance", flush=True)
            with sync_playwright() as playwright:
                options = {"headless": True}
                if browser_path:
                    options["executable_path"] = str(browser_path)
                browser = playwright.chromium.launch(**options)
                try:
                    page = browser.new_page(accept_downloads=True)
                    page.goto(url, wait_until="domcontentloaded")
                    page.get_by_role("button", name="Begin Full tailoring").click(timeout=60000)
                    acknowledgement = page.get_by_role("checkbox", name=re.compile("I understand this starts paid"))
                    acknowledgement.focus(timeout=60000)
                    acknowledgement.press("Space")
                    assert acknowledgement.is_checked()
                    page.get_by_role("button", name="Generate Projects + Skills").click(timeout=60000)
                    page.get_by_role("button", name="Build and Fit").click(timeout=60000)
                    page.locator('[data-testid="stException"]').or_(
                        page.get_by_text(re.compile("Automatic Phase 8 test status"))
                    ).first.wait_for(timeout=240000)
                    if page.locator('[data-testid="stException"]').count():
                        raise RuntimeError("Native fit failed; inspect streamlit.log")
                    page.get_by_text(re.compile("Phase 8 loaded for .*current exact fitted snapshot")).wait_for(timeout=300000)
                    for label in ("Selected Base Job Match", "Final Job Match"):
                        page.get_by_text(label, exact=True).filter(visible=True).first.wait_for(timeout=30000)
                        result["assertions"].append(label)
                    assert not page.get_by_role("button", name="Verify exact fitted résumé").count()
                    download_button = page.get_by_role("button", name="Download Phase 8 Verification JSON")
                    assert download_button.is_visible()
                    with page.expect_download(timeout=30000) as pending_download:
                        download_button.click()
                    download_path = output / "phase8-verification.json"
                    pending_download.value.save_as(download_path)
                    downloaded_receipt = json.loads(download_path.read_text(encoding="utf-8"))
                    result["assertions"].extend(["no manual verification", "Phase 8 JSON downloaded"])
                    page.screenshot(path=output / "phase8-automatic.png", full_page=True)
                    with chdir(output):
                        generations = list_tailoring_generations(application)
                        fitted = [row for row in generations if (row.get("fit_result") or {}).get("fit_one_page") is True]
                        assert len(fitted) == 1, "Expected one fitted generation"
                        selected = fitted[0]
                        receipt = get_latest_tailoring_verification(application, selected["generation_id"], read_only=True)
                        assert phase8_verification_is_current(receipt, selected), "Receipt binding is not current"
                        fit = selected["fit_result"]
                        digest = sha256(Path(fit["docx_path"]).read_bytes()).hexdigest()
                        assert receipt["document_analysis"]["final_document_sha256"] == digest
                        assert downloaded_receipt["generation_id"] == selected["generation_id"]
                        assert downloaded_receipt["document_analysis"]["final_document_sha256"] == digest
                        assert receipt.get("approval_ready") is True, "Synthetic final failed approval safeguards"
                    result.update(status="PASS", generation=selected["generation_id"], docx_sha256=digest)
                    result["assertions"].append("persisted exact generation and DOCX receipt")
                except Exception:
                    if "page" in locals():
                        page.screenshot(path=output / "phase8-failure.png", full_page=True)
                        (output / "visible-ui.txt").write_text(page.locator("body").inner_text(), encoding="utf-8")
                    raise
                finally:
                    browser.close()
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=20)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
        result["elapsed_seconds"] = round(monotonic() - started, 3)
        (output / "browser.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"{result['status']} Phase 8 browser acceptance in {result['elapsed_seconds']}s · {output}", flush=True)
    return 0 if result["status"] == "PASS" else 1


def main():
    if sys.argv[1:2] == ["phase8-acceptance"]:
        parser = argparse.ArgumentParser(description="Run disposable native Phase 8 browser acceptance")
        parser.add_argument("output", type=Path)
        parser.add_argument("--port", type=int, default=8589)
        parser.add_argument("--browser", type=Path)
        args = parser.parse_args(sys.argv[2:])
        raise SystemExit(phase8_acceptance(args.output, args.port, args.browser))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--application-id", type=int, default=22)
    parser.add_argument("--port", type=int, default=8589)
    parser.add_argument("--browser", type=Path)
    parser.add_argument("--expected-counts", type=int, nargs=3, metavar=("PRESERVE", "JD_FOCUSED", "BALANCED"))
    parser.add_argument("--build-fit", action="store_true")
    parser.add_argument("--fit-only", action="store_true",
                        help="Check the saved mode, switch to Balanced and run the fitting workflow")
    parser.add_argument("--completion-timeout-seconds", type=float, default=1200,
                        help="Maximum wait for the final Generate & Fit receipt (default: 1200)")
    parser.add_argument("--completion-inactivity-timeout-seconds", type=float, default=240,
                        help="Stop if visible optimizer progress remains unchanged this long (default: 240)")
    raise SystemExit(capture(parser.parse_args()))


if __name__ == "__main__":
    main()
