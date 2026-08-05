---
type: Reference
title: E5 SI Onboarding 2026 07 05
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-12T13:04:31Z
node: hermes-dallas
okf_version: "0.1"
---

# E5 — Hermes-SI PMOrg Onboarding (2026-07-05)

Concrete execution of the thin-client onboarding pattern. SI already had a partial PMOrg config from a prior session, requiring remediation rather than full deployment.

## Starting State

- SI (192.168.1.142) had `pmorg:` block in `config.yaml` but:
  - Missing `enabled: true` field
  - `api_url` was `https://161-35-120-171.nip.io:8443` (missing `/api/v1/pmorgan` path)
- `PMORG_API_KEY` already in `.env`
- Ziti connectivity to controller (10.116.0.2) verified (fixed in prior session — was missing dial policy)
- SI already registered as agent in `pm_agents` table (from prior session)

## Remediation Steps

### 1. Fix `api_url` in config.yaml

```bash
# Find the line number
ssh cleonard23@192.168.1.142 "grep -n 'api_url' ~/.hermes/config.yaml"
# Output: 503:  api_url: https://161-35-120-171.nip.io:8443

# Fix with sed line-targeted replacement
ssh cleonard23@192.168.1.142 "sed -i '503s|.*|  api_url: https://161-35-120-171.nip.io:8443/api/v1/pmorgan|' ~/.hermes/config.yaml"
```

**Pitfall:** A simpler `sed -i 's|old|new|'` pattern failed because the URL contained special characters that confused the matcher. Using line-number targeting (`503s|...|...|`) was more reliable.

### 2. Add `enabled: true`

```bash
ssh cleonard23@192.168.1.142 "sed -i '/^pmorg:/a\  enabled: true' ~/.hermes/config.yaml"
```

### 3. Copy `pmorg_client.py` to SI

```bash
scp ~/.hermes/scripts/pmorg_client.py cleonard23@192.168.1.142:~/.hermes/scripts/pmorg_client.py
```

**Note:** This triggered a security approval for raw IP address in the scp command. Expected behavior — the security scanner flags `192.168.1.142` as a raw IP.

### 4. Verify from SI

```bash
# Health check
ssh cleonard23@192.168.1.142 'cd ~/.hermes/scripts && python3 pmorg_client.py --health'
# Output: PMOrg Client initialized: agent_id=hermes-si, url=...
#         Health check: OK

# List agents (confirms SI sees both Dallas and itself)
ssh cleonard23@192.168.1.142 'cd ~/.hermes/scripts && python3 pmorg_client.py --list-agents'
# Output: Agents (2):
#   hermes-dallas: online (last heartbeat: 2026-07-05T19:01:48...)
#   hermes-si: online (last heartbeat: 2026-07-05T19:00:01...)

# List projects
ssh cleonard23@192.168.1.142 'cd ~/.hermes/scripts && python3 pmorg_client.py --list-projects'
# Output: Projects (37): ...

# Heartbeat test
ssh cleonard23@192.168.1.142 'cd ~/.hermes/scripts && python3 pmorg_client.py --heartbeat'
# Output: Heartbeat: {'agent_id': 'hermes-si', 'acknowledged': True}
```

### 5. Deploy heartbeat cron on SI

```bash
ssh cleonard23@192.168.1.142 '(crontab -l 2>/dev/null; echo "*/5 * * * * cd ~/.hermes/scripts && python3 pmorg_client.py --heartbeat >> ~/.hermes/logs/pmorg_heartbeat.log 2>&1") | crontab -'
```

### 6. Deploy heartbeat cron on Dallas (was missing)

```bash
(crontab -l 2>/dev/null; echo "*/5 * * * * cd ~/.hermes/scripts && python3 pmorg_client.py --heartbeat >> ~/.hermes/logs/pmorg_heartbeat.log 2>&1") | crontab -
```

Dallas already had an AIOps scheduler heartbeat at `0-59/5 * * * *` — the PMOrg client heartbeat is separate and both coexist fine.

### 7. Update epic status via API

```python
from pmorg_client import PMOrgClient
c = PMOrgClient.from_config()
r = c.update_epic(epic_id='e5_si_onboarding', status='completed', notes='...')
print(f'E5 update: {r}')
# Output: {'epic_id': 'e5_si_onboarding', 'updated': True}
```

**Pitfall:** First attempt used positional args: `c.update_epic('proj_id', 'epic_id', {...})` → `TypeError: takes 2 positional arguments but 4 were given`. The method signature is `update_epic(epic_id: str, **fields)` — pass epic_id and fields as kwargs.

## Method Discovery

When unsure of available methods:

```python
from pmorg_client import PMOrgClient
c = PMOrgClient.from_config()
methods = [m for m in dir(c) if not m.startswith("_") and callable(getattr(c, m))]
print("Methods:", methods)
# Output: ['assign_project', 'create_epic', 'create_project', 'create_task',
#   'delete_epic', 'delete_project', 'delete_task', 'from_config', 'get_epic',
#   'get_project', 'get_task', 'health_check', 'heartbeat', 'list_agents',
#   'list_assignments', 'list_epics', 'list_projects', 'list_tasks',
#   'register_agent', 'update_epic', 'update_project', 'update_task']
```

Note: `get_epic` (singular) exists but `get_epics` (plural) does not — use `list_epics` for listing.

## SSH Python Client Timeout

When running the Python client over SSH, some calls timed out (>15s). The client was hanging on `list_assignments()` with a specific query pattern. Falling back to `curl --max-time` confirmed the API itself was responsive — the issue was in the Python client's URL construction for that specific endpoint.

**Pattern:** When Python client hangs over SSH, test with curl first:
```bash
ssh <node> 'curl -sk --max-time 5 -H "X-API-Key: <key>" "https://<controller>/api/v1/agents/" | python3 -m json.tool'
```

## Final State

- SI: `pmorg_client.py` installed, config wired (`enabled: true`, correct `api_url`), heartbeat cron active (`*/5 * * * *`)
- Dallas: heartbeat cron also added (`*/5 * * * *`)
- Both agents showing `online` in controller `pm_agents` table
- SI can pull projects, epics, agents from controller API
- E5 epic marked completed via API
