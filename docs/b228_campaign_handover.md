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

## B2.28g P0 native candidate selection

### Policy

The ordinary Phase 9F fit flow treats the original Selected Base as an eligible output if its exact DOCX and source-bound one-page PDF can be verified. The preserved copy keeps the original bytes. A retained Base needs verifiable Projects and Skills sections and must satisfy the requested minimum Skills count. Explicit section locks, manual choices and accepted rephrasing prevent automatic substitution. An unchanged generation can reach Build and Fit in Full mode. Phase 8 and approval remain separate.

Every candidate needs actual-document authority, matching application, generation, JD, canonical requirement scope and active scoring identity, zero claim-review risks and the existing approval floors. Compare the verified documents in this order.

1. Require unchanged or better match label and evidence strength on each eligible Required/Core requirement, including deal breakers.
2. Require native Job Match of at least the reference score. The threshold is exact at the native score's integer precision.
3. Require unchanged or better label and strength on each other eligible requirement. This conservative first policy keeps individual preferred and supporting losses visible.
4. Require a higher native score, a verified requirement improvement at equal score, or removal of repeated identical project bullets at equal evidence. The last case requires the remaining visible DOCX paragraphs to match after removing those duplicates. Counts, whitespace and proxy novelty alone cannot select a candidate.
5. If the resulting evidence is equivalent and the original passes the existing gates, retain its exact wording and layout.

The joint campaign checks document, source, lineage, geometry and one-page authority before it searches. The incumbent can fail an evidence or score floor and still seed proposals. An intermediate candidate can inform a later round if it improves the native evidence of that round. A live challenger must improve against both the original fitted draft and the Selected Base, preserve bonus floors, and pass existing Phase 8 approval checks. The existing 9 and 15 request limits remain in force.

The chosen artifact and fitting snapshot go to the normal generation persistence path. Normal Phase 8 verifies that saved artifact independently. The selection decision recorded at fitting time cannot authorize approval. Approval also checks the current JD and scoring identity against the exact saved Phase 8 decision.

### App 23 findings

- The two saved Phase 8 receipts for generation e8271b48 identify the same fitted DOCX by SHA-256 prefix 0cf68c36588f. The older policy scored 51 to 47. B2.29a-0 rescored the documents at 51 to 51 while recording a Required/Core loss. The transition preview identifies the same old fitted DOCX. Its values do not apply to generation f95a1eb8.
- The downloaded DOCX for f95a1eb8 matches its saved fitter audit with hash prefix 760e272fe686. Its exact Selected Base is the download with hash prefix 032524b48efb. Offline native Phase 8 on these two DOCXs independently returned 51 to 51. The canonical requirement fingerprint starts with b1e0f2cea8bd and the raw JD hash with 57b58d81a1e2.
- The recorded project ranking excluded Forces of Elements and selected Document RAG Q&A Assistant. That substitution happened in project selection rather than fitting. The rank gave Forces of Elements zero deterministic coverage. The native Base scorer used its A* pathfinding bullet as Direct evidence for data integration. This is a recognition defect, so the recorded loss is not evidence that the A* bullet is good data-integration evidence.
- In the fitted generation's actual caller snapshot, the four chosen projects had 30, 4, 6 and 5 bullets. Preparation brought the first project to 29, and the final DOCX retained 3, 2, 2 and 2. Saved fitting events include removals of a Base AWS VPC/database bullet and genuine PostgreSQL deployment and persistence bullets. Their removals occurred during fitting. These events establish timing. A per-bullet native score effect would require a controlled document replay.
- Five prepared bullets carried protection flags. Four protected link occurrences were also supported by another prepared bullet in the same résumé. The final High Verdant and Bottle in a Flask sections each had one bullet with no saved requirement links. These are saved-link observations. They do not establish equivalent native evidence or prove an eligible removal.
- The actual Selected Base showed 30 Skills entries, the prepared fitter state showed 24, and the final document showed 10. The fitter recorded 14 active Skills removals, including Docker and Kubernetes. The preparation and final receipts distinguish fitter removals from Skills already absent when fitting began.
- In the saved joint receipt the same generation used Thorough with zero renders because the incumbent callback threw on Phase 8 approval readiness. A bounded offline replay used the saved candidate pool and exact document artifacts. After reconstructing one-page proof for the incumbent in scratch space, the updated campaign rendered three challengers. Their native evidence was equivalent to the fitted draft, so no challenger was adopted. App 23 was not changed.

