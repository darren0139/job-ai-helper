# Achievement uniqueness regression fixtures

## Public synthetic tier

The [portable fixture](b250c6_achievement_regressions.json) represents equivalent achievements, directional subsumption, partial overlap, and independent technical contributions. The fixture uses invented wording and stable synthetic keys. CI exercises production allocation, prefit checks, optimizer screening, fitting restoration, and document auditing with this data.

```sh
python -m tools.achievement_regression_replay public
python -m tools.achievement_regression_replay public --native
```

The native group uses LibreOffice and verifies one-page output, actual DOCX wording, and requirement and claim floors. The standard quick and full suites include the fast public tests. The native group can be selected separately in GitHub Actions.

## Private exact tier

Store private inputs and exact replay results under the repository's ignored `.private-replay/` directory or in a designated private location outside the checkout. The following command accepts existing B2.47a case inventories. Use an inventory for each profile, and override its paths locally before capture. New private cases can use their own stable case keys. Each must bind the exact Selected Base and final DOCX to a saved native preservation or Phase 8 receipt. The original B2.47a cohort remains the requirement for its full benchmark gate.

```sh
python -m tools.achievement_regression_replay pack --spec /private/cohort.json --packet .private-replay/cohort
python -m tools.achievement_regression_replay private --packet .private-replay/cohort
```

Packing authenticates the frozen Selected Base, final DOCX, JD, and saved verification binding. It stores exact document bytes and an allowlist of replay fields. The frozen packet contains personal documents and exact evidence. Its manifest binds the member filenames, hashes and sizes. Replay reads only the packet. It calls the same allocator and prefit functions as the public fixture, plus B2.47a production fixed-frontier optimizer screening and Phase 8 analysis of the exact saved DOCX. It blocks file-backed SQLite and network access. This command verifies saved documents and reports their recorded page counts. The public native group checks fresh pagination separately.

The `pack` command requires an ignored path and rejects paths already in the Git index. Check the contents of the proposed index before publishing. Force-adding an ignored file bypasses Git's ignore rules.

## Add a case

1. Capture the exact frozen artifacts and verify their association before extracting a private case. The read-only extractor can capture a minimized investigation record from an application snapshot. The source database and extracted evidence remain private.
2. Reproduce the failure using the exact private packet. If the issue involves native pagination, use the existing native replay procedure with a disposable output directory.
3. Create a synthetic case that preserves the relationship, source roles, protections, and failing stage. Exercise the actual policy and assert the output behavior. Review the fixture and its related tests for identifiers, contact data, paths, credentials, application history, and exact source wording before adding them to the index.
