---
type: Reference
title: E4 Client Library Implementation
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-12T13:04:31Z
node: hermes-dallas
okf_version: "0.1"
---

# E4 Client Library Implementation Notes (2026-07-01)

## Session Context
- Model: moonshotai/kimi-k2.6 → failed mid-session, retried with same model successfully
- Nodes: Dallas (RPi5, this node), Controller (DO, 161.35.120.171)
- Goal: Build `pmorg_client.py` on Dallas to talk to controller's PMOrg API

## What Was Built

### 1. `pmorg_client.py` — Full Client Library
Located at `~/.hermes/scripts/pmorg_client.py` (~400 lines after fixes).

Features:
- **Full CRUD:** projects, epics, tasks, agents, assignments, audit log
- **Config loading:** `PMOrgClient.from_config()` reads chain `env var > ~/.hermes/.env > ~/.hermes/config.yaml`
- **Error hierarchy:** `PMOrgError`, `AuthError`, `NotFoundError`, `ConflictError`

> **⚠️ RENAMED (2026-07-08):** `PMOrgError` was renamed to `PMOrgAPIError` in `pmorg_client.py`. All importers must use `PMOrgAPIError`. Two pipeline scripts (`pmorg_devorg_pipeline_api.py`, `execution_bridge_api.py`) continued importing the old name and silently failed for 1,960+ and 4,900+ cron runs. After any rename of exported symbols, grep all importers: `grep -rn 'OldName' ~/.hermes/ --include='*.py' | grep -v __pycache__`. Also `execution_bridge_api.py` was missing `import sqlite3` at module level — masked by the import error. See `references/devorg-pipeline-stage-transitions.md` for full details.
- **Workflow helpers:** `ensure_project()`, `ensure_epic()`, `health_check()`
- **CLI smoke test:** `python3 pmorg_client.py` runs self-test

### 2. Dallas Config Changes
- `~/.hermes/config.yaml`: added `pmorg:` block with `api_url`, `agent_id`, `verify_ssl`, `timeout`
- `~/.hermes/.env`: added `PMORG_API_KEY` (fetched from controller) + `PMORG_AGENT_ID=hermes-dallas`

### 3. Controller State Verified
- Uvicorn running on 8443 with SSL
- PMOrg router (`pmorg_api.py`) imported in `main.py`
- `X-API-Key` + `X-Agent-Id` auth working (409 on duplicate agent register = confirmed live)

## Key Findings

### A. API Returns Dict-Wrapped Lists, Not Bare Arrays
The E2 spec said lists would be bare arrays. The actual controller implementation returns:
```json
{"projects": [...], "total": N}
{"agents": [...], "total": N}
```
The client must normalize this. Pattern used in `pmorg_client.py`:
```python
def _list_response(self, response: Dict) -> Pager:
    if isinstance(response, list):
        return Pager(items=response, total=len(response))
    for key in ["items", "projects", "epics", "tasks", "agents", "assignments", "audit_log"]:
        if key in response:
            items = response[key]
            return Pager(items=items, total=response.get("total", len(items)))
    return Pager(items=[], total=0)
```

### B. Self-Signed Certificate → Must Disable Verification
The controller uses a self-signed cert. The client must set `verify=False` on requests.
Config: `verify_ssl: false` in `config.yaml` `pmorg:` block.

### C. `.env` File Not Auto-Sourced by Python
Python's `os.getenv()` does NOT read `~/.hermes/.env` automatically. The client must implement `_read_env_file()` to parse dotenv-style files.

Auth fallback chain:
1. `overrides.get("api_key")` (explicit constructor arg)
2. `os.getenv("PMORG_API_KEY")` (shell export)
3. `_read_env_file(ENV_PATH).get("PMORG_API_KEY")` (dotenv file)
4. `cfg.get("api_key")` (config.yaml inline — not recommended for secrets)

### D. Controller API URL Is 8443, Not 8080
From Dallas the direct HTTPS URL is `https://161.35.120.171.nip.io:8443`.
Do NOT use `http://localhost:8080` from Dallas.

### E. E2E Test Results
- Health check: ✅ 200
- Agent register: ✅ 409 (correct)
- Heartbeat: ✅ Acknowledged
- Project create: ✅ `proj_e4_test_001`
- Epic create: ✅ `e4_smoke_epic`
- List endpoints: ✅ After `_list_response()` fix

## Remaining Work
- Fix syntax errors in `pmorg_client.py` (3 stray empty `def get_task` stubs)
- Re-run smoke test to confirm clean pass
- Migrate existing Dallas scripts from SQLite to API client
- Backfill Dallas local DB into controller DB

## Files Modified/Created
| File | Action | Purpose |
|------|--------|---------|
| `~/.hermes/scripts/pmorg_client.py` | Created | API client library |
| `~/.hermes/config.yaml` | Patched | Added `pmorg:` block |
| `~/.hermes/.env` | Patched | Added `PMORG_API_KEY`, `PMORG_AGENT_ID` |
