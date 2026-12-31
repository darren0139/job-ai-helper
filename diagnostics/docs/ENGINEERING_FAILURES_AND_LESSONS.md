# Engineering Failures and Lessons

Defect records use stable IDs and distinguish confirmed facts, implemented
corrections, pending coverage, and pending acceptance. Records are limited to
information available from repository files and Git at review HEAD
`f41cfcae9bdbf77972b7cc7936e7c0dce39ea6a1`.

## B2.29e-STALE-REUSE-RECOVERY-ROUTING â€” Phase 9E/9F stale Reuse Unchanged recovery caller gate

**Reported by:** Codex.

**Status:** Correction implemented in the current uncommitted worktree; committed
caller-level regression coverage and manual/browser acceptance are pending.

### Symptom and affected workflow

A Phase 9E decision with an active stale scope and a `reuse_unchanged`
recommendation can have changed canonical scope while the exact linked raw JD
text is unchanged. That saved decision can lack an active Phase 9F-D execution
state. In that case the Phase 9E blueprint selection UI did not render the
existing guarded same-Base reconfirmation preview and fell back to the generic
blocked view.

### Root cause

`render_phase9e_blueprint_selection()` in
`tailoring/phase9e_blueprint_selection_ui.py` added its own eligibility gate
before calling `render_transition_preview()`:

```python
generation_context.get("status") == "stale"
and isinstance(current, dict)
and phase9f_d_execution_state(current) is not None
```

The backend reconfirmation path and `render_transition_preview()` already enforce
the real guards: version, active scope, stale scope, unchanged exact JD text, and
explicit operator confirmation. A fitted generation or current Phase 8 receipt
is not required for that guarded recovery flow. The extra UI caller predicate
therefore suppressed a valid recovery route when no Phase 9F-D execution state
existed. This was UI routing, not a failure of the B2.29e backend.

### Implemented correction

The worktree change in `tailoring/phase9e_blueprint_selection_ui.py` removes the
`phase9f_d_execution_state(current) is not None` caller gate, so any stale active
decision reaches the existing guarded transition preview while generation and
approval remain blocked. The preview keeps its own scope, JD, version, and
confirmation safeguards. The backend continues to preserve the selected
immutable source and historical drafts/receipts.

### Pending coverage and acceptance

- Committed caller-level regression coverage is pending. An uncommitted
  worktree test
  (`tests.test_b229e_same_base_reconfirmation.StaleReuseUnchangedCallerTests.test_stale_reuse_unchanged_without_execution_reaches_guarded_recovery`)
  is present alongside the correction and exercises the actual UI caller with
  a fake Streamlit object, but it is not part of HEAD `f41cfca` and was not
  independently validated in this checkpoint.
- Manual/browser acceptance of the stale Reuse Unchanged recovery route without
  an execution state remains pending. No production database write, browser
  campaign, or paid provider call was performed for this record.
- The separate f41cfca frozen-source Phase 8 reuse correction is not the
  correction for this defect; see the registry limitations for
  `REG-BASE-PHASE8-002`.

### General lesson

Test the real caller routing predicate. Backend guard tests and next-action copy
assertions can both pass while an additional UI caller gate suppresses the
recovery entry point.

## B2.54f-CANONICAL-SCOPE-POLICY-MIGRATION â€” B2.54f canonical JD scope migration rejected as non-identical

**Reported by:** Codex.

**Status:** Correction is present in the current uncommitted worktree; committed
caller-level regression coverage, CI validation, and manual acceptance are
pending. This is a confirmed recovery defect separate from the Phase 9E/9F
stale-reuse routing defect above.

### Symptom and affected workflow

After B2.54f canonical JD extraction changed the canonical requirement scope,
historical applications could have unchanged raw JD text but a changed canonical
requirement scope. Their recovery flow became inaccessible:

- The policy transition classifier treated the extraction-scope migration as a
  scoring-only policy transition.
- The identical-scope guard then rejected reconfirmation for the historical
  application.
- Generation and fitting remained blocked even though component tests passed.

### Root cause

The classifier did not recognize the registered B2.54f extraction-scope
migration as a distinct migration class. Because the raw JD text was unchanged,
the transition was reduced to a scoring-policy path; the identical-scope guard
therefore required canonical scope identity that no longer held. The recovery
route could not be entered from the real caller path.

### Why previous tests missed it

- Earlier caller tests mocked the actual preview, so they did not exercise
  the real transition classification and reconfirmation routing together.
- Same-scope backend fixtures tested identical-scope policy changes but never
  exercised an unchanged raw JD with a changed canonical requirement scope.
- Passing component tests did not cover the integrated application lifecycle
  from historical application through confirmation, policy transition, and
  downstream generation/fitting eligibility.

### Implemented correction and pending work

The current uncommitted worktree contains the transition-classifier and policy
registry changes together with related test edits. Those edits are preserved by
Codex ownership and were not modified or independently validated in this
checkpoint. Pending work includes committing the correction, exercising real
caller-level recovery coverage, CI validation, and manual application-lifecycle
acceptance. The provisional registry entry
`REG-APP-LIFECYCLE-MIGRATION-006` marks coverage as incomplete and acceptance
as not accepted until that work is complete.

### General lesson

Policy migration fixtures must include the migration case itself: unchanged
raw JD with changed canonical scope, driven through the real caller and
reconfirmation route, with downstream generation/fitting eligibility asserted.
Mocked preview tests and same-scope fixtures can all pass while an entire
recovery workflow remains inaccessible.

