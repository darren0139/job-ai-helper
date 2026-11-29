# Parallel development handover

29 November 2026, Singapore. Local development on `test/bonus-lifecycle-integration`.

## V3 classification

The separately reviewable V3 checkpoint is `2315a03`. See [B2.21 V3 development](b221_qualification_v3_development.md) for case metrics, source-span provenance, tests, and six architecture proposals. The local development JSON contains the exact JD and document hashes and the decisions changed by V3. V2 and its independent evaluator remain pinned at `112d90995cdb1f5846979e2d7c75b3d153a9ab4e`. None of the archived cases in the V3 development replay overlap the independent B2.24a source hash set.

## Pinned canary preparation

The common campaign SHA-256 is `5e3d6662172170eb522b06c7e522c593b7f698de2ff7ba011401f0f8fb75e173`. Both arms contain pinned code from `112d909`, plus separate working directories for the main archive (Apps 158 and 156) and the different applicant archive (App 12). The verifier reproduced all three stored generation IDs, Base and final DOCX hashes, exact JD hashes, and scope hashes in both arms. Separate owner roots preserve the existing app IDs and keep the archived and main applicant document paths separate. The staging tool makes new SQLite copies and opens all input stores read-only.

The preparation is incomplete for paid execution. The successful slate still needs three confirmed controls and an owner-aware allowlist for the live runner. App 149 becomes assessable under V3, while the V2 stage remains blocked. App 140 needs separate source-backed facets for the Linux/Python requirement and optional scripting clause. App 152 is now a legitimate no-primary control and needs a replacement for this campaign. App 134 remains a plausible V2 reserve with 70% on the Base and no byte-authorized historical fit. Apps 154 and 155 remain development controls, including App 155's factual-review block.

Use the [prior exact authorization proposal](b221_native_canary_readiness.md) after the successful control list is established under the campaign policy. The estimates still use historical Projects and Skills charges at approximately US$0.13–$0.24 for three prereqs before retries and US$0.54–$0.95 for 12 canary arms before retries. With one shared control retry and two canary retries the proposed caps remain US$0.35 and US$1.15 respectively. No paid stage was requested or run in this checkpoint. Provider intake, embeddings and additional verification calls remain outside those estimates.

Replay staging with:

```powershell
$env:LITELLM_LOCAL_MODEL_COST_MAP = 'True'
.venv/Scripts/python.exe -B -m tools.b221_prepare_campaign --readiness benchmark_results/b221_native_canary_readiness_20261129.json --isolation benchmark_results/b221_campaign_isolation_recheck --output benchmark_results/b221_campaign_preparation_recheck.json
```

## B2.22 recognition candidates

Checkpoint `e305588` provides three offline policies. Each uses explicit project ownership and applicant action. The full-stack composite requires distinct owned frontend work, backend work, and a bridge with the same feature. An exact résumé comparison uses only records physically present in that DOCX. A verified Evidence Library impact or cross-source composition can support the project-evidence view.

| Workstream | Separate candidate version |
| --- | --- |
| B2.22d-4b project full-stack | `v312b222d4b-owned-fullstack-v2-development` |
| B2.22d-4c API development | `v312b222d4c-owned-api-development-v1-development` |
| B2.22d-4d deployment | `v312b222d4d-runtime-deployment-v1-development` |

The exact App 158 Job AI Helper saved ranking cites the regression/audit and GitHub Actions CI bullet, “OpenAI API,” and “database design” as direct full-stack evidence. The independent candidate finds no direct proof for that project in its exact Base and final DOCXs. Tests preserve an explicit full-stack bullet, a verified team impact, a linked frontend/backend implementation and transferable single-side work. They reject cross-project and mismatched-feature joins, hypothetical and vendor-owned work, CI, and keyword adjacency. API tests separate implementing endpoints from using a vendor API. Deployment requires an owned application or service and a running destination, and rejects build pipelines, documentation, package release and configuration. API and deployment still need a broader exact-document corpus before any production adoption. No active native scorer, ranker or bullet scorer was changed.

Reproduce App 158 with `.venv/Scripts/python.exe -B -m tools.b222_owned_recognition_replay --readiness benchmark_results/b221_native_canary_readiness_20261129.json --output benchmark_results/b222_owned_recognition_exact_recheck.json`.

## B2.24c verified evidence potential

Policy `b224c-verified-evidence-potential-v1-development` validates a sealed current Base document, exact DOCX and JD digests, a pinned qualification scope, resolved project ownership, and an explicitly verified Evidence Library export. It finds the strongest governed witness per qualification across the frozen packet. It reports native visible, visible unrecognized, verified omitted, declared or verified actual gap, no verified evidence, and unresolved classification separately. An exact applicant-and-JD-bound negative fact is required for a confirmed applicant gap. Conflicting proof or unresolved classification withholds the aggregate.

The current Evidence Library schema and Phase 9F frozen content snapshots preserve provenance and content fingerprints. They have no per-record verified attestation. General historical Library rows therefore require a review-backed export before the foundation can count them as verified. The App 158 Base-only probe reproduced 85% in both native and packet columns with an explicitly empty verified-library subset. Synthetic exact-DOCX controls exercise omitted evidence from a project absent from the Base, visible but missed evidence, verified gap declarations and ambiguous scope. The foundation covers verified project wording plus the sealed native document's existing non-project evidence. Expanded credential and employment attestations remain design work. The result describes qualification potential under the provided packet and governed matching before fitting, and contains no one-page résumé promise.

## Validation and file map

The V3-focused four modules passed 37 tests. The recognition and potential run passed 19 tests across `tests.test_b222_owned_recognition`, `tests.test_v312b222d4b_fullstack_project_candidate`, `tests.test_v312a14_scoped_fullstack_candidate`, and `tests.test_b224_evidence_potential` via `.venv/Scripts/python.exe -B -m unittest -q`. The two potential tests passed again after extending the omitted-project control. The repository's current installed Windows environment is Python 3.14.4. No full suite was run.

- `analysis_stability/qualification_first_v3.py` and `tests/test_b221_qualification_v3.py` hold the V3 classifier and controls. `tools/b221_v3_development.py` and `docs/b221_qualification_v3_development.md` contain the exact-case replay and V3 handover.
- `tailoring/owned_application_recognition_development.py` and `tailoring/verified_project_evidence_v1.py` provide the offline recognition and exact evidence-source adapter. `tests/test_b222_owned_recognition.py` and `tools/b222_owned_recognition_replay.py` contain synthetic/actual readback validation.
- `tailoring/qualification_evidence_potential.py` and `tests/test_b224_evidence_potential.py` contain the read-only packet coverage and authority tests.
- `tools/b221_prepare_campaign.py` and this report describe the pinned isolation and preparation.
- Generated read-only reports are under `benchmark_results`. They include `b221_v3_development_20261129.json`, `b221_campaign_preparation_20261129.json`, `b222_owned_recognition_exact_20261129.json`, and `b224c_app158_base_only_20261129.json`.

The exact native scorer boundary for the frozen V2 environment and all same-document development comparisons is `stable-evidence-v1.16-phase6d20-v312b215-jd-eligibility-v312a17-fullstack-single-row-v312b219a-software-testing-v1-v312b219b-technology-database-v1-v312b222d1-general-software-testing-v1-v312b219c-application-development-v1`. The campaign uses legacy scoring in one arm and `b221-qualification-first-v2` as the explicit scope in the other. The new candidate modules have no production caller.
