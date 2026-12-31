#!/usr/bin/env python3
"""B2.55.0 dependency-aware targeted regression runner.

Plans (and, when not in dry-run mode, executes safe L0-L3) focused tests from
the regression registry. Expensive L4/L5 validations are reported as deferred
and are never started automatically.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from collections import deque
from pathlib import Path
from typing import Any

REGISTRY_DIR = Path(__file__).resolve().parents[1] / "registry"
if str(REGISTRY_DIR) not in sys.path:
    sys.path.insert(0, str(REGISTRY_DIR))
import validate_registry as registry_validator  # noqa: E402

SCHEMA_VERSION = "b2550-targeted-regression-plan-v1"
VALIDATION_LEVELS = ("L0", "L1", "L2", "L3", "L4", "L5")
SAFE_EXECUTION_LEVELS = {"L0", "L1", "L2", "L3"}
EXPENSIVE_LEVELS = {"L4", "L5"}

EXIT_OK = 0
EXIT_TEST_OR_ARTIFACT_FAILURE = 1
EXIT_USAGE_OR_REGISTRY_ERROR = 2
EXIT_UNMAPPED_CHANGES = 3
EXIT_DEFERRED_VALIDATION = 4
EXIT_NO_MATCHING_PROTECTIONS = 5

# Registry validator errors about file presence are handled per selected entry
# by this runner so missing tests/fixtures can be reported precisely.
NON_FATAL_VALIDATOR_CODES = {"missing_source_file", "missing_test_file"}


def normalize_rel_path(path: str | Path) -> str:
    value = str(path).replace("\\", "/")
    while value.startswith("./"):
        value = value[2:]
    return value


def to_repo_relative(path: str | Path, root: Path) -> str:
    candidate = Path(path)
    if candidate.is_absolute():
        try:
            return candidate.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            return normalize_rel_path(path)
    return normalize_rel_path(path)


# Reuse the validator's canonical registry loader instead of duplicating JSON/IO handling.
load_registry = registry_validator.load_registry


def index_entries(data: Any) -> tuple[dict[str, dict[str, Any]], list[str], list[str]]:
    """Index registry entries once for the runner and architecture guards."""
    issues: list[str] = []
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return {}, [], ["Registry 'entries' must be a list."]
    by_id: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            issues.append(f"Registry entry at index {index} is not an object.")
            continue
        pid = entry.get("protection_id")
        if not isinstance(pid, str) or not pid.strip():
            issues.append(f"Registry entry at index {index} has no valid protection_id.")
            continue
        if pid in by_id:
            issues.append(f"Duplicate protection_id {pid!r}.")
            continue
        by_id[pid] = entry
        order.append(pid)
    return by_id, order, issues


def _run_git(root: Path, args: list[str]) -> str:
    completed = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(f"git {' '.join(args)} failed: {detail}")
    return completed.stdout


def parse_name_status_z(output: str) -> list[dict[str, Any]]:
    """Parse `git diff --name-status -z -M` output into change events."""
    fields = output.split("\0")
    events: list[dict[str, Any]] = []
    index = 0
    while index < len(fields):
        status = fields[index]
        index += 1
        if not status:
            continue
        if status[:1] in {"R", "C"}:
            if index + 1 >= len(fields):
                break
            old_path = fields[index]
            new_path = fields[index + 1]
            index += 2
            events.append(
                {
                    "status": status,
                    "path": normalize_rel_path(new_path),
                    "old_path": normalize_rel_path(old_path),
                }
            )
        else:
            if index >= len(fields):
                break
            path = fields[index]
            index += 1
            if path:
                events.append({"status": status, "path": normalize_rel_path(path)})
    return events


def collect_git_changes(
    root: Path,
    *,
    base: str | None = None,
    staged: bool = False,
    unstaged: bool = False,
    untracked: bool = False,
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []

    if base:
        for event in parse_name_status_z(
            _run_git(root, ["diff", "--name-status", "-z", "-M", base])
        ):
            event["change_source"] = f"git_base:{base}"
            events.append(event)

    if staged:
        for event in parse_name_status_z(
            _run_git(root, ["diff", "--cached", "--name-status", "-z", "-M"])
        ):
            event["change_source"] = "git_staged"
            events.append(event)

    if unstaged:
        for event in parse_name_status_z(
            _run_git(root, ["diff", "--name-status", "-z", "-M"])
        ):
            event["change_source"] = "git_unstaged"
            events.append(event)

    if untracked:
        output = _run_git(root, ["ls-files", "--others", "--exclude-standard", "-z"])
        for path in output.split("\0"):
            if path:
                events.append(
                    {
                        "status": "??",
                        "path": normalize_rel_path(path),
                        "change_source": "git_untracked",
                    }
                )

    return events


def classify_unmapped_change(path: str) -> str:
    normalized = normalize_rel_path(path)
    if normalized.startswith("diagnostics/"):
        return "diagnostic_tooling"
    if (
        normalized.startswith("tests/")
        or "/tests/" in normalized
        or Path(normalized).name.startswith("test_")
    ):
        return "test"
    if normalized.startswith("docs/") or normalized.lower().endswith(".md"):
        return "documentation"
    return "production"


def fixture_paths(entry: dict[str, Any]) -> list[str]:
    result: list[str] = []
    fixtures = entry.get("fixtures", [])
    if not isinstance(fixtures, list):
        return result
    for item in fixtures:
        if isinstance(item, str) and item.strip():
            result.append(normalize_rel_path(item))
        elif isinstance(item, dict) and isinstance(item.get("path"), str) and item["path"].strip():
            result.append(normalize_rel_path(item["path"]))
    return result


def source_change_accounting(path: str, affected_changes: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Return tracked deletion/rename accounting for a missing registered source.

    Only explicit Git change events can account for a missing source. An
    explicit `--changed-file` selection does not assert that the file was
    deleted or renamed, so it cannot hide a missing required source.
    """
    normalized = normalize_rel_path(path)
    for change in affected_changes:
        if normalize_rel_path(change.get("path") or "") != normalized:
            continue
        status = str(change.get("status") or "")
        if status.startswith("D"):
            return {
                "reason": "source_file_deleted",
                "change_status": status,
                "change_source": change.get("change_source"),
            }
        if (
            status.startswith("R")
            and change.get("old_path_role")
            and change.get("related_path")
        ):
            return {
                "reason": "source_file_renamed",
                "change_status": status,
                "change_source": change.get("change_source"),
                "renamed_to": normalize_rel_path(change["related_path"]),
            }
    return None