### Boundaries

This policy relies on currently eligible native evidence and honors exclusions already recognized by that policy. It does not repair recognition or use App 23-specific rules. A known scoring error should be reviewed under an appropriate scoring-policy workstream before interpreting its score or floor as genuine evidence. Candidate retrieval uses exact saved source wording and the current fit's project set. Project substitution, broader skill-pool screening, adaptive budgets, policy recheck UX and bridge changes are separate checkpoints.


## B2.29 recognition and App 23 validation

### Source-level findings

- The acronym learner inferred initialisms from every short phrase in the JD. It treated the heading “Additional Information” as an expansion of AI. The current learner excludes recognized headings and requires either matching explicit initials or one unambiguous inferred expansion. The section classifier now recognizes an opening “Understanding of” or “Understanding in” qualification and leaves the governing section intact. The App 23 exact JD reparsed from 18 to 19 rows. The AI-bearing responsibility received a corrected identity, and the database and data-warehousing qualification was restored.
- The four data-integration atoms previously reached evidence linking as nearly independent terms. Semantic proposals and taxonomy could credit “integrated,” “APIs,” or “files” without the parent operation. The scorer now uses the original parent and associated source to arbitrate those rows after taxonomy. Project ranking, bullet priority, deterministic matching and corrective retrieval apply the same literal activity checks. The original integration parent still contributes four 0.25 allocations. A frozen canonical scope is authenticated against its original parser before a new scope is built from the same JD.
- PostgreSQL or RDS deployment, schema work and application connectivity are transferable for data integration from databases. A verified data migration can be Direct. Document indexing and semantic retrieval count as file activity. JSON telemetry collection and transmission count as transferable pipeline and ETL evidence without a verified transform-and-load workflow. A* navigation, generic game asset browsing, SSH/WinSCP administration, and a standalone REST APIs skill do not furnish the corresponding data-integration credit. Pandas familiarity does not establish implemented ETL.
- Linux CLI and a named Unix alternative can satisfy familiarity. An explicit requirement for both environments needs both. Administration, production operation and advanced troubleshooting require corresponding evidence. The native report and skill-selection explanation record the same rule.
- The section-heading smoke reached its scoring identity assertion after the heading behavior checks passed. Its expected constant still named the earlier B2.19c release while the branch default was B2.29a-0. The affected smoke checks now verify the registered default and exact explicit rollback identities. Historical fingerprint fixtures remain pinned separately from the current-policy fingerprints.

### Why the first replay stopped at three

The previous offline harness passed a render-request limit of 3 directly to the campaign. Its final stop reason was "render_request_limit_reached". It rendered the first single-bullet exchange, joint layout and bullet exchange, and skill-category consolidation. All three were one page, verified and equivalent to the normal fit. The 15-render production limit was not engaged.

- The saved fitter input contained 45 project bullets. Nine were already visible and none of the 36 absent bullets were withheld as fused. Retrieval found a possible gap for 29 absent bullets. Seven had no signal. The initial builder used at most 12 additions and found three removable donors under the previous policy.
- The old first wave had 37 entries before signature deduplication. Two were repeats and zero matched the incumbent, leaving 35 distinct candidates. The 48-entry initial pool cap was not reached. The distinct families were 12 exchanges, 12 bullet restores, 8 layout-plus-bullet combinations, one category consolidation, one compact-header trial and one skill-for-bullet exchange. The search compared at most four bullet proposals per layout operation. The earlier shortlist contained the PostgreSQL migration as its seventh entry and the Linux-routing bullet as its fifteenth entry. The first three renders used the PostgreSQL StatefulSet wording or only consolidated categories. Project substitution was outside the candidate builder.
- The frozen ranking recorded 131 supported skills. The fitter admitted 24 and retained 10. No omitted skill met both the saved restoration allowlist and current-gap matching conditions. Linux CLI was present in the source ranking and absent from the allowlist. Reapplying current relevance to the saved ranking recognized it as an accepted alternative for the supporting requirement, at position 86 in that reranked list.
- The corrected automatic replay used Thorough's existing limit of 15. Its rounds had 35, 21 and 18 unseen candidates, and each rendered three. The first two challenged the normal fit at 53 vs 52 and raised the database atom to Direct. Both lacked the Base's Linux witness. The category-only trial was equivalent. The remaining six failed document authority, with five two-page renders and one one-page compact-header layout whose project-heading readback returned "unexpected_project_heading". The campaign stopped after two rounds without a further strict improvement. It did not adopt a challenger.

