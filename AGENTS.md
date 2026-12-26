# AGENTS.md

## Test commands

On Windows, use `run_tests_quick` while iterating and `run_tests`
before declaring work complete.

On Linux, macOS, WSL, or GitHub Actions, use
`python scripts/run_project_checks.py --mode quick` while iterating and
`python scripts/run_project_checks.py --mode full` for the final checkpoint.

## Repository

This is the Job AI Helper Streamlit repository. Python 3.13 is the
supported development and CI version.


### Testing scope and efficiency


- Do not run the full project regression suite after every incremental change.
- Run targeted unit and integration tests for the affected modules.
- Use the existing disposable browser harness for actual UI acceptance testing.
- Capture complete test output to a local log to prevent truncated failure summaries.
- If a test fails, investigate and rerun the affected test or module first.
- Run the full regression suite only once at the final milestone checkpoint, after implementation and focused validation are complete.
- Do not repeatedly run the full suite for cosmetic UI changes.
- Preserve zero paid API calls and zero production database writes.



The runner compiles repository Python files, executes configured zero-cost
smoke checks, and runs focused or complete unittest suites.

## Required engineering behavior

- Diagnose whether a failure is a production defect or an outdated test.
- Do not weaken assertions merely to obtain a green test result.
- Prefer production version constants over duplicated hard-coded version
  strings in tests.
- Run the smallest relevant test first
- Keep deterministic scoring and candidate fingerprint behavior stable
  unless the task explicitly changes their versions.
- Do not make model or embedding calls during unit/smoke tests.
- Do not commit or push unless the user explicitly requests it.
- Summarize every modified file and the test commands executed.

## Files and data that must not be edited

Do not modify or commit:

- `.venv/`
- `__pycache__/`
- `*.bak.*`
- local SQLite/database files
- generated résumé outputs
- downloaded debug bundles
- temporary Streamlit output
- secret or `.env` files

## Current workflow

GitHub Actions runs the full cross-platform Python runner on Ubuntu and
Windows, followed by the existing Streamlit startup health check.

### Browser harness reporting

- Automated browser tests must provide visible console progress, including the current scenario, application, execution stage and elapsed time.
- Print a final PASS, FAIL or BLOCKED summary with the exit code, total duration, assertion results and artifact locations.
- Preserve detailed validation reports and screenshots in disposable workspaces.
- Do not silently exit without reporting the test outcome.
- Distinguish synthetic, controlled and representative native tests.
- Reuse existing validation artifacts when sufficient rather than repeating expensive tests.

## Mandatory task workflow (B2.55.0d)

1. Inspect Git status, task scope, existing production entry points and relevant
   lessons in `diagnostics/docs/ENGINEERING_FAILURES_AND_LESSONS.md`. For optimizer
   work also read the relevant sections of `B254e_Achievement_and_Phase8_Validation.md`.
2. Discover existing tools using `diagnostics/README.md` before writing a new
   harness. Reproduce the defect and identify the failing production decision.
3. Implement the requested behavior through existing authorities; do not substitute
   diagnostic output, safeguards or documentation for the actual improvement.
4. Plan targeted coverage using `python diagnostics/runners/run_targeted_regression.py --unstaged --dry-run`.
   Include staged/new files or explicit `--changed-file` paths when applicable.
   Investigate unmapped production/test paths; register appropriate protections or
   explain the gap and run explicit focused tests. Never hide changes to get exit 0.
5. Execute the selected regression plan without `--dry-run`. Run the registry
   validator after registry edits and architecture guards for policy, cache,
   provenance, readback or lifecycle changes. Use `--strict` for required guard
   acceptance; skipped guards are not verified. Inspect coverage and deferred
   requirements even when the runner exits 0.
6. Exercise the actual changed entry point. For UI changes use AppTest and the
   existing disposable browser harness as appropriate; for optimizer changes use
   frozen native benchmarks and exact-document inspection. A preflight, mock,
   saved readback or visible button is not an executed end-to-end workflow.
7. Record commands, exit codes, assertion results, artifact identities, limitations
   and remaining acceptance work. Update relevant registry/lessons records when
   a significant defect is confirmed. Run full regression at the final checkpoint.

## Optimizer and lifecycle acceptance contracts

- Reuse the existing B2.43 quality, relationship, technology admission, native
  fitter, exact-document inspector and Phase 8 authorities. No parallel scorer
  or semantic engine without explicit scope approval and evidence of need.
- Preserve authenticated sources, distinct achievements, section locks, current
  requirement eligibility and stronger historical drafts. Do not fabricate
  provenance or silently upgrade historical receipts.
- Compare incoming evidence with the actual surviving set. Similarity is not
  directional subsumption; broad facet overlap alone is not deletion authority.
  Preserve distinct methods, outcomes, context and stronger evidence.
- Raw Skills/bullet/category counts, page fill and unchanged Job Match alone are
  not quality gains. Measure horizontal/vertical geometry from native renders and
  demonstrate meaningful reinvestment using existing whole-resume quality gates.
- Freeze Base, JD, profile, policy, settings and candidate identities. Distinguish
  Legacy from adaptive restoration and verify that the intended path executed.
  Do not force a candidate or change settings silently to manufacture success.
- Retain bounded candidate decisions and exact DOCX/PDF identities; report missing
  metrics, timeouts, incomplete search and unavailable artifacts explicitly.
- Test automatic Phase 8 without manually triggering verification; distinguish
  receipt currentness, approval readiness and historical promotion.
- Test stale lifecycle recovery through real callers and authoritative constructors;
  preserve exact JD/source checks and explicit confirmation.

## Completion and handoff

Report separately: implementation, focused regression, integration, native/browser
acceptance, and full CI/release readiness. Use PASS, FAIL, BLOCKED, NOT RUN or
PARTIAL with evidence and scope for each. Never promote a bounded component pass
into overall acceptance. State whether the requested production behavior actually
executed and improved. Keep unrelated changes and private artifacts out of staging;
never commit or push without explicit permission. If blocked, state the exact
missing prerequisite and next command rather than creating another framework.
