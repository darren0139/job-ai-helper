# Résumé Optimizer Architecture

## Scope and provenance

- Repository: `C:\Users\Admin\Documents\GitHub\Job-AI-Helper`
- Verified branch: `feat/resume-optimizer-cache`
- Verified Git HEAD: `4886f1197c8b06ea756f9a7697718dcdbe0cc73c`
  - Subject: `checkpoint: B2.54e-R3c quality-aware fitting context integration`
  - Shallow repository: no
- Documentation date: 2026-12-25
- Method: bounded, read-only inspection of committed HEAD plus `git diff` awareness of uncommitted work in progress. Function names and file paths are the primary references; line numbers are avoided where uncommitted changes shift them.

### Committed HEAD vs uncommitted work in progress

**Committed at `4886f11` (authoritative baseline for this document):**

- `analysis_stability/stable_evidence_scoring.py`: deterministic JD requirement extraction, canonicalisation, evidence linking and scoring.
- `tailoring/phase9f_scoring_policy_registry_v312b2190.py`: explicit scoring-policy graph and active `DEFAULT_NATIVE_SCORER`.
- `resume_builder/fitting_provenance.py`:
  - `PHASE6C_SEARCH_ALGORITHM_VERSION` ends at `+authoritative-quality-context-v2`.
  - `FITTING_INPUT_SNAPSHOT_VERSION = "phase6c-fitting-input-snapshot-v2"`.
  - `quality_context_fingerprint(analysis)` covers analysis only.
- `resume_builder/docx_projects_skills_replacer.py`: bounded coarse/exact + local-refinement fitting; B2.43 whole-résumé comparison is used in local refinement and quality context is integrated as of R3c.
- `database/phase9f_tailoring_execution_manager.py`: normal generation/fit lifecycle, Phase 8 orchestration, reuse/validity checks.

**Uncommitted changes observed (treat as Codex B2.54e-R3d WIP, not committed truth):**

- `resume_builder/docx_projects_skills_replacer.py`: adds `assess_reduction_candidate`, `reduction_quality_cache_key`, `bounded_quality_alternatives`, `quality_reduction_tournament`, and quality-aware branch selection around the reduction path.
- `resume_builder/fitting_provenance.py`: appends `+r3d-bounded-quality-branch-search-v1` to `PHASE6C_SEARCH_ALGORITHM_VERSION`; bumps snapshot version to `phase6c-fitting-input-snapshot-v3`; extends `quality_context_fingerprint` to include `resume_profile`.
- `database/phase9f_tailoring_execution_manager.py`: passes `quality_resume_profile` into prepared fitting input.
- Modified WIP tests: `tests/test_fitting_input_snapshot.py`, `tests/test_phase6c_bounded_fitting.py`, `tests/test_phase9f_tailoring_execution.py`.
- Modified WIP note: `B254e_Achievement_and_Phase8_Validation.md`.
- `diagnostics/` itself is untracked.

Any statement below about those files describes the current worktree unless it explicitly says committed HEAD. Do not assume the WIP behavior is accepted or complete.

---

## High-level production execution pipeline

### 1. Application and frozen Phase 9F execution context

Authoritative modules:

- `tailoring/phase9f_orchestrator_ui.py`
- `tailoring/phase9f_jd_intake.py`
- `tailoring/phase9f_tailoring_execution.py`
- `database/phase9f_tailoring_execution_manager.py` (`prepare_phase9f_tailoring_execution`, `prepare_or_reuse_phase9f_tailoring_execution`)
- `tailoring/phase9f_application_confirmation.py` / `database/phase9f_application_confirmation_manager.py`

Responsibilities:

- Bind one application session to an exact JD, profile/workspace context, source résumé artifact, and section scope (Projects/Skills addressable or locked).
- Freeze the evidence snapshot and generation/fit input identities before paid or deterministic stages.
- Persist execution status, stage outputs, events and provenance in the tailoring-execution tables.
- Reuse an existing execution only when its identity/scope/source artifact policies match.

Key policy constants in `tailoring/phase9f_tailoring_execution.py`:

- `PHASE9F_F_VERSION = "phase9f-tailoring-execution-v1"`
- `PHASE9F_F_IDENTITY_POLICY_VERSION = "phase9f-tailoring-execution-identity-v3"`
- `PHASE9F_F_STAGE_OUTPUT_POLICY_VERSION = "phase9f-f-stage-output-v2"`
- `PHASE9F_F_SECTION_SCOPE_POLICY_VERSION = "phase9f-f-addressable-section-scope-v2"`
- `PHASE9F_F_EVIDENCE_SNAPSHOT_POLICY_VERSION = "phase9f-f-frozen-evidence-snapshot-v2"`
- `PHASE9F_F_FITTING_POLICY_VERSION = "phase9f-f-existing-fit-adapter-v2"`
- `PHASE9F_F_GENERATION_SETTINGS_POLICY_VERSION = "phase9f-f-generation-settings-stage-v1"`
- `PHASE9F_F_FIT_SETTINGS_POLICY_VERSION = "phase9f-f-fit-settings-stage-v2"`
- `PHASE9F_F_SOURCE_ARTIFACT_POLICY_VERSION = "phase9f-f-exact-source-artifact-v1"`
- `PHASE9F_F_CONTENT_CHANGE_POLICY_VERSION = "phase9f-f-visible-resume-content-change-v1"`

### 2. JD extraction, canonical requirements and deterministic scoring

Authoritative modules:

- `analysis_stability/stable_evidence_scoring.py`
- `analysis_stability/evidence_support.py`
- `tailoring/phase6d6_structured_matching.py`
- `tailoring/phase8_requirement_reconciliation.py`
- `tailoring/phase9f_scoring_policy_registry_v312b2190.py`

Core mechanisms in `stable_evidence_scoring.py`:

- Raw JD span extraction and requirement-row construction.
- `classify_jd_statement_semantics` / `requirement_is_score_eligible` / `requirement_is_tailoring_eligible`.
- `canonicalise_requirements` and versioned decomposition of compound requirements.
- `build_resume_evidence_index` + `link_requirement_matches` + `validate_linked_matches`.
- `compute_deterministic_alignment`, `build_stable_analysis`, `stable_analysis_input_fingerprint`.
- Structured matching path: `tailoring/phase6d6_structured_matching.py` (`apply_structured_requirement_matches`, `STRUCTURED_MATCH_VERSION = "phase6d6-structured-match-v1.3"`).

Scoring policy identity:

- Active runtime scorer comes from `SCORING_VERSION = DEFAULT_NATIVE_SCORER if _V312A17_RUNTIME_ACTIVE else ROLLBACK_SCORER`.
- `DEFAULT_NATIVE_SCORER = P3C2D4` in `phase9f_scoring_policy_registry_v312b2190.py`.
- Registry contains exact policy-upgrade edges (`POLICY_ONLY_EDGES`, `JD_SCOPE_EDGES`) and intentionally separates "registered" from "active". It also supplies `needs_exact_recheck` and `enforce_fresh_receipt` for historical receipts.
- Auxiliary version constants: `JD_SEMANTIC_ELIGIBILITY_VERSION`, `CANONICAL_REQUIREMENT_DECOMPOSITION_VERSION`, `NON_REQUIREMENT_FILTER_VERSION`, `CREDENTIAL_EVIDENCE_POLICY_VERSION`, `CAPABILITY_NONE_RECOVERY_POLICY_VERSION`, `CAPABILITY_EVIDENCE_RESELECTION_POLICY_VERSION`, `TECHNOLOGY_REGISTRY_RESOLUTION_VERSION`.

Decision boundaries:

- Whether a JD statement is a score-eligible/tailoring-eligible requirement vs non-requirement, preference, credential or excluded semantic row.
- Whether compound requirements split safely.
- Whether an evidence row counts as direct/transferable/weak/none support for a requirement.
- Scoring identity must remain stable unless a reviewed policy edge/version bump is intentional.

### 3. Tailoring generation: Projects and Skills

Authoritative modules:

- Orchestration: `database/phase9f_tailoring_execution_manager.py` (`run_phase9f_normal_generation`, `run_phase9f_tailoring_projects_skills`)
- Writer stages: `tailoring/project_section_tailor.py` (`tailor_projects_section`), `tailoring/skills_section_tailor.py` (`tailor_skills_section`)
- Deterministic ranking: `tailoring/stable_tailoring_ranking.py`
- Bullet allocation: `tailoring/deterministic_bullet_allocation.py`
- Selection/quality layers:
  - `tailoring/adaptive_project_selection_v3.py`
  - `tailoring/adaptive_skill_selection_v2.py`
  - `tailoring/portfolio_quality_v311.py`, `portfolio_quality_v312b1.py`, `portfolio_quality_v312b13.py`, `portfolio_quality_v312b141.py`
  - `tailoring/same_work_admission_b249a.py`, `tailoring/phase9f_prefit_dedupe_v39.py`, `tailoring/phase9f_bullet_redundancy.py`
  - `tailoring/phase9f_lead_intro_v310.py`, `tailoring/phase9f_v39_final_bullet_review.py`, `tailoring/final_uniqueness_b249d.py`
  - `tailoring/technology_display.py`, `tailoring/project_identity.py`

Core flow:

1. Manager prepares frozen inputs: baseline/stable analysis, frozen evidence rows, source sections, settings/model binding and input fingerprint.
2. Projects stage builds candidate pool and deterministic ranking using stable analysis requirement links, then applies deterministic bullet allocation and optional writer/LLM rephrasing.
3. Skills stage derives supported skill candidates from frozen profile/evidence/analysis, ranks them, and applies skill compaction/selection policies.
4. Post-selection safeguards (pre-fit dedupe, lead intro, uniqueness, admission, technology display) run before a generation is considered complete.
5. Completed generation is persisted with generation identity, settings, input fingerprint, content identity and stage outputs. Exact reuse requires matching identity/context and completed stages.

Key generation policy identities (from `quality_cache_inspector_b2550f.generation_policy_identity` and `stable_tailoring_ranking.py`):

- `PROJECT_RANKING_VERSION` (`phase6b1-project-ranking-v6` when development evidence enabled, else `v4`)
- `QUALIFICATION_PROJECT_RANKING_VERSION = "phase6b1-project-ranking-qualification-v2"`
- `SKILL_RANKING_VERSION = "phase6b1-skill-ranking-v7-compact-programming"`
- `QUALIFICATION_SKILL_RANKING_VERSION = "phase6b1-skill-ranking-qualification-v3"`
- `EVIDENCE_MAPPING_VERSION = "phase6d-capability-taxonomy-evidence-mapping-v1"`
- `PROJECT_RELEVANCE_METADATA_VERSION = "phase6b1-capability-aware-project-relevance-v1"`
- `LOW_CONFIDENCE_SELECTION_VERSION = "phase6b1-low-confidence-project-selection-v1"`
- `same_work_admission_b249a.VERSION = "project-achievement-admission-v2+" + RELATIONSHIP_VERSION`
- `phase9f_bullet_redundancy.VERSION = "project-achievement-relationships-v7"`
- `phase9f_prefit_dedupe_v39.VERSION = 'phase9f-v39-pre-fit-dedupe-v4+' + RELATIONSHIP_VERSION`
- `phase9f_lead_intro_v310.VERSION = "phase9f-v310-lead-first-intro-dedupe-v2"`
- `adaptive_project_selection_v3.POLICY_VERSION = "adaptive-project-selection-v3-b2550-explainable-portfolio-marginal-v1"`
- `adaptive_skill_selection_v2.POLICY_VERSION = "adaptive-skill-fit-selection-v2.3-full-pool"`

Decision boundaries:

- Interpreter bounds: the qualitative and quantitative boundaries between deterministic ranking scores, evidence protection, portfolio/marginal-contribution selection, and writer output.

### 4. Fit preparation and quality-context binding

Authoritative modules:

- `database/phase9f_tailoring_execution_manager.py` (`_run_phase9f_normal_fit`, `_fitter_kwargs_with_prepared_input`, `build_phase9f_normal_fit_input_fingerprint`)
- `resume_builder/docx_projects_skills_replacer.py` (`prepare_fitting_input_snapshot`, `PreparedFittingInput`)
- `resume_builder/fitting_provenance.py`
- `tailoring/tailoring_generation_fingerprint.py` (`TAILORING_FINGERPRINT_VERSION`, `TAILORING_LOCK_POLICY_VERSION`)
- `tailoring/phase9f_prefit_dedupe_v39.py`, `tailoring/phase9f_lead_intro_v310.py`, `tailoring/phase9f_v310_lead_intro*`
- `tailoring/phase9f_evidence_optimizer_v33.py`, `phase9f_jd_relevance_optimizer_v35.py`, `phase9f_multi_project_evidence_v36.py`