### Exact-document comparison

All current results use raw JD SHA-256 57b58d81a1e2621ab9f5140e15b1879b60e0f93ea59a44559d7acb1c1abadecf. The Selected Base DOCX hash is 032524b48efbbe6e77ca40c0f3df52f5d2d6c9cee5d8beeed50b2041100e26cc. The exact fitted f95a1eb8 DOCX hash is 760e272fe686843181b3cff12b09baf44c1de31918c110f052eb5e601af40dc1.

| Document | B2.29a-0 Job Match / Required-Core / strength | Current Job Match / Required-Core / strength | Projects / project bullets / skills | Pages | B2.28g result |
| --- | --- | --- | --- | --- | --- |
| Original Selected Base | 51 / 47 / 91 | 49 / 46 / 77 | 4 / 7 / 30 | 1 | Exact reference |
| e8271b48 | 51 / 47 / 91, historical | Unavailable | 4 / 8 / 24, historical | 1, historical | Current eligibility unverified |
| f95a1eb8 | 51 / 47 / 91 | 52 / 49 / 80 | 4 / 9 / 10 | 1 | Loses the Base's Linux familiarity |
| Controlled Linux restoration | — | 52 / 49 / 82 | 4 / 9 / 10 | 1 | Passes exact-document comparisons and bonus checks |
| Controlled Linux and database restoration | — | 54 / 50 / 85 | 4 / 9 / 10 | 1 | Passes exact-document comparisons and bonus checks |

The Base's A* bullet no longer establishes a Direct data-integration floor. The current scorer selected the JSON telemetry pipeline as transferable integration and ETL evidence. App 23's fitted project set replaced Forces of Elements with Document RAG Q&A Assistant and retained RequestFlow, High Verdant, and Bottle in a Flask. The fitted integration and files rows now use the RAG bullet about document indexing and semantic retrieval. The prior files row selected the game content browser. The standalone REST APIs skill loses its historical Direct label. The database source and database/warehouse concepts rows recover transferable work from the original AWS VPC/database connectivity bullet or the fitted RDS deployment bullet. Linux CLI moves from no credit to Direct in the Base.

Both controlled challengers used the same four fitted projects, the authorized saved source wording, and the saved Linux CLI skill from the Base. They exchanged Pandas for Linux CLI, keeping ten skills and preserving all verified native floors. The database variant also replaced the less informative automated-tests bullet with the saved Render-to-Neon PostgreSQL migration wording. An independently retained CI/CD bullet kept the prior coverage. The database atom rose from transferable to Direct. Both comparisons against the Base and the normal fit cleared B2.28g. The controlled renders were offline, outside the automatic shortlist, and were not adopted in App 23.

The e8271b48 debug bundle and two historical receipts identify hash 0cf68c36588f4cac10a9fae5e97b9e6d1b7f19b85097f7030752d89d7e950c18. The exact DOCX was unavailable. The historical B2.19c receipt recorded 47 / 43 / 87 for that fitted document. B2.29a-0 recorded 51 / 47 / 91, and both historical receipts declined approval. Neither receipt supplies current native evidence.

### Next checkpoint

B2.28h should measure full-pool screening with the existing caps as the baseline. Use the proven Linux and PostgreSQL combination as an admission control, then benchmark broader single and combined variants with cheap screening before rendering. Preserve the exact-artifact, current-policy, bonus and per-requirement adoption gates. Record source-pool sizes, rejection reasons, distinct signatures, feasibility and native results before evaluating higher configurable budgets.


### Files for the recognition checkpoint

- JD canonicalization and native scoring in analysis_stability/jd_section_inference.py, analysis_stability/stable_evidence_scoring.py and analysis_stability/b229_recognition.py.
- Saved project and skill selection in tailoring/stable_tailoring_ranking.py and tailoring/skill_selection_relevance.py. tailoring/fresh_target_evidence_scoring.py preserves the scoped native decision when it considers taxonomy evidence.
- Native scope verification and version authority in tailoring/phase9f_scoring_policy_registry_v312b2190.py, tailoring/phase9f_v364_document_reverify.py and tailoring/phase9f_policy_transition_v312b215c.py.
- Corrective shortlist retrieval and diagnostics in tailoring/joint_gap_campaign_b228d5.py.
- Smoke policy assertions in scripts/check_jd_section_heading_filter.py, scripts/check_requirement_importance_context_supporting.py, scripts/check_requirement_importance_less_strict.py, scripts/check_requirement_importance_preference_split.py and scripts/check_requirement_importance_supporting.py.
- Recognition, compatibility and versioned fixture pins in tests/test_b229_recognition.py, tests/b213_policy_support.py, tests/test_b229a0_ci_cd_reselection.py, tests/test_capability_none_recovery.py, tests/test_phase9f_starting_source_ranking.py, tests/test_tqd2_7_3_2_real_job_regressions.py, tests/test_v312a17_runtime_policy.py, tests/test_v312a18_default_policy_rollout.py, tests/test_v312b215_jd_eligibility.py and tests/test_v312b215c_policy_transition.py.
- App 23 diagnostics and checkpoint handoff in docs/b228_campaign_handover.md.


