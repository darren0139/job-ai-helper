# B2.54e achievement and Phase 8 validation

## Scope

The shared relationship policy now recognizes list-shaped gameplay scripting claims
within the same project. A shared list can be equivalent, subsumed, or partially
overlapping. Conflicting named engines or publication destinations remain review
candidates. The existing pre-fit selection, actual DOCX audit, native floors and
approval gates remain responsible for selection and acceptance.

Post-joint corrections can reuse the existing bounded density restoration when
joint optimization and density restoration are enabled and an authenticated source
pool is available. The exact restored document must pass the uniqueness audit.
Locked sections and historical artifacts retain their existing protection.

The normal fitting entry point resolves the selected generation and invokes the
shared Phase 8 lifecycle. Receipt reuse requires current application, generation,
snapshot, scoring policy and document identity. A verification failure preserves
the fit and records a recovery reason independently of Best-of.

The original normal-F entry point returned a fitted generation without invoking
the Phase 8 manager. The verification UI invoked it from the explicit button.
The earliest commit found for that normal-F entry point and UI invocation was
`7f73a5e`. The optimizer cache was not required to reproduce the missing call.
An exact current receipt can still require approval review. The approval gate
remains blocked in that case, and the recorded review reasons remain available.

## Coverage audit

| Existing test | Execution and assertions | Gap or protection |
| --- | --- | --- |
| `test_b250c6_achievement_regressions.test_relationships_and_false_positive_controls` | Shared relationship policy on frozen synthetic pairs | Previously lacked the gameplay list wording pair |
| `test_b250c6_achievement_regressions.test_consolidation_checks_all_surviving_bullets_and_readback` | Consolidation and final readback | Guards against restoring retired wording |
| `test_phase9f_prefit_dedupe_v39` | Prepared selection, protected evidence, locks, actual document readback | Same-work detection depends on the relationship policy |
| `test_phase8_auto_verification` | Currentness, changed snapshot, legacy payload and identity checks | Direct currentness tests alone cannot prove automatic invocation |
| `test_phase9f_tailoring_execution.test_normal_fit_automatically_verifies_and_reuses_exact_receipt` | Normal fit entry point, exact receipt and reuse | Covers cold and warm receipt paths without manual verification |
| `test_phase9f_tailoring_execution.test_bestof_failure_preserves_automatic_phase8_receipt` | Best-of failure with an independently saved receipt | Checks lifecycle independence |
| `test_phase9f_tailoring_execution.test_automatic_phase8_failure_preserves_fit_and_reports_recovery_reason` | Automatic verification failure | Fit remains available for recovery |
| `test_phase9f_tailoring_execution.test_current_automatic_receipt_can_require_approval_review` | Current receipt with approval withheld | Separates completed verification from approval eligibility |
| `test_phase9f_tailoring_execution_streamlit.test_fresh_full_uses_normal_generations_without_session_wide_settings_lock` | Streamlit AppTest through generation and fitting | Checks visible comparison and receipt download without a manual verify click |
| `test_b228d6_live_joint` | Existing joint selection and density restoration | Includes rejection of reintroduced duplicates and wrong generation after restoration |

The previous browser replay could click the verification button before checking
currentness. The separate opt-in `phase8-acceptance` mode never clicks it. This
mode uses the existing Streamlit test surface, synthetic saved source sections,
the real native fitter, and the production Phase 8 panel. It verifies the saved
receipt and actual DOCX hash and downloads the verification JSON.

## Reproduce

Run the following from the repository root with the project environment active.

```cmd
python -m unittest tests.test_b250c6_achievement_regressions tests.test_phase9f_prefit_dedupe_v39 tests.test_phase8_auto_verification tests.test_b228d6_live_joint -v
python -m unittest tests.test_phase9f_tailoring_execution.Phase9FTailoringExecutionTests.test_normal_fit_automatically_verifies_and_reuses_exact_receipt tests.test_phase9f_tailoring_execution.Phase9FTailoringExecutionTests.test_bestof_failure_preserves_automatic_phase8_receipt tests.test_phase9f_tailoring_execution.Phase9FTailoringExecutionTests.test_automatic_phase8_failure_preserves_fit_and_reports_recovery_reason -v
python -m unittest tests.test_phase9f_tailoring_execution_streamlit.Phase9FTailoringExecutionStreamlitTests.test_fresh_full_uses_normal_generations_without_session_wide_settings_lock -v
python tools\b228_browser_replay.py phase8-acceptance .private-replay\phase8-browser-new
git diff --check
```

The browser command requires Playwright Chromium and the existing native
renderer. Its output directory must not already exist. Use `--browser` for an
installed compatible executable. Browser artifacts and database stay local.
No paid model calls are needed.

The private supplied-document replay uses the existing actual-document audit and
frozen-source Phase 8 verifier. It is a bounded document correction with native
PDF rendering, not a complete manager or full-cohort replay. Exact source
documents, candidate documents and readback diagnostics remain in the ignored
private replay workspace.
