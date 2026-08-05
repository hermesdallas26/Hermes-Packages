---
type: Reference
title: Stale Briefing Reconciliation
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Stale Briefing Reconciliation

## Context
Date: 2026-05-17
Trigger: User noticed old daily briefings (April 13) still showed Ziti Network Setup as "in progress" despite the work being completed during the current session. PMOrg database showed 0 active projects.

---

## Problem

Daily briefing files (`~/.hermes/briefings/pmorg_daily_YYYYMMDD.md`) are point-in-time snapshots. If PMOrg database was never updated when work completed, old briefings become the only visible record of "active work" — creating false positives and confusing stakeholders.

**Symptoms:**
- `grep "in progress" ~/.hermes/briefings/pmorg_daily_*.md` returns matches from weeks ago
- PMOrg database query shows `0 active projects`
- User asks "what about the open Ziti tasks that showed up in my briefings?"

---

## Root Cause

Briefings are generated once and never reconciled against actual project state. If a project was tracked:
1. In briefing markdown (snapshot)
2. In Research Council notifications (file-based)
3. In wiki entities (file-based)
...but NOT in PMOrg database (SQLite), then the briefing's "active" status never gets corrected.

---

## Diagnostic Commands

```bash
# 1. List all briefing files and their dates
ls -lt ~/.hermes/briefings/pmorg_daily_*.md | head -10

# 2. Find briefings mentioning active/in-progress work
grep -l "in progress\|0/\|active" ~/.hermes/briefings/pmorg_daily_*.md

# 3. Check the most recent briefing for active projects
grep -B2 -A5 "Active projects\|in_progress\|0/" ~/.hermes/briefings/pmorg_daily_$(date +%Y%m%d).md 2>/dev/null || echo "No briefing for today"

# 4. Cross-reference with PMOrg database
python3 -c "
import sqlite3
from pathlib import Path
db = Path.home() / '.hermes/pmorg.db'
conn = sqlite3.connect(str(db))
c = conn.cursor()
c.execute(\"SELECT project_id, project_name, status FROM pm_projects WHERE status != 'completed'\")
print('Active in PMOrg:', c.fetchall())
c.execute(\"SELECT project_id, project_name, status FROM pm_projects WHERE status = 'completed'\")
print('Completed in PMOrg:', len(c.fetchall()))
conn.close()
"
```

# 5. Check for file-based tracking outside PMOrg
```bash
# Research Council notifications
find ~/.hermes -name "NOTIFICATION_*.md" -newer ~/.hermes/briefings/pmorg_daily_$(date -d '7 days ago' +%Y%m%d).md 2>/dev/null

# Wiki entities with active status
find ~/.hermes/memory -name "proj_*.md" | xargs grep -l "status: in_progress\|status: active" 2>/dev/null

# DevOrg work packages
find ~/.hermes -name "DEVORG_WORK_PACKAGE.md" -newer ~/.hermes/briefings/pmorg_daily_$(date -d '7 days ago' +%Y%m%d).md 2>/dev/null
```

---

## Reconciliation Workflow

When PMOrg shows `0 active` but briefings show active work:

```
1. Identify the stale briefing date
   → grep for project name in briefing files

2. Search filesystem for project artifacts newer than the briefing
   → NOTIFICATION_*.md, memory/pm/entities/proj_*.md, work packages

3. Assess actual state:
   a. If artifacts show work is DONE → retroactive import to PMOrg
   b. If PMOrg already has project as completed → briefing was stale, archive it
   c. If work is genuinely in progress → update PMOrg with current state

4. Mark complete across ALL tracking systems:
   - PMOrg database: UPDATE ... SET status='completed', completed_date=NOW
   - Wiki entities: update frontmatter `status: completed`
   - Research Council notifications: update header Status field
   - Briefings: archive old ones, regenerate new snapshot if needed

5. Verify: re-run diagnostic commands, confirm 0 discrepancies
```

---

## Real-World Example (2026-05-17)

**Discrepancy found:**
- Briefing `pmorg_daily_20260413.md`: "D2: Phase 0 - Ziti Network Setup" — 0/6 done, 1 in progress
- `RC-2026-OPZ-001.md`: Status = `IN PROGRESS`
- `pmorg.db`: Empty schema (`.schema` returned nothing)
- PM wiki entity `proj_email_sentinel_001.md`: No status field (implicitly active)

**Actual state:**
- Ziti overlay fully operational (gRPC over HTTP/2 on port 50051 verified)
- Email Sentinel deployed and running (`security-sentinel.service` active)
- AWS Sandbox Phase 3 completed weeks prior

**Actions taken:**
1. Created `pmorg.db` schema (was empty)
2. Retroactively imported 3 projects with all epics/tasks marked completed
3. Updated `RC-2026-OPZ-001.md` header: `Status: COMPLETED`
4. Updated `proj_email_sentinel_001.md` frontmatter: `status: completed`
5. Verified: PMOrg now shows `0 active projects, 0 active epics, 0 active tasks`

---

## Prevention

1. **Always register projects in PMOrg before work starts** (or immediately after ad-hoc work begins)
2. **Update PMOrg status at every phase gate** — not just at the end
3. **Briefing generation should query PMOrg database**, not snapshot filesystem state
4. **Weekly reconciliation check**: run diagnostic commands every Monday to catch drift

---

## Quick Verification Script

```bash
#!/bin/bash
# ~/.hermes/skills/devops/pmorg-architecture/scripts/verify-pmorg-consistency.sh

echo "=== PMOrg Consistency Check ==="

# Check database schema
SCHEMA=$(sqlite3 ~/.hermes/pmorg.db ".schema" 2>/dev/null | wc -l)
if [ "$SCHEMA" -eq 0 ]; then
    echo "❌ pmorg.db has NO SCHEMA — all tracking is shadow-system"
    exit 1
fi

# Count active vs completed
python3 -c "
import sqlite3
from pathlib import Path
db = Path.home() / '.hermes/pmorg.db'
conn = sqlite3.connect(str(db))
c = conn.cursor()
c.execute(\"SELECT status, COUNT(*) FROM pm_projects GROUP BY status\")
for row in c.fetchall():
    print(f'  Projects [{row[0]}]: {row[1]}')
c.execute(\"SELECT status, COUNT(*) FROM pm_epics GROUP BY status\")
for row in c.fetchall():
    print(f'  Epics    [{row[0]}]: {row[1]}')
c.execute(\"SELECT status, COUNT(*) FROM pm_tasks GROUP BY status\")
for row in c.fetchall():
    print(f'  Tasks    [{row[0]}]: {row[1]}')
conn.close()
"

# Check for old briefings showing active work
OLD_BRIEFINGS=$(grep -l "in progress\|0/" ~/.hermes/briefings/pmorg_daily_*.md 2>/dev/null | wc -l)
echo "  Old briefings with 'in progress': $OLD_BRIEFINGS"

echo "=== Done ==="
```
