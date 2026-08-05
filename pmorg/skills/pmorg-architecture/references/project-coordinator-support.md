---
type: Reference
title: PMOrg Project Coordinator Support — Schema, API, and Consolidated Work Index
description: Schema migrations, assignment API enhancements, and consolidated work index for the Project Coordinator subagent
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference, pmorg, coordinator, schema, api]
timestamp: 2026-07-15T18:30:00Z
---

# PMOrg Project Coordinator Support

## Context

The Project Coordinator subagent (PARK-2026-15-07-0001) needs priority-based project ranking, epic-level agent assignment, parking lot item assignment, and a single consolidated work index to function effectively. Three schema gaps were identified and fixed on 2026-07-15.

## Schema Migrations

Three columns added to the controller's `research.db`:

| Table | Column | Type | Default | Purpose |
|---|---|---|---|---|
| `pm_projects` | `priority` | TEXT | NULL | P1-P4 ranking — coordinator sorts/ranks projects |
| `pm_assignments` | `epic_id` | TEXT | NULL | Epic-level agent assignments (not just project-level) |
| `pm_assignments` | `parking_lot_id` | TEXT | NULL | Parking lot item assignments (research tasks without project promotion) |

**Migration script (run on controller DB via SSH):**
```python
import sqlite3
db = sqlite3.connect("/home/hermes-dallas/.hermes/research_council/research.db")
db.execute("ALTER TABLE pm_projects ADD COLUMN priority TEXT DEFAULT NULL")
db.execute("ALTER TABLE pm_assignments ADD COLUMN epic_id TEXT")
db.execute("ALTER TABLE pm_assignments ADD COLUMN parking_lot_id TEXT")
db.commit()
```

**Constraint note:** `project_id` remains `NOT NULL` in `pm_assignments` (SQLite cannot drop NOT NULL via ALTER). When assigning only a parking lot item, use sentinel `"_parking_lot_"` as the `project_id` value. The API handles this transparently.

## Assignment API — Three Assignment Types

`POST /api/v1/pmorgan/assignments` was rewritten to support three scopes:

1. **Project-level:** `{agent_id, project_id}` — agent assigned to entire project (original behavior)
2. **Epic-level:** `{agent_id, project_id, epic_id}` — agent assigned to specific epic within a project
3. **Parking lot-level:** `{agent_id, parking_lot_id}` — agent assigned to a parking lot item without promoting to a project

**Required:** `agent_id` + at least one of (`project_id`, `epic_id`, `parking_lot_id`).

**Duplicate prevention:** Checks for existing active assignment matching the same agent + target scope (project+epic, or parking_lot_id, or epic_id alone).

**`GET /api/v1/pmorgan/assignments`** accepts four optional query params: `project_id`, `agent_id`, `epic_id`, `parking_lot_id`. Use to check capacity before delegating:
```bash
curl -sk -H "X-API-Key: $PMORG_KEY" \
  "https://161-35-120-171.nip.io:8443/api/v1/pmorgan/assignments?agent_id=hermes-si"
```

## Project Priority API

`PUT /api/v1/pmorgan/projects/{project_id}` — `priority` added to allowed update fields:
```bash
curl -X PUT -H "X-API-Key: $PMORG_KEY" -H "Content-Type: application/json" \
  -d '{"priority": "P1"}' \
  "https://161-35-120-171.nip.io:8443/api/v1/pmorgan/projects/proj_the_map_001"
```

Priority values: P1 (highest) through P4 (lowest). All 41 legacy projects had NULL priority initially; 4 active projects were set to P1-P4 as defaults.

## Consolidated Work Index

**Script:** `~/.hermes/aiops/dashboard/consolidated_work_index.py`
**Output:** `~/.hermes/dashboard/data/consolidated-work-index.md`
**Cron:** `0 6 * * *` (regenerates daily at 06:00 UTC / 01:00 CDT)

Pulls from three authoritative sources:
1. PMOrg API → all projects with epics/tasks
2. `pipeline.json` → parking lot items (active + archive)
3. `the-map.json` → agent roster and availability

**Sections produced:**
1. Summary (counts by category)
2. Agent Roster (status, queue depth, current epic, heartbeat)
3. Active Projects (sorted by priority P1→P4)
4. Proposed Projects (awaiting activation)
5. Completed Projects
6. Parking Lot — Active Items (sorted by priority)
7. Parking Lot — Archive (graduated/merged/completed)
8. Items Needing Attention (auto-detected: no agent, 0 epics, stale, awaiting intake)

The "Items Needing Attention" section auto-flags:
- Active projects with no agent assigned
- Active projects with 0 epics
- Parking lot items awaiting intake/fast-track promotion
- Parking lot items in Stage 3 execution

## Verification Tests (all passed 2026-07-15)

1. ✅ PUT project priority → verified read-back shows P1
2. ✅ POST epic-level assignment → `{agent_id, project_id, epic_id}` returns assignment_id
3. ✅ POST parking lot assignment → `{agent_id, parking_lot_id}` returns assignment_id
4. ✅ GET assignments by agent_id → returns all assignments for that agent
5. ✅ GET assignments by parking_lot_id → returns matching assignment
6. ✅ Duplicate prevention → 409 on second POST with same agent+target
