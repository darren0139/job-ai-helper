# B2.54e achievement and Phase 8 validation

## Milestone status (historical WSL baseline and current Windows checkpoint)

| Milestone | Status | Notes / Superseded blockers |
| --- | --- | --- |
| Python 3.13 WSL sandbox | **Accepted** | Ubuntu 24.04.5 LTS, `.venv/bin/python` (3.13.18), 129 packages via `uv pip check`, Chromium/Firefox/Streamlit/LibreOffice/PyMuPDF verified (supersedes earlier Ubuntu 22.04 / Python 3.10 block table below). |
| `B2.54f` (policy transition & explainability) | **Bounded component accepted** | `P3C2D4` (`+interpersonal-evidence-v2`) registered; historical `v1` receipts stay non-current; `jd-structure-inference-v1.0.4` & `AppTest` `JD_HASH` repaired; standalone populated/stale/unavailable Streamlit UI verified. |
| `B2.54e-R1` (exact-document validation) | **Bounded component accepted** | Tabless bold project headings recognized; `incomplete_project_readback` fail-closed; `acceptance_eligible` requires `uniqueness.status == "checked"`; header tool dedupe & compound alias dedupe (`Git/GitHub` + `GitHub`) verified. |
| `B2.54d-R1` (five standardized Skills categories) | **Bounded component accepted** | `resume-technology-display-v4-five-categories`, `phase6b1-skill-ranking-v6-five-categories`, ad-hoc `Languages & Frontend` merge removed. |
| `B2.54e-R3` (quality-aware fitting & layout preservation) | **In progress (R3e-B2b implementation and native geometry bounded pass; quality acceptance partial)** | B2a direct restoration now screens collective coverage. B2b corrected display-category budgeting, glyph-width packing, candidate diversity and native timeout allocation. Comparable App 26 renders recover 13.2 pt and preserve nine exact achievements; B2.43 and fresh read-only Phase 8 metrics remain equivalent. The CI receipt correction passed scoped local regression separately. See the R3e-B2b checkpoint below. |
| Integrated acceptance (`app.py` route, `b247a` benchmark, App 26) | **Partial / blocked** | Latest exact saved App 26 fitter replay and current adaptive controlled replay verified one page with fresh read-only Phase 8. Manager replay was blocked because the frozen generation does not match the active execution context. Automatic Phase 8 representative browser acceptance and comparative App 163/App 162 quality acceptance remain outstanding. |

## Scope

The shared relationship policy now recognizes list-shaped gameplay scripting claims
within the same project. A shared list can be equivalent, subsumed, or partially
overlapping. Conflicting named engines or publication destinations remain review
candidates. The existing pre-fit selection, actual DOCX audit, native floors and
approval gates remain responsible for selection and acceptance.

Post-joint corrections can reuse the existing bounded density restoration when
joint optimization and density restoration are enabled and an authenticated source
pool is available. The exact restored document must pass the uniqueness audit.

## B2.54e-R3d permanent defect record — bounded reduction alternatives

**Record ID:** `B2.54e-R3d`

**Discovery checkpoint:** `4886f1197c8b06ea756f9a7697718dcdbe0cc73c` (`4886f11`)

**Area:** Phase 6C one-page fitting; coarse and exact-boundary reduction search

**State:** Corrected in the R3d review checkpoint; focused integration and bounded App 163 native replay passed. App 26 production UI acceptance is blocked at the saved Phase 9E/Phase 9F source-binding gate; the corrected CI run remains pending.

### Symptoms and affected applications

The known App 163 history included a one-page candidate that kept the Job Match,
Required/Core and Evidence scores unchanged, increased Skills, and removed a
distinct demonstrated regression-testing/CI achievement. Existing downstream
quality protection rejected that candidate. This was a correct rejection, but it
did not prove that the search had compared and selected the best feasible
alternative. App 163 is the motivating case; no new production regression is
claimed by this record.

Apps 162 and 26 are regression-protection cases for exact achievement
preservation, authenticated evidence, Required/Core coverage, and PostgreSQL
Skills competition. Their saved historical artifacts are not evidence that the
older coarse/exact search compared the R3d candidate set. See the current
checkpoint report for their compatibility and native-acceptance limits.

### Confirmed root cause and execution paths

Before R3d, the fitter ran these stages:

1. `build_safe_reduction_path()` repeatedly generated one-step reductions and
   committed the first candidate from the lowest existing protection tier.
2. Coarse fitting rendered only sampled states on that single cumulative path.
3. Exact-boundary fitting binary-searched the same path.
4. Local refinement generated one-step alternatives immediately before the
   boundary and used `_choose_layout_aware_reduction()`, which calls the shared
   B2.43 `audit()` and `regression()` mechanisms.
5. If local refinement did not yield a one-page alternative, the code selected
   the cumulative boundary state directly and rendered it as the final result.
6. Downstream selection, historical incumbent comparison, exact-document checks,
   and automatic Phase 8 verification still applied to successful production
   fitting.

The defect was a search-completeness and integration gap: the first two stages
did not compare relevant competing content states using B2.43, and the boundary
fallback did not pass through the local B2.43 tournament. A downstream rejection
can stop a regressing result, but it cannot recover a useful alternative that
was never generated or compared. Likewise, rejecting a candidate does not
establish that the optimizer found the best feasible combination.

### Previous corrections and why they were insufficient

R3c propagated frozen authoritative JD analysis into fitting, Skills
compaction, local reduction, restoration, and fitting provenance. It also made
the local selector rank verified non-regressing, unevaluated, and regressing
alternatives distinctly. Those changes corrected local decisions and their
context identity; they did not change the earlier cumulative path construction
or the special cumulative fallback.

Earlier tests covered local candidate ranking, missing-context handling, Skills
compaction, context propagation, and downstream quality/receipt safeguards.
They did not execute coarse branch comparison and boundary fallback together
through `generate_tailored_resume_copy_fit_one_page()`. As a result, a correct
local helper test could pass while the actual fitting entry point still chose a
single-path cumulative reduction.

### Corrected R3d execution path

The deterministic cumulative path and existing safety tiers remain the search
backbone. At sampled coarse checkpoints, the fitter now generates one-step
competing alternatives from the immediately preceding path states. It first
limits these alternatives using the existing protection-tier grouping and
existing deterministic reduction-loss ordering, then evaluates a bounded set
with B2.43. The shared evaluator orders meaningful marginal activity facets,
technical depth, and authenticated recency ahead of the remaining quality tuple;
no new quality weights or application-specific winners were added.

Coarse path states, branch candidates, exact-boundary path states, and local
refinement candidates that have verified one-page renders now enter the same
`_choose_layout_aware_reduction()` tournament. The cumulative boundary is no
longer accepted through a separate fallback branch. If no rendered one-page
candidate is available, the fitter does not report a successful fallback.
Incomplete JD context remains `unevaluated`; it is not promoted to verified
non-regressing. Existing protection tiers and native feasibility checks remain
in force.

The branch render set is capped by the existing
`FIT_LOCAL_REFINEMENT_LIMIT` (8), and all native candidate rendering continues
to use the existing `FIT_RENDER_BUDGET` (96). B2.43 results are cached within
the fitting invocation by candidate content plus JD analysis and resume-profile
context. Existing render-state fingerprints continue to reuse identical native
layouts. Search remains bounded; the result does not claim that all possible
combinations were explored.

### Identity and compatibility implications

`PHASE6C_SEARCH_ALGORITHM_VERSION` now carries
`r3d-bounded-quality-branch-search-v1`, so pre-R3d search decisions are not
silently described as products of the revised procedure. The fitting input
snapshot version is now v3. Its quality-context fingerprint includes frozen JD
analysis and resume-profile metadata, so changed profile metadata cannot reuse
an incompatible quality decision. Project and achievement metadata remain part
of the fitting content identity. Historical artifacts retain their historical
identity and are not upgraded by this change.

### Regression mapping for B2.55.0 ingestion

| Protection | Regression test | Failure prevented |
| --- | --- | --- |
| Actual fitting-entry coarse branches and final tournament | `tests.test_phase6c_bounded_fitting.BoundedPhase6CFittingTests.test_real_fit_path_renders_bounded_quality_branches_with_frozen_context` | A source-level helper can pass while the production fitting path skips branch candidates or accepts an unranked fallback. Also checks authoritative context, cache reuse, and the unchanged render budget. |
| Redundant content versus distinct demonstrated achievement | `tests.test_b254e_r3_quality_reduction.QualityAwareReductionTests.test_low_value_skill_removal_beats_dropping_distinct_achievement` | More Skills or lower estimated reduction loss cannot silently replace a meaningful demonstrated CI achievement when the shared quality assessment prefers preserving it. |
| Declared Skills versus demonstrated project activity | `tests.test_b254e_r3_quality_reduction.QualityAwareReductionTests.test_declared_skill_does_not_erase_demonstrated_project_facet` | A generic declared Skill cannot erase a distinct project activity facet. |
| Missing or partial JD context | `tests.test_b254e_r3_quality_reduction.QualityAwareReductionTests.test_unevaluated_candidate_ranks_after_evaluated_nonregressing` and `...test_partial_quality_audit_is_not_ranked_as_verified` | Missing context cannot be labeled verified non-regressing. |
| Frozen context propagation | `tests.test_b254e_r3_quality_reduction.QualityAwareReductionTests.test_layout_reduction_evaluates_with_frozen_jd_context` | Local quality evaluation cannot substitute an empty or different JD context. |
| Profile-sensitive quality identity | `tests.test_fitting_input_snapshot.FittingInputSnapshotTests.test_quality_context_identity_includes_resume_profile_metadata` | Changed resume-profile metadata cannot reuse an incompatible quality-context fingerprint. |
| Historical App 162 content and display policy | `tests.test_b254e_r3_quality_reduction.QualityAwareReductionTests.test_app162_disposable_record_retains_five_projects_eleven_bullets_and_five_categories` | Reconstruction cannot truncate the saved five-project/eleven-achievement payload or revive obsolete Skills categories. |
| Bounded restoration after space reinvestment | `tests.test_phase6c_bounded_fitting.BoundedPhase6CFittingTests.test_restoration_remains_bounded` | The old synthetic renderer assumed reduction would always leave an extra slot for a restoration pass. R3d can use that slot in the quality-ranked reduction itself; the test now checks the unchanged render cap and one-page result without requiring an unnecessary second addition. |
| Joint reinvestment and incumbent protection | Existing `tests.test_b228d5_joint_gap_campaign`, `tests.test_b228d5_space_reinvestment`, and `tests.test_phase9f_tailoring_execution` protections | R3d does not bypass joint-search safeguards or automatic Phase 8 lifecycle behavior. |

The Phase 9F lifecycle fixture was also corrected to use a text-bearing Base
DOCX. Its former empty `Document()` fixture was rejected by the existing
document-grounded verifier before fitting, so it could not validate lifecycle
behavior. The test now supplies the established synthetic resume text and keeps
the same lifecycle assertions.

### Provenance and limits

The defect was confirmed at discovery checkpoint `4886f11`. The available
history does not identify a commit that introduced the gap or a revision proven
to be fully good for coarse/exact quality comparison; neither is assigned here.
`4886f11` is the discovery checkpoint, not an asserted introducing commit.

The R3d focused integration test exercises the real fitter entry point with
controlled native-render substitutes. It is not a representative native
application replay. Historical App 163 campaign evidence remains bounded and
does not establish that the earlier search found the best combination. App 26
still lacks the historical PDF paired with its exact DOCX, and its saved Phase 8
receipt is not current under the present uniqueness policy. App 162 validation
is saved-record exact readback. Current-policy native reconstruction and
uninterrupted production Generate & Fit acceptance remain pending. No paid
provider calls or production database writes are part of this correction.
Locked sections and historical artifacts retain their existing protection.

### Bounded native replay checkpoint

The current-policy controlled native replay used the authenticated App 163
selected Base DOCX (SHA-256
`c213594678f8df44fe12a8a9939995f4bb49cd3f2cf0b9bcc5b645391e150c27`), the
frozen JD, the existing source template/layout, and its 71-item authenticated
eligible Skills pool. It began with five projects and 13 achievements; the
initial native render was two pages. Coarse reduction, exact boundary, and
local refinement rendered 14, 3, and 8 candidates respectively. The shared
quality tournament assessed 23 candidates, found 21 feasible one-page states,
and selected with authoritative context. The total render budget remained 96;
22 render states were used, five layout cache hits were recorded, and the
budget was not exhausted.

The selected DOCX rendered to one page, read back exactly, and passed the
complete uniqueness check (five projects, eleven achievements). The distinct
Job AI Helper achievement documenting automated regression/audit tooling and
GitHub Actions CI remained. The reduction removed a different comparison
achievement and the one-page check rejected a 12-achievement restoration
candidate. This is a bounded native reconstruction using recovered
authenticated content, not uninterrupted production-browser acceptance.
Detailed artifacts are in `.validation-work/r3d-native/app163-reduction/`.

### Score compatibility finding for App 163

The saved historical score of 34 (Required/Core 28, Evidence 87) and current
score of 19 (Required/Core 13, Evidence 76) were recomputed against the same
historical final DOCX and exact frozen JD. They use different policy contexts:
the historical receipt has JD structure inference v1.0.3, ten eligible
canonical requirements, and the prior interpersonal-evidence policy; current
analysis has v1.0.4, 32 canonical rows (31 eligible after one future-training
outcome is excluded), and interpersonal-evidence v2. The 0.9 Required/Core and
0.1 Evidence score weights are unchanged. Current canonicalization and
eligibility account for the larger denominator; interpersonal-evidence v2
also changes one prior direct interpersonal match to transferable. These
scores are not a same-policy before/after comparison and do not establish an
R3d fitting regression. Historical receipts remain historical and are not
silently upgraded.

### App 26 PostgreSQL admission finding

