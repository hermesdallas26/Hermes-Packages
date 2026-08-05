---
type: Reference
title: E4 Phase2C Orchestrator Migration 2026 07 01
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-12T13:04:31Z
node: hermes-dallas
okf_version: "0.1"
---

# E4 Phase 2C — Orchestrator API Migration (2026-07-01)

## Goal
Migrate `pmorg_orchestrator.py` project creation from local SQLite writes to controller API-first, with local DB as offline mirror. This completes the PMOrg write-path migration (Phase 2B already migrated the read-path cron jobs).

## Files Modified

### `pmorg/agents/pm_planner.py`
- Imports `PMOrgClient` from `~/.hermes/scripts/pmorg_client.py`
- `PMPlannerAgent.__init__()` accepts `use_api=True`, auto-instantiates `PMOrgClient.from_config()`
- `create_project()` — API-first: POSTs to `/api/v1/pmorgan/projects`, then always writes local DB
- `create_epics_from_pattern()` — API-first: POSTs each epic to controller, then batches to local DB
- 409 Conflict (already exists) accepted silently for epics

### `pmorg/pmorg_orchestrator.py`
- `__init__()` passes `use_api=True` to `PMPlannerAgent`
- Updated docstring to flag Phase 2C migration

## Schema Fix Applied

**Problem:** `pm_planner.py` referenced `metadata` column on `pm_projects`. `research.db` lacked it.
```
sqlite3.OperationalError: table pm_projects has no column named metadata
```

**Fix:**
```sql
ALTER TABLE pm_projects ADD COLUMN metadata TEXT;
```

## E2E Validation

Test project created via orchestrator:
- Controller API: Project + 8 epics confirmed via `pmorg_client`
- Local DB: Same project + 8 epics in `research.db`
- Dependency map: `pm_coordinator` read from local DB, returned 7 dependencies
- Test artifacts cleaned from both controller and local DB

## Dependency / Impact Findings

### `sync_to_briefing_db()` — Data Regression Risk
- Reads from `~/.hermes/pmorg.db` (deprecated, stale)
- Pushes into `~/.hermes/research_council/research.db`
- **Risk:** Could overwrite fresh controller-synced data with stale `pmorg.db` rows
- **Action:** Deprecate / make no-op. Daily sync already handled by API-backed cron.

### `pmorg_enforced_workflow.py` — Shadow Orchestrator
- "Drop-in replacement" for `pmorg_orchestrator.py`
- Uses SQLite directly, NOT API-aware
- If user switches to enforced workflow, API migration is bypassed
- **Action:** Needs same `PMPlannerAgent(use_api=True)` treatment before use

### `pmorg_briefing.py` / `pmorg_briefing_wrapper.py`
- Reads only from `research.db` (local mirror)
- **Impact:** None. Stays intact.

### Legacy Cron Artifacts
- Old `~/.hermes/cron/output/` files contain: `o.sync_all_projects()`
- This method **never existed** — crons were erroring silently for months
- Current crontab has NO `pmorg_orchestrator` entries (cleaned in prior session)

## Commands Used

```bash
# Verify schema
cd ~/.hermes/pmorg/agents && python3 -m py_compile pm_planner.py

# Test planner API integration
python3 -c "from pm_planner import PMPlannerAgent; a = PMPlannerAgent(use_api=True); print(a.api_client.api_url)"

# Create test project via orchestrator
python3 -c "from pmorg_orchestrator import PMOrgOrchestrator; o = PMOrgOrchestrator(use_api=True); o.create_project('Test', 'desc', 'technical', use_wiki_context=False)"

# Verify on controller
python3 -c "from pmorg_client import PMOrgClient; c = PMOrgClient.from_config(); print(c.get_project('proj_xxx'))"

# Add missing metadata column
sqlite3 ~/.hermes/research_council/research.db "ALTER TABLE pm_projects ADD COLUMN metadata TEXT;"
```
