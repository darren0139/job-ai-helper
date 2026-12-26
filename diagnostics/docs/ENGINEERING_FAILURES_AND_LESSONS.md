# Engineering Failures and Lessons

Defect records use stable IDs and distinguish confirmed facts, implemented
corrections, pending coverage, and pending acceptance. Records are limited to
information available from repository files and Git at review HEAD
`f41cfcae9bdbf77972b7cc7936e7c0dce39ea6a1`.

## B2.29e-STALE-REUSE-RECOVERY-ROUTING — Phase 9E/9F stale Reuse Unchanged recovery caller gate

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

## B2.54f-CANONICAL-SCOPE-POLICY-MIGRATION — B2.54f canonical JD scope migration rejected as non-identical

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

## B2.55.0d follow-up — reusable lessons from the validation history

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
copying private résumé text, raw JD, secrets or database records into this ledger.
