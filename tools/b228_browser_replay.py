"""Capture a saved application in the real Streamlit UI using an isolated database copy."""
from __future__ import annotations

import argparse
from contextlib import closing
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


def capture(args):
    from playwright.sync_api import sync_playwright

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
                errors = []
                result = {"application_id": args.application_id, "browser_errors": errors, "modes": []}
                page.on("pageerror", lambda error: errors.append(str(error)))
                try:
                    def open_session():
                        page.goto(url, wait_until="domcontentloaded")
                        page.get_by_text("Application Sessions", exact=True).first.click(timeout=35000)
                        picker = page.locator('[data-testid="stSelectbox"]').filter(
                            has_text="Application sessions shown",
                        ).get_by_role("combobox")
                        picker.click(timeout=35000)
                        page.get_by_role("option", name="All", exact=True).click()
                        page.get_by_role("button", name=re.compile(rf"App #{args.application_id} ·")).first.click(timeout=30000)
                        controls = page.get_by_text("Adaptive Skills selection (no AI calls)", exact=True)
                        controls.wait_for(timeout=35000)
                        controls.scroll_into_view_if_needed()
                        return page.get_by_role("radiogroup", name="Skills policy for this fitted résumé")

                    group = open_session()
                    result["adaptive_controls_visible"] = bool(group.count())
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
                        if args.build_fit:
                            fit_button = page.get_by_role("button", name="Generate and Fit Tailored Resume DOCX")
                            if fit_button.is_enabled():
                                fit_button.click()
                                receipt = page.get_by_text(re.compile(r"Last Generate & Fit: (completed|failed)")).first
                                receipt.wait_for(timeout=300000)
                                result["build_fit"] = receipt.inner_text()
                                phase8 = page.get_by_text(re.compile(r"Phase 8 is current for this exact fitted snapshot")).first
                                try:
                                    phase8.wait_for(timeout=35000)
                                    result["phase8_current"] = True
                                except Exception:
                                    result["phase8_current"] = False
                                receipt.scroll_into_view_if_needed()
                                page.screenshot(path=output / "build-fit.png")
                            else:
                                result["build_fit"] = "disabled"
                    result["status"] = "captured"
                except Exception as error:
                    result.update(status="incomplete", error=str(error))
                    page.screenshot(path=output / "browser-incomplete.png")
                finally:
                    (output / "browser.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
                    context.tracing.stop(path=output / "browser-trace.zip")
                    browser.close()
        finally:
            server.terminate()
            server.wait(timeout=20)


def main():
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
    capture(parser.parse_args())


if __name__ == "__main__":
    main()
