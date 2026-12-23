# B2.54a and B2.54b background tailoring

## What runs in the background

Normal Phase 9F uses the SQLite-backed worker for Projects & Skills generation,
Generate & Fit from eligible settings, and fitting a selected normal draft. A
fresh generation still requires the paid Projects & Skills acknowledgement.
Generate & Fit with a selected generation keeps the fit-only behavior. The
worker uses the existing Phase 9F manager, fitting controls and Best-of trial.
Best-of intent comes from the submitted settings. Its normal exact-document
receipt is available on return through the existing comparison UI when the
source and policy qualify. A completed fit can have no comparable Best-of trial.
Verification and approval remain separate actions. Legacy Phase 9F private
stages and ordinary historical fit routes still run through their original UI.

## Ownership and recovery

The queue is a SQLite sidecar beside the workspace database. Status queries
avoid changing the workspace database revision. One transaction deduplicates
active submissions by application. Another claims the oldest eligible job and
stores an attempt owner. The coordinator enforces a one-worker limit for the
configured workspace, including concurrent Streamlit sessions and processes.
The worker holds a kernel file lock for liveness. A new process can classify
abandoned claims after acquiring that lock. It marks them interrupted and
preserves any existing stage receipts. The first workspace render on a
restarted server starts recovery when there is active work. Queued jobs retain
their original inputs and are revalidated before execution. Interrupted
attempts are never automatically replayed.

The request stores workspace and Phase 9F execution fingerprints, current
scope and evidence compatibility, draft identity, canonical fit and generation
settings, explicit model, provider-configuration fingerprint, Best-of mode,
and cache settings and bypass intent. The worker resolves source bytes through
the established manager. Credentials remain in the normal provider
configuration. Queue and status reads use independent short-lived connections.
The worker shares no Streamlit session state with the foreground.

Result publication checks current scope and attempt ownership. The application
database writer compares the relevant dependency rows under its write lock.
Unrelated application writes no longer invalidate the attempt.
The fitted draft is also checked for edits made during fitting. This protects
the normal result-row write. A Workspace or Evidence Library change can still
leave immutable artifacts and individual stage receipts available for audit.
Loading the result is an explicit action with currentness checks. It does not
replace an unrelated workspace selection merely because work finished.

## Cancellation

Queued cancellation is terminal immediately. Running cancellation records a
request and waits for a safe boundary. The first provider request and any
subsequent requests, including retries, pass a cancellation check. An in-flight
request can finish, and its recorded usage and completed stage data are retained.
The worker checks generation stage boundaries, the existing fitter and optimizer
checkpoints, historical draft iteration, Best-of candidate and render boundaries,
and result publication. A running native subprocess may take time to return.
The queue acknowledges cancellation after the worker stops. If completion won
the transaction race, the completed status remains. Previously completed
artifacts, historical drafts, cache entries and approvals remain available.

The Application Session uses a one-second Streamlit fragment while the selected
application has active work, then returns to a static panel at a terminal state.
Queue wait and per-stage elapsed times come from persisted timestamps. Debug &
Diagnostics timing logs include submit and status-read durations. Provider calls with unknown outcomes still require
the existing explicit retry acknowledgement. Provider billing remains
authoritative when a response could not be recorded.

## Future concurrency

Claims, request settings, worker ownership and cancellation are scoped to an
attempt. The active-worker limit is in the coordinator. B2.55c can retain the
queue schema and replace the single liveness lock with per-slot liveness and
shared resource limits. Before enabling multiple workers, validate provider
limits, any remaining process-global routing, native Office and LibreOffice
process isolation, checkpoint and output path collisions, and cache contention.
The worker leaves scoring, ranking, tie-breaking and adaptive candidate order
inside the existing deterministic engines. Candidate-level parallel work still
requires independent evaluation state and validation of budgets, adaptive
dependencies and historical-draft parity.

## Windows live validation

Start the application from the project virtual environment with
`.venv\Scripts\python.exe -m streamlit run app.py`. Open an eligible saved
application and choose an existing draft for a fit-only check. Submit the fit,
visit Tracker, then return and watch its status refresh automatically. Try cancellation from a second
browser tab viewing the same application. Once the worker stops, confirm the
terminal state and submit again. A completed result is attached automatically
when the original Application Session is still viewing the unchanged workspace.
Use **Load background result** when the session is new, the workspace was edited,
or an older draft was deliberately selected. Review Phase 8 separately. A separate fresh Generate & Fit check can
make paid model calls and should be performed only with the usual acknowledgement.

## B2.54a.1 diagnosis and validation

