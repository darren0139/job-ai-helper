"""Disposable Playwright replay of background tailoring through the real app."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import socket
import sqlite3
import subprocess
import sys
from time import monotonic, sleep, time
from urllib.request import urlopen


REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from tools.b254_three_application import REPRESENTATIVE, THREE_MODES, write_json


def read_db(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def stage_workspace(source, root, applications, artifacts, *, rebase_artifacts=False):
    data = root / "data"
    data.mkdir()
    with closing(read_db(source)) as incoming, closing(sqlite3.connect(data / "applications.db")) as db:
        incoming.backup(db)
        for app in applications:
            for gid, docx, pdf, fit_json in db.execute(
                "SELECT generation_id,docx_path,pdf_path,fit_result_json "
                "FROM application_tailoring_versions WHERE application_id=?",
                (app,),
            ).fetchall():
                rewrites = {}
                for value in filter(None, (docx, pdf)):
                    path = Path(value)
                    if path.is_absolute():
                        try:
                            path = path.resolve().relative_to(artifacts)
                        except ValueError:
                            if rebase_artifacts:
                                raise ValueError("A saved artifact is outside --artifacts-root.")
                            continue
                    if rebase_artifacts:
                        if path.suffix.lower() not in {".docx", ".pdf"} or ".." in path.parts:
                            raise ValueError("Invalid saved document path.")
                    elif path.parts[:2] != ("outputs", "tailored_resumes") or ".." in path.parts:
                        continue
                    original = artifacts / path
                    if not original.resolve().is_relative_to(artifacts):
                        raise ValueError("Saved output resolves outside the source artifact root.")
                    if original.is_file():
                        target = root / path
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(original, target)
                        if sha256(original.read_bytes()).digest() != sha256(target.read_bytes()).digest():
                            raise ValueError("A copied document failed its byte check.")
                    if Path(value).is_absolute():
                        rewrites[value] = str(root / path)
                if rebase_artifacts and rewrites:
                    fit = json.loads(fit_json) if fit_json else None
                    if fit:
                        for key in ("docx_path", "pdf_path"):
                            if fit.get(key) in rewrites:
                                fit[key] = rewrites[fit[key]]
                    db.execute("UPDATE application_tailoring_versions SET docx_path=?,pdf_path=?,fit_result_json=? "
                               "WHERE application_id=? AND generation_id=?",
                               (rewrites.get(docx, docx), rewrites.get(pdf, pdf),
                                json.dumps(fit) if fit else fit_json, app, gid))
        db.commit()


def stage_completed_queue(source, root, applications):
    """Copy completed receipts and bind their workspace identity to the clone only."""
    from tailoring.evidence_intelligence_cache import workspace_profile_identity

    original = source.with_suffix(source.suffix + ".tailoring-jobs.sqlite3")
    target_db = root / "data/applications.db"
    target = target_db.with_suffix(target_db.suffix + ".tailoring-jobs.sqlite3")
    source_profile = workspace_profile_identity(source)
    clone_profile = workspace_profile_identity(target_db)
    with closing(read_db(original)) as incoming, closing(sqlite3.connect(target)) as copied:
        incoming.backup(copied)
        with copied:
            for app in applications:
                row = copied.execute("SELECT id,request FROM jobs WHERE application_id=? "
                                     "AND status='completed' ORDER BY sequence DESC LIMIT 1", (app,)).fetchone()
                if not row:
                    raise ValueError("No completed background receipt for a requested application.")
                request = json.loads(row[1])
                if (request.get("context") or {}).get("profile") != source_profile:
                    raise ValueError("The completed receipt does not match the source workspace.")
                request["context"]["profile"] = clone_profile
                copied.execute("UPDATE jobs SET request=? WHERE id=?", (json.dumps(request), row[0]))


def run_app():
    """Executed inside Streamlit's script runner in the disposable directory."""
    import ipaddress
    import llm
    from tests.network_guard_support import block_external_network_allow_loopback
    from database import phase9f_tailoring_execution_manager as manager

    if not Path(".b254-disposable").is_file():
        raise RuntimeError("Missing disposable workspace marker.")
    # Keep the network fence installed for the server and its worker threads.
    if not getattr(llm, "_b254_browser_guard", None):
        guard = block_external_network_allow_loopback()
        guard.__enter__()
        llm._b254_browser_guard = guard
        original_connect_ex = socket.socket.connect_ex

        def local_connect_ex(sock, address):
            if isinstance(address, tuple) and (address[0] == "localhost" or ipaddress.ip_address(address[0]).is_loopback):
                return original_connect_ex(sock, address)
            raise RuntimeError("External connections are disabled in browser replay.")

        socket.socket.connect_ex = local_connect_ex
        llm.completion = lambda **_: (_ for _ in ()).throw(RuntimeError("Paid providers are disabled in browser replay."))

    if os.environ["B254_BROWSER_MODE"] == "controlled" and not getattr(manager, "_b254_browser_controlled", False):
        def controlled_fit(*, application_id, generation_id, cancel_requested, publication_scope, **_):
            timeout = monotonic() + 1200
            while not Path(f"release-{application_id}").exists():
                from tailoring.fit_execution_control import FitInterrupted
                if cancel_requested():
                    raise FitInterrupted("cancelled")
                if monotonic() > timeout:
                    raise TimeoutError("Controlled fit barrier timed out.")
                sleep(.1)
            with publication_scope() as check:
                check()
            generation = manager.get_tailoring_generation(application_id, generation_id)
            # Keep the existing saved draft; no synthetic DOCX is presented as a fit.
            return {"generation": {**generation, "fit_result": None}}

        manager.run_phase9f_normal_fit = controlled_fit
        def controlled_generation(*, check_boundary, **_):
            # Exercise the real queue and cancellation boundary without a provider call.
            deadline = monotonic() + 1200
            while monotonic() < deadline:
                check_boundary()
                sleep(.1)
            raise TimeoutError("Controlled generation barrier timed out.")

        manager.run_phase9f_normal_generation = controlled_generation
        manager._b254_browser_controlled = True
    if os.environ["B254_BROWSER_MODE"] == "generated" and not getattr(manager, "_b254_browser_generated", False):
        def replay_saved_generation(*, application_id, check_boundary, **_):
            check_boundary()
            started = Path(f"generation-started-{application_id}")
            release = Path(f"release-generation-{application_id}")
            started.touch()
            deadline = monotonic() + float(os.environ.get("B254_BARRIER_TIMEOUT", "900"))
            while not release.exists():
                check_boundary()
                if monotonic() >= deadline:
                    raise TimeoutError("Generated-draft browser barrier timed out.")
                sleep(.05)
            check_boundary()
            generation = manager.get_tailoring_generation(application_id, os.environ["B254_BROWSER_GENERATION"])
            if not generation or generation["application_id"] != application_id or generation.get("fit_result"):
                raise ValueError("Select an unfitted saved generation for the disposable replay.")
            return {"generation": generation}

        manager.run_phase9f_normal_generation = replay_saved_generation
        manager._b254_browser_generated = True
    if os.environ["B254_BROWSER_MODE"].startswith("three-") and not getattr(manager, "_b254_three_installed", False):
        from tools.b254_three_application import install_barriers
        install_barriers(Path.cwd(), os.environ["B254_BROWSER_MODE"])
        manager._b254_three_installed = True
    runpy.run_path(str(REPO / "app.py"), run_name="__main__")


