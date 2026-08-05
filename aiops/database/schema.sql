-- AIOps Database Schema v1.0
-- Phase 1: Core incident and problem management tables
-- Created: 2026-04-16

-- Enable foreign key support
PRAGMA foreign_keys = ON;

-- ============================================================================
-- INCIDENTS: Core logging table for all incident types
-- ============================================================================
CREATE TABLE IF NOT EXISTS incidents (
    id TEXT PRIMARY KEY,  -- Format: 2026-04-16-INC000001
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    
    -- Incident Classification
    incident_type TEXT NOT NULL CHECK (incident_type IN ('MONITORING', 'IMPLEMENTATION')),
    status TEXT DEFAULT 'NEW' CHECK (status IN ('NEW', 'IN_PROGRESS', 'RESOLVED', 'CLOSED')),
    
    -- Priority Scoring (0-100 with security override logic)
    priority_score INTEGER CHECK (priority_score >= 0 AND priority_score <= 100),
    priority TEXT GENERATED ALWAYS AS (
        CASE 
            WHEN priority_score >= 90 THEN 'CRITICAL'
            WHEN priority_score >= 70 THEN 'HIGH'
            WHEN priority_score >= 40 THEN 'MEDIUM'
            ELSE 'LOW'
        END
    ) STORED,
    
    -- Security Override Flag
    security_override BOOLEAN DEFAULT FALSE,
    security_override_reason TEXT,  -- e.g., "Public token exposure in GitHub"
    
    -- Description
    summary TEXT NOT NULL,
    description TEXT,
    
    -- Impact (JSON for flexibility)
    impact JSON,  -- {"files": [...], "processes": [...], "workflows": [...], "systems": [...]}
    
    -- Detection & Assignment
    detected_by TEXT NOT NULL,  -- Agent ID that detected/incident logger
    source_agent_id TEXT,  -- For Type-I: the agent who triggered the change
    assigned_to TEXT,  -- Current owner
    
    -- Timing
    detected_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    first_response_at DATETIME,  -- When agent/lead first responded
    resolved_at DATETIME,
    resolution_time_minutes INTEGER,
    
    -- Root Cause & Resolution
    root_cause TEXT DEFAULT 'UNKNOWN',
    root_cause_details TEXT,
    resolution_summary TEXT,
    
    -- Related Problems
    related_problems JSON,  -- Array of problem IDs
    
    -- Tags for search/correlation
    tags JSON,  -- ["database", "migration", "constraint"]
    
    -- Notification tracking
    notification_sent BOOLEAN DEFAULT FALSE,
    notification_sent_at DATETIME,
    
    -- Escalation tracking
    escalated_to TEXT,  -- DEV-ARC-LEAD, OPS-MON-LEAD, or HERMES
    escalated_at DATETIME,
    escalation_reason TEXT
);

-- Index for efficient queries
CREATE INDEX IF NOT EXISTS idx_incidents_created_at ON incidents(created_at);
CREATE INDEX IF NOT EXISTS idx_incidents_type ON incidents(incident_type);
CREATE INDEX IF NOT EXISTS idx_incidents_status ON incidents(status);
CREATE INDEX IF NOT EXISTS idx_incidents_priority ON incidents(priority_score);
CREATE INDEX IF NOT EXISTS idx_incidents_source_agent ON incidents(source_agent_id);
CREATE INDEX IF NOT EXISTS idx_incidents_root_cause ON incidents(root_cause);
CREATE INDEX IF NOT EXISTS idx_incidents_detected_by ON incidents(detected_by);