## B2.55.0d follow-up â€” reusable lessons from the validation history

Source: `B254e_Achievement_and_Phase8_Validation.md`, sections named below.
Earlier records above describe their original review checkpoint, not current status.
The later integrated historical extraction regression demonstrates bounded AppTest
recovery; production generation/fitting and release acceptance are separate.

| Defect / source section | Confirmed finding | Prevention and protection |
| --- | --- | --- |
| R3d bounded reduction alternatives | Local ranking tests missed single cumulative coarse/boundary path. | Exercise actual fitter entry and competing states; `test_phase6c_bounded_fitting`, `test_b254e_r3_quality_reduction`. |
| Consolidated optimizer acceptance / R3e correction | Controlled 71-Skill R3d lost two distinct achievements; same-policy evidence fell 80 to 67. Earlier claim that CI achievement survived was superseded by exact readback. | Compare exact documents, preserve distinct evidence, use B2.43 and inspector; retain candidate decisions. Do not promote R3d. |
| R3e technology-first reconciliation | Raw count rewarded padding; generic capability declarations repeated demonstrated activity. | Source-backed admission, no raw count reward, optional Technical Skills; test actual selection and restoration. |
| B2a/B3 bounded comparison | Legacy admission left stale restoration keys; six probes reopened old pool. Corrected replay retained 13 achievements and 29 Skills with zero restoration probes. | Rebuild receipt from current admission; test actual shortlist and fitter; this Legacy pass does not prove adaptive packing. |
| App 26 PostgreSQL admission | Historical density none, locks and missing adaptive metadata prevented restoration. | Verify actual invocation and path execution before attributing failure to ranking. |
| R3e geometry probes | Four vs five categories saved no line; removing three generic declarations also saved no line. | Measure native geometry, not counts or assumed space recovery. |
| R3d provenance / exact readback | Missing candidate artifacts prevent identifying whether a better candidate was omitted, screened or misranked. | Keep bounded candidate identities, actions, vectors and render receipts; label unknowns. |
| B2.54f scope migration / B2.1d | Same raw JD can acquire new canonical scope; manually edited fixture fingerprints failed authentication correctly. | Use authoritative historical constructors, registered migration, actual caller and explicit confirmation; `test_b21d_integrated_lifecycle_regression`. |
| B2.54e-R1 readback | Tabless headings could produce false clean zero-project audit. | Fail closed on incomplete readback; `test_resume_quality_inspector_b254e`. |
| RC1/RC2 CI stabilization | Stale policy pins, category expectations and stub DOCX content caused failures. | Diagnose fixture vs production; import version constants and render matching content; do not weaken freshness or readback checks. |
| Automatic Phase 8 coverage audit | Manual verification can mask missing automatic invocation. | Assert receipt before any manual click; test normal fit and Best-of failure independence. |
| App 163 scoring compatibility | Historical and current scores used different canonical scopes/policies. | Compare same exact document/JD/profile/policy; preserve historical identity. |

### Remaining limits

The supplied history does not establish general conceptual redundancy, complete
portfolio search, adaptive horizontal/vertical reinvestment or uninterrupted
production Generate & Fit acceptance. The corrected Legacy replay is equivalent
under B2.43, not demonstrated optimization. Broad claim facets and lexical overlap
are observations, not sufficient deletion proof. Preserve stronger incoming evidence
and distinct context; require focused actual-path tests for each new relation rule.

For future defects record: stable ID, symptom, exact reproduction, confirmed root
cause (or hypothesis), why prior tests missed it, authoritative correction,
regression mapping, execution level, evidence and outstanding acceptance. Avoid
copying private rÃ©sumÃ© text, raw JD, secrets or database records into this ledger.

## B2.54e-R3e-B2a â€” stale uniqueness fixture and historical receipt registration

At checkpoint `25209db`, the achievement relationship policy advanced from v7
to v8. The prior CI run failed on Windows and Ubuntu in
`RecognitionTests.test_v6_receipt_is_not_current_under_v7`. The single test was
reproduced locally (exit 1). Its fixture derived the purported stale version by
replacing `relationships-v7` in the active uniqueness version string. On v8 the
replacement had no effect, so the fixture supplied a current receipt for the
same exact document bytes. `receipt_policy_is_current()` correctly returned
true for that input. The production currentness equality and document hash
checks require no relaxation.

The same version transition exposed a separate historical inspection gap.
`SUPPORTED_RECEIPT_VERSIONS` in `phase9f_prefit_dedupe_v39.py` retained v1-v6
and the active v8 pre-fit receipt, omitting historical v7. An exact DOCX
readback of a v7 removal receipt reproduced `unavailable` before the fix.
Historical pre-fit inspection now explicitly recognizes v7 and still checks
the actual DOCX for the removed wording. It does not change the uniqueness
receipt's active policy identity or make stale Phase 8 receipts current.

The regression now supplies literal historical v6 and v7 uniqueness identities,
asserts each fixture differs from the production version, rejects both with the
same digest, and accepts the active identity. The historical pre-fit readback
test separately verifies a v7 removal and detects its reappearance in the DOCX.
Existing cache identity tests continue to bind the current production constants.

