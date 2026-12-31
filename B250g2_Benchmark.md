# B2.50g.2 benchmark commands (Windows Command Prompt)

Run these commands from the repository root with the project Python environment active. The frozen packet, manager spec, database bindings and reports live in a durable private directory outside the checkout and outside Codex visualization storage.

```cmd
set "REPO=%CD%"
set "PRIVATE=%USERPROFILE%\Documents\Job-AI-Helper-PrivateBenchmarks\B250g2"
set "PACKET=%PRIVATE%\cohort"
set "MANAGER_SPEC=%PRIVATE%\cohort_spec.json"
set "MANAGER_SCRATCH=%PRIVATE%\manager-scratch"
set "REPORTS=%PRIVATE%\reports"
if not exist "%REPORTS%" mkdir "%REPORTS%"
```

The durable fixture packet contains 12 cases. Its identity is `c3b1217705fdb3c52dadae4e3cb66299152c8a931f2d25e450b375c0c2665872`. The adjacent private manager spec binds each case to exact packet artifact bytes and to an explicit source database path plus main/sidecar hash baseline. Databases remain at their existing locations and are opened read-only for cloning.

Verify the packet before replay:

```cmd
python -B tools\b247a_cross_profile_benchmark.py verify --packet "%PACKET%" --allow-additional
```

## Preflight

Preflight filters the same frozen packet cases accepted by execution. It is planning only; manager replay separately checks the spec digest, database binding and artifact hashes.

```cmd
python -B tools\b247a_cross_profile_benchmark.py preflight --packet "%PACKET%" --app-id 162 --mode manager --allow-additional
python -B tools\b247a_cross_profile_benchmark.py preflight --packet "%PACKET%" --app-id 26 --mode manager --allow-additional
```

## Fixed-document current-policy benchmark

The complete packet command remains available. Filters apply to the actual benchmark execution.

```cmd
python -B tools\b247a_cross_profile_benchmark.py run --packet "%PACKET%" --screen --allow-additional --output "%REPORTS%\fixed-cohort.json"
python -B tools\b247a_cross_profile_benchmark.py run --packet "%PACKET%" --screen --app-id 162 --allow-additional --output "%REPORTS%\app162-fixed.json"
python -B tools\b247a_cross_profile_benchmark.py run --packet "%PACKET%" --screen --app-id 26 --allow-additional --output "%REPORTS%\app26-fixed.json"
```

## Native rendering of exact historical documents

Native rendering uses packet DOCX bytes and keeps scratch files under the ignored repository `.private-replay\b250g2` directory.

```cmd
python -B tools\b247a_cross_profile_benchmark.py replay --packet "%PACKET%" --mode native-render --app-id 162 --scratch "%REPO%\.private-replay\b250g2\native-render" --allow-additional --output "%REPORTS%\app162-render.json"
python -B tools\b247a_cross_profile_benchmark.py replay --packet "%PACKET%" --mode native-render --app-id 26 --scratch "%REPO%\.private-replay\b250g2\native-render" --allow-additional --output "%REPORTS%\app26-render.json"
```

## Native fitter replay

This replays the production fitter using saved Projects/Skills and the exact saved fitter invocation. It does not rerun source ranking or the manager's joint optimization.

```cmd
python -B tools\b247a_cross_profile_benchmark.py replay --packet "%PACKET%" --mode native-fit --app-id 162 --scratch "%REPO%\.private-replay\b250g2\native-fit" --allow-additional --output "%REPORTS%\app162-fit.json"
python -B tools\b247a_cross_profile_benchmark.py replay --packet "%PACKET%" --mode native-fit --app-id 26 --scratch "%REPO%\.private-replay\b250g2\native-fit" --allow-additional --output "%REPORTS%\app26-fit.json"
```

## Targeted full-manager replay

The repository-managed `tools\manager_replay_v2.py` is dispatched by the benchmark CLI. Case filters apply to actual child-process runs. The manager spec and packet are both required and must have the same frozen digest.

The application filter selects matching frozen cases from the private spec:

```cmd
python -B tools\b247a_cross_profile_benchmark.py replay --packet "%PACKET%" --manager-spec "%MANAGER_SPEC%" --manager-scratch "%MANAGER_SCRATCH%" --mode manager --app-id 162 --allow-additional --output "%REPORTS%\app162-manager.json"
python -B tools\b247a_cross_profile_benchmark.py replay --packet "%PACKET%" --manager-spec "%MANAGER_SPEC%" --manager-scratch "%MANAGER_SCRATCH%" --mode manager --app-id 26 --allow-additional --output "%REPORTS%\app26-manager.json"
```

To replay one case, replace the application filter with `--case-id "%CASE_ID%"`, using the case ID from the private spec.

For each manager case, the runner verifies the frozen packet digest and exact artifact bytes, checks the source database and SQLite sidecars against the private baseline, makes a disposable clone, routes both the bound database and the repository's default application database path to that clone, restricts unexpected database paths, blocks socket connections and runs with offline flags. Source integrity is measured before and after the run and written into the private per-case detail JSON, including when a run is blocked after entering the guarded stage. Provider-call telemetry is reported as `not_measured`; offline enforcement is not presented as provider telemetry.

The adapter writes a summary report and a sibling `<report-name>.details` directory. These outputs include status, hashes, scores, counts, stop reasons and integrity outcomes while excluding evidence wording and database paths. Failed or mismatched bindings stop the replay.

## Report comparison

```cmd
python -B tools\b247a_cross_profile_benchmark.py compare-any --reference "%REPORTS%\app162-fit.json" --candidate "%REPORTS%\app162-manager.json" --output "%REPORTS%\app162-fit-vs-manager.json"
python -B tools\b247a_cross_profile_benchmark.py compare-any --reference "%REPORTS%\app26-fit.json" --candidate "%REPORTS%\app26-manager.json" --output "%REPORTS%\app26-fit-vs-manager.json"
```

The comparison labels policy differences and separates incompatible Base, JD or evidence identities. Missing historical fields remain unavailable.

## Execution boundaries and limitations

- Fixed-document, native render, native fitter and manager replay are executable through the repository CLI.
- Preflight is planning only. It does not execute or attest to a replay.
- Fixed and native fitter replay block network access; native fitting also blocks SQLite access. Manager replay uses a read-only source snapshot and a disposable database clone.
- `provider_call_telemetry` is `not_measured`. The harness does not claim that an observed provider-call count is zero.
- The frozen evidence, exact resumes, private spec and database bindings are private local fixtures and are not in the repository. Keep the entire `%PRIVATE%` directory local.
- Native rendering and fitting require the repository's supported LibreOffice renderer to be available.
- The runner does not generate applications or call a model-backed candidate-generation path.
- A manager replay can return `INCOMPLETE_OR_BLOCKED` when current production fitting or verification guards reject a frozen case. The replay reports that result and does not bypass the guard.
- The private database bindings point to the current machine's source database locations. Moving either source database requires updating the local spec and establishing a fresh integrity baseline.

## Renderer and interruption diagnostics

Native-fit replay uses production LibreOffice discovery. Receipts include the launcher and renderer environment identity, the actual prepared fit fingerprint, and the saved fingerprint for comparison. A renderer failure without a measurable PDF is separate from a measured multi-page result. Fitter replay uses isolated scratch and blocks SQLite, so persistent PDF and layout reuse is measured only in the production manager path.

Compare manager reports by source generation, separately from the saved output generation. The original B2.50g.2 App 26 summary mislabeled the full-manager entry with the latest case label. The source generation belongs to the older frozen case. The authenticated standalone result for the latest generation remains a separate native-fit reference.

Complete joint search uses a monotonic deadline for screening, candidate fitting and verification boundaries. A running LibreOffice batch receives the remaining time as its subprocess timeout. Cancellation is cooperative. An in-progress Python scoring or verification call, renderer cleanup, and an active SQLite transaction must finish or reach a safe checkpoint. The joint budget starts at joint search and excludes initial fitting and final publication safeguards. A separate density pass may run after normal search completion within its existing limit. Timeout or cancellation skips that follow-up pass and retains the last fully verified eligible result. Interrupted candidates are retryable.
