#!/usr/bin/env python3
"""
Retroactive PMOrg Project Import Template

Use this when shadow-system work (file-based tracking, conversation-only,
brainstorm.md items) needs to be brought into PMOrg database.

Discovery signals:
  - pmorg.db exists but .schema returns empty
  - User asks "what about open X tasks from briefings?" but PMOrg shows 0 active
  - Filesystem artifacts exist (NOTIFICATION_*.md, PROJECT_STATUS.md, work packages)
    without corresponding pm_projects rows

Usage:
  1. Discover artifacts (see stale-briefing-reconciliation.md)
  2. Fill in PROJECTS, EPICS, TASKS, RETRO below
  3. python3 retroactive-import-template.py
"""

import sqlite3
from pathlib import Path
from datetime import datetime

DB_PATH = Path.home() / ".hermes/pmorg.db"
now = datetime.now().isoformat()

# ── CONFIG: Fill these in per project ────────────────────────────────────────

PROJECTS = [
    {
        "project_id": "proj_example_001",
        "project_name": "Example Shadow Project",
        "pattern_type": "technical",
        "status": "completed",
        "epic_count": 3,
        "start_date": "2026-05-10",
        "target_date": "2026-05-17",
        "completed_date": "2026-05-17",
        "notes": "Retroactively imported from filesystem artifacts",
        "devorg_project_id": "~/.hermes/project-path/"
    }
]

EPICS = [
    {
        "epic_id": "epic_ex_01",
        "project_id": "proj_example_001",
        "epic_name": "M1: Setup",
        "pattern_stage": "implementation",
        "status": "completed",
        "assigned_council": "ops",
        "execution_id": None,
        "completed_at": now,
        "notes": "Completed during session"
    },
    {
        "epic_id": "epic_ex_02",
        "project_id": "proj_example_001",
        "epic_name": "M2: Build",
        "pattern_stage": "implementation",
        "status": "completed",
        "assigned_council": "dev",
        "execution_id": None,
        "completed_at": now,
        "notes": "Completed during session"
    },
    {
        "epic_id": "epic_ex_03",
        "project_id": "proj_example_001",
        "epic_name": "M3: Deploy",
        "pattern_stage": "deployment",
        "status": "completed",
        "assigned_council": "ops",
        "execution_id": None,
        "completed_at": now,
        "notes": "Completed during session"
    }
]

TASKS = [
    {"task_id": "task_ex_01", "epic_id": "epic_ex_01", "project_id": "proj_example_001",
     "task_name": "Task 1", "status": "completed", "agent_tag": "DEV-IMP-OPS",
     "completed_at": now, "notes": ""},
    {"task_id": "task_ex_02", "epic_id": "epic_ex_02", "project_id": "proj_example_001",
     "task_name": "Task 2", "status": "completed", "agent_tag": "DEV-IMP-PYTHON",
     "completed_at": now, "notes": ""},
]

RETRO = {
    "retro_id": "retro_example_001",
    "project_id": "proj_example_001",
    "completed_date": now,
    "retro_file_path": "~/.hermes/project-path/RETRO.md",
    "key_wins": '["Completed on schedule", "Clean architecture"]',
    "key_improvements": '["Better upfront PMOrg registration"]',
    "lessons_learned": '["Always register in PMOrg before starting work"]',
    "automation_opportunities": '["Auto-detect shadow system work"]',
    "follow_up_items": '["Implement enforcement layer"]'
}

# ── IMPORT ────────────────────────────────────────────────────────────────────