The recovered historical App 26 fitter invocation had `page_density_mode` set
to `none`, Skills locked, and project locks enabled. In the fitting code,
adaptive restoration and deferred-skill admission require the adaptive
selection metadata, unlocked Skills, compaction permission, and a non-null
density target. The saved caller snapshot included PostgreSQL in an
authenticated deferred candidate pool but lacked current `adaptive_fit_selection`
metadata; the historical density mode also disabled the restoration path. The
historical invocation therefore did not render PostgreSQL as a restoration
candidate. This is a confirmed explanation of that saved run, not evidence
that current-policy restoration rejected PostgreSQL. The current-policy
disposable UI replay is pending; no forced PostgreSQL selection is used.

## CI stabilization record — frozen selected Base single-read contract

**Related checkpoint:** B2.54e-R3d, discovery checkpoint `4886f11`.

**Finding:** The R3d push CI failure in
`tests.test_phase9f_frozen_source_smoke` was a stale test assertion, not a
failure to authenticate or retain the selected Base DOCX. The test expected
exactly one call to `parse.read_resume_docx`, but the production path used the
same exact source DOCX twice: once while the normal fitting path built its
frozen B2.43 quality context, and once while automatic Phase 8 independently
prepared its frozen starting context. Both parsed files were 35,589 bytes and
matched the authenticated selected Base SHA-256; both temporary directories
were removed after verification. The quality-context parse was added in R3c
(`4886f11`); the Phase 8 parse and the one-call test assertion predated it.

**Correction:** The normal-fit call now carries its authenticated starting
document report and source contract in memory to the automatic Phase 8 wrapper.
Reuse requires the same raw JD and, when a selected-Base contract exists, the
current contract version/mode, selected Base artifact SHA, document-analysis
fingerprint, and resume-text SHA. Phase 8 still prepares and validates current
execution state and persists its ordinary exact-document receipt. Incompatible
context falls back to the existing parse/verification path. The handoff is
removed before returning the public normal-fit result and is not persisted.
This reuses the existing document analysis; it adds no parallel quality
assessment or cache identity.

The focused smoke test now checks the authenticated source bytes against the
parsed temporary DOCX bytes and checks temporary cleanup. It therefore protects
the evidence contract while permitting compatible in-memory reuse. The
existing Phase 8 lifecycle tests continue to protect currentness, automatic
invocation, recovery reporting, and receipt persistence.

**Validation at this checkpoint:** the single frozen-source test passed; the
focused integration command covering frozen source, automatic Phase 8, normal
fitting, Streamlit fitting, fitting input snapshots, R3d quality reduction,
and bounded fitting passed 93 tests. The CI run for the prior pushed commit
failed one Windows and one Ubuntu assertion. The corrected commit's CI result
is not yet known. This fix is a bounded analysis reuse correction; it does not
change fitting scores or search policy.

## Remaining R3d acceptance boundaries

The recovered App 162 five-project/eleven-achievement saved payload remains
covered by focused reconstruction tests, not a current-policy native replay.
The App 26 Playwright attempt launched `app.py` against a separate writable
copy of the Keith DB, confirmed the Keith profile and App #26, and loaded the
saved report. The app displayed that the approved legacy résumé remained
current, with no current active Tailoring Base binding, and instructed the
operator to review scope changes and select **Reconfirm existing Tailoring
Base** before fitting. The production Generate & Fit button was not rendered;
the harness did not call it and did not click any Phase 8 verification button.
This is a genuine application-state gate, not a browser startup failure. The
minimum next action is an operator review and confirmation of the existing
Tailoring Base in the disposable Keith environment, after which the bounded
browser acceptance can be retried. The recovered historical PDF remains
missing, so paired historical DOCX/PDF verification is unavailable. The App
163 replay above is a bounded native reconstruction, not an uninterrupted
production Generate & Fit browser acceptance. No provider call or production
database write occurred.

## B2.29e stale Reuse Unchanged recovery caller correction

The existing `render_transition_preview()` already exposes guarded same-Base
reconfirmation for an active stale Phase 9E decision when the exact linked JD
text is unchanged. It does not require a fitted generation or current Phase 8
receipt; saved-document recheck is a separate optional path. The backend
`reconfirm_existing_tailoring_base()` preserves the selected immutable source,
requires explicit confirmation, and retains historical drafts and receipts.

The UI caller in `render_phase9e_blueprint_selection()` had an additional
eligibility condition: it called the preview only when
`phase9f_d_execution_state(current)` was non-null. A stale Reuse Unchanged
decision with changed canonical scope and unchanged raw JD can lack an active
Phase 9F-D execution state, so this caller returned to the generic blocked
view without rendering the existing recovery action. This was UI routing, not
a failure of the B2.29e backend or a Phase 8 receipt requirement.

The caller now routes any active stale decision to the existing preview. The
preview retains its own version, active-scope, stale-scope, and exact-JD
checks. `tests.test_b229e_same_base_reconfirmation.StaleReuseUnchangedCallerTests.test_stale_reuse_unchanged_without_execution_reaches_guarded_recovery`
reproduces the missing execution-state case at the actual caller, proves the
old predicate would suppress the preview, and verifies the corrected caller
reaches it while generation remains blocked. Existing B2.29e tests verify
explicit confirmation, recovery without a fitted generation, preservation of
historical fit state, and rejection of changed-JD or unconfirmed attempts.

Focused validation passed seven tests across that caller regression,
same-Base recovery, changed-JD safeguards, and stale workflow guidance. The
test uses disposable application fixtures; no production DB or browser
campaign was used. Earlier route guidance tests only inspected next-action
copy, and backend reconfirmation tests called the manager directly, so neither
exercised this extra UI caller gate.

The second recovery defect was in transition classification. Its only
registered JD-scope migration was the B2.29e `B229A0 → B229A1` scoring-policy
edge. B2.54f changed JD extraction identity from
`jd-structure-inference-v1.0.3` to `jd-structure-inference-v1.0.4`; the
historical/current scorer path did not cross that older edge, so the classifier
treated the 10-to-32 canonical scope change as scoring-only and required
identical scope. The registry now carries this exact extraction identity edge
separately from scoring-only edges. The classifier enables canonical-scope
reproduction only for the registered extraction pair, while continuing to
require identical scope for other scoring-only transitions. Exact raw JD,
linked JD identity, historical parser reproduction, current scope fingerprint,
and explicit reconfirmation remain required. Focused classifier tests cover
the registered migration, unsupported extraction pair, unchanged scoring-only
scope, and changed raw JD.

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

## B2.54e whole-résumé correction checkpoint

### Supported root causes

The recovered App 163 campaign does not support stale cache as the primary
cause. Its diagnostics show a current saved fit and a bounded campaign that
stopped on its elapsed-time budget with nine shortlisted candidates unexplored.
The supported causes are that pairwise checks miss collective conceptual
coverage; broad summaries, partial overlap and repeated context can pass
uniqueness checks; candidate ranking and local space reinvestment did not
measure the whole résumé consistently; and the final candidate gate did not
compare exact rendered content against the frozen selected Base. These failures
can allow a local Skills or layout gain to replace distinct project evidence.

The old selected Base DOCX was also being re-rendered with a duplicate project
subtitle. `apply_source_project_display_fallbacks` supplied the subtitle while
the semantic title still contained it, and the shared header formatter appended
it again. The shared project header formatter now removes only an exact repeated
subtitle suffix. Its version is included in the fitting policy identity so old
fit decisions are not reused under the corrected header policy.

### Exact-document quality gate and native results

`resume_quality_inspector_b254e` delegates scoring and redundancy observations
to B2.43, reads project bullets and Skills from the exact DOCX, and uses the
existing Phase 8, native geometry and uniqueness authorities. Its result is a
mechanism report, not overall résumé quality approval. The normal Phase 8
quality receipt now compares exact source DOCX content with exact final DOCX
content before the existing selected-Base acceptance gate can admit a changed
candidate.

Three bounded native probes used the cloned App 163 data, saved fitter settings,
and production fitter and Phase 8 verifier. They made zero model calls and did
not write to the application database. Each candidate retained the frozen Job
Match score (34), Required/Core score (28) and evidence score (87), rendered to
one page, and was held because whole-résumé quality regressed:

| Probe | Final visible content | B2.43 whole-résumé result | Decision |
| --- | --- | --- | --- |
| `b254e-whole-resume-native-v1` | 5 projects, 14 achievements, 36 Skills; one-page DOCX/PDF | Generic capability overlap rose 0→2, group-covered summaries 0→1, marginal project facets 7→4, recency 28→20, technical depth 22→16 | Rejected; `no_verified_meaningful_gain` |
| `b254e-whole-resume-native-v2` | 5 projects, 12 achievements, 41 Skills; one-page DOCX/PDF | Marginal project facets 7→6, recency 28→20, technical depth 22→20 | Rejected; Phase 8 approval readiness was false |
| `b254e-whole-resume-native-v3` | 5 projects, 12 achievements, 39 Skills; one-page DOCX/PDF, exact readback and zero confirmed or partial duplicates | Marginal project facets 7→6, recency 28→20, technical depth 22→20 | Rejected; `no_verified_meaningful_gain` |

The third probe fixed the repeated project subtitle and its exact final-document
identity and content readback passed. Its final visible Skills include both
GitHub and Docker. Even so, the native fitter removed the distinct Job AI Helper
automated regression/CI achievement, then restored four Skills from the saved
full pool. The source Base has 13 achievements and 35 Skills; the final has 12
and 39. The three project contribution measures fell. This is a concrete
space-reinvestment regression, so the B2.54e acceptance gate correctly held the
document. The accepted result is **not** an overall résumé quality approval.

The third probe is better than the earlier three-project output on visible
content (five projects and 12 achievements rather than three and nine), has no
generic capability overlap or group-covered summary, and keeps the same Job
Match components. It still does not meet the selected-Base non-regression gate.
Do not promote it as accepted output.

The third probe's saved artifacts and exact invocation are in the private
workspace:

```text
.private-replay\b254e\app163-ui-r1-review\b254e-whole-resume-native-v3\
  after.docx
  after.pdf
  final-generation-payload.json
  native-trial-receipt.json
  optimizer-diagnostics.json
  phase8-receipt.json
  required-inputs.json
  selected-base-source.docx
  execution.log
```

Generation ID: `b254e-app163-conceptual-9722053d1ea8`. Final DOCX SHA-256:
`dabf034e37fda2170013e6c93b05133f0b4c1cdef8823ab0e788fa24766beb8a`. Final PDF
SHA-256: `bd5668dfe51ac82e242b8b83a2983c4d8962006b88ef8fcf3354b543f59446e8`. The
native layout measured one page, 62 rendered lines, 0.5439 mean horizontal line
utilization and 11.23 pt unused bottom body space. Its Phase 8 receipt is
current and bound to the exact DOCX, but it came from the offline replay verifier,
not an uninterrupted Streamlit submission or a persisted application receipt.

Reproduce the final native candidate with:

```powershell
.\.venv\Scripts\python.exe -B .private-replay\b254e\app163-ui-r1-review\b254e_final_native_acceptance.py
```

### Focused validation and remaining scope

The final focused run passed 23 tests covering project header fallback, fit
policy identity, exact rendered content, duplicate counting, whole-résumé
acceptance, automatic Phase 8 receipt reuse and historical receipt protection.
The earlier 85-test B2.54e focused result remains in
`b254e-quality-focused-tests-v5.log`. No full suite or optimizer campaign was
run. The repository venv is Python 3.14.4; supported Python 3.13 and cross-OS
CI validation remain outstanding, including the eight known CI failures.

Still unresolved: preserving the removed unique achievement during actual
fitting; deciding when concrete technologies can be restored without reducing
whole-résumé contribution; comparing project relevance, depth, recency and
complementarity against Experience; horizontal and vertical reinvestment that
does not regress other sections; mandatory safeguard reporting across every
stage; and durable representative App 162/App 163 regression coverage. Exact
App 26 PostgreSQL native validation remains deferred because compatible source
artifacts are unavailable. Do not treat zero confirmed duplicates, one-page
fit, unchanged scores, or successful horizontal restoration as whole-résumé
quality approval.

## B2.54f architecture investigation and partial recovery checkpoint (NOT accepted)

Status: **Partial recovery checkpoint — awaiting Python 3.13 execution environment and B2.54f acceptance before starting B2.54e-R1 or B2.54d-R1.**

### Environment verification (WSL2 sandbox `JobAIHelper-Py313`, Ubuntu 24.04.5 LTS)

| Check | Status | Observed details |
| --- | --- | --- |
| Git repo & branch | PASS | `git 2.43.0`, branch `feat/resume-optimizer-cache`, HEAD `7f43036a72cd384cb6b9102a7aeebc91aff9a138` (45 modified tracked, 6 untracked, 0 staged) |
| Python interpreter | PASS | `.venv/bin/python` (`Python 3.13.18`, symlinked into `$HOME/.cache/uv/python/`) |
| Project dependencies | PASS | `uv pip check --python .venv/bin/python` — 129 installed packages compatible (`uv venv` omits `pip`) |
| SQLite disposable DB | PASS | `sqlite 3.55.0`; WAL-mode temp file create/tx/rollback verified |
| Isolated artifact & cache dirs | PASS | `.validation-work/`, `/tmp`, and `$HOME/.cache` writable; `7.6Gi` RAM (`6.8Gi` available), `2.0Gi` swap, `951G` disk free |
| Streamlit startup | PASS | Synthetic local server `/_stcore/health -> ok` + Chromium click interaction verified (`JOB_AI_HELPER_OFFLINE_ONLY=1`, `XDG_CONFIG_HOME=<tmp>`) |
| Playwright browsers | PASS | `$HOME/.cache/ms-playwright`: Chromium `161.0.8219.4` headless OK; Firefox `162.0.1` headless OK with writable temp `HOME`/`XDG_CONFIG_HOME`/`XDG_CACHE_HOME` |
| Native document rendering | PASS | `/usr/bin/soffice` with `-env:UserInstallation=<tmp>` DOCX→PDF conversion + `pymupdf` readback OK; Liberation and Carlito fonts installed (Linux-native rendering ≠ Windows parity) |
| Offline LiteLLM | PASS | `litellm 1.115.0`; set `LITELLM_LOCAL_MODEL_COST_MAP=True` offline to skip GitHub cost-map DNS attempts |

