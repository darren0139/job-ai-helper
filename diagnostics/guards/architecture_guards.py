#!/usr/bin/env python3
"""B2.55.0 executable architecture guards.

The guards reuse authoritative production contracts and the existing regression
registry/runner rather than duplicating production algorithms or matching source
text. Each guard returns a structured result suitable for human or JSON output.
Optional-runtime guards report `skipped` with an explicit reason instead of
pretending that an unavailable dependency was verified.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib
import io
import json
import sys
from pathlib import Path
from typing import Any, Callable
from unittest.mock import patch

DIAGNOSTICS_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = DIAGNOSTICS_DIR.parent
REGISTRY_DIR = DIAGNOSTICS_DIR / "registry"
RUNNER_DIR = DIAGNOSTICS_DIR / "runners"
for _path in (REPO_ROOT, REGISTRY_DIR, RUNNER_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import run_targeted_regression as targeted_runner  # noqa: E402
import validate_registry as registry_validator  # noqa: E402

SCHEMA_VERSION = "b2550-architecture-guards-v1"
EXPECTED_REGISTRY_SCHEMA = "b2550-regression-registry-v1"
EXIT_OK = 0
EXIT_GUARD_FAILURE = 1

STATUS_PASSED = "passed"
STATUS_FAILED = "failed"
STATUS_SKIPPED = "skipped"


def _result(
    name: str,
    *,
    status: str,
    message: str,
    details: dict[str, Any] | None = None,
    issues: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "status": status,
        "message": message,
        "issues": list(issues or []),
        "details": details or {},
    }


def _pass(name: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return _result(name, status=STATUS_PASSED, message=message, details=details)


def _fail(
    name: str, message: str, issues: list[str], details: dict[str, Any] | None = None
) -> dict[str, Any]:
    return _result(name, status=STATUS_FAILED, message=message, details=details, issues=issues)


def _is_nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _load_registry_data(
    registry_path: Path,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    data, load_error = registry_validator.load_registry(registry_path)
    if load_error is not None:
        return None, [load_error]
    if not isinstance(data, dict):
        return None, [
            {
                "code": "invalid_root",
                "message": "Registry root must be a JSON object.",
            }
        ]
    return data, []


def _provisional_claim_issues(pid: Any, entry: dict[str, Any]) -> list[str]:
    issues: list[str] = []
    if entry.get("verification_status") == "verified":
        issues.append(
            f"Provisional entry {pid} must not claim verification_status='verified'."
        )
    limitations = entry.get("known_limitations")
    if not isinstance(limitations, list) or not any(
        _is_nonempty_str(item) for item in limitations
    ):
        issues.append(f"Provisional entry {pid} must record non-empty known_limitations.")
    if "acceptance_status" in entry and entry.get("acceptance_status") not in {
        "not_accepted",
        "pending",
    }:
        issues.append(
            f"Provisional entry {pid} has acceptance_status="
            f"{entry.get('acceptance_status')!r}; expected 'not_accepted' or 'pending'."
        )
    if "coverage_status" in entry and entry.get("coverage_status") not in {
        "incomplete",
        "partial",
    }:
        issues.append(
            f"Provisional entry {pid} has coverage_status="
            f"{entry.get('coverage_status')!r}; expected 'incomplete' or 'partial'."
        )
    return issues


# ---------------------------------------------------------------------------
# Guard 1: registry integrity and provisional-status honesty
# ---------------------------------------------------------------------------


def guard_registry_integrity(root: Path, registry_path: Path) -> dict[str, Any]:
    name = "registry_integrity"
    data, load_issues = _load_registry_data(registry_path)
    if load_issues:
        return _fail(name, "Registry could not be loaded.", [i["message"] for i in load_issues])

    assert data is not None
    issues: list[str] = []
    if data.get("schema_version") != EXPECTED_REGISTRY_SCHEMA:
        issues.append(
            f"Registry schema_version is {data.get('schema_version')!r}; "
            f"expected {EXPECTED_REGISTRY_SCHEMA!r}."
        )
    for error in registry_validator.validate_registry(data, root):
        issues.append(f"{error.get('code')}: {error.get('message')}")

    entries = data.get("entries")
    if not isinstance(entries, list) or not entries:
        issues.append("Registry must contain at least one protection entry.")
        entries = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        pid = entry.get("protection_id", f"index {index}")
        for field in ("source_paths", "test_paths"):
            values = entry.get(field)
            if not isinstance(values, list) or not values:
                issues.append(f"Entry {pid} must register at least one {field} path.")
                continue
            for value in values:
                if not _is_nonempty_str(value):
                    issues.append(f"Entry {pid} has an empty path in {field}.")
                    continue
                candidate = Path(value)
                if candidate.is_absolute() or ".." in candidate.parts:
                    issues.append(
                        f"Entry {pid} path {value!r} must be repository-relative "
                        "without parent traversal."
                    )
        if len(entry.get("test_paths") or []) != len(
            {targeted_runner.normalize_rel_path(p) for p in entry.get("test_paths") or []}
        ):
            issues.append(f"Entry {pid} registers duplicate test paths.")
        if entry.get("provisional") is True:
            issues.extend(_provisional_claim_issues(pid, entry))

    details = {
        "entry_count": len(entries),
        "provisional_ids": [
            entry.get("protection_id")
            for entry in entries
            if isinstance(entry, dict) and entry.get("provisional") is True
        ],
    }
    if issues:
        return _fail(name, "Registry integrity guard failed.", issues, details)
    return _pass(name, "Registry is valid and provisional claims are honest.", details)


# ---------------------------------------------------------------------------
# Guard 2: policy identity / extraction-scope registration
# ---------------------------------------------------------------------------


def _parse_edges(value: Any, label: str, issues: list[str]) -> set[tuple[str, str]]:
    if not isinstance(value, (set, frozenset, list, tuple)):
        issues.append(f"{label} must be a set/list of exact (from, to) pairs.")
        return set()
    pairs: set[tuple[str, str]] = set()
    if not value:
        issues.append(f"{label} must not be empty.")
        return pairs
    for item in value:
        if (
            not isinstance(item, (tuple, list))
            or len(item) != 2
            or not _is_nonempty_str(item[0])
            or not _is_nonempty_str(item[1])
            or item[0] == item[1]
        ):
            issues.append(f"{label} contains an invalid exact edge {item!r}.")
            continue
        pairs.add((item[0], item[1]))
    return pairs


def guard_policy_identity_registration(
    policy_registry: Any | None = None,
) -> dict[str, Any]:
    name = "policy_identity_registration"
    issues: list[str] = []
    try:
        registry = policy_registry or importlib.import_module(
            "tailoring.phase9f_scoring_policy_registry_v312b2190"
        )
    except Exception as exc:  # pragma: no cover - defensive import boundary
        return _fail(name, "Policy registry could not be imported.", [f"{type(exc).__name__}: {exc}"])

    legacy = getattr(registry, "LEGACY", None)
    if not isinstance(legacy, (set, frozenset, list, tuple)) or not legacy or not all(
        _is_nonempty_str(item) for item in legacy
    ):
        issues.append("LEGACY must be a non-empty collection of exact scorer identities.")
        legacy = frozenset()

    default_scorer = getattr(registry, "DEFAULT_NATIVE_SCORER", None)
    if not _is_nonempty_str(default_scorer):
        issues.append("DEFAULT_NATIVE_SCORER must be a non-empty scorer identity.")

    policy_only_edges = _parse_edges(
        getattr(registry, "POLICY_ONLY_EDGES", None), "POLICY_ONLY_EDGES", issues
    )
    jd_scope_edges = _parse_edges(
        getattr(registry, "JD_SCOPE_EDGES", None), "JD_SCOPE_EDGES", issues
    )
    extraction_edges = _parse_edges(
        getattr(registry, "JD_EXTRACTION_SCOPE_EDGES", None),
        "JD_EXTRACTION_SCOPE_EDGES",
        issues,
    )

    overlapping = extraction_edges & (policy_only_edges | jd_scope_edges)
    if overlapping:
        issues.append(
            "JD_EXTRACTION_SCOPE_EDGES must stay separate from scoring-only/JD-scope "
            f"edges; overlap found: {sorted(overlapping)!r}."
        )
    scoring_nodes = set(legacy)
    for left, right in policy_only_edges | jd_scope_edges:
        scoring_nodes.add(left)
        scoring_nodes.add(right)
    if default_scorer:
        scoring_nodes.add(default_scorer)
    shared_nodes = sorted(
        {node for edge in extraction_edges for node in edge} & scoring_nodes
    )
    if shared_nodes:
        issues.append(
            "JD extraction identities must not be reused as scoring-policy nodes: "
            f"{shared_nodes!r}."
        )

    policy_path = getattr(registry, "policy_path", None)
    changes_jd_scope = getattr(registry, "changes_jd_scope", None)
    changes_extraction_scope = getattr(
        registry, "changes_jd_extraction_scope", None
    )
    if not all(callable(fn) for fn in (policy_path, changes_jd_scope, changes_extraction_scope)):
        issues.append(
            "Policy registry must expose policy_path, changes_jd_scope and "
            "changes_jd_extraction_scope."
        )
    else:
        if default_scorer:
            for old_scorer in sorted(legacy):
                path = policy_path(old_scorer, default_scorer)
                if not isinstance(path, (tuple, list)) or not path:
                    issues.append(
                        f"No registered policy path from legacy scorer {old_scorer!r} "
                        f"to DEFAULT_NATIVE_SCORER."
                    )
                    continue
                if path[0] != old_scorer or path[-1] != default_scorer:
                    issues.append(
                        f"Policy path from {old_scorer!r} does not bind endpoints: {path!r}."
                    )
                if len(path) != len(set(path)):
                    issues.append(f"Policy path from {old_scorer!r} contains a cycle: {path!r}.")
        if policy_path(default_scorer, default_scorer) is not None:
            issues.append("policy_path must reject an identical from/to scorer as no transition.")
        for left, right in sorted(extraction_edges):
            if changes_extraction_scope(left, right) is not True:
                issues.append(
                    f"Registered extraction migration {(left, right)!r} is not recognized."
                )
            if changes_extraction_scope(right, left) is not False:
                issues.append(
                    f"Reversed extraction migration {(right, left)!r} must not be recognized."
                )
            if changes_extraction_scope(left, "unregistered-extraction-v0") is not False:
                issues.append("Unregistered extraction migration must not be recognized.")
        for left, right in sorted(jd_scope_edges):
            if changes_jd_scope((left, right)) is not True:
                issues.append(f"Registered JD scope edge {(left, right)!r} is not recognized.")
        for left, right in sorted(policy_only_edges):
            if changes_jd_scope((left, right)) is not False:
                issues.append(
                    f"Scoring-only edge {(left, right)!r} must not be treated as JD scope change."
                )

    details = {
        "legacy_count": len(legacy),
        "policy_only_edge_count": len(policy_only_edges),
        "jd_scope_edge_count": len(jd_scope_edges),
        "jd_extraction_scope_edge_count": len(extraction_edges),
        "default_native_scorer": default_scorer,
    }
    if issues:
        return _fail(name, "Policy identity registration guard failed.", issues, details)
    return _pass(
        name,
        "Active scorer, scoring edges and extraction-scope migration are explicitly registered.",
        details,
    )


# ---------------------------------------------------------------------------
# Guard 3: policy transition migration behavior (synthetic unchanged raw JD)
# ---------------------------------------------------------------------------


def _transition_row(rid: str, text: str, importance: str = "core") -> dict[str, Any]:
    return {
        "requirement_id": rid,
        "text": text,
        "importance": importance,
        "atomic_group_id": "grp_" + rid,
        "group_weight_fraction": 1.0,
    }


def _transition_snapshot(
    transition: Any, rows: list[dict[str, Any]], raw: str
) -> dict[str, Any]:
    rows = copy.deepcopy(rows)
    compact = [
        {
            "requirement_id": str(row.get("requirement_id") or ""),
            "text": " ".join(str(row.get("text") or "").split()),
            "importance": str(row.get("importance") or ""),
            "atomic_group_id": str(row.get("atomic_group_id") or ""),
            "group_weight_fraction": row.get("group_weight_fraction"),
        }
        for row in rows
    ]
    fingerprint = transition._fingerprint(compact)
    return {
        "library_jd_id": 1,
        "canonical_jd_id": "synthetic-jd",
        "source_version_id": "synthetic-jd-v1",
        "raw_jd_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        "source_application_link": {
            "application_id": 1,
            "source_version_id": "synthetic-jd-v1",
        },
        "raw_text": raw,
        "jd_profile": {"company": "Synthetic"},
        "canonical_requirements": rows,
        "canonical_requirement_ids": sorted(row["requirement_id"] for row in rows),
        "canonical_requirement_fingerprint": fingerprint,
    }


def _transition_decision(transition: Any, old: dict[str, Any]) -> dict[str, Any]:
    return {
        "scope_activation_status": "active",
        "current_scope_status": "stale",
        "current_jd_snapshot": copy.deepcopy(old),
        "semantic_identity": {
            "current_jd": {
                key: copy.deepcopy(old[key])
                for key in (*transition.JD_FIELDS, *transition.SCOPE_FIELDS)
            }
        },
        "comparison": {
            "stable_analysis_snapshot": {
                "scoring_version": "stable-evidence-v1.16-phase6d20",
                "canonical_requirements": copy.deepcopy(
                    old["canonical_requirements"]
                ),
            }
        },
    }


def guard_policy_transition_migration(
    transition_module: Any | None = None,
    policy_registry: Any | None = None,
    jd_inference: Any | None = None,
    ranking_module: Any | None = None,
) -> dict[str, Any]:
    name = "policy_transition_migration"
    issues: list[str] = []
    try:
        transition = transition_module or importlib.import_module(
            "tailoring.phase9f_policy_transition_v312b215c"
        )
        policy = policy_registry or importlib.import_module(
            "tailoring.phase9f_scoring_policy_registry_v312b2190"
        )
        inference = jd_inference or importlib.import_module(
            "analysis_stability.jd_section_inference"
        )
        ranking = ranking_module or importlib.import_module(
            "tailoring.phase9f_starting_source_ranking"
        )
    except Exception as exc:  # pragma: no cover - defensive import boundary
        return _fail(
            name,
            "Policy transition or extraction registry could not be imported.",
            [f"{type(exc).__name__}: {exc}"],
        )

    previous_version = getattr(policy, "B254F_JD_STRUCTURE_PREVIOUS", None)
    current_version = getattr(policy, "B254F_JD_STRUCTURE_CURRENT", None)
    actual_version = getattr(inference, "JD_STRUCTURE_INFERENCE_VERSION", None)
    if not _is_nonempty_str(previous_version) or not _is_nonempty_str(current_version):
        issues.append("B2.54f extraction migration endpoints are not registered.")
    if actual_version != current_version:
        issues.append(
            "Registered current extraction identity "
            f"{current_version!r} does not match JD_STRUCTURE_INFERENCE_VERSION "
            f"{actual_version!r}."
        )
    if previous_version == current_version:
        issues.append("Registered extraction migration endpoints must differ.")
    if issues:
        return _fail(
            name,
            "Extraction migration identity contract is inconsistent.",
            issues,
            {
                "registered_kind": "b254f_jd_extraction_scope_migration",
                "previous_version": previous_version,
                "current_version": current_version,
                "actual_jd_structure_inference_version": actual_version,
            },
        )

    raw = "Requirements\nBuild software\nAdditional information\nExample company"
    try:
        old_rows = [
            _transition_row(f"old-{index}", f"Historical requirement {index}")
            for index in range(10)
        ]
        new_rows = [
            _transition_row(f"new-{index}", f"Current requirement {index}")
            for index in range(32)
        ]
        old = _transition_snapshot(transition, old_rows, raw)
        new = _transition_snapshot(transition, new_rows, raw)
        decision = _transition_decision(transition, old)
        decision["comparison"]["stable_analysis_snapshot"].update(
            scoring_version="stable-evidence-v1.16-phase6d20",
            jd_structure_inference_version=previous_version,
        )
        new["canonical_requirement_fingerprint"] = (
            ranking.canonical_requirement_scope_fingerprint(new_rows)
        )
        # The historical canonical scope is the immutable decision snapshot;
        # only the current JD parser may be invoked for this migration.
        with patch(
            "analysis_stability.stable_evidence_scoring.canonicalise_requirements",
            side_effect=lambda *_args, **_kwargs: {"requirements": new_rows},
        ):
            migrated = transition.classify_transition(
                decision=decision,
                current_jd=new,
                active_scorer=transition.CURRENT_SCORER,
            )
        expected_transition = {"from": previous_version, "to": current_version}
        if migrated.get("jd_extraction_transition") != expected_transition:
            issues.append(
                "Registered extraction migration did not report the exact "
                f"jd_extraction_transition: {migrated.get('jd_extraction_transition')!r}."
            )
        if (migrated.get("previous_count"), migrated.get("current_count")) != (10, 32):
            issues.append(
                "Registered extraction migration did not reproduce 10 -> 32 canonical "
                f"counts: {(migrated.get('previous_count'), migrated.get('current_count'))!r}."
            )
        if migrated.get("old_scope_fingerprint") == migrated.get("new_scope_fingerprint"):
            issues.append("Changed canonical scope did not produce distinct fingerprints.")
    except ValueError as exc:
        issues.append(
            "Registered extraction migration was rejected by the transition classifier: "
            f"{exc}"
        )
    except Exception as exc:  # pragma: no cover - defensive guard boundary
        issues.append(
            "Registered extraction migration probe raised unexpectedly: "
            f"{type(exc).__name__}: {exc}"
        )

    # Negative control: an unregistered extraction version pair with changed
    # canonical scope must still fail closed.
    try:
        old_rows = [_transition_row("old", "Historical requirement")]
        new_rows = [_transition_row("new", "Current requirement")]
        old = _transition_snapshot(transition, old_rows, raw)
        new = _transition_snapshot(transition, new_rows, raw)
        decision = _transition_decision(transition, old)
        decision["comparison"]["stable_analysis_snapshot"].update(
            scoring_version="stable-evidence-v1.16-phase6d20",
            jd_structure_inference_version="jd-structure-inference-synthetic-v0",
        )
        new["canonical_requirement_fingerprint"] = (
            ranking.canonical_requirement_scope_fingerprint(new_rows)
        )
        with patch(
            "analysis_stability.stable_evidence_scoring.canonicalise_requirements",
            side_effect=lambda *_args, **_kwargs: {"requirements": new_rows},
        ):
            transition.classify_transition(
                decision=decision,
                current_jd=new,
                active_scorer=transition.CURRENT_SCORER,
            )
        issues.append(
            "Unregistered extraction version pair with changed canonical scope was accepted."
        )
    except ValueError:
        pass
    except Exception as exc:  # pragma: no cover - defensive guard boundary
        issues.append(
            "Unregistered extraction probe raised an unexpected error type: "
            f"{type(exc).__name__}: {exc}"
        )

    # Positive control: a scoring-only transition with identical scope remains valid.
    try:
        policy_only_edges = sorted(
            (left, right)
            for left, right in (getattr(policy, "POLICY_ONLY_EDGES", ()) or ())
            if left not in getattr(policy, "LEGACY", ())
            and right not in getattr(policy, "LEGACY", ())
            and right != getattr(policy, "B215", None)
        )
        if not policy_only_edges:
            issues.append(
                "No scoring-only edge is available for the identical-scope positive control."
            )
        else:
            old_scorer, active_scorer = policy_only_edges[0]
            rows = [_transition_row("same", "Build software")]
            old = _transition_snapshot(transition, rows, raw)
            new = _transition_snapshot(transition, rows, raw)
            decision = _transition_decision(transition, old)
            decision["comparison"]["stable_analysis_snapshot"].update(
                scoring_version=old_scorer,
                jd_structure_inference_version=current_version,
            )
            unchanged = transition.classify_transition(
                decision=decision,
                current_jd=new,
                active_scorer=active_scorer,
            )
            if unchanged.get("old_scope_fingerprint") != unchanged.get("new_scope_fingerprint"):
                issues.append(
                    "Identical-scope scoring-only transition changed the scope fingerprint."
                )
            if "jd_extraction_transition" in unchanged:
                issues.append(
                    "Identical-scope scoring-only transition reported an extraction migration."
                )
    except ValueError as exc:
        issues.append(
            f"Identical-scope scoring-only transition was rejected: {exc}"
        )

    # Negative control: exact raw JD change is still rejected for the migration.
    try:
        old_rows = [_transition_row("old", "Historical requirement")]
        old = _transition_snapshot(transition, old_rows, raw)
        decision = _transition_decision(transition, old)
        decision["comparison"]["stable_analysis_snapshot"].update(
            scoring_version="stable-evidence-v1.16-phase6d20",
            jd_structure_inference_version=previous_version,
        )
        new = _transition_snapshot(transition, old_rows, raw)
        new["raw_text"] = raw + " Changed"
        try:
            transition.classify_transition(
                decision=decision,
                current_jd=new,
                active_scorer=transition.CURRENT_SCORER,
            )
            issues.append("Changed raw JD was accepted by the extraction migration classifier.")
        except ValueError as exc:
            if "Exact JD text changed" not in str(exc):
                issues.append(
                    "Changed raw JD was rejected, but not by the exact-JD guard: "
                    f"{exc}"
                )
    except Exception as exc:  # pragma: no cover - defensive guard boundary
        issues.append(
            "Changed raw JD probe raised unexpectedly: "
            f"{type(exc).__name__}: {exc}"
        )

    details = {
        "previous_extraction_version": previous_version,
        "current_extraction_version": current_version,
        "probe": "synthetic unchanged raw JD with 10 -> 32 canonical requirements",
    }
    if issues:
        return _fail(name, "Policy transition migration guard failed.", issues, details)
    return _pass(
        name,
        "Registered extraction migration is exact; unregistered and changed-JD transitions fail closed.",
        details,
    )


# ---------------------------------------------------------------------------
# Guard 4: cache policy identity compatibility
# ---------------------------------------------------------------------------


def _manifest_issues(label: str, manifest: Any, issues: list[str]) -> None:
    if not isinstance(manifest, dict) or not manifest:
        issues.append(f"{label} must be a non-empty mapping.")
        return
    for key, value in manifest.items():
        if not _is_nonempty_str(key) or not _is_nonempty_str(value):
            issues.append(f"{label} contains an empty/non-string policy identity: {key!r}.")
    if label == "cache_policy_identity":
        for key, value in manifest.items():
            if not isinstance(value, str) or len(value) != 64 or any(
                char not in "0123456789abcdef" for char in value
            ):
                issues.append(
                    f"cache_policy_identity[{key!r}] must be a 64-character lowercase SHA-256."
                )


def guard_cache_identity_compatibility(inspector: Any | None = None) -> dict[str, Any]:
    name = "cache_identity_compatibility"
    issues: list[str] = []
    notes: list[str] = []
    try:
        module = inspector or importlib.import_module(
            "tailoring.quality_cache_inspector_b2550f"
        )
    except Exception as exc:  # pragma: no cover - defensive import boundary
        return _fail(
            name,
            "Cache policy inspector could not be imported.",
            [f"{type(exc).__name__}: {exc}"],
        )

    required = (
        "generation_policy_identity",
        "cache_policy_identity",
        "policy_identity_fingerprint",
    )
    missing = [attr for attr in required if not callable(getattr(module, attr, None))]
    if missing:
        return _fail(
            name,
            "Cache policy identity contract is incomplete.",
            [f"Missing callable {attr}." for attr in missing],
        )

    try:
        generation = module.generation_policy_identity()
        cache = module.cache_policy_identity()
    except Exception as exc:
        return _fail(
            name,
            "Cache policy identity manifests could not be produced.",
            [f"{type(exc).__name__}: {exc}"],
        )
    _manifest_issues("generation_policy_identity", generation, issues)
    _manifest_issues("cache_policy_identity", cache, issues)

    identity_a = {
        "generation": copy.deepcopy(generation),
        "fit": {"contract_probe": "synthetic-fit-policy-v1"},
        "evidence_cache": copy.deepcopy(cache),
    }
    identity_b = copy.deepcopy(identity_a)
    if isinstance(identity_b.get("generation"), dict) and identity_b["generation"]:
        first_key = sorted(identity_b["generation"])[0]
        identity_b["generation"][first_key] = (
            str(identity_b["generation"][first_key]) + "-changed"
        )
    try:
        fp_a = module.policy_identity_fingerprint(identity_a)
        fp_a_repeat = module.policy_identity_fingerprint(copy.deepcopy(identity_a))
        fp_b = module.policy_identity_fingerprint(identity_b)
    except Exception as exc:
        return _fail(
            name,
            "Cache policy identity fingerprint failed.",
            [f"{type(exc).__name__}: {exc}"],
        )
    if not _is_nonempty_str(fp_a) or len(fp_a) != 64:
        issues.append("policy_identity_fingerprint must return a 64-character SHA-256.")
    if fp_a != fp_a_repeat:
        issues.append("policy_identity_fingerprint is not deterministic for identical identity input.")
    if fp_a == fp_b:
        issues.append("policy_identity_fingerprint does not change when a policy version changes.")

    current_identity = getattr(module, "current_policy_identity", None)
    if callable(current_identity):
        try:
            current = current_identity()
        except ModuleNotFoundError as exc:
            notes.append(
                "current_policy_identity() not exercised: missing optional runtime "
                f"dependency {exc.name!r}."
            )
        except Exception as exc:
            issues.append(
                f"current_policy_identity() failed: {type(exc).__name__}: {exc}"
            )
        else:
            if not isinstance(current, dict):
                issues.append("current_policy_identity() must return a mapping.")
            else:
                for key in ("generation", "fit", "evidence_cache"):
                    _manifest_issues(f"current_policy_identity.{key}", current.get(key), issues)
                if current.get("generation") != generation:
                    issues.append(
                        "current_policy_identity.generation differs from generation_policy_identity()."
                    )
                if current.get("evidence_cache") != cache:
                    issues.append(
                        "current_policy_identity.evidence_cache differs from cache_policy_identity()."
                    )
                try:
                    default_fp = module.policy_identity_fingerprint()
                    explicit_fp = module.policy_identity_fingerprint(current)
                    if default_fp != explicit_fp:
                        issues.append(
                            "policy_identity_fingerprint() default differs from explicit current identity."
                        )
                except Exception as exc:
                    issues.append(
                        f"policy_identity_fingerprint() default failed: {type(exc).__name__}: {exc}"
                    )

    details = {
        "generation_policy_count": len(generation) if isinstance(generation, dict) else 0,
        "cache_policy_count": len(cache) if isinstance(cache, dict) else 0,
        "identity_fingerprint_prefix": str(fp_a)[:12] if fp_a else "",
        "notes": notes,
    }
    if issues:
        return _fail(name, "Cache identity compatibility guard failed.", issues, details)
    return _pass(
        name,
        "Cache policy manifests are non-empty, fingerprinted deterministically and sensitive to changes.",
        details,
    )


# ---------------------------------------------------------------------------
# Guard 5: fitting input provenance / missing identity rejection
# ---------------------------------------------------------------------------


def guard_fitting_provenance(provenance: Any | None = None) -> dict[str, Any]:
    name = "fitting_provenance_protection"
    issues: list[str] = []
    try:
        module = provenance or importlib.import_module(
            "resume_builder.fitting_provenance"
        )
    except Exception as exc:  # pragma: no cover - defensive import boundary
        return _fail(
            name,
            "Fitting provenance module could not be imported.",
            [f"{type(exc).__name__}: {exc}"],
        )

    required = (
        "build_fitting_input_snapshot",
        "resolve_fitting_search_algorithm_version",
        "FITTING_INPUT_SNAPSHOT_VERSION",
        "PHASE6C_SEARCH_ALGORITHM_VERSION",
        "UNKNOWN_LEGACY_FITTING_SEARCH_ALGORITHM_VERSION",
    )
    missing = [attr for attr in required if not hasattr(module, attr)]
    if missing:
        return _fail(
            name,
            "Fitting provenance contract is incomplete.",
            [f"Missing {attr}." for attr in missing],
        )

    sha = "a" * 64
    base_kwargs = {
        "source_docx_sha256": sha,
        "source_docx_byte_size": 10,
        "source_artifact_identity": {
            "policy_version": "synthetic-source-policy-v1",
            "artifact_type": "docx",
        },
        "caller_projects": {
            "recommended_projects": [
                {
                    "title": "Synthetic Project",
                    "draft_bullets": ["Built synthetic fixture"],
                }
            ],
            "debug_only_payload": "must not enter canonical identity",
        },
        "caller_skills": {
            "skill_lines": [{"category": "Programming", "items": ["Python"]}]
        },
        "prepared_projects": {
            "recommended_projects": [
                {
                    "title": "Synthetic Project",
                    "draft_bullets": ["Built synthetic fixture"],
                }
            ]
        },
        "prepared_skills": {
            "skill_lines": [{"category": "Programming", "items": ["Python"]}]
        },
        "fitter_invocation": {"max_projects": 4, "min_total_skills": 8},
        "fitting_policy_version": "synthetic-fit-policy-v1",
        "quality_context_fingerprint": "q" * 64,
    }
    try:
        snapshot = module.build_fitting_input_snapshot(**base_kwargs)
        repeat = module.build_fitting_input_snapshot(**copy.deepcopy(base_kwargs))
        changed_context = module.build_fitting_input_snapshot(
            **{**copy.deepcopy(base_kwargs), "quality_context_fingerprint": "r" * 64}
        )
        changed_source = module.build_fitting_input_snapshot(
            **{**copy.deepcopy(base_kwargs), "source_docx_sha256": "b" * 64}
        )
    except Exception as exc:
        return _fail(
            name,
            "Valid synthetic fitting snapshot could not be built.",
            [f"{type(exc).__name__}: {exc}"],
        )

    if snapshot.get("snapshot_version") != module.FITTING_INPUT_SNAPSHOT_VERSION:
        issues.append("Snapshot does not bind FITTING_INPUT_SNAPSHOT_VERSION.")
    if snapshot.get("fitting_search_algorithm_version") != module.PHASE6C_SEARCH_ALGORITHM_VERSION:
        issues.append("Snapshot does not bind PHASE6C_SEARCH_ALGORITHM_VERSION.")
    source_artifact = snapshot.get("source_artifact") or {}
    if source_artifact.get("sha256") != sha or source_artifact.get("byte_size") != 10:
        issues.append("Snapshot does not bind exact source artifact SHA-256 and byte size.")
    if source_artifact.get("artifact_type") != "docx":
        issues.append("Snapshot source artifact type is not bound to docx.")
    fp = snapshot.get("fitting_input_fingerprint")
    if not _is_nonempty_str(fp) or len(fp) != 64:
        issues.append("Snapshot fitting_input_fingerprint must be a 64-character digest.")
    if fp != repeat.get("fitting_input_fingerprint"):
        issues.append("Fitting input fingerprint is not deterministic for identical input.")
    if fp == changed_context.get("fitting_input_fingerprint"):
        issues.append("Fitting input fingerprint does not change with quality context.")
    if fp == changed_source.get("fitting_input_fingerprint"):
        issues.append("Fitting input fingerprint does not change with source artifact identity.")
    if "debug_only_payload" in json.dumps(snapshot):
        issues.append("Snapshot leaked an unallowlisted caller/debug payload.")

    bad_cases = (
        ("missing source sha", {"source_docx_sha256": ""}),
        ("short source sha", {"source_docx_sha256": "abc"}),
        ("non-hex source sha", {"source_docx_sha256": "z" * 64}),
        ("negative byte size", {"source_docx_byte_size": -1}),
        (
            "mismatched supplied source sha",
            {"source_artifact_identity": {"sha256": "c" * 64}},
        ),
    )
    for label, overrides in bad_cases:
        try:
            module.build_fitting_input_snapshot(
                **{**copy.deepcopy(base_kwargs), **overrides}
            )
        except ValueError:
            continue
        except Exception as exc:
            issues.append(
                f"Invalid source identity case {label!r} raised unexpected "
                f"{type(exc).__name__}: {exc}."
            )
            continue
        issues.append(f"Invalid source identity case {label!r} was accepted.")

    unknown = module.UNKNOWN_LEGACY_FITTING_SEARCH_ALGORITHM_VERSION
    if module.resolve_fitting_search_algorithm_version({}) != unknown:
        issues.append("Missing fitting provenance was not normalized to the unknown legacy marker.")
    if unknown == module.PHASE6C_SEARCH_ALGORITHM_VERSION:
        issues.append("Unknown legacy fitting provenance equals the current search algorithm version.")
    explicit = {"fitting_search_algorithm_version": module.PHASE6C_SEARCH_ALGORITHM_VERSION}
    if module.resolve_fitting_search_algorithm_version(explicit) != module.PHASE6C_SEARCH_ALGORITHM_VERSION:
        issues.append("Explicit current fitting search algorithm provenance was not preserved.")
    legacy_opt = getattr(module, "PHASE6C_LEGACY_EXHAUSTIVE_FITTING_OPTIMIZATION_VERSION", None)
    legacy_alg = getattr(module, "PHASE6C_LEGACY_EXHAUSTIVE_SEARCH_ALGORITHM_VERSION", None)
    if legacy_opt and legacy_alg:
        resolved = module.resolve_fitting_search_algorithm_version(
            {"fitting_optimization_version": legacy_opt}
        )
        if resolved != legacy_alg:
            issues.append(
                "Known legacy exhaustive optimizer version was not mapped to its exact "
                "legacy search algorithm marker."
            )

    details = {
        "snapshot_version": module.FITTING_INPUT_SNAPSHOT_VERSION,
        "search_algorithm_version": module.PHASE6C_SEARCH_ALGORITHM_VERSION,
        "synthetic_fingerprint_prefix": str(fp)[:12] if fp else "",
    }
    if issues:
        return _fail(name, "Fitting provenance guard failed.", issues, details)
    return _pass(
        name,
        "Fitting snapshot binds source and policy provenance; missing/invalid identity and unknown legacy provenance are not treated as current.",
        details,
    )


# ---------------------------------------------------------------------------
# Guard 6: execution-path coverage in the targeted runner registry mapping
# ---------------------------------------------------------------------------


def guard_execution_path_coverage(
    root: Path, registry_path: Path, runner_module: Any | None = None
) -> dict[str, Any]:
    name = "execution_path_coverage"
    module = runner_module or targeted_runner
    data, load_issues = _load_registry_data(registry_path)
    if load_issues:
        return _fail(name, "Registry could not be loaded.", [i["message"] for i in load_issues])
    assert data is not None
    entries_by_id, entry_order, issues = targeted_runner.index_entries(data)
    if not entries_by_id:
        issues.append("No registry entries are available for execution-path coverage.")

    for pid in entry_order:
        entry = entries_by_id[pid]
        source_paths = [
            module.normalize_rel_path(path)
            for path in (entry.get("source_paths") or [])
            if _is_nonempty_str(path)
        ]
        test_paths = [
            module.normalize_rel_path(path)
            for path in (entry.get("test_paths") or [])
            if _is_nonempty_str(path)
        ]
        if not source_paths:
            issues.append(f"Entry {pid} has no registered source execution path.")
        if not test_paths:
            issues.append(f"Entry {pid} has no registered test execution path.")
        for kind, paths, prefix in (
            ("source", source_paths, "changed_source:"),
            ("test", test_paths, "changed_test:"),
        ):
            for path in paths:
                changes = [
                    {
                        "path": path,
                        "status": "M",
                        "change_source": "guard_synthetic_change",
                    }
                ]
                try:
                    selection = module.select_and_expand(
                        entries_by_id,
                        entry_order,
                        explicit_protections=[],
                        defects=[],
                        areas=[],
                        affected_changes=changes,
                    )
                except Exception as exc:
                    issues.append(
                        f"Runner selection failed for {pid} {kind} path {path!r}: "
                        f"{type(exc).__name__}: {exc}"
                    )
                    continue
                if pid not in selection.get("selected_ids", []):
                    issues.append(
                        f"Changed {kind} path {path!r} does not select protection {pid}."
                    )
                if prefix + path not in selection.get("reasons", {}).get(pid, []):
                    issues.append(
                        f"Changed {kind} path {path!r} lacks selection reason {prefix + path!r} for {pid}."
                    )
                if selection.get("selection_errors"):
                    issues.append(
                        f"Changed {kind} path {path!r} produced selection errors: "
                        f"{selection['selection_errors']!r}"
                    )
                if selection.get("unmapped"):
                    issues.append(
                        f"Registered {kind} path {path!r} was reported unmapped: "
                        f"{selection['unmapped']!r}"
                    )
                if not (root / path).is_file():
                    issues.append(f"Registered {kind} path {path!r} does not exist on disk.")

    details = {
        "entry_count": len(entry_order),
        "source_path_count": sum(
            len(entry.get("source_paths") or []) for entry in entries_by_id.values()
        ),
        "test_path_count": sum(
            len(entry.get("test_paths") or []) for entry in entries_by_id.values()
        ),
    }
    if issues:
        return _fail(name, "Execution-path coverage guard failed.", issues, details)
    return _pass(
        name,
        "Every registered source and test path selects its protection with an explicit reason and exists on disk.",
        details,
    )


# ---------------------------------------------------------------------------
# Guard 7: provisional application lifecycle / policy migration area accuracy
# ---------------------------------------------------------------------------


def guard_provisional_lifecycle_registration(
    root: Path, registry_path: Path
) -> dict[str, Any]:
    name = "provisional_lifecycle_registration"
    data, load_issues = _load_registry_data(registry_path)
    if load_issues:
        return _fail(name, "Registry could not be loaded.", [i["message"] for i in load_issues])
    assert data is not None
    entries_by_id, entry_order, issues = targeted_runner.index_entries(data)

    required_sources = {
        "tailoring/phase9f_scoring_policy_registry_v312b2190.py",
        "tailoring/phase9f_policy_transition_v312b215c.py",
        "database/phase9f_application_confirmation_manager.py",
        "database/source_synchronization_b251.py",
    }
    lifecycle_entries = [
        entries_by_id[pid]
        for pid in entry_order
        if "B2.54f" in (entries_by_id[pid].get("defect_ids") or [])
    ]
    if not lifecycle_entries:
        issues.append(
            "No provisional registry entry is registered for the B2.54f application "
            "lifecycle and policy migration protection area."
        )
        lifecycle_entries = []

    for entry in lifecycle_entries:
        pid = entry.get("protection_id")
        if entry.get("provisional") is not True:
            issues.append(f"Lifecycle protection {pid} must be marked provisional=true.")
        issues.extend(_provisional_claim_issues(pid, entry))
        if entry.get("verification_status") not in {"under_investigation", "unverified"}:
            issues.append(
                f"Provisional lifecycle protection {pid} has verification_status="
                f"{entry.get('verification_status')!r}; expected under_investigation/unverified."
            )
        if entry.get("coverage_status") != "incomplete":
            issues.append(
                f"Provisional lifecycle protection {pid} must mark coverage_status='incomplete'."
            )
        if entry.get("acceptance_status") != "not_accepted":
            issues.append(
                f"Provisional lifecycle protection {pid} must mark acceptance_status='not_accepted'."
            )
        limitations = [str(item) for item in (entry.get("known_limitations") or [])]
        if not limitations:
            issues.append(f"Provisional lifecycle protection {pid} has no known_limitations.")
        source_set = {
            targeted_runner.normalize_rel_path(path)
            for path in (entry.get("source_paths") or [])
        }
        missing_sources = sorted(required_sources - source_set)
        if missing_sources:
            issues.append(
                f"Lifecycle protection {pid} is missing authoritative source paths: {missing_sources!r}."
            )
        for path in source_set:
            if not (root / path).is_file():
                issues.append(f"Lifecycle protection {pid} source path {path!r} is missing.")

    details = {
        "lifecycle_protection_ids": [
            entry.get("protection_id") for entry in lifecycle_entries
        ],
        "provisional_count": sum(
            1
            for entry in entries_by_id.values()
            if entry.get("provisional") is True
        ),
    }
    if issues:
        return _fail(name, "Provisional lifecycle registration guard failed.", issues, details)
    return _pass(
        name,
        "Application lifecycle and policy migration area is registered as provisional with incomplete coverage and no acceptance claim.",
        details,
    )


# ---------------------------------------------------------------------------
# Guard 8: incomplete readback is not treated as verified (optional runtime)
# ---------------------------------------------------------------------------


def guard_readback_fail_closed(
    uniqueness_module: Any | None = None,
    inspector_module: Any | None = None,
    document_factory: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    name = "readback_fail_closed"
    if uniqueness_module is None or inspector_module is None:
        try:
            if uniqueness_module is None:
                uniqueness_module = importlib.import_module(
                    "tailoring.final_uniqueness_b249d"
                )
            if inspector_module is None:
                inspector_module = importlib.import_module(
                    "tailoring.resume_quality_inspector_b254e"
                )
        except ModuleNotFoundError as exc:
            if exc.name in {"docx", "docx.opc.exceptions"}:
                return _result(
                    name,
                    status=STATUS_SKIPPED,
                    message=(
                        "Skipped: optional python-docx dependency is unavailable in "
                        "this interpreter; run under the project environment to execute."
                    ),
                    details={"skipped_reason": f"optional_dependency_missing:{exc.name}"},
                )
            return _fail(
                name,
                "Readback guard could not import production modules.",
                [f"{type(exc).__name__}: {exc}"],
            )
        except Exception as exc:
            return _fail(
                name,
                "Readback guard could not import production modules.",
                [f"{type(exc).__name__}: {exc}"],
            )

    issues: list[str] = []
    nonexistent = DIAGNOSTICS_DIR / "guards" / "__missing_readback_fixture__.docx"
    if nonexistent.exists():
        issues.append("Synthetic missing readback fixture unexpectedly exists.")

    audit_fit = getattr(uniqueness_module, "audit_fit", None)
    receipt_policy_is_current = getattr(
        uniqueness_module, "receipt_policy_is_current", None
    )
    audit_bytes = getattr(uniqueness_module, "audit_bytes", None)
    inspect_final_resume = getattr(inspector_module, "inspect_final_resume", None)
    for attr_name, attr in (
        ("audit_fit", audit_fit),
        ("receipt_policy_is_current", receipt_policy_is_current),
        ("audit_bytes", audit_bytes),
        ("inspect_final_resume", inspect_final_resume),
    ):
        if not callable(attr):
            issues.append(f"Production readback contract is missing callable {attr_name}.")

    if callable(audit_fit):
        unavailable = audit_fit({"docx_path": str(nonexistent)})
        if not isinstance(unavailable, dict) or unavailable.get("status") != "unavailable":
            issues.append("audit_fit did not report a missing DOCX as unavailable.")
        if (unavailable or {}).get("confirmed"):
            issues.append("Unavailable readback reported confirmed duplicates.")

    if callable(receipt_policy_is_current):
        stale = receipt_policy_is_current(
            {"b249d_uniqueness": {"status": "checked"}},
            {"fit_result": {"docx_path": str(nonexistent)}},
        )
        if stale is not False:
            issues.append("receipt_policy_is_current accepted a readback for a missing DOCX.")

    if callable(inspect_final_resume):
        inspected = inspect_final_resume({"docx_path": str(nonexistent)})
        if not isinstance(inspected, dict):
            issues.append("inspect_final_resume did not return a report mapping.")
        else:
            if inspected.get("acceptance_eligible") is not False:
                issues.append("Missing final DOCX was treated as acceptance-eligible.")
            if inspected.get("status") != "blocked":
                issues.append(
                    f"Missing final DOCX status was {inspected.get('status')!r}, expected 'blocked'."
                )

    if callable(audit_bytes):
        if document_factory is None:
            try:
                from docx import Document
            except ModuleNotFoundError as exc:
                return _result(
                    name,
                    status=STATUS_SKIPPED,
                    message=(
                        "Skipped: optional python-docx dependency is unavailable in "
                        "this interpreter; run under the project environment to execute."
                    ),
                    details={"skipped_reason": f"optional_dependency_missing:{exc.name}"},
                )
            document_factory = Document
        document = document_factory()
        document.add_paragraph("Projects")
        document.add_paragraph("Synthetic Project")
        bullet = document.add_paragraph("Built synthetic fixture")
        bullet.style = document.styles["List Bullet"]
        document.add_paragraph("Skills")
        buffer = io.BytesIO()
        document.save(buffer)
        incomplete = audit_bytes(
            buffer.getvalue(),
            expected_projects=[{"draft_bullets": ["Built synthetic fixture", "Second bullet"]}],
        )
        if not isinstance(incomplete, dict):
            issues.append("audit_bytes did not return a readback mapping.")
        else:
            if incomplete.get("status") != "incomplete_project_readback":
                issues.append(
                    "Incomplete project readback status was "
                    f"{incomplete.get('status')!r}, expected 'incomplete_project_readback'."
                )
            if incomplete.get("status") == "checked" or incomplete.get("confirmed"):
                issues.append("Incomplete readback was reported as clean/verified.")

    details = {
        "missing_docx_status": "blocked_or_unavailable",
        "incomplete_readback_status": "incomplete_project_readback",
    }
    if issues:
        return _fail(name, "Readback fail-closed guard failed.", issues, details)
    return _pass(
        name,
        "Incomplete or missing exact document readback is not treated as verified/clean.",
        details,
    )


# ---------------------------------------------------------------------------
# Runner / CLI
# ---------------------------------------------------------------------------


# Independent minimum contract: registry edits cannot silently remove these mappings.
# Intentional migrations must update this contract and its regression tests together.
MANDATORY_SKILLS_CONTRACTS = {'REG-SKILLS-ADMISSION-004': {'source_paths': ['tailoring/adaptive_skill_selection_v2.py',
                                               'tailoring/skill_project_support.py',
                                               'tailoring/skills_section_tailor.py',
                                               'tailoring/b228h_evidence_pool.py',
                                               'resume_builder/adaptive_skill_restoration.py',
                                               'tailoring/technology_first_skill_admission.py',
                                               'tailoring/b35_joint_skill_admission.py',
                                               'tailoring/joint_gap_campaign_b228d5.py',
                                               'tailoring/b228h_candidate_search.py'],
                              'test_paths': ['tests/test_b228a_adaptive_skills_retention.py',
                                             'tests/test_b254d_skill_generation_categories.py',
                                             'tests/test_adaptive_skills_v2.py',
                                             'tests/test_b35c2_joint_skill_admission.py',
                                             'tests/test_b228h_complete_search.py',
                                             'tests/test_b228d6_live_joint.py',
                                             'tests/test_b254d_technology_first_policy.py'],
                              'depends_on': ['REG-SNAPSHOT-005', 'REG-SKILLS-CLASSIFICATION-009'],
                              'defect_ids': ['B2.28a', 'B2.49a', 'SKILLS-ADMISSION', 'B3.5c-2', 'B35-COMPOUND-COMPETENCY-COVERAGE'],
                              'required_validation_level': 'L3'},
 'REG-SKILLS-CLASSIFICATION-009': {'source_paths': ['tailoring/technology_display.py',
                                                    'tailoring/technology_first_skill_admission.py'],
                                   'test_paths': ['tests/test_b35_shared_technology_classification.py',
                                                  'tests/test_b254d_technology_first_policy.py'],
                                   'depends_on': [],
                                   'defect_ids': ['B3.5c-1'],
                                   'required_validation_level': 'L1'},
 'REG-SKILLS-UTILITY-010': {'source_paths': ['tailoring/b35_skill_utility.py',
                                             'tailoring/skill_selection_relevance.py',
                                             'tailoring/b228h_candidate_search.py',
                                             'tailoring/b35_joint_skill_admission.py',
                                             'tailoring/stable_tailoring_ranking.py',
                                             'tailoring/skill_project_support.py'],
                            'test_paths': ['tests/test_b35c3a_skill_utility.py',
                                           'tests/test_b228_skill_selection_relevance.py',
                                           'tests/test_b228h_complete_search.py',
                                           'tests/test_b228d6_live_joint.py'],
                            'depends_on': ['REG-SKILLS-ADMISSION-004',
                                           'REG-SKILLS-CLASSIFICATION-009'],
                            'defect_ids': ['B3.5c-3a', 'B3.5c-3b-1'],
                            'required_validation_level': 'L3'}}


MANDATORY_B35_CONTRACTS = {'REG-B35-SEARCH-011': {'source_paths': ['tailoring/b228h_candidate_search.py',
                                         'tailoring/joint_gap_campaign_b228d5.py',
                                         'tailoring/b35_skill_utility.py',
                                         'tailoring/b35_joint_skill_admission.py',
                                         'tailoring/stable_tailoring_ranking.py',
                                         'database/phase9f_tailoring_execution_manager.py'],
                        'test_paths': ['tests/test_b228h_complete_search.py',
                                       'tests/test_b35c3a_skill_utility.py',
                                       'tests/test_b35_search_identity.py'],
                        'defect_ids': ['B35-SEARCH-IDENTITY',
                                       'B35-SCREENING-BUDGET',
                                       'B35-EQUIVALENT-CONTEXTS'],
                        'required_validation_level': 'L3'},
 'REG-B35-REUSE-012': {'source_paths': ['tailoring/b35_capacity_settings.py',
                                        'tailoring/b35_evidence_profile_reuse.py',
                                        'tailoring/capability_taxonomy.py',
                                        'tailoring/unified_content_quality_b243.py',
                                        'tailoring/technology_display.py',
                                        'tailoring/technology_first_skill_admission.py',
                                        'taxonomy_discovery/source_authority.py',
                                        'taxonomy_discovery/technology_registry.py',
                                        'tailoring/evidence_cache_lifecycle.py'],
                       'test_paths': ['tests/test_b35_capacity_settings.py',
                                      'tests/test_b35_evidence_profile_diagnostics.py',
                                      'tests/test_b35_evidence_profile_reuse.py',
                                      'tests/test_b35_policy_path_reuse.py',
                                      'tests/test_b35_prepared_requirement_identity.py',
                                      'tests/test_b35_quality_context_reuse.py',
                                      'tests/test_b35_registry_preparation.py',
                                      'tests/test_b35_requirement_classification_reuse.py',
                                      'tests/test_b35_taxonomy_text_reuse.py'],
                       'defect_ids': ['B35-CACHE-BYPASS', 'B35-CACHE-IDENTITY'],
                       'required_validation_level': 'L2'},
 'REG-B35-HEALTH-013': {'source_paths': ['tailoring/b35_optimization_health.py',
                                         'tailoring/b35_health_dashboard.py',
                                         'tailoring/b35_screening_profile.py',
                                         'tailoring/evidence_cache_management_ui.py',
                                         'tailoring/evidence_cache_management.py',
                                         'tailoring/phase9f_navigation_state.py'],
                        'test_paths': ['tests/test_b35_health_dashboard.py',
                                       'tests/test_b35_optimization_health.py',
                                       'tests/test_b35_screening_profile.py',
                                       'tests/test_evidence_cache_management_b252e.py',
                                       'tests/test_b228h_complete_search.py'],
                        'defect_ids': ['B35-HISTORICAL-TELEMETRY',
                                       'B35-SPACE-MEASUREMENT',
                                       'B35-POSITIONAL-UI', 'B35-APP-SESSION-CAPACITY-CALLER'],
                        'required_validation_level': 'L3'},
 'REG-B35-PROMOTION-014': {'source_paths': ['tools/b35_screening_replay.py',
                                            'tools/disposable_streamlit.py',
                                            'Disposable_Streamlit.cmd',
                                            'Mount_Test_Database.ps1',
                                            'diagnostics/tools/promotion_preflight.py',
                                            'diagnostics/guards/architecture_guards.py',
                                            '.github/workflows/ci.yml'],
                           'test_paths': ['tests/test_b35_screening_replay.py',
                                          'diagnostics/tests/test_promotion_preflight.py',
                                          'diagnostics/tests/test_b35_disposable_isolation.py',
                                          'diagnostics/tests/test_architecture_guards.py'],
                           'defect_ids': ['B35-UNTRACKED-SOURCE', 'B35-DISPOSABLE-ISOLATION'],
                           'required_validation_level': 'L2'},
 'REG-B35-QUALITY-015': {'source_paths': ['tailoring/b35_joint_skill_admission.py',
                                          'tailoring/b228h_candidate_search.py',
                                          'tailoring/joint_gap_campaign_b228d5.py',
                                          'tailoring/b35_optimization_health.py'],
                         'test_paths': ['tests/test_b35c2_joint_skill_admission.py',
                                        'tests/test_b228d5_space_reinvestment.py',
                                        'tests/test_b35_optimization_health.py',
                                          'tests/test_b254d_technology_first_policy.py'],
                         'defect_ids': ['B35-OOP-ELIGIBILITY', 'B35-QUALITY-REINVESTMENT', 'B35-COMPOUND-COMPETENCY-COVERAGE'],
                         'required_validation_level': 'L4'}}

MANDATORY_B35_CONTRACTS["REG-B35-SPACE-016"] = {'source_paths': ['tailoring/b35_space_ledger.py', 'tailoring/b35_packing_telemetry.py', 'tailoring/b35_optimization_health.py', 'tailoring/b35_health_dashboard.py', 'tailoring/joint_gap_campaign_b228d5.py', 'tailoring/b228_live_joint.py', 'tailoring/fit_execution_control.py', 'database/phase9f_tailoring_execution_manager.py'], 'test_paths': ['tests/test_b35_space_ledger.py', 'tests/test_b35_packing_telemetry.py', 'tests/test_b35_optimization_health.py', 'tests/test_b35_health_dashboard.py', 'tests/test_b228h_complete_search.py', 'tests/test_b228d6_live_joint.py'], 'defect_ids': ['B35-SPACE-PATH-IDENTITY', 'B35-PROBE-AGGREGATION', 'B35-RESTORATION-DEADLINE', 'B35-CHECKPOINT-REVISIT', 'B35-OPERATION-ADMISSION'], 'required_validation_level': 'L4'}
MANDATORY_B35_CONTRACTS["REG-B35-REDUNDANCY-017"] = {'source_paths': ['tailoring/phase9f_bullet_redundancy.py', 'tailoring/project_narrative_b239b.py', 'tailoring/b228h_candidate_search.py', 'tailoring/joint_gap_campaign_b228d5.py', 'tools/b35_native_space_acceptance.py'], 'test_paths': ['tests/test_phase9f_bullet_redundancy.py', 'tests/test_b254e_conceptual_redundancy.py', 'tests/test_project_narrative_b239b.py', 'tests/test_project_narrative_b239b1.py', 'tests/test_b35_native_space_acceptance.py'], 'defect_ids': ['B35-REST-CLAIM-EQUIVALENCE', 'B35-LITERAL-FUSION-REINVESTMENT'], 'required_validation_level': 'L4'}

MANDATORY_B35_CONTRACTS["REG-B35-PACKING-018"] = {'source_paths': ['resume_builder/pdf_layout_geometry.py', 'resume_builder/horizontal_skill_packing_b231a.py', 'resume_builder/adaptive_skill_restoration.py', 'tailoring/claim_wording_b250bc2.py', 'tailoring/b228h_candidate_search.py'], 'test_paths': ['tests/test_b228_pdf_layout_geometry.py', 'tests/test_horizontal_skill_packing_b231a.py', 'tests/test_project_narrative_b239b.py', 'tests/test_b228h_complete_search.py', 'tests/test_b35_native_horizontal_packing.py'], 'defect_ids': ['B35-SHORT-TRAILING-LINE', 'B35-SKILL-PACK-REQUIREMENT-COVERAGE', 'B35-SKILL-CATEGORY-GEOMETRY'], 'required_validation_level': 'L4'}

MANDATORY_B35_CONTRACTS["REG-B35-VERTICAL-019"] = {'source_paths': ['resume_builder/pdf_layout_geometry.py', 'resume_builder/project_header_format.py', 'resume_builder/source_template_fidelity_b246.py', 'resume_builder/docx_projects_skills_replacer.py', 'tailoring/b228h_candidate_search.py', 'tailoring/b35_space_ledger.py'], 'test_paths': ['tests/test_b228_pdf_layout_geometry.py', 'tests/test_b228h_complete_search.py', 'tests/test_b35_space_ledger.py', 'tests/test_resume_format_style_policy.py', 'tests/test_docx_source_format_preservation_v1.py', 'tests/test_b35_native_vertical_packing.py'], 'defect_ids': ['B35-VERTICAL-HEADER-GEOMETRY', 'B35-CONTENT-LAYOUT-COMBINATION', 'B35-VERTICAL-SETTINGS-LOCK'], 'required_validation_level': 'L4'}

MANDATORY_B35_CONTRACTS["REG-B35-REINVEST-020"] = {'source_paths': ['resume_builder/pdf_layout_geometry.py', 'tailoring/b228h_candidate_search.py', 'tailoring/joint_gap_campaign_b228d5.py', 'tailoring/b228_live_joint.py', 'tailoring/b35_space_ledger.py', 'tools/b35_native_space_acceptance.py'], 'test_paths': ['tests/test_b228h_complete_search.py', 'tests/test_b228d6_live_joint.py', 'tests/test_b35_space_ledger.py', 'tests/test_b35_native_space_acceptance.py', 'tests/test_b35_native_reinvestment.py'], 'defect_ids': ['B35-RESTORATION-NATIVE-COST', 'B35-RESTORATION-OVERFLOW-CLASSIFICATION', 'B35-REINVESTMENT-MARGINAL-EVIDENCE', 'B35-RESTORATION-PATH-BINDING'], 'required_validation_level': 'L4'}

def _guard_mandatory_contracts(registry_path: Path, name: str, contracts: dict) -> dict[str, Any]:
    data, errors = _load_registry_data(registry_path)
    if errors or data is None or not isinstance(data.get("entries"), list):
        return _fail(name, "Cannot read mandatory contracts.", [str(errors or "invalid entries")])
    issues = []
    for pid, minimum in contracts.items():
        matches = [e for e in data["entries"] if isinstance(e, dict) and e.get("protection_id") == pid]
        if len(matches) != 1:
            issues.append(f"{pid}: expected exactly one registration")
            continue
        entry = matches[0]
        for field, required in minimum.items():
            actual = entry.get(field)
            if field == "required_validation_level":
                if actual not in [f"L{i}" for i in range(int(required[1:]), 6)]:
                    issues.append(f"{pid}: weakened validation level {actual!r}")
            else:
                missing = [v for v in required if not isinstance(actual, list) or v not in actual]
                if missing:
                    issues.append(f"{pid}: missing {field}: {missing}")
    if issues:
        return _fail(name, "Mandatory regression contracts weakened.", issues)
    return _pass(name, "Mandatory mappings and validation floors preserved.",
                 {"contract_count": len(contracts)})


def guard_mandatory_skills_contracts(registry_path: Path) -> dict[str, Any]:
    return _guard_mandatory_contracts(registry_path, "mandatory_skills_contracts", MANDATORY_SKILLS_CONTRACTS)


def guard_mandatory_b35_contracts(registry_path: Path) -> dict[str, Any]:
    return _guard_mandatory_contracts(registry_path, "mandatory_b35_contracts", MANDATORY_B35_CONTRACTS)


def build_guards() -> list[tuple[str, Callable[[dict[str, Any]], dict[str, Any]]]]:
    return [
        (
            "registry_integrity",
            lambda ctx: guard_registry_integrity(ctx["root"], ctx["registry"]),
        ),
        (
            "mandatory_skills_contracts",
            lambda ctx: guard_mandatory_skills_contracts(ctx["registry"]),
        ),
        (
            "mandatory_b35_contracts",
            lambda ctx: guard_mandatory_b35_contracts(ctx["registry"]),
        ),
        (
            "policy_identity_registration",
            lambda ctx: guard_policy_identity_registration(),
        ),
        (
            "policy_transition_migration",
            lambda ctx: guard_policy_transition_migration(),
        ),
        (
            "cache_identity_compatibility",
            lambda ctx: guard_cache_identity_compatibility(),
        ),
        (
            "fitting_provenance_protection",
            lambda ctx: guard_fitting_provenance(),
        ),
        (
            "execution_path_coverage",
            lambda ctx: guard_execution_path_coverage(ctx["root"], ctx["registry"]),
        ),
        (
            "provisional_lifecycle_registration",
            lambda ctx: guard_provisional_lifecycle_registration(
                ctx["root"], ctx["registry"]
            ),
        ),
        (
            "readback_fail_closed",
            lambda ctx: guard_readback_fail_closed(),
        ),
    ]


def run_guards(
    root: Path,
    registry_path: Path,
    *,
    selected_names: list[str] | None = None,
    strict: bool = False,
) -> dict[str, Any]:
    available = build_guards()
    available_names = [name for name, _ in available]
    issues: list[str] = []
    if selected_names:
        unknown = [name for name in selected_names if name not in available_names]
        if unknown:
            issues.append(f"Unknown guard name(s): {unknown!r}.")
        available = [(name, fn) for name, fn in available if name in selected_names]

    results: list[dict[str, Any]] = []
    if not issues:
        context = {"root": root.resolve(), "registry": registry_path.resolve()}
        for name, fn in available:
            try:
                result = fn(context)
            except Exception as exc:  # pragma: no cover - defensive guard boundary
                result = _fail(
                    name,
                    "Guard raised an unexpected exception.",
                    [f"{type(exc).__name__}: {exc}"],
                )
            results.append(result)

    passed = sum(1 for item in results if item["status"] == STATUS_PASSED)
    failed = sum(1 for item in results if item["status"] == STATUS_FAILED)
    skipped = sum(1 for item in results if item["status"] == STATUS_SKIPPED)
    strict_failures = [
        {
            "guard": item["name"],
            "status": item["status"],
            "reason": (item.get("details") or {}).get("skipped_reason")
            or item.get("message"),
        }
        for item in results
        if item["status"] in {STATUS_SKIPPED, "unavailable"}
    ]
    if strict and skipped:
        coverage_status = "incomplete"
    elif issues or failed:
        coverage_status = "failed"
    elif skipped:
        coverage_status = "partial"
    else:
        coverage_status = "complete"
    exit_code = (
        EXIT_GUARD_FAILURE
        if (issues or failed or (strict and bool(strict_failures)))
        else EXIT_OK
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "repository_root": str(root.resolve()),
        "registry": str(registry_path.resolve()),
        "guards": results,
        "errors": issues,
        "summary": {
            "total": len(results),
            "passed": passed,
            "failed": failed,
            "skipped": skipped,
        },
        "strict": bool(strict),
        "coverage_status": coverage_status,
        "strict_failures": strict_failures if strict else [],
        "exit_code": exit_code,
    }


def print_human(report: dict[str, Any]) -> None:
    print("Architecture guards [B2.55.0]")
    print(f"Repository: {report['repository_root']}")
    print(f"Registry: {report['registry']}")
    for item in report["guards"]:
        print(f"- {item['name']} [{item['status']}]: {item['message']}")
        for issue in item.get("issues", []):
            print(f"    * {issue}")
    for error in report.get("errors", []):
        print(f"ERROR: {error}")
    summary = report["summary"]
    print(
        "Summary: "
        f"{summary['passed']} passed, {summary['failed']} failed, "
        f"{summary['skipped']} skipped (total {summary['total']})"
    )
    print(
        f"Mode: {'strict' if report.get('strict') else 'local-optional'}; "
        f"coverage: {report.get('coverage_status')}"
    )
    for item in report.get("strict_failures", []):
        print(
            f"STRICT FAILURE: {item['guard']} is {item['status']}: {item.get('reason')}"
        )
    print(f"Exit code: {report['exit_code']}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root used by filesystem/registry guards.",
    )
    parser.add_argument(
        "--registry",
        type=Path,
        default=REGISTRY_DIR / "regression_registry.json",
        help="Regression registry JSON path.",
    )
    parser.add_argument(
        "--guard",
        action="append",
        default=[],
        help="Run only the named guard (repeatable).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Fail when any selected guard is skipped or unavailable.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    report = run_guards(
        args.root,
        args.registry,
        selected_names=args.guard or None,
        strict=bool(args.strict),
    )
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print_human(report)
    return int(report["exit_code"])


if __name__ == "__main__":
    sys.exit(main())
