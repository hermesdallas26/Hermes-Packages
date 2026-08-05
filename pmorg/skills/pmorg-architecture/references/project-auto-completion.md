---
type: Reference
title: PMOrg Project Auto-Completion
description: Automated housekeeping for PMOrg project status lifecycle
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference, automation]
timestamp: 2026-07-08T20:45:00Z
---

# PMOrg Project Auto-Completion

*Reference for the pmorg-architecture skill — automated project lifecycle enforcement.*

---

## Problem

PMOrg does NOT auto-flip project status when all epics and tasks are completed. A project can have 12/12 epics and 28/28 tasks all `completed` while the project itself stays `in_progress` indefinitely. This was discovered when Rosie (proj_rosie_001) and GeoIP Firewall (proj_geoip_firewall_001) both had all work done but never flipped to completed.

## Solution

**Script:** `~/.hermes/bin/pmorg-project-housekeeping.py`
**Cron ID:** `041b4db0e03e`
**Schedule:** `18,38,58 * * * *` (every 20 min, offset 1 min after parking lot housekeeping)

### Logic

1. Query all projects with status `active`/`in_progress`/`planning`
2. For each, count total epics and completed epics (LEFT JOIN on `pm_epics`)
3. If all epics complete, count total tasks and completed tasks (JOIN `pm_tasks` → `pm_epics` → `pm_projects`)
4. If all epics AND all tasks are `completed` → `UPDATE pm_projects SET status = 'completed'`
5. If project has no epics at all → skip (stub project)

### pm_tasks Schema Quirk

`pm_tasks` has NO `project_id` column. Must join through `pm_epics`:

```sql
SELECT COUNT(t.task_id),
       SUM(CASE WHEN t.status = 'completed' THEN 1 ELSE 0 END)
FROM pm_tasks t
JOIN pm_epics e ON t.epic_id = e.epic_id
WHERE e.project_id = ?;
```

### Watchdog Pattern

Silent (no stdout) when nothing changes. Only outputs when a project is auto-completed. This prevents notification spam every 20 min.

### Cascade with Parking Lot Housekeeping

The parking lot housekeeping cron (`1e4073d6b174`, schedule `:17/:37/:57`) runs 1 minute BEFORE this cron. But the cascade works on the NEXT tick:

```
:18  PMOrg housekeeping flips project → completed
:37  Parking lot housekeeping detects the change → archives linked PARK items
:03  pipeline_bridge.py + SCP → dashboard reflects the change
```

This means the PMOrg cron should run BEFORE the parking lot cron for same-tick propagation. Current schedule has PMOrg at :18 and parking lot at :17 — the parking lot catches PMOrg changes on its NEXT tick (:37), which is 19 min later. This is acceptable (<25 min total propagation).

If faster propagation is needed, swap the schedules: PMOrg at :17, parking lot at :18.

## Manual Invocation

```bash
python3 ~/.hermes/bin/pmorg-project-housekeeping.py
```

Outputs a summary line per project auto-completed, or nothing if all projects are consistent.

## Pitfall: Status Drift (2026-07-08 Lesson)

**Problem:** Agents complete epic/task work but forget to update PMOrg statuses. The project says "in_progress" while the infrastructure is fully deployed. `proj_agent_orchestration_001` had E3-E6 live for days (PMOrg API deployed, client library on both nodes, heartbeat + health monitor running, 4,372+ audit log entries) but PMOrg still said "in_progress" / "pending" for all those epics.

**Root cause:** No mechanism enforced status updates when work completed. The auto-completion cron can only flip the project when the epic/task statuses are current — it doesn't inspect the actual infrastructure.

**Fix:** Mark epics/tasks as `completed` in PMOrg **immediately** when the work finishes in the same session, not deferred. The auto-completion cron handles the project-level flip, but it depends on the agent updating epic/task statuses first.

**Additional lesson:** Projects with 0 tasks in `pm_tasks` (tracking only via PROJECT_STATUS.md) are harder to audit. Every epic should have at least 1 task in PMOrg for traceability.

## Pitfall: Cron Notification Routing

Automated cron notifications (housekeeping, watchdogs) should deliver to **Ops-Dallas** (`-5484202803`), not Chad's DM. Chad's DM is reserved for interactive work and actionable approvals. The initial housekeeping crons were set to `deliver: origin` (DM) — fixed to `telegram:-5484202803`.
