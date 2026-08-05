---
type: Reference
title: E4 Phase2B Migration 2026 07 01
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-12T13:04:31Z
node: hermes-dallas
okf_version: "0.1"
---

# E4 Phase 2B Migration — execution_bridge + pmorg_devorg_pipeline to API

Session: 2026-07-01  
Scope: Migrate both PMOrg → DevOrg handoff scripts from local SQLite to Controller API simultaneously.

## Pre-conditions (from Phase 2A)
- Controller API live (`https://161.35.120.171.nip.io:8443`)
- `pmorg_client.py` on Dallas, `~/.hermes/config.yaml` with `pmorg` block + `.env` key
- 34 projects / 218 epics backfilled to controller

## Migration Pattern — Dual Script Swap (Option B)

MUST migrate reader and writer to the same backend atomically, or the handoff breaks:

| Script | Reads PMOrg | Writes PMOrg | Writes DevOrg |
|---|---|---|---|
| `pmorg_devorg_pipeline.py` | project + epic status | `epic.status` backlog → in_progress | `devorg_queue/` + `registry.db` |
| `execution_bridge.py` | `epic.status = planned` | — | `devorg_queue/` |

If only the bridge moves to API but the pipeline stays on SQLite:
- Pipeline writes `in_progress` into local DB
- Bridge reads controller API, never sees the update
- **Deadlock — DevOrg never spawns**

## Step-by-step

### 1. Write API versions

`pmorg_devorg_pipeline_api.py` — replace all SQLite SELECT/UPDATE with `PMOrgClient` calls.

`execution_bridge_api.py` — replace all SQLite SELECT with `PMOrgClient.list_epics()` filtering.

### 2. Dual-run verification

Script: `pmorg/dual_run_verify.py`
- Run both legacy and API versions in the same process
- Compare counts and epic_id sets
- Must be **exactly equal** before swapping cron entries

### 3. Re-sync controller state (CRITICAL — do not skip)

After initial backfill, Dallas continued updating local SQLite (status changes, epic completions). Controller was stale. Dual-run test initially reported:
- Legacy: 0 ready epics
- API: **211 ready epics** ← stale data

Fix: iterate all Dallas non-backlog epics, push current status + start_date + completed_date to controller via `update_epic()`.

Result of resync: 214 epics updated. After resync, match restored (0 vs 0, plus 1 harmless test artifact).

Resync script pattern: `pmorg_resync_statuses.py`

### 4. Swap crons

Replace two lines in `crontab`:
```bash
1-59/2 * * * * python3 ~/.hermes/pmorg/execution_bridge_api.py --once >> ~/.hermes/pmorg/logs/execution_bridge_cron.log 2>&1
4-59/5 * * * * python3 ~/.hermes/pmorg/pmorg_devorg_pipeline_api.py >> ~/.hermes/pmorg/logs/pipeline.log 2>&1
```

Pitfall: `sed` with embedded paths failed due to shell-escaping (`\` in sed expression parsed by bash). Use Python script or heredoc for crontab edits, not inline sed piped to crontab.

## Post-migration state

- Both scripts now read/write PMOrg state via controller API
- DevOrg local writes (queue files, registry.db) remain unchanged
- Epic dependency logic now uses string lexicographic comparison instead of numeric `<`, matching SQLite TEXT semantics

## Post-migration Fixups (2026-07-08)

### `planned` Stage Not Wired Up

The migration table above shows the pipeline promoting `backlog → in_progress` and the bridge scanning for `status='planned'`. But the pipeline script was promoting directly to `in_progress`, **skipping `planned` entirely**. The execution bridge was always a no-op (0 matches). The `planned` stage was designed but never wired into the pipeline script.

**Fix:** Changed `pmorg_devorg_pipeline_api.py` to promote `backlog → planned` (not `in_progress`). Set `auto_spawn=False` by default — the bridge handles `planned → in_progress` + DevOrg spawning. Added `--dry-run` mode for testing.

See `references/devorg-pipeline-stage-transitions.md` for the full two-script architecture.

### `PMOrgAPIError` Import Mismatch

The exception class in `pmorg_client.py` is `PMOrgAPIError`, but both pipeline scripts imported `PMOrgError` (the pre-migration name). Both scripts silently failed on every cron run for **1,960+ runs** (pipeline) and **4,900+ runs** (bridge) because `ImportError` went to log files nobody monitored.

**Fix:** Replace all `PMOrgError` → `PMOrgAPIError` in both scripts. Also added missing `import sqlite3` in `execution_bridge_api.py`.

## New Pitfalls Documented

### Backfill Staleness

**Rule:** Any backfill is a snapshot. If the source node continues writing, the destination drifts. Dual-run verification will fail with wildly inflated counts on the stale side.

**Detection:** Dual-run showing 211 vs 0.  
**Fix:** Resync changed statuses before verification.

### pattern_stage Type Mismatch

**Root cause:** Controller stores `pattern_stage` as TEXT. Values observed: `'1'`, `'2'`, `'requirements'`, `'architecture'`, `'P0'`, `'phase_1'`, `'build'`.

**Mistake #1** — `int(pattern_stage)` → crashes on `'requirements'`.  
**Mistake #2** — fallback `999` → all stages equal, `other_stage < stage` never true, dependency check always passes, every epic looks ready.

**Fix:** Use raw string comparison for dependency checking. This mirrors SQLite TEXT behavior (lexicographic `<` on VARCHAR values). Do NOT cast to int in multi-tenant controller code.

### Simultaneous Swap Required

**Rule:** If a pipeline has N scripts that read/write the same dataset, migrating N-1 of them creates a split-brain. Either migrate all together, or keep all on the original backend until a cutover window.

## Links

- Client library: `scripts/pmorg_client.py`
- API router on controller: `pmorg_api.py`
- Resync script: `pmorg/pmorg_resync_statuses.py`
- Dual-run verifier: `pmorg/dual_run_verify.py`
- Epic: `proj_agent_orchestration_001` (E4 Phase 2B)
