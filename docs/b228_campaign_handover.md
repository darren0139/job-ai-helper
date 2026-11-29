# B2.28 adaptive Skills and résumé fitting

Development is on `test/bonus-lifecycle-integration` in `.b228-development`. The daily-use checkout remains at `a94d016` on `stable/bonus-lifecycle`. All application replay used immutable source reads and disposable outputs. The browser used a copied database. The campaign made zero provider or embedding calls and created no remote updates.

## Checkpoints

| Stage | Checkpoint | Changes |
|---|---|---|
| B2.28a-0 and B2.20 CI | `29d1e17` | Ported the stable 256-item Preserve All bound, minimum-eight JD Focused backfill and the stable CI fixture repairs. |
| B2.28a | `5448f92` | Rejoined saved skill evidence to generated and fit-selected project identities. Added read-only App 22 replay. |
| B2.28b | `d33b50a` | Reused the frozen JD, approved technology registry and bounded capability recognition to classify existing Skills candidates. |
| Windows renderer | `eaade14` | Moved LibreOffice profiles into isolated temporary directories and used the console launcher for native rendering. |
| B2.28c | `5b0d925` | Separated initial selection, availability, restoration and section locks. |
| B2.28d-1 | `52cf4a4` | Reused the fitting tournament with bounded iterative restoration, deferred Skills and per-skill receipts. |
| B2.28d-2 | `a35de8e` | Added an opt-in joint challenger to the existing Portfolio native comparison path. |
| B2.28d-3 | `e9bc8a8` | Measured PDF geometry and used category line slack in restoration and native challenger comparison. |
| Fit boundary follow-up | `eefb1ed` | Applied the actual Projects render ceiling when resolving fit-time Skills support and preview. |

Use `eefb1ed` for a supervised development trial. Keep the stable daily-use checkout at `a94d016` pending a clean complete suite in the normal CI environment. The joint option is review-only and requires an explicit opt-in. The existing fitted document and the Phase 8 approval action retain their authority.

## Root causes and source traces

- [Project identity](../tailoring/project_identity.py) and [title resolution](../tailoring/project_title_resolution_v1.py) already resolve stable IDs and reject conflicting or ambiguous alternatives. The saved Skills rows in App 22 had 131 false support flags. Their diagnostic identity index held five generated projects, canonical writer presentations and Evidence Library project names with absent project IDs. The current resolver can recover the unique associations for RequestFlow, Document RAG Q&A Assistant and Bottle in a Flask. The exported evidence snapshot rebuilds 130 candidates, so the fitter uses the archived 131-row admitted pool and recomputes associations from that archive.
- [Adaptive selection](../tailoring/adaptive_skill_selection_v2.py) previously sorted saved support flags and ran before Portfolio fit preparation. Its preview also lacked the actual Projects input. [The app](../app.py) and [normal execution manager](../database/phase9f_tailoring_execution_manager.py) now pass the post-Portfolio slate. [Skill project support](../tailoring/skill_project_support.py) joins only archived evidence and retains generated and fit-selected identities separately. The final fitting receipt adds retained-project identities.
- [Stable Skills ranking](../tailoring/stable_tailoring_ranking.py) compares each isolated supported label to canonical requirements. Its taxonomy and exact frozen Skills evidence could recognize Python and React in the saved App 22 ranking. It did not use the native database/proficiency grouping for PostgreSQL. [Skill relevance](../tailoring/skill_selection_relevance.py) now uses the same closed alternative groups from the [native technology policy](../tailoring/technology_database_evidence_v312b219b.py), existing capability IDs and the approved technology registry for selection. TypeScript and FastAPI receive web implementation relevance, while build and testing tools receive bounded capability relevance. Those classifications do not award native requirement credits or establish testing modalities, deployment ownership or proficiency from a name alone.
- [Skills compaction](../resume_builder/skills_section_compactor.py) repeatedly removed low-priority items down to the configurable minimum. The fitter probed up to eight restorations in a single batch, then chose one winner. This exhausted the opportunity to try the individually feasible alternatives together. The adaptive loop now probes at most three per round, rerenders against the accepted state, uses the existing render cache and stops at eight probes or the global budget. The new category logic can remove a low-value singleton and recover a real Skills line. Manual keeps the selected identities as its fit input. The existing section lock controls removal.
- [Page fill](../resume_builder/docx_projects_skills_replacer.py) was the lowest text-block bottom divided by the full page height. A 0.936 fill says nothing about the size of the content box or the capacity of an existing Skills line. [PDF layout geometry](../resume_builder/pdf_layout_geometry.py) measures per-page extent, margins, bottom body space, horizontal line width, observed internal gaps and category wrapping. The fitter uses the measured line tail to order probes. Actual native pages and measured candidate geometry determine feasibility and layout cost.
- [Joint refinement](../tailoring/portfolio_quality_v312b14.py) uses the existing portfolio readback and native hard floors. It tests a relevant Skills addition, a same-category skill exchange and a redundant-bullet exchange when available. Every challenger must preserve Required/Core labels and strength, Preferred/Supporting evidence, exact Skills readback, one native page and the Phase 8 document hash. It returns a review artifact; the active draft remains in place.
- LibreOffice converted the same source DOCX with an 80-character profile path and crashed with a 169-character profile path. Windows reported `0xC0000409` even outside the sandbox when the profile path was long. Temporary profile isolation restored native rendering with both the original and generated DOCX files.