def ensure_schema(conn: sqlite3.Connection):
    """Idempotent schema creation."""
    schema_sql = Path(__file__).with_suffix("").with_name("pmorg-schema.sql")
    if schema_sql.exists():
        conn.executescript(schema_sql.read_text())
    else:
        # Inline fallback — keep minimal
        conn.executescript("""
CREATE TABLE IF NOT EXISTS pm_projects (project_id TEXT PRIMARY KEY, project_name TEXT NOT NULL, pattern_type TEXT DEFAULT 'technical', status TEXT DEFAULT 'planning', epic_count INTEGER DEFAULT 0, start_date TEXT, target_date TEXT, completed_date TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP, notes TEXT, devorg_project_id TEXT);
CREATE TABLE IF NOT EXISTS pm_epics (epic_id TEXT PRIMARY KEY, project_id TEXT REFERENCES pm_projects(project_id), epic_name TEXT NOT NULL, pattern_stage TEXT, status TEXT DEFAULT 'backlog', assigned_council TEXT, execution_id TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP, completed_at TEXT, notes TEXT);
CREATE TABLE IF NOT EXISTS pm_tasks (task_id TEXT PRIMARY KEY, epic_id TEXT REFERENCES pm_epics(epic_id), project_id TEXT REFERENCES pm_projects(project_id), task_name TEXT NOT NULL, status TEXT DEFAULT 'pending', agent_tag TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP, completed_at TEXT, notes TEXT);
CREATE TABLE IF NOT EXISTS pm_retros (retro_id TEXT PRIMARY KEY, project_id TEXT REFERENCES pm_projects(project_id), completed_date TEXT, retro_file_path TEXT, key_wins TEXT, key_improvements TEXT, lessons_learned TEXT, automation_opportunities TEXT, follow_up_items TEXT, process_engineer_reviewed INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS pm_metrics (metric_id TEXT PRIMARY KEY, project_id TEXT REFERENCES pm_projects(project_id), metric_name TEXT, metric_value REAL, recorded_at TEXT DEFAULT CURRENT_TIMESTAMP);
        """)


def import_project(conn: sqlite3.Connection):
    c = conn.cursor()

    # Projects
    for p in PROJECTS:
        c.execute("""
            INSERT OR REPLACE INTO pm_projects
            (project_id, project_name, pattern_type, status, epic_count,
             start_date, target_date, completed_date, created_at, notes, devorg_project_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (p["project_id"], p["project_name"], p["pattern_type"], p["status"],
              p["epic_count"], p["start_date"], p["target_date"], p["completed_date"],
              now, p["notes"], p["devorg_project_id"]))

    # Epics
    for e in EPICS:
        c.execute("""
            INSERT OR REPLACE INTO pm_epics
            (epic_id, project_id, epic_name, pattern_stage, status,
             assigned_council, execution_id, completed_at, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (e["epic_id"], e["project_id"], e["epic_name"], e["pattern_stage"],
              e["status"], e["assigned_council"], e["execution_id"],
              e["completed_at"], e["notes"]))

    # Tasks
    for t in TASKS:
        c.execute("""
            INSERT OR REPLACE INTO pm_tasks
            (task_id, epic_id, project_id, task_name, status,
             agent_tag, completed_at, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (t["task_id"], t["epic_id"], t["project_id"], t["task_name"],
              t["status"], t["agent_tag"], t.get("completed_at"), t.get("notes", "")))

    # Retro
    r = RETRO
    c.execute("""
        INSERT OR REPLACE INTO pm_retros
        (retro_id, project_id, completed_date, retro_file_path,
         key_wins, key_improvements, lessons_learned,
         automation_opportunities, follow_up_items)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (r["retro_id"], r["project_id"], r["completed_date"], r["retro_file_path"],
          r["key_wins"], r["key_improvements"], r["lessons_learned"],
          r["automation_opportunities"], r["follow_up_items"]))

    conn.commit()
    print(f"Imported: {len(PROJECTS)} project(s), {len(EPICS)} epic(s), {len(TASKS)} task(s), 1 retro")


def verify(conn: sqlite3.Connection):
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM pm_projects")
    print(f"  pm_projects: {c.fetchone()[0]}")
    c.execute("SELECT COUNT(*) FROM pm_epics")
    print(f"  pm_epics: {c.fetchone()[0]}")
    c.execute("SELECT COUNT(*) FROM pm_tasks")
    print(f"  pm_tasks: {c.fetchone()[0]}")
    c.execute("SELECT COUNT(*) FROM pm_retros")
    print(f"  pm_retros: {c.fetchone()[0]}")


if __name__ == "__main__":
    conn = sqlite3.connect(str(DB_PATH))
    ensure_schema(conn)
    import_project(conn)
    verify(conn)
    conn.close()