The saved first-application attempt failed during fitting with only `ValueError` recorded.
Its original message and traceback were not retained, so the exact throw site
cannot be established. The old database-wide revision fence could reject
publication after an unrelated write. A disposable regression reproduces
that condition and checks that an edit to the target still blocks publication.
The second-application job was submitted after that failure and completed
separately. Those records do not establish overlapping ownership. Eligibility
also depends on the selected application's own prerequisites and acknowledgement.
The UI now exposes applicable blockers and refreshes the full page when a
status transition changes which controls are enabled.

New failures retain a sanitized operation stack and stage, attempt and request
identities, known dependency names and recovery guidance. Unknown exception
messages are withheld. Enable Debug & Diagnostics to download the sanitized
failure. Existing attempts cannot acquire missing tracebacks retroactively.

### Disposable browser harness

Install Playwright and its Chromium browser in the project environment if not
already available. Run from Windows CMD with the project environment activated.
Choose a new scratch directory for each run. These directories contain private
database copies, documents, screenshots and logs. Keep them local and excluded
from Git. The source database is opened read-only. The app runs in the scratch
workspace with external connections and provider completion blocked.

```bat
python -m pip install playwright
python -m playwright install chromium
set /p APP_A=First application ID:
set /p APP_B=Second application ID:
set /p GENERATION_ID=Existing draft generation ID for first application:
python -B tools\b254_background_browser.py --database data\applications.db --scratch .private-replay\b254-controlled-1 --port 18546 --mode controlled --application %APP_A% --application %APP_B%
python -B tools\b254_background_browser.py --database data\applications.db --scratch .private-replay\b254-native-1 --port 18544 --mode native --application %APP_A% --generation %GENERATION_ID%
python -B tools\b254_background_browser.py --database data\applications.db --scratch .private-replay\b254-sync-1 --mode native --application %APP_A% --synchronous-from .private-replay\b254-native-1\data\applications.db.tailoring-jobs.sqlite3
```

Controlled mode replaces expensive generation and fitting with cancellable
barriers while retaining the real UI, queue, navigation and ownership paths.
The second application must expose normal Projects & Skills generation.
An optional third eligible application can be supplied with another
`--application` argument to test a distinct subsequent queue claim.
Native mode uses the real fitter and renderer on the saved draft. The synchronous
comparison uses the recorded request settings in a separate clone. Choose eligible
applications and a saved draft from the local workspace. Browser errors and queue
observations are saved in `browser-record.json`; terminal output is in
`streamlit.log`. Native mode can take several minutes. No live-provider test is
provided. The harness does not publish or approve documents in the source workspace.

### Recorded validation

The isolated native fit completed with one page. Its normal-fit comparison
recorded Job Match 46 against selected Base 36. The synchronous normal-fit replay
produced the same DOCX bytes, projects and skills. Both retained four projects,
13 bullets and 33 skills. The joint search held the incumbent after exhausting
its time budget. Background and synchronous search evaluated different numbers
of render requests, so matching output does not imply identical search paths.
The background job reached Best-of and completed. The synchronous comparison
covered the normal fit, including joint optimization, and did not separately
replay the Best-of display receipt. Phase 8 verification and approval were not
performed. Core Match was not independently measured in these receipts.

The focused background, Phase 9F execution, Streamlit execution, Best-of and
working-settings modules ran 106 tests successfully. A further targeted
dependency-fence test passed. Browser screenshots and full logs remain in the
private disposable workspace.

The two-application browser run passed with independent browser contexts.
It navigated to Tracker and back, queued and cancelled generation and
Generate & Fit while the first fit remained active, then queued generation
again. That job started after the first completed and acknowledged running
cancellation. The run clicked Load background result. A distinct third eligible
application and a separate fourth application were not validated in this run.
The controlled run used barriers for expensive work. The separate native run
used the real fitter and renderer. Browser error collection reported no page
errors in either successful run.

### Loading completed background results

When the submitting browser session remains open on the application, a clean
workspace automatically hydrates the completed generation through the normal
guarded workspace loader. The panel distinguishes a generated Projects + Skills
draft from a fitted résumé, shows identity-based content and score comparisons,
and indicates when historical best-draft protection retained an incumbent.
Manual loading remains available for a fresh browser session or a changed view.
Projects + Skills loads editable generated content. Generate & Fit loads the saved
fit, document controls and normal verification workflow. A saved Best-of mode
opens its comparison without scheduling a new trial. Loading never approves a
draft. If the source or policy identity changed, use Résumé Workspace to inspect
the saved version. Execution-only cache and provider settings do not invalidate
the ability to view an otherwise matching result.