### Validation results

- run_tests_quick.bat compiled 920 files, passed 43 zero-cost smoke checks and passed all 985 focused tests.
- run_tests.bat found that the browser-capture selector invokes the shared classifier with its original signature. After the classifier default was restored, direct unittest execution passed 66 browser-capture, heading and recognition checks. The final run_tests.bat compiled 920 files, passed all 43 smoke checks and ran 4,161 regression tests with 4,156 passes and five skips.
- Direct focused unittest execution ran 192 tests covering recognition, native policy compatibility, ranking, Base preservation and joint execution. There were 191 passes and one historical-policy skip. The rollback run passed 17 compatibility tests. Each of the five changed smoke modules also passed individually under both startup policies.
- The Windows runners used the available Python 3.14.4 virtual environment from an isolated checkout. App 23 verification and LibreOffice challenger rendering used local documents and temporary output. A fresh native reread of the exact original Base and f95a1eb8 DOCX reproduced every recorded canonical evidence row after the final parser compatibility fix.


## B2.28h complete evidence-pool screening and adaptive joint search

### Source paths and admission

The normal F generation path already freezes the allowed Evidence Library. Full uses the complete recorded F snapshot and Minor uses the authorized Phase 9A subset. The previous joint campaign received only the selected project payload and the Skills restoration allowlist created by the initial fit. Balanced Skills could therefore exclude a source-supported skill before corrective search began. The previous campaign also used up to 12 additions and one restoration skill per initial shortlist, examined only currently fitted projects, and stopped after two rounds without strict improvement.

Complete screening is opt-in and leaves the initial normal fit alone. The search verifies the Selected Base DOCX digest from the frozen artifact identity, reads literal Projects and Skills where the document structure is unambiguous, and reuses the existing source and selected-project identity policies to join authorized Library rows. When exact structural readback is unavailable, literal frozen entries are used and the limitation is recorded. Fresh deterministic ranking uses the current native requirement scope. Archived skills are shown separately when they cannot be established from the current source. Saved links can help retrieve a bullet. They never award native credit. The admission receipt records visible and omitted evidence, origins, explicit exclusions, locks, recovery potential, and shortlist membership.

Complete mode preserves explicit section and manual locks. Project substitutions are available only when the project selection permits them. A saved user override or the preserve-generated mode prevents substitutions. Sources stay inside the saved generation's authorized scope. The optimizer does not refresh the Evidence Library from live data during fitting.

### Candidate search and verification

The search first checks the complete admitted pool for individual moves. It combines selected complementary moves in a deterministic beam of 16 at each frontier. Moves include skill additions and exchanges, project bullet additions and exchanges, limited depth changes, source-backed project substitutions, and Skills or header layout changes. Exact existing witnesses and recorded protection flags constrain removals. Complementary moves and restoration of lost Base evidence influence the cheap ordering. The actual one-page PDF geometry can open another frontier when a verified neutral layout leaves additional space. Large estimated line increases are deferred against the current measured page and can be reconsidered from a roomier frontier. The estimate never establishes fitness.

Candidate signatures cover ordered displayed projects, header fields, bullet wording and Skills lines. Each evaluated signature uses one renderer result and at most one native verification within the campaign. The receipt tracks signatures reused from earlier frontiers and separately counts cache hits reported by the fitter. There is no cross-application render cache. The same current-policy Phase 8, source lineage, Selected Base, fitted incumbent, native bonus, document hash and approval checks decide whether a candidate can replace the draft. Equivalent layout changes can open a search frontier. They cannot replace the draft without a verified evidence improvement. An inline heading now proves the saved literal project title from the renderer's separate bold title run, allowing the existing readback to check inline metadata layouts correctly.

