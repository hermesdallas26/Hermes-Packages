---
type: Reference
title: PMOrg API Surface Reference
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-16T13:00:06Z
node: hermes-dallas
okf_version: "0.1"
---

# PMOrg API Surface — Comprehensive Endpoint Reference

Condensed from T1.1 PMOrg API Audit (PROJ-2026-07-15-0001, 2026-07-15). Updated 2026-07-16 with endpoint corrections from Project Coordinator deployment.

## Connection

- **Base URL:** `https://161.35.120.171:8443` (agent-lab-controller, DigitalOcean)
- **Auth:** `X-API-Key` header (NOT `Authorization: Bearer`), key in `PMORG_API_KEY` env var on controller
- **Transport:** HTTPS (self-signed cert, `verify_ssl: false` for client)
- **httpx client:** Must set `follow_redirects=True` — `/api/v1/agents` 307-redirects to `/api/v1/agents/` (trailing slash)
- **Router prefixes:** `/api/v1/pmorgan` (PMOrg CRUD), `/api/v1/agents` (agent registry)
- **Note:** Controller may be unreachable from Dallas — needs Ziti tunnel or SSH. Direct SQLite queries to `~/.hermes/research_council/research.db` work locally as fallback.

## Projects

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/v1/pmorgan/projects` | List all projects. Returns `{"projects": [...]}` |
| POST | `/api/v1/pmorgan/projects` | Create project. If `project_id` omitted, auto-generates `PROJ-YYYY-MM-DD-XXXX`. Optional: `pattern_type`, `status`, `description`, `created_by`, `priority` |
| GET | `/api/v1/pmorgan/projects/{id}` | Get single project |
| PUT | `/api/v1/pmorgan/projects/{id}` | Update project. Allowed fields: `status`, `project_name`, `description`, `pattern_type`, `target_date`, `actual_end_date`, `start_date`, `priority` |
| DELETE | `/api/v1/pmorgan/projects/{id}` | Delete project (cascading — verify behavior first) |

**Status values:** `proposed`, `planning`, `in_progress`, `completed`, `cancelled`
**Pattern types:** `technical`, `documentation`, `brainstorming`, `research`, `security`
**Constraint:** Cannot set `status='in_progress'` unless project has ≥1 epic (SQLite trigger enforced)
**State machine:** `proposed → planning → in_progress` (cannot skip `planning` — returns 500)
**Pitfall:** `epic_count` column is NOT auto-updated when epics are added. Must manually UPDATE in SQLite.

## Epics

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/v1/pmorgan/projects/{id}/epics` | List epics for a project. Returns `{"epics": [...]}`. **Do NOT use** `/epics?project_id=X` — that returns 404. |
| POST | `/api/v1/pmorgan/projects/{id}/epics` | Create epic under project. Always sets status to `backlog` regardless of body. |
| GET | `/api/v1/pmorgan/epics/{id}` | Get single epic |
| PUT | `/api/v1/pmorgan/epics/{id}` | Update epic status. Use this to set the real status after creation. |
| DELETE | `/api/v1/pmorgan/epics/{id}` | Delete epic |

**Epic status:** `backlog`, `planned`, `in_progress`, `done`, `completed`
**Pitfall:** POST always creates with `status='backlog'` even if you send `"status": "completed"` in the body. Must follow up with PUT to set the desired status.

## Tasks

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/v1/pmorgan/tasks?epic_id=X` | List tasks for an epic. **Currently returns 404** — endpoint not implemented. Clients should treat 404 as "no tasks". |
| POST | `/api/v1/pmorgan/epics/{id}/tasks` | Create task under epic |
| PUT | `/api/v1/pmorgan/tasks/{id}` | Update task (status, agent_tag, notes) |

**Task status:** `pending`, `in_progress`, `completed`
**Note:** As of 2026-07-16, the tasks GET endpoint returns 404 for all epic IDs. The PMOrg API does not have a tasks list endpoint implemented yet.

## Assignments (3 scopes)

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/v1/pmorgan/assignments?agent_id=X` | List assignments (optional: `project_id`, `agent_id`, `epic_id`, `parking_lot_id`) |
| POST | `/api/v1/pmorgan/assignments` | Create assignment. Three scopes: project-level `{agent_id, project_id}`, epic-level `{agent_id, project_id, epic_id}`, parking-lot-level `{agent_id, parking_lot_id}` (project_id set to `"_parking_lot_"` sentinel) |

**No DELETE endpoint.** To remove an assignment, SSH to controller and delete the row directly.

## Agents

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/v1/agents/` | List all agents with status and last_heartbeat. Returns 307 from `/api/v1/agents` (no trailing slash) — ensure `follow_redirects=True`. |
| POST | `/api/v1/agents` | Register a new agent |
| POST | `/api/v1/agents/{id}/heartbeat` | Update agent heartbeat (status: online/offline) |

**Note:** `/api/v1/agents/` is under `/api/v1/agents`, NOT `/api/v1/pmorgan/agents`.
**Heartbeat stale threshold:** 600 seconds (10 minutes)
