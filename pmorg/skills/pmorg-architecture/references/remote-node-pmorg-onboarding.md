---
type: Reference
title: Remote Node PMOrg Onboarding
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-12T13:04:31Z
node: hermes-dallas
okf_version: "0.1"
---

# Remote Node PMOrg Onboarding

Checklist for connecting an existing Hermes Agent node to the PMOrg controller API.

## Pre-flight Assessment

SSH to the node and assess current PMOrg readiness:

```bash
ssh <node-alias> "ls -la ~/.hermes/research_council/research.db 2>/dev/null || echo 'No research.db'; ls -la ~/.hermes/pmorg.db 2>/dev/null || echo 'No pmorg.db'; ls -la ~/.hermes/scripts/pmorg_client.py 2>/dev/null || echo 'No client'; grep pmorg ~/.hermes/config.yaml 2>/dev/null || echo 'No config block'"
```

Possible states:
1. **Devoid** — no client, no config block, no DB, no env vars. Full deployment required.
2. **Partial** — some artifacts exist but stale or mismatched.
3. **Ready** — all artifacts present. Registration-only.

## Deployment Checklist

### 1. Generate node-scoped API key on controller
```python
import secrets, base64
key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
```
Write to controller `~/.hermes/.env` and node `~/.hermes/.env` as `PMORG_API_KEY`.

### 2. Deploy `pmorg_client.py`
Copy from the Dallas source of truth to the node:
```bash
scp ~/.hermes/scripts/pmorg_client.py <node-alias>:~/.hermes/scripts/
```

### 3. Configure node `config.yaml`
Add the `pmorg:` block:
```yaml
pmorg:
  enabled: true
  api_url: "https://<controller-host>:8443/api/v1/pmorgan"
  api_key: "${PMORG_API_KEY}"
  agent_id: "<node-name>"
  verify_ssl: false
  timeout: 30
```

### 4. Initialize local `research.db` mirror
The node needs the PMOrg schema for offline-capable reads. Copy schema from controller or use bundled `pmorg-schema.sql`. Verify tables before trusting:
```sql
SELECT COUNT(*) FROM pm_projects;
SELECT COUNT(*) FROM pm_epics;
```

### 5. Register agent with controller
```bash
curl -sk -H "X-API-Key: <key>" -H "X-Agent-Id: <agent_id>" \
     -X POST https://<controller>/api/v1/agents/register \
     -d '{"agent_id":"<id>","node_name":"<host>","capabilities":{}}'
```

### 6. Verify end-to-end connectivity
- `GET /api/v1/health`
- `GET /api/v1/pmorgan/projects`
- Confirm node appears in controller `pm_agents` table

## Go/No-Go Requirements

Before deploying, present stakeholder with:
- Current node state (devoid / partial / ready)
- Proposed `agent_id` and API scoping
- IP/subnet plan (must not collide with forbidden ranges: 192.168.4.0/22, 192.168.1.0/24, 100.64.0.0/10, 10.10.0.0/16)

Do not proceed without explicit go-ahead.