Complete search stops when the promising queue is exhausted, a render or elapsed budget reaches its bound, or document authority fails. It checks time between requests. An in-flight renderer has its own timeout and may finish beyond the campaign deadline. It retains the exact original or appropriate incumbent through the existing B2.28g selection path when no challenger qualifies. The bounded search does not establish a global optimum.

### Settings and compatibility

The controls live with the existing application-local Generation Settings and Build & Fit inputs. They show the selected scope, request limits, time budget and early stopping behavior before fitting. The progress display reports counted evidence, queued and evaluated candidates, and render requests. The fit lifecycle records the complete-search version and effective budget only for opted-in fitting attempts. Historical shortlist inputs retain their fingerprints and the prior 9/15 maxima. Fast remains the default with zero additional live joint requests.

The opt-in presets expose the benchmark limits of Balanced 9/20, Thorough 15/50, and Extended 50/200. Custom accepts 1–200 requests. Time budgets are also bounded. None of the wider presets changes an existing generation or approves a draft.


### App 23 acceptance and budget comparison

The exact current-policy Selected Base and f95a1eb8 reproduced 49/46/77 and 52/49/80 for Job Match, Required/Core and evidence strength. Both saved controls were hash-checked. Re-rendering their exact content reproduced 52/49/82 for Linux CLI and 54/50/85 for Linux CLI plus the PostgreSQL migration. The 54-point physical control and the automatic candidate are separate DOCXs with independently verified hashes. The exact e8271b48 DOCX remains unavailable.

The starting complete pool reported 134 skill identities. Of these, 112 had current source authority, 10 were already displayed, and 102 were eligible for addition. The other 22 were present only in the old ranking and were excluded from new moves. The search screened 54 distinct source bullets from six projects, including 45 absent bullets and two projects outside the fitted set. Fourteen bullet records had coverage potential. Linux CLI was the only skill with a current gain or Base recovery signal in the first scan. Its literal Base witness established the recovery opportunity despite its absence from the old 24-skill shortlist. The first frontier constructed 242 candidates, deferred 135 on the page-space estimate and queued 99.

The final standalone 15-request run found a passing 54/50/85 challenger at request 1 and selected it through the live adapter in scratch. It retained four projects and nine project bullets. It retained all ten incumbent skills and restored Linux CLI as the eleventh. It used the saved PostgreSQL migration wording and compacted the existing Skills categories. The database requirement rose from Transferable to Direct, and Linux/Unix rose from no credit to Direct. The shortlist built these moves from evidence. It did not receive the known combination as a starting proposal. The selected DOCX hash is c6e2b51cf8ce9c15a33e3e58d2fda3401f64eb92e60539bf7f9602d0d2dc75bd. Both the Selected Base and the incumbent comparisons passed. The run used 15 actual renders and four native verifications including the incumbent. It took 109.5 seconds under concurrent local workloads.

| Cap | Actual extra renders | Verified challenger comparisons | Cheap evaluations | Best native Job Match / Required-Core / strength | Elapsed seconds | Stop |
| --- | ---: | ---: | ---: | --- | ---: | --- |
| Fast | 0 | 0 | 0 | 52 / 49 / 80 | 0 | No joint search |
| 9 | 9 | 3 | 275 | 54 / 50 / 85 | 78.5 | Render cap |
| 15 | 15 | 3 | 275 | 54 / 50 / 85 | 111.3 | Render cap |
| 20 | 20 | 3 | 275 | 54 / 50 / 85 | 138.0 | Render cap |
| 30 | 30 | 8 | 307 | 54 / 50 / 85 | 216.4 | Render cap |
| 50 | 50 | 18 | 326 | 57 / 54 / 83 | 349.1 | Render cap |
| 75 | 75 | 33 | 356 | 57 / 54 / 83 | 489.8 | Render cap |
| 100 | 100 | 45 | 356 | 57 / 54 / 83 | 603.1 | Render cap |
| 200 | 166 | 78 | 356 | 57 / 54 / 83 | 894.5 | Candidate queue exhausted |

The table uses prefixes of a single fixed-input run with a common 15-request initial tranche. This avoids rerendering the same signatures just to measure a cap. The standalone 15-request run checks that prefix through the adoption adapter. The 9/20, 15/50 and 50/200 preset boundaries are separately tested as settings. The comparison is a maximum-cap sweep with a common initial tranche. The earlier legacy campaign used nine renders in 36.3 seconds and selected no challenger. Timings include ambient rendering and test load and should be treated as local observations.

