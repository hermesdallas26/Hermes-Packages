---
type: Reference
title: Post E5 SI Audit 2026 07 05
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-12T13:04:31Z
node: hermes-dallas
okf_version: "0.1"
---

# Post-E5 SI Audit — Worker Fixes (2026-07-05)

## Context

After E5 (SI onboarding) was marked complete, a follow-up audit revealed the SI poll-for-work infrastructure was partially broken. The heartbeat and health monitor worked, but the assignment worker — the actual mechanism for SI to receive and process tasks — was crashing on every run.

## Issues Found

### 1. Stale Import: `PMOrgError` → `PMOrgAPIError`

`si_assignment_worker.py` on SI imported `PMOrgError` from `pmorg_client`, but the class was renamed to `PMOrgAPIError` during E4 implementation. The worker crashed with `ImportError` on every cron run.

**Fix:** `sed -i 's/PMOrgError/PMOrgAPIError/g' ~/.hermes/scripts/si_assignment_worker.py` on SI (8 occurrences).

### 2. `list_assignments()` Return Type Mismatch

The worker treated `list_assignments()` return as a paginated object with `.items` and `.total` attributes, but the PMOrg client returns a plain Python `list`. This caused `AttributeError` after the import was fixed.

**Fix:** Replaced `assignments_page.items` / `assignments_page.total` with direct list iteration and `len()`.

### 3. Stale Assignment Pointing to Deleted Project

A PMOrg assignment `3948b4df-0a51-43f0-9530-d30aff489726` pointed to project `proj_wc_2026_research_001` which no longer existed on the controller. The worker found the assignment but couldn't fetch project details ("Resource not found").

**Fix:** Deleted directly from the controller's SQLite database (PMOrg API has no DELETE endpoint for assignments):
```bash
ssh controller "sqlite3 ~/.hermes/research_council/research.db \"DELETE FROM pm_assignments WHERE assignment_id = '3948b4df-0a51-43f0-9530-d30aff489726';\""
```

### 4. Cron Script Path Mismatch (Dallas-Side Collectors)

`si-collector` and `controller-collector` cron jobs on Dallas errored because the scripts live in `~/.hermes/ops_council/agents/` but the Hermes cron scheduler resolves script paths relative to `~/.hermes/scripts/` and rejects path traversal (`../`).

**Fix:** Created symlinks:
```bash
ln -sf ~/.hermes/ops_council/agents/si_collector.py ~/.hermes/scripts/si_collector.py
ln -sf ~/.hermes/ops_council/agents/controller_collector.py ~/.hermes/scripts/controller_collector.py
```

## Additional Fixes (Quick Wins)

### 5. llama-server on SI — Disabled

Running as a **user-level** systemd service (`llama-server.service`, not `llama-gemma.service`). 3.1GB RAM usage causing same swap thrashing risk as Dallas.

```bash
systemctl --user stop llama-server && systemctl --user disable llama-server
```

**Key:** Must use `systemctl --user` — system-level `sudo systemctl` reports "Unit not loaded".

### 6. gRPC Worker Daemon — Decommissioned

The `hermes-dallas` user on SI had an `@reboot` crontab launching a gRPC worker on port 50051. Running since Jun 26 but had no config.yaml or .env — could never process tasks.

**Fix:** Killed the process, removed `@reboot` line from hermes-dallas crontab (kept docker prune job):
```bash
# Remove @reboot, keep docker prune
echo '0 3 * * * /usr/bin/docker system prune -f --filter "until=24h" >> /tmp/docker-prune.log 2>&1' | sudo crontab -u hermes-dallas -
# Kill the worker
sudo kill 885 886
```

## Verification

- SI worker: `Heartbeat OK` → `Assignments found: 1; filtered for hermes-si: 0` → `No assignments. Exiting.` ✅
- `si_collector.py`: 9 metrics collected ✅
- `controller_collector.py`: 9 metrics collected ✅
- SI RAM freed: 13GB available (was ~10GB with llama-server)

## SI Two-User Architecture

| User | Role | Key Processes |
|------|------|---------------|
| `cleonard23` (uid 1000) | Primary | Hermes gateway, PMOrg crons (3 jobs), OpenClaw |
| `hermes-dallas` (uid 1001) | Worker (decommissioned) | Docker prune only (gRPC daemon removed) |

**SI crons (cleonard23 user):**
- `*/15` — `si_assignment_worker.py` (poll PMOrg for assignments)
- `*/5` — `pmorg_client.py --heartbeat`
- `3-59/5` — `pmorg_health_monitor.py`

**SI crons (hermes-dallas user):**
- `0 3 * * *` — docker system prune (retained)
- ~~`@reboot`~~ — gRPC worker launch (removed)

## Documentation Updated

- `homelab.md` — New "Hermes-SI Node Architecture" section
- `pmorg-orchestration.md` — Assignment worker + collector details + monitoring stack
- `decisions.md` — Decision entry for audit/fixes
