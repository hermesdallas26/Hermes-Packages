---
type: Reference
title: Assignment API And Id Consistency
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-16T13:00:06Z
node: hermes-dallas
okf_version: "0.1"
---

# PMOrg Assignment API v2 & Project ID Consistency

## Assignment API v2 (2026-07-15)

The `POST /api/v1/pmorgan/assignments` endpoint was rewritten to support three assignment types:

- **Project-level:** `{agent_id, project_id}` — agent assigned to entire project
- **Epic-level:** `{agent_id, project_id, epic_id}` — agent assigned to a specific epic within a project
- **Parking-lot-level:** `{agent_id, parking_lot_id}` — agent assigned to a parking lot item (research, task) without promoting it to a project first. Uses sentinel `project_id = "_parking_lot_"` because the column is NOT NULL.

The `GET /api/v1/pmorgan/assignments` endpoint now accepts 4 optional query params: `project_id`, `agent_id`, `epic_id`, `parking_lot_id`. Use these to query "what's assigned to hermes-si?" or "who's working on epic_ypl_02?".

### `pm_assignments` schema (v2)

Added `epic_id TEXT` and `parking_lot_id TEXT` columns. Duplicate prevention checks the full scope (agent + project + epic + parking_lot_id).

## POST Endpoints Ignore Status and Priority (2026-07-15)

Both `POST /projects` and `POST /projects/{pid}/epics` always set status to `proposed` and `backlog` respectively, regardless of what you send in the request body. To set a different status (e.g., `active`, `in_progress`, `completed`) or priority (e.g., `P1`-`P4`), you MUST make a follow-up `PUT` call after POST:

```bash
# Create → defaults to "proposed"
curl -X POST .../api/v1/pmorgan/projects -d '{"project_name":"...","status":"active","priority":"P2"}'
# Returns {"project_id":"PROJ-2026-07-15-0001", "status":"proposed"}  ← status ignored!

# Must follow up with PUT to set the real status
curl -X PUT .../api/v1/pmorgan/projects/PROJ-2026-07-15-0001 -d '{"status":"active","priority":"P2"}'
```

Same pattern for epics: POST creates as `backlog`, then PUT to set `completed`, `in_progress`, etc.

## Project Priority Field (2026-07-15)

`pm_projects` now has a `priority TEXT` column (P1-P4). Set via `PUT /projects/{pid}` with `{"priority":"P2"}`. The `priority` field is in the allowed update fields list. Default is NULL — set it explicitly after project creation.

## epic_count Does Not Auto-Update (2026-07-15)

The `pm_projects.epic_count` column is a static integer that is NOT automatically maintained by the PMOrg API. When epics are added via `POST /projects/{pid}/epics`, the `epic_count` on the parent project remains unchanged (typically 0).

**Fix:** After creating epics, manually update the count via direct SQL on the controller:

```bash
ssh controller 'sqlite3 ~/.hermes/research_council/research.db \
  "UPDATE pm_projects SET epic_count = (SELECT COUNT(*) FROM pm_epics WHERE project_id = \"<PID>\") WHERE project_id = \"<PID>\";"'
```

This must be done after every batch of epic additions or removals. The Map dashboard and pipeline bridge read `epic_count` directly — if it's stale (0 when 7 epics exist), The Map shows incorrect data.

## API Key Sharing: Safe for Multiple Agents (2026-07-16)

The PMOrg API uses a single env-var string comparison for authentication (`key != PMORG_API_KEY`). There is:

- **No rate limiting** — no per-key or per-IP throttling
- **No key-level locking** — the key is compared, not tracked per-client
- **No concurrent session tracking** — multiple agents can use the same key simultaneously
- **No DB lookup** — the key is a single env var on the controller, not a database record

Multiple agents (dashboard, coordinator, DevOrg pipeline) sharing the same `PMORG_API_KEY` will not cause locking, contention, or errors. The only theoretical risk is SQLite file-level locking on simultaneous writes, but writes are fast and infrequent enough that this is not a practical concern.

**Recommendation:** Reuse the existing `PMORG_API_KEY` for the coordinator. A separate `PMORG_COORDINATOR_API_KEY` is a security best practice for when key-level scope enforcement exists, but the API doesn't have that yet. Adding a second key just means another env var with the same permissions.

## Project ID Consistency Sweep (2026-07-15)

When a project ID is corrected (e.g., hand-written `proj_proj_coord_001` replaced with API-generated `PROJ-2026-07-15-0001`), all references must be swept.

### Files to update:
- Parking lot markdown: `PARK-*.md` frontmatter `status:` field
- Parking lot index: `parking-lot-index.md`
- Dashboard data: `pipeline.json`, `the-map.json` (both `~/.hermes/dashboard/data/` and `~/.hermes/aiops/dashboard/data/` copies)
- Project workspace: `DECISIONS.md`, all `discovery/*.md`, `design/*.md`, `runbooks/*.md`, `SKILL.md`, `DEPLOYMENT.md`
- Skill reference files: any `references/*.md` that cite the project ID as a precedent
- `handoff.md`

### DO NOT modify historical/append-only files:
- `cron/output/*.md` (job logs)
- `state/rich_sent_index.json` (message delivery index)

These accurately reflect what was sent at that point in time — modifying them falsifies the audit trail.

### Workflow:
1. Use `search_files` to find all references to the old ID
2. `sed -i 's/old_id/new_id/g'` on each file (excluding historical files)
3. Verify with a second `search_files` — only historical files should remain
4. Re-run `pipeline_bridge.py` and `the-map_bridge.py` to regenerate dashboard data
5. SCP updated JSON to controller