### Cache invalidation and innovation-wording static checks

- `tailoring/evidence_intelligence_cache.py` (`requirement_screening_policy`, L168) and `tailoring/optimizer_candidate_keyword_cache.py` (`candidate_keyword_policy`, L12) both hash `analysis_stability/b229_interpersonal.py`, `tailoring/phase9f_scoring_policy_registry_v312b2190.py`, and `sys.version_info[:3]`. Switching from Python 3.14 to 3.13 or updating the `b229_interpersonal` v1→v2 policy edge automatically isolates/invalidates those cache layers.
- `tests/test_b229_interpersonal.py` (`test_compound_innovation_initiative_and_teamwork_need_distinct_evidence`, L88–96) expects `novel workflow` to earn `direct` while teamwork-only earns `transferable`. `_INNOVATION_EVIDENCE` excludes bare `innovative`/`innovation` buzzwords by design; validate whether concrete verb+noun forms warrant expansion only during live B2.54f acceptance.

### Separate tracked regression

- Reported broken **Cover Letter** functionality is tracked separately in `B252c4_Evidence_Cache.md` (`Separate functional regression task: Cover Letter`) so it is not lost during optimizer work.

### Confirmed Codex B2.54f findings (from saved audit and logs)

- `b254f-app163-scoring-audit.json`:
  - Saved 72-point collaboration total = two Core `direct` rows (`req_016aa7f6de2d` and `req_53a9e3829ce0`), 36.0 pts each, sharing the single evidence ID `evidence_dbfdd8d74ede`.
  - Current `analysis_stability.b229_interpersonal` v2 replay gives `req_016aa7f6de2d` = `direct` (36.0 pts if same formula) and `req_53a9e3829ce0` (`facets: ('teamwork', 'innovation', 'initiative')`) = `transferable` (19.8 pts if same formula).
  - Saved concrete achievements `C++ asset manager` and `FMOD` both have `supported_requirement_ids: []` and `evidence_value: 0.0`.
  - JD extraction improved from 10 saved canonical requirements to 32 current (31 score-eligible, 1 non-eligible `training_outcome` benefit). 23 `role_responsibility` rows were recovered. The unresolved compound technology requirement retains `[".NET", "C#"]` with `technology_scope_status: "MIXED_SCOPE"`.
- Saved test logs produced before interruption:
  - `b254f-ci-refresh.log`: 8/8 original CI failures passed in 5.513s.
  - `b254f-ci-supporting-tests.log`: 38/38 supporting tests passed in 21.757s.
  - `b254f-focused-tests-v4.log`: 1 error (`test_checkbox_first_click_and_native_stability` AppTest timeout at 3s); fixed by `run(timeout=10)` in `tests/test_b227a1_base_final_aggregate_cards.py`.
  - `b254f-focused-tests-v5.log`: 83/83 passed in 11.600s.
  - `b254f-ui-tests.log`: 3/3 passed in 2.242s.
  - `b2550-base-preservation-tests.log`: 12/12 passed in 7.336s.

### Defects found and fixed during recovery

- `tailoring/phase9f_base_final_aggregate_ui.py`:
  - Removed `html.escape(...)` inside plain-text `st.caption(...)` calls (which would display literal HTML entities such as `&#x27;` or `&amp;` for text containing apostrophes/ampersands/brackets).
  - Guarded `sha256(raw_jd.encode('utf-8'))` against `raw_jd` being `None` in the mismatch diagnostic block.
  - Passed `score_context` to `_render_native_score(...)` inside the `ValueError` fallback path so generation/receipt freshness context is not dropped.
  - Corrected the calculation caption so it matches actual behavior (base points and multipliers are displayed alongside the `Replay matches saved` flag, not hidden when they fail to reconcile).
- `tailoring/phase9f_base_final_aggregate.py`:
  - Parsed `group_weight_fraction` and `saved_coverage_points` independently in `saved_rank_calculations(...)` and rejected non-finite floats (`math.isfinite`), so a missing `saved_coverage_points` does not discard a valid `group_weight_fraction`.

### Remaining B2.54f blockers (before B2.54e-R1)

1. **Scoring-policy version drift (not modified without full venv test run)**: `analysis_stability/b229_interpersonal.py` defines `VERSION = "v312b229d-interpersonal-evidence-v2"`, while `tailoring/phase9f_scoring_policy_registry_v312b2190.py` still defines `B229D = B229C + "-v312b229d-interpersonal-evidence-v1"` (and `DEFAULT_NATIVE_SCORER = P3C2D3` inherits `v1`). As a result, `SCORING_VERSION` in `b254f-app163-scoring-audit.json` still reports `v1`. A reviewed exact policy edge (`v1 -> v2`) and fixture update must be verified in the supported Python environment before accepting B2.54f.
2. **WSL sandbox runtime block**: Re-running the focused/UI tests, isolated Streamlit App 163 UI inspection, and capturing live UI evidence require executing with `.venv\Scripts\python.exe` on Windows or a Linux Python 3.13 venv with `streamlit`, `python-docx`, and `pytest`.
3. **Innovation evidence wording recall**: `_INNOVATION_EVIDENCE` matches `innovated`/`innovating`/`invented`/`novel`/`original approach`/`new approach`/`created a new`, not `innovative` or `innovation`. Verify intentionally whether adjective forms should stay excluded to prevent buzzword self-claims.
4. **Saved App 163 project records**: Still lack authenticated project-to-requirement links and project JD relevance scores (re-extraction/reranking belongs outside read-only B2.54f inspection).

Stop at the B2.54f acceptance checkpoint before starting B2.54e-R1.

## B2.54f & B2.54e-R1 durable regression protection mappings (for B2.55.0)

| Defect class | Authoritative files | Dependent components | Focused tests / verification | Representative artifact / validation level |
| --- | --- | --- | --- | --- |
| Policy version drift without downstream identity update (`b229_interpersonal` v2 vs `P3C2D3`) | `analysis_stability/b229_interpersonal.py`, `tailoring/phase9f_scoring_policy_registry_v312b2190.py`, `tailoring/phase9f_policy_transition_v312b215c.py` | `SCORING_VERSION`, Phase 8 freshness, `evidence_intelligence_cache.py`, `optimizer_candidate_keyword_cache.py`, `phase9f_starting_source_ranking` | `tests.test_context_stack_p3c2.ContextStackTests.test_exact_upgrade_path`, `tests.test_qualification_duration_p3c2a.QualificationDurationTests.test_native_scorer_hook`, `tests.test_phase9f_starting_source_ranking.Phase9FStartingSourceRankingTests.test_pinned_ranking_identity_contract`, `tests.test_phase8_auto_verification` | App 162 `ver=104`, App 163 `ver=107` (must stay `current=False` under `P3C2D4`); unit + disposable DB check |
| JD structure version change without compatible fingerprint pin (`v1.0.3` → `v1.0.4`) | `analysis_stability/jd_section_inference.py`, `tests/b213_policy_support.py` | `stable_evidence_scoring.canonicalise_requirements`, input fingerprint | `tests.test_jd_structure_fingerprint_compat.JDStructureFingerprintCompatibilityTests.test_combined_structure_and_scoring_currentness_contract`, `tests.test_b254f_scoring_explainability` | App 163 Synapxe JD (`32` canonical / `31` score-eligible); unit |
| Streamlit `AppTest.from_function` closure/scope omission (`JD_HASH`) | `tests/test_b227a1_base_final_aggregate_cards.py` | Base-vs-Final aggregate card UI harness | `tests.test_b227a1_base_final_aggregate_cards.AggregateTests.test_checkbox_first_click_and_native_stability` | Controlled AppTest + standalone shared-component Playwright UI (production `app.py` route not yet exercised end-to-end) |
| Tabless bold project headings causing silent zero-project uniqueness audit | `tailoring/final_uniqueness_b249d.py` | Phase 8 uniqueness receipt, `resume_quality_inspector_b254e` | `tests.test_resume_quality_inspector_b254e.ResumeQualityInspectorTests.test_tabless_bold_project_headings_and_incomplete_readback_fail_closed` | Exact migrated App 163 DOCX artifacts (`selected-base-source.docx` 5/13, `app163-final-download.docx` 3/9, `v3/after.docx` 5/12); native readback |
| Unsupported/incomplete inspection appearing clean (`confirmed=[]` with `status != 'checked'`) | `tailoring/resume_quality_inspector_b254e.py`, `tailoring/final_uniqueness_b249d.py` | Acceptance gate (`acceptance_eligible`) | `tests.test_resume_quality_inspector_b254e.ResumeQualityInspectorTests.test_tabless_bold_project_headings_and_incomplete_readback_fail_closed`, `test_final_document_inspection_is_not_overall_quality_approval` | Unit + exact migrated DOCX |
| Repeated comma-separated tool list in project header context | `resume_builder/project_header_format.py` | Header formatting, line wrapping & vertical/horizontal space utilization | `tests.test_resume_format_style_policy.ResumeFormatStylePolicyTests.test_project_header_deduplicates_comma_separated_tool_context` | App 163 `v3` payload rebuilt into `.validation-work/b254e-r1-repaired/repaired.docx` (saves 1 wrapped header line); native readback |
| Compound Skills alias duplicate (`Git/GitHub` + `GitHub`, preserving `GitHub Actions`) | `tailoring/technology_display.py` | `skills_payload`, `audit_docx_display`, Phase 8 `technology_display_audit`, Skills line count/space | `tests.test_resume_format_style_policy.ResumeFormatStylePolicyTests.test_compound_skill_alias_dedupes_without_merging_github_actions` | App 163 `v3` payload rebuilt into `.validation-work/b254e-r1-repaired/repaired.docx` (removes `Tools: GitHub` line); native readback |
| `B2.54d-R1` five standardized Skills categories (`Programming Languages`, `Frameworks & Libraries`, `Databases & Data`, `Tools & Platforms`, `Technical Skills`) & removal of ad-hoc `Languages & Frontend` merges | `tailoring/technology_display.py`, `tailoring/stable_tailoring_ranking.py`, `tailoring/skills_section_tailor.py`, `tailoring/adaptive_skill_selection_v2.py`, `tailoring/joint_gap_campaign_b228d5.py`, `tailoring/b228h_candidate_search.py` | `generation_policy_identity` (`SKILL_RANKING_VERSION`, `technology_display.VERSION`), `fit_policy_identity`, `audit_docx_display` (`category_order_valid`, `unclassified_skills`) | `tests.test_b254d_skill_generation_categories`, `tests.test_b228d5_joint_gap_campaign`, `tests.test_b228h_complete_search`, `tests.test_resume_format_style_policy` | Bounded compacted DOCX/PDF renders under `.validation-work/b254d-r1-native/` and `.validation-work/b254e-r3-p1-iso/` for App 163 and App 162 |
| Default `paragraph_spacing` (`10 pt`) overwriting compacted DOCX layout during section replacement | `resume_builder/docx_projects_skills_replacer.py` (`replace_projects_section`) | Native 1-page fitting & vertical space recovery (`source_template` preserves `1.8 pt` / `0.7 pt` and recovers `12.80 pt` on App 163 v3) | `tests.test_resume_format_style_policy.ResumeFormatStylePolicyTests.test_source_template_spacing_preserves_compacted_layout_and_five_cat_skills` | App 163 `v3/after.docx` → `.validation-work/b254e-r3-p1-iso/4_combined_source_template_5cat.pdf` (`pages=1`, `unused=58.63 pt`) |
| Unintended achievement truncation when `max_bullets_per_project` is applied below selected fitted count (App 162 `11 → 10` was **test-induced truncation**, not corrupted production payload) | `resume_builder/docx_projects_skills_replacer.py`, `tailoring/final_uniqueness_b249d.py` | Exact-document readback & fail-closed `incomplete_project_readback` | `tests.test_resume_format_style_policy.ResumeFormatStylePolicyTests.test_exact_reconstruction_retains_all_four_selected_achievements` | App 162 `gen=7d5ba1fc1d26455bb4d62034f2f6b61e` (`5` projects / `11` bullets; exact fitted Skills from `fit_result_json.tailored_skills_used`) |
| Layout-aware reduction dropping distinct technical achievement instead of low-value Skill | `resume_builder/docx_projects_skills_replacer.py` (`_choose_layout_aware_reduction`), `resume_builder/fitting_provenance.py` (`PHASE6C_SEARCH_ALGORITHM_VERSION`), `tailoring/unified_content_quality_b243.py` (`project_contribution`), `tailoring/final_uniqueness_b249d.py` (`v5-tabless-headings`) | Phase 6C local refinement reduction, 3-state unevaluated ranking (`0`/`1`/`2`), `marginal_activity_facets` priority over raw Skills count, `audit_fit` `expected_projects` propagation, and `fit_policy_identity()` | `tests.test_b254e_r3_quality_reduction.QualityAwareReductionTests` (5 tests: `low_value_skill_removal`, `app162_disposable_record`, `unevaluated_candidate_ranks_after_evaluated_nonregressing`, `declared_skill_does_not_erase_demonstrated_project_facet`, `audit_fit_propagates_expected_projects_and_policy_versions_bumped`) | App 163 Base vs `v3` vs CI-restored counterfactual; App 162 `tv id=444` (`7d5ba1fc...`) |

### Missing coverage / broader validation still required

- Production `app.py` Streamlit route end-to-end replay for App 163 (standalone shared-component harness was verified; full route with live session state remains pending).
- Full `B2.54e-R3` quality-aware reduction integration inside `_choose_layout_aware_reduction` and cross-section space reinvestment (currently verified via shared `B2.43` `compare()` on App 163 Base vs v3 vs CI-restored counterfactual).
- Integrated `App 162` historical incumbent protection under `tools/b247a_cross_profile_benchmark.py` / `tools/manager_replay_v2.py` and `App 26` (`keith26`) native acceptance (blocked pending compatible source data from the private Windows `B250g2` cohort packet).