def wait_for(read, accept, seconds):
    deadline = monotonic() + seconds
    while monotonic() < deadline:
        value = read()
        if accept(value):
            return value
        sleep(.25)
    raise TimeoutError("Expected browser replay condition was not reached.")


def open_replay_application(page, app):
    """Open a saved application even when it falls outside the sidebar limit."""
    navigation = page.locator(".st-key-navigation_page").get_by_role("radio", name="Application Sessions")
    if not navigation.is_checked():
        navigation.press("Space", timeout=120_000)
    sidebar_limit = page.get_by_role("combobox", name="Application sessions shown")
    sidebar_limit.wait_for(timeout=120_000)
    button = page.locator(f".st-key-load_app_{app} button")
    try:
        button.wait_for(timeout=10_000)
    except Exception as exc:
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        if not isinstance(exc, PlaywrightTimeoutError):
            raise
        if sidebar_limit.input_value() != "All":
            sidebar_limit.click(timeout=120_000)
            sidebar_limit.fill("All")
            sidebar_limit.press("Enter")
    button.click(timeout=120_000)
    page.get_by_text(f"Current application session: #{app}", exact=True).wait_for(timeout=120_000)


def automate_recovery(args, root):
    """Check real saved-result hydration without submitting any work."""
    from playwright.sync_api import sync_playwright

    queue = root / "data/applications.db.tailoring-jobs.sqlite3"
    database = root / "data/applications.db"

    def receipts():
        with closing(read_db(queue)) as con:
            return con.execute("SELECT id,application_id,result_generation_id FROM jobs ORDER BY sequence").fetchall()

    before = receipts()
    expected = {}
    verified = set()
    generated_content = {}
    pdf_digests = {}
    with closing(read_db(database)) as con:
        for app in args.application:
            with closing(read_db(queue)) as jobs:
                row = jobs.execute("SELECT id,request,result_generation_id FROM jobs WHERE application_id=? "
                                   "AND status='completed' ORDER BY sequence DESC LIMIT 1", (app,)).fetchone()
            request = json.loads(row[1])
            generation = con.execute("SELECT docx_path,projects_json,skills_json,pdf_path FROM application_tailoring_versions "
                                     "WHERE application_id=? AND generation_id=?", (app, row[2])).fetchone()
            if not generation:
                raise ValueError("The completed generation is missing from the clone.")
            path = Path(generation[0]) if generation[0] else None
            if path and not path.is_absolute():
                path = root / path
            expected[app] = (row[0], row[2], request["generate_only"],
                             sha256(path.read_bytes()).hexdigest() if path and path.is_file() else None)
            if request["generate_only"]:
                generated_content[app] = (json.loads(generation[1]), json.loads(generation[2]))
            elif generation[3]:
                pdf = Path(generation[3])
                pdf = pdf if pdf.is_absolute() else root / pdf
                if pdf.is_file():
                    pdf_digests[app] = sha256(pdf.read_bytes()).hexdigest()

    def open_app(page, app):
        if args.mode == REPRESENTATIVE:
            open_replay_application(page, app)
            return
        page.locator(".st-key-navigation_page").get_by_text("Application Sessions", exact=True).click(timeout=120_000)
        page.locator(f".st-key-load_app_{app} button").click(timeout=120_000)
        page.get_by_text(f"Current application session: #{app}", exact=True).wait_for(timeout=120_000)

    def load_and_check(page, app):
        job, gid, generated, digest = expected[app]
        attached = page.get_by_text("Completed — result loaded in this Application Session and up to date.",
                                    exact=True)
        if not attached.count():
            load_button = page.locator(f".st-key-background_load_{job} button")
            deadline = monotonic() + 120
            while not attached.count() and monotonic() < deadline:
                if load_button.count() and load_button.is_visible() and load_button.is_enabled():
                    load_button.click(timeout=120_000)
                    break
                page.wait_for_timeout(250)
            else:
                if not attached.count():
                    raise AssertionError(f"Completed result {gid[:8]} exposed neither automatic hydration nor a load action.")
        attached.wait_for(timeout=120_000)
        attached.scroll_into_view_if_needed()
        page.screenshot(path=str(root / f"completed-{app}.png"))
        for heading in ("Recommended Projects Section", "Recommended Skills Section"):
            page.get_by_text(heading, exact=True).first.wait_for(timeout=120_000)
        if generated:
            from tailoring.skills_section_tailor import skill_lines_to_plain_text
            projects, skills = generated_content[app]
            first_project = projects["recommended_projects"][0]
            title = first_project.get("display_title") or first_project.get("title")
            page.get_by_text(title, exact=True).first.wait_for(timeout=120_000)
            assert page.get_by_role("textbox", name="Preview skills text").input_value() == skill_lines_to_plain_text(skills)
            assert not page.locator(f".st-key-download_tailored_docx_{app}").count()
            assert page.locator(f".st-key-generate_docx_{app} button").is_enabled()
        else:
            assert digest, "A fitted result must have its saved DOCX."
            fitted_section = page.get_by_text("After fitting — Project selection, reductions and fitted content",
                                              exact=True)
            fitted_section.wait_for(timeout=120_000)
            fitted_section.scroll_into_view_if_needed()
            page.screenshot(path=str(root / f"fitted-{app}.png"))
            assert not page.get_by_text("No saved one-page fitting result yet.", exact=True).count()
            button = page.locator(f".st-key-download_tailored_docx_{app} button")
            button.wait_for(timeout=120_000)
            with page.expect_download(timeout=120_000) as download:
                button.click()
            assert sha256(Path(download.value.path()).read_bytes()).hexdigest() == digest
            if app in pdf_digests:
                pdf_button = page.locator(f".st-key-download_tailored_pdf_{app} button")
                pdf_button.wait_for(timeout=120_000)
                with page.expect_download(timeout=120_000) as pdf_download:
                    pdf_button.click()
                assert sha256(Path(pdf_download.value.path()).read_bytes()).hexdigest() == pdf_digests[app]
            page.get_by_text("Verify and Approve Résumé", exact=True).wait_for(timeout=120_000)
            if args.verify and app not in verified:
                verify = page.get_by_role("button", name=re.compile(
                    r"^(Re-run Phase 8 verification|Verify exact fitted résumé)$"))
                verify.wait_for(timeout=120_000)
                verify.click(timeout=120_000)
                page.get_by_text(re.compile(r"Phase 8 verification: (reused|saved)")).wait_for(timeout=120_000)
                page.get_by_text(re.compile(rf"Phase 8 loaded for {re.escape(gid[:8])}.*current exact fitted snapshot")).wait_for(timeout=120_000)
                page.get_by_text("Final Job Match", exact=True).first.wait_for(timeout=120_000)
                with closing(read_db(database)) as con:
                    receipt = con.execute("SELECT verification_id FROM application_tailoring_verifications "
                                          "WHERE application_id=? AND generation_id=? LIMIT 1", (app, gid)).fetchone()
                    status = con.execute("SELECT status FROM application_tailoring_generation_meta WHERE application_id=? "
                                         "AND generation_id=?", (app, gid)).fetchone()
                assert receipt and status and status[0] == "draft", "Verification must not approve the draft."
                verify.scroll_into_view_if_needed()
                page.screenshot(path=str(root / f"verified-{app}.png"))
                verified.add(app)
        page.get_by_text("Recommended Projects Section", exact=True).first.scroll_into_view_if_needed()
        page.screenshot(path=str(root / f"loaded-{app}.png"))

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=["--disable-background-networking"])
        try:
            page = browser.new_page(accept_downloads=True)
            page.goto(f"http://127.0.0.1:{args.port}")
            for app in args.application:
                open_app(page, app)
                load_and_check(page, app)
                if args.mode == "generated" or args.once:
                    continue
                page.locator(".st-key-navigation_page").get_by_text("Application Tracker", exact=True).click(timeout=120_000)
                open_app(page, app)
                job, gid, generated, _ = expected[app]
                page.get_by_text("Completed — result loaded in this Application Session and up to date.",
                                 exact=True).wait_for(timeout=120_000)
                page.reload()
                open_app(page, app)
                load_and_check(page, app)
            if args.mode != "generated" and not args.once:
                second = browser.new_page(accept_downloads=True)
                second.goto(f"http://127.0.0.1:{args.port}")
                open_app(second, args.application[-1])
                load_and_check(second, args.application[-1])
        finally:
            try:
                page.screenshot(path=str(root / "recovery-last-state.png"), timeout=5000)
            except Exception:
                pass
            browser.close()
    assert receipts() == before, "Navigation or loading unexpectedly changed the queue."
    (root / "recovery-validation.json").write_text(json.dumps({
        "applications": args.application, "queue_unchanged": True,
        "verified_downloads": [app for app in args.application if not expected[app][2]],
    }, indent=2), encoding="utf-8")


