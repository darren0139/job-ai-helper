# B2.55.0 Diagnostic Infrastructure

This directory contains architecture documentation, the regression registry, its validator, executable architecture guards, focused diagnostic tests, and the dependency-aware targeted regression runner. All files remain inside `diagnostics/`.

## Executable commands

Run the registry validator with human-readable output (from repository root):

```powershell
python diagnostics/registry/validate_registry.py
```

Run it with JSON output:

```powershell
python diagnostics/registry/validate_registry.py --json
```

Run all executable architecture guards:

```powershell
python diagnostics/guards/architecture_guards.py
python diagnostics/guards/architecture_guards.py --json
python diagnostics/guards/architecture_guards.py --guard registry_integrity
```

Run focused tests by area:

```powershell
python -m unittest diagnostics.tests.test_registry_validator -v
python -m unittest diagnostics.tests.test_targeted_regression_runner -v
python -m unittest diagnostics.tests.test_architecture_guards -v
python -m unittest diagnostics.tests.test_registry_validator diagnostics.tests.test_targeted_regression_runner diagnostics.tests.test_architecture_guards -v
```

Run the targeted regression runner in dry-run mode (human-readable plan):

```powershell
python diagnostics/runners/run_targeted_regression.py --changed-file resume_builder/fitting_provenance.py --dry-run
```

Run it with machine-readable JSON, explicit protection/defect/area selection, or Git change detection:

```powershell
python diagnostics/runners/run_targeted_regression.py --protection REG-R3D-001 --dry-run --json
python diagnostics/runners/run_targeted_regression.py --defect B2.54e-R3d --dry-run
python diagnostics/runners/run_targeted_regression.py --area resume_builder --dry-run
python diagnostics/runners/run_targeted_regression.py --base HEAD --dry-run --json
python diagnostics/runners/run_targeted_regression.py --staged --unstaged --untracked --dry-run
```

### Architecture guards

`diagnostics/guards/architecture_guards.py` provides executable contract guards backed by the registry, validator, runner, and authoritative production modules:

- `registry_integrity` â€” registry validity plus provisional-entry honesty and path discipline.
- `policy_identity_registration` â€” active scorer, scoring edges, JD-scope edges, and extraction-scope migration registration.
- `policy_transition_migration` â€” synthetic unchanged-raw-JD migration behavior, unregistered/changed-JD rejection, and identical-scope scoring-only controls.
- `cache_identity_compatibility` â€” policy manifest completeness, deterministic SHA-256 fingerprinting, and change sensitivity.
- `fitting_provenance_protection` â€” fitting snapshot source/policy identity binding and missing/invalid provenance rejection.
- `execution_path_coverage` â€” every registered source/test path selects its protection through the runner and exists on disk.
- `provisional_lifecycle_registration` â€” provisional application lifecycle/policy migration protection remains honest about incomplete coverage and unaccepted status.
- `readback_fail_closed` â€” missing and incomplete exact document readback is not reported as verified/clean. Reports `skipped` with an explicit reason when optional `python-docx` is unavailable.

Guard exit codes: `0` no failed guards (passed/skipped only), `1` guard failure or unknown guard name.

### Validator exit codes

- `0`: registry is valid.
- `1`: registry validation errors (missing fields, duplicate IDs, missing source/test files, unknown dependencies, dependency cycles, invalid validation status/level).
- `2`: registry file could not be read (usage/IO error).
- `3`: registry file is not valid JSON.

### Runner behavior and exit codes

- Selection inputs: `--changed-file` (repeatable), `--base REF`, `--staged`, `--unstaged`, `--untracked` (`--base` includes untracked unless `--no-untracked`), `--protection`, `--defect`, and `--area` (repeatable).
- Direct selections are expanded transitively through registry `depends_on` edges. Selection reasons are recorded per protection (`changed_source:...`, `changed_test:...`, `dependency_of:...`, `defect_match:...`, `area_match:...`, `explicit_protection`).
- Test paths are deduplicated; shared tests list all associated protections and validation levels.
- `--dry-run` never runs tests and explains planned tests, deferred validation requirements, and selection reasons.
- Without `--dry-run`, safe L0-L3 test modules are run with `python -m unittest <module>` with a per-test timeout; L4/L5 requirements are always reported as deferred/incomplete and never started automatically.
- Renames include both old and new paths; deletions remain mapped to their registered paths.
- Missing required source files are reported in `missing_sources` and block a successful plan (`exit 1`). Explicit Git deletions/renames are separately reported in `accounted_source_changes`; an unaccounted missing source (including an explicit `--changed-file` with no deletion/rename evidence) is never silently accepted.
- Unmapped changes are classified as `production`, `test`, `diagnostic_tooling`, or `documentation`. Unmapped production/test changes are never treated as a successful empty plan.
- Missing test files and optional registry `fixtures` paths are reported explicitly.
- Registry entries may optionally include `fixtures: ["fixtures/example.json"]` (or `{"path": ...}` objects).

