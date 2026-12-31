# Evidence Intelligence retention and maintenance

Open **Cache & Evidence Intelligence** from the workspace sidebar to inspect storage, browse entries, save settings, and review recorded executions. Under Application Sessions, **Advanced cache controls** offers a one-fit bypass of persistent Evidence Intelligence. The collapsed cache summary below Generate & Fit shows diagnostics for the selected saved fit and an exact-JD maintenance action.

The management page can delete exact entries, multiple entries within a layer, or entries that carry an exact JD, Library record ID, or source fingerprint. An application filter uses its saved raw JD and can include results shared with other applications. Recognition and achievement relationships are preserved when clearing a JD. Older rows may lack associations. Deleting by project name or estimating historical ownership is unsupported. For recognition rows that carry a current Library record ID, **Refresh selected Library records** rebuilds those records through the deterministic project converter.

Evidence Intelligence stores deterministic results in its own tables in the workspace's existing local cache SQLite file. Its layers use exact identities and have no time-based expiry.

| Layer | Previous default | Recommended default |
|---|---|---|
| Native PDF rendering | On | On |
| Native layout evaluation | On | On |
| Project evidence recognition | On | On |
| Achievement relationships | On | On |
| Candidate keyword evaluation | Opt-in | On |
| Requirement screening | Opt-in | Opt-in |

Candidate keyword hits reproduce the exact fitted-document keyword evidence output. The current verifier still reads the artifact and evaluates scoring, source lineage, uniqueness and approval. Requirement screening passes cached-versus-uncached candidate ordering and output parity, but cold writes dominated the measured workload and its warm path was close to the existing evaluator memo. It remains available through Settings or `JOB_AI_HELPER_REQUIREMENT_SCREENING_CACHE=1`.

## Local capacity settings

Save settings beside the cache SQLite file with the suffix `.evidence.json`. The default path is `outputs/native_render_cache_b230.evidence.json`. A sparse file overrides only the specified defaults. For example, this file allocates more relationship rows and raises the shared logical payload limit.

```json
{
  "total_payload_bytes": 50331648,
  "layers": {
    "evidence_relationships_v1": {
      "entries": 98304,
      "payload_bytes": 3145728
    }
  }
}
```

| Layer key | Logical payload budget | Entry limit | Payload per item | Key input per item |
|---|---:|---:|---:|---:|
| `evidence_intelligence_v1` | 32 MiB | 8,192 | 256 KiB | 256 KiB |
| `evidence_relationships_v1` | 2 MiB | 65,536 | 64 B | 64 KiB |
| `requirement_screening_v1` | 8 MiB | 32,768 | 4 KiB | 16 KiB |
| `optimizer_candidate_keyword_v1` | 8 MiB | 2,048 | 128 KiB | 512 KiB |

The default overall budget is 36 MiB of logical payload. Recognition stores structured candidates and receives the largest budget. Relationship labels fit in 64 bytes, including JSON encoding. Screening stores a label and reason and retains the 4 KiB result safeguard. Entry limits account for SQLite row and index overhead even when results are short.

The candidate layer stores the deterministic keyword evidence report for an exact fitted DOCX. It may contain résumé evidence wording and should stay in local cache storage. The verifier still reads the current DOCX, computes scores, checks lineage and uniqueness, and determines readiness. Layout, renderer, search checkpoints, and approval receipts have their own authorities.

The per-layer JSON keys are `payload_bytes`, `entries`, `item_bytes`, and `input_bytes`. All values must be positive integers. `tailoring.evidence_cache_lifecycle` provides `default_settings()`, `load_settings(cache_path)`, and atomic `save_settings(cache_path, settings)` for local tooling. New cache objects load the settings on construction. Invalid configuration disables workspace Evidence Intelligence reuse until the file is corrected.

**Enable persistent caching** controls new cache scopes, including native rendering, layout and persistent search checkpoints. It preserves stored entries. Advanced settings expose individual layer switches. The JSON file stores the global switch as `persistent_enabled` and explicit layer preferences in `enabled`. The existing evidence-wide, offline, native-render and individual layer environment overrides retain their effects. A global local opt-out prevents an individual layer override from enabling persistence.

Existing saved `false` values remain disabled. Legacy Settings could save an untouched checkbox as `false`, so an old implicit choice may look identical to a deliberate opt-out. Missing keys inherit the new recommendations. **Restore recommended defaults** resets local overrides and budgets on request. Environment overrides still apply.