`REG-B2A-007` originally selected seven redundancy modules
but had no dependency on `REG-UNIQUENESS-003` or `REG-BASE-PHASE8-002`, leaving
the failing receipt test outside the change-based plan. These dependency edges
now include the uniqueness, automatic Phase 8, and snapshot protections. The
prefit receipt source and historical readback, exact-document, and relationship
cache tests are mapped to `REG-UNIQUENESS-003`. The explicit B2a source-change
dry-run selected 17 unique modules, including the failing module, with no
unmapped changes; the registry validator passed.

Never synthesize a stale receipt by an unchecked substitution in
the active version string. Use explicit known historical identifiers, assert
fixture inequality and retain a current-version positive control. When a
relationship policy changes, update historical inspection registrations and
run the linked uniqueness/currentness, cache-identity and Phase 8 protections.
Historical inspectability and active approval currentness are distinct contracts.

Local validation used Windows `.venv` with Python 3.14.4. The supported CI
runtime is Python 3.13. The renamed historical uniqueness test and v7 exact-readback control passed
(2 tests), the complete `tests.test_b250c6_achievement_regressions` module passed
(24 tests), and the ten-module receipt, historical review, relationship cache,
document scoring, Phase 8 freshness, migration and redundancy run passed
(100 tests). Captured logs are under `.validation-work/r3e-ci-*`.
`architecture_guards.py --strict --json` passed all eight guards with zero
skips. Three separate automatic Phase 8 caller tests passed, including cache
reuse and Best-of failure independence. The corrected explicit B2a/receipt
targeted plan executed all 17 selected modules with exit 0, zero failures and
zero deferred tests. Registry verification status remains partially verified
for the four protections because native lifecycle acceptance is still pending.
No paid model calls, production database writes, commit or push occurred.
Remote Windows/Ubuntu CI confirmation remains pending.

The concurrently running Windows `run_tests_quick.bat` started before the
receipt amendment and imported the old test before the correction. It completed
43 zero-cost smoke checks and 1,013 unit tests, with the original stale-fixture
failure as its only failure (exit 1, `.validation-work/r3e-run-tests-quick.log`).
The post-repair individual, complete affected module, neighboring modules, and
expanded targeted plan above verified the corrected source. A fresh complete
quick or full-suite run after this correction has not been claimed.

Commands and logs for the priority repair (from the repository root, using
`.venv/Scripts/python.exe`, `PYTHONDONTWRITEBYTECODE=1`, and local-only model-cost
metadata):

| Command or focused selection | Result / captured log |
| --- | --- |
| `-m unittest tests.test_b250c6_achievement_regressions.RecognitionTests.test_v6_receipt_is_not_current_under_v7` | Reproduced exit 1, `r3e-ci-receipt-repro.log` |
| `-m unittest tests.test_b250c6_achievement_regressions.RecognitionTests.test_historical_uniqueness_receipts_are_not_current tests.test_phase9f_prefit_dedupe_v39.PrefitDedupeTests.test_readback_distinguishes_a_duplicate_from_verified_removal` | Historical inspection defect reproduced, then both passed, `r3e-ci-historical-repro.log` / `r3e-ci-receipt-fixed.log` |
| `-m unittest tests.test_b250c6_achievement_regressions` | 24 passed, `r3e-ci-achievement-module.log` |
| `-m unittest tests.test_phase9f_prefit_dedupe_v39 tests.test_phase9f_v39_colored_final_review tests.test_evidence_relationships_b252c2 tests.test_document_grounded_analysis tests.test_phase8_auto_verification tests.test_v312a17_phase8_freshness tests.test_v312b215c_policy_transition tests.test_phase9f_bullet_redundancy tests.test_b254e_conceptual_redundancy tests.test_evidence_redundancy_audit_b239a` | 100 passed, `r3e-ci-receipt-neighbors.log` |
| `-m unittest -v tests.test_phase9f_tailoring_execution.Phase9FTailoringExecutionTests.test_normal_fit_automatically_verifies_and_reuses_exact_receipt tests.test_phase9f_tailoring_execution.Phase9FTailoringExecutionTests.test_bestof_failure_preserves_automatic_phase8_receipt tests.test_phase9f_tailoring_execution.Phase9FTailoringExecutionTests.test_automatic_phase8_failure_preserves_fit_and_reports_recovery_reason` | 3 passed, `r3e-ci-phase8-real-caller.log` |
| `diagnostics/runners/run_targeted_regression.py --changed-file tailoring/phase9f_bullet_redundancy.py --dry-run` | Before mapping, 7 modules excluded the receipt regression, `r3e-ci-registry-before.log` |
| `diagnostics/runners/run_targeted_regression.py --changed-file tailoring/phase9f_bullet_redundancy.py --changed-file tailoring/phase9f_prefit_dedupe_v39.py --changed-file tests/test_b250c6_achievement_regressions.py --changed-file tests/test_phase9f_prefit_dedupe_v39.py --dry-run` | After mapping, 17 modules selected, `r3e-ci-registry-after.log` |
| Same selection without `--dry-run`, with `--timeout 900 --json` | 17 modules passed, exit 0, `r3e-ci-targeted-execution.json` |
| `diagnostics/registry/validate_registry.py` and `diagnostics/guards/architecture_guards.py --strict --json` | Registry valid and 8 guards passed, `r3e-ci-guards.json` |

## B2.55.0h â€” normal-generation semantic recovery

**Status:** Implemented, with lifecycle acceptance provisional until the complete
browser and native verification record is recorded.