| Existing workflow | Background result handling |
| --- | --- |
| Projects, skills, editing and rewrites | Shared generation hydrator and existing editors |
| Base/Final scores and evidence coverage | Existing saved-result and Phase 8 views |
| Project reductions and fitted content | Existing fit receipt views |
| Optimizer and Best-of | Saved mode and exact-document display receipt; no automatic new trial |
| Historical protection and version selection | Existing Résumé Workspace and lifecycle gates |
| Cache diagnostics | Existing per-execution summary |
| DOCX/PDF and verification | Existing artifact controls and Phase 8 action |
| Approval and debug bundle | Existing explicit approval and lazy debug controls |

## B2.54c.1 progress and result feedback

The `jobs` row remains authoritative. `progress_json` is one bounded latest-state
snapshot written through `BackgroundJobs.progress`; it stores only stage labels,
content-free messages and numeric counters. It is not a second event log.
`outcome_json` stores generation identities, hashes of Projects, project bullets,
Skills, documents and layout, plus intersecting numeric score fields and compact
cache/optimizer summaries. It never stores résumé wording. Old sidecar files are
upgraded in place by adding nullable telemetry columns; existing job, attempt and
generation identities remain unchanged.

The application panel polls only while the selected application has active work
and uses the pinned Streamlit fragment API. It shows queue position, live wait and
execution times, the current real stage, recorded stage durations, cancellation,
and available candidate/render counts. It does not display a percentage. Source
or policy checks and publication checks still run in the normal worker/hydrator.
Automatic hydration is permitted only in the submitting session when the
app-scoped editable result view fingerprint still matches its submission
baseline. A changed workspace, deliberate history selection or another browser
session retains its view and gets the explicit load action. A loaded view has a
separate session-local fingerprint so post-load edits are not described as
up-to-date. No result is approved automatically.

Focused unit command:

```bat
.venv\Scripts\python.exe -m unittest tests.test_phase9f_background_b254c1 -v
```

## Proposed B2.54c.2 reuse

B2.54c.2 should build the global task indicator and task panel from the same
`BackgroundJobs` records and the same `progress`/`outcome` payloads. Add a bounded
`recent_jobs(limit, statuses, before_sequence)` query with application identity
joined only from authenticated workspace rows. Keep queue claiming, attempt
ownership and cancellation in their current service. The global panel should
call the same application result hydrator and report the session-local hydration
fingerprint as `loaded`, `conflict`, or `not present`; it must not invent another
result state. Completion notifications should be keyed by `(job_id, ended)` in
session state and dismissed without deleting history. Preserve one active worker
and do not add parallel fitting or a second poller.

For local recovery checks, run the browser harness with a new scratch directory.
The source database and queue are read-only. The harness copies completed receipts
and maps the workspace identity to the disposable clone. `--verify` runs Phase 8
only in the clone. Choose application IDs with completed background jobs.

```bat
python -B tools\b254_background_browser.py --database data\applications.db --scratch .private-replay\b254-recovery-1 --mode recovery --application %APP_A% --application %APP_B% --verify
```

Screenshots and logs may contain private résumé content. Keep the scratch directory
local. The browser check compares the downloaded DOCX hash and checks that
navigation and loading leave the queue unchanged.

New background submissions record the button action and paid-generation
acknowledgement. A queued generation without that acknowledgement stops before
generation. Older completed records may lack this metadata and cannot establish
which UI action or person authorized a request. A retry acknowledgement is a
separate field.

### Three-application acceptance

Run from the repository root in Windows Command Prompt with the project
environment activated and Playwright Chromium and the native document renderer
installed. Use a new scratch directory for each run. No source database is
needed. The fixture creates three separate confirmed applications and drafts
from synthetic shared evidence. They have distinct application and generation
identities and share a JD and source blueprint.

```bat
python -B tools\b254_background_browser.py --mode three-controlled --scratch .private-replay\b254-controlled-new --port 18543 --timeout 3600
python -B tools\b254_background_browser.py --mode three-native --scratch .private-replay\b254-native-new --port 18544 --timeout 3600
python -B tools\b254_background_browser.py --mode three-mixed --scratch .private-replay\b254-mixed-new --port 18545 --timeout 3600
python -B tools\b254_background_browser.py --mode queue-stress --scratch .private-replay\b254-stress-new
```

The controlled and mixed modes use the existing synthetic fit writer. The mixed
generation-only action replays its saved synthetic draft without a provider
request. Native mode uses the production fitter and selects Balanced joint
optimization in the UI. All browser modes submit through the actual Streamlit
controls, hold jobs at an explicitly enabled disposable-only fitting boundary,
release them in order, load the results, check downloads and run Phase 8 in the
clone. Best-of receipts are checked when present. A missing receipt is reported
as absent and does not establish that a Best-of challenger was eligible.

