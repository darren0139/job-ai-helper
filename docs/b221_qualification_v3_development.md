# B2.21 qualification-first V3 development checkpoint

V3 is an offline candidate. Its policy is `b221-qualification-first-v3-development-v1`. The V2 classifier, shared scorer, independent evaluator and release gates remain byte-identical to `112d90995cdb1f5846979e2d7c75b3d153a9ab4e`. No activation or generation integration was added.

V3 keeps every native requirement ID and parent weight. It starts with V2 and revisits only selected ambiguous reason codes. A new decision requires one contributing raw parent and an anchored sentence or proved homogeneous facet. The receipt records raw character offsets, normalized wording and each inserted whitespace boundary. Section inference requires the anchored native heading and a contiguous list of observed duty lines. The development rules handle separately the employer preamble, explicit duty verbs, candidate competencies, and exactly allocated list facets. A mixed clause with no independently allocated facets remains unresolved.

## Known development replay

| App | V2 → V3 blockers | V3 Qualification Match on exact documents | Implication |
| --- | ---: | --- | --- |
| 154 | 14 → 0 | Base 7.8571, fitted 7.8571 | Source and modality negative control, now assessable by V3. |
| 155 | 14 → 0 | Base 7.8571, fitted 7.8571 | Keep the existing two-claim factual-review control. |
| 149 | 3 → 0 | Base 18.3333 | The exact Base scope is assessable in V3. A byte-authorized fit is still missing. |
| 140 | 9 → 1 | Withheld | The Linux/Python requirement and optional scripting sentence share a single native atom. |
| 152 | 4 → 0 | No assessable primary qualification | Suitable no-primary control. The successful slate needs a replacement. |
| 158 | 0 → 0 | 85 → 100 | Same V2 and V3 scores. |
| 156 | 0 → 0 | 85 → 100 | Same V2 and V3 scores. |
| 12 | 0 → 0 | 70 → 85 | Same V2 and V3 scores. |

These are known development results. The three original controls are still blocked for a V2 campaign, since that campaign uses the unchanged V2 classifier. V3 cannot stand in for those gates. App 134 remains a reserve prospect.

The 37 focused tests passed in `tests.test_b221_qualification_v3`, `tests.test_b221_qualification_v2`, `tests.test_b221_qualification_candidate`, and `tests.test_b221_qualification_replay` using `.venv/Scripts/python.exe -B -m unittest -q`. Run the read-only comparison with `python -B -m tools.b221_v3_development --readiness benchmark_results/b221_native_canary_readiness_20261129.json --output benchmark_results/b221_v3_development_recheck.json`. The local report records exact JD and DOCX identities, native scorer version, and row-level source-span changes. The frozen B2.24a ZIP was used solely to check its SHA-256 and exclude its raw JD hashes before evaluating a development case.

## Architectural proposals

- **Nested headings and section boundaries.** Preserve a hierarchy of raw heading spans and item offsets. Attest the immediate parent heading and indentation or list structure, and abstain when two sections claim the same item. Store the exact heading stack separately from classification.
- **Umbrella qualifications and alternative evidence paths.** Give the umbrella one stable allocation and represent alternatives as a witness set with an explicit OR relation. Credit the strongest admissible path once. Track subordinate AND requirements independently only when the source expresses them.
- **Mixed mandatory and optional clauses.** Introduce versioned source-span facets with explicit modal scope and weight conservation. A compound atom with unresolved ownership keeps its existing block. App 140 is the development control for splitting deterministically under a new geometry version.
- **Conditional seniority and years.** Preserve both threshold spans and the condition connecting each to a role tier. Use only a verified vacancy or applicant criterion to select a tier. Hold a compound atom when the intended tier is unknown.
- **Importance and résumé assessability.** Keep separate fields for employer priority, admissible evidence channels, assessability and review status. An eligibility condition can remain decisive outside the résumé score.
- **Missing evidence and missing ability.** Record document visibility, verified evidence availability and applicant-confirmed gaps independently. Empty evidence searches establish a gap in verified coverage. Actual capability gaps require separately attributable negative evidence.

Files in this checkpoint are the V3 policy, its focused tests, the read-only development replay command and this report. No database or generated artifact is committed.