The complete cap sweep used 166 requests and 166 actual renders, 79 native verifications including the incumbent, and 11 evaluated-signature cache hits. The fitter reported zero render cache hits. Sixty candidates cleared the current native comparisons. The earlier estimate-ordering run without deferral reached 199 renders before its elapsed cap and produced 153 two-page attempts. The final run produced 88 two-page attempts. Both reached the same native score ceiling.

The 57-point challenger first appeared at request 32. Its DOCX hash is 65aa0553bb129f0689a18333f4cb722f4ab25243dd31e8f49bba8b15e95679b0. It also retained four projects, nine bullets and the same eleven skills. The current scorer gave its exact network-tier communication bullet Transferable credit for interpersonal communication and teamwork. An independent read of the rendered wording confirmed this is a recognition false positive. The wider run was review-only, and 57 is reported as a native measurement. The 54-point candidate remains the defensible acceptance control. The current production adoption gates can accept this score under wider opt-in settings, so wider defaults need a separate recognition checkpoint.

### Broader replay and rollout

App 160 provided a same-score incumbent with two genuine Required/Core regressions. The Base verified at 42/39/75 and the incumbent at 42/38/78. Five-request complete search selected a one-page 46/42/78 challenger in scratch. It recovered database integration and database concepts to Transferable, passed both comparisons, and retained 24 skills and 14 project bullets. Its DOCX hash is 13c5599879b7e8bae6f4815b4c0b7306fd7df4d91076b2ce4da6a3124ba3663e.

Apps 21 and 22 verified 28/23/60 from the Base and 37/28/77 from the normal fit. The Balanced, JD-focused and Preserve-supported replays retained their respective incumbents after the five-request review because the challengers exceeded one page. Apps 156, 158 and 159 verified 37/26/84 from the Base and 45/32/90 from the Balanced incumbent. Their five-request replays kept the incumbent when exact one-page alternatives were equivalent. The separate saved App 158 Manual generation verified 46/34/83 and used zero joint renders. Explicit lock replays also used zero renders. The exact DOCX for another older App 158 generation was unavailable.

The saved native cohort covers two role families and four Skills modes. The 90-point equivalent Base case with no promising moves is a focused fixture. A comparable high-scoring saved Base and the historical robotics, DevOps and C++ exact artifact pairs were unavailable for this checkpoint. Complete screening remains bounded by source proof, conservative donor protections and the bounded combination beam. The current synchronous fit path offers no cancellation handling. A render already in progress can finish before the elapsed stop is observed.

Keep Fast as the default and retain the original historical shortlist behavior. For a monitored rollout of complete screening, start with Custom 15 requests. Treat 20, 50 and 200 as explicit opt-in efforts. Expand the automatic defaults after the interpersonal evidence recognition defect is corrected and independent job families have been benchmarked. Compare native evidence and runtime at each cap before promoting wider defaults.

### Files and validation

- tailoring/b228h_evidence_pool.py reads and authenticates immutable sources and reports eligibility, exclusion and restoration signals.
- tailoring/b228h_candidate_search.py owns candidate construction, deterministic signatures, combination bounds and layout screening.
- tailoring/b228h_settings.py defines opt-in effort, request and elapsed budgets. tailoring/phase9f_working_settings_v312b214.py keeps the application-local working and recorded settings. app.py exposes the controls and actual progress.
- tailoring/joint_gap_campaign_b228d5.py reuses exact native verification for complete-mode review and retains the legacy campaign. tailoring/b228_live_joint.py applies the selected policy and verifies the returned artifact. database/phase9f_tailoring_execution_manager.py prepares the frozen pool for opted-in fitting.
- tailoring/portfolio_quality_v312b1.py verifies inline project headers against the literal title run without skipping project or bullet readback.
- tests/test_b228h_complete_search.py covers admission, source identity, exclusions, combined moves, layout deferral, neutral frontiers, cache reuse, time/request bounds, foreign generation rejection, zero database access and settings compatibility.
- docs/b228_campaign_handover.md records the native replay, known limitations and rollout recommendation.

The isolated Windows run_tests_quick.bat passed 985 tests and 43 smoke checks. The full run_tests.bat ran 4,170 tests with 4,165 passes and five skips, plus 43 smoke checks. A focused multi-module run passed 72 tests. The final focused module passed all 11 tests, including two tests added after full-suite discovery. The production Streamlit settings block passed AppTest for mode changes and custom budget retention. The five scoring smoke modules passed individually under active and explicit rollback startup. The local runtime was Python 3.14.4.

