---
type: Reference
title: Remote Worker Assignment Workflow
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-12T13:04:31Z
node: hermes-dallas
okf_version: "0.1"
---

# PMOrg Remote Worker Assignment Workflow

End-to-end flow for assigning work to a remote Hermes node (e.g., hermes-si) via the PMOrg API.

## Architecture

```
Dallas (orchestrator)          Controller (PMOrg API)          SI (worker)
       |                                |                            |
       |--- POST /projects ------------>|                            |
       |--- POST /epics --------------->|                            |
       |--- POST /assignments --------->|                            |
       |                                |                            |
       |                                |<--- GET /assignments ------|
       |                                |     (every 15 min cron)    |
       |                                |--- return filtered -------->|
       |                                |                            |
       |                                |<--- PATCH /epics/{id} ------|
       |                                |     (status: in_progress)  |
       |                                |                            |
       |                                |                    [handler executes]
       |                                |                            |
       |                                |<--- PATCH /epics/{id} ------|
       |                                |     (status: completed)    |
       |                                |                            |
       |                                |                    [Telegram notify]
```

## Creating Assignments (Orchestrator Side)

Use the PMOrg REST API on the controller (`https://161-35-120-171.nip.io:8443`):

### 1. Create Project
```bash
curl -sk -X POST -H "X-API-Key: $KEY" -H "X-Agent-Id: hermes-dallas" \
  -H "Content-Type: application/json" \
  -d '{"project_id":"proj_xxx_001","name":"...","status":"active","priority":"P3","assigned_council":"research"}' \
  https://<controller>/api/v1/pmorgan/projects
```

### 2. Create Epic
```bash
curl -sk -X POST -H "X-API-Key: $KEY" -H "X-Agent-Id: hermes-dallas" \
  -H "Content-Type: application/json" \
  -d '{"epic_id":"e1_xxx","project_id":"proj_xxx_001","epic_name":"...","pattern_stage":"E1","status":"backlog","assigned_council":"research","notes":"..."}' \
  https://<controller>/api/v1/pmorgan/epics
```

### 3. Create Assignment
```bash
curl -sk -X POST -H "X-API-Key: $KEY" -H "X-Agent-Id: hermes-dallas" \
  -H "Content-Type: application/json" \
  -d '{"agent_id":"hermes-si","project_id":"proj_xxx_001","repo_url":"...","status":"active"}' \
  https://<controller>/api/v1/pmorgan/assignments
```

## Worker-Side: Assignment Handler Registration

The `si_assignment_worker.py` uses a `WORK_HANDLERS` dict to map project IDs to handler functions:

```python
WORK_HANDLERS: Dict[str, Callable] = {
    "proj_wc_2026_research_001": _wc_research_handler,
    "proj_minos_v040_res_001": handle_minos_research,  # custom handler
}

def _default_handler(epic, project, assignment):
    """Fallback: log only, no execution."""
    _log(f"  [DEFAULT] No handler for project={project['project_id']}")
    return True
```

### Adding a New Handler

1. Write a handler function (separate module or inline):
```python
def handle_my_research(epic: Dict, project: Dict, assignment: Dict) -> bool:
    """Returns True on success, False on failure."""
    # Read task details from epic['notes'] or project fields
    # Execute research/work
    # Save report to ~/.hermes/pmorg/work_log/
    # Return True/False
    return True
```

2. Register in `WORK_HANDLERS`:
```python
from my_research_handler import handle_my_research
WORK_HANDLERS["proj_my_research_001"] = handle_my_research
```

3. The worker automatically:
   - Transitions epic: `backlog` → `in_progress` before handler
   - Transitions epic: `in_progress` → `completed` (if handler returns True) or `failed` (if False)
   - Sends Telegram notification with results

## Worker-Side: Notification

Workers must NOT use `hermes send` (it doesn't exist as a CLI command). Use the Telegram Bot API directly:

```python
def _notify_dm(subject: str, body: str) -> bool:
    import urllib.request, json, os
    from pathlib import Path
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not token:
        env_path = Path.home() / ".hermes" / ".env"
        for line in env_path.read_text().splitlines():
            if line.startswith("TELEGRAM_BOT_TOKEN="):
                token = line.split("=", 1)[1].strip()
                break
    msg = f"**[{subject}]**\n{body}"[:4096]
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = json.dumps({"chat_id": DM_TARGET, "text": msg, "parse_mode": "Markdown"}).encode()
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=15)
        return True
    except Exception:
        return False
```

## Common Pitfalls

1. **`list_epics()` returns a plain list** — not a paginated object. Do NOT access `.items` on the return value. Use it directly: `epics = client.list_epics(project_id)`.

2. **Cron PATH** — Worker scripts running via cron don't have `~/.local/bin` in PATH. Add `PATH=...` to the crontab header and use full paths for any binary calls.

3. **`hermes send` doesn't exist** — See notification section above. Use Telegram Bot API directly.

4. **OpenRouter model names** — Always use the full provider-prefixed model name (e.g., `google/gemini-3-flash-preview`, not `z-ai/glm-4-flash`). Test with a simple curl call before embedding in a handler script.

5. **Assignment status doesn't auto-clear** — After a worker processes an assignment and marks the epic completed, the assignment remains "active" on the controller. The worker will re-process it on the next poll cycle unless the assignment status is changed to "completed" or the epic is already "completed" (worker should skip completed epics).

## Validation Checklist

| Check | How to Verify |
|-------|---------------|
| Worker can reach controller | `curl -sk -H "X-API-Key: $KEY" https://<controller>/api/v1/pmorgan/health` |
| Assignment visible to worker | `GET /api/v1/pmorgan/assignments` with `X-Agent-Id: hermes-si` shows the assignment |
| Handler registered | `grep "proj_xxx" ~/.hermes/scripts/si_assignment_worker.py` shows the mapping |
| Report saved | `ls ~/.hermes/pmorg/work_log/e*_report.*` shows output files |
| Epic status updated | `GET /api/v1/pmorgan/epics/<epic_id>` shows `status: completed` |
| Telegram notification | Check DM for completion message from the node's bot |
