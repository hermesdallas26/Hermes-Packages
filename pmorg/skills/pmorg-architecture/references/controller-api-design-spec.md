---
type: technical-spec
version: 0.1
project: proj_agent_orchestration_001
phase: E2-design
scope: pmorg-controller-api
---

# PMOrg Controller API — Concrete Design Spec (E2)

**Source:** `proj_agent_orchestration_001` E2 design (2026-07-01)
**Status:** Design complete, implementation in E3

## Two-Track Authentication

The controller's FastAPI app has two coexisting auth tracks:

| Track | Auth Method | Routes | Purpose |
|---|---|---|---|
| Browser (existing) | Google OAuth 2.0 | `/pipeline`, `/`, `/reports/*`, `/api/data`, `/api/pipeline` | Chad's dashboard access |
| Agent API (new) | `X-API-Key` header | `/api/v1/pmorgan/*`, `/api/v1/agents/*` | Agent-to-controller PMOrg operations |

```python
API_KEY = os.environ.get("PMORG_API_KEY", "")

async def require_api_key(request: Request):
    key = request.headers.get("X-API-Key", "")
    if not key or key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
    return {"agent_id": request.headers.get("X-Agent-Id", "unknown")}
```

## New Database Tables

In addition to the existing `pm_projects`, `pm_epics`, `pm_tasks` tables:

```sql
CREATE TABLE IF NOT EXISTS pm_agents (
    agent_id TEXT PRIMARY KEY,
    node_name TEXT NOT NULL,
    ip_address TEXT,
    capabilities TEXT,          -- JSON array: ["python","browser","terminal"]
    skills_installed TEXT,      -- JSON array of skill names
    last_heartbeat TIMESTAMP,
    status TEXT DEFAULT 'offline',  -- online, offline, degraded
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pm_audit_log (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id TEXT NOT NULL,
    action TEXT NOT NULL,       -- create, update, delete
    table_name TEXT NOT NULL,
    record_id TEXT,
    before_value TEXT,          -- JSON
    after_value TEXT,           -- JSON
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pm_assignments (
    assignment_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    repo_url TEXT,              -- per-agent GitHub repo
    assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status TEXT DEFAULT 'active',  -- active, completed, revoked
    FOREIGN KEY (project_id) REFERENCES pm_projects(project_id),
    FOREIGN KEY (agent_id) REFERENCES pm_agents(agent_id)
);
```

## Endpoint Catalog

### Projects
- `GET /api/v1/pmorgan/projects` — list (optional `?status=active` filter)
- `POST /api/v1/pmorgan/projects` — create
- `GET /api/v1/pmorgan/projects/{id}` — get single
- `PUT /api/v1/pmorgan/projects/{id}` — update (fields: project_name, pattern_type, description, status, start_date, target_date, actual_end_date, linear_project_key, github_project_id, **priority**)
- `DELETE /api/v1/pmorgan/projects/{id}` — delete

### Epics
- `GET /api/v1/pmorgan/projects/{id}/epics` — list for project
- `POST /api/v1/pmorgan/projects/{id}/epics` — create
- `PUT /api/v1/pmorgan/epics/{id}` — update
- `DELETE /api/v1/pmorgan/epics/{id}` — delete

### Tasks
- `GET /api/v1/pmorgan/epics/{id}/tasks` — list for epic
- `POST /api/v1/pmorgan/epics/{id}/tasks` — create
- `PUT /api/v1/pmorgan/tasks/{id}` — update
- `DELETE /api/v1/pmorgan/tasks/{id}` — delete

### Agents
- `GET /api/v1/agents` — list registered agents
- `POST /api/v1/agents` — register new agent
- `POST /api/v1/agents/{id}/heartbeat` — agent heartbeat

### Assignments
- `GET /api/v1/pmorgan/assignments` — list (optional filters: `?project_id=`, `?agent_id=`, `?epic_id=`, `?parking_lot_id=`)
- `POST /api/v1/pmorgan/assignments` — assign agent to project, epic, or parking lot item

**Three assignment scopes (POST body):**
1. **Project-level:** `{agent_id, project_id}` — agent assigned to entire project (original behavior)
2. **Epic-level:** `{agent_id, project_id, epic_id}` — agent assigned to specific epic within a project
3. **Parking lot-level:** `{agent_id, parking_lot_id}` — agent assigned to a parking lot item without promoting to a project (e.g., research tickets, tasks)

Required: `agent_id` + at least one of (`project_id`, `epic_id`, `parking_lot_id`).
Duplicate prevention checks against the correct target scope.
For parking-lot-only assignments, `project_id` is set to `"_parking_lot_"` sentinel internally (schema has NOT NULL on project_id).

