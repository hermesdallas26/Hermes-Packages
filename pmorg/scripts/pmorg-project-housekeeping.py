#!/usr/bin/env python3
"""
PMOrg Project Housekeeping Script
Runs every 20 min (:18, :38, :58) via Hermes cron — offset 1 min from the
parking lot housekeeping (:17, :37, :57) so that project completions propagate
to the parking lot on the very next tick.

Performs one job:
1. Scans all PMOrg projects with status active/in_progress/planning.
   - Counts total epics and completed epics.
   - Counts total tasks and completed tasks.
   - If ALL epics AND ALL tasks are 'completed' → flips project status to 'completed'.
   - Logs the action to stdout (watchdog pattern — silent when nothing changes).

The parking lot housekeeping cron then picks up the status change on its next
tick and auto-archives any linked PARK items.
"""

import sqlite3
import sys
from pathlib import Path
from datetime import datetime, timezone

PMORG_DB = Path.home() / ".hermes/research_council/research.db"

ACTIVE_STATUSES = {"active", "in_progress", "planning"}

def main():
    if not PMORG_DB.exists():
        print(f"ERROR: PMOrg DB not found at {PMORG_DB}")
        sys.exit(1)

    conn = sqlite3.connect(str(PMORG_DB))

    # Get all active projects with their epic/task counts
    projects = conn.execute("""
        SELECT p.project_id, p.project_name, p.status,
               COUNT(DISTINCT e.epic_id) as total_epics,
               SUM(CASE WHEN e.status = 'completed' THEN 1 ELSE 0 END) as completed_epics
        FROM pm_projects p
        LEFT JOIN pm_epics e ON p.project_id = e.project_id
        WHERE p.status IN ('active', 'in_progress', 'planning')
        GROUP BY p.project_id
    """).fetchall()

    actions = []

    for pid, pname, pstatus, total_epics, completed_epics in projects:
        if total_epics == 0:
            continue  # No epics — skip (probably a stub project)
        if completed_epics != total_epics:
            continue  # Not all epics done

        # All epics complete — now check tasks
        task_counts = conn.execute("""
            SELECT COUNT(t.task_id),
                   SUM(CASE WHEN t.status = 'completed' THEN 1 ELSE 0 END)
            FROM pm_tasks t
            JOIN pm_epics e ON t.epic_id = e.epic_id
            WHERE e.project_id = ?
        """, (pid,)).fetchone()

        total_tasks = task_counts[0] or 0
        completed_tasks = task_counts[1] or 0

        if total_tasks == 0:
            # No tasks at all — treat as complete if all epics are done
            pass
        elif completed_tasks != total_tasks:
            continue  # Not all tasks done

        # All epics and all tasks are completed — flip project status
        conn.execute("""
            UPDATE pm_projects
            SET status = 'completed', updated_at = CURRENT_TIMESTAMP
            WHERE project_id = ?
        """, (pid,))
        actions.append(
            f"✅ {pid} ({pname}): {pstatus} → completed "
            f"({completed_epics}/{total_epics} epics, {completed_tasks}/{total_tasks} tasks)"
        )

    conn.commit()
    conn.close()

    if actions:
        for a in actions:
            print(a)
        print(f"\nPMOrg housekeeping: {len(actions)} project(s) auto-completed.")
    # else: silent — no output, no message sent

    sys.exit(0)


if __name__ == "__main__":
    main()