## B2.54-RC1 cross-platform regression stabilization mappings

**Final cumulative 18-module targeted run** (`.validation-work/b254-rc1-cumulative.log`, `HEAD=543c700a4b9a188fd89396844efd69c57b7233e5`, working-tree diff SHA-256 `996217009c92e7b0df7439543a7bcaa9a62121f13b12a15179e3f1d949217fed`): **252 tests executed — 251 passed, 0 failed, 0 errors, 1 skipped (`EXIT=0`, `210.212s`)**. Backup: `.validation-work/backups/b254-rc1-final-20261225` (`32` files, `SHA256SUMS.txt` `d9ab9e89...`). Note: earlier `249 + 3 + 1` wording miscounted subtests; the exact `unittest` count on the final state is `251 passed + 1 skipped = 252`.

| Failure class | Root cause | Authoritative files | Production vs fixture fix | Protective tests |
| --- | --- | --- | --- | --- |
| `ValueError: Stale/incompatible analysis: jd_structure_inference_version` (~29 failures/errors across taxonomy & calibration suites) | `historical_receipt_policy()` pinned `scoring_version` to `LEGACY` without pinning `JD_STRUCTURE_INFERENCE_VERSION` to the historical fixture's `v1.0.3`; `live_analysis()` omitted `jd_structure_inference_version` | `tests/b213_policy_support.py`, `tests/test_per_jd_taxonomy_status.py` | Fixture/test-harness only (historical bytes untouched; freshness checks untouched) | `tests.test_per_jd_taxonomy_status`, `tests.test_scoring_eligibility_calibration`, `tests.test_initial_analysis_explainer` |
| `fixture_003` unheaded role obligations misclassified as `training_outcome` (`score_eligible=False`) | `classify_jd_statement_semantics()` scanned all `training_patterns` across parent `source_context`, letting `"gain exposure"` / `"opportunity to learn"` taint real sibling responsibilities | `analysis_stability/stable_evidence_scoring.py` | Production fix (restrict `source_context` matching to the specific `programme_training_pattern` + `"get/gain/have/receive access to"`) | `tests.test_jd_atomic_requirement_decomposition.JDAtomicRequirementDecompositionTests.test_fixture_003_unheaded_parent_group_conserves_core_weight`, `tests.test_b254f_scoring_explainability` |
| NCS `single_newline` (20 vs 12 reqs) & structural selection `important_content_outside_job_region` | Added `graduat(?:e|ing|es|ed)?` to `_QUALIFICATION_RE` caused `"Your role is only the beginning"` to be inferred as a `requirements` heading over unbulleted paragraphs | `analysis_stability/jd_section_inference.py` | Production fix (remove `graduat(?:e|ing|es|ed)?` from `_QUALIFICATION_RE` while keeping `infer_responsibility_subheading`) | `tests.test_phase9f_ncs_419_compatibility_v2`, `tests.test_phase9f_ncs_419_compatibility_v2_2`, `tests.test_job_finder_structural_text_selection` |
| `test_fitting_input_snapshot` `fitting_policy_version` mismatch | Missing `+PROJECT_HEADER_VERSION` suffix in expected constant | `tests/test_fitting_input_snapshot.py` | Test-only (import production constant `resume_builder.project_header_format.VERSION`) | `tests.test_fitting_input_snapshot.FittingInputSnapshotTests.test_snapshot_carries_policy_search_and_explicit_minimum_skills` |
| `KeyError: 'Programming'` & compact Skills display heading | `DISPLAY_CATEGORIES` used `"Programming Languages"` instead of compact `"Programming"` | `tailoring/technology_display.py` (`resume-technology-display-v5-compact-programming`), `tailoring/stable_tailoring_ranking.py` (`phase6b1-skill-ranking-v7-compact-programming`), `tailoring/skills_section_tailor.py` | Production display contract update + dependent test updates | `tests.test_b250c6_achievement_regressions.TechnologyDisplayTests.test_skill_display_is_idempotent_and_preserves_capabilities_and_rank_data`, `tests.test_b254d_skill_generation_categories` |

## B2.54-RC2 CI regression stabilization mappings (`fc4fc08` / PR #4 merge `b966e50`)

Both `ubuntu-latest` (`4,761` tests, `1111.989s`, `skipped=5`) and `windows-latest` (`4,761` tests, `1914.802s`, `skipped=6`) reported the exact same **5 unique failing tests (9 failure entries including 5 subtests)**. Zero production changes were required; all 5 were outdated test expectations/fixtures:

| Failing test | Root cause | Fix (fixture/test-only) | Verification |
| --- | --- | --- | --- |
| `tests.test_all_canonical_sequence_regressions_v1.GenerationSequenceIdentityTests.test_python_unittest_is_ingested_but_top_n_can_exclude_it` | Under the 5-category taxonomy, `Python unittest` (`Frameworks & Libraries`, order 1) beat `GitHub` (`Tools & Platforms`, order 3) on an exact score tie (`77 == 77`); removing `_CATEGORY_ORDER` from `rows.sort()` would break `B2.54d`'s `PostgreSQL > Kubernetes` tiebreak. | Kept `_CATEGORY_ORDER` and `SKILL_RANKING_VERSION` unchanged; added an explicit frozen-baseline `direct` `GitHub` requirement (`resume_profile.skills.tools`) so `GitHub` outranks `Python unittest` when `max_items=1`. | `27/27 OK` (`1.752s`, `.validation-work/b254-rc2-recheck.log`) |
| `tests.test_b228a_adaptive_skills_retention.AdaptiveRetentionTests.test_legacy_balanced_manual_and_rejection` | Asserted `select(source, mode="legacy") == source`, predating `B2.54d` applying `skills_payload()` display normalization on `legacy` mode without reselecting. | Compare against `skills_payload(source)` and assert `source` is not mutated. | Passed in `.validation-work/b254-rc2-targeted.log` |
| `tests.test_document_grounded_analysis.FinalDocumentTests.test_fitted_approval_requires_current_uniqueness_for_same_bytes_and_legacy_profile` | Test overwrote `path` with `[second, BULLET]` (2 bullets) and `[BULLET, BULLET]` while `tailored_projects_used` still held 1 bullet; `audit_fit()` now propagates `expected_projects` and correctly returned `incomplete_project_readback`. | Updated `state["fit_result"]["tailored_projects_used"]["recommended_projects"][0]["draft_bullets"]` to match each written DOCX (keeping `audit_fit` fail-closed). | Passed in `.validation-work/b254-rc2-targeted.log` |
| `tests.test_full_pool_guard_b231a1.FullPoolOptimizedPolicyTests.test_screens_dynamic_pools_and_deduplicates_only_equivalent_skill_names` (`count=71,131,256,500,641`) | Filtered `line["category"] in {"Tools", "Cloud & DevOps"}` instead of `"Tools & Platforms"`. | Updated category filter to `== "Tools & Platforms"`. | Passed in `.validation-work/b254-rc2-targeted.log` |
| `tests.test_phase9f_tailoring_execution_streamlit.Phase9FTailoringExecutionStreamlitTests.test_fresh_full_uses_normal_generations_without_session_wide_settings_lock` | Mock `_fit_writer` wrote a stub DOCX with no `PROJECTS` section while claiming 1 fitted project/bullet; `audit_fit()` returned `incomplete_project_readback`, tripping Phase 8 `review_required` and `receipt_policy_is_current() == False`. | Updated mock `_fit_writer` in `tests/phase9f_tailoring_execution_streamlit_harness.py` to render the `PROJECTS` section and `draft_bullets` plus `SKILLS` matching `kwargs["tailored_projects"]`. | Passed in `.validation-work/b254-rc2-targeted.log` |

## B2 actual App 163 same-Base recovery checkpoint

Using a SQLite backup copy of `.validation-work/manual-admin/data/applications.db` at `.validation-work/manual-admin-b2-disposable/data/applications.db`, I exercised the real `render_phase9e_blueprint_selection()` caller, `render_transition_preview()`, registered transition classifier, and `reconfirm_existing_tailoring_base()` backend via Streamlit AppTest. The original manual-admin DB was not changed.

Persisted App 163 entered stale with exact JD SHA-256 `fe532f698824aaa6f1da6d25a3adde26d5a93a7d6fcd5557c11c61cc5e1a391a`, historical scope count 10/fingerprint `88265bd205e313f05740f316cea193d21fce6862de7c50de3d5c03cdfba1aee8`, scorer ending `experience-and-test-witness-v1`, and extraction `jd-structure-inference-v1.0.3`. Its selected Base is master version `23737b22b5965943aec70968dafd530b` v6, source fingerprint `23737b22b5965943aec70968dafd530b0bd0df8ca2975cb0d2b86abb8b57cfaf`, DOCX SHA-256 `c213594678f8df44fe12a8a9939995f4bb49cd3f2cf0b9bcc5b645391e150c27`; confirmation intensity was Full. The current authenticated parser produced 32 requirements, scope fingerprint `24f45fc53eb740bedc2b4dbc1a7901d45ec43f0f6a5aa00f7429253b4c3663e6`, extraction `jd-structure-inference-v1.0.4`, and deterministic recommendation `full_regeneration`.

AppTest observed the recovery action; it was disabled until the acknowledgement checkbox was checked. After explicit confirmation, the backend authenticated and retained the same Base and Full intensity, persisted a new decision and confirmation revision, and prepared the current Phase 9F execution without generation or fitting. Reloading from the disposable DB returned `status=current`, `can_generate=True`, and `full_regeneration`. Existing counts of tailored versions (3) and Phase 8 receipts (2) were unchanged. Decision history changed from 1 to 2, confirmation revisions from 0 to 1; the original decision and confirmation remain in the database. No provider call or native render occurred.

The test harness warning that LiteLLM could not access its remote price map was blocked network access; no provider endpoint was called. Current UI eligibility is verified through the real Phase 9E resolver, not by clicking generation or fitting actions.

### B2.1 no-execution-row App 163 replay

Created `.validation-work/manual-admin-b2-noexec/data/applications.db` by SQLite backup from the preserved manual-admin reference, then deleted only App 163's `phase9f_tailoring_executions` row in that disposable copy (1 row to 0; integrity check `ok`). The production caller, preview, classifier and reconfirmation backend were exercised with Streamlit AppTest. The recovery control appeared, remained disabled before acknowledgement, became enabled after acknowledgement, and succeeded. Reload resolved App 163 as `current` and `can_generate=True`. Neither generation nor fitting was clicked. This replay confirms same-Base recovery without a Phase 9F execution row, fitted output, or current Phase 8 receipt.

### B2.1b actual production Streamlit control verification

Reused the already recovered no-execution disposable database at `.validation-work/manual-admin-b2-noexec/data/applications.db`; this check did not recreate or alter the fixture. The reusable Playwright verifier `.validation-work/manual-admin-b2-noexec/verify_controls.py` launched the repository's actual `app.py` from that workspace on `127.0.0.1:8592`, opened application 163, and waited for the completed `Fitting and saved results` workflow render. It did not click either generation/fitting action. The app and browser used the disposable workspace; no production database was selected or written.

Actual rendered assertions (5 passed, 0 failed):

- App 163 was loaded and identified in the rendered application session.
- `Generate Projects + Skills` was present and visible, but disabled. The actual rendered Phase 9F checkbox `I understand this starts paid Projects/Skills generation for the enabled sections.` was present and unchecked. This is the expected explicit paid-generation acknowledgement gate. It was deliberately left unchecked; no provider call was initiated. An operator who intends to generate must review and check that acknowledgement before the control becomes eligible.
- `Generate and Fit Tailored Resume DOCX` was present, visible, and enabled. No click was made. The sidebar explicitly showed `Active score: No loaded working draft or current approved résumé.` The page also reports `Historical generation unavailable: Phase 9F normal execution generation binding is missing or duplicate`; this refers to the historical generation binding. The fitting handler's normal-generation path separately requires a completed normal generation (`Load a completed normal generation before running Build and Fit.`). Therefore, the enabled fitting control is not evidence that fitting can run immediately: the expected workflow prerequisite is to complete an explicitly acknowledged Projects + Skills generation first. This check did not invoke the handler or initiate any work.
- No browser page errors occurred, and the verifier confirmed that no generation or fit action was clicked.

Reproduction command from the repository root:

```powershell
.\.venv\Scripts\python.exe -B '.validation-work/manual-admin-b2-noexec/verify_controls.py'
```

The script saves machine-readable control states and assertions to `.validation-work/manual-admin-b2-noexec/controls-verification/result.json`, rendered page text to `page-text.txt`, a page screenshot to `app163-controls.png`, individual control screenshots to `generate-projects-skills.png` and `generate-fit.png`, the acknowledgement screenshot to `paid-generation-acknowledgement.png`, and Streamlit output to `streamlit.log`. The final run completed in 112.28 seconds with `PASS`, exit code 0, five assertions passed, zero failed, and zero browser page errors. Both target controls were visible, Projects + Skills was gated by the unchecked acknowledgement, Generate & Fit was enabled, and the action-click count remained zero. Screenshot evidence is private validation output and is not part of the repository diff.

This verifies rendered control state and its visible prerequisites after reload. It does not establish an uninterrupted production generation or fit, does not verify the post-acknowledgement enabled state, and does not treat the old missing/duplicate generation binding as current output. No code change was needed for this B2.1b control check; the only gating found for the first control is the deliberate operator acknowledgement, while the next workflow prerequisite for fitting is a completed normal generation.

### B2.1d-A historical lifecycle fixture construction investigation

#### Identity construction and authentication path