Responsibilities:

- Apply adaptive project/skill selection modes and portfolio preparation to the completed generation.
- Resolve section locks and effective limits (`max_projects`, effective bullet ceiling, minimum total skills, spacing/density/margin options).
- Build the immutable fitting input snapshot and fingerprint (blocks, prompt/settings and source artifact identities).
- Bind frozen quality context: stable analysis and résumé profile are passed to fitting as `quality_analysis` / `quality_resume_profile`.
- Reuse a completed fit only when fit input fingerprint, render policy version and uniqueness/status checks match; otherwise start a new fit attempt (possibly restoring the previous generation as a draft).

Policy and provenance:

- `TAILORING_FINGERPRINT_VERSION = "tailoring-input-fingerprint-v3"`
- `TAILORING_LOCK_POLICY_VERSION = "tailoring-section-locks-v2"`
- `PHASE6C_SEARCH_ALGORITHM_VERSION` (see policy identity section)
- `FITTING_INPUT_SNAPSHOT_VERSION` / `FITTING_INPUT_FINGERPRINT_VERSION`
- Manager constructs a composite `v312b11_effective_render_policy` string from base Phase 9F normal-fit policy plus active selection/dedupe/lead/narrative/base-preservation/candidate-search versions. This is stored on the fit lease/receipt and is part of fit reuse compatibility.

### 5. Deterministic fitting and layout optimization

Authoritative module:

- `resume_builder/docx_projects_skills_replacer.py` — `generate_tailored_resume_copy_fit_one_page` is the fit authority and stage orchestrator.
- `resume_builder/evidence_aware_fitting.py`
- `resume_builder/fitting_render_optimizer.py`
- `resume_builder/fitting_lazy_candidate_path_v312b16.py`
- `resume_builder/paired_witness_fitting_p3c2d1b.py`
- `resume_builder/car_retention.py`
- `resume_builder/skills_section_compactor.py`
- `resume_builder/adaptive_skill_restoration.py`
- `resume_builder/horizontal_skill_packing_b231a.py`
- `resume_builder/pdf_layout_geometry.py`
- `resume_builder/native_render_cache_b230.py`
- `resume_builder/immutable_snapshot_docx.py`
- `resume_builder/source_template_fidelity_b246.py`
- `resume_builder/project_header_format.py`

Observed pipeline inside `generate_tailored_resume_copy_fit_one_page` (committed baseline):

1. **Preparation**: `prepare_fitting_input_snapshot` or prebuilt `PreparedFittingInput`; establish working Projects/Skills, source signature, render options and budgets.
2. **Reduction candidate generation** (`build_reduction_candidates`):
   - Evidence-aware project reductions via `evidence_aware_fitting.build_evidence_aware_project_reductions`; optional lazy path via `lazy_project_reductions`.
   - Skill reductions via `skills_section_compactor` / `count_skill_reduction_candidates`.
   - Portfolio reduction prioritization via `portfolio_quality_v312b13.prioritize_portfolio_reductions`.
   - Paired-witness protection via `paired_witness_fitting_p3c2d1b.protect_reductions`.
   - Candidate metadata includes quality-loss estimates, candidate order and change identity.
3. **Safe reduction path** (`build_safe_reduction_path`): choose a cumulative deterministic reduction sequence, then evaluate candidates where quality context exists (B2.43 whole-résumé quality and R3c context integration).
4. **Coarse probes**: render cumulative reduction counts, verify page count with native rendering and measure layout geometry.
5. **Exact boundary search**: binary/bounded search between a fitting count and an overflowing count to find the smallest reduction path that fits one page.
6. **Local refinement**: bounded local probes around the exact boundary (`FIT_LOCAL_REFINEMENT_LIMIT`) using the whole-résumé comparison and layout geometry to try better alternatives.
7. **Restoration / reinvestment**:
   - Adaptive skill restoration (`adaptive_skill_restoration`, `skills_section_compactor.restore_skill_change`).
   - Horizontal skill packing (`horizontal_skill_packing_b231a`) and single-line category handling (`pdf_layout_geometry`).
   - Full-pool guard / native space reinvestment (`full_pool_guard_b231a1`) and joint optimization campaigns (`b228_live_joint`, `b228h_candidate_search`, `joint_gap_campaign_b228d5`) when enabled.