def automate(args, root):
    from playwright.sync_api import sync_playwright

    queue_path = root / "data/applications.db.tailoring-jobs.sqlite3"
    errors = []
    observations = []

    def latest(app):
        if not queue_path.exists():
            return None
        with closing(read_db(queue_path)) as con:
            con.row_factory = sqlite3.Row
            row = con.execute("""SELECT id,application_id,owner,status,stage,started,ended,
                                         result_generation_id,error_code
                                  FROM jobs WHERE application_id=? ORDER BY sequence DESC LIMIT 1""",
                              (app,)).fetchone()
            return dict(row) if row else None

    def open_application(page, app):
        page.locator(".st-key-navigation_page").get_by_text("Application Sessions", exact=True).click(timeout=120_000)
        page.locator(f".st-key-load_app_{app} button").click(timeout=120_000)
        page.get_by_text(f"Current application session: #{app}", exact=True).wait_for(timeout=120_000)

    def remember(row):
        observations.append(row)
        return row

    def acknowledge(page, app):
        checkbox = page.locator(f".st-key-phase9f_f_paid_generation_acknowledgement_{app}").get_by_role("checkbox")
        checkbox.wait_for(timeout=120_000)
        if not checkbox.is_checked():
            # Streamlit's styled label overlays the native input.
            checkbox.press("Space", timeout=120_000)

    first, *others = args.application
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=["--disable-background-networking"])
        page = browser.new_page()
        page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
        second = browser.new_page()
        url = f"http://127.0.0.1:{args.port}"
        for candidate in (page, second):
            candidate.route("**/*", lambda route: route.continue_()
                            if route.request.url.startswith(url + "/") else route.abort())
        try:
            page.goto(url)
            open_application(page, first)
            if args.mode == "generated":
                acknowledge(page, first)
                page.locator(f".st-key-generate_projects_skills_{first} button").click(timeout=120_000)
                running = remember(wait_for(lambda: latest(first),
                                            lambda row: row and row["stage"] == "generating" and row["ended"] is None,
                                            120))
                assert running["status"] == "running", running
                wait_for(lambda: (root / f"generation-started-{first}").exists(), bool, 120)
                page.get_by_text(re.compile(rf"Background tailoring · App {first} · Running · generating")).wait_for(
                    timeout=120_000)
                page.screenshot(path=str(root / "generated-running.png"))
                (root / f"release-generation-{first}").touch()
                done = remember(wait_for(lambda: latest(first), lambda row: row and row["ended"] is not None, args.timeout))
                assert done["status"] == "completed", done
                page.get_by_text("Completed — result loaded in this Application Session and up to date.",
                                 exact=True).wait_for(timeout=120_000)
                for heading in ("Recommended Projects Section", "Recommended Skills Section"):
                    page.get_by_text(heading, exact=True).first.wait_for(timeout=120_000)
                assert page.locator(f".st-key-generate_docx_{first} button").is_enabled()
                page.screenshot(path=str(root / "generated-result-loaded.png"))
                return
            if args.generation:
                version = page.locator(f".st-key-phase9e1_workspace_version_{first}").get_by_role("combobox")
                version.click(timeout=120_000)
                page.get_by_role("option", name=re.compile(args.generation[:8])).click()
                load = page.locator(f".st-key-phase9e1_workspace_load_{first}_{args.generation} button")
                if load.is_enabled():
                    load.click()
            fit_button = page.locator(f".st-key-generate_docx_{first} button")
            fit_button.click(timeout=120_000)
            running = remember(wait_for(lambda: latest(first),
                                        lambda row: row and row["stage"] == "fitting", 150))
            page.screenshot(path=str(root / "01-fit-started.png"))
            if args.mode == "controlled":
                other = others[0]
                third = others[1] if len(others) > 1 else other
                # Inspect the actual production controls and use a separate session.
                page.locator(".st-key-navigation_page").get_by_text("Application Tracker", exact=True).click()
                open_application(page, other)
                acknowledge(page, other)
                generation = page.locator(f".st-key-generate_projects_skills_{other} button")
                generation.click(timeout=120_000)
                queued = remember(wait_for(lambda: latest(other), lambda row: row and row["status"] == "queued", 120))
                assert latest(first)["owner"] == running["owner"] and latest(first)["ended"] is None
                second.goto(url)
                open_application(second, other)
                second.get_by_role("button", name="Cancel queued execution", exact=True).click(timeout=120_000)
                remember(wait_for(lambda: latest(other), lambda row: row["status"] == "cancelled", 20))
                assert latest(first)["ended"] is None and queued["started"] is None
                second.screenshot(path=str(root / "02-queued-cancelled.png"))
                second.locator(f".st-key-generate_docx_{other} button").click(timeout=120_000)
                remember(wait_for(lambda: latest(other), lambda row: row and row["status"] == "queued", 120))
                second.get_by_role("button", name="Cancel queued execution", exact=True).click(timeout=120_000)
                remember(wait_for(lambda: latest(other), lambda row: row["status"] == "cancelled", 20))
                third_page = second
                if third != other:
                    third_page = browser.new_page()
                    third_page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
                    third_page.route("**/*", lambda route: route.continue_()
                                     if route.request.url.startswith(url + "/") else route.abort())
                    third_page.goto(url)
                    open_application(third_page, third)
                acknowledge(third_page, third)
                third_page.locator(f".st-key-generate_projects_skills_{third} button").click(timeout=120_000)
                remember(wait_for(lambda: latest(third), lambda row: row and row["status"] == "queued", 120))
                assert latest(first)["ended"] is None
                (root / f"release-{first}").touch()
            done = remember(wait_for(lambda: latest(first), lambda row: row and row["ended"] is not None, args.timeout))
            assert done["status"] == "completed", done
            if args.mode == "controlled":
                next_job = remember(wait_for(lambda: latest(third),
                                             lambda row: row and row["stage"] == "generating", 120))
                assert next_job["started"] >= done["ended"] and next_job["owner"] != done["owner"]
                third_page.get_by_role("button", name="Refresh background status", exact=True).click(timeout=120_000)
                third_page.get_by_role("button", name="Cancel execution", exact=True).click(timeout=120_000)
                remember(wait_for(lambda: latest(third), lambda row: row["status"] == "cancelled", 30))
            open_application(page, first)
            page.get_by_text("Completed — result loaded in this Application Session and up to date.",
                             exact=True).wait_for(timeout=120_000)
            assert not page.get_by_role("button", name="Load background result", exact=True).count()
            fitted_section = page.get_by_text("After fitting — Project selection, reductions and fitted content",
                                              exact=True)
            fitted_section.wait_for(timeout=120_000)
            page.get_by_text("Verify and Approve Résumé", exact=True).wait_for(timeout=120_000)
            row = done
            with closing(read_db(root / "data/applications.db")) as con:
                artifact = con.execute("SELECT docx_path FROM application_tailoring_versions "
                                       "WHERE application_id=? AND generation_id=?",
                                       (first, row["result_generation_id"])).fetchone()
            assert artifact and artifact[0], "The loaded fitted generation must have an exact DOCX artifact."
            docx = Path(artifact[0]) if Path(artifact[0]).is_absolute() else root / artifact[0]
            expected_sha = sha256(docx.read_bytes()).hexdigest()
            download_button = page.locator(f".st-key-download_tailored_docx_{first} button")
            download_button.wait_for(timeout=120_000)
            with page.expect_download(timeout=120_000) as download:
                download_button.click()
            assert sha256(Path(download.value.path()).read_bytes()).hexdigest() == expected_sha
            page.screenshot(path=str(root / "03-loaded-result.png"))
        finally:
            if not page.is_closed():
                try:
                    page.screenshot(path=str(root / "browser-last-state.png"), timeout=5000)
                except Exception:
                    pass
            (root / "browser-record.json").write_text(json.dumps({"queue": observations, "page_errors": errors}, indent=2), encoding="utf-8")
            browser.close()
    assert not errors, errors


