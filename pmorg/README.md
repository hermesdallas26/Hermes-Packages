# PMOrg — Project Management Organization

A multi-agent project management system that coordinates projects across Security, Operations, Research, Documentation, and Development councils with automated DevOrg agent spawning.

## Architecture Overview

PMOrg is a **hybrid local + remote system**:

```
┌──────────────────────────────────────────────────────┐
│  Local Node (any Hermes host)                        │
│                                                      │
│  ~/.hermes/research_council/research.db              │
│  ├── pm_projects   — Project definitions + patterns  │
│  ├── pm_epics      — Epic breakdowns with stages     │
│  ├── pm_tasks      — Task-level tracking             │
│  ├── pm_retros     — Project retrospectives          │
│  ├── pm_agents     — Agent registry                  │
│  ├── pm_audit_log  — Change audit trail              │
│  └── pm_assignments — Agent-to-project assignments   │
│                                                      │
│  Skills (loaded by Hermes):                          │
│  ├── pmorg-architecture           — Schema, patterns │
│  └── pmorg-execution-discipline   — Process rules    │
│                                                      │
│  Scripts:                                            │
│  └── pmorg-project-housekeeping.py — Auto-completion │
└──────────────────┬───────────────────────────────────┘
                   │
                   │  PMOrg API (port 8443)
                   ▼
┌──────────────────────────────────────────────────────┐
│  Controller (agent-lab-controller — DO droplet)      │
│                                                      │
│  REST API at https://<host>:8443/api/v1/pmorgan/     │
│  ├── Projects CRUD                                   │
│  ├── Epics CRUD + logging (The Map data contract)    │
│  ├── Tasks CRUD                                      │
│  ├── Agent registration + heartbeat                  │
│  └── Assignments (GET/POST, no DELETE)               │
└──────────────────────────────────────────────────────┘
```

## 5-Agent System

| Agent | Role | Primary Function |
|-------|------|-----------------|
| **PM-PLANNER** | Project Planner | Creates epics, roadmaps, timelines from patterns |
| **PM-TRACKER** | Task Tracker | Syncs with DevOrg registry, updates task statuses |
| **PM-REPORTER** | Reporting | Burndown, velocity, dashboards |
| **PM-COORDINATOR** | Cross-Council Coordinator | Dependency management, blocker routing |
| **PM-PROCESSENGINEER** | Process Engineer ⭐ | Pattern design, optimization, RCA analysis |

## Project Patterns (5 Types)

| Pattern | Stages | Complexity | Est. Hours | Typical Use |
|---------|--------|-----------|------------|-------------|
| **technical** | 10 (req→sec_review→arch→imp→rev→test→ops_mon→doc→deploy→retro) | complex | 52 | Full software dev |
| **documentation** | 4 (content→review→publish→retro) | simple | 12 | Docs/writing |
| **brainstorming** | 5 (capture→categorize→prioritize→archive→retro) | simple | 8 | Ideation |
| **research** | 5 (hypothesis→experiment→results→analysis→retro) | medium | 24 | Experiments |
| **security** | 6 (assess→plan→implement→audit→certify→retro) | strategic | 96 | Compliance |

## Prerequisites

- **Hermes Agent** running (any profile)
- **Python 3.11+** with `sqlite3` (stdlib)
- **SQLite 3** (system package)
- **PMOrg Controller API** running on `agent-lab-controller:8443` (see [Controller Dependency](#controller-api-dependency) below)
- (Optional) **Hermes cron** for housekeeping automation

## What This Package Includes

| Path | Description |
|------|-------------|
| `schema.sql` | Idempotent SQLite schema (all `CREATE TABLE IF NOT EXISTS`) |
| `skills/pmorg-architecture/` | Skill: schema quirks, patterns, 5-agent system, auto-spawn flow |
| `skills/pmorg-execution-discipline/` | Skill: execution rules, delegation, notification cadence |
| `scripts/pmorg-project-housekeeping.py` | Cron script — auto-completes projects when all epics+tasks are done |
| `install.sh` | One-shot installation (skills, schema, scripts) |
| `cron/install.sh` | Cron job registration for housekeeping |

## Installation

```bash
# Quick install (installs skills, creates DB, copies scripts)
bash install.sh

# Or manually:
sqlite3 ~/.hermes/research_council/research.db < schema.sql
hermes skills install skills/pmorg-architecture/
hermes skills install skills/pmorg-execution-discipline/
cp scripts/pmorg-project-housekeeping.py ~/.hermes/bin/
```

## Controller API Dependency

**This package does NOT include the PMOrg Controller API.** The controller runs separately
on the `agent-lab-controller` node (a DO droplet) and is maintained as a separate service.

### What needs the controller:
- REST API endpoints (`/api/v1/pmorgan/*`) on port **8443**
- Agent registration + heartbeat (The Map visualization)
- Epic logging data contract (POST `/api/v1/pmorgan/epics/{id}/log`)
- Assignment management (assign/unassign agents to projects)
- Remote agent coordination across multiple nodes

### What works locally without the controller:
- Local SQLite CRUD on `research.db`
- Project/epic/task creation via direct SQL
- Housekeeping auto-completion (local script)
- Skill-based execution workflows

## Key Schema Quirks

| Table | Column | Note |
|-------|--------|------|
| `pm_projects` | `project_name` | NOT `name`. Unique constraint. |
| `pm_projects` | `priority` | Added via ALTER TABLE (2026-07-15). P1–P4 or NULL. |
| `pm_epics` | `epic_name` | NOT `name`. Links via `project_id`. |
| `pm_epics` | `notes` | TEXT, nullable. Use for descriptions — no `description` column. |
| `pm_tasks` | `task_name` | NOT `name`. No `description` column — use `notes`. |
| `pm_assignments` | `project_id` | NOT NULL. Use `'_parking_lot_'` sentinel for parking-lot-only items. |

Always run `PRAGMA table_info(<table>)` before writing INSERT/UPDATE statements against
a database created by a different version of the schema.

## Housekeeping

The `pmorg-project-housekeeping.py` script runs every 20 minutes and auto-flips projects
to `completed` when all epics AND all tasks are done. It is a **safety net** — the primary
mechanism should be inline status updates after each epic/task completes.

See `cron/install.sh` for cron job registration.

## Related

- **The Map Dashboard** — D3.js visualization (separate package)
- **Parking Lot** — linked item tracking in `~/.hermes/memory/meta/wiki/parking-lot-index.md`
- **DevOrg** — Development Organization multi-agent system