## Inspection and maintenance

Use `EvidenceIntelligenceCache.for_workspace(application_db_path)` to resolve the workspace cache and profile. Its `relationships()` and `requirement_screening()` methods resolve the respective policy identities. Use a new cache object after saving settings.

| Operation | Behavior |
|---|---|
| `store.inspect(limit=50, offset=0)` | Read-only counts and logical bytes across layers and for the selected profile, a paginated entry summary, and physical SQLite, WAL, journal and shared-memory file sizes. Entry pages contain fingerprints and metadata. |
| `store.maintain()` | Migrate legacy metadata and enforce current limits without waiting for an evaluation. |
| `store.maintain(prune_obsolete=True)` | Also remove entries from the selected layer and profile whose stored policy differs from the store's current policy. |
| `store.maintain(clear_profile=True)` | Clear the selected profile from all Evidence Intelligence layers. |
| `store.maintain(clear_layer=True)` | Clear the selected layer across profiles. |

Maintenance returns deletion counts by reason. A transaction fences pending writes from scopes that observed an earlier maintenance generation. Those scopes can finish using their deterministic results, and new scopes can populate the cache. Scope-level access updates are batched and coalesced within 15 minutes. Capacity enforcement ranks entries by recent use within each profile before comparing profiles.

Compatible rows already on disk keep their keys and values. Legacy rows use their written timestamp as the initial last-used time. An evidence edit or deletion prevents reuse through exact dependency matching and authenticated input selection. Obsolete source versions remain eligible for capacity eviction because the cache lacks a complete inventory of every application's valid historical source scope.

Budgets apply to logical payloads. Physical file usage includes SQLite overhead and other cache tables. SQLite can reuse freed pages after deletions. Maintenance does not compact the shared file or change the native rendering and checkpoint retention policies.

### Streamlit inspection

Open **Cache & Evidence Intelligence** in the sidebar for workspace-wide inspection, configuration and maintenance. In **Application Sessions**, the collapsed summary below **Generate & Fit** shows recorded execution counters. Open **Inspect cache for this application** inside that summary to query the selected application's exact saved JD. It uses the current evidence profile and the same maintenance backend as the global page.

The inline view also offers read-only inspection of shared recognition and relationships in that profile. A JD deletion preview identifies any other saved applications with the same raw JD text. Existing entries without authenticated JD metadata do not appear in the exact JD view. Cache policy compatibility is separate from current source eligibility.

The inspector starts with counts for both scopes. A populated scope shows its first page immediately. Click a table row or use **Find an entry on this page** to open its details. The selector and table use the same layer and entry key, even when projects share a title. Evidence source labels reflect stored metadata. Advanced filters offer policy compatibility and an inventory-wide search, and Technical diagnostics offers exact fingerprints. **Reset filters** clears the filter criteria. Paging controls appear only when another page is available. Empty scopes and filter misses have separate messages. Opening inspection never creates cache tables or populates entries; evidence payloads load after an explicit request.

The contextual inspector runs as a Streamlit fragment. Expansion, inspection, scope changes, filters, and pagination can rerun that fragment independently. Confirmed maintenance triggers a full refresh. Navigation retains display preferences and discards confirmations and prepared downloads.

Use **Prepare Cache Diagnostics** to assemble the selected generation's recorded diagnostics for a JSON download. Opening a session or preparing the download does not run fitting or verification. **Verify exact fitted résumé** revalidates a saved result when its current receipt is missing or stale.

### Debug & Diagnostics

In **Application Sessions → Settings → Debug & Diagnostics**, turn on **Enable debugging** and choose **UI performance timing**, a profiling target, or both. Preferences apply to subsequent operations and remain available while navigating in the same browser session. A new session starts with debugging and profiling off. The existing extracted résumé text control is display-only. Project candidate and input debug panels wait until explicitly expanded. The fit-specific debug bundle, evidence receipts and cache activity remain separate from timing logs.

Timing writes stage names, elapsed times and existing diagnostic counters to the terminal. Optional local logging keeps one temporary file per session, rotating at 256 KiB. Use **Prepare diagnostic log download** to take a bounded snapshot and **Clear diagnostic log** to discard the session file and prepared snapshot. Clearing the file does not clear terminal history, external shell redirects, application records or caches. Future operations can start a new log while recording remains enabled. Profiling captures one invocation of the selected stage and prints at most 15 identifiers for each of cumulative and self time. **Arm profiling again** schedules another capture.