def compare_synchronous(args, root):
    """Use the browser job's exact fit settings through the synchronous manager."""
    from tests.network_guard_support import block_external_network_allow_loopback
    from database.phase9f_tailoring_execution_manager import run_phase9f_normal_fit
    from unittest.mock import patch

    app, = args.application
    with closing(read_db(args.synchronous_from)) as con:
        row = con.execute("SELECT request FROM jobs WHERE application_id=? ORDER BY sequence DESC LIMIT 1",
                          (app,)).fetchone()
    if not row:
        raise ValueError("No recorded request for the chosen application.")
    job = json.loads(row[0])
    if not job["generation_id"]:
        raise ValueError("Parity replay requires an existing-draft fit request.")
    started = monotonic()
    with (block_external_network_allow_loopback() as network,
          patch("llm.completion", side_effect=AssertionError("Paid provider is forbidden")) as provider):
        fitted = run_phase9f_normal_fit(application_id=app, generation_id=job["generation_id"],
                                        fit_settings=job["fit_settings"], bypass_evidence_cache=job["bypass"])
        provider.assert_not_called()
        network.assert_not_called()
    generation = fitted["generation"]
    docx = Path(generation["fit_result"]["docx_path"])
    (root / "synchronous-fit.json").write_text(json.dumps({
        "application_id": app, "generation_id": generation["generation_id"],
        "docx_sha256": sha256(docx.read_bytes()).hexdigest(),
        "fit": generation["fit_result"], "projects": generation["projects"], "skills": generation["skills"],
        "elapsed_seconds": round(monotonic() - started, 3), "cache_status": fitted["cache_status"],
    }, default=str, indent=2), encoding="utf-8")


