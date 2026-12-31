# B2.55.0 — Permanent Engineering Knowledge and Diagnostic Infrastructure

## Mission

Build permanent, maintainable diagnostic and regression-protection infrastructure for Job-AI-Helper. The objective is a continuous engineering improvement cycle: investigate issues → understand root causes → document lessons → register defects → create executable protections → select relevant tests → validate corrections → prevent recurrence.

Documentation and executable tooling develop together. Do not spend the entire assignment documenting history without implementing useful tools.

## Ownership boundary

All created or modified files must remain inside `diagnostics/`.

Do not modify production optimizer modules, database managers, existing production tests, root `AGENTS.md`, workflows, repository configuration, other worktrees, databases, or résumé artifacts. Do not switch branches, pull, merge, rebase, reset, stage, commit, or push. Do not revert another agent's changes. Do not call paid providers, bypass sandbox restrictions, run full optimizer campaigns, or automatically run the entire regression suite.

If integration requires changes outside `diagnostics/`, document the proposal and defer implementation for review.

## Environment baseline

- Repository: `C:\Users\Admin\Documents\GitHub\Job-AI-Helper`
- Branch: `feat/resume-optimizer-cache`
- Known production checkpoint: `4886f1197c8b06ea756f9a7697718dcdbe0cc73c`
- HEAD may advance due to independent work; verify before relying on it.
- Codex independently implements B2.54e-R3d quality-aware reduction search; do not interfere.
- Initial file-writing smoke test succeeded; `diagnostics/README.md` exists.

## Deliverables

1. Persistent implementation plan and progress handover (`IMPLEMENTATION_PLAN.md`, `PROGRESS.md`).
2. Architecture and engineering knowledge docs:
   - `docs/RESUME_OPTIMIZER_ARCHITECTURE.md`
   - `docs/RESUME_CONTENT_QUALITY_POLICY.md`
   - `docs/RESUME_SPACE_OPTIMIZATION.md`
   - `docs/ENGINEERING_FAILURES_AND_LESSONS.md`
   - `docs/REGRESSION_PROTECTION_MATRIX.md` (generated/maintained from registry)
3. Structured registry: `registry/regression_registry.json`.
4. Lightweight executable guards in `guards/` plus focused guard tests.
5. Dependency-aware targeted regression runner: `runners/run_targeted_regression.py`, supporting explicit files, Git comparison base, staged/unstaged/untracked/rename/delete changes, architecture areas, defect IDs, dry-run, direct+transitive dependency expansion, cycle handling, deduplication, human/JSON output, selection reasons, missing test/fixture/unknown-change reporting, meaningful exit codes, validation levels L0–L5 without automatically running expensive L4/L5, and optional validation-receipt reuse design.
6. Focused tests for the runner and guards.
7. Proposal for later CI/agent enforcement (B2.55.0d) without touching root files.
8. Inventory and plan for unified quality inspector (B2.55.0e), cache correctness inspector (B2.55.0f), and unified application diagnostics/UI inspection (B2.55.0g); implement viable thin read-only adapters.

## Priority knowledge work

- Actual execution paths: JD extraction/canonical requirements; requirement classification; evidence recognition/linking; Job Match and Required/Core scoring; project/achievement ranking; Skills admission/ranking; whole-résumé marginal contribution; project portfolio selection; coarse and exact-boundary fitting reduction; local refinement; horizontal/vertical restoration; joint space reinvestment; native rendering/one-page verification; historical incumbent comparison; automatic Phase 8 verification; policy identities/cache compatibility.
- Content quality treatment: exact duplicates; semantic redundancy; partial overlap; collective redundancy; repeated context; cross-project/section redundancy; declared Skills vs demonstrated activity; JD relevance; corroboration; technical depth; recency; project complementarity; whole-résumé marginal contribution. Separate authoritative scoring, selection utility, and quality safeguards.
- Space optimization: horizontal Skills utilization/actual rendered width/category headings; vertical body height; physical whitespace vs usable body space; margins, paragraph spacing, source-template spacing; estimated vs actual layout cost; reduction/restoration/reinvestment; native rendering requirements; budgets/termination. Explain why maximizing Skills count or minimizing whitespace need not maximize quality.
- Classify each mechanism: implemented and verified; implemented partially verified; awaiting native acceptance; proposed; superseded; unknown.

## Defect records and provenance

Create `ENGINEERING_FAILURES_AND_LESSONS.md` using stable IDs. Each record distinguishes confirmed facts from hypotheses and covers symptom, affected workflows, root cause, contributing weaknesses, failed safeguards/tests, earlier corrections, misleading indicators, current correction, protections, fixtures, validation level, limitations, source/Git evidence, and general lesson.

Prioritize evidence-backed investigation of the 20 defect families listed in the assignment: achievement redundancy; repeated project-header context; Skills category/alias issues; authenticated Skills restoration exclusion; generic Skills displacing concrete evidence; declared Skills cancelling demonstrated activity; local quality improving whole-résumé regression; template spacing overwritten; exact payload truncation in diagnostics; incomplete readback producing false clean uniqueness; Phase 8 missing/interrupted; browser timeout mistaken for acceptance; receipt/policy mismatch; cache reuse across incompatible policies; JD/taxonomy/compound-requirement regressions; stale/unrealistic fixtures; cross-application regressions; incomplete quality context in fitting; incomplete early-stage candidate comparison; search-budget exhaustion mistaken for proof.