UI timing and profiling controls require no server restart. Environment values take precedence for their corresponding control. `JOB_AI_HELPER_UI_TIMING=0` disables broad timings, `JOB_AI_HELPER_UI_TIMING=1` enables them, and an empty `JOB_AI_HELPER_UI_PROFILE` disables profiling when present in the process environment. Startup before UI preferences exist requires environment variables supplied at launch. To change an existing server's inherited environment, restart it with the desired values.

For startup timing from Command Prompt:

```bat
set JOB_AI_HELPER_UI_TIMING=1
streamlit run app.py
```

Capture the first open after a server restart, then leave and return to the same saved application in that process. Keep the same panels open in both captures. Compare `startup_imports_and_definitions` and `startup_schema_and_session` separately. The time from server-ready to the first `script_startup` includes time before Streamlit enters the script.

The nested spans identify workspace and generation reads, generation schema access and JSON deserialization, receipt currentness, and source and result panels. Frozen evidence stages include the calling function. Compare timestamps within the same script thread since nested durations overlap. A rerun or stop can interrupt an outer span. These timings measure server-side work.

Once a specific stage dominates, choose it in the searchable profiling selector. For environment-driven capture, use a stage name such as `JOB_AI_HELPER_UI_PROFILE=session_blueprint_currentness`. Profiling adds overhead, so use ordinary timing for comparisons. Terminal and local timing logs exclude arguments, résumé or JD text, credentials and payloads. For subsequent Command Prompt launches, remove the environment settings using `set JOB_AI_HELPER_UI_TIMING=` and `set JOB_AI_HELPER_UI_PROFILE=` to let the UI control them.

Application view preferences are kept per workspace and application in the current Streamlit session. Returning from Tracker, Cache or another page restores supported tabs and panels, the valid saved generation selection, and whether inline inspection was open. The cache browser revalidates the restored scope, filters, page and selected entry against current inventory. Missing versions and entries fall back to an available view. Prepared exports and pending maintenance actions are cleared when leaving. Streamlit does not reliably preserve exact scroll coordinates across these page reruns. **Jump to fitting and saved results** is the native section link after working in results. Preferences expire with the Streamlit session.

In disposable UI tests, restoring cache panel state took 0.4–1.6 ms. Returns with the inspector already open took about 31–42 ms in the fragment, including its bounded metadata queries. The query shape is one metadata facet pass and a bounded content page, plus counts and exact-JD validation. No generation-list rebuild is introduced by the inspector. See the catalogue timings below for the separate full-render read path.

### Generation catalogue and live validation

Application Session display consumers share a projected generation catalogue. Each full script run starts a new render snapshot. A browser session can reuse up to four compatible catalogues across navigation. The first reader on each render checks the workspace file identity, the generation mutation marker, and SQLite `PRAGMA data_version` on the same read-only observer connection. Committed workspace edits, including edits from other connections, invalidate retained results. The observer keeps no open transaction and closes when its workspace cache is released. If freshness cannot be checked, the display reads a fresh projection. Artifact availability is checked again when a retained catalogue is used.

The catalogue omits candidate, project, skill and fitting diagnostic payloads, and callers receive independent copies. Selected full records, Blueprint currentness, evidence and policy validation, score projection, Phase 8 and approval still use the applicable fresh authority. Navigation itself still produces a full script rerun. The log distinguishes `result=session_reused` from reuse inside one render.

The Streamlit 1.58 runner supplies the fragment IDs scheduled for a rerun. Catalogue reuse requires a positively identified full script run. A fragment-only run, missing runtime context, or unrecognized runtime signal uses a fresh reader. The contextual cache panel does not read generation history on a fragment rerun.

The execution summary separates successful stores and computations from actual cache hits and current inventory. Overview and Settings show effective configuration and its source. Settings edits the local preference. A layer-specific environment override takes precedence over that local choice, and the workspace override can disable the whole evidence cache.

On a disposable workload shaped by read-only generation length metadata (25 rows and 76,604,766 JSON bytes per full list), twelve list readers fetched approximately 919 MB on each unprojected trial. Two identical-input trials took 75.412 and 69.686 s at checkpoint `09d5746`, 72.950 and 67.752 s on the former read path, and 2.449 and 2.006 s for twelve consumers sharing one projected catalogue. This comparison measures catalogue work only, excluding full render, selected-record checks and startup.