The original App 163 fixture (generation `a57a00fbd7894de5b3cde02183275500`,
execution `3ee1b25acfaa4b0d50425275ea874b8c`) was inspected read-only and
reproduced through actual Streamlit and Playwright on a clone. Five identity
fields differed while the frozen evidence snapshot agreed. The stored
historical Phase 9E decision contains 10 canonical requirements and the current
decision contains 32. The registered v1.0.3 to v1.0.4 extraction transition
reproduces those rows against the unchanged raw JD, so the 22 added IDs do not
prove the employer changed the posting. Both bindings identify the same
immutable Base bytes and frozen profile. Evidence item 6 entered the selected
Phase 9A set, but both confirmed Full executions permit the same complete
21-row frozen evidence pool.

App 163's historical generation stage hashes no longer describe its saved
post-fit caller payload. The independently matching historical fitting-input
snapshot authenticates that payload. Rebuilding the candidate source pool and
joining it through the existing mutually unique project-title authority
established 12 generated project achievements and 20 Skills with zero claim
review risks under the permitted current evidence. An initial source check
missed two exact Library bullets because the current candidate structure stores
Base and Library bullets separately while the lineage reader expects evidence
records. The correction exposes actual source records only after resolving
project ownership. Missing fitted files remain a separate condition requiring
fresh native fit and document verification.

The explicit recovery action revalidates the current D/Phase 9E/source context,
rechecks compatibility under a write transaction, inserts a deterministic new
normal generation and lineage event atomically, and leaves all historical
rows and receipts intact. The fresh draft has no fit or Phase 8 receipt. A
matching snapshot hash alone does not authorize recovery. Real changed-Base
fixture coverage blocks reuse, and normal fit publication checks the current
execution before returning or starting automatic Phase 8.

Prevention rule: compare authenticated underlying inputs, distinguish
policy-dependent selection from permitted evidence, and use original stage or
fitter-input content fingerprints plus current claim grounding. Treat missing
historical requirements and missing output files as unknown or unavailable.
Exercise explicit recovery, reload, and fresh fit through real Streamlit.

Recorded initial live evidence: `.validation-work/h2b-original-browser`
(original blocked state), `.validation-work/h2b-recovery-browser-retry`
(compatible inspection and source/draft audit), and
`.validation-work/h2b-incompatible-browser` (synthetic changed Base rejection).
The first recovery attempt was blocked by Playwright's checkbox pointer hit
area, not by a production recovery decision. The harness uses the existing
keyboard-focus/Space interaction for the explicit confirmation retry.

## B3 â€” acceptance integrity and computational efficiency

- Automatic final Phase 8 must use the same authenticated content-quality authority as trial verification (`cb260ac`). A current native snapshot without its quality receipt cannot establish approval readiness; refresh it against exact bytes. Multi-stage local refinement must preserve the complete preceding reduction chain plus its local change. Exact final wording, counts and DOCX hash must agree before saved-link comparison is available.
- Computational efficiency affects document quality. App 162 exhausted 300 s of elapsed-time allowance with only one of 50 allowed challenger renders, null horizontal/marginal restoration receipts and zero final reinvestment requests. Render-count limits alone do not protect quality opportunities. The 338.35 s outside the recorded timers is unclassified, not automatically wasted time. Measure construction, copies, encoding, persistence, selection and scoring before changing search. A large expanded queue (813 MB) and repeated writes justify instrumentation and bounded persistence investigation, not an assumed dominant cause.
- Diagnostic continuity is an exact-artifact contract: preserve selected-fit and selected DOCX/PDF hashes when a challenger is adopted or rejected. Explicitly distinguish disabled restoration, exhausted time, cancellation and unavailable callbacks; the skip reason must not trigger more renders (`08ecc2b`, `0f0c761`).
- Preserve completed commits, selective index boundaries, exact scoped logs and actionable continuation points during interruptions. Local test success is not cross-platform CI acceptance (`5dfc014` repaired platform-specific workspace assumptions). Reuse saved exact evidence and bounded focused regressions rather than repeating paid generation, full fitting or broad test scans.
- B3.3a measured the exact 512-pending saved App 162 queue after decode: three shared-state saves took 0.790 s total, while one independently copied full queue took 50.753 s (50.733 encoding, 0.018 SQLite). Identical encoded content does not imply identical encoding work; Python object sharing and repeated metadata traversal matter. Peak process working set was ~387 MiB for independent copies versus ~41 MiB at shared decode. A conditional three-save projection accounts for ~152 s of the historical 338 s residual; it does not establish the full historical bottleneck. A separate adopted-frontier construction replay took 61.762 s, including 13.219 s screening and 11.598 s trial metadata refresh. Keep the exact resumable queue and measured per-stage timing while testing incremental saves/shared immutable metadata. Optimize evidence-backed costs first so the existing challenger and final-restoration stages can execute within the current elapsed budget.
- B3.3b-1 confirms that equivalent copied metadata can reuse exact typed scalar encodings and ordered child-node identities inside one encoder invocation without sharing mutable runtime candidate data. The actual 512-pending v1 wire is byte-identical; independent encoding fell 50.733â†’14.213 s, and JSON calls in the profiled 16-candidate sample fell 477,174â†’1,801. Comparable memory and live candidate-copy/construction costs did not improve. Preserve value/ordering/typed identity and existing renderer isolation rather than treating shared Python identity as proof of immutability. The remaining ~13â€“14 s independent save and unclassified construction work justify measuring actual new production telemetry before choosing bounded incremental persistence; no production campaign speedup is established by this replay.

