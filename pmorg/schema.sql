-- PMOrg Standalone Schema (idempotent)
-- Run with: sqlite3 ~/.hermes/research_council/research.db < schema.sql
-- Safe to re-run: all CREATE TABLE IF NOT EXISTS
--
-- This schema is the portable PMOrg schema. It defines the core tables
-- for project, epic, and task tracking plus the controller API tables
-- (agents, audit log, assignments). The controller API tables are
-- meaningful even on a local node — they support agent registration
-- and audit logging for local or remote coordination.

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
-- Controller / cross-node coordination tables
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

-- Migration: add priority column to pm_projects if not present
-- (safe to run multiple times — ALTER TABLE ADD COLUMN is ignored
-- if the column already exists in recent SQLite versions; otherwise
-- it will error once and be harmless after that)
ALTER TABLE pm_projects ADD COLUMN priority TEXT DEFAULT NULL;