The scratch directory contains screenshots, a queue timeline, Streamlit logs,
and a machine-readable artifact and verification summary. Queue stress runs
without a browser and checks concurrent claims and submissions, ordering,
cancellation and ownership. Keep scratch files local. The browser runs require
an unused port. Barriers are bounded by the test timeout and are released on
failure. Ordinary application execution does not install them.

To retry only result hydration, downloads and Phase 8 checks after a completed
three-app run, use the same mode and scratch directory with
`--resume-verification`. This does not submit jobs or run fitting again.

```bat
python -B tools\b254_background_browser.py --mode three-native --scratch .private-replay\b254-native-new --resume-verification --port 18544
```

### Representative private workloads

Use three saved editable drafts with current normal Phase 9F bindings, distinct
exact JDs and distinct drafted Projects and Skills, multiple projects and
bullets, and saved supported Skills rankings. The applications may share an
Evidence Library pool. Set `APP1`, `APP2`, and `APP3` in CMD to each
`application_id:full_generation_id` pair. Set `SOURCE_DB` and `ARTIFACT_ROOT`
to the matching workspace database and the root that contains its documents.

```bat
python -B tools\b254_background_browser.py --mode three-representative --database "%SOURCE_DB%" --artifacts-root "%ARTIFACT_ROOT%" --draft %APP1% --draft %APP2% --draft %APP3% --scratch .private-replay\b254-representative-new --port 18557 --timeout 5400
```

Add `--preflight-only` with a new scratch directory to check eligibility before
starting the browser. An older scoring-policy binding must go through the
ordinary supported reconfirmation or policy transition before replay. If a
case needs preparation, use a disposable workspace. The tool opens the source
database read-only, stages the selected applications' saved documents with byte
checks, and starts Streamlit against the clone. Absolute saved document paths
must resolve beneath the supplied artifact root. Rebasing them can invalidate
older receipts that fingerprint the full fit payload. Native protection and
verification continue to check compatibility before using them.

The browser selects Portfolio Quality, Full-pool optimized Skills and Thorough
effort, and checks the effective queued settings, including complete screening.
The production worker uses the real optimizer, fitter, renderer and publication
pipeline. The runner verifies the durable final generation even when historical
protection retains a different version. It requires at least one native joint
challenger request across the cohort. A verified incumbent can win. Best-of
reports are collected for the exact document when the production workflow saves
one. Use `--resume-verification` with the original scratch directory to repeat
only the verification and download checks for three completed jobs.

Keep `representative-preflight.json`, queue timelines, per-fit observations,
screenshots, Streamlit logs and `three-output-validation.json` local. These
files contain private identities or may contain résumé or JD content. Share
only a sanitized report with aggregate counts and anonymous case labels.
Job elapsed time includes the test barrier. Use the separately recorded native
fit and optimizer times when comparing execution cost.

### Regression contracts

The original B1.7 UI tests assumed the Generate & Fit handler called the fitter
directly and updated a synchronous progress widget and a session-local return
trace. The background path submits once from the button handler. The worker
calls the same normal fitter and records application-specific elapsed time,
terminal status and the result identity in its job receipt. The updated tests
exercise the dispatch boundary and render running, failed and completed status
from job receipts.

The Best-of manual retry uses the same trial function as the worker. Its test
still checks the explicit retry action and now exercises the shared function's
forced cache path, exact-document verification, interruption hook and Selected
Base floor check.

### B2.54c.1a hydration and browser acceptance

Opening a saved fitted generation uses its final fitted Projects and Skills
projection. The generated snapshot can contain different sections. When the
background status card finds the completed generation already selected, it
validates the saved result and compares the displayed workspace with that
projection before marking it loaded. Changed views and deliberate historical
selections remain protected. A durable workspace fingerprint permits automatic
hydration after a browser refresh or in another session when the view is clean.
Older requests without that fingerprint require an explicit load.

The browser harness checks visible sections and downloads against saved artifact
hashes. Recovery mode loads completed results without submitting generation or
fitting. Run it against a disposable workspace with its completed queue and
matching artifacts. Use a new scratch path. Add `--verify` to run Phase 8 on the
clone. Keep browser screenshots and logs local because they can contain private
content. The c.2 handover remains pending review of these acceptance results.

The `three-status` mode exercises the real status cards with synthetic jobs,
including queued cancellation, running cancellation and a controlled failure.
It uses the same disposable-only barriers as the other three-app modes.

```bat
python -B tools\b254_background_browser.py --mode three-status --scratch .private-replay\b254-status-new --port 18575 --timeout 600
```

For the B2.54c.2 review, retain the application-scoped job identity, recorded
failure details and explicit loading path. A clean compatible view can hydrate
automatically. A changed view or historical selection remains available for
explicit loading. The browser harness covers refresh and a second context.
Global Task Management remains unimplemented pending approval.
