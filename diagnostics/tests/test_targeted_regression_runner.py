"""Focused synthetic tests for diagnostics/runners/run_targeted_regression.py."""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNNER_DIR = Path(__file__).resolve().parents[1] / "runners"
RUNNER = RUNNER_DIR / "run_targeted_regression.py"
sys.path.insert(0, str(RUNNER_DIR))
import run_targeted_regression as runner  # noqa: E402


def make_entry(
    pid: str,
    *,
    source_paths=None,
    test_paths=None,
    depends_on=None,
    defect_ids=None,
    level: str = "L1",
    status: str = "partially_verified",
    fixtures=None,
):
    entry = {
        "protection_id": pid,
        "defect_ids": list(defect_ids or ["SYNTH-D1"]),
        "description": f"Synthetic protection {pid}.",
        "source_paths": list(source_paths if source_paths is not None else [f"pkg/{pid.lower()}.py"]),
        "test_paths": list(test_paths if test_paths is not None else [f"tests/test_{pid.lower()}.py"]),
        "depends_on": list(depends_on or []),
        "required_validation_level": level,
        "verification_status": status,
        "known_limitations": ["Synthetic only."],
    }
    if fixtures is not None:
        entry["fixtures"] = list(fixtures)
    return entry


def make_repo(
    temp: tempfile.TemporaryDirectory,
    entries,
    *,
    create_files: bool = True,
    missing_paths=(),
    extra_files=None,
):
    root = Path(temp.name)
    registry_path = root / "diagnostics" / "registry.json"
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": "b2550-regression-registry-v1",
                "entries": entries,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    missing = {p.replace("\\", "/") for p in missing_paths}
    if create_files:
        all_paths = set()
        for entry in entries:
            all_paths.update(entry.get("source_paths") or [])
            all_paths.update(entry.get("test_paths") or [])
            for fixture in entry.get("fixtures") or []:
                all_paths.add(fixture["path"] if isinstance(fixture, dict) else fixture)
        for relative in sorted(all_paths):
            if relative in missing:
                continue
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if relative.endswith(".py") and relative.startswith("tests/"):
                content = (
                    "import unittest\n\n"
                    "class SyntheticTest(unittest.TestCase):\n"
                    "    def test_ok(self):\n"
                    "        self.assertTrue(True)\n"
                )
            else:
                content = "# synthetic fixture\n"
            target.write_text(content, encoding="utf-8")
    for relative, content in (extra_files or {}).items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return root, registry_path


def parse_args(root: Path, registry: Path, *args: str):
    return runner.build_parser().parse_args(
        ["--root", str(root), "--registry", str(registry), *args]
    )