Receipts are under %TEMP%/codex-b228h-validation. budget-comparison.json contains the fixed-input cap sweep and exact fingerprints. layout-acceptance/app23-replay/automatic-15.json contains the automatic acceptance. layout-screen/app23-replay/automatic-200.json contains the full pool and search trace. broader-current-geometry/cohort-receipts.json and app160/cohort-receipts.json contain the additional exact-document controls. The replay used local document rendering, immutable reads for saved records and no paid calls.

## B2.29d — Context-aware interpersonal evidence recognition

App 23's former 57-point challenger was reproduced from the exact DOCX with SHA-256
65aa0553bb129f0689a18333f4cb722f4ab25243dd31e8f49bba8b15e95679b0.
The requirement "Good communication and teamwork skills" remained a single Core
requirement. The deterministic proposal credited the network-tier bullet at
0.300 from one shared token, "communication". The linker matched the full JD
keyword phrase to the canonical requirement and reported full phrase coverage.
That coverage measured keyword-to-requirement alignment. The old taxonomy had
no rule for this compound requirement, leaving the technical witness eligible.
The same family of errors could affect stakeholder, cross-functional and written
or verbal communication aliases based on a bare activity term.

The active B2.29d policy validates each behavioral facet against local wording.
A human participant or audience supports collaboration and communication.
Team membership can provide Weak context. A witnessed subset of a compound
requirement can be Transferable. Direct requires the complete behavioral scope,
including explicitly requested contacts or communication modes. Leadership and
ownership have separate activity checks. The implementation applies the same
recognition to stable evidence, project and bullet ranking, Skills relevance
and complete-pool screening. The B2.29c to B2.29d policy transition preserves
the canonical requirement geometry and historical receipt compatibility.

| Exact App 23 document | B2.29c Job Match / Core / evidence | B2.29d Job Match / Core / evidence |
| --- | ---: | ---: |
| Selected Base | 49 / 46 / 77 | 49 / 46 / 77 |
| f95a1eb8 | 52 / 49 / 80 | 57 / 55 / 76 |
| Prior automatic 54 | 54 / 50 / 85 | 58 / 56 / 80 |
| Former 57 | 57 / 54 / 83 | 54 / 50 / 85 |

The former 57 contains "Implemented deny-by-default iptables rules allowing only
required tier-to-tier communication while blocking direct User/Admin-to-backend,
User/Admin-to-database, and Frontend-to-Database access." Its teamwork label
moves from Transferable to None. The f95a1eb8 and 54-point
documents retain "Assisted the game designer with implementing game levels
within the custom game engine." That witness supports Transferable teamwork and
communication and Weak partial alignment with the separate requirement naming
analysts, data scientists and project teams. The latter documents gain supported
requirement matches, which changes the denominator for evidence strength.

The exact App 23 Custom 15 replay adopted a one-page 58 / 56 / 80 challenger
from the first request. Its DOCX SHA-256 is
bd55befdfdaafd0cec6c156823fd130ecd49a1e1cb76170057211c1ef029b5a7.
The preserved game-designer witness, Linux CLI and source-owned PostgreSQL
migration evidence survived exact generation-specific Phase 8 verification.
The candidate gained nine Job Match points from the Selected Base and one from
the fitted incumbent with zero lost comparisons in either lane. It cleared
the approval floor. The campaign constructed and cheaply evaluated 273
candidates and shortlisted 98. It used 15 actual renders and four native
verifications including the incumbent in 89.561 seconds and stopped at the
render cap. This repeat ran alongside the regression suites. Fast remains the
default. B2.29d was validated at Custom 15.
The previous wide sweep reflects the previous scoring policy.

The two former challengers were rescored from exact hashed DOCX artifacts using
the native document analyzer under the same JD and canonical geometry. Their
offline document controls and the full production-path automatic replay are
in %TEMP%/codex-b229d-final/app23-replay/documents-reverified.json and
interpersonal-replay.json. No historical application records or rendering
artifacts were written back. Recognition is deterministic and depends on
explicit wording. Implicit participants and unrecognized role phrasing can
still receive conservative labels.

## B2.27a-1 — Base and Final aggregate comparison follow-up

