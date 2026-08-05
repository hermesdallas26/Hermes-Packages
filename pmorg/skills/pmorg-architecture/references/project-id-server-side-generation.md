---
type: Reference
title: Project Id Server Side Generation
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-15T13:06:44Z
node: hermes-dallas
okf_version: "0.1"
---

# Server-Side Project ID Generation

Implemented 2026-07-14 during proj_the_map_001 session.

## Change

The controller's `create_project` API endpoint (`pmorg_api.py`) now generates
project IDs server-side in the format `PROJ-YYYY-MM-DD-XXXX` (sequential per
day) when the caller does not provide a `project_id` in the request body.

The `generate_project_id(db)` function queries for the max sequence for today's
date and increments by 1.

## Client-Side Changes

| File | Change |
|---|---|
| `pmorg_client.py` | `create_project()` — `project_id` now optional (default `None`). Only includes in body if provided. |
| `pmorg_enforced_workflow.py` | No longer generates `proj_{uuid[:8]}` locally. Calls API without `project_id`, uses server-returned ID. Falls back to old format if API offline. |
| `aiops_integration.py` | Tries API first. Falls back to `aiops-{uuid[:8]}` if API unavailable. |
| `memory_sync.py` | Filename routing: `project_id.startswith('proj_') or project_id.startswith('PROJ-')` |

## Bug — RESOLVED (2026-07-14)

The second sequential ID creation failed with Internal Server Error. The first
ID (`PROJ-2026-07-14-0001`) succeeded but the second call failed.

**Root cause:** Missing `import re` in `pmorg_api.py`. The `generate_project_id()`
function uses `re.search(r'(\d{4})$', row["project_id"])` to extract the sequence
number from the existing ID. On the first call, there are no existing `PROJ-` rows
for today, so the `if row:` branch is not taken and `re.search()` is never called.
On the second call, the first row exists, the `if row:` branch executes, and the
missing `import re` triggers `NameError: name 're' is not defined`.

**Fix:** Added `import re` to the top-level imports in `pmorg_api.py`.

**Pattern:** When a function works on first invocation but fails on the second,
check whether the first call takes a code path that skips a dependency. The
conditional `if row:` branch was false on the first call (no existing rows) so
`re.search()` was never reached. The missing import only manifested on the
second call when the condition was true.

**Verified:** Sequential generation now works correctly (0001, 0002, 0003, 0004
all created and deleted during testing).

## Details

See `the-map-dashboard` skill → `references/project-id-server-side-generation.md`
for the full implementation log, test results, and cleanup commands.