class TargetedRegressionRunnerTests(unittest.TestCase):
    def test_explicit_protection_expands_transitive_dependencies_and_dedupes_tests(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        entries = [
            make_entry(
                "REG-A-001",
                source_paths=["pkg/a.py"],
                test_paths=["tests/test_a.py"],
            ),
            make_entry(
                "REG-B-002",
                source_paths=["pkg/b.py"],
                test_paths=["tests/test_shared.py", "tests/test_b.py"],
                depends_on=["REG-A-001"],
                level="L2",
            ),
            make_entry(
                "REG-C-003",
                source_paths=["pkg/c.py"],
                test_paths=["tests/test_shared.py"],
                depends_on=["REG-B-002"],
                level="L3",
            ),
        ]
        root, registry = make_repo(temp, entries)
        exit_code, report = runner.build_report(
            parse_args(root, registry, "--protection", "REG-C-003", "--dry-run")
        )
        self.assertEqual(exit_code, runner.EXIT_OK)
        self.assertEqual(
            [item["protection_id"] for item in report["selected_protections"]],
            ["REG-A-001", "REG-B-002", "REG-C-003"],
        )
        reasons = {
            item["protection_id"]: item["reasons"] for item in report["selected_protections"]
        }
        self.assertIn("dependency_of:REG-B-002", reasons["REG-A-001"])
        self.assertIn("dependency_of:REG-C-003", reasons["REG-B-002"])
        self.assertIn("explicit_protection", reasons["REG-C-003"])

        test_paths = [item["path"] for item in report["tests"]]
        self.assertEqual(len(test_paths), len(set(test_paths)))
        self.assertEqual(
            test_paths,
            ["tests/test_a.py", "tests/test_shared.py", "tests/test_b.py"],
        )
        shared = next(item for item in report["tests"] if item["path"] == "tests/test_shared.py")
        self.assertEqual(shared["protection_ids"], ["REG-B-002", "REG-C-003"])
        self.assertEqual(shared["validation_levels"], ["L2", "L3"])
        self.assertTrue(all(item["status"] == "planned" for item in report["tests"]))

    def test_defect_and_area_selection(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        entries = [
            make_entry(
                "REG-DEFECT-001",
                source_paths=["pkg/d1.py"],
                test_paths=["tests/test_d1.py"],
                defect_ids=["D-ONE"],
            ),
            make_entry(
                "REG-AREA-002",
                source_paths=["database/d2.py"],
                test_paths=["tests/test_d2.py"],
                defect_ids=["D-TWO"],
            ),
        ]
        root, registry = make_repo(temp, entries)
        exit_code, report = runner.build_report(
            parse_args(
                root,
                registry,
                "--defect",
                "D-ONE",
                "--area",
                "database",
                "--dry-run",
            )
        )
        self.assertEqual(exit_code, runner.EXIT_OK)
        selected = {item["protection_id"]: item for item in report["selected_protections"]}
        self.assertEqual(set(selected), {"REG-DEFECT-001", "REG-AREA-002"})
        self.assertIn("defect_match:D-ONE", selected["REG-DEFECT-001"]["reasons"])
        self.assertIn("area_match:database", selected["REG-AREA-002"]["reasons"])

    def test_changed_file_mapping_and_unmapped_production_detection(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        entries = [
            make_entry(
                "REG-A-001",
                source_paths=["pkg/a.py"],
                test_paths=["tests/test_a.py"],
            ),
            make_entry(
                "REG-B-002",
                source_paths=["pkg/b.py"],
                test_paths=["tests/test_b.py"],
            ),
        ]
        root, registry = make_repo(temp, entries)
        exit_code, report = runner.build_report(
            parse_args(
                root,
                registry,
                "--changed-file",
                "pkg/a.py",
                "--changed-file",
                "tests/test_b.py",
                "--changed-file",
                "pkg/unregistered.py",
                "--dry-run",
            )
        )
        self.assertEqual(exit_code, runner.EXIT_UNMAPPED_CHANGES)
        selected = {item["protection_id"]: item for item in report["selected_protections"]}
        self.assertEqual(set(selected), {"REG-A-001", "REG-B-002"})
        self.assertIn("changed_source:pkg/a.py", selected["REG-A-001"]["reasons"])
        self.assertIn("changed_test:tests/test_b.py", selected["REG-B-002"]["reasons"])
        self.assertEqual(
            [item["path"] for item in report["unmapped_production_changes"]],
            ["pkg/unregistered.py"],
        )
        self.assertEqual(report["execution"]["skipped_reason"], None)
        self.assertFalse(report["execution"]["executed"])

    def test_diagnostics_and_docs_changes_are_not_production_unmapped(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        entries = [make_entry("REG-A-001", source_paths=["pkg/a.py"], test_paths=["tests/test_a.py"])]
        root, registry = make_repo(temp, entries)
        exit_code, report = runner.build_report(
            parse_args(
                root,
                registry,
                "--changed-file",
                "pkg/a.py",
                "--changed-file",
                "diagnostics/notes.md",
                "--changed-file",
                "docs/notes.md",
                "--dry-run",
            )
        )
        self.assertEqual(exit_code, runner.EXIT_OK)
        self.assertEqual(report["unmapped_production_changes"], [])
        categories = {item["path"]: item["category"] for item in report["unmapped_changes"]}
        self.assertEqual(categories["diagnostics/notes.md"], "diagnostic_tooling")
        self.assertEqual(categories["docs/notes.md"], "documentation")

    def test_dependency_cycle_is_reported_without_hanging(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        entries = [
            make_entry("REG-A-001", depends_on=["REG-B-002"]),
            make_entry("REG-B-002", depends_on=["REG-A-001"]),
        ]
        root, registry = make_repo(temp, entries)
        exit_code, report = runner.build_report(
            parse_args(root, registry, "--protection", "REG-A-001", "--dry-run")
        )
        self.assertEqual(exit_code, runner.EXIT_USAGE_OR_REGISTRY_ERROR)
        codes = [error["code"] for error in report["registry_errors"]]
        self.assertIn("dependency_cycle", codes)

    def test_deferred_l4_and_l5_are_reported_and_never_automatically_run(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        entries = [
            make_entry("REG-L4-001", level="L4"),
            make_entry("REG-L5-002", level="L5"),
        ]
        root, registry = make_repo(temp, entries)
        exit_code, report = runner.build_report(
            parse_args(
                root,
                registry,
                "--protection",
                "REG-L4-001",
                "--protection",
                "REG-L5-002",
                "--dry-run",
            )
        )
        self.assertEqual(exit_code, runner.EXIT_OK)
        self.assertEqual(
            [item["required_validation_level"] for item in report["deferred_validations"]],
            ["L4", "L5"],
        )
        self.assertTrue(all(item["status"] == "deferred" for item in report["tests"]))
        self.assertTrue(all("command" not in item for item in report["tests"]))

        exit_code_exec, report_exec = runner.build_report(
            parse_args(root, registry, "--protection", "REG-L4-001")
        )
        self.assertEqual(exit_code_exec, runner.EXIT_DEFERRED_VALIDATION)
        self.assertEqual(report_exec["execution"]["tests_passed"], 0)
        self.assertEqual(report_exec["execution"]["tests_deferred"], 1)
        self.assertFalse(report_exec["execution"]["executed"])

    def test_missing_test_and_fixture_are_reported(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        entries = [
            make_entry(
                "REG-MISS-001",
                source_paths=["pkg/missing_source_ok.py"],
                test_paths=["tests/test_missing.py"],
                fixtures=["fixtures/missing.json"],
            )
        ]
        root, registry = make_repo(
            temp,
            entries,
            missing_paths=("tests/test_missing.py", "fixtures/missing.json"),
        )
        exit_code, report = runner.build_report(
            parse_args(root, registry, "--protection", "REG-MISS-001", "--dry-run")
        )
        self.assertEqual(exit_code, runner.EXIT_TEST_OR_ARTIFACT_FAILURE)
        self.assertEqual(
            [(item["protection_id"], item["path"]) for item in report["missing_tests"]],
            [("REG-MISS-001", "tests/test_missing.py")],
        )
        self.assertEqual(
            [(item["protection_id"], item["path"]) for item in report["missing_fixtures"]],
            [("REG-MISS-001", "fixtures/missing.json")],
        )

    def test_missing_required_source_blocks_plan_unless_explicitly_explained(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        entries = [
            make_entry(
                "REG-SRC-001",
                source_paths=["pkg/missing_source.py"],
                test_paths=["tests/test_source_ok.py"],
            )
        ]
        root, registry = make_repo(
            temp,
            entries,
            missing_paths=("pkg/missing_source.py",),
        )
        exit_code, report = runner.build_report(
            parse_args(root, registry, "--protection", "REG-SRC-001", "--dry-run")
        )
        self.assertEqual(exit_code, runner.EXIT_TEST_OR_ARTIFACT_FAILURE)
        self.assertEqual(
            report["missing_sources"],
            [
                {
                    "protection_id": "REG-SRC-001",
                    "path": "pkg/missing_source.py",
                    "reason": "source_file_missing",
                    "accounted": False,
                }
            ],
        )
        self.assertEqual(report["accounted_source_changes"], [])
        self.assertEqual(report["tests"][0]["status"], "planned")

        exit_code_explicit, report_explicit = runner.build_report(
            parse_args(
                root,
                registry,
                "--protection",
                "REG-SRC-001",
                "--changed-file",
                "pkg/missing_source.py",
                "--dry-run",
            )
        )
        self.assertEqual(exit_code_explicit, runner.EXIT_TEST_OR_ARTIFACT_FAILURE)
        self.assertEqual(
            [item["path"] for item in report_explicit["missing_sources"]],
            ["pkg/missing_source.py"],
        )
        self.assertEqual(report_explicit["accounted_source_changes"], [])

    def test_deleted_and_renamed_sources_are_accounted_and_reported(self):
        def git(root: Path, *args: str) -> str:
            completed = subprocess.run(
                ["git", "-C", str(root), *args],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            return completed.stdout

        def init_repo(root: Path, entries) -> Path:
            registry_path = root / "diagnostics" / "registry.json"
            registry_path.parent.mkdir(parents=True, exist_ok=True)
            registry_path.write_text(
                json.dumps(
                    {
                        "schema_version": "b2550-regression-registry-v1",
                        "entries": entries,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            git(root, "init")
            git(root, "config", "user.email", "synthetic@example.invalid")
            git(root, "config", "user.name", "Synthetic")
            return registry_path

        temp_delete = tempfile.TemporaryDirectory()
        self.addCleanup(temp_delete.cleanup)
        root_delete = Path(temp_delete.name)
        entries_delete = [
            make_entry(
                "REG-DEL-001",
                source_paths=["pkg/delete_me.py", "pkg/keep.py"],
                test_paths=["tests/test_delete.py"],
            )
        ]
        registry_delete = init_repo(root_delete, entries_delete)
        for relative in (
            "pkg/delete_me.py",
            "pkg/keep.py",
            "tests/test_delete.py",
        ):
            target = root_delete / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("# tracked fixture\n", encoding="utf-8")
        git(root_delete, "add", ".")
        git(root_delete, "commit", "-m", "fixture")
        git(root_delete, "rm", "pkg/delete_me.py")

        exit_code, report = runner.build_report(
            parse_args(root_delete, registry_delete, "--staged", "--dry-run")
        )
        self.assertEqual(exit_code, runner.EXIT_OK)
        self.assertEqual(report["missing_sources"], [])
        self.assertEqual(len(report["accounted_source_changes"]), 1)
        accounted = report["accounted_source_changes"][0]
        self.assertEqual(accounted["protection_id"], "REG-DEL-001")
        self.assertEqual(accounted["path"], "pkg/delete_me.py")
        self.assertEqual(accounted["reason"], "source_file_deleted")
        self.assertTrue(accounted["accounted"])
        self.assertEqual(accounted["change_status"], "D")
        self.assertEqual(accounted["change_source"], "git_staged")
        self.assertIn(
            "REG-DEL-001",
            [item["protection_id"] for item in report["selected_protections"]],
        )

        temp_rename = tempfile.TemporaryDirectory()
        self.addCleanup(temp_rename.cleanup)
        root_rename = Path(temp_rename.name)
        entries_rename = [
            make_entry(
                "REG-REN-001",
                source_paths=["pkg/old_name.py", "pkg/new_name.py"],
                test_paths=["tests/test_rename.py"],
            )
        ]
        registry_rename = init_repo(root_rename, entries_rename)
        for relative in ("pkg/old_name.py", "tests/test_rename.py"):
            target = root_rename / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("# tracked fixture\n", encoding="utf-8")
        git(root_rename, "add", ".")
        git(root_rename, "commit", "-m", "fixture")
        git(root_rename, "mv", "pkg/old_name.py", "pkg/new_name.py")

        exit_rename, report_rename = runner.build_report(
            parse_args(root_rename, registry_rename, "--staged", "--dry-run")
        )
        self.assertEqual(exit_rename, runner.EXIT_OK)
        self.assertEqual(report_rename["missing_sources"], [])
        self.assertEqual(len(report_rename["accounted_source_changes"]), 1)
        renamed = report_rename["accounted_source_changes"][0]
        self.assertEqual(renamed["protection_id"], "REG-REN-001")
        self.assertEqual(renamed["path"], "pkg/old_name.py")
        self.assertEqual(renamed["reason"], "source_file_renamed")
        self.assertEqual(renamed["renamed_to"], "pkg/new_name.py")
        self.assertTrue(renamed["accounted"])
        self.assertTrue(renamed["change_status"].startswith("R"))

    def test_git_detection_handles_staged_unstaged_untracked_rename_and_delete(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        entries = [
            make_entry(
                "REG-A-001",
                source_paths=["pkg/a.py", "pkg/b.py"],
                test_paths=["tests/test_a.py"],
            )
        ]
        root, registry = make_repo(temp, entries)

        def git(*args):
            completed = subprocess.run(
                ["git", "-C", str(root), *args],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            return completed.stdout

        git("init")
        git("config", "user.email", "synthetic@example.invalid")
        git("config", "user.name", "Synthetic")
        git("add", ".")
        git("commit", "-m", "fixture")

        (root / "pkg" / "a.py").write_text("# unstaged edit\n", encoding="utf-8")
        (root / "pkg" / "b.py").write_text("# staged edit\n", encoding="utf-8")
        git("add", "pkg/b.py")
        git("mv", "tests/test_a.py", "tests/test_moved.py")
        (root / "pkg" / "untracked.py").write_text("# untracked\n", encoding="utf-8")

        events = runner.collect_git_changes(
            root, staged=True, unstaged=True, untracked=True
        )
        self.assertTrue(
            any(
                event.get("status", "").startswith("R")
                and event["path"] == "tests/test_moved.py"
                and event.get("old_path") == "tests/test_a.py"
                for event in events
            )
        )
        self.assertTrue(
            any(
                event["path"] == "pkg/a.py" and event["change_source"] == "git_unstaged"
                for event in events
            )
        )
        self.assertTrue(
            any(
                event["path"] == "pkg/b.py" and event["change_source"] == "git_staged"
                for event in events
            )
        )
        self.assertTrue(
            any(
                event["path"] == "pkg/untracked.py"
                and event["change_source"] == "git_untracked"
                for event in events
            )
        )

        exit_code, report = runner.build_report(
            parse_args(root, registry, "--base", "HEAD", "--dry-run")
        )
        self.assertEqual(exit_code, runner.EXIT_UNMAPPED_CHANGES)
        self.assertIn(
            "REG-A-001",
            [item["protection_id"] for item in report["selected_protections"]],
        )
        changed_paths = {item["path"] for item in report["changed_files"]}
        self.assertIn("tests/test_a.py", changed_paths)
        self.assertIn("tests/test_moved.py", changed_paths)
        self.assertIn("pkg/untracked.py", changed_paths)
        unmapped_paths = {item["path"] for item in report["unmapped_production_changes"]}
        self.assertIn("pkg/untracked.py", unmapped_paths)
        unmapped_test_paths = {item["path"] for item in report["unmapped_test_changes"]}
        self.assertIn("tests/test_moved.py", unmapped_test_paths)

    def test_cli_json_output_is_machine_readable(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        entries = [make_entry("REG-A-001", source_paths=["pkg/a.py"], test_paths=["tests/test_a.py"])]
        root, registry = make_repo(temp, entries)
        completed = subprocess.run(
            [
                sys.executable,
                str(RUNNER),
                "--root",
                str(root),
                "--registry",
                str(registry),
                "--changed-file",
                "pkg/a.py",
                "--dry-run",
                "--json",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        payload = json.loads(completed.stdout)
        self.assertEqual(payload["schema_version"], runner.SCHEMA_VERSION)
        self.assertTrue(payload["dry_run"])
        self.assertEqual(payload["exit_code"], 0)
        self.assertEqual(
            payload["selected_protections"][0]["protection_id"], "REG-A-001"
        )
        self.assertEqual(payload["tests"][0]["path"], "tests/test_a.py")

    def test_no_selection_criteria_is_a_usage_error(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        entries = [make_entry("REG-A-001")]
        root, registry = make_repo(temp, entries)
        exit_code, report = runner.build_report(
            parse_args(root, registry, "--dry-run")
        )
        self.assertEqual(exit_code, runner.EXIT_USAGE_OR_REGISTRY_ERROR)
        codes = [error["code"] for error in report["registry_errors"]]
        self.assertIn("no_selection_criteria", codes)

    def test_safe_test_execution_reports_pass_and_failure(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        entries = [
            make_entry(
                "REG-PASS-001",
                source_paths=["pkg/pass_source.py"],
                test_paths=["tests/test_reg_pass_001.py"],
                level="L1",
            )
        ]
        root, registry = make_repo(
            temp,
            entries,
            extra_files={
                "tests/__init__.py": "",
                "tests/test_reg_pass_001.py": (
                    "import unittest\n\n"
                    "class PassingTest(unittest.TestCase):\n"
                    "    def test_ok(self):\n"
                    "        self.assertEqual(1, 1)\n"
                ),
            },
        )
        exit_code, report = runner.build_report(
            parse_args(root, registry, "--protection", "REG-PASS-001", "--timeout", "30")
        )
        self.assertEqual(exit_code, runner.EXIT_OK)
        self.assertTrue(report["execution"]["executed"])
        self.assertEqual(report["tests"][0]["status"], "passed")
        self.assertEqual(report["execution"]["tests_passed"], 1)

        temp_fail = tempfile.TemporaryDirectory()
        self.addCleanup(temp_fail.cleanup)
        fail_entries = [
            make_entry(
                "REG-FAIL-001",
                source_paths=["pkg/fail_source.py"],
                test_paths=["tests/test_reg_fail_001.py"],
                level="L1",
            )
        ]
        root_fail, registry_fail = make_repo(
            temp_fail,
            fail_entries,
            extra_files={
                "tests/__init__.py": "",
                "tests/test_reg_fail_001.py": (
                    "import unittest\n\n"
                    "class FailingTest(unittest.TestCase):\n"
                    "    def test_fail(self):\n"
                    "        self.assertEqual(1, 2)\n"
                ),
            },
        )
        exit_code_fail, report_fail = runner.build_report(
            parse_args(root_fail, registry_fail, "--protection", "REG-FAIL-001", "--timeout", "30")
        )
        self.assertEqual(exit_code_fail, runner.EXIT_TEST_OR_ARTIFACT_FAILURE)
        self.assertEqual(report_fail["tests"][0]["status"], "failed")
        self.assertEqual(report_fail["execution"]["tests_failed"], 1)

    def test_complete_coverage_requires_execution_and_verified_status(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        entries = [
            make_entry(
                "REG-COMPLETE-001",
                source_paths=["pkg/complete.py"],
                test_paths=["tests/test_complete.py"],
                level="L1",
                status="verified",
            )
        ]
        root, registry = make_repo(
            temp,
            entries,
            extra_files={
                "tests/__init__.py": "",
                "tests/test_complete.py": (
                    "import unittest\n\n"
                    "class CompleteTest(unittest.TestCase):\n"
                    "    def test_ok(self):\n"
                    "        self.assertTrue(True)\n"
                ),
            },
        )
        exit_code, report = runner.build_report(
            parse_args(root, registry, "--protection", "REG-COMPLETE-001", "--timeout", "30")
        )
        self.assertEqual(exit_code, runner.EXIT_OK)
        self.assertTrue(report["coverage"]["complete"])
        self.assertEqual(report["coverage"]["status"], "complete")
        self.assertTrue(report["coverage"]["test_execution_completed"])
        self.assertEqual(report["coverage"]["tests_passed"], 1)

        exit_dry, dry_report = runner.build_report(
            parse_args(
                root, registry, "--protection", "REG-COMPLETE-001", "--dry-run"
            )
        )
        self.assertEqual(exit_dry, runner.EXIT_OK)
        self.assertFalse(dry_report["coverage"]["complete"])
        self.assertFalse(dry_report["coverage"]["test_execution_completed"])
        self.assertIn("dry_run_selection_only", dry_report["coverage"]["reasons"])
        self.assertEqual(dry_report["coverage"]["status"], "incomplete")
        self.assertTrue(dry_report["coverage"]["selection_succeeded"])

    def test_provisional_deferred_and_unavailable_requirements_are_explicit(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        entries = [
            make_entry(
                "REG-GAP-001",
                source_paths=["pkg/gap.py"],
                test_paths=["tests/test_gap.py"],
                level="L4",
                status="under_investigation",
                fixtures=["fixtures/missing.json"],
            )
        ]
        entries[0].update(
            {
                "provisional": True,
                "coverage_status": "incomplete",
                "acceptance_status": "not_accepted",
            }
        )
        root, registry = make_repo(
            temp,
            entries,
            missing_paths=("fixtures/missing.json",),
        )
        exit_code, report = runner.build_report(
            parse_args(root, registry, "--protection", "REG-GAP-001", "--dry-run")
        )
        self.assertEqual(exit_code, runner.EXIT_TEST_OR_ARTIFACT_FAILURE)
        self.assertEqual(report["provisional_protections"], ["REG-GAP-001"])
        self.assertEqual(report["incomplete_coverage_protections"], ["REG-GAP-001"])
        self.assertEqual(report["not_accepted_protections"], ["REG-GAP-001"])
        self.assertEqual(
            [item["required_validation_level"] for item in report["deferred_validations"]],
            ["L4"],
        )
        self.assertEqual(
            [item["kind"] for item in report["unavailable_validations"]],
            ["missing_fixture"],
        )
        self.assertFalse(report["coverage"]["complete"])
        self.assertIn("provisional_protections_present", report["coverage"]["reasons"])
        self.assertIn("deferred_validation_requirements", report["coverage"]["reasons"])
        self.assertIn("unavailable_validation_requirements", report["coverage"]["reasons"])

        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            runner.print_human(report, exit_code)
        human = stdout.getvalue()
        self.assertIn("Coverage: incomplete (complete=False", human)
        self.assertIn("Provisional protections: REG-GAP-001", human)
        self.assertIn("Incomplete coverage protections: REG-GAP-001", human)
        self.assertIn("Not accepted protections: REG-GAP-001", human)
        self.assertIn("Deferred validation requirements (1):", human)
        self.assertIn("Unavailable validation requirements (1):", human)


if __name__ == "__main__":
    unittest.main()