## Client Library (`pmorg_client.py`)

```python
import requests
import yaml
from pathlib import Path

class PMOrgClient:
    def __init__(self, api_url: str, api_key: str, agent_id: str):
        self.api_url = api_url.rstrip("/")
        self.api_key = api_key
        self.agent_id = agent_id
        self.session = requests.Session()
        self.session.headers.update({
            "X-API-Key": api_key,
            "X-Agent-Id": agent_id,
            "Content-Type": "application/json",
        })

    @classmethod
    def from_config(cls, config_path: str = None):
        path = Path(config_path or Path.home() / ".hermes/config.yaml")
        config = yaml.safe_load(path.read_text())
        pmorg = config.get("pmorg", {})
        return cls(
            api_url=pmorg["api_url"],
            api_key=pmorg["api_key"],
            agent_id=pmorg["agent_id"],
        )

    def list_projects(self, status: str = None) -> list:
        params = {"status": status} if status else {}
        r = self.session.get(f"{self.api_url}/projects", params=params)
        r.raise_for_status()
        return r.json()

    def create_project(self, project_id, project_name, pattern_type="technical", description=None):
        r = self.session.post(f"{self.api_url}/projects", json={
            "project_id": project_id,
            "project_name": project_name,
            "pattern_type": pattern_type,
            "description": description,
        })
        r.raise_for_status()
        return r.json()

    def update_project(self, project_id, **fields):
        r = self.session.put(f"{self.api_url}/projects/{project_id}", json=fields)
        r.raise_for_status()
        return r.json()

    def list_epics(self, project_id):
        r = self.session.get(f"{self.api_url}/projects/{project_id}/epics")
        r.raise_for_status()
        return r.json()

    def create_epic(self, project_id, epic_id, epic_name, pattern_stage=None, assigned_council=None, notes=None):
        r = self.session.post(f"{self.api_url}/projects/{project_id}/epics", json={
            "epic_id": epic_id,
            "epic_name": epic_name,
            "pattern_stage": pattern_stage,
            "assigned_council": assigned_council,
            "notes": notes,
        })
        r.raise_for_status()
        return r.json()

    def update_epic(self, epic_id, **fields):
        r = self.session.put(f"{self.api_url}/epics/{epic_id}", json=fields)
        r.raise_for_status()
        return r.json()

    def list_tasks(self, epic_id):
        r = self.session.get(f"{self.api_url}/epics/{epic_id}/tasks")
        r.raise_for_status()
        return r.json()

    def create_task(self, epic_id, task_id, task_name, agent_tag=None, notes=None):
        r = self.session.post(f"{self.api_url}/epics/{epic_id}/tasks", json={
            "task_id": task_id,
            "task_name": task_name,
            "agent_tag": agent_tag,
            "notes": notes,
        })
        r.raise_for_status()
        return r.json()

    def update_task(self, task_id, **fields):
        r = self.session.put(f"{self.api_url}/tasks/{task_id}", json=fields)
        r.raise_for_status()
        return r.json()

    def heartbeat(self, status="online", capabilities=None, skills_count=None):
        r = self.session.post(f"{self.api_url}/agents/{self.agent_id}/heartbeat", json={
            "status": status,
            "capabilities": capabilities or [],
            "skills_count": skills_count,
        })
        r.raise_for_status()
        return r.json()

    def list_assignments(self, project_id=None):
        params = {"project_id": project_id} if project_id else {}
        r = self.session.get(f"{self.api_url}/assignments", params=params)
        r.raise_for_status()
        return r.json()

    def assign_project(self, project_id, agent_id, repo_url=None):
        r = self.session.post(f"{self.api_url}/assignments", json={
            "project_id": project_id,
            "agent_id": agent_id,
            "repo_url": repo_url,
        })
        r.raise_for_status()
        return r.json()
```

## Config.yaml (Per Agent)

```yaml
pmorg:
  enabled: true
  api_url: "https://161-35-120-171.nip.io:8443/api/v1/pmorgan"
  api_key: "<shared-secret-from-env>"
  agent_id: "hermes-dallas"    # or "hermes-si"
  timeout: 30
```

The `api_key` is stored in `.env` on each node and referenced via `os.environ.get("PMORG_API_KEY")`.

## Error Handling

- `200` — Success
- `201` — Created
- `400` — Bad request (validation error)
- `401` — Unauthorized (missing/invalid API key)
- `404` — Not found
- `409` — Conflict (duplicate ID)
- `500` — Internal server error

## Audit Logging

Every write operation (POST, PUT, DELETE) creates a `pm_audit_log` row recording agent_id, action, table_name, record_id, before_value (JSON), after_value (JSON). Enables multi-agent conflict resolution and compliance tracking.