def automate_three(args, root):
    """Submit all three operations through the production controls, then release in order."""
    from playwright.sync_api import sync_playwright
    from playwright.sync_api import expect as browser_expect
    representative = args.mode == REPRESENTATIVE
    effort_label = "Thorough" if representative else "Balanced"
    manifest = json.loads((root / "three-fixtures.json").read_text(encoding="utf-8"))
    apps = manifest["applications"]
    queue = root / "data/applications.db.tailoring-jobs.sqlite3"
    timeline = []
    errors = []
    completed = False

    def rows():
        if not queue.is_file():
            return []
        with closing(read_db(queue)) as con:
            con.row_factory = sqlite3.Row
            return [dict(row) for row in con.execute(
                "SELECT sequence,id,application_id,status,stage,owner,submitted,started,ended,"
                "result_generation_id,error_code,request,stage_seconds FROM jobs ORDER BY sequence"
            )]

    def record(event):
        snapshot = rows()
        timeline.append({"event": event, "time": time(),
                         "queue": [{k: v for k, v in row.items() if k != "request"} for row in snapshot]})
        return snapshot

    def expect(app, status, stage=None):
        def match(snapshot):
            row = next((r for r in snapshot if r["application_id"] == app), None)
            if row and row["status"] in ("failed", "recovery_required", "cancelled"):
                raise AssertionError(f"App {app} ended unexpectedly: {row['error_code']}")
            return row and row["status"] == status and (stage is None or row["stage"] == stage)
        return wait_for(rows, match, args.timeout)

    def arrived(app):
        return wait_for(lambda: (root / "barriers" / f"{app}.arrived").exists(), bool, args.timeout)

    def release(app):
        (root / "barriers" / f"{app}.release").touch()

    url = f"http://127.0.0.1:{args.port}"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=["--disable-background-networking"])
        page = browser.new_page(accept_downloads=True)
        page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
        page.route("**/*", lambda route: route.continue_()
                   if route.request.url.startswith(url + "/") else route.abort())
        try:
            page.goto(url)
            for index, app in enumerate(apps):
                open_replay_application(page, app)
                mixed_generate = args.mode == "three-mixed" and index == 1
                if mixed_generate:
                    checkbox = page.locator(f".st-key-phase9f_f_paid_generation_acknowledgement_{app}").get_by_role("checkbox")
                    checkbox.wait_for(timeout=120_000)
                    if not checkbox.is_checked():
                        checkbox.press("Space")
                    page.locator(f".st-key-generate_projects_skills_{app} button").click(timeout=120_000)
                else:
                    gid = manifest["drafts"][str(app)]
                    version_box = page.locator(f".st-key-phase9e1_workspace_version_{app}")
                    version = version_box.get_by_role("combobox")
                    if gid[:8] not in version.input_value():
                        version.click(timeout=120_000)
                        version.fill(gid[:8])
                        version.press("Enter")
                        browser_expect(version).to_have_value(re.compile(gid[:8]))
                    load = page.locator(f".st-key-phase9e1_workspace_load_{app}_{gid} button")
                    if load.is_enabled():
                        load.click(timeout=120_000)
                    if representative:
                        page.locator(f".st-key-adaptive_project_fit_mode_{app}").get_by_text(
                            "Portfolio Quality Optimization (preview)", exact=True).click(timeout=120_000)
                        page.locator(f".st-key-adaptive_skills_mode_{app}").get_by_text(
                            "Full-pool optimized", exact=True).click(timeout=120_000)
                    if representative or args.mode == "three-native":
                        effort = page.locator(f".st-key-b228_joint_effort_{app}").get_by_role("combobox")
                        if effort.input_value(timeout=120_000) != effort_label:
                            effort.click(timeout=120_000)
                            effort.fill(effort_label, timeout=120_000)
                            page.get_by_role("option", name=effort_label, exact=True).click(timeout=120_000)
                        browser_expect(effort).to_have_value(effort_label, timeout=120_000)
                        # Wait for the server-side rerun, not just the local input value.
                        page.wait_for_function(
                            "() => document.body.innerText.includes('Saved shortlist') || "
                            "document.body.innerText.includes('Complete pool')", timeout=120_000)
                    page.locator(f".st-key-generate_docx_{app} button").click(timeout=120_000)
                expect(app, "running" if index == 0 else "queued", "fitting" if index == 0 else None)
                if representative or args.mode == "three-native":
                    submitted = next(r for r in rows() if r["application_id"] == app)
                    request = json.loads(submitted["request"])
                    settings = request["fit_settings"]
                    assert settings.get("joint_optimization_effort") == effort_label.lower()
                    if representative:
                        assert request["generation_id"] == gid and request.get("optimizer_mode")
                        assert settings.get("adaptive_projects_mode") == "portfolio_quality"
                        assert settings.get("adaptive_skills_mode") == "full_pool_optimized"
                        assert settings.get("joint_screening_mode") == "complete"
                if index == 0:
                    arrived(app)
                page.get_by_text(re.compile(rf"Background tailoring · App {app} ·")).wait_for(timeout=120_000)
                for other in apps:
                    if other != app:
                        assert not page.get_by_text(re.compile(rf"Background tailoring · App {other} ·")).count()
                snapshot = record(f"submitted-{app}")
                assert sum(r["owner"] is not None and r["ended"] is None for r in snapshot) == 1
                page.screenshot(path=str(root / f"submitted-{app}.png"))
            snapshot = record("all-submitted")
            assert [r["application_id"] for r in snapshot] == apps
            assert [r["status"] for r in snapshot] == ["running", "queued", "queued"]
            for index, app in enumerate(apps):
                if index:
                    if args.mode == "three-mixed" and index == 1:
                        expect(app, "running", "generating")
                        arrived(app)
                        open_replay_application(page, app)
                        running_panel = page.get_by_text(re.compile(
                            rf"Background tailoring · App {app} · Running · generating"
                        ))
                        running_panel.wait_for(timeout=120_000)
                        running_panel.scroll_into_view_if_needed()
                        page.screenshot(path=str(root / "projects-skills-running.png"))
                    else:
                        expect(app, "running", "fitting")
                        arrived(app)
                record(f"started-{app}")
                release(app)
                expect(app, "completed")
                record(f"completed-{app}")
            final = rows()
            assert all(r["result_generation_id"] for r in final)
            assert len({r["result_generation_id"] for r in final}) == 3
            for index, row in enumerate(final):
                request = json.loads(row["request"])
                assert request["generate_only"] == (args.mode == "three-mixed" and index == 1)
                if index:
                    assert row["started"] >= final[index - 1]["ended"]
                if not request["generate_only"] and not representative:
                    assert row["result_generation_id"] == manifest["drafts"][str(row["application_id"])]
            assert not errors, errors
            completed = True
        finally:
            if not completed and queue.is_file():
                from database.phase9f_background_jobs import BackgroundJobs
                jobs = BackgroundJobs(root / "data/applications.db")
                for row in rows():
                    if row["ended"] is None:
                        jobs.cancel(row["application_id"], row["id"])
            for app in apps:
                release(app)
            if not completed and queue.is_file():
                try:
                    wait_for(rows, lambda rs: all(r["ended"] is not None for r in rs), 60)
                except TimeoutError:
                    timeline.append({"event": "cleanup_wait_timed_out", "time": time()})
            try:
                page.screenshot(path=str(root / "three-last-state.png"), timeout=5000)
            except Exception:
                pass
            write_json(root / "three-timeline.json", {"events": timeline, "page_errors": errors, "final": rows()})
            browser.close()
    # Reopen the real UI and verify hydration, actual downloads and Phase 8.
    args.application = apps
    args.once = True
    args.verify = True
    automate_recovery(args, root)
    from tools.b254_three_application import verify_outputs
    verify_outputs(root, require_joint=args.mode == "three-native", representative=representative)