Known B2.54e-R3d finding from RC3 audit at `4886f11`: coarse/exact fitting select cumulative reduction paths using protection tiers and loss estimates; B2.43 whole-résumé comparison is used by local refinement but not earlier alternatives; fallback may use cumulative path; safeguards reject regressions but cannot recover unexplored alternatives. Register as under correction and do not modify production fitter.

Use read-only Git (`log`, `--all`, `show`, `diff`, `blame`, `log -p/-S/-G`, `merge-base`). Check shallow history. Record full SHA, subject, date, evidence. Do not infer introduction from discovery commit or blame. Confidence labels: behaviorally confirmed, source-confirmed, suspected, unknown. Do not run bisect in the active worktree. Do not include private database/résumé contents or personal data in tracked files.

Representative application matrix: App 23 contextual scoring; 26 Skills/authenticated PostgreSQL/horizontal restoration (Keith's DB); 158 testing requirement recognition; 160 Tailoring Base reconfirmation/scope changes; 161 lifecycle/evidence compatibility; 162 historical protection/distinct achievements/joint optimization/exact payload reconstruction (Admin DB); 163 conceptual redundancy/project complementarity/space restoration/quality-aware fitting (Admin DB). Never merge DBs or assume IDs identify same profile across DBs. Track fixture availability/compatibility separately.

## Registry, guards, runner

Registry connects defect IDs, production modules, execution paths, policy identities, dependents, exact tests, fixtures, required validation levels, limitations, docs, Git provenance, and separate defect/test/fixture/acceptance statuses. A unit test does not imply native acceptance.

Guards should protect important architectural invariants (policy identity registration, cache identity compatibility, stale test mappings, execution-path coverage, invalid registry entries, missing referenced tests, incomplete readback treated as verified, missing provenance) by reusing authoritative mechanisms where possible. Do not duplicate production algorithms or add brittle source-text guards merely to inflate count.

Runner must never silently turn unknown changes into a successful empty plan. L0 static/guard; L1 focused unit; L2 frozen-fixture/historical replay; L3 integration; L4 browser/native acceptance; L5 full suite. Expensive L4/L5 are reported as deferred/incomplete, not automatically run. Optional receipt reuse must include source/test/fixture/policy/environment/artifact identities and never reuse incompatible results.

## Inspector milestones

- Unified résumé quality inspector: inventory existing mechanisms; thin read-only adapters reusing authoritative functions; expose generation identity, compatibility, composition, redundancy, activity/marginal contribution, depth, corroboration, recency, Skills decisions, geometry, incumbent comparison, acceptance, provenance/currentness. Do not create an independent quality score.
- Cache correctness inspector: document ownership, artifact types, identity inputs, policy versions, invalidation, compatibility, misses/reuse limits, stale risks; distinguish exact reuse, incompatible historical entries, missing/invalid entries, unevaluated candidates, and non-meaningful optimization hits. Do not change production cache.
- Unified application diagnostics/UI inspection: plan/implement shared read-only interface supporting application/profile identity, generation, original/canonical JD, requirement scoring, project/achievement contribution, Skills admission/exclusion, ranking/rejections, quality/geometry/cache/policy/Phase 8/historical status, stale/missing data, JSON/CSV. Reuse existing readers/exporters; bounded browser adapter only if viable; never trigger Generate & Fit or paid calls; avoid exposing private data.

## Engineering principles

Prefer authoritative mechanisms over duplicated logic. Separate observation from assumption; local from whole-system improvement; search limitation from safeguard failure; historical evidence from current-policy acceptance; isolated tests from production-path validation. Do not force application-specific winners, treat Skills count as quality, whitespace alone as defect, incomplete inspection as clean, interrupted browser runs as success, or passing tests as proof of unexercised behavior. Record systemic lessons.

## B2.55.0h — Application Lifecycle and Policy Migration Regression Harness

Status: **documented, not implemented**. This future harness must exercise
historical applications through real caller and backend recovery paths, not
mocked previews or single-scope unit fixtures.

Required lifecycle validation contracts:

- Historical applications remain loadable and recoverable after canonical
  extraction and policy-version changes.
- Unchanged raw JD text with changed canonical requirement scope is recognized
  as an extraction-scope migration, not a scoring-only transition.
- Source authentication binds recovery to the original immutable source and
  exact JD evidence.
- Explicit confirmation is required before transitioning the selected Base.
- Source Sync updates the authoritative source/JD linkage without silently
  discarding historical evidence.
- Recheck Policy evaluates current scoring-policy freshness and compatibility.
- Change Tailoring Base follows the guarded reconfirmation route and refuses
  identical-scope mismatches outside an exact migration.
- Historical preservation keeps prior drafts, receipts, and selected sources
  recoverable and attributable.
- Downstream generation eligibility is verified after recovery, including
  automatic Phase 8/verification routing where applicable.
- Acceptance distinguishes focused synthetic fixtures from real caller-level
  regression coverage, CI, and manual/browser acceptance.

The provisional registry entry `REG-APP-LIFECYCLE-MIGRATION-006` tracks this
area as incomplete coverage and not accepted until the harness is implemented
and exercised.

## Checkpoints and final validation

Run focused tests for diagnostic infrastructure only; do not automatically run the whole regression suite. Verify all created/modified files are inside `diagnostics/`. Update `PROGRESS.md` after meaningful tasks and before finishing. Record HEAD, files, mechanisms documented, defects registered, provenance, guards, runner capabilities/examples, tests/results, missing fixtures, unmapped dependencies, limitations, deferred integrations, and next milestone.

Stop at a reviewable checkpoint. Do not commit or push.
