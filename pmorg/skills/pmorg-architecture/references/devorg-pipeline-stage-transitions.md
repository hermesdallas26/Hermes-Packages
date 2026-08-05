---
type: Reference
title: Devorg Pipeline Stage Transitions
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-12T13:04:31Z
node: hermes-dallas
okf_version: "0.1"
---

# PMOrg → DevOrg Pipeline Stage Transitions

**STATUS UPDATE (2026-07-10):** The two-script model below is **SUPERSEDED** by
the delegation scanner model. Both `pmorg_devorg_pipeline_api.py` and
`execution_bridge_api.py` crons were removed and replaced with
`~/.hermes/devorg/delegation_scanner.py` (every 5 min). The scanner reads
the local PMOrg DB for epics with status `backlog` or `pending` in active
projects, writes to `~/.hermes/devorg/delegation_queue.json`. The agent
session reads the queue at startup and delegates via `delegate_task`.

The old two-script model and its pitfalls are preserved below for historical
context. The `planned` stage is no longer used.

---

## Current Model (2026-07-10+): Delegation Scanner + Session Consumer

```
PMOrg DB → delegation_scanner.py (cron, 5min) → delegation_queue.json
                                                        ↓
Agent session start → read queue → present to Chad → delegate_task (max 3)
                                                        ↓
DevOrg agents build → GitHub repos → fan-in aggregation (10min) → hermes-central
```

| Component | Path | Schedule | Role |
|-----------|------|----------|------|
| `delegation_scanner.py` | `~/.hermes/devorg/` | Every 5 min (`:04`) | Scans PMOrg DB for ready epics, writes queue |
| `delegation_queue.json` | `~/.hermes/devorg/` | Written by scanner | Queue file consumed at session start |
| `devorg-delegation-consumer` skill | `~/.hermes/skills/devops/` | At session start | Presents epics, delegates via delegate_task |

**Why the old model was replaced:** `delegate_task` only works inside an active
Hermes session (runtime-injected, not importable). The old scripts tried to
spawn from cron context, which is architecturally impossible. They ran as no-ops
for days — "Found 0 ready epics" on every cycle, even when epics were ready.

**Status mapping:** The scanner looks for `backlog` and `pending` statuses (the
actual values in the DB). The old scripts looked for `planned`, which never
existed in the local DB — another reason they found 0 epics.

---

## DEPRECATED: Two-Script Architecture (2026-07-08 to 2026-07-10)

The following documents the old model for historical reference only.

### Old Model

```
backlog → planned → in_progress → done/completed
```

| Script | Location | Schedule | Transition | Role |
|--------|----------|----------|------------|------|
| `pmorg_devorg_pipeline_api.py` | `~/.hermes/pmorg/` | Every 5 min (`:04`) | `backlog → planned` | Promotes ready epics, checks dependencies, NO auto-spawn |
| `execution_bridge_api.py` | `~/.hermes/pmorg/` | Every 2 min (`:01`) | `planned → in_progress` | Picks up planned epics, spawns DevOrg agent, creates execution registry entry |

### Why It Failed

1. **`planned` status never existed in DB** — the pipeline looked for epics with
   `status='planned'`, but the DB uses `backlog` and `pending`. Zero matches.
2. **`delegate_task` unavailable in cron context** — even if epics were found,
   the spawn command wrote to a `spawn_queue/` directory that didn't exist,
   using a `hermes agent spawn` CLI command that doesn't exist.
3. **Silent no-op** — both scripts logged "Found 0 ready epics" every cycle.
   No errors, no alerts, just perpetual nothing.

### Pitfall: `PMOrgAPIError` vs `PMOrgError` Import Mismatch

**Precedent (2026-07-08):** When the exception class was named `PMOrgError` in
the original `pmorg_client.py`, it was later renamed to `PMOrgAPIError`. Both
scripts continued importing the old name `PMOrgError`. Both silently failed on
every cron run for **1,960+ runs** (pipeline) and **4,900+ runs** (bridge).

**Lesson:** After renaming any exported class/function in a shared library, grep
all importers:
```bash
grep -rn 'OldClassName' ~/.hermes/ --include='*.py' | grep -v __pycache__
```

### Pitfall: `.items` on `List[Dict]` Return Values

Both pipeline scripts called `.items` on return values of `list_projects()`,
`list_epics()`, and `list_tasks()`. But `pmorg_client.py` returns `List[Dict]`
directly, not `Pager` objects with `.items`.

**Fixed:** 2 references in `pmorg_devorg_pipeline_api.py`, 5 in `execution_bridge_api.py`.

## History

- **2026-07-01 (E4 Phase 2B):** Both scripts migrated from local SQLite to
  controller API.
- **2026-07-08:** Fixed to use the `planned` stage as designed. Also fixed
  `PMOrgAPIError` import mismatch and missing `import sqlite3`.
- **2026-07-10:** **Both scripts replaced** by `delegation_scanner.py`. The
  two-script model was architecturally broken (cron can't call delegate_task).
  New model: scanner surfaces ready epics → session delegates via delegate_task.
