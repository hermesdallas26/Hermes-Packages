-- PMOrg Standalone Schema (idempotent)
-- Run with: sqlite3 ~/.hermes/pmorg.db < pmorg-schema.sql
-- Safe to re-run: all CREATE TABLE IF NOT EXISTS

CREATE TABLE IF NOT EXISTS pm_projects (
    project_id TEXT PRIMARY KEY,
    project_name TEXT NOT NULL,
    pattern_type TEXT DEFAULT 'technical',
    status TEXT DEFAULT 'planning',
    epic_count INTEGER DEFAULT 0,
    start_date TEXT,
    target_date TEXT,
    completed_date TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    notes TEXT,
    devorg_project_id TEXT
);

CREATE TABLE IF NOT EXISTS pm_epics (
    epic_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES pm_projects(project_id) ON DELETE CASCADE,
    epic_name TEXT NOT NULL,
    status TEXT DEFAULT 'backlog',
    pattern_stage TEXT,
    council TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS pm_tasks (
    task_id TEXT PRIMARY KEY,
    epic_id TEXT NOT NULL REFERENCES pm_epics(epic_id) ON DELETE CASCADE,
    project_id TEXT NOT NULL REFERENCES pm_projects(project_id) ON DELETE CASCADE,
    task_name TEXT NOT NULL,
    status TEXT DEFAULT 'backlog',
    agent_tag TEXT,
    completed_at TIMESTAMP,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS pm_retros (
    retro_id TEXT PRIMARY KEY,
    project_id TEXT REFERENCES pm_projects(project_id) ON DELETE CASCADE,
    completed_date TIMESTAMP,
    retro_file_path TEXT,
    key_wins TEXT,
    key_improvements TEXT,
    lessons_learned TEXT,
    automation_opportunities TEXT,
    follow_up_items TEXT,
    process_engineer_reviewed INTEGER DEFAULT 0
);

-- ────────────────────────────────────────────────────────────────────────
-- Tables added for controller API (pmorg_api.py) — not in the standalone schema
-- ────────────────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS pm_agents (
    agent_id TEXT PRIMARY KEY,
    node_name TEXT NOT NULL,
    ip_address TEXT,
    capabilities TEXT,          -- JSON array: ["python","browser","terminal"]
    skills_installed TEXT,      -- JSON array of skill names
    last_heartbeat TIMESTAMP,
    status TEXT DEFAULT 'offline',  -- online, offline, degraded
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pm_audit_log (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id TEXT NOT NULL,
    action TEXT NOT NULL,       -- create, update, delete
    table_name TEXT NOT NULL,
    record_id TEXT,
    before_value TEXT,          -- JSON
    after_value TEXT,           -- JSON
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- pm_assignments: project_id is NOT NULL (SQLite cannot drop NOT NULL via ALTER).
-- For parking-lot-only assignments (no project), use '_parking_lot_' sentinel.
-- The API handles this transparently — callers don't pass the sentinel.
CREATE TABLE IF NOT EXISTS pm_assignments (
    assignment_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    repo_url TEXT,              -- per-agent GitHub repo
    assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status TEXT DEFAULT 'active',  -- active, completed, revoked
    epic_id TEXT,               -- epic-level assignment (nullable; project-level if NULL)
    parking_lot_id TEXT,        -- parking lot item assignment (nullable; for research/tasks without project promotion)
    FOREIGN KEY (project_id) REFERENCES pm_projects(project_id),
    FOREIGN KEY (agent_id) REFERENCES pm_agents(agent_id)
);

-- pm_projects.priority added via ALTER TABLE (2026-07-15):
-- ALTER TABLE pm_projects ADD COLUMN priority TEXT DEFAULT NULL;
-- Values: P1 (highest) through P4 (lowest). NULL = unranked.
-- The PUT /api/v1/pmorgan/projects/{id} endpoint accepts "priority" in the update body.