- `build_transient_exact_jd_snapshot()` in `tailoring/phase9f_jd_intake.py` validates exact raw JD text, computes `raw_jd_sha256`, source-version identity, canonical JD identity, and profile fingerprint. It calls the canonical scope builder and puts the same rows in both `canonical_requirements` and `canonicalisation.requirements`; the scope fingerprint is computed from compact canonical rows with the production `fingerprint_value()` helper.
- The extraction identity is recorded in the stable scoring snapshot as `jd_structure_inference_version`. It is not part of the persisted JD library row's raw/profile identity. `get_exact_job_description_for_application()` rebuilds the current canonical scope from the linked raw text and profile, so the same source link can legitimately resolve to a new scope after a parser migration.
- `validate_exact_jd_snapshot()` in `tailoring/phase9f_starting_source_ranking.py` rechecks raw hash, source-version identity, IDs, scope fingerprint, and semantic fingerprint. It separately recomputes the fingerprint from `canonicalisation.requirements`. This prevents a test from changing only the top-level rows/fingerprint while leaving the embedded canonicalization snapshot behind.
- `rank_starting_resume_sources()` and `prepare_ranking_context()` authenticate the frozen JD scope and immutable source artifacts. The ranking result contains the ranking input fingerprint and selected candidate snapshot. `confirm_phase9f_application_session()` re-creates the authoritative source scope inside its write transaction, checks that its ranking input still matches, and authenticates the selected candidate against the authoritative Base.
- For the synthetic Base, `insert_authoritative_pdf_base()` constructs a local one-page test artifact and commits it with production `commit_prepared_global_master_resume()`. Its immutable source identity includes the Base version and normalized source fingerprint; the artifact SHA and master snapshot are verified when ranking and confirming.
- Confirmation preparation records the selected candidate and explicit intensity. `build_exact_phase9e_decision()` constructs the Phase 9E binding from the linked exact JD and confirmed source; the manager persists the decision and active scope pointer. The section lock scope is part of the decision. Confirmation/event persistence is separate from execution creation, so a confirmed historical application can have no Phase 9F execution row.

#### Why the previous fixture attempt failed

Two attempted paths exposed the boundary. First, patching canonicalization while using the normal saved-JD helper made `build_saved_exact_jd_snapshot()` reject the result because its reconstructed rows no longer agreed with the saved scope. Second, narrowing top-level `canonical_requirements` after the saved snapshot existed raised `Phase9FBRankingError: The exact JD canonicalisation snapshot does not match its frozen scope.` in `validate_exact_jd_snapshot()` at `tailoring/phase9f_starting_source_ranking.py:283`; the embedded `canonicalisation.requirements` still described the prior scope. Both checks are correct. The bounded proof succeeds by constructing the complete historical snapshot once with the production transient snapshot builder under the historical parser behavior, then leaving the raw/profile library record available for current-parser reload.

#### Existing fixture and migration options

1. **Construct the full fixture under a pinned historical policy — recommended.** The existing Phase 9F-E test support already builds and confirms a synthetic Base. For a deterministic synthetic JD whose v1.0.3/v1.0.4 difference is localized to responsibility-subheading inference, the test fixture can temporarily supply the v1.0.3 inference behavior and version while calling the production exact-JD constructor, source-ranking code, and confirmation manager. All canonical scope fingerprints and linked decision identities are then created together. The normal current JD getter can later rebuild the same raw text as v1.0.4.
2. **Reuse a portable historical fixture — not currently available.** The `_snapshot()` fixtures in `tests/test_v312b215c_policy_transition.py` are classifier-only objects and do not carry authenticated ranking, Base, confirmation, or decision identities. The checked-in ranking pins cover ranking identities, not a persisted application lifecycle. `tests/b213_policy_support.py` preserves historical scoring-receipt policy semantics; it does not construct a v1.0.3 JD lifecycle.
3. **Minimal synthetic fixture through authoritative APIs — demonstrated and recommended for the permanent helper.** Persist raw text/profile with the JD library manager, construct the complete historical exact snapshot with `build_transient_exact_jd_snapshot()` under the pinned parser behavior, pass that snapshot through the existing Phase 9F-E ranking and confirmation builders, and let the current getter reparse the persisted raw text after the historical policy context ends. This uses production constructors and validators instead of assembling fingerprints or editing decision rows. A small optional fixture input on `tests/phase9f_e_test_support.py` would make this repeatable without touching production code.
4. **Sanitize the private App 163 replay — unnecessary and less suitable.** The replay proves the real application lifecycle but contains private résumé/application details. Sanitization would also require re-authenticating every source artifact, ranking, confirmation, and decision identity. A small purpose-built synthetic JD and Base are simpler and portable.

#### Bounded disposable construction proof

`.validation-work/b21d_historical_fixture_probe.py` used the existing temporary SQLite fixture and authoritative production JD, ranking, Base, and confirmation APIs. Its synthetic JD has a short `Develop Applications` label followed by two action-led responsibility rows, which v1.0.4 recognizes as a responsibility subheading. Under a test-only v1.0.3 behavior pin, the production constructor creates the complete historical exact snapshot; the raw JD remains unchanged when the current parser is restored.

Probe result: **PASS**. Raw JD SHA-256 was `0e934144c44bc2785fec322c63fedb2f64961974acd3186e2fe6d28c6a8fe97b`; historical/current canonical counts were 4/3 with distinct production scope fingerprints. A real synthetic Base was selected and confirmed, the persisted decision had section scope, the stored JD hash matched the rebuilt current JD hash, and both generation and Phase 9F execution counts were zero. This establishes the fixture-construction route through the existing authentication boundaries; it does not execute the Streamlit recovery caller or reconfirmation backend.

#### Remaining fixture details and test diff audit

The minimum permanent fixture should keep the parser pin scoped to fixture creation only, use a synthetic JD/Base, assert that the history retains the v1.0.3 scope and confirmation, then clear the pin before resolving the persisted application under v1.0.4. It should verify the exact text hash, changed scope fingerprint, unchanged source/Base fingerprint, and zero execution rows before invoking any lifecycle UI. Do not use the registered extraction migration to waive any identity check.

The current `git diff -- tests/test_b229e_same_base_reconfirmation.py` is **56 added lines** (plus two imports), not the 124-line failed integration attempt. Those lines are the existing `StaleReuseUnchangedCallerTests.test_stale_reuse_unchanged_without_execution_reaches_guarded_recovery` regression for the B2.29e caller-gate correction. The failed integrated test was removed; no lifecycle integration test remains in that diff. This caller test intentionally stubs the transition preview to prove production caller routing, and is not lifecycle authentication coverage.

No lifecycle regression was attempted in this milestone. The earlier focused checkpoint remains: `.venv/Scripts/python.exe -B -m unittest tests.test_b229e_same_base_reconfirmation tests.test_v312b215c_policy_transition.PureTransitionTests` — **18 tests passed** in 20.516 seconds under Python 3.14 (repository support target: Python 3.13). The construction probe logged a blocked LiteLLM price-map fetch warning; it made no provider call. No production database was written, and no browser campaign, fitting/render, broad suite, commit, or push was run.

### B2.1d-B permanent integrated lifecycle regression

**Regression mapping:** `tests.test_b21d_integrated_lifecycle_regression.IntegratedHistoricalExtractionRecoveryTests.test_registered_extraction_recovery_through_phase9e_ui` now joins the two B2.29e recovery protections in one portable lifecycle test. It uses the real currentness resolver, real `render_phase9e_blueprint_selection()` caller and Streamlit AppTest controls, real `render_transition_preview()`, registered `classify_transition()`, `reconfirm_existing_tailoring_base()` backend, and fresh Phase 9E/Phase 9F reads. No tested routing, classifier, authentication, reconfirmation, or currentness function is mocked.

**Fixture construction contract:** The test creates an isolated temporary SQLite application through `Phase9FTailoringExecutionTests` and existing Phase 9F-E support. It saves the exact synthetic JD text/profile through `jd_library_manager`, uses the production `build_transient_exact_jd_snapshot()` constructor and existing ranking/confirmation builders, and selects an authenticated synthetic global-blueprint Base. The historical text contains the `Develop Applications` heading and two responsibility rows, yielding four canonical rows under v1.0.3 and three under v1.0.4. The extraction-version and responsibility-subheading behavior pins are active only around `_session()` fixture construction; their patch context exits before any reload, resolver, UI, classifier, or recovery call. No canonical row, scope fingerprint, decision identity, or confirmation row is manually edited. The test asserts identical raw text/hash and JD identity, changed canonical fingerprint, historical Full confirmation, active stale binding, and zero Phase 9F execution rows and generations before recovery.

Opening Phase 9E renders the real recovery preview with generation blocked. The registered extraction transition accepts the 4-to-3 scope change. The acknowledgement control is initially unchecked and the reconfirm action is disabled; after explicit acknowledgement the backend authenticates and preserves the same selected source fingerprint and Full intensity. Reloaded Phase 9E is current with `can_generate=True`, and Phase 9F execution preparation is present. The original decision and confirmation remain queryable. Generation, fitting, and Phase 8 verification are not started.

**Independent defect sensitivity:** The caller fault simulation evaluates the former execution-state predicate against a no-state decision shape, which deterministically suppresses the recovery route; the integrated case independently confirms the real application has no execution row and the actual caller renders its recovery control. The classifier fault simulation suppresses recognition of the v1.0.3-to-v1.0.4 extraction transition while retaining the authenticated changed scope; classification fails closed with “The scoring or JD extraction transition is not registered.” This demonstrates that the scope migration registration is required for the combined recovery. Neither simulation modifies production source or weakens an assertion.

**Focused validation:** Final combined command, using the repository virtual environment on Windows/Python 3.14:

```powershell
.venv/Scripts/python.exe -B -m unittest tests.test_b21d_integrated_lifecycle_regression tests.test_b229e_same_base_reconfirmation tests.test_v312b215c_policy_transition.PureTransitionTests
```

Result: **19 tests passed, 0 failures, 0 errors, 0 skips** in **27.900 seconds** (one integrated regression, six existing B2.29e same-Base reconfirmation tests, and twelve relevant policy transition classifier tests). No provider endpoint was called and no production database was written. The test uses a temporary synthetic Base/JD and controlled Streamlit AppTest; it does not claim native rendering or a production-browser campaign. The checked-in permanent regression is CI-portable and requires no private application fixture.

**Checkpoint limitations:** The integrated lifecycle uses an authenticated synthetic historical fixture. A missing execution database row and missing embedded Phase 9F-D handoff state are distinct conditions; the separate `StaleReuseUnchangedCallerTests` regression protects the original missing-state routing defect. Production generation and fitting were not executed. Python 3.13 cross-platform CI remains to be confirmed. Fitting button and handler eligibility consistency remains a separate pending defect.


## B2.54-V1 App 163 consolidated optimizer acceptance

**Overall decision: FAIL for consolidated optimizer acceptance.** The controlled R3d native result is one page, exact-readback passed, and uniqueness status is checked, but the exact-document production B2.43 comparator reports regression against the authenticated selected Base. Do not promote R3d as accepted. Full evidence, comparisons, matrix, and saved JSON are in `.validation-work/app163-consolidated-acceptance.md` and `.validation-work/app163-consolidated-acceptance.json`.

The selected Base and original historical final are the same exact 5-project / 13-achievement / 35-Skill DOCX (SHA-256 `c213594678f8df44fe12a8a9939995f4bb49cd3f2cf0b9bcc5b645391e150c27`). B2.54e v3 has 5 / 12 / 39 and R3d has 5 / 11 / 71. Exact-document production scoring gives Base/v3 18 / 11 / 80 and R3d 18 / 12 / 67 under the same frozen JD/profile. Each has 32 canonical requirements (31 eligible, one excluded training benefit); R3d has two additional weak matches from broad Skills text and Evidence is 13 points lower. The saved 19 / 13 / 76 row uses a distinct résumé-text input fingerprint; 34 / 28 / 87 uses older policy context. Requirement-level witnesses are in `.validation-work/app163-exact-scoring-replay.json`.

The exact Base-to-R3d comparison identifies two removed Job AI Helper achievements, including the automated regression/audit tooling with GitHub Actions CI. R3d uses 770.31 / 772.69 pt of usable body height with 1.63 pt remaining; mean horizontal utilization is 0.5748 across 63 lines. It displays 71 authenticated Skills. The production quality comparator flags three more generic capability overlaps, one fewer marginal activity facet, and three fewer technical-depth units; `audio systems`, `UI implementation`, and `game systems` repeat demonstrated project facets. Thus measured fit and uniqueness do not establish quality acceptance.

The eight-area matrix is: redundancy PARTIAL; horizontal space PARTIAL; vertical space PARTIAL; quality-aware fitting FAIL; project portfolio PARTIAL; scoring PARTIAL; automatic Phase 8 PARTIAL; historical best-draft protection PARTIAL. Project/JD links are absent, so project relevance and competing-slate values are unavailable. The v3 Phase 8 receipt was produced by an offline manual verifier; R3d has no compatible automatic persisted receipt.


R3d removed these two Job AI Helper achievements from its 13-achievement source: “Implemented Initial-vs-Tailored job-match comparison with stable requirement identities and evidence reconciliation, enabling reproducible before/after measurement of tailoring improvements”; and “Developed automated regression and audit tooling with GitHub Actions CI across Windows and Ubuntu to validate scoring, taxonomy resolution, application sessions, and UI workflows.” The fitter considered 23 candidate states (21 one-page feasible), but its receipt does not preserve per-alternative quality vectors or a ranked alternative table. The exact Base-to-R3d evaluator delta is `[0, 0, 0, 0, 0, +36, 0, -3, 0, -1, 0, -3]`; the added Skills include three project-demonstrated facets (`audio systems`, `UI implementation`, `game systems`).