## B3.5 Skills selection â€” classification, admission and utility

The Skills work uses B3.5c checkpoint labels from committed history; the earlier B3.5 scoring-reference/transparency milestone remains a separate outstanding requirement.

- B3.5c-1 (`c8044c6`): inconsistent authenticated technology classification across display and admission can change the visible category. Share the explicit-source predicate; intrinsic categories still win and missing provenance must not promote a capability. Regression: `test_b35_shared_technology_classification`; registry `REG-SKILLS-CLASSIFICATION-009`.
- B3.5c-2 (`398d84e`): generation-only admission is insufficient because the joint search can introduce Skills independently. Screen automatic additions and recheck the exact verified slate against current project evidence; do not grandfather earlier automatic additions, trust forged receipts or rewrite manual/locked incumbent content. Old search checkpoints must be rescreened. Regression: `test_b35c2_joint_skill_admission`, `test_b228h_complete_search`; registry `REG-SKILLS-ADMISSION-004`. Owner reported 91 passing tests.
- B3.5c-3a (`9d6e2cb`): authenticated eligibility does not establish JD relevance or marginal value. Keep utility separate from native score and exclude duplicate technology identities, already communicated requirements and credential-only credit. Stale relevance versions are not usable; a version alone does not authenticate current context. Regression: `test_b35c3a_skill_utility`; registry `REG-SKILLS-UTILITY-010`. Owner reported 34 passing tests.
- B3.5c-3b-1 (`c0c51a8`): individual exchanges need a common retained context; prefer incremental core coverage, then overall coverage, relevance and project support. Regression: `test_skill_exchange_can_use_relevance_even_where_requirement_is_already_covered` and `test_incremental_core_precedes_band_and_support`; registry `REG-SKILLS-UTILITY-010`. Owner reported 99 passing tests. These tests do not establish combined-slate ranking or native quality.
- Pending contracts: aggregate distinct requirement coverage across the whole slate; bind utility to current JD and candidate project evidence; preserve quality during packing; bind final decisions to exact artifacts; invalidate incompatible caches. Native App 27 and cross-JD acceptance remain pending. Do not mark these contracts verified based on individual utility tests.

### Engineering process lesson

A valid registry and passing execution-path guard prove consistency of registered paths, not completeness of the production inventory. The baseline had seven entries and eight passing strict guards despite missing B3.5 registrations. For significant repairs, record symptom, root cause (or explicitly unresolved hypothesis), shared authority, affected callers, regression, registry mapping, acceptance evidence and remaining limits. Inspect new entry paths and negative cases explicitly; use the targeted runner with explicit changed-file inputs when the tree is clean. A dry run is not executed coverage. Keep owner-only Quick/Full restrictions. CI enforcement and a guard against missing Skills registrations are follow-up work, not claims of this registration checkpoint.

## B3.5g-2a â€” search performance and interim promotion

| Failure pattern and evidence | Root cause / confidence | Rule, production paths and regression protection | Remaining limitations |
|---|---|---|---|
| Fitted result can survive meaningful search changes | Complete search policy is a fit identity dependency; older policy must differ. | Build identity using authoritative search version in `_canonical_fit_settings`; `REG-B35-SEARCH-011`, `test_b35_search_identity`, legacy checkpoint test. | Actual historical Generate & Fit reuse requires exact current generation review. |
| Screening exhausted budget before construction | Confirmed historical zero-candidate execution; prepared classification/relevance work repeated in the cold-screening replay. Exact contribution to native elapsed time is unisolated. | Instrument screening before construction, bound prepared contexts, retain interrupted receipts; search/campaign and screening-profile tests, `REG-B35-SEARCH-011`. | Repeated equivalent screening, candidate ordering and deadline-aware exploration pending. |
| Silent cache bypass or weak reuse | Capacity bounds and repeated full evidence/registry preparation can bypass useful reuse; scoped code and diagnostic tests demonstrate bypass reporting. | Keep cache identity context-sensitive, bounded and observable; `REG-B35-REUSE-012` and prepared context/capacity/registry tests. | Saved v27 receipt shows 2040/2160 evidence and 7314/7315 registry hits on each of three attempts; controlled timing and cross-context repeatability pending. |
| Historical metrics interpreted as latest action; fragile positional UI assertions | Saved execution receipts describe generation identity, and inserted controls change positional indexes. | Display selected generation and missing metrics; locate controls by semantic keys rather than position. `REG-B35-HEALTH-013`, cache management, health dashboard and profile tests. | Representative browser acceptance pending. |
| Relevant evidence-supported Skills excluded | OOP exclusion observed; eligibility decision root cause remains unresolved. | Preserve authenticated evidence and compare current eligible pool; `REG-B35-QUALITY-015` and existing admission/utility protections. | Investigate OOP and direct relevance before declaring quality acceptance. |
| Page utilization mistaken for quality; physical recovery/reinvestment missing | Selected fit geometry reports remaining space, not paired physical recovery/consumption. | Require exact native before/after geometry and B2.43 whole-resume quality/readback; absent values stay null; `REG-B35-HEALTH-013`, `REG-B35-QUALITY-015`. | Exact artifact comparison and meaningful reinvestment pending. |
| Untracked source missing from promotion review | Git tracked diff excludes untracked source; confirmed current inventory includes new imported modules. | Inventory both, validate explicit source paths and reject private artifacts staged; preflight and independent minimum registry mapping, `REG-B35-PROMOTION-014`. | Owner review of exact staging boundaries still required. |
| Disposable database/output isolation | Effective storage paths and redirects require verification; existing launcher rejects redirected/shared files and delegates to guarded server. | Use cloned backup and guarded workspace; `REG-B35-PROMOTION-014`, isolation and replay tests. | Representative launch and subprocess isolation remain limited; no production writes or paid calls permitted. |

