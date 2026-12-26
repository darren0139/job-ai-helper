#!/usr/bin/env python3
"""Validate the B2.55.0 regression registry using only the standard library."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REQUIRED_ENTRY_FIELDS = (
    "protection_id",
    "defect_ids",
    "description",
    "source_paths",
    "test_paths",
    "depends_on",
    "required_validation_level",
    "verification_status",
    "known_limitations",
)
LIST_FIELDS = (
    "defect_ids",
    "source_paths",
    "test_paths",
    "depends_on",
    "known_limitations",
)
VALID_VALIDATION_LEVELS = {f"L{i}" for i in range(6)}
VALID_STATUSES = {
    "verified",
    "partially_verified",
    "under_investigation",
    "unverified",
}

EXIT_OK = 0
EXIT_INVALID = 1
EXIT_USAGE_OR_IO = 2
EXIT_INVALID_JSON = 3


def _error(code: str, message: str, protection_id: str | None = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if protection_id is not None:
        error["protection_id"] = protection_id
    return error


def load_registry(path: Path) -> tuple[Any | None, dict[str, Any] | None]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return None, _error("registry_unreadable", f"Cannot read registry {path}: {exc}")
    try:
        return json.loads(text), None
    except json.JSONDecodeError as exc:
        return None, _error(
            "invalid_json",
            f"Registry is not valid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})",
        )


def validate_registry(data: Any, root: Path) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    if not isinstance(data, dict):
        return [_error("invalid_root", "Registry root must be a JSON object.")]
    for field in ("schema_version", "entries"):
        if field not in data:
            errors.append(_error("missing_field", f"Missing top-level field '{field}'."))
    entries = data.get("entries")
    if not isinstance(entries, list):
        errors.append(_error("invalid_field", "Top-level 'entries' must be a list."))
        return errors

    entries_by_id: dict[str, dict[str, Any]] = {}
    duplicate_ids: set[str] = set()
    second_occurrence: set[str] = set()
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append(_error("invalid_entry", f"Entry at index {index} must be an object."))
            continue
        raw_id = entry.get("protection_id")
        pid = raw_id if isinstance(raw_id, str) and raw_id else None
        label = pid or f"index {index}"
        for field in REQUIRED_ENTRY_FIELDS:
            if field not in entry:
                errors.append(
                    _error(
                        "missing_field",
                        f"Entry {label} is missing required field '{field}'.",
                        pid,
                    )
                )
        if not isinstance(raw_id, str) or not raw_id.strip():
            errors.append(
                _error(
                    "invalid_protection_id",
                    f"Entry at index {index} must have a non-empty string 'protection_id'.",
                )
            )
        elif raw_id in entries_by_id:
            if raw_id not in second_occurrence:
                duplicate_ids.add(raw_id)
                second_occurrence.add(raw_id)
                errors.append(
                    _error(
                        "duplicate_protection_id",
                        f"Duplicate protection_id '{raw_id}'.",
                        raw_id,
                    )
                )
        else:
            entries_by_id[raw_id] = entry

        if "description" in entry and (
            not isinstance(entry["description"], str) or not entry["description"].strip()
        ):
            errors.append(
                _error(
                    "invalid_field",
                    f"Entry {label} field 'description' must be a non-empty string.",
                    pid,
                )
            )
        for field in LIST_FIELDS:
            if field in entry and not isinstance(entry[field], list):
                errors.append(
                    _error(
                        "invalid_field",
                        f"Entry {label} field '{field}' must be a list.",
                        pid,
                    )
                )

        level = entry.get("required_validation_level")
        if "required_validation_level" in entry and level not in VALID_VALIDATION_LEVELS:
            errors.append(
                _error(
                    "invalid_validation_level",
                    f"Entry {label} has invalid required_validation_level {level!r}; "
                    f"expected one of {sorted(VALID_VALIDATION_LEVELS)}.",
                    pid,
                )
            )
        status = entry.get("verification_status")
        if "verification_status" in entry and status not in VALID_STATUSES:
            errors.append(
                _error(
                    "invalid_verification_status",
                    f"Entry {label} has invalid verification_status {status!r}; "
                    f"expected one of {sorted(VALID_STATUSES)}.",
                    pid,
                )
            )

    # Path and dependency checks run on the unique first occurrence of each id.
    for pid, entry in entries_by_id.items():
        checks = (
            ("source_paths", "missing_source_file", "source"),
            ("test_paths", "missing_test_file", "test"),
        )
        for field, code, kind in checks:
            paths = entry.get(field)
            if not isinstance(paths, list):
                continue
            for value in paths:
                if not isinstance(value, str) or not value.strip():
                    errors.append(
                        _error(
                            "invalid_field",
                            f"Entry {pid} field '{field}' must contain non-empty path strings.",
                            pid,
                        )
                    )
                    continue
                candidate = root / value
                if not candidate.exists() or not candidate.is_file():
                    errors.append(
                        _error(
                            code,
                            f"Entry {pid} references missing {kind} file '{value}'.",
                            pid,
                        )
                    )

        deps = entry.get("depends_on")
        if not isinstance(deps, list):
            continue
        for dep in deps:
            if not isinstance(dep, str) or dep not in entries_by_id:
                errors.append(
                    _error(
                        "unknown_dependency",
                        f"Entry {pid} depends on unknown protection_id {dep!r}.",
                        pid,
                    )
                )

    # Dependency cycle detection over known ids.
    graph: dict[str, list[str]] = {}
    for pid, entry in entries_by_id.items():
        deps = entry.get("depends_on")
        graph[pid] = (
            [d for d in deps if isinstance(d, str) and d in entries_by_id]
            if isinstance(deps, list)
            else []
        )

    state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done
    reported_cycles: set[tuple[str, ...]] = set()

    def visit(node: str, stack: list[str]) -> None:
        state[node] = 1
        stack.append(node)
        for neighbor in graph.get(node, []):
            if state.get(neighbor, 0) == 1:
                cycle = stack[stack.index(neighbor):] + [neighbor]
                # Normalize rotation to avoid duplicate reports of the same cycle.
                core = cycle[:-1]
                canonical = min(
                    tuple(core[i:] + core[:i]) for i in range(len(core))
                )
                if canonical not in reported_cycles:
                    reported_cycles.add(canonical)
                    errors.append(
                        _error(
                            "dependency_cycle",
                            "Dependency cycle detected: " + " -> ".join(cycle),
                            neighbor,
                        )
                    )
            elif state.get(neighbor, 0) == 0:
                visit(neighbor, stack)
        stack.pop()
        state[node] = 2

    for pid in entries_by_id:
        if state.get(pid, 0) == 0:
            visit(pid, [])

    return errors


def build_report(registry: Path, root: Path) -> tuple[int, dict[str, Any]]:
    data, load_error = load_registry(registry)
    if load_error is not None:
        errors = [load_error]
        exit_code = EXIT_INVALID_JSON if load_error["code"] == "invalid_json" else EXIT_USAGE_OR_IO
        return exit_code, {
            "valid": False,
            "registry": str(registry),
            "root": str(root),
            "errors": errors,
            "summary": {"entry_count": 0, "error_count": len(errors)},
        }
    errors = validate_registry(data, root)
    entry_count = len(data.get("entries", [])) if isinstance(data, dict) and isinstance(data.get("entries"), list) else 0
    exit_code = EXIT_OK if not errors else EXIT_INVALID
    return exit_code, {
        "valid": not errors,
        "registry": str(registry),
        "root": str(root),
        "errors": errors,
        "summary": {"entry_count": entry_count, "error_count": len(errors)},
    }


def print_human(report: dict[str, Any], exit_code: int) -> None:
    if report["valid"]:
        print(
            f"OK: {report['registry']} is valid "
            f"({report['summary']['entry_count']} entries)."
        )
        return
    print(f"INVALID: {report['registry']} ({len(report['errors'])} error(s))")
    for error in report["errors"]:
        pid = f" [{error['protection_id']}]" if "protection_id" in error else ""
        print(f"- {error['code']}{pid}: {error['message']}")
    print(f"Exit code: {exit_code}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    default_registry = Path(__file__).resolve().with_name("regression_registry.json")
    default_root = Path(__file__).resolve().parents[2]
    parser.add_argument(
        "--registry",
        type=Path,
        default=default_registry,
        help="Path to regression_registry.json.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=default_root,
        help="Repository root used to resolve referenced source and test paths.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    exit_code, report = build_report(args.registry, args.root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print_human(report, exit_code)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
