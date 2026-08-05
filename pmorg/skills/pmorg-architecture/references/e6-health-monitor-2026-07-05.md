---
type: Reference
title: E6 Health Monitor 2026 07 05
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-12T13:04:31Z
node: hermes-dallas
okf_version: "0.1"
---

# E6: Health Monitor Build — 2026-07-05

## Context

Built `pmorg_health_monitor.py` as part of E6 (Monitoring, Heartbeat & Sync Validation)
for `proj_agent_orchestration_001`. Deployed on both Dallas and Hermes-SI.

## The URL Substring Bug (Reproduced)

The health monitor needed to call the agents endpoint (`/api/v1/agents/`) to check
heartbeat freshness. The PMOrg client's `api_url` is configured as:
```
https://161-35-120-171.nip.io:8443/api/v1/pmorgan
```

### Failed Attempt 1: `.replace("/pmorg", "")`
```python
agents_url = self.api_url.replace("/pmorg", "")
# Expected: https://161-35-120-171.nip.io:8443/api/v1
# Actual:   https://161-35-120-171.nip.io:8443/api/v1an
# "pmorgan" → "an" left behind because "pmorg" matches inside "pmorgan"
```

### Failed Attempt 2: `.replace("/pmorg", "/agents/")`
```python
agents_url = self.api_url.replace("/pmorg", "/agents/")
# Expected: https://161-35-120-171.nip.io:8443/api/v1/agents/
# Actual:   https://161-35-120-171.nip.io:8443/api/v1/agents/an
```

### Fix: `rsplit("/", 1)[0]`
```python
agents_url = self.api_url.rsplit("/", 1)[0] + "/agents/"
# Splits on last "/" → "https://.../api/v1" + "/agents/"
# No string matching on "pmorg" at all → safe
```

### Root Cause
"pmorg" is a prefix of "pmorgan". `str.replace()` does substring matching, so any
replacement targeting the short name also matches inside the longer name. This is
a general Python pitfall for URL path manipulation when segment names share prefixes.

## Health Monitor Checks

1. **API reachability** — `client.list_projects()` succeeds
2. **Agent heartbeat freshness** — `client.list_agents()`, check each agent's
   `last_heartbeat` timestamp; flag if > 600s old
3. **Audit log activity** — `GET /api/v1/agents/audit` — returns 404 (endpoint
   not implemented), monitor logs `SKIP` not `FAIL`
4. **Sync integrity** — `client.list_epics(project_id='proj_agent_orchestration_001')`
   succeeds and returns expected epics

## Deployment

### Dallas
```cron
# Heartbeat (every 5 min, on the minute)
*/5 * * * * cd ~/.hermes/scripts && python3 pmorg_client.py --heartbeat >> ~/.hermes/logs/pmorg_heartbeat.log 2>&1

# Health monitor (every 5 min, offset +2)
2-59/5 * * * * cd ~/.hermes/scripts && python3 pmorg_health_monitor.py >> ~/.hermes/logs/pmorg_health.log 2>&1
```

### Hermes-SI
```cron
# Heartbeat (every 5 min, on the minute)
*/5 * * * * cd ~/.hermes/scripts && python3 pmorg_client.py --heartbeat >> ~/.hermes/logs/pmorg_heartbeat.log 2>&1

# Health monitor (every 5 min, offset +3)
3-59/5 * * * * cd ~/.hermes/scripts && python3 pmorg_health_monitor.py >> ~/.hermes/logs/pmorg_health.log 2>&1
```

### Staggering Rationale
- Heartbeats on minute 0/5 → both nodes hit controller simultaneously (acceptable,
  lightweight write)
- Health monitors on minutes 2-3/7-8 → offset from heartbeats and from each other
  to avoid API contention and log interleaving
- Silent on success → no Telegram notification unless something is wrong

## Sync Validation

Created test task `e6_sync_validation` from Dallas:
```python
client.create_task(
    project_id='proj_agent_orchestration_001',
    epic_id='epic_e6_monitoring',
    task_name='e6_sync_validation',
    notes='Cross-node sync test — verify Dallas writes are visible to SI'
)
```

Verified on SI:
```python
epics = client.list_epics(project_id='proj_agent_orchestration_001')
# Successfully retrieved the test task → sync confirmed
```

## Files

- `~/.hermes/scripts/pmorg_health_monitor.py` — deployed on both Dallas + SI
- `~/.hermes/scripts/pmorg_client.py` — client library (E4, deployed on both nodes)
- `ops.db` `service_health` table — records monitor results per node