## App 22 controlled comparison

Controlled replays hold fixed the JD, source DOCX bytes, saved generation, selected project slate, spacing, stacked headers, margins and render engine. The frozen source SHA-256 is `032524b48efbbe6e77ca40c0f3df52f5d2d6c9cee5d8beeed50b2041100e26cc`. The preserved generation contains 38 initial bullets and 131 admitted skills. All four historical debug bundles contain the same JD hash and have distinct generation IDs. The separately named original résumé is byte-identical to the 27 November Balanced output, generation `e4bf0c38`. The comparison JSON inventories the paired DOCX/PDF hashes and recorded settings. The loose repair script was unavailable in Downloads, so the port used the exact stable Git changes.

| Mode | A0 initial skills | A0 final skills / project bullets | B2.28 initial skills | B2.28 final skills / project bullets |
|---|---:|---:|---:|---:|
| JD Focused | 8 | 8 / 9 | 13 | 10 / 9 |
| Balanced | 30 | 9 / 8 | 24 | 10 / 9 |
| Preserve All | 131 | 9 / 8 | 18 | 10 / 9 |

All six documents had one native PDF page with three final projects. The isolated native readback Job Match was 34 in these comparisons. The later exact Phase 8 readback computed 37 with Required/Core coverage 28 and Preferred coverage 78. The score paths use different whole-document inputs, so compare figures within the same path.

App 22 fit-selected support rose from zero to 67 archived candidates. PostgreSQL moved from JD relevance 1 and priority 24 to relevance 4 and priority 86. Python and React are supported accepted alternatives. REST APIs and PostgreSQL survived in Backend & Database, while the Tools line retained Docker, GitHub Actions, Kubernetes and Automated testing. The approved template formatting remained in place. The original document had six Skills categories and the new document has four. One extra RequestFlow bullet and the more relevant Skills fit with approximately the same lowest text extent.

Using the same B2.28 relevance classifications on both sides of the A0 Preserve All comparison, the final document went from four JD-related skills to ten and from three unrelated skills to zero. The remaining two A0 skills were project-supporting or transferable within the broader résumé evidence.

The original single-pass Preserve All restored one skill. The Adaptive selection checkpoint already restored two with its smaller initial set. The d-1 loop preserved this result while making deferred candidates available to repeat probes. The B2.28d-1 native Preserve All replay completed in 49.9 seconds against 75.0 seconds for A0. Later d-3 runs took 65.0 and 79.8 seconds under different concurrent validation loads. Timings are individual runs, and the results establish no consistent d-3 speedup. The later Preserve All incumbent used 23 renders and had 20.08 points of remaining body space versus 19.73 in the historical document. The top, bottom and side margins were identical. Average horizontal utilization of extracted text-line fragments went from 39.89% to 40.92%. The best joint preview added CI/CD in the existing Tools line, used zero additional vertical extent and preserved all nine project bullets and the 37 Phase 8 score.

