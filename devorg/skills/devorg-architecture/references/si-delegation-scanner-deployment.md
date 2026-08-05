---
type: Reference
title: Delegation Scanner Deployment Procedure
description: Reference for deploying a per-node delegation scanner on any worker node
tags: [devorg, delegation, deployment]
okf_version: "0.1"
---

# Delegation Scanner Deployment Procedure (Worker Node)

Reference for deploying a per-node delegation scanner on a new worker node.
This enables the node to independently discover ready epics from the PMOrg
controller and present them for local `delegate_task` execution with per-agent
model routing.

## Architecture

Each node runs its own scanner that queries the PMOrg controller API and
writes to a local `delegation_queue.json`. The `devorg-delegation-consumer`
skill reads this queue at session start and delegates via `delegate_task`,
which fires the `devorg-model-router` plugin for per-agent model selection.

The `route_to_node(epic, node_id)` function is the single evolution point:
- Phase 1 (current): `agent_id` match
- Phase 2 (future): capability-based routing
- Phase 3 (future): queue-depth-aware load balancing

## Components Per Node

| Component | Coordinator Node | Worker Node |
|-----------|------------------|-------------|
| Scanner script | `~/.hermes/devorg/delegation_scanner.py` | `~/.hermes/scripts/delegation_scanner_worker.py` |
| Data source | Local `research.db` SQLite | PMOrg controller API (HTTPS) |
| Wrapper script | N/A (runs directly) | `~/.hermes/scripts/run_scanner.sh` |
| Cron schedule | `*/5 * * * *` (OS crontab) | `*/5 * * * *` (OS crontab) |
| Queue file | `~/.hermes/devorg/delegation_queue.json` | `~/.hermes/devorg/delegation_queue.json` |
| Consumer skill | `devorg-delegation-consumer` | `devorg-delegation-consumer` |
| Model router plugin | `devorg-model-router` | `devorg-model-router` |

## Worker Scanner Script Differences

The worker scanner differs from the coordinator's in that it queries the
PMOrg controller API over HTTPS instead of reading local SQLite (workers
may not have a local PMOrg DB).

Key differences:
- Uses `urllib.request` (no third-party deps needed)
- SSL context with `check_hostname=False` (self-signed cert on controller)
- Fetches assignments filtered by the worker's `agent_id`
- For each assigned project, fetches project + epics in separate API calls
- Stage dependency checking uses the already-fetched epic list (no extra API calls)
- `_normalize_list()` handles API responses that may be plain lists or
  dict-wrapped with `items`/`assignments`/`epics` keys

## Wrapper Script (Required for Cron)

Cron doesn't source `.bashrc` or `.env`. A wrapper bash script is needed:

```bash
#!/bin/bash
export PMORG_API_KEY=$(grep "^PMORG_API_KEY=" "$HOME/.hermes/.env" | cut -d= -f2- | tr -d '\r\n')
exec "$HOME/.hermes/hermes-agent/venv/bin/python" "$HOME/.hermes/scripts/delegation_scanner_worker.py"
```

Cron entry:
```
*/5 * * * * $HOME/.hermes/scripts/run_scanner.sh >> $HOME/.hermes/logs/delegation_scanner.log 2>&1
```

## Validation Procedure

1. Create a test project + epic assigned to the worker node via PMOrg API
2. Set project status to `active` (POST creates with `proposed` — must update via PUT)
3. Run scanner manually: `~/.hermes/scripts/run_scanner.sh`
4. Verify `delegation_queue.json` contains the test epic with `total_ready: 1`
5. Clean up test data from PMOrg controller DB (DELETE from pm_assignments, pm_epics, pm_projects)
6. Re-run scanner to verify queue clears back to 0

## Evolving the Routing Predicate

The `route_to_node()` function is intentionally isolated. To evolve:

```python
# Phase 2: Add capability-based routing
def route_to_node(epic: dict, node_id: str) -> bool:
    if epic.get("agent_id") == node_id:
        return True
    council = epic.get("assigned_council")
    return check_capability(node_id, council)
```

Only this function changes. Queue format, consumer skill, and plugin are
untouched across all phases.

## Related Files

- Coordinator scanner: `~/.hermes/devorg/delegation_scanner.py`
- Worker scanner: `~/.hermes/scripts/delegation_scanner_worker.py` (on worker)
- Worker wrapper: `~/.hermes/scripts/run_scanner.sh` (on worker)
- Phase 2 PARK item: capability-based routing
- Phase 3 PARK item: load balancing