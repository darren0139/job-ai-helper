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

### Environment verification (Linux WSL2 sandbox, Ubuntu 22.04.5 LTS)

| Check | Status | Observed details |
| --- | --- | --- |
| Git repo & branch | PASS | `git 2.34.1`, branch `feat/resume-optimizer-cache`, HEAD `7f43036` (45 modified tracked files ignoring CRLF, 6 untracked files preserved) |
| Python interpreter | INSUFFICIENT | Only `/usr/bin/python3` (`3.10.12`); no `python3.13`, `uv`, `conda`, `mamba`, `pyenv`, `poetry`, `pipx`, `mise`, `asdf`, or `docker`. Windows `.venv/Scripts/python.exe` (3.14.4) is incompatible with the Linux sandbox (no WSLInterop) and was not retried |
| Project dependencies | MISSING | `requirements.txt` (`streamlit==1.69.0`, `python-docx`, `PyMuPDF`, `chromadb`, `litellm`, `openai`, `pandas`, `openpyxl`, `pypdf`, `altair`, `github-copilot-sdk==1.0.14`, `python-dotenv`) and `requirements-ci.txt` (`scipy>=1.14.1`, `playwright>=1.50`) not installed in Linux Python 3.10 |
| SQLite disposable DB | PASS | `sqlite3 3.37.2`; `:memory:` and WAL-mode temp file create/insert/select verified |
| Isolated artifact & cache dirs | PASS | `/tmp` writable (`953G` free), brain `scratch/` writable, workspace writable; `7.6Gi` RAM (`6.8Gi` available), `2.0Gi` swap |
| Streamlit startup | BLOCKED | Not installed (requires `streamlit==1.69.0`) |
| Playwright browsers | BLOCKED | `playwright`, `chromium`, `firefox`, `node`, `npm` absent; `~/.cache/ms-playwright` absent |
| Native document rendering | BLOCKED | `libreoffice`/`soffice` absent (`docx_projects_skills_replacer.py:6086`) and `PyMuPDF`/`fitz` absent; only DejaVu/Ubuntu fonts present (no Carlito/Liberation fonts) |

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
