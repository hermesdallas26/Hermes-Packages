-- Security Council Database Schema
-- RPi5 Hermes Security Monitoring System

-- Primary findings table
CREATE TABLE IF NOT EXISTS security_findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    finding_id TEXT UNIQUE NOT NULL,  -- SEC-001, SEC-002, etc.
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    detected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    severity TEXT CHECK(severity IN ('critical', 'high', 'medium', 'low', 'info')) NOT NULL,
    category TEXT NOT NULL,  -- package, config, permission, network, auth, system
    status TEXT CHECK(status IN ('open', 'acknowledged', 'remediating', 'resolved', 'false_positive', 'deferred')) DEFAULT 'open',
    
    -- Finding details
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    affected_resource TEXT,  -- package name, file path, service, etc.
    current_state TEXT,      -- current value/state
    recommended_action TEXT, -- what should be done
    
    -- Risk assessment
    cve_id TEXT,             -- CVE-YYYY-NNNN if applicable
    cvss_score REAL,         -- 0.0 - 10.0
    exploit_available BOOLEAN DEFAULT 0,
    
    -- Remediation tracking
    auto_approvable BOOLEAN DEFAULT 0,  -- can auto-execute after time-box
    time_box_hours INTEGER DEFAULT 0,   -- hours until auto-approval (8 for low-risk)
    approved_at TIMESTAMP,
    approved_by TEXT,        -- 'user', 'auto-timebox', 'council'
    executed_at TIMESTAMP,
    executed_by TEXT,        -- which agent/process
    execution_result TEXT,   -- success/failure details
    rollback_command TEXT,   -- how to undo if needed
    
    -- References
    parent_finding_id TEXT,  -- for related findings
    related_findings TEXT,   -- JSON array of related SEC-IDs
    
    -- Audit trail
    notified_at TIMESTAMP,
    notified_channels TEXT,  -- JSON array: ['telegram', 'log']
    first_reminder_at TIMESTAMP,
    last_reminder_at TIMESTAMP,
    reminder_count INTEGER DEFAULT 0,
    
    -- Resolution
    resolved_at TIMESTAMP,
    resolution_notes TEXT,
    verification_method TEXT, -- how we confirmed the fix
    verified_at TIMESTAMP,
    verified_by TEXT,
    
    -- Metadata
    agent_source TEXT,       -- which subagent detected this
    detection_method TEXT,   -- scan, monitor, audit, manual
    tags TEXT,               -- JSON array for categorization
    
    FOREIGN KEY (parent_finding_id) REFERENCES security_findings(finding_id)
);

-- Index for efficient queries
CREATE INDEX IF NOT EXISTS idx_findings_status ON security_findings(status);
CREATE INDEX IF NOT EXISTS idx_findings_severity ON security_findings(severity);
CREATE INDEX IF NOT EXISTS idx_findings_category ON security_findings(category);
CREATE INDEX IF NOT EXISTS idx_findings_created ON security_findings(created_at);
CREATE INDEX IF NOT EXISTS idx_findings_detected ON security_findings(detected_at);

