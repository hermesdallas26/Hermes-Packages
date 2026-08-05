---
type: Reference
title: Project Coordinator Gaps 2026 07 15
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-16T13:00:06Z
node: hermes-dallas
okf_version: "0.1"
---

# PMOrg API Gaps for Project Coordination — 2026-07-15

**Status: ALL GAPS RESOLVED** (2026-07-15)

Three gaps were identified that prevented a Project Coordinator subagent from functioning effectively. All three have been fixed.

## Gap 1: No `priority` column on `pm_projects` — RESOLVED

All 41 projects had `NULL` priority. The `priority` field only existed in parking lot frontmatter.

**Fix applied:**
- Added `priority TEXT DEFAULT NULL` column to `pm_projects` via `ALTER TABLE`
- Added `"priority"` to the `allowed` set in `update_project` endpoint in `pmorg_api.py`
- Set default priorities on active projects:
  - `proj_the_map_001` → P1
  - `proj_yard_planner_v2_001` → P2
  - `proj_weekly_meal_plan_001` → P3
  - `proj_e3_test_001` → P4 (test project)

**API usage:**
```bash
curl -X PUT -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"priority": "P1"}' \
  "https://controller:8443/api/v1/pmorgan/projects/<project_id>"
```

## Gap 2: Assignments were project-level only — RESOLVED

The `pm_assignments` table linked `project_id` ↔ `agent_id` with no `epic_id` or `parking_lot_id` column. The coordinator needs epic-level and parking lot-level assignment.

**Fix applied:**
- Added `epic_id TEXT` column to `pm_assignments`
- Added `parking_lot_id TEXT` column to `pm_assignments`
- Rewrote `create_assignment` endpoint to support three assignment scopes:
  - **Project-level:** `{agent_id, project_id}`
  - **Epic-level:** `{agent_id, project_id, epic_id}`
  - **Parking lot-level:** `{agent_id, parking_lot_id}` (project_id set to `"_parking_lot_"` sentinel)
- Rewrote `list_assignments` endpoint to accept 4 optional query params: `project_id`, `agent_id`, `epic_id`, `parking_lot_id`
- Duplicate prevention checks against the correct target scope

**Parking lot assignments** allow the coordinator to assign an agent to research a parking lot item (e.g., research ticket, task) without forcing it through the full project promotion pipeline first.

## Gap 3: `assigned_agents` on `pm_epics` is free-text — RESOLVED (by design)

The `pm_epics.assigned_agents` column remains a TEXT field with no DB-level validation. The resolution is **by design**: the coordinator queries `the-map.json` (queue_depth + current_epic) for agent availability before making assignments, rather than relying on DB constraints. The API doesn't enforce capacity — the coordinator's logic handles it.

## Schema Migration Commands

```sql
-- On the controller's research.db:
ALTER TABLE pm_projects ADD COLUMN priority TEXT DEFAULT NULL;
ALTER TABLE pm_assignments ADD COLUMN epic_id TEXT;
ALTER TABLE pm_assignments ADD COLUMN parking_lot_id TEXT;
```

All migrations use `ALTER TABLE ADD COLUMN` which is safe for existing data (new columns default to NULL).

## Consolidated Work Index

**Script:** `~/.hermes/aiops/dashboard/consolidated_work_index.py`
**Output:** `~/.hermes/dashboard/data/consolidated-work-index.md`
**Cron:** `0 6 * * *` (daily at 06:00 UTC)

Generates a single markdown file merging all PMOrg projects (sorted by priority), parking lot items, and agent roster into 6 sections:

1. **Active Projects** — in-progress, sorted by priority (P1 first)
2. **Proposed Projects** — awaiting activation
3. **Completed Projects** — finished/closed
4. **Parking Lot — Active** — ideas/proposals, sorted by priority
5. **Parking Lot — Archive** — graduated/merged/completed
6. **Items Needing Attention** — auto-detected: no agent, 0 epics, awaiting intake, in Stage 3

## Project Coordinator Parking Lot Item

**PARK-2026-15-07-0001** — Created 2026-07-15. P2 priority, Category: Project.

5 proposed epics:
- E1: Portfolio Review Engine
- E2: Priority Consultation (Telegram to Chad)
- E3: Work Delegation & Assignment (capacity management, no double-booking)
- E4: Daily Standup Cron
- E5: Agent Availability Tracking

## Service Health Checker Root Cause (Incident)

Dallas showed "Degraded" on dashboard topology because 2 services had stale `last_status` values:

1. **`ops-custodian`** — retired service, `last_status = "retired"` since May 21, never deleted from `service_health` table
2. **`valkey-server.service`** — duplicate bare-name row (without node prefix) from an older health checker. Current `unified_collector.py` uses node-prefixed names (`hermes-dallas/valkey-server.service`)

Root cause: `unified_collector.py` cron entry was wiped on July 1 (crontab wipe incident) and never restored. Without the collector running every 5 minutes, stale rows accumulate. The `data_bridge.py` query uses `last_status != 'up'` which counts retired/stale rows as unhealthy.

**Fix applied:**
1. Deleted retired `ops-custodian` row
2. Deleted orphaned bare-name `valkey-server.service` row
3. Restored `unified_collector` cron entry
4. Full crontab audit against June 30 canonical snapshot — 50 missing entries found, all restored with staggered schedule
5. Regenerated snapshot + synced to controller

## Crontab Wipe Recovery & Staggered Schedule

The July 1 crontab wipe was caused by a failed `sed | crontab -` pipe that installed an empty crontab. Only 6 entries were manually restored over the following days. The full 51-entry canonical snapshot was available at `~/.hermes/projects/hermes-docs-audit/Hermes-Docs/Dallas/system/2026-06-30-crontab.md`.

**Staggered schedule design** (55 entries, collision-free):
- Every 2 min: `:00` (close_wait), `:01` (fw_ssh, fw_tier2, exec_bridge)
- Every 5 min: `:00` (fw_metrics, heartbeat, archivist), `:01` (geo_block, collector), `:02` (the-map, scorer, fixup), `:03` (pipeline_bridge, e2e_probe), `:04` (data_bridge, scheduler, liveness, notify, devorg)
- Every 10 min: `:00` (watchdog, log_monitor), `:05` (fw_ziti, email_notifier)
- Every 15 min: `:00` (fw_session), `:05` (auto-approval)
- Every 30 min: `:00` (notify_runner, cron_health), `:10` (fw_drift, steward), `:20` (remediator, flight_security)
- Daily: 02:00 backup, 03:00/03:15 mem_lint/sync_docs, 04:00 purge, 06:00 problem-detect, 07:00 verifier, 07:30 si_backup, 08:00 ops_arch, 08:10 sec_arch, 08:20 anomaly, 08:30 docs_health, 09:00 auditor
- Weekly: Sun 00:00 fw_audit, 02:00 log_cleanup, 02:30 db_retention, 03:00 steward_maint, 03:30 db_maint, 08:00 weekly_report, 09:00 sec_weekly. Wed 08:00 weekly_report, 23:00 geo_update. Mon 09:00 apt_update.

**Prevention pattern:** Always snapshot `crontab -l` to a dated file before modifying. Never pipe `sed` directly to `crontab -`. Validate line count before installing. See `hermes-agent-operations` skill for the safe swap script.