The same workload in a disposable Streamlit navigation harness retained eight full script runs in both modes. Returning from Cache, Tracker, and a second application took 4.87, 5.15, and 5.67 s with render-only reuse. Session reuse took 2.83, 2.79, and 3.05 s and avoided one projected query/decode (about 1.42 MB) on each return. Both modes renewed the projection after a write. A separate disposable fragment test recorded 223 ms for opening inspection, 180 ms for a scope change, and 75 ms for closing the panel. The parent run count stayed fixed. These harness times exclude the live application's other panels and currentness checks.

The corresponding source query returned 1,421,516 projected JSON bytes. The main caller is `_get_resume_workspace_context_for_decision`, reached from sidebar restoration, workflow overview, recovery, Blueprint guidance, edit-draft status, and tailoring, score, and fitted-result views. Phase 8, managed generation controls, and frozen-source/history display callers also use the catalogue. The original trace did not record stack identities for its unnamed calls. The new trace records those for any remaining full-list reads. Execution recovery, optimizer warm starts, historical challenger evaluation, and destructive operations still use fresh database reads when they need full records.

For the pre-checkpoint live check in Command Prompt, start from the repository with its virtual environment active:

```bat
set "JOB_AI_HELPER_UI_TIMING=1"
set "JOB_AI_HELPER_UI_PROFILE="
.venv\Scripts\python.exe -m streamlit run app.py > "%TEMP%\b252e5-live-timing.log" 2>&1
```

Open the affected saved application, open cache inspection, and select an entry. Visit Tracker and Cache & Evidence Intelligence and return from each. Verify that the inspection, source filter and entry return without a pending maintenance action. Switch the inline scope once. Stop Streamlit with Ctrl+C. Compare `application_session_render` for full runs, `generation_view_catalogue` for reuse, `cache_restore_view` for panel state, and `application_cache_fragment` for cache-only interactions. Nested spans overlap. Keep the timing log local. Generate & Fit is unnecessary for this check.

### B2.52e.6 long-page navigation

Application Sessions has an **Application sections** sidebar. Links appear as the
workflow renders the corresponding sections, including on partially configured
applications. Jump links and Back to top use the browser's same-document anchors.
Use **Section to resume → Remember section** to save an explicit destination
for this workspace and application. On return from Tracker or Cache, use the
Resume link. Opening cache, result and verification panels also records their
section. Ordinary scrolling and anchor clicks are browser-local. Streamlit
does not report the viewport position to the application.

For live validation, enable Debug & Diagnostics and UI timing, open a fitted
application, jump to saved results, remember that section, visit Tracker, and
return. Check that jumping adds no application render and unchanged navigation
reuses the generation catalogue. Open skill evidence details and confirm the
fragment updates independently. Check a second application's bookmark separately.

### Execution roadmap following B2.52e.6

Generation and fitting currently run synchronously. The Phase 9F manager already
owns frozen identities, generation persistence, uncertain model-attempt recovery
and normal fitting's cooperative cancellation callback. The UI still supplies a
widget progress callback, restores the result to the active session, and schedules
Best-of through session state. Optimizer campaign checkpoints record candidate
work but do not claim ownership of an application execution.

1. Add durable attempt ownership to the Phase 9F lifecycle. Atomically claim an
   immutable request with workspace, application, execution and draft identities,
   confirmed Base, JD and evidence fingerprints, model/settings and policy
   versions. Deduplicate submissions across sessions. Validate the claim again
   at publication, including revision changes during fitting.
2. Dispatch one claimed attempt at a time. Start with existing-draft normal fit,
   replace widget callbacks with progress events, and attach completion by
   execution identity. Then integrate generation with existing paid-stage
   accounting and recovery. Capture Best-of intent on submission.
3. Expose bounded read-only status projections in a sidebar fragment. Poll only
   while work is active. Record a cancellation request until the worker confirms
   it at a safe boundary. On restart reconcile interrupted claims and uncertain
   provider attempts before permitting retry. Approval remains a user action.
4. Gate rollout on two-session duplicate submissions, navigation/disconnect during
   work, stale-context publication, worker interruption, cancellation, budget and
   cache parity tests using disposable databases and controlled providers.

### B2.54e quality checkpoint carried into B2.55