The existing Selected Base vs Final Tailored panel now starts expanded in
Résumé Changes & Selection Decisions. Checkbox and card labels identify
verified Base-only projects as Removed from Final Tailored and Final-only
projects as Added in Final Tailored. Streamlit widget identity and read-only
selection continue to use the underlying project identity. Each card renders
the actual bullet wording and saved-link points together with its project
total. The checked-project total deduplicates across projects.

All three saved-link totals use the union of verified requirement IDs at
their respective scopes and the same maximum validated saved weight per
requirement across the audited scope. The native score has its existing
independent Phase 8 currentness and artifact binding. Missing or incompatible
proof yields Unavailable. A verified absent side can show zero. Neither
control recalculates native scoring or changes a generation. When the
current context is stale, the app reuses this panel for a saved fit owned
by the same frozen decision. The existing generation and approval gates
continue to apply.

App 158 was checked against its exact saved generation e16e00c21ef0458cb7325c0a107a3c9c
using an isolated SQLite copy and a local Streamlit panel. Workout Buddy and
CyberSphere are marked removed. Select all exposed 27 bullet entries across
both sides, with 10 retained entries, nine added and eight removed. The two
verified absent sides show 0.000. App 158's persisted ranking and verification
predate the active policy, so their points and native Job Match are withheld.
The browser confirmed the default-open panel and first-click selection of
Workout Buddy alongside the default project. The AppTest evidence is in
%TEMP%/codex-b229d-final/app158-panel-evidence.json.

### Changed files for B2.29d and B2.27a-1

- analysis_stability/b229_interpersonal.py defines the behavioral requirement and witness rules.
- analysis_stability/b229_recognition.py dispatches the active interpersonal rules alongside the existing contextual families.
- analysis_stability/stable_evidence_scoring.py applies the contextual gate and witness reselection in native evidence scoring.
- tailoring/document_grounded_analysis.py preserves the reviewed 419 historical proposal behavior.
- tailoring/phase6d_ranking_adapter.py, tailoring/stable_tailoring_ranking.py and tailoring/skill_selection_relevance.py apply the same evidence contract in ranking and exact saved wording support.
- tailoring/joint_gap_campaign_b228d5.py and tailoring/b228h_evidence_pool.py apply the shared rule in search and eligible-pool screening.
- tailoring/phase9f_scoring_policy_registry_v312b2190.py registers B2.29d as the active policy-only successor.
- tests/b213_policy_support.py and tests/test_phase9f_starting_source_ranking.py pin the active fingerprints and retain the historical controls.
- tests/test_b229_interpersonal.py tests the technical negatives, human positives, native witness reselection, ranking parity and transition.
- tests/test_stable_tailoring_ranking.py and tests/test_tqd2_7_3_2_real_job_regressions.py pin the QueryAI cross-functional non-match and exact ST Engineering collaboration witness under both policies.
- app.py routes stale-context saved inspection to the same panel.
- tailoring/phase9f_base_final_aggregate_ui.py opens the panel by default, displays verified added and removed status and resolves the saved fit for the same decision.
- tailoring/phase9f_multi_project_evidence_v36.py keeps the shared checkbox identity independent of its display label.
- tests/test_b227a1_base_final_aggregate_cards.py covers the default-open panel and project status during reruns.

### Focused validation

The final scoring compatibility run passed 150 tests. The final comparison,
Decision Explorer and Workspace compatibility run passed 73 tests. All five
scoring smoke modules passed under the active and explicit rollback policies,
and 12 runtime and rollout compatibility tests passed under rollback.
The local interpreter was Python 3.14.4. Python 3.13 was unavailable.

The first complete run passed 4,172 tests, skipped five and identified two
old-policy expectations. QueryAI's four-person team did not establish
cross-functional evidence. The ST Engineering fixture explicitly records
collaboration with a custom-engine team, supporting Direct teamwork and
Weak evidence for the separate requirement naming specific collaborators.
The updated tests pin the actual B2.29d rows, metrics and witness while
keeping the rollback expectations. The targeted rerun passed 21 tests
under active policy and 16 with five expected skips under rollback.
The final quick run passed 985 tests and 43 smoke checks.

The final isolated Windows run_tests.bat passed 4,174 tests with five skips
and all 43 smoke checks. Both updated behavioral characterizations passed
during full discovery. The command logs are acceptance-full-tests.log and
release-quick-tests.log in %TEMP%/codex-b229d-final. The final working-tree
git diff --check passed.
