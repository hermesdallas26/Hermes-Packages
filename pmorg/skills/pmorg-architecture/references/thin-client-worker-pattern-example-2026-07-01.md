---
type: Reference
title: Thin Client Worker Pattern Example 2026 07 01
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-12T13:04:31Z
node: hermes-dallas
okf_version: "0.1"
---

# Thin Client Worker Pattern — World Cup Test (2026-07-01)

Concrete example of deploying an API-only worker node and exercising the full assignment lifecycle.

## Context

- **SI node**: Hermes-SI (RPi5 in Carbondale, Ziti-tunneled)
- **Controller**: DigitalOcean droplet (agent-lab-controller)
- **Dallas**: Hermes-Dallas (RPi5, orchestrator node)
- **Goal**: Validate SI can receive assignments, execute work (default handler), and report status back

## SI Pre-Deployment State

```
research.db          ❌ missing
pmorg.db             ❌ missing
pmorg_client.py      ❌ missing
config.yaml pmorg    ❌ missing
.env PMORG_API_KEY   ❌ missing
```

SI was a standalone hermes-agent island with no PMOrg connectivity.

## Deployment Steps

1. **Determine node type** — SI only executes work, does not create projects → thin client
2. **Copy `pmorg_client.py`** to SI `~/.hermes/scripts/`
3. **Write `.env`** via SSH stdin (avoid terminal echo leak)
4. **Write `config.yaml` block** with `agent_id: hermes-si`, `verify_ssl: false`
5. **Verify connectivity** — health check from SI against controller
6. **Register agent** via controller API (or confirm pre-registration)
7. **Install worker script** + cron entry

## Worker Script

`si_assignment_worker.py` deployed to `~/.hermes/scripts/`:

```python
# Core loop (simplified):
client = PMOrgClient.from_config()
client.heartbeat(status="online")
assignments = [a for a in client.list_assignments().items
               if a["agent_id"] == "hermes-si"]
for assignment in assignments:
    project = client.get_project(assignment["project_id"])
    epics = client.list_epics(project["project_id"]).items
    for epic in [e for e in epics if e["status"] in ("backlog","assigned","in_progress")]:
        # Transition
        if epic["status"] == "backlog":
            client.update_epic(epic["epic_id"], status="in_progress")
        # Execute handler (default = no-op log)
        ok = _run_handler(epic, project, assignment)
        # Report
        client.update_epic(epic["epic_id"], status="completed" if ok else "failed")
```

**Handler registration pattern:**
```python
WORK_HANDLERS = {
    # "proj_wc_2026_research_001": _handle_wc_research,  # future
}
def _default_handler(epic, project, assignment):
    _log(f"[DEFAULT] Would execute epic={epic['epic_id']}")
    return True  # auto-complete for testing
```

## Test Project Created

```bash
Project:    proj_wc_2026_research_001
Name:       World Cup 2026 — Remaining Teams Analysis
Pattern:    research
Epics:      3 (gather_teams, bracket_analysis, si_summary)
Assignment: assign_si_wc_001 → hermes-si
```

## Test Run Result

SI worker discovered the assignment and processed all 3 epics:

```
[2026-07-01T20:44:38] [hermes-si]   Project: World Cup 2026 — Remaining Teams Analysis (3 epics)
[2026-07-01T20:44:38] [hermes-si]   [EPIC] epic_wc_gather_teams: status=backlog
[2026-07-01T20:44:38] [hermes-si]     Transitioned: backlog -> in_progress
[2026-07-01T20:44:38] [hermes-si]     Result: status -> completed
[2026-07-01T20:44:38] [hermes-si]   [EPIC] epic_wc_bracket_analysis ... completed
[2026-07-01T20:44:38] [hermes-si]   [EPIC] epic_wc_si_summary ... completed
[2026-07-01T20:44:39] [hermes-si] Run complete. Processed=3 Succeeded=3 Failed=0
```

Controller state after run: all 3 epics show `completed`.

## Lessons Learned

1. **No local DB required** for worker nodes. API-only is viable and simpler.
2. **Default handler auto-completes** — useful for testing the PMOrg loop, but dangerous for production. Always replace with real per-project handlers.
3. **Assignment granularity** is per-project, not per-epic. SI gets all epics under its assigned project.
4. **Epic status = milestone** — transitioning `backlog → in_progress → completed` IS the project plan. No separate milestone table exists.
5. **Cron every 15 min** is appropriate for lightweight workers. Heavy compute tasks should be triggered, not polled.
