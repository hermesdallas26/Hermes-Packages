---
type: Reference
title: Remote Node PMOrg Onboarding V2
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-12T13:04:31Z
node: hermes-dallas
okf_version: "0.1"
---

# Remote Node PMOrg Onboarding

Checklist for connecting an existing Hermes Agent node to the PMOrg controller API.

## Architecture Patterns

### Pattern A: Full Mirror (Dallas model)
- Local `research.db` with PMOrg schema
- Dual-write: API POST + local INSERT
- Fast offline reads for dashboard and local agents
- Used when the node creates projects/epics and needs local pattern tables

### Pattern B: API-Only Thin Client (SI / worker model)
- No local `research.db`
- Only `pmorg_client.py` + `.env` + `config.yaml`
- All reads and writes go to controller API
- Used when the node only consumes work assignments and reports status
- Minimal footprint, no sync complexity

**Decision rule:** If the node creates projects or runs a dashboard → use Pattern A. If the node only consumes work assignments and reports status → use Pattern B.

## Pre-flight Assessment

SSH to the node and assess current PMOrg readiness:

```bash
ssh <node-alias> "ls -la ~/.hermes/scripts/pmorg_client.py 2>/dev/null || echo 'No client'; grep pmorg ~/.hermes/config.yaml 2>/dev/null || echo 'No config block'; grep PMORG ~/.hermes/.env 2>/dev/null || echo 'No env vars'"
```

Possible states:
1. **Devoid** — no client, no config block, no env vars. Full deployment required.
2. **Partial** — some artifacts exist but stale or mismatched.
3. **Ready** — all artifacts present. Registration-only.

## Deployment Checklist

### 1. Reuse the shared API key (do not generate new keys per node)
The controller validates `X-API-Key` + `X-Agent-Id` together. The same `PMORG_API_KEY` can be reused across all nodes; the `agent_id` distinguishes the caller.

```bash
# Read the existing key from Dallas (do NOT expose in terminal output)
python3 -c "
import os; from pathlib import Path
env = {}
for line in (Path.home() / '.hermes' / '.env').read_text().splitlines():
    if '=' in line and not line.startswith('#'):
        k, v = line.split('=', 1)
        env[k.strip()] = v.strip()
print(f'Key length: {len(env.get(\"PMORG_API_KEY\", \"\"))}')
print(f'URL: {env.get(\"PMORG_API_URL\", \"\")}')
"
```

### 2. Deploy `pmorg_client.py`
Copy from the Dallas source of truth to the node:
```bash
scp ~/.hermes/scripts/pmorg_client.py <node-alias>:~/.hermes/scripts/
```

### 3. Configure node `.env` and `config.yaml`

**CRITICAL SECURITY PITFALL:** Never verify a remote `.env` by running `cat` over SSH — the terminal output is logged and the API key leaks permanently in session history. If a key is exposed, rotate it immediately on the controller.

**Correct approach — write via stdin, never read back:**

```python
import subprocess
from pathlib import Path

# Read source credentials (local, hidden)
env_path = Path.home() / '.hermes' / '.env'
config = {}
for line in env_path.read_text().splitlines():
    if '=' in line and not line.startswith('#'):
        k, v = line.split('=', 1)
        config[k.strip()] = v.strip()

api_key = config['PMORG_API_KEY']  # fetched locally, never printed
api_url = config.get('PMORG_API_URL', 'https://<controller>:8443')

# Write to remote node via SSH stdin (no terminal echo)
si_env = f"""PMORG_API_KEY={api_key}
PMORG_API_URL={api_url}
PMORG_AGENT_ID=<node-name>
"""
subprocess.run(
    ['ssh', '<node-alias>', 'cat > ~/.hermes/.env'],
    input=si_env, text=True, capture_output=True
)

si_config = f"""pmorg:
  api_url: {api_url}
  api_key: {api_key}
  agent_id: <node-name>
  verify_ssl: false
"""
subprocess.run(
    ['ssh', '<node-alias>', 'cat >> ~/.hermes/config.yaml'],
    input=si_config, text=True, capture_output=True
)
```

**After writing, verify ONLY metadata (not secret values):**
```bash
ssh <node-alias> "python3 -c 'from pmorg_client import PMOrgClient; c=PMOrgClient.from_config(); print(f\"import ok: {c.agent_id}\")'"
```

### 4. (Full Mirror only) Initialize local `research.db`
Skip this step for thin client nodes. For mirror nodes, copy schema from controller or use bundled `pmorg-schema.sql`. Verify tables before trusting:
```sql
SELECT COUNT(*) FROM pm_projects;
SELECT COUNT(*) FROM pm_epics;
```

### 5. Register agent with controller

```bash
ssh <node-alias> "python3 -c '
import sys; sys.path.insert(0, \"/home/user/.hermes/scripts\")
from pmorg_client import PMOrgClient
c = PMOrgClient.from_config()
c.register_agent(c.agent_id, \"<node-name>\", capabilities=[\"build\", \"deploy\"])
c.heartbeat(status=\"online\")
print(\"registered and heartbeat OK\")
'"
```

### 6. Verify end-to-end connectivity
- `GET /health`
- `GET /api/v1/pmorgan/projects`
- Confirm node appears in controller agent list

## Go/No-Go Requirements

Before deploying, present stakeholder with:
- Current node state (devoid / partial / ready)
- Proposed `agent_id`
- Architecture pattern chosen (full mirror vs. thin client)
- IP/subnet plan (must not collide with forbidden ranges: 192.168.4.0/22, 192.168.1.0/24, 100.64.0.0/10, 10.10.0.0/16)

Do not proceed without explicit go-ahead.