-- Remediation log table (high-granularity audit)
CREATE TABLE IF NOT EXISTS remediation_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    finding_id TEXT NOT NULL,
    action_timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    action_type TEXT CHECK(action_type IN ('detected', 'notified', 'reminder_sent', 'approved', 'rejected', 'executed', 'rolled_back', 'verified', 'deferred', 'escalated')) NOT NULL,
    performed_by TEXT NOT NULL,  -- agent name or 'user:<username>'
    action_details TEXT,         -- what exactly was done
    stdout TEXT,                 -- command output if applicable
    stderr TEXT,                 -- errors if any
    exit_code INTEGER,           -- command exit code
    
    FOREIGN KEY (finding_id) REFERENCES security_findings(finding_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_remediation_finding ON remediation_log(finding_id);
CREATE INDEX IF NOT EXISTS idx_remediation_timestamp ON remediation_log(action_timestamp);

-- Configuration drift tracking
CREATE TABLE IF NOT EXISTS config_baseline (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_path TEXT UNIQUE NOT NULL,  -- /etc/ssh/sshd_config, /usr/bin/sudo, etc.
    resource_type TEXT CHECK(resource_type IN ('file', 'package', 'service', 'user', 'permission')),
    baseline_hash TEXT,        -- sha256 of file content
    baseline_permissions TEXT, -- e.g., 644, root:root
    baseline_version TEXT,     -- package version
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_verified_at TIMESTAMP,
    verified_by TEXT
);

CREATE INDEX IF NOT EXISTS idx_baseline_path ON config_baseline(resource_path);

-- Drift events (when baseline changes unexpectedly)
CREATE TABLE IF NOT EXISTS config_drift (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    baseline_id INTEGER NOT NULL,
    drift_detected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    drift_type TEXT CHECK(drift_type IN ('modified', 'permissions_changed', 'deleted', 'added')),
    old_value TEXT,
    new_value TEXT,
    finding_id TEXT,  -- linked SEC-XXX if escalated
    acknowledged BOOLEAN DEFAULT 0,
    
    FOREIGN KEY (baseline_id) REFERENCES config_baseline(id) ON DELETE CASCADE,
    FOREIGN KEY (finding_id) REFERENCES security_findings(finding_id)
);

-- Metrics for optimization analysis
CREATE TABLE IF NOT EXISTS security_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    metric_date DATE UNIQUE NOT NULL,
    total_findings INTEGER DEFAULT 0,
    critical_count INTEGER DEFAULT 0,
    high_count INTEGER DEFAULT 0,
    medium_count INTEGER DEFAULT 0,
    low_count INTEGER DEFAULT 0,
    auto_resolved INTEGER DEFAULT 0,
    user_resolved INTEGER DEFAULT 0,
    avg_time_to_resolution REAL,  -- hours
    avg_time_to_approval REAL,    -- hours
    false_positives INTEGER DEFAULT 0,
    rolled_back INTEGER DEFAULT 0,
    findings_by_category TEXT,    -- JSON: {"package": 5, "config": 3, ...}
    top_recurring_issues TEXT     -- JSON array
);

-- Council operations lock (prevents concurrent remediation)
CREATE TABLE IF NOT EXISTS council_locks (
    lock_id TEXT PRIMARY KEY,
    acquired_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP,
    acquired_by TEXT NOT NULL,
    purpose TEXT,
    resource_being_modified TEXT  -- what this lock is protecting
);

-- Auto-approval queue (findings eligible for time-box auto-approval)
CREATE VIEW IF NOT EXISTS auto_approval_queue AS
SELECT 
    finding_id,
    title,
    severity,
    detected_at,
    datetime(detected_at, '+' || time_box_hours || ' hours') as auto_approve_at,
    CASE 
        WHEN datetime('now') >= datetime(detected_at, '+' || time_box_hours || ' hours') 
        THEN 1 ELSE 0 
    END as is_eligible_now
FROM security_findings
WHERE status = 'open' 
AND auto_approvable = 1 
AND approved_at IS NULL;

-- Open findings summary view
CREATE VIEW IF NOT EXISTS open_findings_summary AS
SELECT 
    finding_id,
    severity,
    category,
    title,
    detected_at,
    julianday('now') - julianday(detected_at) as age_days,
    auto_approvable,
    time_box_hours,
    CASE 
        WHEN auto_approvable = 1 AND datetime('now') >= datetime(detected_at, '+' || time_box_hours || ' hours')
        THEN 'ELIGIBLE_FOR_AUTO_APPROVAL'
        ELSE 'PENDING_USER_REVIEW'
    END as approval_status
FROM security_findings
WHERE status = 'open'
ORDER BY 
    CASE severity 
        WHEN 'critical' THEN 1
        WHEN 'high' THEN 2
        WHEN 'medium' THEN 3
        WHEN 'low' THEN 4
        ELSE 5
    END,
    detected_at ASC;

-- Trigger: Auto-log finding creation
CREATE TRIGGER IF NOT EXISTS log_finding_creation
AFTER INSERT ON security_findings
BEGIN
    INSERT INTO remediation_log (finding_id, action_type, performed_by, action_details)
    VALUES (
        NEW.finding_id,
        'detected',
        NEW.agent_source,
        'Finding ' || NEW.finding_id || ' created with severity ' || NEW.severity
    );
END;

-- Trigger: Auto-log status changes
CREATE TRIGGER IF NOT EXISTS log_status_change
AFTER UPDATE OF status ON security_findings
WHEN OLD.status != NEW.status
BEGIN
    INSERT INTO remediation_log (finding_id, action_type, performed_by, action_details)
    VALUES (
        NEW.finding_id,
        CASE NEW.status
            WHEN 'resolved' THEN 'verified'
            WHEN 'remediating' THEN 'approved'
            ELSE 'escalated'
        END,
        COALESCE(NEW.executed_by, 'system'),
        'Status changed from ' || OLD.status || ' to ' || NEW.status
    );
END;

-- Enable foreign keys
PRAGMA foreign_keys = ON;