Validation evidence: owner-supplied native App 27 observations show screening 332.19 â†’ 71.82 s, construction 0 â†’ 1,297, native challenger verifications 0 â†’ 9, total search 307.16 s versus 300 s. Saved reconstructed cold-cache replay `app27_replay_b35c3b3b2d2d_20261228_221145.json` explicitly identifies its limitations and historical v26, so it is not proof of current v27 native acceptance. Independent minimum B3.5 guard detects removed registrations, paths, tests, defects and weakened validation floors without changing the existing Skills guard contract. Focused validation and remaining acceptance are recorded in progress; no controlled benchmark or rÃ©sumÃ© quality claim follows from these observations.

### B3.5g-2b - controlled promotion and integrated validation

- **Failure pattern:** tracked-only patch review or treating a clean cherry-pick as proof of complete promotion can omit new imported source, overwrite owner registry additions or expose production storage to tests. **Confirmed evidence:** the approved promotion contained 52 source paths including untracked modules and three overlapping owner files; the owner B2c protection was absent from the disposable registry. A Windows path-length limit also prevented the first source export. **Engineering rule:** freeze file hashes and explicit commit groups, preserve owner bytes in recovery storage, reconcile registry entries by protection identity, verify resulting Git blobs and execute the existing targeted plan against a source-only export of the integrated index. Keep test databases and outputs in disposable storage. Use shorter verified workspace paths if the environment rejects an export. **Affected paths and protection:** `REG-B35-PROMOTION-014`, `promotion_preflight.py`, registry validator, mandatory guards and existing targeted runner. **Evidence:** all 52 approved integrated paths present, combined 15-entry registry valid, 10/10 strict guards, 48/48 targeted modules (428 tests), complete per-module logs, unchanged production DB/cache hashes and output metadata. **Limitations:** these checks establish interim integration only. Native quality, physical recovery/reinvestment and cross-JD acceptance remain PARTIAL; Python 3.13 CI, owner-only Quick/Full and representative browser/native acceptance remain pending.

## B3.5 continuation — App Session capacity and compound competency coverage

- **App Session capacity omission (REG-B35-HEALTH-013 / B35-APP-SESSION-CAPACITY-CALLER).** Confirmed root cause: `app.py` invokes `render_application_cache`, which previously called historical activity and optional inventory controls but never the capacity settings form. `_settings` was reached only through the global cache page. Component-only tests passed because they exercised that other caller. Extract shared validated inputs, resolve the same native cache settings path without scanning inventory, render next-campaign configuration before saved health, persist only the capacity section, retain active-snapshot immutability and missing metrics. New AppTest exercises the actual application cache caller with save/reload/defaults and unrelated persistent configuration preserved. Controlled `review` regression changes the sidecar during screening and verifies the active snapshot retained, then next campaign consumes all changed values. Browser evidence and limitations are recorded in progress.
- **Compound competency excluded (B35-COMPOUND-COMPETENCY-COVERAGE, REG-SKILLS-ADMISSION-004, REG-SKILLS-UTILITY-010, REG-B35-SEARCH-011, REG-B35-QUALITY-015).** Saved App 27 v27 exact receipt shows authenticated OOP direct relevance 5 in Technical Skills, admitted at generation, excluded in full-pool mode. Shared parent requirement `req_d985a690520a` includes OOP, .NET, C#, SQL Server and ASP. Visible C# transferable and SQL direct matches to the same non-atomic parent were treated as evidence that the OOP facet was already conveyed. Removing visible witnesses in the controlled readback made admission eligible. General rule: for an authenticated direct, explicitly named non-concrete competency in a non-atomic requirement with multiple separately named skills, require evidence that demonstrates that particular facet before suppressing it. Preserve previous atomic and genuinely demonstrated competency exclusions, technology-first and provenance. Both admission and utility use shared coverage; policy v4 and complete-search v28 invalidate historical fit identity (existing manager/quality cache authority). Controlled saved caller replay changes eligible pool 68 to 69 and admits OOP, without new fitting or claims of improved résumé quality. Positive and negative actual adaptive-selection tests cover separate named facets, genuine project evidence and missing provenance. Existing single-requirement and joint-verification gates remain intact.
- **Repeated attempts (REG-B35-REUSE-012 / REG-B35-SEARCH-011).** Search-local scopes reset on each `propose_complete`; saved counts and unique fingerprint counts do not prove cross-attempt equivalence. Preserve current persistent recognition/cache authority, test measured identities before broad reuse, separate nested order/utility time from screening and total duration. Detailed saved evidence, cache ownership, invalidation, candidate ordering and deadline dependencies are in `diagnostics/docs/OPTIMIZATION_HEALTH.md`. No cross-attempt cache, ordering or deadline behavior changed during the audit; full quality remains PARTIAL.