The recovered App 163 campaign does not support stale cache as the primary
cause. Pairwise redundancy checks missed collective coverage and broad summaries;
candidate acceptance did not consistently compare the full rendered résumé;
section-local space reinvestment displaced distinct project content; and the
campaign budget left nine shortlisted candidates unexplored. The detailed
evidence is in `B254e_Achievement_and_Phase8_Validation.md`.

The shared B2.43 evaluator and B2.54e inspector now bind content checks to exact
source and final DOCX reads. A bounded native candidate improved over the older
three-project output but was rejected against its stronger frozen Base after
losing one unique Job AI Helper achievement. Keep the hold: the measured quality
vector fell in marginal activity, recency and technical depth despite unchanged
Job Match and one-page fit.

Carry these implementation items into B2.55: feed whole-résumé contribution
into candidate ranking and native space reinvestment; retain authenticated
concrete technology evidence without adding redundant generic capabilities;
compare complementary project depth and recency against existing Experience;
apply the same policy after every restoration and substitution; expose every
mandatory safeguard and rejection reason in the quality inspector; and promote
the saved App 163 source, probe inputs, outputs and receipts into sanitized
durable regression fixtures. Preserve the earlier App 162 results and resolve
the outstanding supported-Python and cross-OS CI failures before claiming full
acceptance.

### B2.55 explainable marginal project selection checkpoint

The existing `portfolio_quality_v311` selector now recalculates an explainable
five-factor score for every candidate slate. The current benchmark weights are
35% saved JD relevance, 25% authenticated marginal requirement coverage,
20% technical depth and evidence strength, 15% gradual recency, and 5% space
efficiency. They remain provisional. Missing evidence factors receive no
credit, and their weights are not redistributed. The score remains separate
from Job Match, Required/Core, and evidence scores.

Requirement contribution is compared with retained Experience and Skills
evidence from canonical analysis and with the other projects in each slate.
Stronger evidence, new Required/Core coverage, overlap, and bounded independent
corroboration are reported separately. The selector reevaluates every bounded
portfolio combination. The native joint optimizer uses the same breakdown as
a final tie-break after its existing native and quality safeguards. The agent
quality inspector can replace the estimated space factor with measured native
geometry. UI comparisons label pre-fit alternatives as estimates and show
which factors and reasons the selected slate used.

The bounded saved-generation comparison covered App 160, App 161, App 162, and
App 163: three recent generations per application, 12 of 12 previews completed,
and every candidate slate retained its recorded Required/Core floor. Alternatives
were compared using saved candidate factors, not separate native renders. The
exact App 163 document replay had measured one-page geometry and a 74.26/100
native space factor. The selected project rows in that replay did not contain
project fit scores or authenticated project-to-requirement links, so its JD
relevance factor was unavailable and project requirement credit was zero.
CyberSphere and Job AI Helper were compared from the actual saved rows without
a forced winner; that document-level comparison lacks JD project links and does
not establish their final résumé value.

The 82-test focused checkpoint, read-only representative benchmark, exact
App 163 score breakdown, and reproduction scripts are retained under
`.private-replay/b254e/app163-ui-r1-review/`. The four-application sample is
enough to check score explainability and safeguard compatibility, not to claim
that the weights are optimal. Broader calibration needs representative saved
profiles with exact project evidence links and native comparisons for actual
alternative slates.

### B2.54d-R1 standardized Skills classification decision and architecture audit

**Agreed decision (preserved; implementation gated):** All tailored résumés must
present Skills using these **five fixed display categories, in this exact order**:

1. `Programming Languages`
2. `Frameworks & Libraries`
3. `Databases & Data`
4. `Tools & Platforms`
5. `Technical Skills`

Empty categories are omitted rather than padded. The implementation must reuse
the existing authoritative technology registry and normalization mechanisms and
eliminate:

- conflicting category definitions across ranking, prompt, display, and compaction,
- inappropriate Base résumé category inheritance,
- arbitrary AI-generated category names, and
- ad-hoc fitting category merges (such as `Languages & Frontend`).

**Gate:** Do **not** begin B2.54d-R1 implementation until **B2.54f acceptance**
and **exact-document validation prerequisites** are satisfied in a supported
Python 3.13 execution environment.

Investigation of the current Skills pipeline identified why App 26, App 162,
and App 163 display inconsistent category sets (4 to 7 legacy/ad-hoc names):

