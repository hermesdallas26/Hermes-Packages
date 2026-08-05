---
type: Reference
title: Pmorg Project Audit Pattern
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# PMOrg Project Audit Pattern

**Date:** 2026-05-28
**Context:** Firewall Manager project had 5 epics all marked `pending` with only 5 tasks (all in P1), despite extensive implementation work being complete across all phases.
**Problem:** PMOrg registry drifts from reality during rapid implementation. Work gets built but never tracked.

---

## Audit Procedure

### Step 1: Inventory What Was Actually Built

```bash
# List all agent scripts
ls -la ~/.hermes/<project>/agents/

# List databases
db_path=~/.hermes/<project>/*.db
ls -la $db_path

# List config files
ls -la ~/.hermes/<project>/*.yaml ~/.hermes/<project>/*.json 2>/dev/null

# Check cron jobs
crontab -l | grep -E "<project>|<prefix>_"

# Check remote nodes (if multi-node)
ssh <node-alias> "crontab -l | grep -E '<prefix>'"
```

### Step 2: Query PMOrg Current State

```bash
# Get project record
sqlite3 ~/.hermes/pmorg.db ".schema pm_projects"
sqlite3 ~/.hermes/pmorg.db "SELECT * FROM pm_projects WHERE project_id = '<project_id>';"

# Get epics
sqlite3 ~/.hermes/pmorg.db "SELECT epic_id, epic_name, status FROM pm_epics WHERE project_id = '<project_id>';"

# Get existing tasks
sqlite3 ~/.hermes/pmorg.db "SELECT task_id, task_name, status, epic_id FROM pm_tasks WHERE project_id = '<project_id>';"
```

### Step 3: Map Built Components to Epics

Create a mapping table:

| Built Component | Maps to Epic | Status |
|----------------|-------------|--------|
| `fw_ssh_auditor.py` | P2: SSH Auditor | ✅ Complete |
| `fw_scorer.py` | P2: Scoring Engine | ✅ Complete |
| `fw_policy_pusher.py` | P1: Policy Pusher | ✅ Complete |
| `fw_tier2_collector.py` | P3: Sync | ✅ Complete |
| `fw_drift_detector.py` | P3: Drift Detection | ✅ Complete |

### Step 4: Update Tasks in Batch

Use a single SQLite script to update all statuses:

```python
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

DB = Path.home() / ".hermes" / "pmorg.db"
conn = sqlite3.connect(str(DB))
cursor = conn.cursor()
now = datetime.now(timezone.utc).isoformat()

# Update existing tasks to completed
cursor.execute("""
    UPDATE pm_tasks 
    SET status = 'completed', completed_at = ?
    WHERE epic_id = '<epic_id>' AND project_id = '<project_id>'
""", (now,))

# Create missing tasks
tasks = [
    ('task_id', 'epic_id', 'Task description', 'completed'),
    # ...
]
for task_id, epic_id, name, status in tasks:
    completed = now if status == 'completed' else None
    cursor.execute("""
        INSERT OR REPLACE INTO pm_tasks (task_id, epic_id, project_id, task_name, status, completed_at)
        VALUES (?, ?, '<project_id>', ?, ?, ?)
    """, (task_id, epic_id, name, status, completed))

# Update epic statuses
cursor.execute("UPDATE pm_epics SET status = 'completed', completed_at = ? WHERE epic_id = '<epic_id>'", (now,))
cursor.execute("UPDATE pm_epics SET status = 'in_progress' WHERE epic_id = '<next_epic_id>'")

# Update project
cursor.execute("""
    UPDATE pm_projects 
    SET status = 'active', updated_at = ?, epic_count = <count>
    WHERE project_id = '<project_id>'
""", (now,))

conn.commit()
conn.close()
```

### Step 5: Generate Audit Report

```python
import sqlite3
from pathlib import Path

DB = Path.home() / ".hermes" / "pmorg.db"
conn = sqlite3.connect(str(DB))
conn.row_factory = sqlite3.Row
cursor = conn.cursor()

cursor.execute("""
    SELECT e.epic_id, e.epic_name, e.status,
           COUNT(t.task_id) as total_tasks,
           SUM(CASE WHEN t.status = 'completed' THEN 1 ELSE 0 END) as completed_tasks
    FROM pm_epics e
    LEFT JOIN pm_tasks t ON e.epic_id = t.epic_id
    WHERE e.project_id = '<project_id>'
    GROUP BY e.epic_id
""")

total = 0
completed = 0
for row in cursor.fetchall():
    total += row['total_tasks']
    completed += row['completed_tasks']
    pct = int((row['completed_tasks'] / row['total_tasks']) * 100) if row['total_tasks'] > 0 else 0
    print(f"{row['epic_name']}: {row['completed_tasks']}/{row['total_tasks']} ({pct}%)")

print(f"\nOverall: {completed}/{total} ({int(completed/total*100)}%)")
conn.close()
```

---

## Common Drift Patterns

| Drift | Cause | Fix |
|-------|-------|-----|
| Epics all `pending` | Work was built conversationally, never tracked | Audit + batch update |
| Only P1 has tasks | Later phases were built organically without task registration | Create tasks retroactively for P2+ |
| Task descriptions don't match built components | Original plan diverged from implementation | Update task names to reflect reality |
| Project status `planning` despite active work | PMOrg was never updated after kickoff | Set to `active` |

---

## Prevention

- Update PMOrg **within the same session** as implementation work
- Mark tasks `completed` immediately after finishing, not at project end
- After any significant build session, run a quick audit:
  ```bash
  sqlite3 ~/.hermes/pmorg.db "SELECT project_name, status FROM pm_projects WHERE status != 'completed';"
  ```
