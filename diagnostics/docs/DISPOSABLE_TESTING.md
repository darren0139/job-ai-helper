# Lightweight disposable manual testing

Run from a code worktree directly under the main repository's `.validation-work`.
Stop existing application and background workers before mounting or launching.
Do not use this launcher for production. No patch is applied or committed by it.

## Reuse the current App 27 database

```powershell
Set-Location "$workspace"
.\Disposable_Streamlit.cmd
```

Open http://127.0.0.1:8502. Ctrl+C stops the foreground server.
Reuse generated content and request fresh fitting rather than loading the old fit.
Export DOCX, PDF, Phase 8 receipt and debug bundle. Compare exact generation IDs,
selected Skills, score, page geometry and utility timing. Do not regenerate via API.

## Mount a different backup (optional)

```powershell
.\Mount_Test_Database.ps1 -AppId 27
```

Select a structured backup `<backup>/data/applications.db`. SQLite backup reads the
source and creates a new sibling `manual-*` workspace; existing databases are not
replaced. The existing fixture relocation helper copies selected application DOCX/PDF
references and reports missing relative references. External or conflicting references
block mounting. Other saved artifacts, caches and applications are not relocated;
this is not a full backup restore. Inspect the report before proceeding. A failed
mount can leave a partial clone; do not launch it.

Use the printed `Disposable_Streamlit.cmd --workspace "..."` command to launch
with the new storage. The current code worktree supplies the application source.

## Boundaries

The existing browser harness guarded server checks effective SQLite and résumé output
paths and blocks non-loopback Python socket connections and external document/database
opens. The launcher additionally rejects redirected/shared files and redirects known
auxiliary databases and temporary directories. This is not an OS sandbox: subprocesses,
other file types, local proxies and external workers are not comprehensively guarded.
Do not run concurrent workers or configure local API proxies. Zero paid calls must
be checked in the debug receipt; do not treat this launcher as a billing guarantee.
Windows launch and representative native acceptance remain owner-run checks.

For automated browser acceptance retain `Browser_Regression.cmd` and the existing
harness. No new dashboard or parallel regression framework is introduced.
