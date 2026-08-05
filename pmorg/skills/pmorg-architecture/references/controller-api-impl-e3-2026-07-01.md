---
type: Reference
title: Controller API Impl E3 2026 07 01
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-12T13:04:31Z
node: hermes-dallas
okf_version: "0.1"
---

# Controller API E3 Build Session — 2026-07-01

Session transcript and practical techniques for deploying PMOrg CRUD routers on the controller FastAPI app without disrupting existing dashboard functionality.

## Architecture Before E3

The controller (`161.35.120.171`) ran a single FastAPI app (`main.py`) on port 8443 with:
- Google OAuth 2.0 (`/login`, `/auth/callback`, `/logout`) on all browser-facing routes
- Dashboard HTML routes (`/`, `/pipeline`, `/reports/*`) protected by `require_auth`
- Health endpoint (`/health`) unauthenticated
- No PMOrg endpoints, no API key auth, no agent registry

The `research.db` had `pm_projects`, `pm_epics`, `pm_tasks` from Dallas schema migration, plus new E2-designed tables (`pm_agents`, `pm_audit_log`, `pm_assignments`) — but ALL empty.

## What Was Built

### `pmorg_api.py` (isolated router file)

A separate `pmorg_api.py` file with two `APIRouter` instances to avoid touching existing `main.py` body:

```python
pmorg_router = APIRouter(prefix="/api/v1/pmorgan")
agents_router = APIRouter(prefix="/api/v1/agents")
```

Endpoints added (E2 design spec implementation):
- **Projects**: GET list, POST create, GET single, PUT update, DELETE
- **Epics**: GET list (by project), POST create, GET single (patched later), PUT update, DELETE
- **Tasks**: GET list (by epic), POST create, GET single (patched later), PUT update, DELETE
- **Assignments**: GET list, POST create
- **Agents**: GET list, POST register, POST heartbeat
- **Audit**: `audit_log()` helper writes to `pm_audit_log` per E2 spec

Design decision: Used `Dict[str, Any] = Body(...)` instead of Pydantic models to avoid FastAPI schema registration complexity on the controller's existing setup. The endpoints validate fields manually (allowed field whitelist per resource type) and return standard HTTP status codes.

### `main.py` changes (minimal surgical insertion)

Four insertions only:
1. `import sqlite3` (after `import uvicorn`)
2. `PMORG_API_KEY = os.environ.get("PMORG_API_KEY", "")` (after `ALLOWED_EMAIL`)
3. `require_api_key` dependency function (after `require_auth`)
4. Router imports + mounts + audit middleware (before `if __name__ == "__main__":`)

Critical detail: Routers were NOT initially mounted with `dependencies=[Depends(require_api_key)]`. When first deployed, all PMOrg endpoints were public — `GET /api/v1/agents/` returned 200 with no key. The fix was adding `dependencies=[Depends(require_api_key)]` to both `app.include_router()` calls.

## Practical Techniques

### SSH File Transfer — Base64 Pipe (avoids quoting hell)

Problem: Commands with nested quotes, `$(...)`, and Python one-liners fail via SSH due to bash escaping. SCP also has issues with SSH agent state.

Solution: Base64-encode files locally, pipe through SSH to decode on remote.

```python
import subprocess, base64

local_file = "/tmp/pmorg_api.py"
remote_path = "/home/hermes-dallas/.hermes/dashboard/pmorg_api.py"
host = "hermes-dallas@161.35.120.171"
key = "/home/cleonard23/.ssh/agent-lab-controller"

with open(local_file, "rb") as f:
    b64 = base64.b64encode(f.read()).decode()

cmd = ["ssh", "-i", key, host, f"echo {b64} | base64 -d > {remote_path}"]
subprocess.run(cmd, timeout=30)
```

For scripts with newlines, same pattern works — base64 handles all binary content regardless of quotes.

### Environment Variable Inheritance — `nohup` Does Not See `.env`

Problem: `PMORG_API_KEY` was written to `~/.hermes/.env`, but uvicorn started via `nohup` returned 401 on valid keys.

Root cause: `nohup` does not source `.env`. The shell variable set via `source ~/.hermes/.env` is in the SSH session's shell, but `nohup uvicorn ...` spawns a new process tree that does not inherit it.

Verification:
```bash
cat /proc/$(pgrep -f 'main:app')/environ | tr '\0' '\n' | grep PMORG
# Without explicit export: returns NOTHING (empty)
```

