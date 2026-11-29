# B2.24a frozen V2 and V3 evaluation

**Release decision: develop a further candidate and evaluate it on a fresh holdout.** Both frozen classifiers failed the original absolute release gates. V3 is the better development starting point. Its 11 gains were all Supporting rows from JD 6048, with zero improved mandatory outcomes and zero measured row regressions.

## Integrity and reproducibility

The reviewed packet contained 146 requirement labels and 38 complete-JD decisions. The 37 Yes judgments and the single No judgment for JD 2012 were retained. Every requirement ID, order, original wording and parent matched the frozen manifest and pinned canonical intake. All reviewer fields identify `user_confirmed_in_chat_AI_assisted`. These are AI-assisted, user-confirmed reference labels. The review was conducted without V2/V3 predictions, and its method was not a blinded human-only evaluation.

The packet contains 39 Required labels. A separate wording audit counted 33 explicitly mandatory and assessable atoms using conservative exclusions for conflicting headings, vague wording, or unsplit compound scope. The exclusions affect only the 30-item sufficiency check and strict-mandatory breakdown. All 146 rows remain in the evaluator.

No exact JD hashes overlapped the 60 known development hashes. A five-token shingle check found no near-duplicates among the 39 recoverable development texts at either 0.65 Jaccard or 0.80 shorter-text containment. The remaining 21 development texts were unavailable or failed exact current readback, so that near-duplicate check is incomplete.

| Artifact | SHA-256 |
| --- | --- |
| Original frozen packet | `81c45afd6a2c4e95dbe63da3e578840620f14b2dcabafa62e864c059eb232ea1` |
| Final reviewed ZIP | `e4a6c38af8495e49375ffd51c102802cdcaef850bd957a844ba028c1d123bda2` |
| Exact JD sources | `73284d0887e0be87bc39a10fc8379c8c609b3d3062071c6bd224bae35f22d178` |
| Reviewed requirements CSV | `35fcb4beeec181061c4e7d6f1330378da946664e526c59576fde679d7ec1de5d` |
| Reviewed JD CSV | `763be4dc3dd557df1664168134ab93a0c4a4e658decbfd22c21e2775eaa76562` |
| Evaluation-only adapter used | `db42e3270b946509894b98cfc81472abc36f7cbfbc6a794aa7eed3527c1d1544` |
| Frozen V2 initial result | `c1b88dc54ce6aed5de3df7d477e4b486a1d8f9c5d01ffe988223ecc1ee868d53` |
| Frozen V3 initial result | `51255119af79892ee0ebafa81aeca14fc953c3d8adf7b716fb2b4a1ad02ed63c` |

V2 ran from `112d90995cdb1f5846979e2d7c75b3d153a9ab4e`. V3 ran from `2315a033d99e002e5fda23601feb2f3127c752c6` with policy `b221-qualification-first-v3-development-v1`. Both used the same original native scorer, `stable-evidence-v1.16-phase6d20-v312b215-jd-eligibility-v312a17-fullstack-single-row-v312b219a-software-testing-v1-v312b219b-technology-database-v1-v312b222d1-general-software-testing-v1-v312b219c-application-development-v1`. Classifier, shared scope, scorer, and evaluator source hashes are in `integrity.json`.

The pinned V2 CLI, V2 adapter equivalence run, and V3 adapter each exited 0 under Python 3.14.4 with Python socket access denied. Python 3.13 is the repository support target and was unavailable locally. The adapter yielded byte-identical V2 output with the CLI and checked original geometry fingerprints at every scope. Both initial results were written before inspecting individual disagreements. The candidate evaluation never consumed any paid or external provider stage.

## Results and release gates

Abstention includes the nine correctly ambiguous rows. The full-JD count asks whether there is any applied primary atom across the complete JD. It is separate from whether the qualification headline can be displayed.

