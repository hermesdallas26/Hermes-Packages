---
type: Reference
title: Project Id Naming Convention
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-16T13:00:06Z
node: hermes-dallas
okf_version: "0.1"
---

# Project ID Naming Convention & Promotion Pitfall

## The Convention

Project IDs in PMOrg use the format `PROJ-YYYY-MM-DD-XXXX` where:
- `YYYY-MM-DD` is the creation date (UTC)
- `XXXX` is a zero-padded sequential counter for that date (0001, 0002, ...)

The `generate_project_id()` function in `pmorg_api.py` auto-generates these IDs server-side when `project_id` is NOT provided in the POST body.

## The Pitfall

**Never hand-write project IDs in parking lot files or code.** Always create the project via the API and use the returned ID.

If a parking lot item's status field references a project ID that doesn't match this convention (e.g., `PROJ-2026-07-15-0001`), that ID was hand-written and the project likely doesn't exist in the database. The Map bridge and pipeline bridge only show projects that exist in `pm_projects` — phantom IDs in parking lot markdown are invisible to all dashboards.

## Correct Promotion Workflow

When promoting a parking lot item to a PMOrg project:

1. **Create the project via API** — do NOT specify `project_id`:
   ```bash
   curl -X POST -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
     -d '{"project_name": "...", "status": "active", "priority": "P2"}' \
     "https://controller:8443/api/v1/pmorgan/projects"
   # Returns: {"project_id": "PROJ-2026-07-15-0001", ...}
   ```

2. **Update the parking lot markdown** — set `status:` to reference the API-returned ID:
   ```yaml
   status: "Executing (Stage 3 — PROJ-2026-07-15-0001)"
   ```

3. **Update `parking-lot-index.md`** with the same ID in the status line.

4. **Re-run the bridges** to sync data:
   ```bash
   cd ~/.hermes/aiops/dashboard
   python3 pipeline_bridge.py
   python3 the-map_bridge.py
   ```

5. **Verify** the project appears on The Map:
   ```bash
   python3 -c "import json; data=json.load(open('~/.hermes/dashboard/data/the-map.json')); print([p['id'] for p in data.get('projects',[]) if 'PROJ-2026' in p.get('id','')])"
   ```

## Historical Context

Older projects use ad-hoc naming (`proj_<slug>_001`, `aiops-<uuid[:8]>`, etc.) because they were created before the `generate_project_id()` function existed. These are grandfathered in — do NOT rename them. New projects MUST use the server-side generated `PROJ-YYYY-MM-DD-XXXX` format.

## Incident: 2026-07-15

PARK-2026-15-07-0001 (Project Coordinator Subagent) had its status set to `"Executing (Stage 3 — PROJ-2026-07-15-0001)"` but `PROJ-2026-07-15-0001` was never created in the PMOrg database. The project didn't appear on The Map or in the pipeline dashboard. Fix: created the project via API (which generated `PROJ-2026-07-15-0001`), updated the parking lot markdown and index, re-ran the bridges.