Runner exit codes:

- `0`: plan/validation completed (dry-run with no blocking unmapped/missing artifacts).
- `1`: test failure/timeout or missing required test/fixture/source.
- `2`: usage/configuration/registry/Git error (including dependency cycles reported by the validator).
- `3`: unmapped production or test changes present.
- `4`: execution mode completed safe tests but L4/L5 validation requirements remain deferred.
- `5`: criteria yielded no registered protections.

Validation levels: `L0` static/guard, `L1` focused unit, `L2` frozen-fixture/historical replay, `L3` integration, `L4` browser/native acceptance, `L5` full suite.

### Receipt reuse design (deferred)

A future optional `--receipt` mode should reuse a validation result only when the receipt matches source/test/fixture content identities, policy/registry identity, validation level, environment identity, and recorded artifact identities; otherwise it must report the receipt as incompatible/missing and fall back to explicit deferred validation. No receipt persistence or automatic reuse is implemented in this milestone.

## Current files

- `registry/regression_registry.json` â€” regression protection registry; inspect the current JSON for entries and status.
- `registry/validate_registry.py` â€” standard-library-only registry validator.
- `guards/architecture_guards.py` â€” executable architecture guards reusing the registry, validator, runner, and production contracts.
- `runners/run_targeted_regression.py` â€” dependency-aware targeted regression runner/planner.
- `tests/test_registry_validator.py` â€” focused validator tests using disposable fixtures (10 tests).
- `tests/test_targeted_regression_runner.py` â€” focused synthetic runner tests (13 tests).
- `tests/test_architecture_guards.py` â€” focused executable guard tests covering valid behavior, violations, missing evidence, unsupported optional dependencies, and provisional honesty (14 tests).
- `tests_registry_last_run.log`, `tests_runner_last_run.log`, `tests_guards_last_run.log`, `tests_all_last_run.log` â€” captured focused test output.
- `docs/RESUME_OPTIMIZER_ARCHITECTURE.md` â€” architecture baseline.
- `docs/ENGINEERING_FAILURES_AND_LESSONS.md` â€” defect records for the Phase 9E/9F stale-reuse routing defect and the B2.54f canonical-scope policy migration defect.
- `IMPLEMENTATION_PLAN.md` â€” B2.55.0 assignment including documented (not implemented) B2.55.0h lifecycle/migration harness.
- `PROGRESS.md` â€” current handover and results.

## Agent tool selection and acceptance

Use the project Python 3.13 environment. Start with the smallest relevant test,
then plan registered coverage with `--unstaged --dry-run` (include `--staged` and
`--untracked` when relevant). Run the same selection without `--dry-run`.
Exit 3 means unmapped production/test changes; exit 4 means deferred L4/L5;
exit 5 means no protections. Exit 0 does not certify complete coverage or acceptance.
Inspect coverage, skips and verification status. Use
`python diagnostics/guards/architecture_guards.py --strict --json` for required
guard coverage. Validate registry edits with the registry validator.

Existing production validation tools (outside diagnostics):

- `tools/b247a_cross_profile_benchmark.py`: verify frozen packets, then preflight
  native-fit before executing. Known commands:
  `python tools/b247a_cross_profile_benchmark.py verify --packet ".private-replay/frozen-cohort" --allow-additional`
  and `python tools/b247a_cross_profile_benchmark.py preflight --packet ".private-replay/frozen-cohort" --mode native-fit --allow-additional`.
  Check `--help` and subcommand help for execution syntax; preflight is not a run.
  Partial packets establish only the included cases. Check source identity,
  renderer, isolation and network guard before execution.
- `tools/manager_replay_v2.py`: existing manager replay; inspect its help/source
  for current invocation and disposable database requirements.
- `tailoring/resume_quality_inspector_b254e.py`: shared exact-document inspection
  API, not a presumed standalone CLI. Use existing callers and tests.
- `tools/b228_browser_replay.py phase8-acceptance .private-replay/phase8-browser-new`:
  documented automatic Phase 8 browser acceptance; requires Playwright Chromium,
  native renderer and a new output directory. Never click manual verification to
  prove automatic verification.
- Streamlit AppTest: exercise actual caller, widget state, handler and reload;
  use existing integration fixtures rather than inventing parallel state.
- `diagnostics/inspectors/application_lifecycle_inspector.py --db-path <clone-db>
  --workspace-root <clone-root> --app-id <id> --generation-id <id>` reads the
  persisted lifecycle and semantic recovery report without mutating the clone.
  Explicit recovery additionally resolves the current exact source and scope.
