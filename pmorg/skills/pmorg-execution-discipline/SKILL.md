---
name: pmorg-execution-discipline
type: Skill
title: PMOrg Execution Discipline
description: Process rules for executing PMOrg projects — delegation, status updates, and notification cadence.
tags: [pmorg, process, project-management, execution]
---

# PMOrg Execution Discipline

## Problem This Solves

PMOrg project statuses drift from reality. Work gets completed but epic/task statuses in PMOrg stay "in_progress" or "pending" indefinitely. This causes:
- Dashboard showing stale states
- Parking lot items not archiving when their linked PMOrg projects complete
- Chad not knowing where things actually stand
- The housekeeping crons becoming the primary mechanism instead of a safety net

## Execution Boundaries

### Blanket Approval & ARB
In certain high-velocity contexts (e.g., user traveling/unreachable), the user may grant 'blanket approval' for all tasks within a specific project.
1. **Scope:** Only apply blanket approval to the specific project/ID mentioned.
2. **The ARB Gate:** When blanket approval is active, any technical decision that is 'uncertain', 'cross-cutting', or 'risk-heavy' must be documented and referred to the **Architectural Review Board (ARB)** section of the project charter rather than stalling for user input.
3. **Drafting for ARB:** Format ARB items as: `[ARB-ID] Decision Point | Options Considered | Recommended Path | Security/Cost Impact`.

## Project Naming & ID
Enforce current ID pattern: `PROJ-YYYY-MM-DD-NNNN`. Example: `PROJ-2026-07-24-0001`. Use this ID in all filenames, commit messages, and subagent goals.

## Core Rules


### Rule 1: Update PMOrg Immediately After Work Completes

When an epic or task is done — before starting any other work — update its status in PMOrg:

```sql
UPDATE pm_epics SET status = 'completed', completed_date = '<date>'
WHERE epic_id = '<epic_id>';

-- Also update tasks if they exist
UPDATE pm_tasks SET status = 'completed', end_time = CURRENT_TIMESTAMP
WHERE epic_id = '<epic_id>';
```

**Never defer this.** "I'll update PMOrg later" means it won't happen. The update happens in the same turn the work is verified complete.

### Rule 2: Delegate Epic Execution to Subagents

Each epic should be delegated to a subagent when the work is non-trivial (3+ tool calls). The delegation creates a natural checkpoint:

```
Delegate epic to subagent
    → Subagent completes and returns summary
    → Parent agent verifies the work (ls, curl, grep, etc.)
    → Parent agent updates PMOrg epic status to 'completed'
    → Parent agent sends notification to Chad
    → Parent agent moves to next epic
```

**Do NOT delegate:**
- Trivial work (single tool call, config edit)
- Work requiring deep session context that a subagent wouldn't have
- Interactive work requiring Chad's input

### Rule 3: Create Tasks in pm_tasks, Not Just Epics

Every epic should have at least 1 task in `pm_tasks`. The PMOrg housekeeping cron (`pmorg-project-housekeeping.py`) checks both epics AND tasks to detect project completion. If an epic has no tasks, the cron still works (it checks "all epics completed"), but tasks provide:
- Granular progress tracking
- Better audit trail
- More accurate completion detection

### Rule 4: Notify Chad on Epic Completion

When an epic flips to `completed`, send a brief notification to Chad's DM or the Ops-Dallas channel. This is a **notify** — informational only, not an approval request.

Format:
```
✅ Epic Complete: {epic_id} — {epic_name}
Project: {project_id}
Next: {next_epic_id or "Project complete — checking if housekeeping cron will auto-complete"}
```

Send to:
- **DM** for project-specific milestones (Chad wants to see progress)
- **Ops-Dallas** for automated/housekeeping notifications and all cron job outputs

### Rule 5: The Housekeeping Crons Are Safety Nets, Not Primary Mechanisms

Two housekeeping crons run automatically:
- `pmorg-project-housekeeping.py` (`:18, :38, :58`) — auto-flips projects to `completed` when all epics+tasks are done
- `parking-lot-housekeeping.py` (`:17, :37, :57`) — auto-archives PARK items when linked PMOrg projects complete