App 21 also produced a native one-page result and a Phase 8 receipt bound to the exact DOCX. App 5 (AI and Robotics) and App 7 (DevOps/MLOps) both produced one native page. Phase 8 held for those historical cases because current document analysis disagreed with their stored canonical scopes. App 4 (C++ software engineering) completed ranking across the three automatic modes. Its exact frozen source DOCX was unavailable for native replay. These saved cases share one applicant identity. Existing cross-user isolation tests and independent fixtures cover ownership boundaries. A second real applicant could not be established from the available generations.

## Validation and files

All outputs are under `outputs/b228-validation/`. Use `campaign-comparison.json` for the cross-stage values and exact paths. The native `comparison.json` files contain the per-skill ranks, fit logs and joint decisions. The corresponding `phase8.json` files contain native readback authorities and lineage. An early diagnostic replay omitted archived allocation IDs and flagged the RAG bullet. The corrected `app22-lineage/` replay kept those IDs and is Phase 8 approval-ready with zero claim-review flags. Native Preferred bonus coverage rose from 0.75 to 1.55 of 2.00 units against the frozen base. Supporting bonus was not applicable. No approval was performed.

- `deliverables/` contains exact copies of the fitted and joint-review App 22 documents, final page images and the authoritative offline Phase 8 receipt. `app22-lineage/`, `latest-preserve/` and `latest-modes/` retain the replay scopes and artifacts.
- `layout/` contains both inspected PDF-page PNGs. The new Skills lines and project headers remained readable at the original font sizes and margins.
- `browser-pinned/` contains actual App 22 Streamlit screenshots and a Playwright trace for all four adaptive modes, including Manual with Python selected. `browser-build/` contains the separate reopen and build workflow.
- `app21-native/`, `cohort-4-ranking/`, `cohort-5/` and `cohort-7/` contain the additional case receipts.

The browser reopened Manual with Python selected and later reopened Balanced. Build & Fit received exactly 24 skills and created a one-page draft in 90.4 seconds under concurrent test load. Four pre-existing fitted records matched the original records byte-for-byte. The browser did not show a current Phase 8 receipt automatically. The production verification service then verified the exact browser-built DOCX, recorded Job Match 37 and marked it approval-ready. The browser also persisted a verified `v37-same-work` Best-of receipt bound to that same DOCX hash. Best-of retained the fitted document at 37 after its challenger scored 33 and regressed Required/Core frontend evidence. The browser-built DOCX, PDF, fitting export, Phase 8 receipt and Best-of receipt are in `browser-build/`.

The first focused baseline run passed 21 tests. The B2.28d-3 focused fitting, ranking and native geometry suite passed 34 tests. The joint and cache fixture suite passed 42 tests. The Best-of and AppTest suite passed 44 tests. The fit-ceiling follow-up and AppTest suite passed 34 tests. The initial complete run executed 4,113 tests and reported 3 failures, 117 errors and 7 skips. The final complete runner passed 43 smoke checks, ran 4,119 tests, and reported 2 failures, 117 errors and 7 skips. Windows environment mocking dropped empty inherited Git configuration values, which made the taxonomy audit Git identity check fail and caused dependent fixture errors. Three browser checks could not start the expected Playwright engines. The added settings widget exposed a fixed-count fixture, which now checks its explicit dispatch and passed in the final runner. All 117 affected non-browser tests from the first run passed when repeated with the original environment preserved for the read-only Git subprocess. See `full-final.log`, `full-development.log` and `taxonomy-recovery.log`.

### Modified files