def automate_status(args, root):
    """Exercise terminal status and cancellation through the production UI."""
    from playwright.sync_api import sync_playwright

    apps = json.loads((root / "three-fixtures.json").read_text(encoding="utf-8"))["applications"]
    queue = root / "data/applications.db.tailoring-jobs.sqlite3"
    timeline = []

    def rows():
        if not queue.is_file():
            return []
        with closing(read_db(queue)) as con:
            con.row_factory = sqlite3.Row
            return [dict(row) for row in con.execute(
                "SELECT id,application_id,status,stage,owner,ended FROM jobs ORDER BY sequence")]

    def status(app, wanted):
        def find():
            return next((r for r in reversed(rows()) if r["application_id"] == app), None)
        row = wait_for(find, lambda r: r and r["status"] == wanted, args.timeout)
        timeline.append({"application": app, "status": wanted, "job": row["id"]})
        return row

    def release(app):
        (root / "barriers" / f"{app}.release").touch()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=["--disable-background-networking"])
        page = browser.new_page()
        url = f"http://127.0.0.1:{args.port}"
        page.route("**/*", lambda route: route.continue_()
                   if route.request.url.startswith(url + "/") else route.abort())
        try:
            page.goto(url)
            for app in apps:
                open_replay_application(page, app)
                page.locator(f".st-key-generate_docx_{app} button").click(timeout=120_000)
                status(app, "running" if app == apps[0] else "queued")
            page.get_by_text(re.compile(rf"Background tailoring · App {apps[2]} · Queued")).wait_for(timeout=120_000)
            open_replay_application(page, apps[1])
            page.get_by_role("button", name="Cancel queued execution", exact=True).click(timeout=120_000)
            status(apps[1], "cancelled")
            page.get_by_text("The execution was cancelled. The previously displayed result is unchanged.", exact=True).wait_for(timeout=120_000)
            page.screenshot(path=str(root / "queued-cancelled.png"))
            release(apps[0])
            status(apps[0], "completed")
            status(apps[2], "running")
            release(apps[2])
            status(apps[2], "failed")
            open_replay_application(page, apps[2])
            page.get_by_text("The operation failed. See the sanitized traceback for its origin.",
                             exact=True).wait_for(timeout=120_000)
            page.screenshot(path=str(root / "failed.png"))
            open_replay_application(page, apps[1])
            page.locator(f".st-key-generate_docx_{apps[1]} button").click(timeout=120_000)
            status(apps[1], "running")
            page.get_by_role("button", name="Cancel execution", exact=True).click(timeout=120_000)
            status(apps[1], "cancelled")
            page.get_by_text("The execution was cancelled. The previously displayed result is unchanged.", exact=True).wait_for(timeout=120_000)
            open_replay_application(page, apps[0])
            page.get_by_text(re.compile(r"Completed .+ is ready\. Result generation")).wait_for(timeout=120_000)
            attached = page.get_by_text("Completed — result loaded in this Application Session and up to date.", exact=True)
            if not attached.count():
                load = page.get_by_role("button", name="Load background result", exact=True)
                load.wait_for(timeout=120_000)
                page.screenshot(path=str(root / "completed-before-load.png"))
                load.click(timeout=120_000)
            attached.wait_for(timeout=120_000)
            page.screenshot(path=str(root / "completed.png"))
        finally:
            for app in apps:
                release(app)
            write_json(root / "status-timeline.json", timeline)
            browser.close()
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--artifacts-root", type=Path, default=REPO)
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--application", type=int, action="append", default=[])
    parser.add_argument("--mode", choices=("controlled", "native", "recovery", "generated",
                        *THREE_MODES, "queue-stress"), required=True)
    parser.add_argument("--port", type=int, default=18542)
    parser.add_argument("--generation", help="Select this exact existing draft in the first application.")
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--verify", action="store_true", help="Run Phase 8 on the disposable recovered fitted result.")
    parser.add_argument("--once", action="store_true", help="Check each loaded result once without navigation replay.")
    parser.add_argument("--resume-verification", action="store_true",
                        help="Verify completed three-app outputs without resubmitting or fitting.")
    parser.add_argument("--draft", metavar="APP:GENERATION", action="append", default=[])
    parser.add_argument("--preflight-only", action="store_true", help="Stage and check representative inputs without running Streamlit.")
    parser.add_argument("--synchronous-from", type=Path, help="Run normal Phase 9F fit synchronously using this browser queue receipt.")
    args = parser.parse_args()
    representative = args.mode == REPRESENTATIVE
    synthetic = (args.mode in THREE_MODES and not representative) or args.mode == "queue-stress"
    drafts = {}
    if representative and not args.resume_verification:
        for value in args.draft:
            if not (match := re.fullmatch(r"([1-9][0-9]*):([0-9a-fA-F]{32})", value)):
                parser.error("--draft must use APP:GENERATION with a full 32-character generation ID.")
            drafts[int(match[1])] = match[2]
        if len(args.draft) != 3 or len(drafts) != 3 or len(set(drafts.values())) != 3 or args.application or args.generation:
            parser.error("Provide three distinct --draft APP:GENERATION arguments.")
        args.application = list(drafts)
    elif args.draft or args.preflight_only:
        parser.error("--draft and --preflight-only require a new representative run.")
    if args.resume_verification and not args.mode.startswith("three-"):
        parser.error("--resume-verification requires a three-application mode.")
    if representative and args.synchronous_from:
        parser.error("Representative runs require background browser submissions.")
    if args.timeout <= 0:
        parser.error("--timeout must be positive.")
    if synthetic and (args.database or args.application or args.generation or args.synchronous_from):
        parser.error("Synthetic modes create their own disposable applications; omit database and application arguments.")
    if not synthetic and not args.resume_verification and not args.database:
        parser.error("--database is required for existing-workspace modes.")
    valid_count = (len(args.application) in (2, 3) if args.mode == "controlled" else
                   bool(args.application) if args.mode == "recovery" else len(args.application) == 1)
    if not (synthetic or representative) and (not valid_count or len(set(args.application)) != len(args.application)):
        parser.error("Controlled mode takes two or three distinct applications. Native mode takes one with a fitted draft.")
    if args.mode == "generated" and not args.generation:
        parser.error("Generated replay requires an existing unfitted --generation.")
    root = args.scratch.resolve()
    if args.resume_verification:
        if not (root / ".b254-disposable").is_file() or not (root / "three-fixtures.json").is_file():
            parser.error("Resume requires an existing disposable three-application workspace.")
        manifest = json.loads((root / "three-fixtures.json").read_text(encoding="utf-8"))
        expected_fixture = REPRESENTATIVE if representative else "synthetic shared evidence, distinct confirmed applications"
        if manifest.get("fixture") != expected_fixture:
            parser.error("The saved workspace does not match the selected fixture mode.")
        queue_path = root / "data/applications.db.tailoring-jobs.sqlite3"
        if not queue_path.is_file():
            parser.error("Resume requires a completed disposable queue.")
        with closing(read_db(queue_path)) as con:
            jobs = con.execute("SELECT application_id,status,result_generation_id FROM jobs ORDER BY sequence").fetchall()
        if ([row[0] for row in jobs] != manifest["applications"]
                or any(row[1] != "completed" or not row[2] for row in jobs)):
            parser.error("Resume requires exactly the three completed fixture jobs and no active work.")
    else:
        root.mkdir(parents=True, exist_ok=False)
    if not synthetic and not args.resume_verification:
        source = args.database.resolve(strict=True)
        stage_workspace(source, root, args.application, args.artifacts_root.resolve(strict=True),
                        rebase_artifacts=representative)
        if args.mode == "recovery":
            stage_completed_queue(source, root, args.application)
    if not args.resume_verification:
        (root / ".b254-disposable").touch()
    if (synthetic or representative) and not args.resume_verification:
        env = {**os.environ, "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1",
               "PYTHON_DOTENV_DISABLED": "1", "LITELLM_LOCAL_MODEL_COST_MAP": "True"}
        if representative:
            write_json(root / "representative-inputs.json", drafts)
        operation = "preflight" if representative else "stress" if args.mode == "queue-stress" else "seed"
        subprocess.run([sys.executable, "-B", "-m", "tools.b254_three_application", operation, str(root)],
                       cwd=root, env=env, check=True, timeout=300)
        if operation == "stress" or args.preflight_only:
            return
    if args.synchronous_from:
        args.synchronous_from = args.synchronous_from.resolve(strict=True)
        sys.path.insert(0, str(REPO))
        os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
        os.environ["PYTHON_DOTENV_DISABLED"] = "1"
        os.chdir(root)
        compare_synchronous(args, root)
        return
    # The application uses cwd-relative SQLite/output paths. A guard in the
    # runner also blocks every provider completion, including on UI mistakes.
    env = {**os.environ, "PYTHONPATH": str(REPO), "B254_BROWSER_CHILD": "1",
           "B254_BROWSER_MODE": args.mode, "LITELLM_LOCAL_MODEL_COST_MAP": "True",
           "B254_BARRIER_TIMEOUT": str(args.timeout),
           "STREAMLIT_BROWSER_GATHER_USAGE_STATS": "false", "PYTHONDONTWRITEBYTECODE": "1",
           "PYTHON_DOTENV_DISABLED": "1"}
    if args.mode == "generated":
        env["B254_BROWSER_GENERATION"] = args.generation
    with (root / "streamlit.log").open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-B", "-m", "streamlit", "run", str(Path(__file__).resolve()),
             "--server.headless=true", "--server.address=127.0.0.1",
             f"--server.port={args.port}", "--server.fileWatcherType=none"],
            cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            def healthy():
                if process.poll() is not None:
                    raise RuntimeError("The disposable Streamlit server exited.")
                try:
                    with urlopen(f"http://127.0.0.1:{args.port}/_stcore/health", timeout=1) as res:
                        return res.status == 200
                except OSError:
                    return False

            wait_for(healthy, bool, 60)
            if args.resume_verification:
                args.application = manifest["applications"]
                args.once = args.verify = True
                automate_recovery(args, root)
                from tools.b254_three_application import verify_outputs
                verify_outputs(root, require_joint=args.mode == "three-native", representative=representative)
            elif args.mode == "three-status":
                automate_status(args, root)
            elif args.mode.startswith("three-"):
                automate_three(args, root)
            elif args.mode == "recovery":
                automate_recovery(args, root)
            else:
                automate(args, root)
                if args.mode in ("native", "generated"):
                    automate_recovery(args, root)
        finally:
            process.terminate()
            process.wait(timeout=20)


if __name__ == "__main__":
    if os.environ.get("B254_BROWSER_CHILD") == "1":
        run_app()
    else:
        main()