Browser acceptance limitation: saved App 27 data and exact artifact hashes were preserved through a guarded current-generation clone. The actual App Session before/after captures demonstrate caller visibility. The final isolated browser filled all three values and clicked Save, but no saved notice or sidecar appeared within the bounded wait; full App Session rendering remained incomplete. Component/caller and controlled campaign snapshot tests pass. Record the browser dispatch blockage as unresolved; use existing guarded launcher and UI timings in a responsive App 27 session before any browser persistence acceptance claim.

### Additional B3.5 packing audit — confirmed execution/measurement lessons

- Normal horizontal packing and ordinary restoration, joint initial recovery/reinvestment proposals, extended-round counter, and post-joint final-density restoration are different stages. Saved App 27 v26 and App 163 prove normal horizontal packs with unchanged B2.43 vector; App 27 v27 and App 162 adopted exact trial mode `none` obscures earlier normal receipts. `space_reinvestment_requests` counts planned strategies in extended rounds, and all saved complete runs expired before the 15-probe boundary, despite actual initial recovery/allocation probes. App 27 v27 and later App 162 have explicit elapsed final skip; retained App 163 and historical App 162 null receipts must not be silently upgraded. Extend existing phase/currentness records and bind measured recovery → allocation → final identity using `REG-B35-HEALTH-013`, `REG-B35-SEARCH-011`, `REG-B2A-007`, `REG-B35-QUALITY-015`.
- No stage reservation in the complete campaign means improved cache/encoding throughput does not guarantee final density execution. Later saved App 162 `a388e5fc` proves 85.03 s checkpoint saves (84.81 encoding) and 309.982 s elapsed under 300 s; App 27 v27 spends 200.08 s render+verify after 71.82 s screening. Reserve measured native time and current evidence decisions under the existing execution control and durable checkpoint authority. Existing final density opens a separate time/request budget only if reached; explicit owner budget semantics needed. Separately address candidate eligibility, content ordering and full approval gate (App 163 verified intermediates rejected by Selected Base comparison). No new policy change made.
- Use native same-body exact geometry and distinct B2.43 quality before claiming space reinvestment. Query-only saved artifact readback reproduced all seven selected geometry summaries, including App 27 v27 net 13.20 pt recovered and 19.08 pt remaining, App 162 net 12.25 pt recovered and 18.78 pt remaining, and App 163 intermediate 23.80 pt recovered then 0.70/23.80 pt consumed along competing/selected frontiers but no final adoption. Normal horizontal packs prove preserved lines rather than independently measured horizontal point consumption; before artifacts may have been deleted and vector equality is not improvement. Source-template stacked mode/margins disabled in saved runs leaves no standalone automatic vertical-spacing probe evidence. Reuse B2c spacing and existing whole-resume/Phase 8 gates. Detailed audit, limitations and dependency plan in `diagnostics/docs/OPTIMIZATION_HEALTH.md`; private `b35-packing-audit-readback.log`. Audit only, no code or registry status changed and no new native run.

### B3.5c-3c-1f — acceptance readback contracts

- `REG-B35-SPACE-016` — a native packing observation is recorded before the final candidate decision. App 27's fresh production campaign produced nine packing receipts for subsequently held candidates and one authenticated `verified_feasible` probe. The dashboard projection withheld all nine provisional receipts and exposed the verified probe only. Acceptance must check that provisional measurements are withheld and require exact matching DOCX/PDF endpoint identities before displaying a verified measurement. The first harness readback treated any withheld provisional receipt as a contradiction; the corrected test covers the actual production sequence and preserves rejection of mismatched verified probe receipts. The independent selected segment and exact-document packing readback confirm the retained pair's measured values. This does not establish a complete checkpoint, every possible probe geometry, or a shared restoration deadline. Preserve L4 acceptance and the separate pending-queue scheduling concern.

### B3.5c-3c-2 scheduling defects

- `REG-B35-SEARCH-011` / `REG-B35-SPACE-016`, `B35-CHECKPOINT-REVISIT`: controlled ordinary resumed review restored a promising complete slate but immediately replaced it with a root-screened queue, losing the viable revisit. Require exact context and recomputed slate identity, retain at most one saved candidate priority slot per wave, and apply existing current native evidence, quality and approval checks; the stored verdict alone cannot select a document.
- `B35-RESTORATION-DEADLINE` / `B35-OPERATION-ADMISSION`: saved native encounters exhausted 300 s before restoration; separate final-density clocks could reset the elapsed budget. Use the same monotonic deadline and cancellation in nested passes, measured high-cost estimates and bounded reservation, preserve atomic checkpoint finalization and strongest verified incumbent. A rendered-but-unverified candidate stays retryable. Do not infer optimizer quality improvement from latency or candidate counts. Exact native and browser evidence remains a separate validation requirement.

### B3.5c-3c-3 — confirmed consolidation and native validation lessons

