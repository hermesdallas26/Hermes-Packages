-- Operations & Monitoring Council - Database Schema
-- ================================================
-- Version: 1.0.0
-- Handles: system health, metrics, backups, updates

-- Main findings table (OPS-XXX tagged)
CREATE TABLE IF NOT EXISTS ops_findings (
    finding_id TEXT PRIMARY KEY,
    severity TEXT NOT NULL CHECK (severity IN ('critical', 'high', 'medium', 'low', 'info')),
    category TEXT NOT NULL CHECK (category IN ('performance', 'capacity', 'update', 'backup', 'service', 'network', 'maintenance', 'prediction')),
    status TEXT NOT NULL CHECK (status IN ('open', 'acknowledged', 'remediating', 'resolved', 'false_positive', 'deferred', 'suppressed')) DEFAULT 'open',
    title TEXT NOT NULL,
    description TEXT,
    detected_at TEXT DEFAULT (datetime('now')),
    resolved_at TEXT,
    resource TEXT,  -- CPU, memory, disk, service_name, etc.
    current_value TEXT,
    baseline_value TEXT,
    threshold_value TEXT,
    recommended_action TEXT,
    auto_approvable INTEGER DEFAULT 0 CHECK (auto_approvable IN (0, 1)),
    time_box_hours INTEGER DEFAULT 4,  -- Shorter than Security Council
    approved_at TEXT,
    approved_by TEXT,
    executed_at TEXT,
    executed_by TEXT,
    execution_result TEXT,
    anomaly_count INTEGER DEFAULT 0,  -- For baseline thresholding
    first_anomaly_at TEXT,
    FOREIGN KEY (finding_id) REFERENCES ops_findings(finding_id)
);

-- Time-series metrics (5-minute buckets)
CREATE TABLE IF NOT EXISTS system_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    metric_type TEXT NOT NULL,  -- cpu, memory, disk, temp, load, latency_dns, latency_gateway, etc.
    metric_name TEXT NOT NULL,  -- cpu_percent, mem_used_percent, disk_root_percent
    value REAL NOT NULL,
    unit TEXT,  -- percent, celsius, mb, ms, mbps
    timestamp TEXT DEFAULT (datetime('now')),
    is_anomaly INTEGER DEFAULT 0,
    baseline_at_time REAL,  -- What the baseline was at this time
    threshold_at_time REAL  -- What the threshold was at this time
);

-- Baseline calculations (rolling 5-day averages by hour)
CREATE TABLE IF NOT EXISTS metric_baselines (
    metric_name TEXT NOT NULL,
    hour_of_day INTEGER NOT NULL CHECK (hour_of_day BETWEEN 0 AND 23),
    day_of_week INTEGER NOT NULL CHECK (day_of_week BETWEEN 0 AND 6),  -- 0=Sunday
    avg_value REAL NOT NULL,
    stddev_value REAL NOT NULL,
    sample_count INTEGER DEFAULT 0,
    calculated_at TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (metric_name, hour_of_day, day_of_week)
) WITHOUT ROWID;

-- Backup tracking
CREATE TABLE IF NOT EXISTS backup_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    backup_type TEXT NOT NULL,  -- full, incremental, config, manual
    started_at TEXT DEFAULT (datetime('now')),
    completed_at TEXT,
    status TEXT CHECK (status IN ('in_progress', 'success', 'failed', 'partial')),
    size_bytes INTEGER,
    file_count INTEGER,
    commit_hash TEXT,  -- Git commit for this backup
    files_added INTEGER,
    files_modified INTEGER,
    files_deleted INTEGER,
    validation_status TEXT CHECK (validation_status IN ('pending', 'passed', 'failed')),
    validation_details TEXT
);

-- Service health checks
CREATE TABLE IF NOT EXISTS service_health (
    service_name TEXT PRIMARY KEY,
    display_name TEXT,
    check_type TEXT CHECK (check_type IN ('systemd', 'port', 'http', 'script', 'log_pattern', 'process')),
    check_target TEXT,  -- service name, port, URL, or script path
    expected_result TEXT,
    last_check_at TEXT,
    last_status TEXT CHECK (last_status IN ('up', 'down', 'degraded', 'unknown')),
    last_response_time_ms INTEGER,
    last_error TEXT,
    consecutive_failures INTEGER DEFAULT 0,
    is_critical INTEGER DEFAULT 0,  -- Is this service critical?
    alert_after_failures INTEGER DEFAULT 3
);

