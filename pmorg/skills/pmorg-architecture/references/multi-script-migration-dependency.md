---
type: Reference
title: Multi Script Migration Dependency
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-12T13:04:31Z
node: hermes-dallas
okf_version: "0.1"
---

# Multi-Script Migration Dependency — PMOrg SQLite → API

Session reference: 2026-07-01, proj_agent_orchestration_001 Phase 2B.

## The Problem

PMOrg cron scripts that share database state cannot be migrated one-at-a-time from direct SQLite to a controller API. If the *writer* script stays on SQLite while the *reader* script moves to the API, the reader sees stale data and the handoff breaks.

## Real-World Example

Scripts on Dallas node before migration:

| Script | Role | SQLite reads | SQLite writes |
|--------|------|-----------|--------------|
| `pmorg_devorg_pipeline.py` | Producer | `pm_epics` (backlog status) | `pm_epics` (backlog → in_progress) |
| `execution_bridge.py` | Consumer | `pm_epics` (planned status) | `devorg_registry.db` (spawn work) |

Risk of partial migration:
- Pipeline writes `in_progress` to local `research.db` on Dallas
- Bridge reads from controller API (does not see the local write)
- Result: Newly activated epics never get DevOrg execution spawned

## Migration Rule

> **All scripts that read OR write the same PMOrg tables must migrate together, OR they must all stay on the same backend until they can be swapped simultaneously.**

## Safe Migration Procedure

1. **Backfill** the controller API with current data (Phase 2A).
2. **Write API versions** of all interacting scripts (`*api.py` suffixed copies).
3. **Dual-run verification**: Run both original and API versions with `--status` (or equivalent dry-run) and compare outputs.
4. **Swap cron entries together** in a single transactional update.
5. **Verify** the first post-swap execution logs show the same behavior.

## Dormancy as Zero-Risk Signal

When both original and API versions report **zero actionable items**, the scripts are effectively dormant. This means:
- The swap cannot break active work (none is in flight).
- The swap is still required for correctness (future work will activate).
- It is NOT a reason to skip migration.

In this session, `execution_bridge.py` had been dormant because no epics ever matched `status='planned'`. The pipeline promoted `backlog → in_progress`, skipping the 'planned' state the bridge expected. This revealed a data-model mismatch: the bridge was designed for a 'planned' gate that the pipeline never created.

## Data-Model Mismatch Pitfall

Before migrating any script, audit what statuses it expects vs. what the data actually contains:

```sql
-- What statuses exist in the real data?
SELECT status, COUNT(*) FROM pm_epics GROUP BY status;
```

If a consumer script expects a status that never appears, it has been a no-op. Decide whether to:
- Fix the producer to write the expected status, OR
- Update the consumer to read the status the producer actually writes.

Do not migrate a broken status handoff from SQLite to API — the bug will persist.
