-- Security Council Database Schema
-- Copy to: ~/.hermes/security_council/schema.sql

-- Primary findings table
CREATE TABLE IF NOT EXISTS security_findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    finding_id TEXT UNIQUE NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    detected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    severity TEXT CHECK(severity IN ('critical', 'high', 'medium', 'low', 'info')) NOT NULL,
    category TEXT NOT NULL,
    status TEXT CHECK(status IN ('open', 'acknowledged', 'remediating', 'resolved', 'false_positive', 'deferred')) DEFAULT 'open',
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    affected_resource TEXT,
    current_state TEXT,
    recommended_action TEXT,
    cve_id TEXT,
    cvss_score REAL,
    exploit_available BOOLEAN DEFAULT 0,
    auto_approvable BOOLEAN DEFAULT 0,
    time_box_hours INTEGER DEFAULT 0,
    approved_at TIMESTAMP,
    approved_by TEXT,
    executed_at TIMESTAMP,
    executed_by TEXT,
    execution_result TEXT,
    rollback_command TEXT,
    parent_finding_id TEXT,
    related_findings TEXT,
    notified_at TIMESTAMP,
    notified_channels TEXT,
    first_reminder_at TIMESTAMP,
    last_reminder_at TIMESTAMP,
    reminder_count INTEGER DEFAULT 0,
    resolved_at TIMESTAMP,
    resolution_notes TEXT,
    verification_method TEXT,
    verified_at TIMESTAMP,
    verified_by TEXT,
    agent_source TEXT,
    detection_method TEXT,
    tags TEXT,
    FOREIGN KEY (parent_finding_id) REFERENCES security_findings(finding_id)
);

CREATE INDEX IF NOT EXISTS idx_findings_status ON security_findings(status);
CREATE INDEX IF NOT EXISTS idx_findings_severity ON security_findings(severity);
CREATE INDEX IF NOT EXISTS idx_findings_category ON security_findings(category);

-- Remediation audit log
CREATE TABLE IF NOT EXISTS remediation_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    finding_id TEXT NOT NULL,
    action_timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    action_type TEXT CHECK(action_type IN ('detected', 'notified', 'reminder_sent', 'approved', 'rejected', 'executed', 'rolled_back', 'verified', 'deferred', 'escalated')) NOT NULL,
    performed_by TEXT NOT NULL,
    action_details TEXT,
    stdout TEXT,
    stderr TEXT,
    exit_code INTEGER,
    FOREIGN KEY (finding_id) REFERENCES security_findings(finding_id) ON DELETE CASCADE
);

-- Config baselines
CREATE TABLE IF NOT EXISTS config_baseline (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_path TEXT UNIQUE NOT NULL,
    resource_type TEXT,
    baseline_hash TEXT,
    baseline_permissions TEXT,
    baseline_version TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_verified_at TIMESTAMP,
    verified_by TEXT
);

-- Views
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

-- Triggers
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

PRAGMA foreign_keys = ON;