| Measurement | V2 | V3 |
| --- | ---: | ---: |
| Agreement, gate >=90% | 79/146, 54.11% | 90/146, 61.64% |
| Abstentions, gate <=10% | 61/146, 41.78% | 50/146, 34.25% |
| Correct ambiguity | 9/12 | 9/12 |
| Unnecessary abstentions, excluding unresolved Mandatory | 44 | 33 |
| Required recognized | 28/39 | 28/39 |
| Strict mandatory subset recognized | 27/33 | 27/33 |
| Unresolved mandatory, gate zero | 8 | 8 |
| Unsafe mandatory demotions, gate zero | 3 | 3 |
| Unjustified Required designations, gate zero | 5 | 5 |
| Optional-to-primary leakage, gate zero | 0 | 0 |
| Invalid parent allocations, gate zero | 0 | 0 |
| No-primary leakage, gate zero | JD 2012 | JD 2012 |
| Full-JD agreement | 34/38 | 34/38 |
| Overall gate | Failed | Failed |

Both models predict primary evidence in JD 2012 and fail to establish a primary atom in three reviewed Yes cases, 1265, 2074 and 6016. The one No case gives limited negative-control breadth.

### Confusion matrices

Rows are reviewed lanes and columns are predicted lanes. Cells show V2/V3. Deal-breaker predictions count under Required, as in the evaluator.

| Review \ Prediction | Required | Core | Preferred | Supporting | Eligibility | Non-assessable | Ambiguous |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Required | 28/28 | 3/3 | 0/0 | 0/0 | 0/0 | 0/0 | 8/8 |
| Core | 2/2 | 7/7 | 0/0 | 0/0 | 0/0 | 0/0 | 6/6 |
| Preferred | 0/0 | 0/0 | 13/13 | 1/1 | 0/0 | 0/0 | 3/3 |
| Supporting | 0/0 | 0/0 | 0/0 | 20/31 | 0/0 | 0/0 | 25/14 |
| Eligibility | 0/0 | 0/0 | 0/0 | 0/0 | 2/2 | 0/0 | 1/1 |
| Non-assessable | 2/2 | 0/0 | 3/3 | 1/1 | 0/0 | 0/0 | 9/9 |
| Ambiguous | 1/1 | 2/2 | 0/0 | 0/0 | 0/0 | 0/0 | 9/9 |

Per-lane agreement uses the matrix diagonal over reviewed totals of 39 Required, 15 Core, 17 Preferred, 45 Supporting, 3 Eligibility, 15 Non-assessable and 12 Ambiguous. The machine comparison preserves all exact disagreement IDs, source parents, rule outcomes and the 11 improvements.

## Follow-up for the architecture

Build separate development and validation data for heading hierarchy and inherited modality, umbrella/alternative witnesses, mixed mandatory/optional facets with parent conservation, and conditional experience thresholds. Track required proficiency separately from employer priority and both separately from résumé assessability. Treat professional qualities, prior demonstrated experience, applicant availability and verified eligibility as distinct evidentiary questions. A missing witness establishes a coverage gap. A factual capability gap needs independent evidence. Keep these results fixed and use a fresh independent holdout for any tuned successor. The existing V2 campaign stays reproducible and gated.

## Commands and artifacts

```powershell
$env:LITELLM_LOCAL_MODEL_COST_MAP = 'True'
.venv/Scripts/python.exe -B -m tools.b224a_frozen_evaluation compare --reviewed "$env:USERPROFILE/Downloads/B224a_reviewed_184_FINAL.zip" --output benchmark_results/b224a_final_recheck
.venv/Scripts/python.exe -B -m tools.b224a_evaluation_summary --output benchmark_results/b224a_final_recheck
```

The preserved directory is `benchmark_results/b224a_final_20261129`. It holds `v2-initial.json`, `v3-initial.json`, `comparison.json`, `integrity.json`, both complete scope traces, exit-code logs, and the fresh reviewed extraction. The native V2 CLI writes its output into a disposable duplicate of the extraction, outside the frozen input. This checkpoint adds the packet audit and frozen evaluator adapter in `tools/b224a_frozen_evaluation.py`, the supplementary exact comparison in `tools/b224a_evaluation_summary.py`, and this report.