The acceptance statuses are redundancy **PARTIAL**, horizontal utilization **PARTIAL**, vertical utilization **PARTIAL**, quality-aware one-page fitting **FAIL**, project portfolio selection **PARTIAL**, scoring accuracy/explainability **PASS**, automatic Phase 8 verification **PARTIAL**, and historical best-draft protection **PARTIAL**. Authenticated project/JD links, relation-by-relation redundancy checks, and automatic persisted Phase 8/promotion evidence remain unavailable. See the linked acceptance report for candidate identities, geometry, scoring reconciliation, and detailed assertion evidence.

### R3e correction and technology-first Skills policy reconciliation

**Correction to the preceding historical observations:** the prior sentence that R3d retained the regression/audit/CI achievement is not supported by the latest exact R3d document. The older B2.54e v2 generation (`b254e-app163-conceptual-19f23c74fdfc`, DOCX SHA-256 `02332a5ac13256bec69724f319b6f8b6812660d2eb94c05fa3f5961539f2c3ff`) did retain both disputed achievements. B2.54e v3 (`b254e-app163-conceptual-9722053d1ea8`, `dabf034e37fda2170013e6c93b05133f0b4c1cdef8823ab0e788fa24766beb8a`) retained Initial-vs-Tailored but not CI. Latest R3d (`r3d-app163-full-pool-fba5a1560e84`, DOCX `4108c00057b492141b412bfa2d8ed25c9491598a557b46bce1a9524ca605ac0b`, PDF `ebfbe64dcc5ca99d7bac64562b47a3afcb57610e01dd18fff89921bbb9a8d1d8`) has 5 projects, 11 achievements and 71 Skills. Exact DOCX readback confirms **both** disputed achievements are absent. R3d's saved input has 13 achievements and both bullets. The exact artifact identities and limits are recorded in `.validation-work/app163-r3e-root-cause.md` and `.validation-work/app163-r3e-root-cause.json`.

The available artifacts do not establish why a specific candidate branch preferred removing those achievements over a specific Skill: the tournament records 23 states / 21 one-page feasible, but most intermediate rendered files and per-candidate quality vectors are unavailable. It is not possible to distinguish a better ungenerated candidate from an early screen or a ranking error, or to claim all feasible candidates genuinely regressed. The confirmed issue is policy inconsistency: candidate source provenance is collected but does not separate default visible admission for concrete technologies from internal supported capabilities; B2.43 gives visible Skills count positive vector value, and tuple comparison can label an otherwise tied raw count increase as improvement. Its `regression()` function excludes the count index, so count does not independently block a reduction. Current `tailoring/technology_display.py::DISPLAY_CATEGORIES` and tests also require Technical Skills as a fifth category.

The bounded same-content layout probe rendered 71 items in 63 lines in either four or five categories. Four categories changed bottom slack from 1.63 pt to 1.98 pt and mean horizontal utilization from 0.5748 to 0.5727, without saving a line. In a separate five-category counterfactual, omitting `audio systems`, `UI implementation`, and `game systems` also retained 63 lines and the same vertical extent; mean horizontal utilization became 0.5685. This isolates the two factors: removing the heading did little, and removing the three declarations alone did not recover vertical space. Do not hardcode those capabilities as universally undesirable; in this App 163 record they each had B2.43 JD relevance 0, fallback candidate relevance 3, evidence strength 3, and no matched requirement IDs. Their evidence-library project support is preserved as internal evidence.

R2's policy contract is: visible Skills default to authenticated concrete technologies from any valid source; supported capabilities remain internal by default and may be displayed when production JD evidence demonstrates meaningful coverage missing elsewhere; taxonomy mappings, evidence recognition and JD scoring remain intact. Raw Skills/category counts and repeated generic declarations cannot independently improve whole-resume quality, and a redundant declaration cannot independently displace a distinct demonstrated achievement. Four primary rendered categories are Programming, Frameworks & Libraries, Databases & Data, and Tools & Platforms. Technical Skills is optional and content-driven. The Profile & Evidence fields remain separate; proposed labels are “Supported capabilities — internal evidence mapping” and “Tools / technologies used”, with help text explaining the first maps evidence to internal taxonomy and the second records technologies actually used and eligible for visible résumé Skills/header display. No saved evidence field or record should be deleted or rewritten.

Scoring replay remains Base/v3/R3d `18/11/80`, `18/11/80`, `18/12/67` on exact DOCX paragraph text under one frozen JD/profile. The saved `19/13/76` record has a different résumé-text fingerprint, but the saved provenance does not retain enough source text/bytes to identify whether the difference is benign input scope/normalization, stale state, or a construction defect. Production document-mode Phase 8 binds the fit DOCX hash, reads complete text from that DOCX, then analyzes the actual document; it is the appropriate exact-document input path. R3d itself only passed the bounded native fitter and one-page render. No compatible Phase 8 receipt or downstream `b228_base_preservation.assess_normal_candidate` decision was produced for that R3d generation. There is no evidence it replaced a stronger approved/fitted résumé.

The focused existing test `tests/test_b254e_r3_quality_reduction.py::test_low_value_skill_removal_beats_dropping_distinct_achievement` and project-facet test cover synthetic reduction behavior, but start after skill selection and do not exercise provenance-aware admission, full-pool retention, all horizontal/vertical restoration routes, exact DOCX readback, or final historical-best protection together. `tests/test_b254d_skill_generation_categories.py` currently locks in five categories. Existing relevance/adaptive/compaction/restoration/joint-gap/quality-inspector/Phase 8/Base-preservation suites cover parts but miss the end-to-end policy contract. App 162 regression coverage exists, though its current category assertion also expects five categories. Proposed permanent coverage should use production selection functions with synthetic fixtures and representative App 163, App 162 and App 26 evidence; it should cover field provenance, capability default/exception, technology admission, taxonomy preservation, no count reward, distinct achievements, every restoration path, redundancy, policy/cache invalidation, exact readback and historical-best protection.

Minimal correction sequence: (1) register a versioned policy contract/dependency edge and cache invalidation; (2) carry source provenance to visible admission and implement technology-first defaults with evidence-backed JD capability exceptions; (3) remove raw count rewards and align reduction/compaction/restoration/joint optimization with cross-section redundancy and achievement protection; (4) make the fifth category optional; (5) persist bounded candidate parent/actions, payload, quality vectors and exact render identity, then gate replacement against selected Base; (6) run focused permanent regressions and one bounded actual Generate & Fit acceptance. Do not alter scoring weights or canonical JD requirements. Investigation source paths and function names, evidence matrix, unavailable records and proposed regression list are in `.validation-work/app163-r3e-root-cause.md` / `.json`.

### R2a/b/c component correction checkpoint

**Status: component corrections implemented; consolidated optimizer acceptance still failed and is not claimed.** This checkpoint implements initial and adaptive visible Skills admission, the shared B2.43 quality incentive correction, optional Technical Skills category normalization, and Profile & Evidence labels/help. It does not integrate the policy through the full fitter/restoration/joint-selection pipeline and does not replace the required later actual Generate & Fit acceptance.

**R2a source-aware admission:** added `tailoring/technology_first_skill_admission.py::assess_visible_skill_admission`, version `technology-first-visible-skills-v1`. `stable_tailoring_ranking.build_deterministic_skills_result` applies it before initial display selection. The full deterministic candidate pool and source data remain available for internal evidence/taxonomy mapping; generated ranking rows carry source-field provenance and per-row admission reasons. The generation receipt distinguishes eligible, initially selected, deferred and internal-only candidates, with exact rendered inclusion pending DOCX readback. `adaptive_skill_selection_v2.apply_adaptive_skill_selection` uses the same authority for Legacy, Balanced, Preserve Supported, JD Focused and Full Pool modes. Explicit Manual selection is recorded as user-selected. Concrete identity/category admission works regardless of whether the identity came through a Supported capabilities field; an explicitly authenticated Tools/technologies-used field is also a concrete source. Generic capability-only support stays internal unless existing deterministic JD recognition associates it with meaningful coverage not already conveyed by a stronger non-Skills witness or a higher-ranked candidate. The policy makes no new score, ranking weight or count quota.

**R2b whole-résumé quality:** `tailoring.unified_content_quality_b243.audit` now keeps visible item/category counts only as diagnostics. The legacy vector item-count slot remains constant for tuple compatibility, so increasing raw Skills cannot create an improved `compare()` result. Its relevant-coverage facet now counts distinct requirement identities once, not capability declarations; a declaration without a mapped/literal requirement witness receives no coverage credit. Existing representative-content, distinct project contribution, depth, and regression checks remain. Required/Core scorer weights and canonical requirements did not change. Audited consumers that use the shared B2.43 tuple inherit the correction; other raw counts found in joint search are diagnostics, duplicate-alias penalties, or explicit minimum-size/layout constraints rather than standalone quality rewards.

**R2c display and UI:** `technology_display` uses four primary categories and a separate optional Technical Skills category. It emits only populated groups and remains idempotent. Unclassified items from a generic legacy Tools category stay in Technical Skills unless the deterministic ranking preserves authenticated Tools-field provenance; they are not moved into Tools & Platforms to make a four-category layout. Profile & Evidence create/edit controls now say “Supported capabilities, comma-separated” and “Tools / technologies used, comma-separated.” Help text explains internal taxonomy/JD mapping and that capabilities do not automatically appear in résumé Skills. Existing `skills` and `tools` database fields and records are unchanged.

**Policy/cache versions:** visible admission `technology-first-visible-skills-v1`; skill ranking `phase6b1-skill-ranking-v8-technology-first-visible-admission`; qualification skill ranking `phase6b1-skill-ranking-qualification-v4-technology-first-visible-admission`; adaptive selection `adaptive-skill-fit-selection-v2.4-technology-first`; rendered selection `b228-adaptive-skill-pool-v2-technology-first`; display `resume-technology-display-v6-four-primary-optional-technical`; B2.43 `b2431-marginal-utility-refinement-v4-no-raw-skill-count-credit`. `quality_cache_inspector_b2550f.generation_policy_identity` and `fit_policy_identity` include admission/display and content-quality versions. `tailoring_generation_fingerprint.build_tailoring_input_fingerprint` already fingerprints generation policy identity, so prior cached generated output becomes incompatible without any scoring cache or canonical JD change. Tests assert that a policy-version change changes the generation identity.

**Focused validation:** Windows `.venv\Scripts\python.exe -m unittest` across `test_b254d_technology_first_policy`, `test_b254d_quality_count_incentives`, `test_b254d_skill_generation_categories`, `test_b254e_r3_quality_reduction`, `test_adaptive_skills_v2`, `test_adaptive_skills_symbol_identity_v201`, `test_b228_skill_selection_relevance`, `test_b228a_adaptive_skills_retention`, `test_stable_tailoring_ranking`, `test_unified_content_quality_b243`, `test_b2431_marginal_utility`, `test_b254e_conceptual_redundancy`, `test_b228g_base_preservation`, `test_resume_quality_inspector_b254e`, `test_resume_format_style_policy`, `test_b250c6_achievement_regressions`, `test_full_pool_guard_b231a1`, `test_phase6c_bounded_fitting`, `test_b228d5_joint_gap_campaign`, `test_b228h_complete_search`, and `test_all_canonical_sequence_regressions_v1`: **214 tests passed, 0 failed, 97.954 seconds**. Full captured output: `.validation-work/r2a-b-c-focused.log`. No paid provider call or production DB write occurred. The existing runner emitted a blocked LiteLLM model-price metadata fetch warning and used its local backup; this did not invoke a provider. No full suite or App 163 native campaign ran.

**Remaining R3e-B integration:** use the shared eligibility receipt in `resume_builder.skills_section_compactor.compact_skills_one_step`, `resume_builder.adaptive_skill_restoration`, horizontal packing, vertical reinvestment, `resume_builder.docx_projects_skills_replacer.generate_tailored_resume_copy_fit_one_page`, `tailoring.joint_gap_campaign_b228d5`, `tailoring.b228h_candidate_search`, portfolio reinvestment and final `resume_quality_inspector_b254e`/selected-Base gates. Preserve deferred versus internal-only status through all these payloads, verify exact DOCX readback, keep achievement and Required/Core floors, and protect a stronger historical draft. Those flows can currently consume the preserved internal ranking; this checkpoint does not yet guarantee they exclude ineligible capabilities during restoration or joint candidate generation. The fitter’s existing minimum Skills constraints also need review against the now-optional section. After that integration, run focused regressions including authenticated App 162 and App 26 protection, then require a bounded real Generate & Fit acceptance before any overall optimizer acceptance claim.

## R3e-B1 targeted follow-up (2026-12-26)

The post-R2 review confirmed that primary category membership alone could make a generic label eligible. Admission now requires registered concrete technology identity or authenticated provenance from an explicit technology field; the shared policy version is `technology-first-visible-skills-v3-visible-coverage`. Earlier ranked candidates no longer suppress a capability's incremental coverage unless their key is explicitly present in the current visible set. The added focused test covers both an unselected and a visible earlier candidate. Legacy synthetic saved-ranking provenance and receipt state semantics remain to be corrected and tested; this follow-up does not fabricate historical evidence or alter manual-selection behavior.

The B2.43 quality version is `b2431-marginal-utility-refinement-v5-authenticated-skill-coverage`. Its JD coverage component now requires source-backed ranking provenance. Existing B2.43, selection, reduction, and optimizer comparison modules passed 78 focused tests before the R3e-B1 follow-up; the technology-first policy module passed 6 tests after the follow-up. No saved App 163, App 162, or App 26 receipt was re-used in this milestone, and no native fitting or actual UI acceptance was run.

R3e-B2a redundancy integration, B2b measured horizontal packing, B2c vertical packing, and B3 meaningful reinvestment/joint acceptance remain unimplemented. The next bounded work must first correct legacy receipt distinctions and carry current-visible identity into all actual selection callers, then integrate the existing redundancy and packing authorities into reduction/restoration and final acceptance. Required representative native and production-path validation remains outstanding.

### R3e-B1 completion follow-up