8. **Final selection and return payload**: selected DOCX/PDF paths, final Projects/Skills, change list, optimization stats, provenance snapshot, quality/space diagnostics, Phase 8 status metadata.

Bounds/termination (committed constants):

- `FIT_RENDER_BUDGET = 96`
- `FIT_COARSE_INITIAL_REMOVALS = 4`
- `FIT_LOCAL_REFINEMENT_LIMIT = 8`
- `FIT_RESTORATION_RENDER_BUDGET = 8`
- `DEFAULT_MINIMUM_TOTAL_SKILLS = 8`
- LibreOffice timeout constants are bounded per single/batch conversion.

Authoritative layout mechanism:

- Native rendered DOCX->PDF page count and geometry are the fit authority (`measure_resume_layout`, `count_pdf_pages`, PDF page fill helpers); estimates are used for planning/ordering, not final page acceptance.
- `native_render_cache_b230` caches native render artifacts keyed by package/environment/input identity (`VERSION='b230a-native-pdf-cache-v1'`, `LOOKUP_VERSION='b230a2-cross-application-v1'`).
- `immutable_snapshot_docx` materializes normalized immutable source snapshots (`immutable-snapshot-docx-v1`).
- `source_template_fidelity_b246.VERSION = "b246-source-template-fidelity-v1"` and `project_header_format.VERSION = "project-header-format-v2-b254e-deduplicated-source-subtitle"` influence rendering/format identity.

Fit sub-policy identities:

- `PHASE6C_FITTING_VERSION = "phase6c-evidence-aware-fitting-v1"`
- `PHASE6C_RETENTION_TIEBREAK_VERSION = "phase6c2-retention-priority-v1"`
- `PHASE6C_BULLET_FUSION_VERSION = "phase6c3-safe-bullet-fusion-v3-anaphoric-context"`
- `PHASE6C_CAR_RETENTION_VERSION = "phase6c4-car-retention-v2-selective-compaction"`
- `PHASE6C1_OPTIMIZATION_VERSION = "phase6c1-exact-safe-render-v2-format-metadata"`
- `fitting_lazy_candidate_path_v312b16.VERSION = "phase6c-v312b16-lazy-path-v1"`
- `paired_witness_fitting_p3c2d1b.VERSION = "p3c2d1b-native-reduction-protection-v1"`, `PREPARATION_VERSION = "p3c2d1b-preparation-v1"`
- `pdf_layout_geometry.VERSION = "b228-native-layout-geometry-v3"`
- `skills_section_compactor.VERSION = "skills-section-compactor-v2-b254e-marginal-capability"`
- `adaptive_skill_restoration.VERSION = "b228-adaptive-restoration-v2.2-consistent-shortlist+b231a-horizontal-packing-v1+b231a1-full-pool+b254e-marginal-quality"`
- `horizontal_skill_packing_b231a.VERSION = "b231a-horizontal-packing-v1"`
- `full_pool_guard_b231a1.VERSION = "b231a1-full-pool-protection-v3-b254e-vertical-reinvestment"`
- `b228_live_joint.VERSION = "b228d6-live-joint-v2"`
- `b228h_candidate_search.VERSION = "b228h-complete-pool-search-v19-b254d-r1"`
- `joint_gap_campaign_b228d5.VERSION = "b228d5-native-gap-layout-campaign-v1.5-b254d-r1"`
- `optimizer_search_checkpoint.VERSION = "complete-joint-checkpoint-v2"`
- `portfolio_quality_v312b1.VERSION = "portfolio-quality-v312b1-fit-input-marginal-v1"`
- `portfolio_quality_v312b13.VERSION = "portfolio-quality-v312b13-depth-sensitive-fitting-v1"`
- `portfolio_quality_v312b141.VERSION = "portfolio-quality-v312b141-fast-quality-native-gated-v2"`

Decision boundaries:

- **Reduction vs protection**: evidence/loss estimates order candidates; paired witness and protection tiers reject unsafe reductions; native render decides whether space was actually saved.
- **Boundary search vs quality improvement**: coarse/exact search finds the minimum fitting cumulative path; local refinement/restoration/reinvestment search for a higher-quality fitting state.
- **Estimated vs native layout**: geometry estimates guide coarse planning; native rendering and page count decide acceptance.
- **Budget exhaustion vs proof**: hitting render/elapsed/search budget is a limitation, not proof that no better fitting candidate exists.
- **Committed RC3 limitation**: earlier alternatives still rely on the cumulative reduction path; whole-résumé comparison is used in local refinement but not for all earlier alternatives. Safeguards reject local regressions but may not recover unexplored alternatives. R3d WIP adds bounded quality branch alternatives/tournament; do not document that as accepted behavior until committed and validated.

### 6. Whole-résumé quality and inspector layers

Authoritative modules:

- `tailoring/unified_content_quality_b243.py` (`VERSION = "b2431-marginal-utility-refinement-v3-b254e-whole-resume-contribution"`)
  - `audit`, `quality`, `compare`, `regression`, `layout_utilization`, `project_contribution`, `skill_tradeoff`, `policy_active`.
- `tailoring/resume_quality_inspector_b254e.py` (`VERSION = "b254e-resume-quality-inspector-v2"`)
  - `compare_whole_resume`, `read_exact_document_content`, `inspect_final_resume`.
- `tailoring/project_narrative_b239b.py` (`authenticated_quality`)
- `tailoring/quality_cache_inspector_b2550f.py`
  - policy manifests: `generation_policy_identity`, `fit_policy_identity`, `cache_policy_identity`, `current_policy_identity`, `policy_identity_fingerprint`, `inspect_saved_quality_cache`.

Decision boundaries:

- Quality safeguards are a selection gate over authenticated output; they do not invent or alter the authoritative JD score or grant evidence to a project/skill.
- Exact document readback must succeed; incomplete/unauthenticated readback fails closed rather than reporting "clean".
- Whole-résumé marginal contribution, project complementarity, technical depth, recency, activity/marginal contribution, redundancy/corroboration are distinct signals; local improvement does not automatically prove whole-résumé improvement.

### 7. Phase 8 verification and approval lifecycle

Authoritative modules:

- `database/phase9f_tailoring_execution_manager.py`
  - `_b254e_content_quality_receipt`
  - `_phase8_validity_issues`
  - `run_or_reuse_phase9f_normal_generation_phase8`
  - `reconcile_phase9f_tailoring_approval`
- `tailoring/phase8_verification.py`
- `tailoring/phase8_auto_verification.py`
- `tailoring/phase8_final_improvement_verdict_v1.py`
- `tailoring/final_uniqueness_b249d.py`
- `tailoring/job_match_ab_analysis.py`
- `tailoring/b228_base_preservation.py`
- `tailoring/phase9f_v364_document_reverify.py`

Responsibilities:

- Build before/after verification over the exact final document and active scoring policy.
- Verify generation/application binding, document artifact identity, snapshot fingerprint, `phase8_version`, `approval_gate_version`, scoring-policy freshness, uniqueness receipt policy and Job Match A/B lifecycle.
- `_b254e_content_quality_receipt` compares exact source and candidate document readback through `compare_whole_resume`/`authenticated_quality`, records improvement vs regression vs equivalence, and marks `native_score_modified: False`.
- Status lifecycle includes `waiting_for_phase8`, `waiting_for_approval`, `completed`; approval reconciliation requires the exact recorded verification fingerprint and refreshed blueprint readiness.
- Automatic Phase 8 reuse is only allowed when `phase8_verification_is_current` passes; otherwise returns a refresh reason and requires fresh verification.

Phase 8 policy identities:

- `PHASE8_VERIFICATION_VERSION = "phase8-before-after-verification-v10"`
- `PHASE8_BASELINE_RESOLUTION_VERSION = "phase8-current-scorer-baseline-v1"`
- `PHASE8_PREAPPROVAL_GATE_VERSION = "phase8-preapproval-gate-v1"`
- `PHASE8_AUTO_VERIFY_VERSION = "phase8-auto-verify-v1"`
- `phase8_requirement_reconciliation.RECONCILIATION_VERSION = "phase8-final-evidence-reconciliation-v3"`
- `phase8_final_improvement_verdict_v1.VERSION = 'phase8-final-initial-and-selected-base-verdict-v1'`
- `final_uniqueness_b249d.VERSION = "project-document-uniqueness-v5-tabless-headings+" + RELATIONSHIP_VERSION`
- `b228_base_preservation.VERSION = 'b228g-native-base-preservation-v2-b254e-content-quality'`
- `phase9f_v364_document_reverify.CONTRACT_VERSION = 'phase9f-v364-selected-base-source-docx-v1'`