- `app.py`, `database/phase9f_tailoring_execution_manager.py`, `tailoring/phase9f_working_settings_v312b214.py` and `tailoring/tailoring_debug_ui.py` wire the shared selection, fit preferences, joint review and compact diagnostics into the app.
- `tailoring/adaptive_skill_selection_v2.py`, `tailoring/project_identity.py`, `tailoring/skill_project_support.py`, `tailoring/skill_selection_relevance.py` and `tailoring/stable_tailoring_ranking.py` own the selection and attribution policies.
- `resume_builder/adaptive_skill_restoration.py`, `resume_builder/docx_projects_skills_replacer.py`, `resume_builder/fitting_provenance.py`, `resume_builder/pdf_layout_geometry.py` and `resume_builder/skills_section_compactor.py` contain restoration, layout, renderer and cache changes.
- `tailoring/phase9f_joint_resume_optimizer_v2_6.py` shares the isolated native renderer. `tailoring/portfolio_quality_v312b14.py` provides the native-gated joint review.
- `scripts/check_jd_section_heading_filter.py`, `tests/test_adaptive_skills_v2.py`, `tests/test_b228a_adaptive_skills_retention.py`, `tests/test_capability_none_recovery.py`, `tests/test_decision_explorer_pair_placement.py`, `tests/test_tq1_tailoring_rankings.py`, `tests/test_v312b214b3_optimizer_cache.py` and `tests/test_v37_guarded_integration.py` carry the stable-port fixtures and smoke check.
- `tests/test_b228_pdf_layout_geometry.py`, `tests/test_b228_skill_selection_relevance.py`, `tests/test_phase6c_bounded_fitting.py`, `tests/test_portfolio_quality_v312b14.py`, `tests/test_stable_project_identity_for_skills.py` and `tests/test_v312b214_working_settings.py` test the new contracts. `tools/b228_offline_replay.py` and `tools/b228_browser_replay.py` reproduce the native and browser checks.

## Reproduction from the Windows development worktree

```powershell
$env:PYTHONPYCACHEPREFIX = Join-Path $PWD 'outputs/b228-repro-bytecode'
$env:LITELLM_LOCAL_MODEL_COST_MAP = 'True'
$env:TEMP = (New-Item -ItemType Directory -Force outputs/lot).FullName
$env:TMP = $env:TEMP
$python = '..\.venv313\Scripts\python.exe'
& $python -m unittest tests.test_b228a_adaptive_skills_retention tests.test_stable_project_identity_for_skills tests.test_b228_skill_selection_relevance tests.test_b228_pdf_layout_geometry tests.test_fitting_input_snapshot tests.test_phase6c_bounded_fitting tests.test_portfolio_quality_v312b14 tests.test_v312b214_working_settings
& $python scripts/run_project_checks.py --mode quick
& $python scripts/run_project_checks.py --mode full
& $python -m tools.b228_offline_replay "$env:USERPROFILE\Downloads\app_22_openai_gpt-5.6-luna_debug_bundle_20261129_232106.json" outputs/b228-repro --database ../data/applications.db --joint-review
& $python -m tools.b228_offline_replay ../data/applications.db outputs/b228-robotics-repro --saved-application 5 --database ../data/applications.db --modes balanced
& $python -m tools.b228_browser_replay ../data/applications.db outputs/b228-browser-repro --browser 'C:\Program Files\Google\Chrome\Application\chrome.exe' --expected-counts 18 13 24 --build-fit
```

Use a fresh output directory for each replay. Pin the checkpoint under test for attribution. The Windows batch files call the same Python runner through a worktree-local virtual environment. These invocations reuse the existing Python 3.13 environment without editing it.

## Remaining scope

The three App 22 modes produce distinct input pools and converge to the same useful final skill set under this template and slate. Joint search is intentionally bounded and is confined to Portfolio review. It does not yet search additions of missed bullets, broader category consolidation, alternate header layouts or joint changes in locked sections. The template geometry identifies large gaps as observations and leaves their design intent to review. The archived cases do not establish a second independent real applicant or a native C++ one-page result.