-- ============================================================================
-- TYPE-I INTERVIEWS: Specific to implementation incidents
-- ============================================================================
CREATE TABLE IF NOT EXISTS incident_interviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id TEXT NOT NULL,
    interview_status TEXT DEFAULT 'PENDING' CHECK (interview_status IN ('NOT_APPLICABLE', 'PENDING', 'COMPLETED', 'AGENT_UNRESPONSIVE')),
    interview_sent_at DATETIME,
    interview_completed_at DATETIME,
    
    -- Interview content
    interview_request TEXT,  -- Full request sent to agent
    source_agent_response TEXT,  -- Raw response from agent
    
    -- Log file references provided in interview
    relevant_log_files JSON,  -- ["/var/log/...", "/tmp/..."]
    
    -- Conducted by
    interview_conducted_by TEXT NOT NULL,
    
    FOREIGN KEY (incident_id) REFERENCES incidents(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_interviews_incident ON incident_interviews(incident_id);
CREATE INDEX IF NOT EXISTS idx_interviews_status ON incident_interviews(interview_status);

-- ============================================================================
-- IMPLEMENTATION_LESSONS: Type-I specific learnings
-- ============================================================================
CREATE TABLE IF NOT EXISTS implementation_lessons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id TEXT NOT NULL UNIQUE,  -- One lesson per Type-I incident
    
    -- Change context
    change_type TEXT CHECK (change_type IN ('DEPLOYMENT', 'CONFIG_CHANGE', 'FEATURE_ADD', 'UPDATE', 'MIGRATION', 'OTHER')),
    change_ticket_id TEXT,  -- Reference to DevOrg change
    deployment_phase TEXT CHECK (deployment_phase IN ('PRE_DEPLOY', 'DEPLOY', 'POST_DEPLOY', 'VALIDATION', 'ROLLBACK')),
    
    -- Scope
    components_modified JSON,  -- ["backend-api", "database", "frontend"]
    pre_change_state JSON,  -- Snapshot before change
    post_change_state JSON,  -- Snapshot after change (may be rollback)
    
    -- Issues & Resolution
    issues_encountered TEXT,
    resolution_steps TEXT,
    rollback_performed BOOLEAN DEFAULT FALSE,
    rollback_details TEXT,
    
    -- Agent knowledge capture
    agent_lessons_learned TEXT,
    applicable_to_future BOOLEAN DEFAULT TRUE,
    
    -- Metadata
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    
    FOREIGN KEY (incident_id) REFERENCES incidents(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_lessons_change_type ON implementation_lessons(change_type);
CREATE INDEX IF NOT EXISTS idx_lessons_components ON implementation_lessons(components_modified);
CREATE INDEX IF NOT EXISTS idx_lessons_applicable ON implementation_lessons(applicable_to_future);

-- ============================================================================
-- PROBLEMS: Root cause tracking and management
-- ============================================================================
CREATE TABLE IF NOT EXISTS problems (
    id TEXT PRIMARY KEY,  -- Format: 2026-04-16-PRB000001
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    proposed_at DATETIME,  -- When Problem Manager first created it
    activated_at DATETIME,  -- When moved from PROPOSED to ACTIVE
    resolved_at DATETIME,
    cancelled_at DATETIME,
    
    -- Status workflow
    status TEXT DEFAULT 'PROPOSED' CHECK (status IN ('PROPOSED', 'ACTIVE', 'RESOLVED', 'CANCELLED')),
    
    -- Problem Description
    title TEXT NOT NULL,
    description TEXT,
    
    -- Root Cause Analysis
    root_cause_category TEXT CHECK (root_cause_category IN ('CONFIGURATION', 'CODE_DEFECT', 'RESOURCE_EXHAUSTION', 'EXTERNAL_DEPENDENCY', 'SECURITY', 'PROCESS_FAILURE', 'UNKNOWN')),
    root_cause_details TEXT,
    
    -- Related Incidents
    related_incidents JSON NOT NULL,  -- Array of incident IDs
    incident_count INTEGER,
    first_occurred DATETIME,
    last_occurred DATETIME,
    
    -- Workaround & Fix
    workaround TEXT,
    workaround_applied BOOLEAN DEFAULT FALSE,
    permanent_fix TEXT,
    fix_applied_by TEXT,
    fix_verified_at DATETIME,
    fix_stable_days INTEGER,  -- Days since fix applied
    
    -- Problem Manager notes
    problem_manager_notes TEXT,
    
    -- User approval workflow
    user_approved BOOLEAN DEFAULT FALSE,
    user_approved_at DATETIME,
    user_approved_by TEXT,
    
    -- Cancellation
    cancellation_reason TEXT,
    cancelled_by TEXT,
    
    -- Metadata
    reported_in_weekly_report TEXT,  -- Report filename for traceability
    
    -- Auto-approve tracking
    auto_approved BOOLEAN DEFAULT FALSE,
    auto_approved_at DATETIME,
    user_rejected BOOLEAN DEFAULT FALSE,
    user_rejection_reason TEXT
);

CREATE INDEX IF NOT EXISTS idx_problems_status ON problems(status);
CREATE INDEX IF NOT EXISTS idx_problems_category ON problems(root_cause_category);
CREATE INDEX IF NOT EXISTS idx_problems_created ON problems(created_at);

-- ============================================================================
-- INCIDENT_PATTERNS: For correlation detection
-- ============================================================================
CREATE TABLE IF NOT EXISTS incident_patterns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pattern_signature TEXT NOT NULL UNIQUE,  -- Hash of pattern characteristics
    
    -- Pattern identification
    pattern_type TEXT,  -- e.g., "error_signature", "component_failure", "time_correlation"
    pattern_description TEXT,
    
    -- Correlated incidents
    incident_ids JSON NOT NULL,  -- Array of incident IDs
    incident_count INTEGER,
    
    -- Common factors (extracted from incidents)
    common_error_message TEXT,
    common_component TEXT,
    common_workflow TEXT,
    common_tags JSON,
    
    -- Time tracking
    first_seen DATETIME,
    last_seen DATETIME,
    detection_window_days INTEGER,  -- How many days pattern spans
    
    -- Link to problem
    suggested_problem_id TEXT,
    problem_created BOOLEAN DEFAULT FALSE,
    
    -- Detection metadata
    detected_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    detected_by TEXT,  -- OPS-PRB-MGR
    
    FOREIGN KEY (suggested_problem_id) REFERENCES problems(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_patterns_signature ON incident_patterns(pattern_signature);
CREATE INDEX IF NOT EXISTS idx_patterns_component ON incident_patterns(common_component);
CREATE INDEX IF NOT EXISTS idx_patterns_problem ON incident_patterns(suggested_problem_id);

-- ============================================================================
-- PROBLEM_HISTORY: Audit trail for status changes
-- ============================================================================
CREATE TABLE IF NOT EXISTS problem_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    problem_id TEXT NOT NULL,
    changed_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    changed_by TEXT,
    
    -- What changed
    old_status TEXT,
    new_status TEXT,
    change_reason TEXT,
    
    FOREIGN KEY (problem_id) REFERENCES problems(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_history_problem ON problem_history(problem_id);
CREATE INDEX IF NOT EXISTS idx_history_changed_at ON problem_history(changed_at);

-- ============================================================================
-- KNOWN_ERROR_DATABASE (KEDB): Quick lookup for resolutions
-- ============================================================================
CREATE TABLE IF NOT EXISTS known_errors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    problem_id TEXT REFERENCES problems(id),
    
    -- Quick lookup keys
    error_signature TEXT NOT NULL,  -- e.g., "ForeignKeyViolation:user_profiles"
    component TEXT NOT NULL,
    symptoms TEXT,
    
    -- Resolution
    workaround TEXT NOT NULL,
    permanent_fix TEXT,
    
    -- Usage tracking
    lookup_count INTEGER DEFAULT 0,
    last_lookup_at DATETIME,
    
    -- Status
    is_active BOOLEAN DEFAULT TRUE,
    superseded_by INTEGER REFERENCES known_errors(id),
    
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_kedb_signature ON known_errors(error_signature);
CREATE INDEX IF NOT EXISTS idx_kedb_component ON known_errors(component);
CREATE INDEX IF NOT EXISTS idx_kedb_active ON known_errors(is_active);

-- ============================================================================
-- LOG_RETENTION: Track logs for cleanup
-- ============================================================================
CREATE TABLE IF NOT EXISTS tracked_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    log_path TEXT NOT NULL,
    log_type TEXT,  -- 'INCIDENT', 'AGENT', 'SYSTEM'
    incident_id TEXT REFERENCES incidents(id),
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    expires_at DATETIME,  -- created_at + 30 days
    cleaned_up BOOLEAN DEFAULT FALSE,
    file_size_bytes INTEGER
);

CREATE INDEX IF NOT EXISTS idx_tracked_logs_expires ON tracked_logs(expires_at);
CREATE INDEX IF NOT EXISTS idx_tracked_logs_cleanup ON tracked_logs(cleaned_up);

-- ============================================================================
-- CONFIG: System configuration and thresholds
-- ============================================================================
CREATE TABLE IF NOT EXISTS aiops_config (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_by TEXT
);

-- Default configuration
INSERT OR REPLACE INTO aiops_config (key, value, updated_by) VALUES
('problem_detection_threshold_7day', '2', 'SYSTEM'),
('problem_detection_threshold_14day', '3', 'SYSTEM'),
('incident_auto_escalation_timeout_minutes', '5', 'SYSTEM'),
('security_incident_escalation_timeout_minutes', '2', 'SYSTEM'),
('problem_auto_approve_hours', '36', 'SYSTEM'),
('log_retention_days', '30', 'SYSTEM'),
('weekly_report_day_1', 'SUNDAY', 'SYSTEM'),
('weekly_report_day_2', 'WEDNESDAY', 'SYSTEM'),
('kedb_query_timeout_seconds', '5', 'SYSTEM');

-- ============================================================================
-- VIEWS: Common queries
-- ============================================================================

-- Active incidents requiring attention
CREATE VIEW IF NOT EXISTS v_active_incidents AS
SELECT * FROM incidents 
WHERE status IN ('NEW', 'IN_PROGRESS') 
ORDER BY priority_score DESC, created_at ASC;

-- Critical/High incidents for Telegram notifications
CREATE VIEW IF NOT EXISTS v_critical_high_incidents AS
SELECT * FROM incidents 
WHERE priority_score >= 70 
AND notification_sent = FALSE;

-- Problems pending user approval (with time to auto-approve)
CREATE VIEW IF NOT EXISTS v_pending_problems AS
SELECT 
    p.*,
    CASE 
        WHEN user_approved = FALSE AND user_rejected = FALSE AND auto_approved = FALSE THEN
            MAX(0, 36 * 3600 - (julianday('now') - julianday(proposed_at)) * 24 * 3600)
        ELSE NULL
    END as seconds_until_auto_approve
FROM problems p
WHERE status = 'PROPOSED';

-- Unresolved problems by age
CREATE VIEW IF NOT EXISTS v_aging_problems AS
SELECT 
    p.*,
    julianday('now') - julianday(COALESCE(activated_at, proposed_at)) as age_days
FROM problems p
WHERE status IN ('PROPOSED', 'ACTIVE')
ORDER BY age_days DESC;

-- Pattern frequency for weekly analysis
CREATE VIEW IF NOT EXISTS v_recent_patterns AS
SELECT 
    ip.*,
    julianday('now') - julianday(first_seen) as days_active,
    (SELECT COUNT(*) FROM incidents i 
     WHERE i.created_at >= datetime('now', '-7 days')
     AND i.id IN (SELECT value FROM json_each(ip.incident_ids))) as incidents_last_7_days
FROM incident_patterns ip
WHERE last_seen >= datetime('now', '-14 days');

-- Logs requiring cleanup
CREATE VIEW IF NOT EXISTS v_logs_for_cleanup AS
SELECT * FROM tracked_logs
WHERE cleaned_up = FALSE
AND expires_at <= datetime('now');

-- ============================================================================
-- TRIGGERS: Automated updates
-- ============================================================================

-- Update timestamps on incidents
CREATE TRIGGER IF NOT EXISTS tr_incidents_updated
AFTER UPDATE ON incidents
BEGIN
    UPDATE incidents SET updated_at = CURRENT_TIMESTAMP WHERE id = NEW.id;
END;

-- Update timestamps on problems
CREATE TRIGGER IF NOT EXISTS tr_problems_updated
AFTER UPDATE ON problems
BEGIN
    UPDATE problems SET updated_at = CURRENT_TIMESTAMP WHERE id = NEW.id;
END;

-- Log problem status changes
CREATE TRIGGER IF NOT EXISTS tr_problem_status_change
AFTER UPDATE OF status ON problems
WHEN OLD.status != NEW.status
BEGIN
    INSERT INTO problem_history (
        problem_id, changed_by, old_status, new_status, change_reason
    ) VALUES (
        NEW.id, 
        COALESCE(NEW.updated_by, 'SYSTEM'),
        OLD.status, 
        NEW.status,
        CASE NEW.status
            WHEN 'ACTIVE' THEN COALESCE(NEW.user_approval_reason, 'Auto-approved or user approved')
            WHEN 'CANCELLED' THEN NEW.cancellation_reason
            WHEN 'RESOLVED' THEN 'Problem resolved'
            ELSE 'Status changed'
        END
    );
END;

-- ============================================================================
-- INITIALIZATION: Verify setup
-- ============================================================================

-- Create a test record to verify database is writable
INSERT OR IGNORE INTO aiops_config (key, value, updated_by) 
VALUES ('database_initialized', datetime('now'), 'PHASE_1_SETUP');

-- Record completion
SELECT 'AIOps Database Schema v1.0 Created Successfully' as status;