- `tools/b2550h_browser_acceptance.py --database <disposable-db> --output
  <new-directory-under-.validation-work> --browser <chromium-executable>
  --app-id 163 --scenario original-stale` runs the real app in a fresh clone.
  `--scenario recovery --fit` reviews and recovers the compatible draft, then
  exercises native fitting, and `recover-only` repeats the recovery portion
  after an independently recorded audit. An explicit `--workspace` accepts a
  previously prepared disposable clone for retries. The `incompatible-fixture`
  subcommand constructs a zero-paid synthetic changed-Base fixture, whose
  browser scenario is `--scenario incompatible`.
  The server asserts effective database and output paths, blocks external
  connections and artifact reads, and reports missing or unbound artifacts.
  Reports, screenshots and traces stay in the explicit disposable output.

Read `docs/ENGINEERING_FAILURES_AND_LESSONS.md` for defect-specific prevention.
Private replay artifacts, logs and backup folders must not be committed.

### Mandatory Skills regression contracts (B3.5g-1c)

The strict architecture guard independently checks minimum source, test, defect and dependency mappings and validation floors for the three Skills protections. Additive mappings are allowed. Intentional contract migrations require explicit review and negative regression coverage. CI runs registry validation and strict guards before existing automated checks on its configured branches. This is not proof of exhaustive runtime caller coverage or native acceptance.

For significant repairs, record root cause, production entry, focused regression, registry mapping, lesson and remaining acceptance evidence before claiming completion. Keep owner-only Quick/Full execution rules unchanged.

- Manual disposable launch and optional database cloning: [Disposable testing](docs/DISPOSABLE_TESTING.md).

### B3.5 promotion preflight

Run `python -B diagnostics/tools/promotion_preflight.py --json` before targeted validation to capture the source inventory snapshot. Then run the targeted runner against all source paths in the report (including untracked source). Supply its executed JSON report and the snapshot using `--validation-report` and `--inventory-snapshot`. Repeat these flags in matched pairs for affected reruns; preflight invalidates older passing modules selected by source changes. Supply `--native-observation` with a saved representative execution readback including current search version, generation and verification IDs, construction/verification counts and selected DOCX/PDF filenames and SHA256s. Full acceptance additionally requires `--native-acceptance` with the current source digest, owner review, acceptance statuses and exact artifact hashes. `--strict` returns 1 for blocked promotion; `--require-full` returns 2 for an interim-eligible result with full acceptance pending. The existing CI workflow additionally runs the focused diagnostic contract tests. Private artifacts are inventoried and never staged by this tool. Interim eligibility requires the owner to review staging lists; native quality acceptance remains separate.

### B3.5 controlled native packing and reinvestment

Run from the disposable source workspace using the project interpreter. Each opt-in fixture requires a new, explicitly named artifact directory. It uses the existing proposal and native rendering authorities and emits an exact artifact/geometry report. These scoped fixtures do not run the representative manager or automatic Phase 8.

```powershell
$env:JOB_AI_B35_NATIVE_HORIZONTAL_DIR = 'tmp/native-horizontal-new'
python -B -m unittest tests.test_b35_native_horizontal_packing -v
Remove-Item Env:JOB_AI_B35_NATIVE_HORIZONTAL_DIR
$env:JOB_AI_B35_NATIVE_VERTICAL_DIR = 'tmp/native-vertical-new'
python -B -m unittest tests.test_b35_native_vertical_packing -v
Remove-Item Env:JOB_AI_B35_NATIVE_VERTICAL_DIR
$env:JOB_AI_B35_NATIVE_REINVEST_DIR = 'tmp/native-reinvestment-new'
python -B -m unittest tests.test_b35_native_reinvestment -v
Remove-Item Env:JOB_AI_B35_NATIVE_REINVEST_DIR
```

The fixtures use different exact documents and should not be aggregated into a cumulative path. The integrated reinvestment fixture independently measures its own recovery and consumption sequence. The registry retains L4 for `REG-B35-PACKING-018`, `REG-B35-VERTICAL-019` and `REG-B35-REINVEST-020`. Use strict guard and targeted plan/execution reports, separately executed native evidence, and the current representative receipt when assessing release readiness. Retain the existing owner-only Quick/Full restriction. For historical readback, `tools/b35_native_space_acceptance.py` verifies the exact saved fields across recognized additive geometry revisions; missing historical restoration bindings remain unknown.

### Committed promotion range

For a committed disposable branch, pin the ancestor baseline SHA and use `promotion_preflight.py --base SHA --inventory-only --json` before targeted execution. Select every source path in that inventory with the existing targeted runner. Pass the same `--base SHA` to final preflight with the matched snapshot and executed report. Committed private artifacts block promotion. Keep reports under `tmp/`. This does not waive native acceptance or current HEAD binding.
