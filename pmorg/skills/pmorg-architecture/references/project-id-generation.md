---
type: Reference
title: Project Id Generation
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-15T13:06:44Z
node: hermes-dallas
okf_version: "0.1"
---

# Server-Side Project ID Generation

Captured 2026-07-14 during proj_the_map_001 session.

## New Format: PROJ-YYYY-MM-DD-XXXX

The controller's `create_project` API endpoint (`pmorg_api.py`) now generates
project IDs server-side when the caller does not provide a `project_id`.

### The `generate_project_id()` Function

```python
def generate_project_id(db) -> str:
    today = datetime.utcnow().strftime("%Y-%m-%d")
    prefix = f"PROJ-{today}-"
    pattern = f"{prefix}%"
    row = db.execute(
        "SELECT project_id FROM pm_projects WHERE project_id LIKE ? ORDER BY project_id DESC LIMIT 1",
        (pattern,)
    ).fetchone()
    if row:
        m = re.search(r"(\d{4})$", row["project_id"])
        if m:
            seq = int(m.group(1)) + 1
        else:
            seq = 1
    else:
        seq = 1
    return f"{prefix}{seq:04d}"
```

## Three Code Paths That Create Projects

1. **`pmorg_enforced_workflow.py`** (line 81) — calls API without `project_id`,
   uses server-returned ID for local DB. Falls back to `proj_{uuid[:8]}` if offline.
2. **`aiops_integration.py`** (line 127) — tries API first, falls back to
   `aiops-{uuid[:8]}` if offline.
3. **Direct API call** — caller omits `project_id` for server generation, or
   includes it for backward compat.

## Files Changed

| File | Location | Change |
|---|---|---|
| `pmorg_api.py` | Controller | Added `generate_project_id(db)` + `import re` |
| `pmorg_client.py` | Dallas + Controller | `project_id` parameter optional (default `None`) |
| `pmorg_enforced_workflow.py` | Dallas only | Uses API-returned ID, falls back to `proj_{uuid[:8]}` |
| `aiops_integration.py` | Dallas only | Tries API first, falls back to `aiops-{uuid[:8]}` |
| `memory_sync.py` | Dallas only | Filename routing: `startswith('proj_') or startswith('PROJ-')` |
| `the-map_bridge.py` | Dallas only | Regex matches `PROJ-\d{4}-\d{2}-\d{2}-\d{4}` + legacy `proj_` |

## Key Decisions

- **Existing 41 projects were NOT renamed** — new format applies to new projects only
- **Two ID formats coexist indefinitely** — legacy `proj_*` and new `PROJ-*`
- **Sequential counter is server-side only** — prevents race conditions when
  multiple agents create projects simultaneously
- **Backward compat preserved** — explicit `project_id` in API request body
  is still accepted and used as-is

## Bug Found and Fixed

`pmorg_api.py` was missing `import re`. The first call to `generate_project_id()`
worked because no existing `PROJ-` rows existed (the `if row:` branch was skipped,
so `re.search()` was never called). The second call found the first row and hit
`NameError: name 're' is not defined`. Fixed by adding `import re` to file imports.

**Generalizable lesson:** When a function works on first call but fails on second,
check whether the first call skips a code path that uses a dependency.