- **Legacy category definitions**: `tailoring/stable_tailoring_ranking.py` uses
  6 legacy categories (`Game & Engine`, `Programming`, `AI & Data`,
  `Backend & Database`, `Web & App`, `Tools`), and
  `tailoring/skills_section_tailor.py` prompts the LLM with 7 legacy categories
  (adding `Cloud & DevOps`).
- **Inherited Base categories & partial normalization**:
  `tailoring/technology_display.py` (`resume-technology-display-v3`) keeps
  `original_category` whenever `intrinsic_category()` returns `None` (allowing
  `Web & Backend` to survive), renames `DevOps & Tools` to `Cloud & DevOps`,
  and assigns capability-mapped tools/IDE/testing items loosely into
  `Cloud & DevOps` or `Backend & Database`.
- **Ad-hoc category merging during fitting**:
  `tailoring/joint_gap_campaign_b228d5.py` and
  `tailoring/b228h_candidate_search.py` merge `Programming` and `Web & App`
  into `Languages & Frontend` to save one line.
- **Category ordering drift**: `tailoring/adaptive_skill_selection_v2.py`
  preserves `original_categories` and sorts unknown categories alphabetically.
- **Registry coverage gaps**: `taxonomy/technology_registry_v1.json` currently
  contains 39 approved entries. Representative skills present in App 26/162/163
  artifacts but missing from the registry include `Jetpack Compose`,
  `Spring Boot`, `Unity`, `PostgreSQL`, `ChromaDB`, `Android Studio`,
  `Python unittest`, `Git`, `GitHub`, `MinIO`, `FMOD`, `Streamlit`, `Coil`,
  `Trivy`, `ImGui`, `ImNodes`, `SQLite`, `Supabase`, `PostgREST`,
  `OpenAI API`, `LiteLLM`, `pypdf`, `python-docx`, `NVIDIA cuDF`, `Kotlin`, and
  `Lua`.
- **Observed artifact defects**:
  - `app163_v3_after`: 7 categories (`Programming`, `AI & Data`, `Web & Backend`,
    `Backend & Database`, `Cloud & DevOps`, `Game & Engine`, `Tools`);
    `Git/GitHub` appears under `Cloud & DevOps` while `GitHub` also appears
    under `Tools`; `Python unittest`, `Android Studio`, and `Jetpack Compose`
    are under `Cloud & DevOps`.
  - `app163_final`: 5 legacy categories (`Game & Engine`, `Programming`,
    `AI & Data`, `Backend & Database`, `Web & App`).
  - `app162_latest`: includes merged `Languages & Frontend` containing `React`,
    `Frontend development`, `Android Studio`, `Jetpack Compose`, `Coil`, and
    `Streamlit`.
  - `app26_skills_before_fit`: 6 legacy categories (`Game & Engine`,
    `Programming`, `Backend & Database`, `Web & App`, `Tools`,
    `Cloud & DevOps`).

Implementation target for B2.54d-R1 (after B2.54f acceptance and exact-document
validation prerequisites pass in Python 3.13): enforce the five fixed display
categories above inside `tailoring/technology_display.py` and
`tailoring/stable_tailoring_ranking.py`, remove ad-hoc `Languages & Frontend`
merging from `joint_gap_campaign_b228d5.py` and `b228h_candidate_search.py`,
align `skills_section_tailor.py` and `adaptive_skill_selection_v2.py`, extend
`taxonomy/technology_registry_v1.json` for missing concrete technologies, bump
policy/display versions in `quality_cache_inspector_b2550f.py`, and update legacy
category assertions across the affected unit tests.

### Separate functional regression task: Cover Letter

- **Status**: Reported broken — separate from optimizer development; reproduction
  and root-cause triage pending (do not lose during B2.54f / B2.54e-R1 /
  B2.54d-R1 work).
- **Primary entry points**:
  - `app.py` (`generate_cover_letter` L659, `revise_cover_letter` L700,
    `Tailored Cover Letter` UI L9602–9717)
  - `database/application_cover_letter_manager.py`
  - `tailoring/application_output_integrations_ui.py`
    (`render_application_output_cover_letter` L22)
  - `tailoring/phase9e_application_result_ui.py` (L191)
  - `tailoring/phase9f_application_execution_ui.py` (L545)
- **Test gap**: No dedicated cover-letter unit/UI regression test file exists
  under `tests/`.
- **Next step**: Reproduce in the provisioned Python 3.13 environment using a
  disposable database and controlled provider stub (zero paid API calls),
  diagnose the failure, fix cleanly, and add focused regression coverage.
