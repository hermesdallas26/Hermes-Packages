---
type: Reference
title: PMOrg Project Auto-Close Gap
description: Projects with all epics/tasks completed but status never flipped to completed. Detection query and proposed fix.
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-08T20:57:00Z
---

# PMOrg Project Auto-Close Gap

**Discovered 2026-07-08.** PMOrg has no mechanism to auto-flip project status to `completed` when all epics and all tasks are finished. The project status must be manually updated, and it frequently isn't.

## Precedent

| Project | Epics | Tasks | Project Status | Should Be |
|---|---|---|---|---|
| `proj_rosie_001` (Rosie) | 12/12 completed | 28/28 completed | `in_progress` | `completed` |
| `proj_geoip_firewall_001` (GeoIP Firewall) | 6/6 completed | 21/21 completed | `in_progress` | `completed` |

## Downstream Effect

The parking lot housekeeping cron (`~/.hermes/bin/parking-lot-housekeeping.py`, job `1e4073d6b174`) checks PMOrg project status to auto-archive PARK items. If the project status never flips to `completed`, the corresponding PARK item stays in Active Items forever — dashboard clutter.

This is a two-layer problem:
1. PMOrg project status doesn't auto-close (root cause)
2. Parking lot items don't auto-archive (downstream symptom)

## Detection Query

```sql
SELECT p.project_id, p.project_name, p.status,
  COUNT(e.epic_id) as total_epics,
  SUM(CASE WHEN e.status = 'completed' THEN 1 ELSE 0 END) as completed_epics
FROM pm_projects p
LEFT JOIN pm_epics e ON p.project_id = e.epic_id
WHERE p.status IN ('active', 'in_progress', 'planning')
GROUP BY p.project_id
HAVING total_epics > 0 AND total_epics = completed_epics;
```

## Task-Level Check

`pm_tasks` does NOT have a `project_id` column — tasks are linked to epics via `epic_id` only. To count tasks per project, join through `pm_epics`:

```sql
SELECT p.project_id, p.project_name,
  COUNT(t.task_id) as total_tasks,
  SUM(CASE WHEN t.status = 'completed' THEN 1 ELSE 0 END) as completed_tasks
FROM pm_projects p
LEFT JOIN pm_epics e ON p.project_id = e.project_id
LEFT JOIN pm_tasks t ON t.epic_id = e.epic_id
WHERE p.status IN ('active', 'in_progress', 'planning')
GROUP BY p.project_id;
```

## Proposed Fix

A `pmorg-project-housekeeping` cron (same 20-min cadence as parking lot housekeeping) should:

1. Query all projects with status `active`/`in_progress`/`planning`
2. For each, count total epics and completed epics, total tasks and completed tasks
3. If all epics AND all tasks are `completed` → flip project status to `completed`
4. Log the action

This chains naturally — the parking lot housekeeping cron will then pick up the status change on its next `:17/:37/:57` tick and auto-archive the corresponding PARK item.

## Relationship to Parking Lot Housekeeping

The parking lot housekeeping script (`~/.hermes/bin/parking-lot-housekeeping.py`) already queries PMOrg project status to decide whether to archive PARK items. It checks for `completed`/`cancelled`/`archived` statuses. Once the PMOrg project auto-close cron flips the status, the parking lot cron handles the downstream archival automatically.

**No notification needed** for the auto-close itself — the parking lot housekeeping cron will send the archival notification when it picks up the change.