Initial generation calls `assess_visible_skill_admission` with an empty current-visible set because it is constructing a new Skills section. Adaptive Legacy and non-Legacy selection pass normalized keys from the currently displayed `skill_lines`; ranked/deferred/internal candidates cannot suppress coverage. Requirement associations are intersected with the current canonical requirement IDs whose score, evidence and tailoring flags remain eligible. The policy version is `technology-first-visible-skills-v3-visible-coverage`; the quality version is `b2431-marginal-utility-refinement-v5-authenticated-skill-coverage`.

Removed temporary `authenticated_saved_ranking`/`authenticated_saved_resume` provenance. Candidates missing source fields now receive `unsupported_provenance` treatment and cannot gain automatic visible admission or B2.43 JD coverage. Legacy receipts derive initially selected keys from the existing displayed Skills, keep other eligible keys separate, list missing provenance, and leave rendered inclusion pending exact document readback. Manual selection remains limited to source-backed ranking rows; it is recorded separately and does not create requirement credit absent valid evidence.

Production caller and regression coverage: `stable_tailoring_ranking.build_deterministic_skills_result` covers initial admission; `adaptive_skill_selection_v2.apply_adaptive_skill_selection` covers Legacy and adaptive modes. Both adaptive paths use currently visible normalized keys; unavailable legacy rows retain their historical display and are marked unavailable without synthetic provenance or JD credit. `tests.test_b254d_technology_first_policy` exercises visible versus unselected coverage, current requirement eligibility, category identity, and policy cache identity. `tests.test_adaptive_skills_v2`, `tests.test_adaptive_skills_symbol_identity_v201`, `tests.test_b228_skill_selection_relevance`, `tests.test_b228a_adaptive_skills_retention`, and `tests.test_b254d_skill_generation_categories` cover Legacy receipts, manual selection, aliases, and authenticated ranking. The full focused command was run after the final changes and passed 85 tests in 8.190 seconds; log: `%TEMP%/b254e-r3e-b1-focused-final.log`. The fitted-lock module was included (6 tests). `git diff --check` passed.

Limitations: the ranking pool does not yet preserve a separate provenance-state enum through all downstream restoration payloads; unavailable source records fail closed. Competing capability candidates can both be eligible when neither is currently visible; quality deduplicates requirement credit, but a later packing/selection stage must deterministically choose the strongest witness. Horizontal/vertical restoration and reinvestment integration, historical best-draft acceptance, and App 163/App 162/App 26 native or actual UI validation remain for later milestones.

## B2a/B3 bounded comparison and integrated follow-up (App 163 vs App 162)

**Purpose and scope.** This comparison reused the exact App 163 selected Base, frozen JD, saved authenticated Skills ranking, and the existing native fitter; App 162 used its saved authenticated generation inputs and current-policy exact-readback receipt. The replay made no provider calls and blocked application-database/network access during fitting. “Successful” for App 162 here means one-page native fitting plus exact readback; it is not a claim of overall optimizer acceptance.

| Measure | App 163 | App 162 | Evidence boundary |
| --- | ---: | ---: | --- |
| Canonical JD rows / eligible rows | 32 / 31; all 31 eligible rows classified Core | 24 / 24; 14 Core, 1 Required, 5 Supporting, 4 Preferred | Rebuilt from each saved frozen JD/profile; scores have different JD identities and are not directly comparable |
| Eligible atomic groups / multirow groups | 29 / 2 (largest group 2 rows) | 20 / 2 (largest group 4 rows) | Existing canonical group identity; App 163 has more separate eligible groups, not more large same-group clusters |
| Pairwise normalized-text overlap diagnostic | 55 pairs share at least 3 normalized words | 20 such pairs | Coarse lexical overlap only; common words do not establish semantic redundancy or repeated coverage |
| Authenticated deterministic Skills ranking pool | 71 | 70 | Saved generation ranking; App 163's old R3d harness explicitly supplied all 71 to the fitter |
| Selected Base / saved fitted projects and achievements | 5 / 13 Base; corrected replay 5 / 13 | 5 / 11 saved fitted result | Exact source/document receipts; the complete competing project candidate slate is unavailable for both |
| Visible Skills | App 163 R2/B1 Legacy replay: 29 | App 162 saved replay: 33 | App 162 used its historical saved category labels; its result is evidence of fit/readback only |
| Native fit and readback | 1 page, exact readback passed; one render; zero restoration candidates after correction | 1 page, exact readback passed; 68 rendered lines, 770.31 pt extent, 1.63 pt bottom slack | App 163 corrected replay exact DOCX SHA-256 `18ee5980c9395ad11f05565214103544e5def20b92a7472ca70e4a6ef7c405a9`; App 162 DOCX SHA-256 `f569f9cfbcee71f120d9dac8a8f2127b68b15518af88f0f30dc22accbc29d89f` |

App 163 exposed the weakness because its old controlled R3d harness deliberately seeded a 71-item pool, not because the saved deterministic pool was dramatically larger than App 162's. Its frozen JD had eight more eligible canonical rows, all classified Core, and nine more eligible atomic groups; App 162 had fewer rows but two multirow groups including one with four rows. A coarse shared-word diagnostic found more App 163 requirement pairs sharing at least three normalized words, but this is lexical overlap and does not support treating their distinct requirement meanings as redundant. App 163's selected Base contained 13 distinct achievements across five projects. The R3d fit then used all 71 Skills and reached a one-page boundary; it dropped two distinct Job AI Helper achievements despite retaining low-marginal generic capabilities. The missing per-candidate renders/vectors mean the old tournament's exact generation/screening/ranking path is still unavailable. App 162's saved one-page replay is a useful fit comparator, but its different requirement breadth, older saved Skills taxonomy, and scoring identity do not provide a controlled quality baseline for App 163.

The corrected production-entry-point App 163 replay applied the shared R2/B1 Legacy selector to the authenticated ranking before fitting. The selector reduced visible Skills from the old 71-item injected payload to 29. Exact DOCX readback retained all five projects and all 13 achievements, including both Initial-vs-Tailored comparison and regression/audit/GitHub Actions CI achievements. The result was one page after the initial render; `restoration_candidates_rendered=0`, `restored_change_count=0`. Exact-document B2.43 comparison against the authenticated Base was `equivalent`, with all twelve vector deltas zero and no generic capability overlap in the result. DOCX/PDF identities and the receipt are in `.validation-work/r3d-native/app163-r2b1-legacy-fixed/receipt.json` and `after.docx`/`after.pdf`. The old R3d artifact remains historical evidence only.

**Confirmed integration defect found by this replay.** Before the correction, Legacy admission filtered visible lines but left the saved pre-policy `adaptive_fit_selection` restoration keys intact. The fitter therefore ran six restoration probes from stale state and returned 30 Skills, though the distinct achievements survived. `tailoring.adaptive_skill_selection_v2.apply_adaptive_skill_selection()` now replaces the Legacy adaptive receipt with current admitted, initially selected, deferred, internal-only, unavailable, and pending exact-readback identities. It records `mode=legacy`; `resume_builder.adaptive_skill_restoration.restoration_skill_keys()` consequently does not reopen the Legacy pool. `resume_builder.docx_projects_skills_replacer.generate_tailored_resume_copy_fit_one_page()` then rendered only the 29 initially selected Skills. A production-path regression verifies that stale unsupported `audio systems` / `game systems` entries cannot appear in the current restoration pool or shortlist.

**Redundancy and packing findings.** App 163's removed achievements are distinct by exact readback and remain preserved in the corrected R2/B1 replay. The three cited generic capabilities had authenticated project support but no direct/transferable JD requirement IDs in the saved evidence and were excluded from visible Legacy selection by the current policy. The old four-versus-five category probe changed geometry only negligibly and saved no rendered line; category count was not the principal pressure. The old 71-Skill render used 63 lines and left 1.63 pt bottom body slack, while the corrected 29-Skill render fit with one initial render; a comparable App 163 geometry receipt was not retained for the corrected replay. App 162's 33-item saved result used 68 lines and was also one page. These records do not prove a universal layout rule.

The existing deterministic relationship and claim-facet authorities remain the only redundancy mechanism. Policy identities are `technology-first-visible-skills-v3-visible-coverage`, `b2431-marginal-utility-refinement-v5-authenticated-skill-coverage`, `project-achievement-relationships-v7`, and `b228d5-native-gap-layout-campaign-v1.5-b254d-r1`. The integrated joint reinvestment path in `tailoring.joint_gap_campaign_b228d5.propose()` now refuses a candidate summary when surviving achievements collectively cover its recognized claim facets; this is a bounded use of `tailoring.phase9f_bullet_redundancy.group_coverage_relationship`, with exact-identity protection and native/B2.43 candidate evaluation still authoritative. `tests.test_b228d5_joint_gap_campaign.test_joint_reinvestment_rejects_collectively_covered_summary` drives this through the actual proposal entry point. No new model, embedding service, independent scorer, or application-specific rule was introduced.

| Previously observed failure | Current status |
| --- | --- |
| Visible generic capabilities competing with distinct achievement preservation | Resolved for App 163's R2/B1 Legacy replay: generic-only capabilities are excluded and all 13 achievements remain. |
| Stale Legacy restoration pool undoing technology-first visible admission | Confirmed and corrected in the shared adaptive selection receipt; corrected App 163 replay renders no restoration candidates. |
| Raw Skills count or category count providing an automatic B2.43 quality gain | Resolved in the existing R2 quality authority; this comparison did not change weights or canonical requirements. |
| Four/five-category heading count as the main cause of App 163 page pressure | Not supported: same-content native probe saved no line and changed geometry negligibly. |
| Exact candidate alternative omitted, screened out, or ranked incorrectly in the old R3d tournament | Unresolved: intermediate payloads/ranks were deleted; do not infer one cause from its aggregate 23-state receipt. |
| App 163 project-to-requirement portfolio competition and complete Library project pool | Unavailable: authenticated project/JD links and candidate slate were not saved. |
| Broad deterministic concept recognition across cross-project, cross-section, partial-overlap, and independent corroboration cases | Not established by these application artifacts. Continue using current relationship/facet authorities and add focused cases only where production replay shows a miss. |

**Follow-up boundary.** Existing `B2.43` whole-résumé comparison already protects marginal activity facets and technical depth during Phase 6C reduction; `b228h_candidate_search` and the native fitter already measure candidates against exact layout/quality receipts. The next bounded work should connect the existing relation evidence to those actual selection decisions and test horizontal/vertical reinvestment on synthetic controlled pairs. This comparison does not justify replacing the deterministic mechanism with a new semantic engine. Full Base-versus-Library portfolio alternatives, exact cross-section collective coverage, and a production Generate & Fit / historical-best gate remain outstanding; overall optimizer acceptance remains failed.

**Validation:** the corrected App 163 bounded native replay passed exact readback and B2.43 Base comparison. After the final source correction, this focused command passed **150 tests** in 48.086 seconds: `python -m unittest tests.test_b254d_technology_first_policy tests.test_b254d_quality_count_incentives tests.test_b254d_skill_generation_categories tests.test_adaptive_skills_v2 tests.test_adaptive_skills_symbol_identity_v201 tests.test_b228_skill_selection_relevance tests.test_b228a_adaptive_skills_retention tests.test_phase7_final_fitted_locks tests.test_unified_content_quality_b243 tests.test_b2431_marginal_utility tests.test_b254e_conceptual_redundancy tests.test_b228d5_joint_gap_campaign tests.test_b228h_complete_search tests.test_b228d4_restoration_shortlist tests.test_b254e_r3_quality_reduction tests.test_b228g_base_preservation tests.test_resume_quality_inspector_b254e tests.test_resume_format_style_policy`. The final affected-module rerun passed **36 tests** across `test_b254d_skill_generation_categories`, `test_adaptive_skills_symbol_identity_v201`, `test_b228a_adaptive_skills_retention`, `test_adaptive_skills_v2`, and `test_b228d5_joint_gap_campaign`. An earlier wider 212-test command exposed three tests that correctly require the deterministic saved ranking to remain unchanged; the follow-up removed admission annotations from ranking rows and these complete affected modules now pass. The LiteLLM local model-price metadata warning used its local fallback; no provider call occurred. No full repository suite, broad native campaign, production database write, or `diagnostics/` change was made.

## R3e-B2a bounded review follow-up

The branch checkpoint is `25209db` (directional and collective proposal screening). Review confirmed that complete/joint search and the marginal reinvestment caller compare incoming evidence with same-project survivors after exchanges. Stronger replacements can compete in those exchange paths; adding a conflicting pair is still screened by the native fitter's existing duplicate guard. The direct Phase 6C restoration route had a reproducible gap: a CI/testing summary was restored even though two surviving exact witnesses collectively covered it. `test_restoration_rejects_collectively_covered_summary` failed before the correction (1 failure). `_restore_fitting_change()` now reuses `restoration_coverage()` for removed bullets and for the surviving set of fused-bullet reversals. It retains the existing same-work protection and allows restoration when the collective witness set is incomplete. The fit search identity is updated.

Focused validation on Windows local `.venv` (Python 3.14.4; project CI requires 3.13): 44 existing redundancy/complete/joint tests and 18 fitter integration, fusion and retention tests passed (logs `.validation-work/r3e-b2a-review.log` and `.validation-work/r3e-b2a-fitter.log`). No paid calls or application DB writes. This is focused component validation; full native B2a acceptance remains pending. The next implementation milestone is B2b native horizontal restoration.

## R3e-B2b native horizontal packing checkpoint

**Status:** implementation and focused regression PASS. Native capacity recovery and
candidate execution PASS in the bounded App 26 replay; meaningful whole-résumé
quality acceptance PARTIAL. Integrated manager route BLOCKED by the exact
generation/current-execution binding. B2c, B3 and comparative native acceptance
remain outstanding. The intervening B2a CI priority repair is recorded separately
in `diagnostics/docs/ENGINEERING_FAILURES_AND_LESSONS.md` and passed its 17-module
targeted regression plan. Work then resumed from the preserved B2b checkpoint.

### Production decisions corrected