Fix — inline export in the start command:
```bash
cd ~/.hermes/dashboard && . venv/bin/activate && \
  export PMORG_API_KEY=$(grep '^PMORG_API_KEY=' ~/.hermes/.env | cut -d= -f2-) && \
  nohup uvicorn main:app --host 0.0.0.0 --port 8443 \
    --ssl-keyfile ssl.key --ssl-certfile ssl.crt \
    </dev/null >/tmp/uvicorn.log 2>&1 &
```

For systemd units, use `EnvironmentFile=/home/hermes-dallas/.hermes/.env` instead.

### Process Discovery — `/proc/*/cmdline` over `pgrep`

Problem: `pgrep -f 'main:app'` returned no output on the controller despite uvicorn running.

Root cause: The controller's minimal environment may not have `pgrep` in PATH, or the binary search pattern does not match.

Fix — Python script walking `/proc`:
```python
import os
for pid in os.listdir("/proc"):
    if not pid.isdigit():
        continue
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            cmd = f.read().decode(errors="ignore")
        if "main:app" in cmd or "uvicorn" in cmd:
            print(f"PID={pid} CMD={cmd[:200]}")
    except Exception:
        pass
```

### Process Kill + Restart Sequence

Sequence that worked reliably:
1. Kill all uvicorn processes: `pkill -f 'main:app'`
2. Wait 2 seconds
3. Verify port down: `ss -tlnp | grep 8443 || echo DOWN`
4. Start with explicit env export + `/dev/null` stdin + `nohup`
5. Wait 2 seconds
6. Verify port up: `ss -tlnp | grep 8443`
7. Verify env set: `cat /proc/$(pgrep -f 'main:app')/environ | grep PMORG`

### Auth Configuration Gotcha

Initial deployment: routers mounted with `app.include_router(pmorg_router)` (no dependencies). Result: all endpoints were public.

Fix:
```python
app.include_router(pmorg_router, dependencies=[Depends(require_api_key)])
app.include_router(agents_router, dependencies=[Depends(require_api_key)])
```

### Missing GET Endpoints Discovered During Testing

The E2 design spec did not include `GET /epics/{epic_id}` or `GET /tasks/{task_id}`. These were discovered missing when smoke-testing single-resource fetches (returned 405 Method Not Allowed).

Added inline to `pmorg_api.py`:
```python
@pmorg_router.get("/epics/{epic_id}")
def get_epic(epic_id: str): ...

@pmorg_router.get("/tasks/{task_id}")
def get_task(task_id: str): ...
```

Lesson: Always include single-resource GET endpoints even if the design spec omits them. The pattern is standard CRUD expectation.

## Smoke Test Checklist

| Test | Expected | Actual |
|---|---|---|
| No API key | 401 | ✅ |
| Wrong API key | 401 | ✅ |
| Correct key + list agents | 200 | ✅ |
| Create project | 200 | ✅ |
| Duplicate project | 409 | ✅ |
| FK failure (fake project for assignment) | 404 | ✅ |
| Audit log entries created | >0 | ✅ (23 entries) |

## Controller Files Changed

| File | Action |
|---|---|
| `main.py` | Patched (4 insertions, auth fix) |
| `main.py.e3-backup.*` | Created before patching |
| `pmorg_api.py` | Created (460 lines, later patched to add GET endpoints) |
| `~/.hermes/.env` | Added `PMORG_API_KEY` |

## Key Decisions Recorded

- **Router isolation**: PMOrg routes live in `pmorg_api.py`, not inline in `main.py`
- **No Pydantic models**: Manual field validation for simplicity
- **Audit logging per operation**: Every POST/PUT/DELETE writes to `pm_audit_log`
- **Auth on router mount**: `dependencies=[Depends(require_api_key)]` at `include_router` time
- **SQLite direct**: Controller reads/writes local SQLite directly (no pooling)

## E4 Unlocks

With E3 complete, E4 can proceed:
- [ ] Write `pmorg_client.py` (client library for agents)
- [ ] Install on Dallas: `~/.hermes/scripts/pmorg_client.py`
- [ ] Add `pmorg` block to Dallas `config.yaml`
- [ ] Migrate highest-priority scripts from local SQLite to API calls
- [ ] Onboard Hermes-SI (register agent, configure client, migrate scripts)