These exist to catch cases where Rule 1 was missed. They should be **redundant** — if they're doing work, it means a status update was skipped earlier.

## Execution Pattern for a New PMOrg Project

1. **Project initiation** — Create project, epics, and at least 1 task per epic in PMOrg
2. **Per epic:**
   a. Delegate to subagent (if non-trivial) or execute inline (if trivial)
   b. Verify the work produced the expected output (check files, services, endpoints)
   c. Update PMOrg: `pm_epics.status = 'completed'`, `pm_tasks.status = 'completed'`
   d. Notify Chad: epic complete, what's next
3. **Final epic (retro):** Write retrospective, update project status to `completed`
4. **Verify cascade:** Run `pmorg-project-housekeeping.py` then `parking-lot-housekeeping.py` to confirm the parking lot archives correctly

## Anti-Patterns

| Anti-Pattern | Why It Fails | Correct Approach |
|---|---|---|
| Completing 5 epics then updating PMOrg at the end | Status drift — PMOrg says "pending" while work is live | Update PMOrg after EACH epic, not at the end |
| Tracking work only in PROJECT_STATUS.md | Housekeeping cron can't detect completion from markdown | Use PMOrg `pm_epics` and `pm_tasks` tables as source of truth |
| Not creating tasks in pm_tasks | Cron checks both epics AND tasks; missing tasks weaken detection | Create at least 1 task per epic |
| Treating housekeeping cron as primary mechanism | Means you're consistently skipping status updates | Update PMOrg inline; cron is backstop only |
| Notifying on every minor step | Notification fatigue | Notify only on epic completion, not task completion |
| Not delegating because "it's faster to do myself" | Skips the natural checkpoint boundary | Delegate non-trivial epics; the checkpoint creates the update trigger |

## The Map Data Contract (E0 Endpoints — Active as of 2026-07-14)

The Map dashboard (`/the-map` on the controller) visualizes all PMOrg work in real time.
For The Map to show accurate worker positions and epic statuses, all agents must use
the E0 API endpoints to log their activity. These endpoints are **in addition to** the
raw SQL updates described in Rule 1 above — they provide the structured data The Map needs.

### Agent Registration + Heartbeat

Every persistent agent (Dallas, SI) must be registered once and send heartbeats:

```bash
# Register (one-time)
curl -sk -X POST -H "X-API-Key: $PMORG_KEY" -H "X-Agent-Id: hermes-dallas" \
  -H "Content-Type: application/json" \
  -d '{"agent_id":"hermes-dallas","agent_name":"Hermes Dallas","agent_type":"persistent","node":"hermes-dallas","capabilities":["devops","web","terminal"],"color":"#0066cc"}' \
  https://161-35-120-171.nip.io:8443/api/v1/pmorgan/agents/register

# Heartbeat (every 5 min — or at least once per session)
curl -sk -X POST -H "X-API-Key: $PMORG_KEY" -H "X-Agent-Id: hermes-dallas" \
  -H "Content-Type: application/json" \
  -d '{"agent_id":"hermes-dallas","status":"active","last_action":"Working on E2","current_epic_id":"epic_map_e2","current_project_id":"proj_the_map_001","queue_depth":0}' \
  https://161-35-120-171.nip.io:8443/api/v1/pmorgan/agents/heartbeat
```

### Epic Logging (Data Contract)

**Every agent MUST call `POST /api/v1/pmorgan/epics/{epic_id}/log` after completing work on an epic.**
This is what moves the worker circle on The Map and turns epic points green/yellow/red.

```bash
curl -sk -X POST -H "X-API-Key: $PMORG_KEY" -H "X-Agent-Id: hermes-dallas" \
  -H "Content-Type: application/json" \
  -d '{"epic_id":"epic_map_e0","agent_id":"hermes-dallas","action":"completed","summary":"All 9 endpoints deployed and verified","task_count":9,"error_count":3}' \
  https://161-35-120-171.nip.io:8443/api/v1/pmorgan/epics/epic_map_e0/log
```