### 8. Persistence, caches and receipts

Authoritative storage/managers (identities and lifecycle only; no DB contents were opened for this doc):

- `database/phase9f_tailoring_execution_manager.py` — execution rows/events, normal generation versions, fit lease/result, Phase 8 output, approval reconciliation.
- `database/tailoring_generation_control.py`
- `database/phase9f_session_revision.py`, `database/phase9f_application_execution_manager.py`, `database/phase9f_exact_verified_reuse_manager.py`
- `tailoring/evidence_cache_lifecycle.py`, `tailoring/evidence_cache_management.py`, `tailoring/evidence_intelligence_cache.py`
- `tailoring/phase9f_optimizer_cache_v312b214b3.py` (`VERSION = 'phase9f-v312b214b3-exact-trial-cache-v1'`)
- `tailoring/optimizer_candidate_keyword_cache.py`
- `resume_builder/native_render_cache_b230.py`
- `tailoring/phase9f_optimizer_diagnostics_v312b214b4.py`
- `tailoring/phase9f_v363_selection_receipts.py`

Cache/policy identity requirements observed:

- Generation reuse is bound to generation input fingerprint, frozen context/settings, and generation policy manifest.
- Fit reuse is bound to fit input fingerprint, composite render-policy version, uniqueness check, and `quality_policy_identity`.
- Phase 8 reuse is bound to exact document artifact identity, snapshot fingerprint, verification/approval-gate versions, active scoring policy, uniqueness receipt policy, and A/B lifecycle.
- Native render cache is keyed by package/environment/input identity, not merely DOCX path.
- Evidence intelligence cache exposes policy fingerprints for project recognition, achievement relationships, requirement screening and candidate keywords through `quality_cache_inspector_b2550f.cache_policy_identity`.
- Inspectors (`resume_quality_inspector_b254e`, `quality_cache_inspector_b2550f`) are read-only and must not open private cache DBs or expose résumé text/paths.

---

## Authoritative module map (quick reference)

| Concern | Authoritative module(s) |
| --- | --- |
| JD canonical requirements and deterministic scoring | `analysis_stability/stable_evidence_scoring.py`, `analysis_stability/evidence_support.py`, `tailoring/phase6d6_structured_matching.py` |
| Active scorer and policy upgrade edges | `tailoring/phase9f_scoring_policy_registry_v312b2190.py` |
| Execution identity, frozen evidence snapshot, section scope | `tailoring/phase9f_tailoring_execution.py`, `database/phase9f_tailoring_execution_manager.py` |
| Project/Skills generation and ranking | `tailoring/project_section_tailor.py`, `tailoring/skills_section_tailor.py`, `tailoring/stable_tailoring_ranking.py`, `tailoring/deterministic_bullet_allocation.py` |
| Aggregate content quality / marginal contribution | `tailoring/unified_content_quality_b243.py`, `tailoring/resume_quality_inspector_b254e.py` |
| Fitting stage orchestration and search | `resume_builder/docx_projects_skills_replacer.py` |
| Evidence-aware reductions/fusion | `resume_builder/evidence_aware_fitting.py`, `resume_builder/fitting_render_optimizer.py`, `resume_builder/fitting_lazy_candidate_path_v312b16.py` |
| Restore/reinvest/joint search | `resume_builder/adaptive_skill_restoration.py`, `resume_builder/skills_section_compactor.py`, `resume_builder/horizontal_skill_packing_b231a.py`, `tailoring/full_pool_guard_b231a1.py`, `tailoring/b228_live_joint.py`, `tailoring/b228h_candidate_search.py`, `tailoring/joint_gap_campaign_b228d5.py`, `tailoring/optimizer_search_checkpoint.py` |
| Native rendering, geometry and render cache | `resume_builder/docx_projects_skills_replacer.py`, `resume_builder/pdf_layout_geometry.py`, `resume_builder/native_render_cache_b230.py`, `resume_builder/immutable_snapshot_docx.py`, `resume_builder/source_template_fidelity_b246.py` |
| Fit provenance and policy identities | `resume_builder/fitting_provenance.py`, `tailoring/quality_cache_inspector_b2550f.py` |
| Phase 8 verification/freshness/approval | `tailoring/phase8_verification.py`, `tailoring/phase8_auto_verification.py`, `tailoring/phase8_requirement_reconciliation.py`, `tailoring/final_uniqueness_b249d.py`, `database/phase9f_tailoring_execution_manager.py` |

