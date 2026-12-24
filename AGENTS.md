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

before declaring work complete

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