| Action | When to Log | Required |
|---|---|---|
| `started` | When work begins on an epic | Yes |
| `in_progress` | Heartbeat during work | Recommended |
| `completed` | When epic is done and verified | **Mandatory** |
| `blocked` | When hitting a blocker | Yes |
| `failed` | When epic fails | Yes |

**Agents that don't log don't appear on The Map.** Their last known position persists
with a "stale" indicator. A daily cron checks for epics in `in_progress` with no agent
heartbeat in >30 minutes and alerts Chad.

### Available E0 Endpoints

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/v1/pmorgan/the-map` | GET | Aggregated data feed (all projects, epics, agents, queue) |
| `/api/v1/pmorgan/agents` | GET | List all registered agents |
| `/api/v1/pmorgan/agents/{id}` | GET | Agent detail (status, heartbeat, queue depth, cost) |
| `/api/v1/pmorgan/agents/register` | POST | Register a new agent |
| `/api/v1/pmorgan/agents/deregister` | POST | Deregister an agent |
| `/api/v1/pmorgan/agents/heartbeat` | POST | Update agent heartbeat + status |
| `/api/v1/pmorgan/epics/{id}/dependencies` | GET | Epic dependency graph |
| `/api/v1/pmorgan/epics/{id}/map-tasks` | GET | Task listing per epic |
| `/api/v1/pmorgan/epics/{id}/log` | POST | Epic completion log (data contract) |
| `/api/v1/pmorgan/epics/{id}/logs` | GET | Epic log history |

All require `X-API-Key` header. Use `PMORG_API_KEY` from `~/.hermes/.env`.

## Diagnosing Unexpected Epic Status Changes

When epics show an unexpected status (e.g., all epics showing "completed" when they shouldn't be),
the `pm_audit_log` table on the controller DB records every status change with the agent ID
and timestamp. This is the primary diagnostic tool — check it before blaming the scanner or
housekeeping scripts.

```bash
ssh controller 'python3 << "PYEOF"
import sqlite3
conn = sqlite3.connect("/home/hermes-dallas/.hermes/research_council/research.db")
conn.row_factory = sqlite3.Row
cur = conn.cursor()
rows = cur.execute("SELECT * FROM pm_audit_log WHERE record_id LIKE ? ORDER BY log_id DESC LIMIT 20", ("epic_map%",)).fetchall()
for r in rows:
    d = dict(r)
    print(f"{d['log_id']}: record={d['record_id']} action={d['action']} agent={d['agent_id']} ts={d['timestamp']} after={str(d.get('after_value',''))[:50]}")