- A closed REST claim object can be equivalent across delivery verbs and API/endpoint wording; qualifiers or distinct objects cannot be treated as equivalent. `3df6bf9` extends the existing relationship authority; `7d18f58` preserves distinct authenticated clauses, and `0c206ea` requires visible exact source witnesses for fusion reinvestment. The matching focused tests and `REG-B35-REDUNDANCY-017` protect these decisions. Zero literal candidates in App 27/162 v32 does not demonstrate a construction failure: the controlled positive fixture constructs and shortlists both alternatives, while the distinct-context negative is rejected. Use bounded positive and negative fixtures to isolate a mechanism before repeating representative campaigns.
- Conceptual redundancy reduction did not reduce line count in the controlled native fusion. It recovered 3.00 pt of vertical space, but distinct reinvestment consumed 14.50 pt against the original. Evaluate same-body native lines and points alongside authenticated marginal evidence and exact endpoint identities. Controlled fixture success does not establish representative adoption or automatic Phase 8 quality acceptance. The App 27 repeated overflow and App 162 native holds remain symptoms with cause unresolved.
- A Git worktree isolates tracked source only. Confirm effective DB/cache/output paths and network policy, use disposable copies or controlled offline fixtures, and hash monitored production paths (including absent sidecars) before and after native execution. The completed controlled fixture denied SQLite and network access; the representative logs show blocked DNS lookup and no paid calls. All 12 monitored production paths matched.
- PowerShell formatted successful unittest stderr as `NativeCommandError` in the saved 3c-3e log although unittest reported one passing test and process exit zero. Interpret assertions and the native process exit code together, retain the complete log. Private native evidence, output documents and logs are excluded from explicit staging; review tracked and untracked source before staging.

### B3.5c-3c-4 — horizontal packing and exact display normalization

- `B35-SKILL-CATEGORY-GEOMETRY`: the controlled native final-density proposal estimated Linux CLI against Tools & Platforms from admission, but shared display classification placed it in a new Technical Skills category. Native exact line-preservation failed, with 7 → 8 lines. Use the pre-existing normal restoration `normalized_skill_addition` against the actual proposed slate before measuring the category; validate each packed addition, and keep exact native line preservation. `B35-SKILL-PACK-REQUIREMENT-COVERAGE`: final-density caller omitted the distinct requirement IDs used by shared pack ordering. Carry screened IDs so the existing beam can compare marginal coverage before summed priority. Focused regression and controlled native corrected case protect both decisions under `REG-B35-PACKING-018` (L4).
- Short continuation geometry can be identified by exact whole-source hash and measured widths. Repeated technical action wording with literal unqualified objects may be compacted by the existing authenticated narrative/CAR authority; distinct context, qualifiers and actions are held. Controlled same-body 6→5 rendered lines and 14.50 pt vertical recovery independently reproduced; character count alone is not proof. The separate exact Skills pair remained line-neutral. No representative adoption or full Phase 8 quality verdict is established.

### B3.5c-3c-5 — vertical layout decisions

- Existing PDF fragment counts include title/date fragments on one physical row. Use measured physical row positions and the existing header audit to evaluate compatible stacked metadata rather than assuming each project always has two recoverable lines. A first synthetic geometry test showed that adjacent PDF glyph bounding boxes can overlap slightly; use measured row-top separation rather than requiring nonoverlapping boxes. The corrected controlled regression and native fixture verified exact source title/date/metadata matching. `REG-B35-VERTICAL-019` retains L4 coverage.
- The prior complete-search layout combination loop considered ordinary project moves but omitted existing authenticated compaction candidates. The controlled direct auto lane now admits bounded combined alternatives without discarding source proofs or double-counting a wrap opportunity. Confirm explicit layout locks before constructing any alternative: the manager's B246 Auto resolves source layout and preserves the locked choice. R3e explicit spacing is kept fixed, not replaced by arbitrary gap removal. The controlled native same-body 35.00 + 14.50 = 49.50 pt exact path and equivalent B2.43 vectors establish mechanism behavior, with representative locked-layout adoption remaining untested.

### B3.5c-3c-6 — measured restoration failures and selected path continuity

- App 27 v32's twelve and App 162 v32's seven failed final restoration probes were native two-page `unable_to_fit` artifacts. The general authority failure reason obscured ordinary overflow only because checkpoint-free final density skipped the specific overflow decision. Classify on native page count independent of checkpoint availability, preserve actual document diagnostics, and calibrate the existing line estimates against measured project row pitch and current slack. One bounded exploratory over-budget trial can verify or contradict the estimate; defer comparable/costlier known overflow shapes on the same frontier, and leave unevaluated candidates deferred. New frontier identity permits reconsideration. `REG-B35-REINVEST-020` protects this decision.
- A final restoration receipt must bind the exact pre-restoration PDF as well as DOCX. Stitch only current verified feasible paths whose terminal/initial artifact hashes and body geometry match, recompute unique transition totals, and preserve historical missing v1 boundaries. A rejected post-repair candidate cannot supply the retained final artifact hash. Controlled integrated proof recovers 49.50 pt, consumes 17.50 pt for a distinct authenticated Alembic migration achievement and improves one existing B2.43 evidence component. Representative approval remains separate.

- Representative v35 confirmation: both App 27 and App 162 reached actual final density, each attempted two native requests with one line-neutral addition and one measured overflow, then deferred remaining comparable costly shapes. Current App 27 consumed 13.20 pt on a quality-improving exchange and retained current approval readiness; App 162 recovered 12.25 pt with improved B2.43 evidence, consumed 11.55 pt in an equivalent exchange, and kept its approval hold. Exact restoration v2 cumulative paths independently remeasured across three/four native endpoints respectively. These are observed outcomes with different cache warmth and, for App 162, successive baseline generation; they establish mechanism execution and improved bounded allocation decisions, not a controlled speed benchmark or exhaustive optimizer optimality. Unexercised App 163 isolation, compatible native checkpoint continuity and post-repair restoration are still deferred.