def build_sources(
    entries_by_id: dict[str, dict[str, Any]],
    selected_ids: list[str],
    root: Path,
    affected_changes: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Report missing required sources separately from accounted deletions/renames."""
    missing_sources: list[dict[str, Any]] = []
    accounted_source_changes: list[dict[str, Any]] = []
    for pid in selected_ids:
        entry = entries_by_id[pid]
        source_paths = [normalize_rel_path(p) for p in (entry.get("source_paths") or [])]
        if not source_paths:
            missing_sources.append(
                {
                    "protection_id": pid,
                    "path": None,
                    "reason": "no_source_paths_registered",
                    "accounted": False,
                }
            )
        for source_path in source_paths:
            if (root / source_path).is_file():
                continue
            accounting = source_change_accounting(source_path, affected_changes)
            if accounting is not None:
                accounted_source_changes.append(
                    {
                        "protection_id": pid,
                        "path": source_path,
                        "reason": accounting["reason"],
                        "accounted": True,
                        "change_status": accounting.get("change_status"),
                        "change_source": accounting.get("change_source"),
                        **(
                            {"renamed_to": accounting["renamed_to"]}
                            if accounting.get("renamed_to")
                            else {}
                        ),
                    }
                )
            else:
                missing_sources.append(
                    {
                        "protection_id": pid,
                        "path": source_path,
                        "reason": "source_file_missing",
                        "accounted": False,
                    }
                )
    return missing_sources, accounted_source_changes


def select_and_expand(
    entries_by_id: dict[str, dict[str, Any]],
    entry_order: list[str],
    *,
    explicit_protections: list[str],
    defects: list[str],
    areas: list[str],
    affected_changes: list[dict[str, Any]],
) -> dict[str, Any]:
    reasons: dict[str, list[str]] = {}
    selection_errors: list[dict[str, Any]] = []
    unmapped: list[dict[str, Any]] = []
    matched_paths: dict[str, dict[str, list[str]]] = {}

    def add_reason(pid: str, reason: str) -> None:
        bucket = reasons.setdefault(pid, [])
        if reason not in bucket:
            bucket.append(reason)

    for pid in explicit_protections:
        if pid not in entries_by_id:
            selection_errors.append(
                {
                    "code": "unknown_protection",
                    "message": f"Unknown protection_id {pid!r}.",
                    "protection_id": pid,
                }
            )
        else:
            add_reason(pid, "explicit_protection")

    for defect in defects:
        matches = [
            pid
            for pid in entry_order
            if defect in (entries_by_id[pid].get("defect_ids") or [])
        ]
        if not matches:
            selection_errors.append(
                {
                    "code": "unknown_defect",
                    "message": f"No registry entries reference defect_id {defect!r}.",
                    "defect_id": defect,
                }
            )
        for pid in matches:
            add_reason(pid, f"defect_match:{defect}")

    for area in areas:
        normalized_area = normalize_rel_path(area).strip("/")
        matches = []
        for pid in entry_order:
            entry = entries_by_id[pid]
            paths = list(entry.get("source_paths") or []) + list(entry.get("test_paths") or [])
            for candidate in paths:
                normalized = normalize_rel_path(candidate)
                if (
                    normalized == normalized_area
                    or normalized.startswith(normalized_area + "/")
                    or normalized.split("/")[0] == normalized_area
                ):
                    matches.append(pid)
                    break
        if not matches:
            selection_errors.append(
                {
                    "code": "unknown_area",
                    "message": f"No registry entries match architecture area {area!r}.",
                    "area": area,
                }
            )
        for pid in matches:
            add_reason(pid, f"area_match:{normalized_area}")

    # Build path lookup.
    source_index: dict[str, list[str]] = {}
    test_index: dict[str, list[str]] = {}
    for pid in entry_order:
        entry = entries_by_id[pid]
        for path in entry.get("source_paths") or []:
            source_index.setdefault(normalize_rel_path(path), []).append(pid)
        for path in entry.get("test_paths") or []:
            test_index.setdefault(normalize_rel_path(path), []).append(pid)

    for change in affected_changes:
        path = normalize_rel_path(change["path"])
        matched_sources = source_index.get(path, [])
        matched_tests = test_index.get(path, [])
        if matched_sources or matched_tests:
            record = matched_paths.setdefault(path, {"source_protections": [], "test_protections": []})
            for pid in matched_sources:
                add_reason(pid, f"changed_source:{path}")
                if pid not in record["source_protections"]:
                    record["source_protections"].append(pid)
            for pid in matched_tests:
                add_reason(pid, f"changed_test:{path}")
                if pid not in record["test_protections"]:
                    record["test_protections"].append(pid)
        else:
            category = classify_unmapped_change(path)
            unmapped.append(
                {
                    "path": path,
                    "status": change.get("status"),
                    "change_source": change.get("change_source"),
                    "category": category,
                    "reason": "path is not mapped to any registry source_paths or test_paths",
                }
            )

    # Transitive dependency closure with an explicit guard against cycles.
    selected_direct = [pid for pid in entry_order if pid in reasons]
    expanded: set[str] = set()
    queue: deque[str] = deque(selected_direct)
    while queue:
        pid = queue.popleft()
        if pid in expanded:
            continue
        expanded.add(pid)
        entry = entries_by_id[pid]
        for dep in entry.get("depends_on") or []:
            if dep not in entries_by_id:
                selection_errors.append(
                    {
                        "code": "unknown_dependency",
                        "message": f"Entry {pid} depends on unknown protection_id {dep!r}.",
                        "protection_id": pid,
                    }
                )
                continue
            reason = f"dependency_of:{pid}"
            was_selected = dep in reasons
            add_reason(dep, reason)
            if not was_selected:
                queue.append(dep)
            elif dep not in expanded and reason not in reasons.get(dep, []):
                queue.append(dep)

    selected_in_order = [pid for pid in entry_order if pid in reasons]

    # Annotate affected paths with matched protections for report clarity.
    for change in affected_changes:
        path = normalize_rel_path(change["path"])
        change["matched_protections"] = matched_paths.get(path, {})

    return {
        "selected_ids": selected_in_order,
        "reasons": reasons,
        "selection_errors": selection_errors,
        "unmapped": unmapped,
    }


def build_tests(
    entries_by_id: dict[str, dict[str, Any]],
    selected_ids: list[str],
    root: Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    missing_tests: list[dict[str, Any]] = []
    missing_fixtures: list[dict[str, Any]] = []
    tests_by_path: dict[str, dict[str, Any]] = {}

    for pid in selected_ids:
        entry = entries_by_id[pid]
        level = entry.get("required_validation_level")
        test_paths = [normalize_rel_path(p) for p in (entry.get("test_paths") or [])]
        if not test_paths:
            missing_tests.append(
                {
                    "protection_id": pid,
                    "path": None,
                    "reason": "no_test_paths_registered",
                }
            )
        for test_path in test_paths:
            exists = (root / test_path).is_file()
            if not exists:
                missing_tests.append(
                    {
                        "protection_id": pid,
                        "path": test_path,
                        "reason": "test_file_missing",
                    }
                )
            record = tests_by_path.setdefault(
                test_path,
                {
                    "path": test_path,
                    "protection_ids": [],
                    "validation_levels": [],
                    "fixture_paths": [],
                    "file_exists": exists,
                },
            )
            if pid not in record["protection_ids"]:
                record["protection_ids"].append(pid)
            if level not in record["validation_levels"]:
                record["validation_levels"].append(level)
            record["file_exists"] = record["file_exists"] and exists

        for fixture in fixture_paths(entry):
            exists = (root / fixture).is_file()
            if not exists:
                missing_fixtures.append(
                    {
                        "protection_id": pid,
                        "path": fixture,
                        "reason": "fixture_file_missing",
                    }
                )
            for test_path in test_paths:
                record = tests_by_path.get(normalize_rel_path(test_path))
                if record is not None and fixture not in record["fixture_paths"]:
                    record["fixture_paths"].append(fixture)

    tests: list[dict[str, Any]] = []
    for record in tests_by_path.values():
        levels = [lvl for lvl in VALIDATION_LEVELS if lvl in record["validation_levels"]]
        record["validation_levels"] = levels
        runnable_levels = [lvl for lvl in levels if lvl in SAFE_EXECUTION_LEVELS]
        deferred = not runnable_levels
        record["runnable_levels"] = runnable_levels
        record["deferred"] = deferred
        record["executable"] = bool(runnable_levels) and record["file_exists"]
        if not record["file_exists"]:
            record["status"] = "missing"
        elif deferred:
            record["status"] = "deferred"
        else:
            record["status"] = "planned"
        tests.append(record)

    return tests, missing_tests, missing_fixtures


def build_deferred_validations(
    entries_by_id: dict[str, dict[str, Any]],
    selected_ids: list[str],
) -> list[dict[str, Any]]:
    deferred: list[dict[str, Any]] = []
    for pid in selected_ids:
        entry = entries_by_id[pid]
        level = entry.get("required_validation_level")
        if level in EXPENSIVE_LEVELS:
            deferred.append(
                {
                    "protection_id": pid,
                    "required_validation_level": level,
                    "reason": "expensive_validation_not_automatically_executed",
                    "test_paths": [normalize_rel_path(p) for p in (entry.get("test_paths") or [])],
                    "message": (
                        f"{pid} requires {level}; runner reports this as deferred/incomplete "
                        "and does not start browser/native or full-suite validation automatically."
                    ),
                }
            )
    return deferred


def test_module_name(path: str) -> str:
    normalized = normalize_rel_path(path)
    if normalized.endswith(".py"):
        normalized = normalized[:-3]
    return normalized.replace("/", ".")


def run_test(test: dict[str, Any], root: Path, timeout: float, dry_run: bool) -> None:
    if dry_run:
        test["status"] = "deferred" if test["deferred"] else "planned"
        return
    if not test["executable"]:
        test["status"] = "missing" if not test["file_exists"] else "deferred"
        return

    module = test_module_name(test["path"])
    command = [sys.executable, "-m", "unittest", module]
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    started = time.monotonic()
    try:
        completed = subprocess.run(
            command,
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            check=False,
        )
        duration = round(time.monotonic() - started, 3)
        test["command"] = command
        test["duration_seconds"] = duration
        test["returncode"] = completed.returncode
        test["stdout_tail"] = completed.stdout[-4000:]
        test["stderr_tail"] = completed.stderr[-4000:]
        test["status"] = "passed" if completed.returncode == 0 else "failed"
    except subprocess.TimeoutExpired as exc:
        test["command"] = command
        test["duration_seconds"] = round(time.monotonic() - started, 3)
        test["returncode"] = None
        test["stdout_tail"] = (exc.stdout or "")[-4000:] if isinstance(exc.stdout, str) else ""
        test["stderr_tail"] = (exc.stderr or "")[-4000:] if isinstance(exc.stderr, str) else ""
        test["status"] = "timeout"


def build_report(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    root = Path(args.root).resolve()
    registry = Path(args.registry).resolve()
    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "repository_root": str(root),
        "registry": str(registry),
        "dry_run": bool(args.dry_run),
        "change_sources": {
            "explicit_files": bool(args.changed_file),
            "base": args.base,
            "staged": bool(args.staged),
            "unstaged": bool(args.unstaged),
            "untracked": bool(args.untracked),
        },
        "changed_files": [],
        "selected_protections": [],
        "tests": [],
        "deferred_validations": [],
        "unmapped_changes": [],
        "unmapped_production_changes": [],
        "unmapped_test_changes": [],
        "missing_tests": [],
        "missing_sources": [],
        "accounted_source_changes": [],
        "missing_fixtures": [],
        "provisional_protections": [],
        "incomplete_coverage_protections": [],
        "not_accepted_protections": [],
        "unavailable_validations": [],
        "coverage": {},
        "registry_errors": [],
        "registry_warnings": [],
        "selection_errors": [],
        "execution": {
            "requested": not args.dry_run,
            "executed": False,
            "skipped_reason": None,
            "tests_total": 0,
            "tests_passed": 0,
            "tests_failed": 0,
            "tests_deferred": 0,
            "tests_not_run": 0,
        },
    }

    data, load_error = load_registry(registry)
    if load_error is not None:
        report["registry_errors"].append(load_error)
        report["exit_code"] = EXIT_USAGE_OR_REGISTRY_ERROR
        return EXIT_USAGE_OR_REGISTRY_ERROR, report

    validator_errors = registry_validator.validate_registry(data, root)
    structural_errors: list[dict[str, Any]] = []
    for error in validator_errors:
        if error.get("code") in NON_FATAL_VALIDATOR_CODES:
            report["registry_warnings"].append(error)
        else:
            structural_errors.append(error)
    if structural_errors:
        report["registry_errors"].extend(structural_errors)
        report["exit_code"] = EXIT_USAGE_OR_REGISTRY_ERROR
        return EXIT_USAGE_OR_REGISTRY_ERROR, report

    entries_by_id, entry_order, _ = index_entries(data)

    has_criteria = any(
        [
            args.changed_file,
            args.base,
            args.staged,
            args.unstaged,
            args.untracked,
            args.protection,
            args.defect,
            args.area,
        ]
    )
    if not has_criteria:
        report["registry_errors"].append(
            {
                "code": "no_selection_criteria",
                "message": (
                    "No selection criteria provided. Use --changed-file, --base, --staged, "
                    "--unstaged, --untracked, --protection, --defect, or --area."
                ),
            }
        )
        report["exit_code"] = EXIT_USAGE_OR_REGISTRY_ERROR
        return EXIT_USAGE_OR_REGISTRY_ERROR, report

    events: list[dict[str, Any]] = []
    for raw_path in args.changed_file or []:
        events.append(
            {
                "status": "explicit",
                "path": to_repo_relative(raw_path, root),
                "change_source": "explicit",
            }
        )

    include_untracked = bool(args.untracked)
    if args.base and not args.no_untracked:
        include_untracked = True
    report["change_sources"]["untracked"] = include_untracked

    try:
        if args.base or args.staged or args.unstaged or include_untracked:
            events.extend(
                collect_git_changes(
                    root,
                    base=args.base,
                    staged=bool(args.staged),
                    unstaged=bool(args.unstaged),
                    untracked=include_untracked,
                )
            )
    except RuntimeError as exc:
        report["registry_errors"].append({"code": "git_error", "message": str(exc)})
        report["exit_code"] = EXIT_USAGE_OR_REGISTRY_ERROR
        return EXIT_USAGE_OR_REGISTRY_ERROR, report

    # Expand rename events so old and new paths are both mapped/reported.
    affected: list[dict[str, Any]] = []
    seen_affected: set[tuple[str, str, str, str]] = set()
    for event in events:
        candidates = [
            {
                "path": normalize_rel_path(event["path"]),
                "status": event.get("status"),
                "change_source": event.get("change_source"),
                "related_path": event.get("old_path"),
            }
        ]
        if event.get("old_path"):
            candidates.append(
                {
                    "path": normalize_rel_path(event["old_path"]),
                    "status": event.get("status"),
                    "change_source": event.get("change_source"),
                    "related_path": event.get("path"),
                    "old_path_role": True,
                }
            )
        for candidate in candidates:
            key = (
                candidate["path"],
                str(candidate.get("status")),
                str(candidate.get("change_source")),
                str(candidate.get("old_path_role", False)),
            )
            if key not in seen_affected:
                seen_affected.add(key)
                affected.append(candidate)

    selection = select_and_expand(
        entries_by_id,
        entry_order,
        explicit_protections=args.protection or [],
        defects=args.defect or [],
        areas=args.area or [],
        affected_changes=affected,
    )
    report["changed_files"] = affected
    report["selection_errors"] = selection["selection_errors"]
    report["unmapped_changes"] = selection["unmapped"]
    report["unmapped_production_changes"] = [
        item for item in selection["unmapped"] if item["category"] == "production"
    ]
    report["unmapped_test_changes"] = [
        item for item in selection["unmapped"] if item["category"] == "test"
    ]

    if selection["selection_errors"]:
        report["exit_code"] = EXIT_USAGE_OR_REGISTRY_ERROR
        return EXIT_USAGE_OR_REGISTRY_ERROR, report

    selected_ids = selection["selected_ids"]
    for pid in selected_ids:
        entry = entries_by_id[pid]
        level = entry.get("required_validation_level")
        if entry.get("provisional") is True:
            report["provisional_protections"].append(pid)
        if (
            entry.get("coverage_status") in {"incomplete", "partial"}
            or entry.get("verification_status") in {"under_investigation", "unverified"}
        ):
            report["incomplete_coverage_protections"].append(pid)
        if entry.get("acceptance_status") in {"not_accepted", "pending"}:
            report["not_accepted_protections"].append(pid)
        report["selected_protections"].append(
            {
                "protection_id": pid,
                "description": entry.get("description"),
                "defect_ids": list(entry.get("defect_ids") or []),
                "required_validation_level": level,
                "verification_status": entry.get("verification_status"),
                "reasons": selection["reasons"].get(pid, []),
                "depends_on": list(entry.get("depends_on") or []),
                "source_paths": [normalize_rel_path(p) for p in (entry.get("source_paths") or [])],
                "test_paths": [normalize_rel_path(p) for p in (entry.get("test_paths") or [])],
                "fixtures": fixture_paths(entry),
                "deferred_validation": level in EXPENSIVE_LEVELS,
            }
        )

    tests, missing_tests, missing_fixtures = build_tests(entries_by_id, selected_ids, root)
    missing_sources, accounted_source_changes = build_sources(
        entries_by_id, selected_ids, root, affected
    )
    report["tests"] = tests
    report["missing_tests"] = missing_tests
    report["missing_sources"] = missing_sources
    report["accounted_source_changes"] = accounted_source_changes
    report["missing_fixtures"] = missing_fixtures
    report["deferred_validations"] = build_deferred_validations(entries_by_id, selected_ids)
    report["unavailable_validations"] = [
        {
            "kind": "missing_test",
            "protection_id": item["protection_id"],
            "path": item["path"],
            "reason": item["reason"],
        }
        for item in missing_tests
    ] + [
        {
            "kind": "missing_source",
            "protection_id": item["protection_id"],
            "path": item["path"],
            "reason": item["reason"],
        }
        for item in missing_sources
    ] + [
        {
            "kind": "missing_fixture",
            "protection_id": item["protection_id"],
            "path": item["path"],
            "reason": item["reason"],
        }
        for item in missing_fixtures
    ]

    blocking_unmapped = bool(report["unmapped_production_changes"]) or bool(
        report["unmapped_test_changes"]
    )
    execute_allowed = not args.dry_run and not blocking_unmapped and selected_ids

    if args.dry_run:
        for test in tests:
            test["status"] = "deferred" if test["deferred"] else "planned"
            if not test["file_exists"]:
                test["status"] = "missing"
    elif not execute_allowed:
        report["execution"]["skipped_reason"] = (
            "unmapped_changes_present" if blocking_unmapped else "no_selected_protections"
        )
        for test in tests:
            if not test["file_exists"]:
                test["status"] = "missing"
            elif test["deferred"]:
                test["status"] = "deferred"
            else:
                test["status"] = "not_run"
    else:
        runnable_tests = [test for test in tests if test["executable"]]
        report["execution"]["executed"] = bool(runnable_tests)
        if not runnable_tests:
            report["execution"]["skipped_reason"] = "no_safe_executable_tests"
        for test in tests:
            run_test(test, root, float(args.timeout), dry_run=False)

    report["execution"]["tests_total"] = len(tests)
    report["execution"]["tests_passed"] = sum(1 for t in tests if t["status"] == "passed")
    report["execution"]["tests_failed"] = sum(
        1 for t in tests if t["status"] in {"failed", "timeout"}
    )
    report["execution"]["tests_deferred"] = sum(1 for t in tests if t["status"] == "deferred")
    report["execution"]["tests_not_run"] = sum(
        1 for t in tests if t["status"] not in {"passed", "failed", "timeout", "deferred"}
    )

    coverage_reasons: list[str] = []
    if not selected_ids:
        coverage_reasons.append("no_selected_protections")
    if args.dry_run:
        coverage_reasons.append("dry_run_selection_only")
    if blocking_unmapped:
        coverage_reasons.append("unmapped_changes_present")
    if missing_tests:
        coverage_reasons.append("missing_tests")
    if missing_sources:
        coverage_reasons.append("missing_sources")
    if missing_fixtures:
        coverage_reasons.append("missing_fixtures")
    if report["provisional_protections"]:
        coverage_reasons.append("provisional_protections_present")
    if report["incomplete_coverage_protections"]:
        coverage_reasons.append("incomplete_coverage_protections_present")
    if report["not_accepted_protections"]:
        coverage_reasons.append("not_accepted_protections_present")
    if report["deferred_validations"]:
        coverage_reasons.append("deferred_validation_requirements")
    if report["unavailable_validations"]:
        coverage_reasons.append("unavailable_validation_requirements")
    for item in report["selected_protections"]:
        if item.get("verification_status") != "verified":
            coverage_reasons.append(
                f"verification_status_not_verified:{item['protection_id']}"
            )
    if report["execution"]["tests_failed"] > 0:
        coverage_reasons.append("test_failures_or_timeouts")
    if report["execution"]["tests_not_run"] > 0:
        coverage_reasons.append("tests_not_run")
    if not args.dry_run and selected_ids and not report["execution"]["executed"]:
        coverage_reasons.append("test_execution_not_performed")

    coverage_complete = not coverage_reasons and bool(selected_ids)
    report["coverage"] = {
        "complete": coverage_complete,
        "status": (
            "complete"
            if coverage_complete
            else ("unavailable" if not selected_ids else "incomplete")
        ),
        "selection_succeeded": bool(selected_ids) and not report["selection_errors"],
        "test_execution_completed": bool(
            not args.dry_run
            and report["execution"]["executed"]
            and report["execution"]["tests_failed"] == 0
            and report["execution"]["tests_not_run"] == 0
        ),
        "reasons": list(dict.fromkeys(coverage_reasons)),
        "selected_protections": len(selected_ids),
        "unique_tests": len(tests),
        "tests_passed": report["execution"]["tests_passed"],
        "tests_failed": report["execution"]["tests_failed"],
        "tests_deferred": report["execution"]["tests_deferred"],
        "tests_not_run": report["execution"]["tests_not_run"],
        "provisional_protections": list(report["provisional_protections"]),
        "incomplete_coverage_protections": list(
            report["incomplete_coverage_protections"]
        ),
        "not_accepted_protections": list(report["not_accepted_protections"]),
        "deferred_validations": len(report["deferred_validations"]),
        "unavailable_validations": len(report["unavailable_validations"]),
    }

    if not selected_ids:
        exit_code = (
            EXIT_UNMAPPED_CHANGES
            if blocking_unmapped
            else EXIT_NO_MATCHING_PROTECTIONS
        )
    elif blocking_unmapped:
        exit_code = EXIT_UNMAPPED_CHANGES
    elif (
        missing_tests
        or missing_sources
        or missing_fixtures
        or report["execution"]["tests_failed"] > 0
    ):
        exit_code = EXIT_TEST_OR_ARTIFACT_FAILURE
    elif not args.dry_run and report["deferred_validations"]:
        exit_code = EXIT_DEFERRED_VALIDATION
    else:
        exit_code = EXIT_OK

    report["exit_code"] = exit_code
    return exit_code, report


def print_human(report: dict[str, Any], exit_code: int) -> None:
    mode = "DRY RUN" if report["dry_run"] else "EXECUTE"
    print(f"Targeted regression plan [{mode}]")
    print(f"Repository: {report['repository_root']}")
    print(f"Registry: {report['registry']}")
    print(f"Changed file records: {len(report['changed_files'])}")

    selected = report["selected_protections"]
    print(f"Selected protections ({len(selected)}):")
    for item in selected:
        print(
            f"- {item['protection_id']} [{item['required_validation_level']}] "
            f"({item['verification_status']})"
        )
        print(f"  reasons: {', '.join(item['reasons']) or '(none)'}")
        print(f"  tests: {', '.join(item['test_paths']) or '(none)'}")

    coverage = report.get("coverage", {})
    print(
        f"Coverage: {coverage.get('status', 'unknown')} "
        f"(complete={coverage.get('complete', False)}, "
        f"selection_succeeded={coverage.get('selection_succeeded', False)}, "
        f"test_execution_completed={coverage.get('test_execution_completed', False)})"
    )
    for reason in coverage.get("reasons", []):
        print(f"  coverage reason: {reason}")
    print("Provisional protections: " + (", ".join(report.get("provisional_protections", [])) or "none"))
    print(
        "Incomplete coverage protections: "
        + (", ".join(report.get("incomplete_coverage_protections", [])) or "none")
    )
    print(
        "Not accepted protections: "
        + (", ".join(report.get("not_accepted_protections", [])) or "none")
    )
    unavailable = report.get("unavailable_validations", [])
    print(f"Unavailable validation requirements ({len(unavailable)}):")
    if unavailable:
        for item in unavailable:
            print(
                f"- {item['protection_id']} {item['kind']} {item['path']} "
                f"({item['reason']})"
            )
    else:
        print("- none")

    tests = report["tests"]
    print(f"Unique tests ({len(tests)}):")
    for test in tests:
        print(
            f"- {test['path']} [{test['status']}] levels={','.join(test['validation_levels'])} "
            f"protections={','.join(test['protection_ids'])}"
        )

    deferred = report["deferred_validations"]
    print(f"Deferred validation requirements ({len(deferred)}):")
    if deferred:
        for item in deferred:
            print(
                f"- {item['protection_id']} requires {item['required_validation_level']}: "
                f"{item['reason']}"
            )
    else:
        print("- none")

    unmapped_prod = report["unmapped_production_changes"]
    print(f"Unmapped production changes ({len(unmapped_prod)}):")
    if unmapped_prod:
        for item in unmapped_prod:
            print(f"- {item['path']} ({item['status']}) [{item['change_source']}]")
    else:
        print("- none")

    if report["unmapped_changes"]:
        others = [
            item
            for item in report["unmapped_changes"]
            if item not in unmapped_prod
        ]
        if others:
            print("Other unmapped changes:")
            for item in others:
                print(f"- {item['path']} ({item['status']}) category={item['category']}")

    if report["missing_tests"]:
        print(f"Missing tests ({len(report['missing_tests'])}):")
        for item in report["missing_tests"]:
            print(f"- {item['protection_id']}: {item['path']} ({item['reason']})")
    if report["missing_sources"]:
        print(f"Missing required sources ({len(report['missing_sources'])}):")
        for item in report["missing_sources"]:
            print(f"- {item['protection_id']}: {item['path']} ({item['reason']})")
    if report.get("accounted_source_changes"):
        print(
            f"Accounted deleted/renamed sources ({len(report['accounted_source_changes'])}):"
        )
        for item in report["accounted_source_changes"]:
            destination = (
                f" -> {item['renamed_to']}" if item.get("renamed_to") else ""
            )
            print(
                f"- {item['protection_id']}: {item['path']}{destination} "
                f"({item['reason']}, {item['change_status']}, {item['change_source']})"
            )
    if report["missing_fixtures"]:
        print(f"Missing fixtures ({len(report['missing_fixtures'])}):")
        for item in report["missing_fixtures"]:
            print(f"- {item['protection_id']}: {item['path']} ({item['reason']})")

    if report.get("registry_warnings"):
        print(f"Registry warnings ({len(report['registry_warnings'])}):")
        for warning in report["registry_warnings"]:
            print(f"- {warning['code']}: {warning['message']}")
    if report["registry_errors"]:
        print(f"Registry/selection errors ({len(report['registry_errors'])}):")
        for error in report["registry_errors"]:
            print(f"- {error['code']}: {error['message']}")
    if report["selection_errors"]:
        print(f"Selection errors ({len(report['selection_errors'])}):")
        for error in report["selection_errors"]:
            print(f"- {error['code']}: {error['message']}")

    exec_info = report["execution"]
    if exec_info.get("skipped_reason"):
        print(f"Execution skipped: {exec_info['skipped_reason']}")
    print(f"Exit code: {exit_code}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    default_registry = Path(__file__).resolve().parents[1] / "registry" / "regression_registry.json"
    default_root = Path(__file__).resolve().parents[2]
    parser.add_argument("--registry", type=Path, default=default_registry)
    parser.add_argument("--root", type=Path, default=default_root)
    parser.add_argument(
        "--changed-file",
        action="append",
        default=[],
        help="Explicit changed file path (repeatable).",
    )
    parser.add_argument("--base", help="Git base ref for changed-file detection.")
    parser.add_argument("--staged", action="store_true", help="Include staged Git changes.")
    parser.add_argument("--unstaged", action="store_true", help="Include unstaged Git changes.")
    parser.add_argument(
        "--untracked",
        action="store_true",
        help="Include untracked Git files (also enabled by default with --base).",
    )
    parser.add_argument(
        "--no-untracked",
        action="store_true",
        help="Do not include untracked files when --base is used.",
    )
    parser.add_argument(
        "--protection",
        action="append",
        default=[],
        help="Explicit protection_id to select (repeatable).",
    )
    parser.add_argument(
        "--defect",
        action="append",
        default=[],
        help="Defect ID to select matching protections (repeatable).",
    )
    parser.add_argument(
        "--area",
        action="append",
        default=[],
        help="Architecture area / path prefix to select protections (repeatable).",
    )
    parser.add_argument("--dry-run", action="store_true", help="Plan without executing tests.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")
    parser.add_argument(
        "--timeout",
        type=float,
        default=300.0,
        help="Per-test timeout in seconds (default: 300).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    exit_code, report = build_report(args)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print_human(report, exit_code)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
