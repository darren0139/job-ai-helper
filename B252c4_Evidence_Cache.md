# Evidence Intelligence retention and maintenance

Evidence Intelligence stores deterministic results in its own tables in the workspace's existing local cache SQLite file. Its layers use exact identities and have no time-based expiry. Requirement screening requires `JOB_AI_HELPER_REQUIREMENT_SCREENING_CACHE=1`. Optimizer candidate keyword evidence requires `JOB_AI_HELPER_CANDIDATE_KEYWORD_CACHE=1`.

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