- `tailoring/full_pool_guard_b231a1.py`, `tailoring/technology_display.py`, and
  `tailoring/adaptive_skill_selection_v2.py`: seed budgets now use the actual
  canonical rendered categories and display labels, including authenticated
  Tools-field provenance, rather than legacy ranking category labels. The
  deterministic saved ranking, eligible pool and source evidence are retained.
  The changed adaptive and full-pool policy identities invalidate incompatible
  old fitting selections.
- `resume_builder/pdf_layout_geometry.py`: native PDF category-tail estimates
  use observed glyph advances in the rendered tail's font style, with a measured
  mean-width fallback and a two-point packing margin. Native layout-cache
  measurement version is updated. Actual PDF one-page/category/line geometry
  remains the acceptance authority.
- `resume_builder/adaptive_skill_restoration.py` and
  `resume_builder/docx_projects_skills_replacer.py`: each deferred or previously
  removed Skill is normalized through the same display authority before layout
  estimation. Aliases that add no actual item and changes that remove an
  incumbent display item are screened. Measured zero-line additions can compete
  using existing mode eligibility; an incumbent already past the optional
  density target can accept a horizontal addition only when exact native line
  count, vertical extent and density are preserved. A pack no longer monopolizes
  the independent singleton and ordinary restoration slots. Native probes
  diversify categories when marginal requirement coverage ties. Cold-render
  duration informs a bounded restoration deadline (45–120 seconds) and the
  fitter leaves unsearched candidates explicit rather than dispatching a new
  native batch with less time than the previous measured conversion required.
- `resume_builder/horizontal_skill_packing_b231a.py` and
  `tailoring/unified_content_quality_b243.py`: the beam measures combined point
  capacity and ranks distinct current requirement identities using B2.43's
  existing authenticated coverage authority. A requirement shared by multiple
  proposed Skills is credited once; count is not a separate beam tie-break.
  B2.43 scoring-vector semantics remain unchanged. Rendered feasible alternatives
  compare the full B2.43 vector before existing restoration efficiency.
- `resume_builder/skills_section_compactor.py` and
  `resume_builder/fitting_provenance.py`: restoration priority uses recorded
  retention value without awarding extra quality for a longer Skill label.
  Equal-priority labels compete by measured width where available; the search
  identity changes to reflect the revised decision path.
- Regression files: `tests/test_evidence_aware_fitter_integration.py` (B2a direct
  collective restoration), `tests/test_b228d4_restoration_shortlist.py`
  (canonical display addition and alias rejection),
  `tests/test_full_pool_guard_b231a1.py` (legacy category footprint),
  `tests/test_horizontal_skill_packing_b231a.py` (glyph widths, distinct
  requirement coverage, probe diversity, label-length neutrality), and
  `tests/test_phase6c_bounded_fitting.py` (one-page horizontal singleton above
  incumbent density target, using native-shaped measured geometry).

### Native measurements and comparative boundaries

The historical `frozen-cohort/keith26` generation `cea403a8...` was saved with
both sections locked and density `none`. An exact fitter replay did not execute
restoration and failed format verification. Two explicitly controlled replays
of its nine-achievement payload produced one page and 17 restored Skills without
changing its 74 lines or 2.53 pt bottom slack, but the exact B2.43 vector and
fixed-document native scores were unchanged. Both inherited the same source-header
format violations and reviewed-equivalent achievement pair. These are controlled
native packing observations, not acceptance.

The newer verified partial packet `.private-replay/latest-confirmed` binds App 26
generation `0c40e56855264f9d8c0af88bf97e319f` to the same Base and JD, with saved
unlocked `maximize` density and stacked headers. Its exact saved-input replay
finished `verified_one_page`, six restoration probes, 15 restored changes, zero
LibreOffice timeouts, and fresh read-only Phase 8 scores 54 Job Match / 54 Core /
28 Preferred / 76 evidence. Exact readback preserved all nine achievements.
Its historical adaptive receipt predates the current admission policy, so this is
a saved-input control rather than evidence of current source-aware selection.
The final exact DOCX SHA-256
`ea1ddacfb336856d279e7ba0c72c25bc61a4b6b9bca2b6dfa110204ef4acc9`
and PDF SHA-256 `60a8c2f93e384083ad2537b6cf427628dd087069196984a18358b433be5bbc67`
have 75 lines, 767.69 pt text extent and 4.53 pt bottom slack. Exact inspection
is stored under `.private-replay/b250g2/r3e-b2b-latest-exact/keith26/`.

The current-policy controlled comparison rebuilds the natural `full_pool_optimized`
selection from that same authenticated saved ranking, stable analysis and
nine-achievement input, preserving the latest saved fitter settings. The old-seed
control uses the committed seed allocator only; the rest of the fitter is the
same revised production path. The Base SHA-256 is
`032524b48efbbe6e77ca40c0f3df52f5d2d6c9cee5d8beeed50b2041100e26cc`, JD SHA-256
`c5753ab510914a6883b1408081f53313a590f0315c1016d13b777b8f9c5544e5`. Both
selected from the same 66 eligible ranking identities; a final selection identity
recheck confirmed the latest source-ranking provenance refactor did not change
the selected, eligible, or deferred keys from the final native replay.

| Measure | Committed allocator control | Revised canonical seed |
| --- | ---: | ---: |
| Initial visible Skills | 21 | 19 |
| Initial rendered lines | 75 | 74 |
| Initial Tools & Platforms lines | 2 | 1 |
| Initial text extent (pt) | 767.69 | 754.49 |
| Initial bottom slack (pt) | 4.53 | 17.73 |
| Actual initial usable space recovered (pt) | — | 13.20 |
| Final pages / exact input achievements preserved | 1 / 9 | 1 / 9 |
| Final rendered lines / bottom slack (pt) | 75 / 4.53 | 75 / 4.53 |
| Final fresh read-only Phase 8 Job Match / Core / Preferred / evidence | 54 / 54 / 28 / 76 | 54 / 54 / 28 / 76 |
| Exact B2.43 initial-to-final comparison | equivalent | equivalent |
| Final exact uniqueness confirmed pairs | 1 | 1 |

The old-seed control's PostgreSQL candidate was evaluated at attempt 9 and
rendered two pages. The corrected seed and candidate-width priority allowed
PostgreSQL to compete at attempt 4 in a native one-page candidate (one extra
line, 13.65 pt bottom extent increase, 4.08 pt remaining slack). It has
authenticated retained-project support and is eligible, but is a project-only
ranked Skill outside the direct JD restoration shortlist. The fitter selected
a more efficient horizontal combination in that round and later an eligible
Prometheus restoration; PostgreSQL was not forced. A subsequent PostgreSQL
trial exceeded one page after the available vertical space was used. The final
replay rendered nine restoration probes, with no timeout, and stopped with
`restoration_time_remaining_insufficient_for_native_batch`. All nine original
achievements were exactly retained. No newly restored Skills earned a distinct
additional B2.43 requirement credit. Current natural selection had already
selected all ten JD/transferable shortlist members; deferred candidates were
support-only or outside the direct shortlist. The exact whole-résumé quality
result was equivalent, so additional source-backed technology breadth and
better packing are not presented as a quality increase.

Old-seed control final DOCX/PDF SHA-256:
`e6f844fcd506bc2a220f7868b767c521908059d842636f1c1863e6237bd45953` /
`ba18ab6f5cb756c99d78c319d1384ad3458e2b4116f8cf950f554d69c10f7807`.
Revised final DOCX/PDF SHA-256:
`d7405a4ed05057f70137d93f02ebe7659be60cb199259c6c45f3fa1ce0bfe247` /
`85eecc93a4c34d977d8669266106c1ec47d53ddb1459f344fa3728e092bdeb41`.
The exact candidates, category slack, full before/after geometry, qualification
context, native receipt, uniqueness and bounded decisions are in
`.private-replay/b250g2/r3e-b2b-old-seed-native/receipt.json` and
`.private-replay/b250g2/r3e-b2b-width-priority-native/receipt.json` with their
paired private DOCX/PDF artifacts. The old-seed control predates the final
label-priority tie-break, which does not affect the initial render comparison.

### Integrated and regression acceptance boundaries

The existing `tools/manager_replay_v2.py` was exercised with the verified
packet copied outside the checkout, an explicit disposable source database
binding and a separate clone. It failed before fitting with `generation does
not match current frozen execution`. Both available disposable Keith DBs have
the exact historical generation owner, but the active execution differs in
execution, confirmation, decision, evidence snapshot and section scope
fingerprints. The only matching active generation is an eight-achievement,
approved density-`none` draft with an unavailable saved DOCX. The source DB and
sidecars hashes are unchanged. The manager replay must not be redirected to a
different active scope or promoted by manually rewriting provenance. Its log is
`.validation-work/r3e-b2b-manager-replay.log`; the receipt location is in
`.validation-work/r3e-manager-location.txt`. Native fitter read-only Phase 8
verification is not proof of automatic Phase 8 in this representative manager
workflow.

Final focused Windows local regression of the packing, geometry, Skills
admission, seed, quality, and direct fitter modules passed 116 tests (exit 0;
`.validation-work/r3e-b2b-final-focused.log`). The final affected fitting,
snapshot, Skills retention, quality reduction and achievement regression run
also passed 62 tests (exit 0; `.validation-work/r3e-final-integration.log`).
B2a and all CI-repair protections
were exercised via the independent 17-module targeted run (exit 0;
`.validation-work/r3e-ci-targeted-execution.json`). The latter retains incomplete
registry verification status because representative lifecycle/native acceptance
is pending. The explicit unstaged registry plan reported unmapped B2b source and
test paths (exit 3); the scoped tests above plus the registry's selected fitter
and snapshot modules exercised those paths. No changes were hidden. The
separate B2a CI registry repair was applied narrowly to its own dependency and
historical receipt bindings; the shared B2b mapping still needs coordination.
Registry validation and all eight strict architecture guards passed locally.
Current local runtime was Python 3.14.4. CI requires Python 3.13. No paid calls,
production database writes, commit or push occurred.

The Windows `run_tests_quick.bat` run completed compilation, all 43 zero-cost
smokes and 1,013 unit tests. Its sole failure was the old v6/v7 test fixture
imported before the priority CI repair (exit 1). The corrected individual,
complete 24-test module, 100 adjacent tests, 17-module registry plan, and final
62-test integration rerun passed afterward. No additional full-suite execution
was started at this incomplete optimizer checkpoint.

Key reproducible Windows commands (the exact captured native commands and
per-candidate reports remain in the private workspaces):

```powershell
.venv/Scripts/python.exe -m unittest tests.test_phase9f_bullet_redundancy tests.test_b228d5_joint_gap_campaign tests.test_b228h_complete_search tests.test_b254e_conceptual_redundancy
.venv/Scripts/python.exe -m unittest tests.test_evidence_aware_fitter_integration tests.test_phase6c_bullet_fusion tests.test_phase6c_retention_regression
.venv/Scripts/python.exe -m unittest tests.test_horizontal_skill_packing_b231a tests.test_b228_pdf_layout_geometry tests.test_b228d4_restoration_shortlist tests.test_full_pool_guard_b231a1 tests.test_adaptive_skills_v2 tests.test_adaptive_skills_symbol_identity_v201 tests.test_b254d_technology_first_policy tests.test_b254d_skill_generation_categories tests.test_resume_format_style_policy tests.test_b254d_quality_count_incentives tests.test_unified_content_quality_b243 tests.test_b2431_marginal_utility tests.test_evidence_aware_fitter_integration tests.test_phase6c_bounded_fitting.BoundedPhase6CFittingTests.test_horizontal_singleton_uses_width_without_worsening_incumbent_density
.venv/Scripts/python.exe -m unittest tests.test_b228a_adaptive_skills_retention tests.test_phase6c_bounded_fitting tests.test_b254e_r3_quality_reduction tests.test_fitting_input_snapshot tests.test_b250c6_achievement_regressions
.venv/Scripts/python.exe tools/b247a_cross_profile_benchmark.py verify --packet .private-replay/latest-confirmed --allow-additional
.venv/Scripts/python.exe tools/b247a_cross_profile_benchmark.py preflight --packet .private-replay/latest-confirmed --case-id keith26 --mode native-fit --allow-additional
.venv/Scripts/python.exe tools/b247a_cross_profile_benchmark.py replay --packet .private-replay/latest-confirmed --case-id keith26 --mode native-fit --allow-additional --scratch .private-replay/b250g2/r3e-b2b-latest-exact --output "$env:TEMP/job-ai-r3e-b2b-latest-exact.json"
.venv/Scripts/python.exe diagnostics/runners/run_targeted_regression.py --unstaged --dry-run
.venv/Scripts/python.exe diagnostics/runners/run_targeted_regression.py --unstaged
.venv/Scripts/python.exe diagnostics/registry/validate_registry.py
.venv/Scripts/python.exe diagnostics/guards/architecture_guards.py --strict --json
.\run_tests_quick.bat
```

The controlled native baseline and current selection used the saved-input
fitter through the private replay adaptations
`.validation-work/r3e-b2b-old-seed-native.py` and
`.validation-work/r3e-b2b-width-priority-native.py` with exact packet bytes,
offline guards and separate output paths; the old-seed variant substitutes only
the committed allocator for the initial comparison. They are disposable
validation scripts rather than tracked production runners.

**Remaining acceptance / next checkpoint:** PostgreSQL now has a verified
one-page alternative, but a stronger final native quality outcome was not
established. One directionally overlapping achievement pair in App 26 remains because
the weaker wording owns an additional saved protected requirement association;
neither ordinary nor native-trial prefit deduplication authorized its removal.
No source evidence was fabricated and none of the nine input achievements was
removed. The next B2c work must recover additional vertical capacity with
authenticated consolidation or permitted formatting, then B3 must evaluate
joint reinvestment against the existing B2.43/native gates. Overall App 163
quality, App 162 unlocked non-regression, representative automatic Phase 8 and
full CI/release acceptance have not been established at this B2b checkpoint.
