---
type: Reference
title: Project Coordinator Prerequisites — Schema Evolution & Assignment API
description: PMOrg schema changes (priority, epic_id, parking_lot_id) and unified assignment API for the Project Coordinator subagent
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference, pmorg, schema, coordinator]
timestamp: 2026-07-15T18:00:00Z
---

# Project Coordinator Prerequisites

Schema and API changes made on 2026-07-15 to support the Project Coordinator subagent (PARK-2026-15-07-0001).

## Schema Migration

Three columns added to `research.db` on the controller:

### 1. `pm_projects.priority` (TEXT, nullable)
- P1/P2/P3/P4 ranking for all projects
- Added to `update_project` API allowed fields in `pmorg_api.py`
- Set via: `PUT /api/v1/pmorgan/projects/{project_id}` with body `{"priority": "P2"}`
- All 41 existing projects had NULL priority; 4 active projects were assigned P1-P4

### 2. `pm_assignments.epic_id` (TEXT, nullable)
- Enables epic-level agent assignments (not just project-level)
- The `create_assignment` API accepts `epic_id` alongside `project_id`
- Use case: assign E2 of a project to hermes-si, E3 to hermes-dallas

### 3. `pm_assignments.parking_lot_id` (TEXT, nullable)
- Enables parking lot item assignments (research tasks, etc.) without promoting to a project first
- When only `parking_lot_id` is provided (no `project_id`), a sentinel `_parking_lot_` value is stored in the NOT NULL `project_id` column
- Parking lot items live as markdown files, not DB rows — the API trusts the caller for `parking_lot_id` validity

## Unified Assignment API

`POST /api/v1/pmorgan/assignments` rewritten to support three assignment types:

### Project-level assignment
```json
{"agent_id": "hermes-si", "project_id": "proj_yard_planner_v2_001"}
```

### Epic-level assignment (within a project)
```json
{"agent_id": "hermes-si", "project_id": "proj_yard_planner_v2_001", "epic_id": "epic_ypl_02"}
```

### Parking lot-level assignment (no project required)
```json
{"agent_id": "hermes-dallas", "parking_lot_id": "PARK-2026-19-06-0005"}
```

### Query assignments
`GET /api/v1/pmorgan/assignments` accepts four optional query params:
- `?agent_id=hermes-si` — check what's assigned to an agent (capacity check)
- `?project_id=proj_...` — check who's working on a project
- `?epic_id=epic_...` — check who's assigned to a specific epic
- `?parking_lot_id=PARK-...` — check who's assigned to a parking lot item

### Duplicate prevention
The API checks for duplicate active assignments based on the target type:
- Project+epic: same `project_id` + `agent_id` + `epic_id` + `parking_lot_id` (all must match)
- Parking lot: same `parking_lot_id` + `agent_id`
- Epic only: same `epic_id` + `agent_id`

## Consolidated Work Index

**Script:** `~/.hermes/aiops/dashboard/consolidated_work_index.py`
**Output:** `~/.hermes/dashboard/data/consolidated-work-index.md`
**Cron:** `0 6 * * *` (daily at 06:00 UTC / 01:00 CDT)

Generates a single markdown file merging all work items from 3 sources:
1. PMOrg API (`GET /api/v1/pmorgan/projects`) — all 41 projects
2. `pipeline.json` — parking lot items (active + archive)
3. `the-map.json` — agent roster and availability

### 6 Sections:
1. **Active Projects** — sorted by priority (P1→P4), with status, epics, completion %, assigned agent
2. **Proposed Projects** — awaiting activation
3. **Completed Projects** — finished/closed
4. **Parking Lot — Active** — ideas/proposals under evaluation, sorted by priority
5. **Parking Lot — Archive** — graduated/merged/completed items
6. **Items Needing Attention** — auto-detected issues: no agent on active project, 0 epics on active project, parking lot items awaiting intake, items in Stage 3 execution

The Project Coordinator reads this file for daily portfolio review instead of querying multiple sources.

## Capacity Management

The coordinator should query `GET /api/v1/pmorgan/assignments?agent_id=<id>` to check agent capacity before making new assignments. The `the-map.json` data also provides `queue_depth` and `current_epic` for each agent.

### Capacity rules (from PARK-2026-15-07-0001):
- No agent should be assigned to execute two projects simultaneously
- If an agent is busy with a high-priority project, secondary work goes to a different agent
- When one project nears completion, the next can be queued for the same agent
- New parking lot items are triaged and either promoted to projects or parked for future review