---

## Unresolved details intentionally deferred

These were not exhaustively read in this bounded checkpoint and should be investigated before implementing or asserting behavior:

1. Exact internal scoring formulas/weights and current `SCORING_VERSION` runtime selection details in `stable_evidence_scoring.py` (including all policy-edge activation conditions and rollback behavior).
2. Exact selection/writer prompt behavior and scoring formulas in `project_section_tailor.py`, `skills_section_tailor.py`, `stable_tailoring_ranking.py`, and `deterministic_bullet_allocation.py`; whether LLM output can override deterministic rankings in each mode.
3. Full semantics of all fitting decision functions in `docx_projects_skills_replacer.py` (coarse/exact/local/restoration/reinvestment handoff, protection tiers, candidate dedupe and budget accounting) — only public structure and call boundaries were inspected.
4. Exact behavior and completeness of R3d WIP in `docx_projects_skills_replacer.py`, `fitting_provenance.py` and `phase9f_tailoring_execution_manager.py`; treat as unverified/uncommitted until tests and review complete.
5. Which policy identities in `quality_cache_inspector_b2550f.fit_policy_identity()` are actually written into each receipt/cache namespace vs only computed for diagnostics; verify per artifact.
6. Exact Phase 8 verification result schema and all refresh-reason branches; current document inspected only the freshness checks and manager call sites.
7. All cache invalidation/TTL/epoch/budget rules in `evidence_cache_lifecycle.py`, `evidence_intelligence_cache.py`, `phase9f_optimizer_cache_v312b214b3.py`, and `native_render_cache_b230.py`.
8. Exact historical-incumbent comparison paths (`portfolio_quality_v312b141.compare_and_select`, `b228_live_joint`, `phase9f_v37_*`, `phase9f_starting_source_ranking`) and when they write receipts vs only diagnostics.
9. Representative application matrix fixtures and their availability/compatibility; no database or résumé artifacts were opened for this doc.
10. Registry/guards/targeted-runner implementation against this architecture (next B2.55.0 milestone).

## Notes for future work

- Always state whether behavior is committed HEAD or uncommitted WIP.
- Prefer exact policy constants and manifest functions over duplicated hard-coded strings.
- Do not modify production files from `diagnostics/` work; document proposals for review.
- Any cache/receipt correctness claim must distinguish exact reuse, incompatible historical entry, missing/invalid entry, unevaluated candidate, and non-meaningful optimization hit.

## B3.5 Skills policy boundaries (implemented through c-3b-1)

- Classification: `technology_first_skill_admission` supplies the shared explicit technology-source predicate used by `technology_display`.
- Admission: `assess_visible_skill_admission` determines visible eligibility; `b228h_evidence_pool` screens automatic candidates, `b35_joint_skill_admission` adapts current evidence, and `joint_gap_campaign_b228d5` rechecks exact verified additions. Preserve manual/locked incumbent content.
- Utility: `b35_skill_utility` consumes relevance-classified rows and current analysis, returning selection-only incremental coverage, relevance and project support. It does not modify native scores or acceptance. Fresh classification is a caller obligation, not proven by the version alone.
- Selection: `b228h_candidate_search` uses individual utility for additions/exchanges. Whole-slate aggregation and candidate-project context binding are pending c-3b-2; quality-aware packing, final provenance and cache acceptance remain separate.
- Enforcement: use the existing registry protections `REG-SKILLS-CLASSIFICATION-009`, `REG-SKILLS-ADMISSION-004` and `REG-SKILLS-UTILITY-010`. Registered-path coverage is not proof of exhaustive caller coverage. Native acceptance remains pending.
