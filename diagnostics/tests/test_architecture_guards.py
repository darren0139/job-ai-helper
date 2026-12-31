"""Focused executable tests for diagnostics/guards/architecture_guards.py."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

GUARDS_DIR = Path(__file__).resolve().parents[1] / "guards"
if str(GUARDS_DIR) not in sys.path:
    sys.path.insert(0, str(GUARDS_DIR))
import architecture_guards as guards  # noqa: E402


def base_entry(pid="REG-TEST-001", **overrides):
    entry = {
        "protection_id": pid,
        "defect_ids": ["SYNTHETIC-D1"],
        "description": "Synthetic protection area.",
        "source_paths": ["pkg/source.py"],
        "test_paths": ["tests/test_source.py"],
        "depends_on": [],
        "required_validation_level": "L1",
        "verification_status": "partially_verified",
        "known_limitations": ["Synthetic limitation."],
    }
    entry.update(overrides)
    return entry


class GuardFixtureMixin:
    def make_registry_fixture(self, entries, *, create_files=True, missing=(), schema="b2550-regression-registry-v1"):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        registry_path = root / "diagnostics" / "registry" / "regression_registry.json"
        registry_path.parent.mkdir(parents=True, exist_ok=True)
        registry_path.write_text(
            json.dumps({"schema_version": schema, "entries": entries}, indent=2),
            encoding="utf-8",
        )
        if create_files:
            missing_set = set(missing)
            for entry in entries:
                for single_path in list(entry.get("source_paths") or []) + list(
                    entry.get("test_paths") or []
                ):
                    if single_path in missing_set:
                        continue
                    target = root / single_path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text("# synthetic fixture\n", encoding="utf-8")
        return root, registry_path

    def synthetic_policy_module(self, *, overlap=False, missing_function=False):
        extraction_edges = {("extract-v0", "extract-v1")}
        if overlap:
            extraction_edges.add(("old-scorer", "new-scorer"))
        scope_edges = {("scope-a", "scope-b")}
        module = SimpleNamespace(
            LEGACY={"old-scorer"},
            DEFAULT_NATIVE_SCORER="new-scorer",
            POLICY_ONLY_EDGES={("old-scorer", "new-scorer")},
            JD_SCOPE_EDGES=scope_edges,
            JD_EXTRACTION_SCOPE_EDGES=extraction_edges,
            policy_path=lambda left, right: (left, right) if left != right else None,
            changes_jd_scope=lambda edge: edge in scope_edges,
            changes_jd_extraction_scope=lambda left, right: (left, right) in extraction_edges,
        )
        if missing_function:
            module.policy_path = "not-callable"
        return module


class ArchitectureGuardTests(GuardFixtureMixin, unittest.TestCase):
    def test_mandatory_skills_contracts_detect_removed_or_weakened_mappings(self):
        import copy
        entries = [base_entry(pid, **copy.deepcopy(contract))
                   for pid, contract in guards.MANDATORY_SKILLS_CONTRACTS.items()]
        root, registry = self.make_registry_fixture(entries)
        self.assertEqual(guards.guard_mandatory_skills_contracts(registry)["status"], "passed")
        for field in ("registration", "source_paths", "test_paths", "depends_on", "defect_ids", "required_validation_level"):
            with self.subTest(field=field):
                altered = copy.deepcopy(entries)
                target = next(e for e in altered if e["protection_id"] == "REG-SKILLS-UTILITY-010")
                if field == "registration":
                    altered.remove(target)
                elif field == "required_validation_level":
                    target[field] = "L1"
                else:
                    target[field].pop()
                _, registry = self.make_registry_fixture(altered)
                result = guards.guard_mandatory_skills_contracts(registry)
                self.assertEqual(result["status"], "failed", result)
                self.assertTrue(any("REG-SKILLS-UTILITY-010" in issue for issue in result["issues"]))

    def test_b35_space_contract_cannot_be_weakened(self):
        import copy
        entries = [base_entry(pid, **copy.deepcopy(contract))
                   for pid, contract in guards.MANDATORY_B35_CONTRACTS.items()]
        _, registry = self.make_registry_fixture(entries)
        self.assertEqual(guards.guard_mandatory_b35_contracts(registry)['status'], 'passed')
        for field in ('source_paths', 'test_paths', 'defect_ids', 'required_validation_level'):
            altered = copy.deepcopy(entries)
            target = next(e for e in altered if e['protection_id'] == 'REG-B35-SPACE-016')
            if field == 'required_validation_level':
                target[field] = 'L2'
            else:
                target[field].pop()
            _, registry = self.make_registry_fixture(altered)
            self.assertEqual(guards.guard_mandatory_b35_contracts(registry)['status'], 'failed')

    def test_registry_integrity_passes_valid_registry(self):
        root, registry_path = self.make_registry_fixture([base_entry()])
        result = guards.guard_registry_integrity(root, registry_path)
        self.assertEqual(result["status"], "passed", result["issues"])
        self.assertEqual(result["details"]["entry_count"], 1)

    def test_registry_integrity_rejects_provisional_overclaim(self):
        entry = base_entry(
            provisional=True,
            verification_status="verified",
            coverage_status="complete",
            acceptance_status="accepted",
            known_limitations=[],
        )
        root, registry_path = self.make_registry_fixture([entry])
        result = guards.guard_registry_integrity(root, registry_path)
        self.assertEqual(result["status"], "failed")
        joined = "\n".join(result["issues"])
        self.assertIn("verification_status='verified'", joined)
        self.assertIn("known_limitations", joined)
        self.assertIn("acceptance_status", joined)
        self.assertIn("coverage_status", joined)

    def test_registry_integrity_rejects_wrong_schema_empty_paths_and_duplicate_tests(self):
        entry = base_entry(
            source_paths=[],
            test_paths=["tests/test_source.py", "tests/test_source.py"],
        )
        root, registry_path = self.make_registry_fixture([entry], schema="wrong-schema")
        result = guards.guard_registry_integrity(root, registry_path)
        self.assertEqual(result["status"], "failed")
        joined = "\n".join(result["issues"])
        self.assertIn("schema_version", joined)
        self.assertIn("at least one source_paths path", joined)
        self.assertIn("duplicate test paths", joined)

    def test_policy_identity_guard_accepts_valid_contract_and_rejects_overlap(self):
        valid = guards.guard_policy_identity_registration(
            self.synthetic_policy_module()
        )
        self.assertEqual(valid["status"], "passed", valid["issues"])
        overlap = guards.guard_policy_identity_registration(
            self.synthetic_policy_module(overlap=True)
        )
        self.assertEqual(overlap["status"], "failed")
        self.assertTrue(
            any("must stay separate" in issue for issue in overlap["issues"]),
            overlap["issues"],
        )
        missing = guards.guard_policy_identity_registration(
            self.synthetic_policy_module(missing_function=True)
        )
        self.assertEqual(missing["status"], "failed")
        self.assertTrue(any("must expose" in issue for issue in missing["issues"]))

    def test_policy_transition_guard_rejects_missing_extraction_contract(self):
        result = guards.guard_policy_transition_migration(
            transition_module=SimpleNamespace(),
            policy_registry=SimpleNamespace(),
            jd_inference=SimpleNamespace(JD_STRUCTURE_INFERENCE_VERSION="synthetic-v1"),
            ranking_module=SimpleNamespace(),
        )
        self.assertEqual(result["status"], "failed")
        self.assertTrue(
            any("endpoints are not registered" in issue for issue in result["issues"]),
            result["issues"],
        )

    def test_policy_transition_guard_rejects_mismatched_current_version(self):
        fake_policy = SimpleNamespace(
            B254F_JD_STRUCTURE_PREVIOUS="extract-v0",
            B254F_JD_STRUCTURE_CURRENT="extract-v1",
        )
        result = guards.guard_policy_transition_migration(
            transition_module=SimpleNamespace(),
            policy_registry=fake_policy,
            jd_inference=SimpleNamespace(JD_STRUCTURE_INFERENCE_VERSION="extract-other"),
            ranking_module=SimpleNamespace(),
        )
        self.assertEqual(result["status"], "failed")
        self.assertTrue(
            any("does not match JD_STRUCTURE_INFERENCE_VERSION" in issue for issue in result["issues"]),
            result["issues"],
        )

    def test_policy_transition_guard_rejects_identical_endpoints(self):
        fake_policy = SimpleNamespace(
            B254F_JD_STRUCTURE_PREVIOUS="extract-v1",
            B254F_JD_STRUCTURE_CURRENT="extract-v1",
        )
        result = guards.guard_policy_transition_migration(
            transition_module=SimpleNamespace(),
            policy_registry=fake_policy,
            jd_inference=SimpleNamespace(JD_STRUCTURE_INFERENCE_VERSION="extract-v1"),
            ranking_module=SimpleNamespace(),
        )
        self.assertEqual(result["status"], "failed")
        self.assertTrue(
            any("endpoints must differ" in issue for issue in result["issues"]),
            result["issues"],
        )

    def test_cache_identity_guard_accepts_valid_and_rejects_constant_fingerprint(self):
        generation = {"render_policy": "v1"}
        cache = {"artifact_cache": "a" * 64}

        def build_inspector(constant_fingerprint=False):
            def fingerprint(identity=None):
                if constant_fingerprint:
                    return "0" * 64
                payload = identity if identity is not None else current_identity()
                return hashlib.sha256(
                    json.dumps(payload, sort_keys=True).encode("utf-8")
                ).hexdigest()

            def current_identity():
                return {
                    "generation": dict(generation),
                    "fit": {"fit_policy": "v1"},
                    "evidence_cache": dict(cache),
                }

            return SimpleNamespace(
                generation_policy_identity=lambda: dict(generation),
                cache_policy_identity=lambda: dict(cache),
                policy_identity_fingerprint=fingerprint,
                current_policy_identity=current_identity,
            )

        valid = guards.guard_cache_identity_compatibility(build_inspector())
        self.assertEqual(valid["status"], "passed", valid["issues"])
        constant = guards.guard_cache_identity_compatibility(
            build_inspector(constant_fingerprint=True)
        )
        self.assertEqual(constant["status"], "failed")
        self.assertTrue(
            any("does not change" in issue for issue in constant["issues"]),
            constant["issues"],
        )

    def test_fitting_provenance_guard_accepts_contract_and_rejects_missing_contract(self):
        sha_pattern = set("0123456789abcdef")

        def valid_builder(**kwargs):
            source_sha = kwargs.get("source_docx_sha256")
            if (
                not isinstance(source_sha, str)
                or len(source_sha) != 64
                or any(ch not in sha_pattern for ch in source_sha)
            ):
                raise ValueError("invalid source sha")
            byte_size = kwargs.get("source_docx_byte_size")
            if not isinstance(byte_size, int) or byte_size < 0:
                raise ValueError("invalid byte size")
            identity = kwargs.get("source_artifact_identity") or {}
            if identity.get("sha256") not in (None, source_sha):
                raise ValueError("mismatched source sha")
            fingerprint = hashlib.sha256(
                json.dumps(
                    {
                        "sha": source_sha,
                        "size": byte_size,
                        "artifact_type": identity.get("artifact_type", "docx"),
                        "quality": kwargs.get("quality_context_fingerprint"),
                        "policy": kwargs.get("fitting_policy_version"),
                    },
                    sort_keys=True,
                ).encode("utf-8")
            ).hexdigest()
            return {
                "snapshot_version": "synthetic-snapshot-v1",
                "fitting_search_algorithm_version": "synthetic-search-v1",
                "source_artifact": {
                    "sha256": source_sha,
                    "byte_size": byte_size,
                    "artifact_type": identity.get("artifact_type", "docx"),
                },
                "fitting_input_fingerprint": fingerprint,
            }

        module = SimpleNamespace(
            FITTING_INPUT_SNAPSHOT_VERSION="synthetic-snapshot-v1",
            PHASE6C_SEARCH_ALGORITHM_VERSION="synthetic-search-v1",
            UNKNOWN_LEGACY_FITTING_SEARCH_ALGORITHM_VERSION="unknown-legacy-v0",
            build_fitting_input_snapshot=valid_builder,
            resolve_fitting_search_algorithm_version=lambda source: (
                source.get("fitting_search_algorithm_version")
                if isinstance(source, dict) and source.get("fitting_search_algorithm_version")
                else "unknown-legacy-v0"
            ),
        )
        valid = guards.guard_fitting_provenance(module)
        self.assertEqual(valid["status"], "passed", valid["issues"])

        missing = guards.guard_fitting_provenance(SimpleNamespace())
        self.assertEqual(missing["status"], "failed")
        self.assertTrue(
            any("Missing build_fitting_input_snapshot" in issue for issue in missing["issues"]),
            missing["issues"],
        )

    def test_fitting_provenance_guard_rejects_constant_fingerprint(self):
        def constant_builder(**kwargs):
            source_sha = kwargs.get("source_docx_sha256")
            if (
                not isinstance(source_sha, str)
                or len(source_sha) != 64
                or any(ch not in "0123456789abcdef" for ch in source_sha)
            ):
                raise ValueError("invalid source sha")
            if not isinstance(kwargs.get("source_docx_byte_size"), int) or kwargs["source_docx_byte_size"] < 0:
                raise ValueError("invalid byte size")
            identity = kwargs.get("source_artifact_identity") or {}
            if identity.get("sha256") not in (None, source_sha):
                raise ValueError("mismatched source sha")
            return {
                "snapshot_version": "synthetic-snapshot-v1",
                "fitting_search_algorithm_version": "synthetic-search-v1",
                "source_artifact": {
                    "sha256": source_sha,
                    "byte_size": kwargs["source_docx_byte_size"],
                    "artifact_type": identity.get("artifact_type", "docx"),
                },
                "fitting_input_fingerprint": "f" * 64,
            }

        module = SimpleNamespace(
            FITTING_INPUT_SNAPSHOT_VERSION="synthetic-snapshot-v1",
            PHASE6C_SEARCH_ALGORITHM_VERSION="synthetic-search-v1",
            UNKNOWN_LEGACY_FITTING_SEARCH_ALGORITHM_VERSION="unknown-legacy-v0",
            build_fitting_input_snapshot=constant_builder,
            resolve_fitting_search_algorithm_version=lambda source: (
                source.get("fitting_search_algorithm_version")
                if isinstance(source, dict) and source.get("fitting_search_algorithm_version")
                else "unknown-legacy-v0"
            ),
        )
        result = guards.guard_fitting_provenance(module)
        self.assertEqual(result["status"], "failed")
        self.assertTrue(
            any("does not change" in issue for issue in result["issues"]),
            result["issues"],
        )

    def test_execution_path_coverage_passes_and_detects_missing_file(self):
        entries = [
            base_entry(
                "REG-A-001",
                source_paths=["pkg/a.py"],
                test_paths=["tests/test_a.py"],
            )
        ]
        root, registry_path = self.make_registry_fixture(entries)
        valid = guards.guard_execution_path_coverage(root, registry_path)
        self.assertEqual(valid["status"], "passed", valid["issues"])

        root_missing, registry_missing = self.make_registry_fixture(
            entries, create_files=False
        )
        missing = guards.guard_execution_path_coverage(root_missing, registry_missing)
        self.assertEqual(missing["status"], "failed")
        self.assertTrue(
            any("does not exist on disk" in issue for issue in missing["issues"]),
            missing["issues"],
        )

    def test_provisional_lifecycle_guard_requires_honest_incomplete_registration(self):
        required_sources = [
            "tailoring/phase9f_scoring_policy_registry_v312b2190.py",
            "tailoring/phase9f_policy_transition_v312b215c.py",
            "database/phase9f_application_confirmation_manager.py",
            "database/source_synchronization_b251.py",
        ]
        provisional = base_entry(
            "REG-APP-LIFECYCLE-MIGRATION-006",
            defect_ids=["B2.54f", "B2.29e-STALE-REUSE-RECOVERY-ROUTING"],
            source_paths=required_sources,
            test_paths=["tests/test_synthetic_lifecycle.py"],
            depends_on=[],
            required_validation_level="L3",
            verification_status="under_investigation",
            provisional=True,
            coverage_status="incomplete",
            acceptance_status="not_accepted",
            known_limitations=["Pending caller-level and manual acceptance."],
        )
        root, registry_path = self.make_registry_fixture([provisional])
        valid = guards.guard_provisional_lifecycle_registration(root, registry_path)
        self.assertEqual(valid["status"], "passed", valid["issues"])

        overclaimed = dict(provisional)
        overclaimed["verification_status"] = "verified"
        overclaimed["acceptance_status"] = "accepted"
        overclaimed["coverage_status"] = "complete"
        root_bad, registry_bad = self.make_registry_fixture([overclaimed])
        bad = guards.guard_provisional_lifecycle_registration(root_bad, registry_bad)
        self.assertEqual(bad["status"], "failed")
        joined = "\n".join(bad["issues"])
        self.assertIn("verification_status='verified'", joined)
        self.assertIn("acceptance_status", joined)
        self.assertIn("coverage_status", joined)

        root_missing, registry_missing = self.make_registry_fixture(
            [base_entry()], create_files=False
        )
        missing = guards.guard_provisional_lifecycle_registration(
            root_missing, registry_missing
        )
        self.assertEqual(missing["status"], "failed")
        self.assertTrue(
            any("No provisional registry entry" in issue for issue in missing["issues"]),
            missing["issues"],
        )

    def test_readback_guard_passes_incomplete_readback_and_flags_false_clean(self):
        class FakeParagraph:
            style = None

        class FakeDocument:
            styles = {"List Bullet": object()}

            def add_paragraph(self, text):
                return FakeParagraph()

            def save(self, buffer):
                buffer.write(b"synthetic-docx-bytes")

        valid_uniqueness = SimpleNamespace(
            audit_fit=lambda source: {"status": "unavailable", "confirmed": False},
            receipt_policy_is_current=lambda receipt, source: False,
            audit_bytes=lambda data, expected_projects=None: {
                "status": "incomplete_project_readback",
                "confirmed": False,
            },
        )
        valid_inspector = SimpleNamespace(
            inspect_final_resume=lambda source: {
                "status": "blocked",
                "acceptance_eligible": False,
            }
        )
        valid = guards.guard_readback_fail_closed(
            uniqueness_module=valid_uniqueness,
            inspector_module=valid_inspector,
            document_factory=FakeDocument,
        )
        self.assertEqual(valid["status"], "passed", valid["issues"])

        false_clean_uniqueness = SimpleNamespace(
            audit_fit=lambda source: {"status": "checked", "confirmed": True},
            receipt_policy_is_current=lambda receipt, source: True,
            audit_bytes=lambda data, expected_projects=None: {
                "status": "checked",
                "confirmed": True,
            },
        )
        false_clean_inspector = SimpleNamespace(
            inspect_final_resume=lambda source: {
                "status": "verified",
                "acceptance_eligible": True,
            }
        )
        false_clean = guards.guard_readback_fail_closed(
            uniqueness_module=false_clean_uniqueness,
            inspector_module=false_clean_inspector,
            document_factory=FakeDocument,
        )
        self.assertEqual(false_clean["status"], "failed")
        self.assertTrue(
            any("acceptance-eligible" in issue for issue in false_clean["issues"]),
            false_clean["issues"],
        )
        self.assertTrue(
            any("incomplete_project_readback" in issue for issue in false_clean["issues"]),
            false_clean["issues"],
        )

    def test_readback_guard_reports_skipped_when_optional_dependency_unsupported(self):
        uniqueness = SimpleNamespace(
            audit_fit=lambda source: {"status": "unavailable", "confirmed": False},
            receipt_policy_is_current=lambda receipt, source: False,
            audit_bytes=lambda data, expected_projects=None: {
                "status": "incomplete_project_readback",
                "confirmed": False,
            },
        )
        inspector = SimpleNamespace(
            inspect_final_resume=lambda source: {
                "status": "blocked",
                "acceptance_eligible": False,
            }
        )
        with patch.dict(sys.modules, {"docx": None}):
            result = guards.guard_readback_fail_closed(
                uniqueness_module=uniqueness,
                inspector_module=inspector,
                document_factory=None,
            )
        self.assertEqual(result["status"], "skipped")
        self.assertEqual(result["details"]["skipped_reason"], "optional_dependency_missing:docx")

    def test_strict_mode_fails_on_skipped_guard_while_local_mode_allows_it(self):
        root, registry_path = self.make_registry_fixture([base_entry()])

        def fake_guards():
            return [
                (
                    "optional_guard",
                    lambda ctx: {
                        "name": "optional_guard",
                        "status": "skipped",
                        "message": "Optional dependency unavailable.",
                        "issues": [],
                        "details": {"skipped_reason": "optional_dependency_missing:docx"},
                    },
                )
            ]

        with patch.object(guards, "build_guards", fake_guards):
            local = guards.run_guards(root, registry_path)
            strict = guards.run_guards(root, registry_path, strict=True)
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                cli_code = guards.main(
                    [
                        "--root",
                        str(root),
                        "--registry",
                        str(registry_path),
                        "--strict",
                        "--json",
                    ]
                )
            human_stdout = io.StringIO()
            with contextlib.redirect_stdout(human_stdout):
                human_code = guards.main(
                    [
                        "--root",
                        str(root),
                        "--registry",
                        str(registry_path),
                        "--strict",
                    ]
                )

        self.assertEqual(local["exit_code"], guards.EXIT_OK)
        self.assertEqual(local["coverage_status"], "partial")
        self.assertEqual(local["strict_failures"], [])
        self.assertEqual(strict["exit_code"], guards.EXIT_GUARD_FAILURE)
        self.assertEqual(strict["coverage_status"], "incomplete")
        self.assertEqual(strict["strict_failures"][0]["guard"], "optional_guard")
        self.assertEqual(cli_code, guards.EXIT_GUARD_FAILURE)
        payload = json.loads(stdout.getvalue())
        self.assertTrue(payload["strict"])
        self.assertEqual(payload["exit_code"], guards.EXIT_GUARD_FAILURE)
        self.assertEqual(payload["strict_failures"][0]["guard"], "optional_guard")
        self.assertEqual(human_code, guards.EXIT_GUARD_FAILURE)
        self.assertIn("STRICT FAILURE: optional_guard", human_stdout.getvalue())
        self.assertIn("Mode: strict; coverage: incomplete", human_stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