-- Update queue
CREATE TABLE IF NOT EXISTS update_queue (
    package_name TEXT PRIMARY KEY,
    current_version TEXT,
    available_version TEXT,
    priority TEXT CHECK (priority IN ('security', 'critical', 'important', 'normal', 'low')),
    size_mb REAL,
    discovered_at TEXT DEFAULT (datetime('now')),
    scheduled_for TEXT,
    status TEXT CHECK (status IN ('pending', 'staged', 'approved', 'deferred', 'blocked', 'completed')) DEFAULT 'pending',
    blocking_reason TEXT,
    executed_at TEXT,
    execution_result TEXT
);

-- Pre-flight checks log
CREATE TABLE IF NOT EXISTS preflight_checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    check_name TEXT NOT NULL,
    check_passed INTEGER NOT NULL,
    details TEXT,
    blocked_action TEXT,  -- What action this check blocked
    timestamp TEXT DEFAULT (datetime('now'))
);

-- Anomaly events (for alerting and correlation)
CREATE TABLE IF NOT EXISTS anomaly_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    metric_name TEXT NOT NULL,
    threshold_name TEXT NOT NULL,  -- e.g., "cpu_5day_baseline_plus_2std"
    value REAL NOT NULL,
    threshold REAL NOT NULL,
    severity TEXT,
    consecutive_count INTEGER DEFAULT 1,
    event_started_at TEXT DEFAULT (datetime('now')),
    event_ended_at TEXT,
    is_active INTEGER DEFAULT 1,
    related_finding_id TEXT,
    FOREIGN KEY (related_finding_id) REFERENCES ops_findings(finding_id)
);

-- Auto-approval queue view (similar to Security Council)
CREATE VIEW IF NOT EXISTS ops_auto_approval_queue AS
SELECT 
    finding_id,
    severity,
    category,
    title,
    detected_at,
    time_box_hours,
    datetime(detected_at, '+' || time_box_hours || ' hours') as auto_approve_at,
    CASE 
        WHEN datetime('now') >= datetime(detected_at, '+' || time_box_hours || ' hours')
        THEN 1 ELSE 0 
    END as is_eligible_now
FROM ops_findings
WHERE status = 'open' 
  AND auto_approvable = 1
  AND severity IN ('low', 'medium');

-- Open findings summary view
CREATE VIEW IF NOT EXISTS ops_open_summary AS
SELECT 
    severity,
    category,
    COUNT(*) as count,
    MAX(detected_at) as latest_detection
FROM ops_findings
WHERE status = 'open'
GROUP BY severity, category;

-- Latest metrics view (for dashboard)
CREATE VIEW IF NOT EXISTS latest_metrics AS
SELECT 
    metric_name,
    value,
    unit,
    timestamp,
    is_anomaly,
    baseline_at_time,
    threshold_at_time
FROM system_metrics
WHERE (metric_name, timestamp) IN (
    SELECT metric_name, MAX(timestamp)
    FROM system_metrics
    GROUP BY metric_name
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_metrics_time ON system_metrics(timestamp);
CREATE INDEX IF NOT EXISTS idx_metrics_type ON system_metrics(metric_name);
CREATE INDEX IF NOT EXISTS idx_findings_status ON ops_findings(status);
CREATE INDEX IF NOT EXISTS idx_findings_severity ON ops_findings(severity);
CREATE INDEX IF NOT EXISTS idx_findings_category ON ops_findings(category);
CREATE INDEX IF NOT EXISTS idx_anomaly_active ON anomaly_events(is_active);
CREATE INDEX IF NOT EXISTS idx_backup_status ON backup_history(status);

-- Triggers for automatic timestamp updates
CREATE TRIGGER IF NOT EXISTS ops_findings_updated
AFTER UPDATE ON ops_findings
BEGIN
    -- Update resolved_at when status changes to resolved
    UPDATE ops_findings 
    SET resolved_at = datetime('now')
    WHERE finding_id = NEW.finding_id 
    AND NEW.status = 'resolved' 
    AND OLD.status != 'resolved';
END;