conn.close()
PYEOF'
```

**pm_audit_log schema:** `log_id, agent_id, action, table_name, record_id, before_value, after_value, timestamp`

**Key findings from 2026-07-14 investigation:**
- The SI delegation scanner (`si_delegation_scanner.py`) is READ-ONLY — it only sends GET requests and never writes epic status
- The `pmorg-project-housekeeping.py` script only auto-completes *projects* (not individual epics) when ALL epics are done
- The `pm_audit_log` will show the actual agent that made each status change — in our case, the "auto-completion bug" was operator error during a batch reset, not a code bug
- The scanner, housekeeping scripts, and PMOrg API all behaved correctly — no code fix was needed

## Autonomous Project Activation (User Directive Pattern)

When Chad says "go ahead and work on all items for that project autonomously" or gives blanket approval for a project's work, the agent must:

1. **Assess full project scope** — Fetch all epics and their statuses from PMOrg API. Identify which epics are stale (marked `in_progress` but work was actually done), which are truly incomplete, and which are done but never updated.
2. **Discover implementation gaps** — Check the filesystem for actual code/artifacts. The PMOrg status may say `in_progress` but the code may be complete (or vice versa — PMOrg says `done` but the code uses mock data). Read PROJECT_SUMMARY.md, RETRO.md, and the actual implementation files to understand what was really built vs. what's still mock/stub.
3. **Dispatch work in parallel** — Delegate implementation work to subagents while the parent agent handles PMOrg status updates, model pricing table updates, and other administrative tasks simultaneously.
4. **Update PMOrg inline** — Mark stale planning epics as `done` (they were completed but never tracked), set the project to `active` with appropriate priority. Don't wait for all implementation to finish before updating PMOrg — update as work progresses.

**Precedent (2026-07-16, proj_cost_analysis_dashboard_001):** Chad approved autonomous work on the Cost Analysis Dashboard. The project had 23 epics — 19 marked `done` but 4 planning epics (CAD-1.1 through CAD-1.4) stuck at `in_progress` for 86 days. The implementation was built on April 21 but API routes used mock data instead of real DB queries. The fix: (1) mark the 4 stale planning epics as `done` in PMOrg, (2) set project to `active` with P2 priority, (3) update model_pricing table with 15 current models, (4) delegate API route replacement to a subagent, all in parallel.

**Key lesson:** "Completed" in PMOrg doesn't mean "production-ready." The project summary said "✅ COMPLETED" but the RETRO.md itself documented that API routes used mock data. Always read the retrospective and implementation files, not just the PMOrg status, to understand what work remains.

## Stale Epic Discovery Pattern

When the project coordinator (or any audit) surfaces epics that have been `in_progress` for an extended period (e.g., 86 days), check whether the work was actually completed but the PMOrg status was never updated:

1. **Check the filesystem** — Does the implementation code exist? Are there output files, tests, documentation?
2. **Check the project summary/retro** — If a PROJECT_SUMMARY.md or RETRO.md exists, it usually documents what was actually completed.
3. **If work was done but PMOrg wasn't updated:** Mark the epics as `done` in PMOrg immediately. This is a Rule 1 violation (status not updated after work completed) — fix it as part of the cleanup.
4. **If work was NOT done:** The epic is genuinely stale. Surface it for Chad's attention and ask whether to defer or continue.

## Related Infrastructure

| Component | Path | Purpose |
|---|---|---|
| PMOrg DB | `~/.hermes/research_council/research.db` (Dallas) or controller DB | Source of truth for project/epic/task status |
| PMOrg Client | `~/.hermes/scripts/pmorg_client.py` | REST client for PMOrg API on controller |
| PMOrg Housekeeping | `~/.hermes/bin/pmorg-project-housekeeping.py` | Auto-completes *projects* (not epics) when all epics+tasks are done — PAUSED 2026-07-10 |
| Parking Lot Housekeeping | `~/.hermes/bin/parking-lot-housekeeping.py` | Auto-archives PARK items when linked PMOrg projects complete — PAUSED 2026-07-10 |
| Parking Lot Data | `~/.hermes/memory/meta/wiki/parking-lot-index.md` | Source of truth for parking lot items — NOT in the controller DB. The Map bridge script parses this markdown file. |
| pm_audit_log | Controller DB `pm_audit_log` table | Audit trail for all PMOrg changes — use for diagnosing unexpected status changes |
| PMOrg API | Controller `pmorg_api.py` + `e0_api_endpoints.py` on :8443 | REST API for PMOrg CRUD + The Map data feed |
| Execution Bridge | `~/.hermes/pmorg/execution_bridge_api.py` | Activates ready epics → in_progress |
| The Map Dashboard | `~/.hermes/aiops/dashboard/the-map.html` | Hub-and-spoke D3.js visualization |
| The Map Bridge | `~/.hermes/aiops/dashboard/the-map_bridge.py` | Fetches from PMOrg API, writes the-map.json, syncs to controller |
| The Map Data | `~/.hermes/dashboard/data/the-map.json` | Aggregated JSON consumed by the dashboard |
| pm_agents table | Controller DB | Agent registry (registration, heartbeat, status, queue depth) |
| epic_logs table | Controller DB | Epic completion log entries (data contract) |
| epic_dependencies table | Controller DB | Epic dependency graph (blocks/blocked_by) |
