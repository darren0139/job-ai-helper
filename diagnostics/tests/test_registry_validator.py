"""Focused tests for diagnostics/registry/validate_registry.py."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REGISTRY_DIR = Path(__file__).resolve().parents[1] / "registry"
VALIDATOR = REGISTRY_DIR / "validate_registry.py"
sys.path.insert(0, str(REGISTRY_DIR))
import validate_registry as validator  # noqa: E402


def base_entry(pid: str = "REG-A-001", **overrides):
    entry = {
        "protection_id": pid,
        "defect_ids": ["D-1"],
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


def base_registry(entries=None):
    return {
        "schema_version": "b2550-regression-registry-v1",
        "entries": entries if entries is not None else [base_entry()],
    }


class RegistryValidatorTests(unittest.TestCase):
    def make_fixture(self, registry_data, extra_entries=None):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        registry_path = root / "registry.json"
        if registry_data is not None:
            registry_path.write_text(
                registry_data if isinstance(registry_data, str) else json.dumps(registry_data),
                encoding="utf-8",
            )
        files = {"pkg/source.py", "tests/test_source.py"}
        for extra in extra_entries or []:
            files.update(extra.get("source_paths", []))
            files.update(extra.get("test_paths", []))
        for relative in files:
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("# fixture\n", encoding="utf-8")
        return root, registry_path

    def codes(self, errors):
        return [error["code"] for error in errors]

    def test_valid_registry_is_accepted(self):
        root, registry_path = self.make_fixture(
            base_registry(
                [
                    base_entry("REG-A-001"),
                    base_entry(
                        "REG-B-002",
                        source_paths=["pkg/b.py"],
                        test_paths=["tests/test_b.py"],
                        depends_on=["REG-A-001"],
                    ),
                ]
            ),
            extra_entries=[{"source_paths": ["pkg/b.py"], "test_paths": ["tests/test_b.py"]}],
        )
        exit_code, report = validator.build_report(registry_path, root)
        self.assertEqual(exit_code, validator.EXIT_OK)
        self.assertTrue(report["valid"])
        self.assertEqual(report["errors"], [])

    def test_invalid_json_is_detected(self):
        root, registry_path = self.make_fixture("{not valid json")
        exit_code, report = validator.build_report(registry_path, root)
        self.assertEqual(exit_code, validator.EXIT_INVALID_JSON)
        self.assertFalse(report["valid"])
        self.assertIn("invalid_json", self.codes(report["errors"]))

    def test_missing_required_field_is_detected(self):
        entry = base_entry()
        del entry["known_limitations"]
        root, registry_path = self.make_fixture(base_registry([entry]))
        errors = validator.validate_registry(
            json.loads(registry_path.read_text(encoding="utf-8")), root
        )
        self.assertIn("missing_field", self.codes(errors))
        self.assertTrue(any("known_limitations" in error["message"] for error in errors))

    def test_duplicate_protection_id_is_detected(self):
        root, registry_path = self.make_fixture(
            base_registry([base_entry("REG-DUP-001"), base_entry("REG-DUP-001")])
        )
        exit_code, report = validator.build_report(registry_path, root)
        self.assertEqual(exit_code, validator.EXIT_INVALID)
        self.assertIn("duplicate_protection_id", self.codes(report["errors"]))

    def test_missing_source_and_test_files_are_detected(self):
        entry = base_entry(
            source_paths=["pkg/missing_source.py"],
            test_paths=["tests/test_missing.py"],
        )
        root, registry_path = self.make_fixture(base_registry([entry]))
        errors = validator.validate_registry(
            json.loads(registry_path.read_text(encoding="utf-8")), root
        )
        codes = self.codes(errors)
        self.assertIn("missing_source_file", codes)
        self.assertIn("missing_test_file", codes)

    def test_unknown_dependency_is_detected(self):
        entry = base_entry(depends_on=["REG-NOPE-999"])
        root, registry_path = self.make_fixture(base_registry([entry]))
        errors = validator.validate_registry(
            json.loads(registry_path.read_text(encoding="utf-8")), root
        )
        self.assertIn("unknown_dependency", self.codes(errors))

    def test_dependency_cycle_is_detected(self):
        entries = [
            base_entry("REG-A-001", depends_on=["REG-B-002"]),
            base_entry("REG-B-002", depends_on=["REG-A-001"]),
        ]
        root, registry_path = self.make_fixture(base_registry(entries))
        errors = validator.validate_registry(
            json.loads(registry_path.read_text(encoding="utf-8")), root
        )
        self.assertIn("dependency_cycle", self.codes(errors))

    def test_self_dependency_is_detected_as_cycle(self):
        entry = base_entry("REG-SELF-001", depends_on=["REG-SELF-001"])
        root, registry_path = self.make_fixture(base_registry([entry]))
        errors = validator.validate_registry(
            json.loads(registry_path.read_text(encoding="utf-8")), root
        )
        self.assertIn("dependency_cycle", self.codes(errors))

    def test_invalid_status_and_validation_level_are_detected(self):
        entry = base_entry(
            verification_status="looks_fine",
            required_validation_level="L9",
        )
        root, registry_path = self.make_fixture(base_registry([entry]))
        errors = validator.validate_registry(
            json.loads(registry_path.read_text(encoding="utf-8")), root
        )
        codes = self.codes(errors)
        self.assertIn("invalid_verification_status", codes)
        self.assertIn("invalid_validation_level", codes)

    def test_cli_reports_json_and_exit_code(self):
        root, registry_path = self.make_fixture(
            base_registry([base_entry(depends_on=["REG-MISSING-404"])])
        )
        completed = subprocess.run(
            [
                sys.executable,
                str(VALIDATOR),
                "--registry",
                str(registry_path),
                "--root",
                str(root),
                "--json",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, validator.EXIT_INVALID)
        payload = json.loads(completed.stdout)
        self.assertFalse(payload["valid"])
        self.assertIn("unknown_dependency", [e["code"] for e in payload["errors"]])


if __name__ == "__main__":
    unittest.main()
