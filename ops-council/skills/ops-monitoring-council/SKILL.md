---
type: Skill

name: ops-monitoring-council
description: Multi-agent autonomous operations and monitoring system for Linux/Raspberry Pi - handles system health monitoring, package updates, backup validation, and maintenance tasks with location-aware scheduling. Exportable SKILL.md
---

# Operations & Monitoring Council

Autonomous multi-agent system for continuous system operations, monitoring, and maintenance. Complements the Security Council by focusing on availability, performance, and maintenance rather than security vulnerabilities.

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                 Operations Council                           │
├─────────────┬─────────────┬─────────────┬───────────────────┤
│  Custodian  │   Steward   │  Verifier   │   Archivist       │
│             │             │             │                   │
│ Continuous  │ Execute     │ Backup      │ Reports &         │
│ monitoring  │ maintenance │ validation  │ dashboards        │
│ (metrics)   │ (updates)   │ (restore    │                   │
│             │             │  tests)     │                   │
└─────────────┴─────────────┴─────────────┴───────────────────┘
```

### Agent Responsibilities

**Custodian** - Health monitoring
- Collects CPU, memory, disk, temperature, latency metrics every 5 minutes
- Calculates dynamic baselines (5-day rolling average by hour/day)
- Detects anomalies (value > baseline + 2σ)
- Alerts after 3 consecutive anomalies

**Steward** - Maintenance execution
- Scans for available package updates
- Queues updates by priority (security/critical/important/normal)
- Runs pre-flight safety checks before any changes
- Auto-approves LOW/MEDIUM after 4-hour time-box
- Requires explicit approval for HIGH/CRITICAL

**Verifier** - Backup validation
- Git-based configuration backup
- Encrypts sensitive files (.ssh/, security.db) with GPG
- Validates backup integrity (git fsck, file presence)
- Tests restore capability on sample files

**Archivist** - Reporting
- Generates static HTML dashboard (dark theme, mobile-friendly)
- Creates daily Markdown reports
- Tracks SLA metrics and capacity trends

## Safety-First Design

### Pre-Flight Checks (Before ANY update)
All checks must pass before Steward executes maintenance:

1. **No active user sessions** - Don't interrupt your work
2. **CPU load < 50%** - System not under stress
3. **Memory < 80%** - Avoid OOM during update
4. **Hermes idle** - No active conversations
5. **No backup running** - Don't corrupt in-progress backup
6. **Uptime > 5 min** - Not freshly booted
7. **Location check** - Conservative mode when traveling

### Time-Boxed Auto-Approval
| Severity | Time-box | Auto-action |
|----------|----------|-------------|
| CRITICAL | Immediate alert | Safe fixes only |
| HIGH | 1 hour | Notify only |
| MEDIUM | 4 hours | Auto-execute if safe |
| LOW | 4 hours | Auto-execute |

### Rollback System
- Stores rollback commands before execution
- Automatic rollback on failure
- Tested rollback scripts (weekly validation)

## Dynamic Baseline Monitoring

### Rolling Window Calculation
```python
# For each metric, by (hour_of_day, day_of_week):
baseline_avg = mean(last_5_days_same_hour)
baseline_std = stddev(last_5_days_same_hour)
threshold = baseline_avg + (2 * baseline_std)
```

**Recalibration:** If baselines become stale (e.g., seeded during idle deployment), use `scripts/recalibrate_baselines.py` to rebuild from recent history. See `references/baseline-recalibration.md` for full procedure.

### Why This Works
- Accounts for diurnal patterns (idle at night, busy during day)
- Accounts for weekday/weekend differences
- Adapts to changing usage over time
- No static thresholds to maintain

### Anomaly Detection
```
if current_value > threshold:
    anomaly_count += 1
    if anomaly_count >= 3 within 30_minutes:
        trigger_alert()
```

**False-positive pattern:** If ALL ~12 metrics are anomalous simultaneously, the baselines are stale, not the system. See troubleshooting section "Stale Baseline Flood" below.

## Location-Aware Scheduling

### Configuration (Placeholder)
```python
# Manual mode (default)
CURRENT_LOCATION = 'HOME_LOCATION'  # 'HOME_LOCATION', 'TRAVEL_LOCATION', 'traveling'
CONSERVATIVE_MODE = (CURRENT_LOCATION != 'HOME_LOCATION')

# Calendar integration (commented-out placeholder)
# LOCATION_MODE = "calendar"
# Google Calendar API integration for auto-detection
```

### Behavior When Traveling
- Conservative mode: No auto-updates
- All maintenance requires manual approval
- Alerts only (no automatic actions)
- Larger time-boxes (more warning time)

## Git-Based Backups

### What's Backed Up
```
/etc/ssh/sshd_config
/etc/fstab, /etc/hosts, /etc/crontab
~/.bashrc, ~/.profile, ~/.vimrc
~/.hermes/ (full directory)
~/.ssh/ (encrypted)
```

### Encryption
```bash
# Sensitive files encrypted before commit
gpg --symmetric --cipher-algo AES256 --output file.enc file

# Repository only contains .enc files for sensitive data
# Password required on restore (user must provide)
```

### Manual Push to Remote
```bash
cd ~/.hermes/ops_council/backups
git remote add origin <your-private-repo>
git push -u origin main
```

## Dashboard Design

### Static HTML Generation
- No web server required (file:// protocol)
- Auto-refresh every 60 seconds
- Dark theme (easy on eyes)
- Mobile-responsive

### Visual Elements
- Progress bars with baseline markers
- Color-coded status indicators
- Anomaly alerts with context
- Finding list by severity

### File Location
```
~/.hermes/ops_council/dashboard/index.html
```

## Workflow Health Monitor Agent

**Monitors Hermes cron-based workflows for silent failures and degraded output.**

Many Hermes processes run via cron (daily briefings, PMOrg sync, AI research reports). When these fail silently — e.g., a Python script exits 0 with zero output because it lost its `if __name__ == "__main__"` block — the cron agent may hallucinate a success message. The Workflow Monitor detects this by inspecting actual output files rather than trusting cron status.

### What It Checks

For each monitored workflow (configured in `MONITORED_WORKFLOWS`):
1. `last_status` == `"ok"` in `jobs.json`
2. `last_run_at` is within expected window (< 25h for daily jobs)
3. Output file exists and exceeds minimum size (> 800 bytes)
4. Output contains an expected content marker (e.g., `"Morning Briefing"`)

### Data Flow

```
Hermes Cron (jobs.json + output/*.md)
    ↓
workflow_monitor.py --check
    ↓
    ├─ system_metrics   (metric_type='workflow', value=1.0|0.0)
    ├─ ops_findings     (if unhealthy — deduplicated, auto-resolved when healthy)
    └─ aiops.db/incidents (if unhealthy — MONITORING type, HIGH priority)
```

### Configuration

Edit `MONITORED_WORKFLOWS` in `~/.hermes/ops_council/agents/workflow_monitor.py`:

```python
MONITORED_WORKFLOWS = [
    ("JOB_ID", "workflow-name", "Expected Marker", "Schedule desc"),
]
```

### Dashboard Integration

`ops_archivist.py` already includes a `get_workflow_health()` method and renders a "Workflow Health" card. The monitor writes `metric_type='workflow'` rows to `system_metrics`; the archivist reads the latest per-metric and displays green/red status dots.

### Cron Schedule

```cron
# Run shortly after expected workflow windows
5 7,21 * * * cd ~/.hermes/ops_council && python3 agents/workflow_monitor.py
```

**Note:** When creating via `hermes cron create`, the script must live in `~/.hermes/scripts/`. Use a wrapper if the actual agent is in `ops_council/agents/`.

### Verification Queries

```sql
-- Latest workflow health
SELECT metric_name, value, timestamp FROM system_metrics
WHERE metric_type = 'workflow' ORDER BY timestamp DESC;

-- Open workflow findings
SELECT finding_id, severity, title, resource FROM ops_findings
WHERE resource LIKE '%briefing%' AND status = 'open';

-- AIOps incidents from workflow monitor
SELECT id, summary, status, detected_at FROM incidents
WHERE detected_by = 'OPS-WORKFLOW-MONITOR';
```

**Reference:** See `references/workflow-monitor-pattern.md` for the full agent source, onboarding steps, and extension guide.

---

## Log Monitor Agent (NEW)

**Additional agent for log health monitoring:** Detects log-related anomalies, tracks error rate baselines, and monitors backup failures.

### log_monitor.py

```bash
# Check current log health
python3 agents/log_monitor.py --check

# Calculate new baselines (run weekly)
python3 agents/log_monitor.py --baseline

# Show current report
python3 agents/log_monitor.py --report

# Record a rotation event (called by rotation handler)
python3 agents/log_monitor.py --record-rotation custodian
```

**Monitors:**
- **Failed backups** - Tracks `backup_history` table, reports `validation_status='failed'`
- **Rapid log rotations** - Alerts if >2 rotations per 24h (unusual activity)
- **Error rate spikes** - Baseline calculated over 7 days, alerts at +20% threshold (avg errors/day × 1.2)

**Database Tables:**
```sql
-- Log rotation tracking
CREATE TABLE log_rotation_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent TEXT NOT NULL,
    rotation_time TEXT DEFAULT (datetime('now')),
    reason TEXT,  -- 'size', 'manual', 'startup'
    file_size_bytes INTEGER,
    log_level_counts TEXT  -- JSON: {"INFO": 150, "ERROR": 3}
);

-- Error rate baselines (auto-calculated weekly)
CREATE TABLE log_error_baselines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent TEXT NOT NULL,
    calculated_at TEXT DEFAULT (datetime('now')),
    baseline_window_days INTEGER DEFAULT 7,
    avg_errors_per_day REAL,
    stddev_errors REAL,
    alert_threshold REAL,  -- avg × 1.2 threshold
    UNIQUE(agent)
);

-- Log health findings (like ops_findings for logs)
CREATE TABLE log_health_findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    finding_id TEXT UNIQUE NOT NULL,
    severity TEXT CHECK (severity IN ('critical', 'high', 'medium', 'low')),
    category TEXT CHECK (category IN ('rotation_spike', 'error_spike', 'backup_failure', 'disk_space')),
    agent TEXT,
    status TEXT DEFAULT 'open',
    detected_at TEXT DEFAULT (datetime('now')),
    current_value TEXT,
    baseline_value TEXT,
    threshold_value TEXT,
    description TEXT
);
```

**Cron Schedule:**
```cron
# Calculate baselines every Sunday at 3:30am (after log cleanup)
30 3 * * 0 cd ~/.hermes/ops_council && python3 agents/log_monitor.py --baseline

# Check log health hourly
0 * * * * cd ~/.hermes/ops_council && python3 agents/log_monitor.py --check
```

**Integration with ops_status:**
Log health findings automatically appear in status reports alongside OPS-XXX findings. Query with:
```sql
SELECT * FROM log_health_findings WHERE status = 'open' ORDER BY severity;
```

### Critical Log Pattern Monitoring (M4)

Beyond baseline-based alerting, `log_monitor.py` supports immediate pattern matching for known-critical errors:

**Configuration:** `~/.hermes/ops_council/critical_log_patterns.json`
```json
{
  "patterns": [
    {
      "id": "TG_POLL_CONFLICT",
      "pattern": "Conflict: terminated by other getUpdates request",
      "severity": "critical",
      "category": "telegram_polling_conflict",
      "alert_threshold_count": 3,
      "alert_threshold_window_minutes": 10,
      "description": "Multiple Telegram bots polling with same token"
    }
  ]
}
```

**Behavior:**
- `check_critical_patterns()` reads the JSON file and matches **regex patterns** against the last 500 lines of `~/.hermes/logs/errors.log`
- Patterns include timestamp parsing to enforce the lookback window
- When threshold is crossed, alerts are:
  1. **Persisted** to `log_health_findings` (category comes from the pattern definition)
  2. **Printed** in the human-readable report under 🚨 Critical Patterns
  3. **Published** as Valkey events via `hermes_events.publish_anomaly()`
  4. **Written to `service_health` table** as `critical_pattern/<ID>` rows for dashboard visibility

**Schema support:** The `log_health_findings.category` CHECK constraint includes: `telegram_polling_conflict`, `telegram_connection_failure`, `ziti_tunnel_failure`, `database_corruption`, `memory_exhaustion`, `disk_full`.

**Adding a new pattern:** Edit `critical_log_patterns.json` → run `log_monitor.py --check` → verify findings appear in DB and report. No code changes needed for new regex patterns.

**CRITICAL PITFALL — Regex vs Substring Matching:**
The original implementation used `pattern_str.lower() in line.lower()` (substring match). This silently fails on regex patterns like `"ziti-edge-tunnel.*failed|ziti tunnel.*error"` or `"database is locked|IntegrityError|database disk image is malformed"`. The fix is `re.search(pattern_str, line, re.IGNORECASE)`. Always use regex matching when the pattern config contains metacharacters (`.*`, `|`, etc.).

**CRITICAL PITFALL — Cron Frequency for Real-Time Alerts:**
The original `log_monitor.py` cron was `0 6 * * *` (daily at 6AM). For immediate alerting on critical patterns (polling conflicts, DB corruption, memory exhaustion), this is far too slow. Critical pattern monitoring should run every 10 minutes: `*/10 * * * *`.

**Dashboard Wiring Pattern:**
Critical pattern alerts must write to the `service_health` table (same schema as `service_health_collector.py`) so they appear in the ops dashboard alongside systemd services:

```python
def update_service_health_for_patterns(alerts: List[Dict]):
    """Write critical pattern alerts to service_health table."""
    now = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        for alert in alerts:
            pattern_id = alert['pattern_id']
            service_key = f"critical_pattern/{pattern_id}"
            status = "down" if alert['severity'] == 'critical' else "degraded"
            error = f"{pattern_id}: {alert['description']} — {alert['match_count']} matches in {alert['window_minutes']}m (threshold: {alert['threshold']})"
            
            conn.execute("""
                INSERT INTO service_health (service_name, display_name, check_type, check_target, expected_result, last_check_at, last_status, last_error, consecutive_failures, is_critical, alert_after_failures, node)
                VALUES (?, ?, 'log_pattern', ?, 'no_matches', ?, ?, ?, 1, 1, 1, 'local')
                ON CONFLICT(service_name) DO UPDATE SET
                    last_check_at = excluded.last_check_at,
                    last_status = excluded.last_status,
                    last_error = excluded.last_error,
                    consecutive_failures = consecutive_failures + 1
            """, (service_key, f"Critical Pattern: {pattern_id}", pattern_id, now, status, error))
        conn.commit()
```

---

## Structured Logging & Log Management

**New in v1.1.0:** Comprehensive logging system with rotation and unified viewer.

### logging_config.py

Centralized logging with JSON output and automatic rotation:

```python
from logging_config import get_logger

logger = get_logger("custodian")  # or "steward", "verifier", "archivist"

# Usage
logger.info("Starting collection", extra={"metrics_count": 5})
logger.error("Database failed", extra={"error": str(e)}, exc_info=True)
```

**Features:**
- JSONL format (structured, queryable)
- Automatic rotation: 10 MB per file, 5 backups kept
- Console output for cron visibility (WARN+ only)
- Weekly cleanup of logs older than 30 days

### Log Viewer Tool

```bash
# View recent logs
python3 agents/log_viewer.py --recent 20

# Search errors since 1 hour ago
python3 agents/log_viewer.py --level ERROR --since "1 hour ago"

# Show statistics
python3 agents/log_viewer.py --stats

# Export to JSON
python3 agents/log_viewer.py --recent 100 --format json --output report.json
```

### Complete Cron Schedule

```cron
# Custodian: metrics every 5 minutes
*/5 * * * * cd ~/.hermes/ops_council && python3 agents/custodian.py --once >> logs/custodian.log 2>&1

# Steward: daily maintenance
30 8 * * * cd ~/.hermes/ops_council && python3 agents/steward.py --maintenance >> logs/steward.log 2>&1

# Verifier: backup at 2am
0 2 * * * cd ~/.hermes/ops_council && python3 agents/verifier.py --full >> logs/verifier.log 2>&1

# Archivist: dashboard refresh every 5 minutes
*/5 * * * * cd ~/.hermes/ops_council && python3 agents/ops_archivist.py >> logs/archivist.log 2>&1

# Steward: auto-queue check hourly
15 * * * * cd ~/.hermes/ops_council && python3 agents/steward.py --auto-queue >> logs/steward_auto.log 2>&1

# Log cleanup (weekly, Sundays 3am)
0 3 * * 0 cd ~/.hermes/ops_council && python3 logging_config.py --cleanup 30

# Baseline recalibration (weekly, Sundays 5am)
0 5 * * 0 cd ~/.hermes/ops_council && python3 scripts/recalibrate_baselines.py >> logs/recalibration.log 2>&1
```

---

## Database Schema

### Database Location
```
~/.hermes/ops_council/ops.db
```

### Key Tables

| Table | Purpose |
|-------|---------|
| `ops_findings` | OPS-XXX tagged findings (maintenance tasks) |
| `system_metrics` | Time-series data (5-min intervals) |
| `metric_baselines` | Rolling baseline calculations |
| `backup_history` | Backup runs and validation status |
| `update_queue` | Pending package updates |
| `preflight_checks` | Safety check logs |
| `anomaly_events` | Active and historical anomalies |
| `log_health_findings` | Log monitor alerts |
| `log_rotation_events` | Log rotation tracking |
| `service_health` | Service-level health check results (see `references/service-health-integration.md` for schema + read/write pattern) |

### Useful Queries

**Current system status:**
```sql
SELECT metric_name, value, unit, timestamp 
FROM latest_metrics 
ORDER BY metric_name;
```

**Open operations findings:**
```sql
SELECT finding_id, severity, title, status, detected_at 
FROM ops_findings 
WHERE status = 'open' 
ORDER BY severity, detected_at DESC;
```

**Pending package updates:**
```sql
SELECT package_name, current_version, available_version, priority, discovered_at 
FROM update_queue 
WHERE status = 'pending' 
ORDER BY priority;
```

**Recent backup status:**
```sql
SELECT completed_at, file_count, status, validation_status 
FROM backup_history 
ORDER BY completed_at DESC 
LIMIT 5;
```

**Log health issues:**
```sql
SELECT finding_id, severity, category, agent, detected_at 
FROM log_health_findings 
WHERE status = 'open' 
ORDER BY severity;
```

**Unacknowledged anomalies (24h):**
```sql
SELECT COUNT(*) FROM anomaly_events 
WHERE acknowledged = 0 
AND detected_at > datetime('now', '-24 hours');
```

### Views
- `latest_metrics` - Current values for all metrics with proper timestamp
- `ops_auto_approval_queue` - Findings eligible for auto-approval

### Index Optimization for Time-Series Queries

The `latest_metrics` view and the `calculate_baselines()` 5-day window queries are hot paths; without composite indexes they scan the ever-growing `system_metrics` table.

Add these indexes once (use a long `busy_timeout` because cron writers hold the WAL):

```sql
CREATE INDEX IF NOT EXISTS idx_system_metrics_name_ts
    ON system_metrics(metric_name, timestamp);

CREATE INDEX IF NOT EXISTS idx_system_metrics_name_node_ts_desc
    ON system_metrics(metric_name, node, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_anomaly_metric_active_started
    ON anomaly_events(metric_name, is_active, event_started_at DESC);

CREATE INDEX IF NOT EXISTS idx_service_health_history_service_time
    ON service_health_history(service_id, check_timestamp DESC);
```

Also update the weekly retention cron to keep the query planner stats fresh after `VACUUM`:

```cron
30 2 * * 0 sqlite3 /home/HERMES_USER/.hermes/ops_council/ops.db \
  "DELETE FROM system_metrics WHERE timestamp < datetime('now', '-30 days'); VACUUM; ANALYZE;" \
  >> /home/HERMES_USER/.hermes/ops/logs/db_retention.log 2>&1
```

See [`references/ops-db-indexing-and-maintenance.md`](references/ops-db-indexing-and-maintenance.md) for the one-time optimization script, the weekly maintenance script, and verification queries.

### Important Column Mappings

See `references/schema-query-pitfalls.md` for the complete list of column-name traps, the manual baseline recalibration procedure, **and the retired-service-rows-cause-degraded-topology pitfall (§service_health)**.

**backup_history table:**
- `completed_at` - When backup finished (not `backup_time` or `timestamp`)
- `file_count` - Number of files backed up (not `files_backed_up`)
- `status` - 'success', 'failed', 'in_progress'
- `validation_status` - 'passed', 'failed', or NULL if pending

**update_queue table:**
- `package_name` - Package name (not `name`)
- `available_version` - New version available (not `new_version`)
- `priority` - 'security', 'critical', 'important', 'normal'
- `status` - 'pending', 'approved', 'executed', 'failed'

**system_metrics table:**
- `metric_type` - 'performance', 'temperature', 'network', 'capacity', 'system'
- `metric_name` - e.g., 'cpu_percent', 'memory_percent', 'latency_google_dns_ms'
- `unit` - 'percent', 'celsius', 'ms', 'tb', 'count'

## Deployment

### Systemd Service (Custodian)
```ini
[Unit]
Description=Ops Council Custodian

[Service]
Type=simple
ExecStart=/path/to/custodian.py
Restart=always
MemoryLimit=256M
CPUQuota=30%
```

### Cron Jobs
```cron
# Maintenance (updates, cleanup)
30 8 * * * steward.py --maintenance

# Backup + validation
0 2 * * * verifier.py --full

# Dashboard refresh
*/5 * * * * ops_archivist.py --dashboard

# Auto-approval check
15 * * * * steward.py --auto-queue
```

## Integration Points

### From Security Council
- Consumes security finding severity for update prioritization
- Avoids duplicating package monitoring (complements with timing/dependency focus)

### To User
- Telegram: `/ops_status`, `/ops_approve OPS-XXX`
- Dashboard: Static HTML
- Reports: Daily Markdown

### To Remote Nodes
Extending coverage to distributed agents (e.g. Hermes-SI over OpenZiti) requires SSH key pre-authorization before automated collection can begin. See [`references/remote-node-monitoring.md`](references/remote-node-monitoring.md) for the full procedure, known pitfalls, and implementation checklist.

#### Remote Node Backup Orchestration

The remote nodes need the same two-layer backup coverage as PRIMARY_NODE:

1. **Local full backup** on the remote node (`backup_hermes_daily.sh` → tar.zst, daily at 02:00)
2. **Remote config validation** from PRIMARY_NODE (SSH-based config pull into git repo + `ops.db` tracking with `node` discriminator)

Before declaring a node has no backups, check **all** cron locations: user crontab, `/etc/crontab`, `/etc/cron.d/`, `/etc/cron.daily/`, `/etc/cron.weekly/`, and systemd timers. A node may have system-level backup jobs invisible to `crontab -l`.

#### Retiring Collectors: Dependency Audit Checklist

Before removing `custodian.py`, `si_collector.py`, `controller_collector.py`, or `service_health_collector.py`:

1. **Check for a systemd service pointing to it** — the old `custodian.py` was `ExecStart` of `ops-custodian.service` (PID 1556). Stopping only the cron entry leaves the daemon running, creating duplicate writes.
2. **Check crontab** for the script filename.
3. **Check shell scripts** for references (`find ~/.hermes -name "*.sh" -exec grep -l "custodian" {} \;`).
4. **Read the script** for hidden functionality — `custodian.py` contained `BaselineCalculator`, `AnomalyDetector`, and cron health checks that the unified collector must replicate.
5. **Clean sequence:** `systemctl --user stop/disable` → remove systemd unit → remove crontab line → rename to `.retired` (keep 1 week).

**Full audit checklist and retirement sequence:** See `references/unified-collector-cpu-sampling.md` § "Retiring Legacy Scripts: Dependency Audit Checklist".

### Working Remote Collector Implementation (DEPRECATED — see unified collector)

These scripts are retired as of 2026-06-10. `unified_collector.py` performs all remote collection in parallel via `ThreadPoolExecutor`:

**Historical reference only** (for rolled-back deployments):

~~Remote node metrics collection via SSH-based collectors that store into PRIMARY_NODE `ops.db`:~~

~~**Hermes-SI Collector** (`~/.hermes/ops_council/agents/si_collector.py`):~~
```python
# RETIRED 2026-06-10 — logic merged into unified_collector.py
# SSH_KEY = "~/.ssh/HERMES_NODE"
# SSH_HOST = "HERMES_USER@HERMES_SI_IP"
# NODE_NAME = "HERMES_SI_NODE"
```

~~**Controller Collector** (`~/.hermes/ops_council/agents/controller_collector.py`):~~
```python
# RETIRED 2026-06-10 — logic merged into unified_collector.py
# SSH_KEY = "~/.ssh/HERMES_CONTROLLER_NODE"
# SSH_HOST = "HERMES_NODE@HERMES_CONTROLLER_NODE"
# NODE_NAME = "HERMES_CONTROLLER_NODE"
```

**Current pattern:** See `references/unified-collector-cpu-sampling.md` for the `ThreadPoolExecutor`-based parallel remote collection, `cpu_sampler.py` daemon, and crontab stagger table.

See [`references/remote-node-backup-orchestration.md`](references/remote-node-backup-orchestration.md) for the full deployment recipe, `si_backup_validator.py` pattern, and troubleshooting guide.

## Key Design Decisions

### Why Not Use Existing Tools?
**Nagios/Prometheus:** Heavy, require infrastructure, don't understand RPi specifics (thermal, SD wear)  
**Cron scripts:** No coordination, no rollback, no baselines  
**Ansible:** Push-based, not autonomous, no learning

### Why Git for Backups?
- Version history built-in
- Deduplication (only changed files)
- Integrity verification (git fsck)
- Easy manual inspection
- Familiar tooling

### Why Static Dashboard?
- No runtime dependencies
- Works offline
- Zero attack surface
- Portable (scp to phone/laptop)

## Manual Package Update Execution

When auto-approval is blocked (active sessions, safety checks), execute updates manually:

### 1. Scan for updates
```bash
cd ~/.hermes/ops_council
python3 agents/steward.py --scan
```

### 2. View pending packages
```bash
python3 -c "
import sqlite3
conn = sqlite3.connect('ops.db')
cursor = conn.cursor()
cursor.execute('''
    SELECT package_name, current_version, available_version, priority 
    FROM update_queue 
    WHERE status = 'pending'
    ORDER BY 
        CASE priority 
            WHEN 'critical' THEN 1 
            WHEN 'important' THEN 2 
            ELSE 3 
        END
''')
for r in cursor.fetchall():
    print(f'[{r[3]}] {r[0]}: {r[1]} -> {r[2]}')
conn.close()
"
```

### 3. Install packages (critical first)
```bash
# Install critical updates
sudo apt install -y openssl openssl-provider-legacy libssl3t64

# Install remaining updates
sudo apt upgrade -y
```

### 4. Mark as completed in database
```bash
python3 -c "
import sqlite3
conn = sqlite3.connect('ops.db')
cursor = conn.cursor()
cursor.execute(\"UPDATE update_queue SET status = 'completed', executed_at = datetime('now') WHERE status = 'pending'\")
conn.commit()
conn.close()
"
```

### 5. Multi-Node Updates (Remote Nodes via SSH)

The Steward only runs `apt` on the local PRIMARY_NODE node. Remote nodes (Hermes-SI, HERMES_CONTROLLER_NODE) require manual SSH update execution using their respective SSH keys:

**Hermes-SI (HERMES_SI_IP):**
```bash
ssh -i ~/.ssh/HERMES_NODE -o StrictHostKeyChecking=no HERMES_USER@HERMES_SI_IP \
  "sudo DEBIAN_FRONTEND=noninteractive apt-get update -qq && \
   sudo DEBIAN_FRONTEND=noninteractive apt-get upgrade -y \
     -o Dpkg::Options::='--force-confdef' -o Dpkg::Options::='--force-confold'"
```

**HERMES_CONTROLLER_NODE (DigitalOcean droplet):**
```bash
ssh -i ~/.ssh/HERMES_CONTROLLER_NODE -o StrictHostKeyChecking=no HERMES_NODE@HERMES_CONTROLLER_NODE \
  "sudo DEBIAN_FRONTEND=noninteractive apt-get update -qq && \
   sudo DEBIAN_FRONTEND=noninteractive apt-get upgrade -y \
     -o Dpkg::Options::='--force-confdef' -o Dpkg::Options::='--force-confold'"
```

After updating remote nodes, mark their entries as completed in PRIMARY_NODE's ops.db (the remote collectors write to PRIMARY_NODE's database). All pending entries across all nodes can be bulk-marked with the SQL in Step 4.

**Key detail:** `DEBIAN_FRONTEND=noninteractive` with `--force-confdef --force-confold` prevents apt from hanging on debconf prompts when running over SSH without a TTY.

**Pitfall: Steward can't remotely push updates.** The Steward's auto-approval only works for PRIMARY_NODE-local packages because it runs `apt` locally. Remote node updates are detected by collectors (si_collector.py, controller_collector.py) but those scripts only write to ops.db — they don't trigger apt on the remote node. If a user asks "why aren't updates being auto-applied on SI/Controller?", the answer is: the Steward doesn't have a remote execution path for apt. Updates must be applied via SSH or a remote update agent would need to be added.

---

## Usage Examples

### Check System Status
```bash
python3 agents/custodian.py --once  # Collect metrics now
python3 agents/ops_archivist.py     # Regenerate dashboard
# Open: ~/.hermes/ops_council/dashboard/index.html
```

### Queue Updates
```bash
python3 agents/steward.py --scan          # Find updates
python3 agents/steward.py --auto-queue    # Auto-approve eligible
```

### Run Backup
```bash
python3 agents/verifier.py --full  # Backup + validate + test
```

### Telegram
```
/ops_status              # View open findings
/ops_approve OPS-001     # Approve maintenance
/ops_remediate OPS-001   # Execute approved task
```

### Cron Log vs Crontab Reality Check

**Symptom:** Log file shows repeated errors like `unrecognized arguments: --daily-report`, but crontab looks correct.

**Root Cause:** Cron logs are append-only. An old broken cron entry may have been fixed weeks ago, but the log still contains the old error spam at the top. You may be diagnosing a ghost.

**Fix:**
1. Check the **actual live crontab**, not the log:
   ```bash
   crontab -l | grep archivist
   ```
2. Check the **script's current CLI**:
   ```bash
   cd ~/.hermes/ops_council && python3 agents/ops_archivist.py --help
   ```
3. If the live crontab and `--help` agree, the log is stale. Clear it and run a test:
   ```bash
   > logs/daily_ops_report.log
   python3 agents/ops_archivist.py --report >> logs/daily_ops_report.log 2>&1
   tail logs/daily_ops_report.log
   ```

---

### Cost Monitoring Integration (2026-07-17)

The system health audit now includes OpenRouter cost monitoring. Key components:

**Cost Data Flow:**
```
OpenRouter Activity API → sync_openrouter.py (every 15min) → CAD SQLite DB
OpenRouter Credits API   → cost_bridge.py (every 15min) → cost-snapshot.json → SCP to controller
```

**Critical bug fixed (2026-07-17):** `sync_openrouter.py` was using `INSERT OR IGNORE` with a dedup ID based on `date + model`. But OpenRouter returns **multiple entries per model per day** (one per provider — e.g., 6 entries for glm-5.2 from streamlake, inceptron, baidu, alibaba, novita, unknown). Only the FIRST provider's cost was stored; the rest were silently skipped — DB showed $2.19 for a day that actually cost $22.23. Fix: aggregate all entries for the same `date + model` before inserting, and UPDATE existing records instead of skipping them.

**Cost audit findings to check:**
1. `glm-5.2` is typically 70% of spend ($361/30d) — it's the default interactive model, not cron jobs. User must decide on model switch (quality vs. cost).
2. Agents using `anthropic/claude-opus-4-8` ($15/$75 per 1M) as primary should be migrated to `claude-sonnet-5` ($3/$15) or `kimi-k3` ($3/$15) for non-critical tasks.
3. Deprecated model slugs (e.g., `google/gemini-2.0-flash-001`) cause 404 errors — update to successor slugs.
4. CAD Node.js server may show stale totals after DB writes — restart the server to refresh its DB connection.

---

## Troubleshooting

### AIOps Scheduler Stale Alerts

**Symptom:** Custodian reports "AIOps scheduler stale (Xm ago)" despite scheduler cron running correctly.

**Root Cause:** Scheduler functions updating database successfully but not logging activity. Custodian monitors log files, not database directly.

**Fix:** Add `log_message()` calls to both function entry and success paths in scheduler functions.

**Full debugging procedure:** See `references/aiops-scheduler-stale-debugging.md` for complete diagnostic steps, custodian detection logic, and prevention patterns.

---

### Silent Script Failure — Exit 0, Zero Output (Missing `__main__`)

**Symptom:** A cron job reports `last_status: ok` but delivers empty or templated output. The script runs manually and also returns exit code 0 with no output. Cron output files contain LLM-generated "success" text instead of actual script content.

**Root Cause:** The Python script lost its `if __name__ == "__main__"` entry point (or never had one). When executed, Python loads all function definitions and exits cleanly with code 0 — producing nothing on stdout. The cron agent, seeing no script output, falls back to stale training-template text.

**Diagnosis:**
```bash
# Run the script and check output
python3 scripts/daily_briefing.py morning 2>&1 | wc -c
# If 0 bytes, the script has no entry point

# Check for __main__ block
grep -n '__main__' scripts/daily_briefing.py
# If no match, that's the problem

# Check modify date vs. when briefings stopped
stat scripts/daily_briefing.py
```

**Fix:** Append an entry point that calls the orchestrator function:
```python
def main():
    briefing_type = sys.argv[1] if len(sys.argv) > 1 else "morning"
    print(generate_briefing(briefing_type))

if __name__ == "__main__":
    sys.exit(main())
```

**Prevention:**
- Before modifying long-running scripts, verify the `__main__` block exists
- After any edit to a cron script, run it manually and confirm non-zero stdout
- Use `wc -c` on output, not just `echo $?` — exit 0 with 0 bytes is a silent failure

---

### Cron Job Script Path Restriction

**Symptom:** `hermes cron create` rejects the script path with:
```
Script path must be relative to ~/.hermes/scripts/. Got absolute or home-relative path
```
or
```
Script path escapes the scripts directory via traversal
```

**Root Cause:** The Hermes cron subsystem requires scripts to live directly in `~/.hermes/scripts/`. Symlinks are accepted, but relative paths that traverse upward (`../`) or absolute paths are rejected.

**Fix:** Place a wrapper script in `~/.hermes/scripts/`:
```python
#!/usr/bin/env python3
# ~/.hermes/scripts/workflow_monitor_wrapper.py
import os, sys
from pathlib import Path
os.chdir(Path.home() / ".hermes" / "ops_council")
sys.path.insert(0, str(Path.home() / ".hermes" / "ops_council" / "agents"))
import workflow_monitor
sys.exit(workflow_monitor.main())
```

Then create the cron job referencing just the filename:
```bash
hermes cron create --name workflow-monitor --schedule "5 7,21 * * *" \
  --script workflow_monitor_wrapper.py --no-agent --deliver local
```

---

### Critical Bug: Backup Recursion (FIXED)

**Symptom:** Verifier fails with `Errno 36: File name too long` and log shows deeply nested paths like:
```
backups/home/user/.hermes/ops_council/backups/home/user/.hermes/ops_council/...
```

**Root Cause:** `BACKUP_TARGETS` included `~/.hermes/ops_council` (parent of `backups/`). When `copy_targets()` copied this directory, it recursively copied the backup destination into itself, creating infinite nesting until filesystem limits were hit.

**Fix Applied:**
1. **Exclude ops_council from targets:** Removed `~/.hermes/ops_council` from `BACKUP_TARGETS`
2. **Add runtime recursion guard:**
```python
def copy_targets(self):
    for target_path, target_type in BACKUP_TARGETS:
        source = Path(target_path)
        # CRITICAL: Skip if source is within backup_dir
        try:
            source.relative_to(self.backup_dir)
            continue  # Skip - would cause recursion
        except ValueError:
            pass  # Safe to copy
```
3. **Add path length validation:**
```python
def _is_safe_to_copy(self, dest: Path) -> bool:
    MAX_PATH_LEN = 3500  # EXT4 limit is 4096
    MAX_NAME_LEN = 240   # EXT4 limit is 255
    return len(str(dest)) <= MAX_PATH_LEN and len(dest.name) <= MAX_NAME_LEN
```

**Prevention:** Always exclude backup destinations from backup sources. Use runtime guards as defense-in-depth.

---

### Missing Latency Metrics

**Symptom:** Network latency shows N/A in dashboard/status reports.

**Root Cause:** The Custodian agent (which collects latency via ICMP ping) was not scheduled in crontab.

**Fix:** Add to crontab:
```cron
*/5 * * * * cd ~/.hermes/ops_council && python3 agents/custodian.py --once >> logs/custodian.log 2>&1
```

**Verification:** After 5 minutes, check database:
```sql
SELECT metric_name, value FROM system_metrics 
WHERE metric_name LIKE '%latency%' ORDER BY timestamp DESC;
```

---

### Database INSERT Errors (Custodian)

**Symptom:** Log shows `Error: NOT NULL constraint failed: system_metrics.metric_type` every 5 minutes. Metrics appear stale in dashboard.

**Root Cause:** The INSERT statement was missing the `metric_type` column (NOT NULL constraint) when storing metrics.

**Fix:** Update INSERT in `custodian.py`:
```python
# Determine metric type from name
metric_type = ('performance' if 'cpu' in metric_name or 'memory' in metric_name 
               else 'temperature' if 'temp' in metric_name 
               else 'network' if 'latency' in metric_name 
               else 'capacity' if 'tb' in metric_name 
               else 'system')

# Include metric_type in INSERT
conn.execute('''
    INSERT INTO system_metrics (metric_type, metric_name, value, unit, ...)
    VALUES (?, ?, ?, ?, ...)
''', (metric_type, metric_name, value, ...))
```

**Check:** After fix, query should show recent metrics:
```sql
SELECT timestamp, metric_type, metric_name, value FROM system_metrics
ORDER BY timestamp DESC LIMIT 5;
```

---

### Health Check SQL: consecutive_failures Never Resets

**Symptom:** A service recovers and reports `status='up'`, but its `consecutive_failures` counter keeps incrementing. The dashboard continues to show degraded status and alerts keep firing even though the service is healthy.

**Root Cause:** The `ON CONFLICT(...) DO UPDATE SET` clause always increments `consecutive_failures` regardless of the new status:

```sql
ON CONFLICT(service_name) DO UPDATE SET
    consecutive_failures = service_health.consecutive_failures + 1
```

This means every health check run — even successful ones — adds to the failure count. The counter becomes a monotonically increasing "total checks" metric rather than a "consecutive bad checks" metric.

**Fix:** Use a `CASE` expression to reset the counter on success:

```sql
ON CONFLICT(service_name) DO UPDATE SET
    last_check_at = excluded.last_check_at,
    last_status = excluded.last_status,
    last_error = excluded.last_error,
    consecutive_failures = CASE WHEN excluded.status = 'up' THEN 0 ELSE service_health.consecutive_failures + 1 END,
    status = excluded.status
```

**Verification:**
```sql
-- After a successful health check, failures should be 0
SELECT service_name, status, consecutive_failures
FROM service_health
WHERE service_name = 'codex_audit';
-- Expected: status='up', consecutive_failures=0
```

**Prevention:** When writing health check persistence logic, always ask: "Does this counter reset on recovery?" If not, add the `CASE` expression.

---

### Backup Validation Failures

**Symptom:** Validation reports "Missing: .hermes/config.yaml" even though file exists.

**Root Cause:** The `BackupValidator` checked for paths relative to backup root, but files are stored with full home structure: `home/<user>/.hermes/config.yaml`, not `.hermes/config.yaml`.

**Fix:** Update critical file paths in `validate_latest()`:
```python
critical_files = [
    'home/HERMES_USER/.hermes/config.yaml',  # Include full path
    'etc/ssh/sshd_config',
]
```

Also fix test_restore path:
```python
test_file = 'home/HERMES_USER/.hermes/config.yaml'
```

---

### Missing Latency Metrics

**Symptom:** Network latency shows N/A in dashboard/status reports.

**Root Cause:** The Custodian agent (which collects latency via ICMP ping) was not scheduled in crontab.

**Fix:** Add to crontab:
```cron
*/5 * * * * cd ~/.hermes/ops_council && python3 agents/custodian.py --once >> logs/custodian.log 2>&1
```

**Verification:** After 5 minutes, check database:
```sql
SELECT metric_name, value FROM system_metrics 
WHERE metric_name LIKE '%latency%' ORDER BY timestamp DESC;
```

---

### Git Identity Errors

**Symptom:** Backup fails with "Please tell me who you are" or "Author identity unknown"

**Fix:** Configure git identity in backup repo:
```bash
cd ~/.hermes/ops_council/backups
git config user.email "hermes@localhost"
git config user.name "Hermes Ops Council"
```

---

### Database Not Found Errors

**Symptom:** "Database not found at ~/.hermes/ops_council/state.db"

**Root Cause:** Looking for wrong database file. The Operations Council uses `ops.db`, not `state.db`.

**Fix:** Use correct path:
```python
db_path = os.path.expanduser("~/.hermes/ops_council/ops.db")
```

---

### Context Summary Completion Claims Are Unreliable

**Symptom:** A compacted context summary states that work (e.g., M2, M4) is "completed" or "done", but when you check the actual files, the epics are still `in_progress` and the implementations are incomplete or broken.

**Root Cause:** Context compaction summarizes prior conversation state. If the prior session ended before fully completing work — or if the summarizer inferred completion from partial progress — the summary can falsely claim things are done. This is especially dangerous when the summary says "M4: DB persistence, report surfacing, Valkey events — all live" but the actual code has broken regex matching and daily cron.

**Fix:**
1. **Never trust completion claims in context summaries.** Always verify by checking:
   - PMOrg epic status: `SELECT epic_id, status FROM pm_epics WHERE epic_id LIKE 'epic_m%'`
   - Actual file contents: `grep`, `cat`, or `read_file` the implementation
   - Cron schedules: `crontab -l | grep <script>`
   - Manual test run: `python3 <script> --check`
2. **If the summary claims completion but files disagree**, treat the work as `in_progress` and create new PMOrg tasks for the real remaining work.
3. **After fixing**, update the context summary retroactively by updating PMOrg and wiki docs so the next compaction is accurate.

**Real-world example (2026-06-04):** Context summary claimed M2 (`gateway_e2e_probe.py`) was "built, scheduled, verified UP" and M4 (`log_monitor.py`) had "DB persistence, report surfacing, Valkey events — all live". In reality:
- M2 probe existed but was sequential (not parallelized as requested)
- M4 had broken substring matching instead of regex, daily cron instead of 10-min, and no `service_health` wiring
Both epics were still `in_progress` in PMOrg. The fix required creating new tasks and delegating to sub-agents.

---

### Parallel Health Check Pattern (ThreadPoolExecutor)

**Use case:** Multiple independent health checks (API calls, file checks, process checks) that each have I/O latency. Running them sequentially wastes wall-clock time.

**Pattern:**
```python
import concurrent.futures

def run_probe(publish_events: bool = False) -> Dict[str, Any]:
    token = _get_bot_token()
    chat_id = _get_chat_id()
    
    report = {"timestamp": datetime.now(timezone.utc).isoformat(), "overall_status": "up", "checks": []}
    
    if not token:
        # handle missing token
        return report
    
    _init_db()
    
    # Submit all checks in parallel
    check_functions = {
        "api_reachability": lambda: check_api_reachability(token),
        "outbound_message": lambda: check_outbound_message(token, chat_id),
        "inbound_polling": lambda: check_inbound_polling(token),
    }
    
    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3, thread_name_prefix="e2e_probe") as executor:
        futures = {name: executor.submit(fn) for name, fn in check_functions.items()}
        for name, future in futures.items():
            try:
                results[name] = future.result(timeout=30)
            except Exception as e:
                results[name] = {"check_name": name, "status": "down", "latency_ms": 0, "error": str(e), "details": {}}
    
    # Process results in deterministic order for consistent output
    for name in ["api_reachability", "outbound_message", "inbound_polling"]:
        check = results[name]
        report["checks"].append(check)
        _record_result(check["check_name"], check["status"], check["latency_ms"], check["error"], check["details"])
        if publish_events:
            _publish_event(check["check_name"], check["status"], check["error"], check["details"])
        
        # Aggregate overall status: down > degraded > unknown > up
        if check["status"] == "down":
            report["overall_status"] = "down"
        elif check["status"] == "degraded" and report["overall_status"] != "down":
            report["overall_status"] = "degraded"
        elif check["status"] == "unknown" and report["overall_status"] not in ("down", "degraded"):
            report["overall_status"] = "unknown"
    
    return report
```

**Key preservation points:**
- Per-check timeouts live inside each worker thread (urllib timeout, not future timeout)
- Unhandled exceptions in threads are caught and mapped to `status: down`
- DB upserts and Valkey events run identically on each check result
- `overall_status` aggregation stays `down > degraded > unknown > up`
- Results are reassembled in deterministic order so `print_report()` output is consistent

---

### AIOps Missing Table Errors (escalation_engine)

**Symptom:** Cron logs show repeated `ERROR:escalation_engine:Error escalating incident <id>: no such table: incident_escalation_log` every 15 minutes, sometimes for weeks.

**Root Cause:** The production `aiops.db` was missing tables that `escalation_engine.py` tries to write to on every auto-approval run:
- `incident_escalation_log`
- `security_notifications`
- `problem_approval_log`

These tables exist in the test schema (`tests/test_aiops.py`) but were never created in the production database. When `escalate_incident()` runs, the `INSERT` fails, the exception is caught and logged, but the incident status is never updated to `IN_PROGRESS` — so the next cron cycle retries the same incident again.

**Diagnosis:**
```bash
# Check which tables exist
sqlite3 ~/.hermes/aiops/database/aiops.db ".tables"

# Check for repeated errors
tail -50 ~/.hermes/aiops/cron/logs/scheduler.log | grep "no such table"
```

**Fix:** Create the missing tables using the schema from the test suite:
```sql
CREATE TABLE IF NOT EXISTS incident_escalation_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT,
    escalated_to TEXT,
    escalation_reason TEXT,
    escalated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (incident_id) REFERENCES incidents(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS security_notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id TEXT NOT NULL,
    notification_type TEXT,
    priority_level TEXT,
    message TEXT,
    notified_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (incident_id) REFERENCES incidents(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS problem_approval_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    problem_id TEXT NOT NULL,
    approved_by TEXT,
    approved_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    is_auto_approve BOOLEAN DEFAULT FALSE,
    FOREIGN KEY (problem_id) REFERENCES problems(id) ON DELETE CASCADE
);
```

**After fix:** Run the auto-approval check manually to clear the backlog:
```bash
cd ~/.hermes/aiops && python3 cron/scheduler.py auto-approval
```

**Verification:** All stale `NEW` incidents should transition to `IN_PROGRESS`, and the error should stop appearing in logs.

---

### Cron Job Failures (Wrong Filenames)

**Symptom:** Backups stop running. Latest backup is days/weeks old. Logs show:
```
python3: can't open file '/home/user/.hermes/ops_council/agents/ops_verifier.py': [Errno 2] No such file or directory
```

**Root Cause:** Filename drift between deployment and documentation. Actual agent files are named `verifier.py`, `custodian.py`, `steward.py` - but cron may reference `ops_verifier.py`, etc.

**Fix:** Verify actual filenames and update crontab:
```bash
# Check actual agent filenames
ls ~/.hermes/ops_council/agents/*.py

# Check current cron entries
crontab -l | grep ops_council

# Remove broken entries and re-add correct ones
(crontab -l | grep -v "ops_council") | crontab -
cat << 'EOF' | crontab -
# Hermes Ops Council
0 2 * * * cd ~/.hermes/ops_council && python3 agents/verifier.py --full >> logs/verifier.log 2>&1
*/5 * * * * cd ~/.hermes/ops_council && python3 agents/custodian.py --once >> logs/custodian.log 2>&1
*/5 * * * * cd ~/.hermes/ops_council && python3 agents/ops_archivist.py --dashboard >> logs/archivist.log 2>&1
30 8 * * * cd ~/.hermes/ops_council && python3 agents/ops_archivist.py --daily-report >> logs/daily_report.log 2>&1
EOF
```

**Verification:** Run a manual backup to confirm:
```bash
cd ~/.hermes/ops_council && python3 agents/verifier.py --full
```

---

### "No such column" Errors

**Symptom:** Query fails with `sqlite3.OperationalError: no such column: 'timestamp'` or similar.

**Root Cause:** Using wrong column names from outdated documentation or assumptions.

**Common mistakes:**
- `backup_time` → use `completed_at`
- `files_backed_up` → use `file_count`
- `name` → use `package_name`
- `new_version` → use `available_version`

**Fix:** Always inspect actual schema before writing queries:
```sql
PRAGMA table_info(backup_history);
PRAGMA table_info(update_queue);
PRAGMA table_info(ops_findings);
PRAGMA table_info(anomaly_events);
```

Or see "Database Schema" section above for verified column mappings.

---

### Stale Baseline Flood (All Metrics Anomalous)

**Symptom:** Dashboard shows 10–15 active anomalies for every metric (cpu, memory, disk, temp, latency, load). Nothing is actually wrong — the system is healthy.

**Root Cause:** `metric_baselines` was seeded from an idle initial deployment period (e.g., disk at 2%, memory at 6%, near-zero load). After real workloads begin, every reading exceeds those stale thresholds.

**Diagnosis:** Check if ALL metrics are anomalous simultaneously:
```sql
SELECT COUNT(DISTINCT metric_name) FROM anomaly_events WHERE is_active = 1;
-- If this equals ~12 (all tracked metrics), it's a baseline problem, not a system problem.
```

**Fix:** Recalculate baselines from recent history and clear stale anomalies. Use the script at `scripts/recalibrate_baselines.py` (see reference below), or run manually:
```bash
cd ~/.hermes/ops_council
python3 scripts/recalibrate_baselines.py
```

**Post-fix verification:** After recalibration, wait one custodian cycle (5 min) and confirm:
```sql
SELECT COUNT(*) FROM anomaly_events WHERE is_active = 1;
-- Should drop to 0 or near 0.
```

**Prevention:** A weekly auto-recalibration cron now runs Sundays at 05:00 (`0 5 * * 0`). If anomaly count stays >10 for 3+ consecutive days, verify the cron is active (`crontab -l | grep recalibration`) and run manually if needed.

**Full manual recalibration procedure:** See `references/baseline-recalibration.md` for the exact Python/SQL sequence used successfully in session 2026-05-12.

---

### Multi-Node Monitoring Schema Gaps

When monitoring remote nodes (e.g., `HERMES_SI_NODE`, `HERMES_CONTROLLER_NODE`) via SSH collectors, several local-only tables and counters create blind spots:

**1. `anomaly_events` table lacks a `node` column**

**Symptom:** Cross-node anomaly queries fail with `sqlite3.OperationalError: no such column: node`. You cannot filter anomalies by node or correlate node-specific anomaly floods.

**Fix:** Add `node` column and backfill:
```sql
ALTER TABLE anomaly_events ADD COLUMN node TEXT DEFAULT 'HERMES_NODE';
UPDATE anomaly_events SET node = 'HERMES_NODE' WHERE node IS NULL;
```
Update the `custodian.py` INSERT to include `node` (derive from hostname or config).

**2. `service_health` only tracks remote-node services**

**Symptom:** PRIMARY_NODE local systemd services (`hermes-gateway`, `ops-custodian`, `security-sentinel`, `mem-watch`) are not in `service_health`, so the dashboard and topology view show them as missing.

**Fix:** Add a PRIMARY_NODE local service collector (can be a lightweight systemd scraper in the same cron as the remote collectors, or add a `--local` mode to an existing collector). Insert rows with `node = 'HERMES_NODE'`.

**3. Quick Stats / manual counters desync from file reality**

**Symptom:** The "Pending" count in `lincollector.md` Quick Stats or similar summary counters disagree with regex-based counts. Same root cause as lincollector script drift.

**Fix:** Treat all Quick Stats counters as advisory. Always verify with direct database/file queries before making threshold-based decisions.

### Dashboard Hosting on Remote Public-Facing Nodes

When the primary hub (e.g., `HERMES_NODE`) has no public IP, host the unified topology dashboard on a remote node that does (e.g., a cloud droplet running the Ziti controller).

**Why this pattern:** The remote node is already publicly reachable, has stable uptime, and doesn't compete with the Pi for SD-card I/O or RAM. Running a lightweight FastAPI app consumes <50 MB RAM.

**Auth pattern:** Google OAuth 2.0 — free, no static passwords, no infrastructure cost. Only whitelisted Google accounts are authorized. See `references/dashboard-hosting-governance.md` for the full FastAPI + `authlib` pattern, callback URI setup, and session management.

**HTTPS requirement:** Google OAuth "In production" mode requires `https://` scheme. Use a self-signed certificate on the droplet (browsers will show a warning you click through).

**nip.io workaround:** If Google rejects raw IP redirect URIs, use `nip.io` (e.g., `https://161-35-120-171.nip.io:8443/auth/callback`). It resolves to the same IP but looks like a domain to Google.

**Layout pattern (confirmed):**
1. Topology map (full width, top) — green/red per node, connection links
2. Cost dashboard (inline or link)
3. AIOps incidents & problems (severity-ordered)
4. Ops status (metrics per node, findings, updates)
5. Memory / other metrics

**Data flow:** PRIMARY_NODE runs `topology_generator.py` every 5m → writes `topology.json` → pushes to controller via SCP/SSH → FastAPI app serves it. No database connection from public-facing node to PRIMARY_NODE required.

**Concrete implementation:** See [`references/cross-node-dashboard-data-bridge.md`](references/cross-node-dashboard-data-bridge.md) for the full JSON-snapshot + SCP sync pattern, including the data bridge script, cron setup, and FastAPI loader with graceful degradation.

**Port selection:** Avoid Ziti service ports (1280, 3022, 6262). Use 8080 or 8443 (HTTPS).

---

## Auto-Healing Playbooks (NEW)

**Pattern:** Automated remediation with architect review gates, rollback, and user approval queues.

### Architecture

```
Trigger Monitor (cron every 5m)
    ↓
Architect Lead Agent (review gate)
    ↓
    ├─ AUTO_EXECUTE → Playbook Engine → Steps → Rollback on failure → Log
    ├─ ESCALATE → Approval Queue → User notification → Wait for /approve or /delay
    └─ REJECT → Log reason, notify, done
```

### Playbook Schema (YAML)

Each playbook defines triggers, safety gates, pre/post remediation, steps, and rollback:

```yaml
playbook_id: service_restart
triggers:
  - type: service_health
    condition: consecutive_failures >= 3
gates:
  - type: system_load
    max_cpu_percent: 50
    max_memory_percent: 80
  - type: architect_review
    required: true
    auto_approve_categories: ["service_restart"]
pre_remediation:
  - action: notify_user
    message: "About to restart {{ trigger.service_name }}..."
    channel: ops_alerts
    delay_seconds: 60
steps:
  - id: diagnose
    action: systemd
    operation: status
    service_name: "{{ trigger.service_name }}"
  - id: restart
    action: systemd
    operation: restart
    service_name: "{{ trigger.service_name }}"
    on_failure: rollback
rollback:
  - action: systemd
    operation: stop
    service_name: "{{ trigger.service_name }}"
```

### Key Components

| Component | File | Purpose |
|-----------|------|---------|
| **Playbook Engine** | `playbook_engine.py` | Executes steps sequentially, handles rollback, logs to `remediation_log` |
| **Architect Lead** | `architect_lead.py` | Reviews every plan. Auto-executes safe categories, escalates reboots/destructive, rejects unsafe/duplicates |
| **Trigger Monitor** | `playbook_trigger.py` | Watches `service_health`, `anomaly_events`, `incidents`, `update_queue`. Fires every 5min via cron |
| **Notification Router** | `notification_router.py` | Processes queues every minute. Sends to Telegram ops channel |

### Approval Flow

**Auto-execute** (no human needed):
- Service restarts
- LOW-priority package updates (no reboot)
- Baseline recalibration
- Log rotation

**Escalate for approval** (user can /approve, /delay, /reject):
- Package updates requiring reboot
- Any playbook with `review_required: true`
- Anything the architect is uncertain about

**Reject** (never runs):
- High system load (>50% CPU, >80% memory)
- Duplicate remediation within 1 hour
- Cross-council conflict detected

### Safety Gates

1. **System load** — CPU < 50%, memory < 80%
2. **Architect review** — Every plan reviewed before execution
3. **Council conflict** — Checks if security has open CRITICAL/HIGH on same target
4. **Circuit breaker** — 3 failures on same target → stop retrying, escalate

### Cron Setup

```cron
# Check for triggers every 5 minutes
*/5 * * * * cd ~/.hermes/playbooks && python3 playbook_trigger.py >> logs/trigger.log 2>&1

# Process notification/approval queues every minute
* * * * * cd ~/.hermes/playbooks && python3 notification_router.py >> logs/router.log 2>&1
```

### Database Table

```sql
CREATE TABLE remediation_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    finding_id TEXT,
    action_timestamp TIMESTAMP,
    action_type TEXT,
    performed_by TEXT,
    action_details TEXT,
    stdout TEXT,
    stderr TEXT,
    exit_code INTEGER
);
```

### User Control

- **Pre-remediation delay:** 60-second warning before service restarts (reply `/pause_<id>` to delay)
- **Approval queue:** Persistent JSON queue with 24h timeout
- **Delay capability:** User can postpone breaking changes up to 24h
- **Communication:** All actions notified to dedicated ops channel

**Before removing it, audit dependencies:**
1. Check if a systemd service points to it: `systemctl --user is-active <svc>`
2. Check crontab entries: `crontab -l | grep <script>`
3. Check for cross-references in shell scripts: `find ~/.hermes -name "*.sh" -exec grep -l "<script>" {} \;`
4. Read the script for hidden functionality: baselines, anomalies, cron health checks

**Full dependency-audit procedure and clean retirement sequence:** See `references/unified-collector-cpu-sampling.md` § "Retiring Legacy Scripts: Dependency Audit Checklist".
- `references/data-bridge-pattern.md` — Cross-node DB → JSON → sync pattern
- `references/aiops-dashboard-discrepancy-analysis.md` — Systematic investigation when dashboard counts seem wrong
- `references/security-findings-lifecycle-management.md` — Auto-close rules for security findings to prevent infinite accumulation
- `references/codex-monthly-audit-pattern.md` — Monthly system software & documentation audit pipeline (discovery → diff → classify → report → remediate)
- `references/data-bridge-accuracy-fix-2026-07-15.md` — Data bridge status filtering bug (security findings counted regardless of status), stale findings/update queue cleanup after crontab wipe, post-crontab-wipe recovery checklist

---

## Monitoring Gap Remediation (M1–M6 Framework)

Systematic feedback loop for operational incidents: **detect → document → improve → verify**. Every incident that escapes auto-detection becomes a learning opportunity to close a monitoring gap.

### The Five-Question Post-Incident Review

1. **What failed?** — The specific technical failure mode.
2. **When did it start?** — Exact timeline with log evidence.
3. **Why didn't we detect it?** — Which monitoring layer had the gap.
4. **How do we detect it next time?** — Specific metric, check, or alert to add.
5. **How do we prevent recurrence?** — Guardrails, validations, or process changes.

### Monitoring Layer Reference

| Layer | What It Checks | Frequency | Typical Gap |
|-------|---------------|-----------|-------------|
| **Log Monitoring** (`log_monitor.py`) | Error rates, rotation, critical patterns | 30 min | Did not pattern-match critical errors |
| **Service Health** (`service_health_collector.py`) | systemd state, process health, polling | 5 min | No process count or app-specific metrics |
| **System Metrics** (`custodian.py`) | CPU, memory, disk, temp, latency | 5 min | No zombie count or application metrics |
| **AIOps Scheduler** (`aiops.py`) | Problem catalog, auto-approval | 15 min | Gateway health not in catalog |
| **Event Bus** (`p3p4_engine.py`) | Valkey pub/sub for anomalies | Event-driven | Missing event types for new failures |
| **Gateway Self-Check** (`gateway/platforms/telegram.py`) | Retry logic for transient failures | Per-poll | Retry masks permanent failure |
| **End-to-End Probe** (`gateway_e2e_probe.py`) | Test message, verify receipt, poll conflict | 5 min | Did not exist |

**Rule:** An incident that reaches the user before any layer fires is a **P0 monitoring gap**. Fix within 24 hours.

### Gap Remediation Patterns

| Pattern | When to Use | Example |
|---------|-------------|---------|
| **A: Extend existing collector** | Gap fits an existing agent's scope | Add process count to `service_health_collector.py` |
| **B: New event type** | Failure mode needs cross-council response | Add `telegram_polling_conflict` to p3p4_engine |
| **C: Gateway enhancement** | Root cause is in gateway retry logic | Escalate repeated conflicts to ERROR |
| **D: End-to-end probe** | Highest confidence, standalone check needed | `gateway_e2e_probe.py` sends real message |

### M1–M6 Improvement Tracker

| ID | Improvement | Status | File |
|----|------------|--------|------|
| M1 | Telegram polling conflict detection | **LIVE** | `service_health_collector.py` |
| M2 | End-to-end gateway message flow health | **LIVE** | `gateway_e2e_probe.py` |
| M3 | Process count / zombie / duplicate monitoring | **LIVE** | `service_health_collector.py` |
| M4 | Configurable critical log pattern monitoring | **LIVE** | `log_monitor.py` + `critical_log_patterns.json` |
| M5 | Gateway retry logic escalation | **LIVE** | `gateway/platforms/telegram.py` |
| M6 | AIOps problem catalog expansion | **LIVE** | AIOps scheduler |

**Full reference:** See `references/monitoring-gap-remediation.md` for diagnostic commands, prevention checklists, and the complete ops-runbook mapping.

---

### Cron Log vs Crontab Reality Check

**Symptom:** Log file shows repeated errors like `unrecognized arguments: --daily-report`, but crontab looks correct.

**Root Cause:** Cron logs are append-only. An old broken cron entry may have been fixed weeks ago, but the log still contains the old error spam at the top. You may be diagnosing a ghost.

**Fix:**
1. Check the **actual live crontab**, not the log:
   ```bash
   crontab -l | grep archivist
   ```
2. Check the **script's current CLI**:
   ```bash
   cd ~/.hermes/ops_council && python3 agents/ops_archivist.py --help
   ```
3. If the live crontab and `--help` agree, the log is stale. Clear it and run a test:
   ```bash
   > logs/daily_ops_report.log
   python3 agents/ops_archivist.py --report >> logs/daily_ops_report.log 2>&1
   tail logs/daily_ops_report.log
   ```

---

### Cron Job Filename Mismatch (CRITICAL)

**Symptom:** Backups stopped working. Last successful backup was days/weeks ago. Logs show:
```
python3: can't open file '/home/user/.hermes/ops_council/agents/ops_verifier.py': [Errno 2] No such file or directory
```

**Root Cause:** Cron jobs reference wrong filenames. Actual agent files are named `verifier.py`, `custodian.py`, `steward.py` - NOT `ops_verifier.py`, etc.

**Check crontab:**
```bash
crontab -l | grep ops_council
```

**Fix - Update crontab to use correct paths:**
```cron
# WRONG:
0 2 * * * cd ~/.hermes/ops_council && python3 agents/ops_verifier.py --full

# RIGHT:
0 2 * * * cd ~/.hermes/ops_council && python3 agents/verifier.py --full
```

**Correct crontab entries:**
```cron
# Backup at 2am
0 2 * * * cd ~/.hermes/ops_council && python3 agents/verifier.py --full >> logs/verifier.log 2>&1

# Metrics collection every 5 minutes
*/5 * * * * cd ~/.hermes/ops_council && python3 agents/custodian.py --once >> logs/custodian.log 2>&1

# Daily maintenance
30 8 * * * cd ~/.hermes/ops_council && python3 agents/steward.py --maintenance >> logs/steward.log 2>&1
```

---

### Cron Thundering Herd: Reported CPU 100% but System Actually Idle

**Symptom:** Morning briefing (or dashboard) shows CPU consistently at 100%, but `uptime` load average is `<0.2`. Running `top` interactively shows near-zero CPU. The `system_metrics` database shows wild swings — `97.7%` at `xx:00:02` then `0.0%` at `xx:01:19` repeatedly, across every 5-minute window.

**Root Cause:** The `custodian.py` metric collector runs every 5 minutes via `*/5 * * * *`. So does `si_collector.py`, `controller_collector.py`, `service_health_collector.py`, `fw_metrics.py`, `fw_scorer.py`, `data_bridge.py`+`scp`, AIOps heartbeat, AIOps dashboard refresh, PMOrg pipeline, gateway E2E probe, and email notifier. At `:00`, `:05`, `:10`, etc., **9–12 Python processes launch within a 3-second window**, each doing subprocess calls (`ssh`, `df`, `ping`), SQLite INSERTs on `ops.db`, and SCPS. The custodian itself runs `top -bn1` at `xx:00:02` — right in the middle of the stampede — so that single sample sees transient CPU utilisation at 100%. A minute later, everything is idle again (`0–5%`).

**Diagnosis SQL:**
```sql
-- Confirm the sawtooth pattern
SELECT strftime('%H:%M', timestamp) as t, value
FROM system_metrics
WHERE metric_name = 'cpu_percent' AND node = 'HERMES_NODE'
  AND timestamp >= datetime('now', '-1 day')
ORDER BY timestamp;
-- Output alternates between 90-100 and 0-5 every ~60 seconds
```

**Why load average is the truth-teller:**
- `top -bn1` = instantaneous snapshot (a single instant during the 3s stampede)  
- `load average` = 1/5/15-min average of runnable processes  
- If load avg is `<0.2` over 15 minutes, the system is genuinely idle. The 100% spikes are transient (single-core, seconds-long, caused by the cron jobs themselves).

**Why baselines break:**
The `metric_baselines` table computes rolling 5-day averages by `(hour, day_of_week)`. With data that's half 0% and half 100%, the average lands around 50% and the standard deviation is enormous. Every reading above ~75% triggers an anomaly. The anomaly table shows **14,000+ consecutive CPU anomalies** — the baseline itself is meaningless.

**Fix — Three layers:**

**1. Stagger cron schedules** (MVP, no code changes)
Spread the `*/5` jobs across the 5-minute window so they don't all fire at `:00`:

| Minute | Job(s) |
|--------|--------|
| `:00`  | custodian (local metrics) + AIOps heartbeat |
| `:01`  | si_collector (SSH to Hermes-SI) |
| `:02`  | controller_collector (SSH to DO) |
| `:03`  | service_health_collector + fw_metrics |
| `:04`  | data_bridge + gateway_e2e_probe |

Any odd-minute offset prevents stampede. Change `*/5` to explicit lists:
```cron
0,5,10,15,20,25,30,35,40,45,50,55 * * * * cd ~/.hermes/ops_council && python3 agents/custodian.py --once
1,6,11,16,21,26,31,36,41,46,51,56 * * * * cd ~/.hermes/ops_council && python3 agents/si_collector.py
```

**2. Improve CPU sampling** (custodian.py change)
Replace `top -bn1` with `psutil.cpu_percent(interval=1)` (averages over 1 second, smoothing out transient spikes):
```python
# OLD (instantaneous, captures stampede):
result = subprocess.run(['top', '-bn1'], capture_output=True, text=True)

# NEW (1-second average, resilient to sub-second spikes):
import psutil
cpu = psutil.cpu_percent(interval=1)
```
Alternatively, use `/proc/stat` over a fixed interval:
```python
def cpu_percent_over_interval(interval=1.0):
    with open('/proc/stat') as f:
        line1 = f.readline()
    time.sleep(interval)
    with open('/proc/stat') as f:
        line2 = f.readline()
    # parse user+nice+system from both, compute delta / total
```

**3. Implement DB retention** (prevents 174 MB bloat)
`system_metrics` stores every reading forever. After months this becomes **850,000+ rows / 174 MB** and every SELECT and baseline recalculation slows down. Add a weekly cleanup:
```sql
DELETE FROM system_metrics WHERE timestamp < datetime('now', '-30 days');
VACUUM;
```
Run via cron: `0 3 * * 0 sqlite3 ~/.hermes/ops_council/ops.db "DELETE FROM system_metrics WHERE timestamp < datetime('now', '-30 days'); VACUUM;"`

**4. Fix broken `*/5` cron jobs**
While in crontab, kill jobs that fail every run and waste CPU:
- `codex-health-check` — `ModuleNotFoundError: health_check` (fails every 5 min)
- `pmorg_devorg_pipeline.py` (every 5 min, verify if still needed)

**Post-fix verification:**
```bash
# Wait 10 minutes, then query — should see smooth, realistic values (typically 5-20%)
sqlite3 ~/.hermes/ops_council/ops.db "SELECT timestamp, value FROM system_metrics WHERE metric_name='cpu_percent' AND node='HERMES_NODE' ORDER BY timestamp DESC LIMIT 10;"

# Load average should remain low
# Anomaly counter should stop incrementing every cycle
sqlite3 ~/.hermes/ops_council/ops.db "SELECT COUNT(*) FROM anomaly_events WHERE acknowledged = 0 AND detected_at > datetime('now', '-1 hour');"
```

---

### Database Status Constraint Error

**Symptom:** When marking updates as executed:
```
sqlite3.IntegrityError: CHECK constraint failed: status IN ('pending', 'staged', 'approved', 'deferred', 'blocked', 'completed')
```

**Root Cause:** The `update_queue.status` column only allows specific values. 'executed' is NOT valid - use 'completed' instead.

**Valid status values:**
- `pending` - awaiting approval
- `staged` - prepared for update
- `approved` - user approved, ready to execute
- `completed` - successfully updated
- `deferred` - postponed
- `blocked` - cannot update (failed safety check)

**Fix:**
```python
# WRONG:
cursor.execute("UPDATE update_queue SET status = 'executed' ...")

# RIGHT:
cursor.execute("UPDATE update_queue SET status = 'completed' ...")
```

---

### Safety Checks Blocking Updates

**Symptom:** Auto-approval queue shows updates being skipped:
```
Auto-approving: libpisp-common (normal, available since 2026-04-07)
  Skipped: Safety checks failed: User HERMES_USER has 3 active session(s)
```

**Root Cause:** Steward's safety checks prevent auto-execution when:
- User has active sessions
- Hermes is active (state.db recently modified)
- High CPU/memory load
- Backup in progress

**Impact:** Active session check blocks ALL updates — LOW, MEDIUM, normal packages all get skipped, not just CRITICAL/HIGH. The steward log shows `Skipped: Safety checks failed: User HERMES_USER has N active session(s)` for every package. This is by design (no interruptions during active work), but it means packages can sit pending for weeks if the user stays logged in. The auto-approval timebox (4h for LOW/MEDIUM) is meaningless when safety checks always fail.

**Stale sessions are the common cause.** Many "active" sessions are idle for days — a physical console left logged in, or a long-lived SSH collector tunnel. An idle session killer (`~/.hermes/scripts/session_killer.py`) runs every 30 minutes to clean these up. See "Stale Session Management" subsection below.

**Workaround:** Run updates manually via apt (bypasses all safety checks). See "Manual Package Update Execution" above.

**When user explicitly approves:** Bypass safety checks by running apt directly:
```bash
# Execute approved packages (critical first)
sudo apt install -y openssl openssl-provider-legacy libssl3t64

# Then remaining approved packages
sudo apt install -y <remaining-packages>
```

**Then mark as completed in database:**
```python
import sqlite3
conn = sqlite3.connect('ops.db')
cursor = conn.cursor()
cursor.execute('''
    UPDATE update_queue 
    SET status = 'completed', executed_at = datetime('now')
    WHERE status = 'approved'
''')
conn.commit()
conn.close()
```

### Stale Session Management (Idle Session Killer)

**Problem:** The Steward's active-session safety check uses `who -u` (or `w -h`) to detect sessions. Stale sessions — a physical console left logged in for days, or a long-lived SSH collector tunnel — cause the check to fail even though no human is actively using the system. Without a cleanup mechanism, packages sit pending indefinitely.

**Diagnosing stale sessions:**
```bash
# Local (PRIMARY_LOCATION)
w -h

# Remote nodes (SI, Controller)
ssh -i ~/.ssh/HERMES_NODE HERMES_USER@HERMES_SI_IP "w -h"
ssh -i ~/.ssh/HERMES_CONTROLLER_NODE HERMES_NODE@HERMES_CONTROLLER_NODE "w -h"
```

The IDLE column values tell the story — `8days` means 8 days idle, `30:02m` means 30 minutes, `0.00s` means active now. Any session idle >2 hours is stale.

**`w -h` column layout (IDLE is always column 5 / split index 4):**
```
USER     TTY      FROM             LOGIN@   IDLE     JCPU   PCPU  WHAT
cleonard tty1     -                Mon15   30:02m   0.03s  0.03s -bash
cleonard HERMES_SI_IP  21:22     0.00s   0.01s sshd-session...
```

**Idle time parsing:** Values can be `0.00s` (seconds), `30:02m` (mm:ss, treated as minutes:seconds so 30:02 = 1802s), or `8days` (8 × 86400s). Display manager sessions (lightdm) show `?` idle with TTY `-` — these are the desktop GUI and should NOT be killed.

**Script:** `~/.hermes/scripts/session_killer.py`

Created 2026-05-26. Does the following every 30 minutes via cron:
1. Runs `w -h` on PRIMARY_NODE (local)
2. Runs `w -h` via SSH on Hermes-SI and HERMES_CONTROLLER_NODE
3. Parses IDLE field (split index 4)
4. Kills any session with idle >7200s (2h) using `pkill -KILL -t <tty>`
5. Logs to `~/.hermes/logs/session_killer.log`

**What it kills:** TTY sessions (physical console, SSH logins). Does NOT kill display manager sessions (lightdm, TTY `-`) or sessions with idle `0.00s`.

**What it does NOT fix:** CRITICAL/HIGH packages still require explicit approval regardless of session state. The session killer only unblocks LOW/MEDIUM/NORMAL auto-approvals.

**Cron job:**
```bash
hermes cron create --name idle-session-killer --schedule "*/30 * * * *" \
  --script session_killer.py --no-agent --deliver local
```

**Verification:**
```bash
# Check log for kills
tail ~/.hermes/logs/session_killer.log

# Confirm session count dropped
ssh -i ~/.ssh/HERMES_NODE HERMES_USER@HERMES_SI_IP "who -u | wc -l"
```

**Known cleanup (2026-05-26):**
- Hermes-SI tty1 was idle for 8 days (physical console never logged out) → killed
- SI display manager session (8 days idle) → NOT killed (DM sessions excluded)
- Controller SSH collector session (16h idle) → killed on next cycle

---

### Database INSERT Errors (Custodian)

**Symptom:** Log shows `Error: NOT NULL constraint failed: system_metrics.metric_type` every 5 minutes. Metrics appear stale in dashboard.

**Root Cause:** The INSERT statement was missing the `metric_type` column (NOT NULL constraint) when storing metrics.

**Fix:** Update INSERT in `custodian.py`:
```python
# Determine metric type from name
metric_type = ('performance' if 'cpu' in metric_name or 'memory' in metric_name 
               else 'temperature' if 'temp' in metric_name 
               else 'network' if 'latency' in metric_name 
               else 'capacity' if 'tb' in metric_name 
               else 'system')

# Include metric_type in INSERT
conn.execute('''
    INSERT INTO system_metrics (metric_type, metric_name, value, unit, ...)
    VALUES (?, ?, ?, ?, ...)
''', (metric_type, metric_name, value, ...))
```

**Check:** After fix, query should show recent metrics:
```sql
SELECT timestamp, metric_type, metric_name, value FROM system_metrics
ORDER BY timestamp DESC LIMIT 5;
```

### Backup Validation Failures

**Symptom:** Validation reports "Missing: .hermes/config.yaml" even though file exists.

**Root Cause:** The `BackupValidator` checked for paths relative to backup root, but files are stored with full home structure: `home/<user>/.hermes/config.yaml`, not `.hermes/config.yaml`.

**Fix:** Update critical file paths in `validate_latest()`:
```python
critical_files = [
    'home/HERMES_USER/.hermes/config.yaml',  # Include full path
    'etc/ssh/sshd_config',
]
```

Also fix test_restore path:
```python
test_file = 'home/HERMES_USER/.hermes/config.yaml'
```

---

### Disk Utilization Misinterpretation

**Problem:** Users from cloud backgrounds often confuse "disk" with memory usage.

**Reality on RPi5:**
```
df -h /
# Filesystem      Size  Used Avail Use% Mounted on
# /dev/mmcblk0p2  940G   12G  890G   2% /
```

The disk_root_percent metric monitors the SD card (primary storage), NOT RAM usage.

**Memory is tracked separately:**
- cpu_percent, memory_percent, disk_root_percent are independent metrics
- /proc/meminfo for RAM, df for disk, /proc/loadavg for CPU

**Response pattern:** Always clarify when user asks about "disk" - show df output to confirm they're looking at SD card storage.

### Dashboard Status "Degraded" - Complete Troubleshooting Checklist

**Symptom:** Ops Dashboard shows nodes as "degraded" even though Telegram agents are responding.

**Root causes in order of frequency:**

1. **Missing custodian in cron** - The main metrics collector (`custodian.py --once`) not scheduled every 5 minutes
2. **Missing unified_collector in cron** - The service health collector (`unified_collector.py --once`) not scheduled every 5 minutes. Verified 2026-07-14: crontab wipe incident (2026-07-01) removed it and it was never restored, causing stale `service_health` rows and false "Degraded" topology. See `references/schema-query-pitfalls.md` § "Missing unified_collector Cron"
3. **Missing remote collectors** - No SSH-based collectors for remote nodes (SI, Controller) 
4. **Stale dashboard** - Dashboard refresh (`ops_archivist.py --dashboard`) not running every 5 minutes
5. **Database locks** - Long-running custodian processes blocking new collections
6. **Schema drift** - Missing columns in `service_health` table
7. **Retired service rows** - `service_health` table has rows with `last_status='retired'` or stale bare-name duplicates that never get updated. See `references/schema-query-pitfalls.md` § "Retired Service Rows Cause False Degraded Topology"

**Diagnostic sequence:**

```bash
# 1. Check cron jobs
crontab -l | grep -E "(custodian|archivist|collector)"

# 2. Check recent metrics by node  
sqlite3 ~/.hermes/ops_council/ops.db "SELECT node, COUNT(*), MAX(timestamp) FROM system_metrics WHERE timestamp > datetime('now', '-30 minutes') GROUP BY node"

# 3. Check for blocking processes
ps aux | grep custodian

# 4. Test remote connectivity
ssh -i ~/.ssh/HERMES_NODE HERMES_USER@HERMES_SI_IP "echo SI_ALIVE && uptime"
ssh -i ~/.ssh/HERMES_CONTROLLER_NODE HERMES_NODE@HERMES_CONTROLLER_NODE "echo CONTROLLER_ALIVE && uptime"

# 5. Check dashboard age
stat ~/.hermes/ops_council/dashboard/index.html
```

**Standard fix sequence:**

```bash
# Kill any stale custodian processes
pkill -f "custodian.py"

# Add missing cron jobs
(crontab -l; echo "*/5 * * * * cd ~/.hermes/ops_council && python3 agents/custodian.py --once >> logs/custodian.log 2>&1") | crontab -
(crontab -l; echo "*/5 * * * * cd ~/.hermes/ops_council && python3 agents/ops_archivist.py --dashboard >> logs/archivist.log 2>&1") | crontab -

# Add remote collectors (if missing)
(crontab -l; echo "*/5 * * * * cd ~/.hermes/ops_council && python3 agents/si_collector.py >> logs/si_collector.log 2>&1") | crontab -
(crontab -l; echo "*/5 * * * * cd ~/.hermes/ops_council && python3 agents/controller_collector.py >> logs/controller_collector.log 2>&1") | crontab -

# Fix service_health schema if needed
sqlite3 ~/.hermes/ops_council/ops.db "ALTER TABLE service_health ADD COLUMN status TEXT DEFAULT 'unknown'"

# Force dashboard refresh  
cd ~/.hermes/ops_council && python3 agents/ops_archivist.py --dashboard
```

**Verification:** All nodes should show green status within 5 minutes with metrics <300 seconds old.
```python
# Telegram format
cpu_percent → 18.5%
memory_percent → 42.3%
disk_root_percent → 2.0%
temperature_c → 44.2°C
latency_* → 14.2ms

# Avoid raw unit strings like "42.3percent" or "18.5celsius"
# Avoid raw unit strings like "42.3percent" or "18.5celsius"

### Reference: End-to-End Dashboard Degraded Playbook
For a consolidated investigation walkthrough that combines anomaly triage, stale update queue reconciliation, reboot flag detection, stale AIOps incident cleanup, and remote-node reconnaissance, see `references/dashboard-degraded-investigation-playbook.md`.

### Location Configuration

**Hardcode location in dashboard footer** - The default 'HOME_LOCATION' placeholder must be set to actual device location:

```python
# In ops_archivist.py
footer = "Hermes Operations Council v1.0 | Raspberry Pi 5 | Arlington TX"
```

**Gateway Labeling:** Balance clarity vs privacy:
```python
# Private/admin dashboard (full info)
"Gateway HERMES_GW_IP"

# Public/shared dashboard (privacy-conscious)
"IP Gateway"  # No IP address shown
```

For network diagnostics, include the IP for clarity. For general monitoring displays, consider removing it for privacy.

### Package Dependencies (Debian)

**Missing package confusion:** On Debian systems, `oggenc` is part of `vorbis-tools`, not a standalone package.

```bash
# WRONG: apt install oggenc
# RIGHT: apt install vorbis-tools
sudo apt install espeak-ng vorbis-tools
```

## TTS Accessibility Integration

### Hybrid Approach: Silent Mode with Explicit TTS + Smart Summaries

**User pattern:** Add `/read` or emoji (🔊) to request audio:
```
/ops_status /read
What is my disk usage? 🗣️
```

**System behavior:**
1. Generate full technical response (text)
2. Extract speakable summary (remove commands, paths, SQL)
3. Generate OGG audio file locally or via API
4. Deliver: Text first, then voice message attachment

**Summary extraction examples:**
| Original | Speakable |
|----------|-----------|
| `18.5%` | `18.5 percent` |
| `/home/user/file.txt` | `file dot text` |
| `192.168.1.1` | `I P address` |
| `df -h /` | Removed entirely |

**Implementation:**
```bash
# Local TTS (free, robotic)
sudo apt install espeak-ng vorbis-tools

# Cloud TTS (paid, natural) - optional
# Add to ~/.hermes/.env: OPENAI_API_KEY=sk-...
```

**Cost control:**
- Only processes when explicitly requested
- Max 300 char summaries (~20 seconds audio)
- Caches audio by content hash (24h retention)

## Quick Status Report Template

Python snippet for generating a complete status report:

```python
import sqlite3
import os

db_path = os.path.expanduser("~/.hermes/ops_council/ops.db")
conn = sqlite3.connect(db_path)
cursor = conn.cursor()

print("========== Operations Council Status ==========\n")

# System metrics
print("SYSTEM HEALTH:")
cursor.execute("SELECT metric_name, value, unit FROM latest_metrics ORDER BY metric_name")
for name, value, unit in cursor.fetchall():
    display_unit = {'percent': '%', 'celsius': '°C', 'ms': 'ms', 'tb': 'TB'}.get(unit, unit)
    print(f"  {name}: {value}{display_unit}")

# Open findings
print("\nFINDINGS:")
cursor.execute("SELECT finding_id, severity, title FROM ops_findings WHERE status = 'open'")
findings = cursor.fetchall()
if findings:
    for fid, sev, title in findings:
        print(f"  [{sev.upper()}] {fid}: {title}")
else:
    print("  No open findings")

# Pending updates
print("\nPENDING UPDATES:")
cursor.execute("SELECT package_name, available_version, priority FROM update_queue WHERE status = 'pending'")
for pkg, ver, pri in cursor.fetchall():
    print(f"  [{pri.upper()}] {pkg}: {ver}")

# Recent backups
print("\nBACKUPS:")
cursor.execute("SELECT completed_at, file_count, validation_status FROM backup_history ORDER BY completed_at DESC LIMIT 1")
row = cursor.fetchone()
if row:
    print(f"  Latest: {row[0]} - {row[1]} files ({row[2] or 'pending validation'})")

conn.close()
```

## Unified Cross-Council Status

When both Security and Operations Councils are deployed, use the unified status script instead of ad-hoc per-DB SQL:

```bash
python3 ~/.hermes/scripts/council_status.py           # Human-readable
python3 ~/.hermes/scripts/council_status.py --json    # Machine-readable
python3 ~/.hermes/scripts/council_status.py --open-only  # Just open items
python3 ~/.hermes/scripts/council_status.py --days 3  # Last 3 days
```

**Use for:** Daily standups, ad-hoc health checks, or when the user asks "What updates from the councils?"

## Changelog

### 2.0.0 (2026-05-22)
**Event-Driven Auto-Healing Migration:**
- Replaced cron-polling model (playbook_trigger.py, notification_router.py, approval_processor.py, callback_handler.py) with unified Valkey pub/sub event-driven architecture
- New unified asyncio daemon: `~/.hermes/playbooks/p3p4_engine.py` replaces all 4 legacy components
- Shared publisher module: `~/.hermes/playbooks/shared/hermes_events.py` — reusable EventBus for all producers
- New service health collector: `~/.hermes/ops_council/agents/service_health_collector.py` — systemd checker + Valkey publisher
- Modified custodian.py to publish anomaly/cron_failure events after SQLite writes
- Foundation-wide event schema for P3/P4/P5 cross-council coordination (defined in `ARCHITECTURE.md`)
- Architecture: 1 asyncio daemon with `asyncio.gather()` handling subscriber, architect review, approval router, callback poller, and executor
- Retains inline keyboard approvals with persistent `getUpdates` polling loop instead of webhooks
- See `references/event-driven-autohealing-migration.md` and the standalone `event-driven-autohealing` skill for full migration guide and teardown safety checklist

### 1.1.3 (2026-05-18)
**Remote Node Monitoring:**
- Added complete multi-node monitoring reference (`references/remote-node-monitoring.md`) covering:
  - SSH key truncation pitfall (literal `...` in authorized_keys)
  - Shell-based metric collection over SSH (avoids Python /proc quoting hell)
  - Schema migration with `DEFAULT` backfill for `node` discriminator
  - Collector script design, cron scheduling, and dashboard integration
  - Unicode surrogate sequence pitfall in node emoji strings
- Validated end-to-end on PRIMARY_NODE ↔ SI (HERMES_SI_IP) via OpenZiti overlay
- Added complete multi-node monitoring reference (`references/remote-node-monitoring.md`) covering:
  - SSH key truncation pitfall (literal `...` in authorized_keys)
  - Shell-based metric collection over SSH (avoids Python /proc quoting hell)
  - Schema migration with `DEFAULT` backfill for `node` discriminator
  - Collector script design, cron scheduling, and dashboard integration
  - Unicode surrogate sequence pitfall in node emoji strings
- Validated end-to-end on PRIMARY_NODE ↔ SI (HERMES_SI_IP) via OpenZiti overlay

### 1.1.2 (2026-04-13)
**Documentation:**
- Added critical troubleshooting: Cron job filename mismatch (ops_verifier.py vs verifier.py)
- Documented database status constraint ('executed' vs 'completed')
- Added safety check bypass workflow for manual updates
- Added manual package update execution section

### 1.1.1 (2026-04-03)
**Documentation:**
- Added Database Schema section with concrete SQL queries
- Documented actual column names (backup_history, update_queue)
- Added troubleshooting for "no such column" and "database not found" errors
- Added Quick Status Report Template with ready-to-use Python snippet

### 1.1.0 (2026-04-02)
**Features:**
- Added structured logging system (`logging_config.py`)
- Created unified log viewer (`log_viewer.py`)
- Implemented log rotation (10MB limit, 5 backups)
- Added weekly log cleanup cron job

**Bug Fixes:**
- Fixed custodian.py missing `metric_type` column in INSERT (fixes NOT NULL constraint errors)
- Fixed backup recursion bug (infinite nested copying from ops_council dir)
- Added path length validation (prevents Errno 36: File name too long)
- Added runtime recursion guard in copy_targets()
- Fixed backup validation paths (must include home/<user>/ prefix)
- Fixed test_restore path mismatch
- Added missing custodian.py to crontab (fixes missing latency metrics)
- Added git identity auto-configuration for backup repo
- Added json import to verifier.py

### 1.0.0 (2026-04-01)
- Initial implementation
- 4-agent architecture
- Dynamic baseline monitoring
- Git-based backups
- Location-aware scheduling (placeholder)
- Static HTML dashboard

## Related Skills

- `security-council-architecture` — Sister council for security monitoring (includes unified `council_status.py` cross-council query script)
- `raspberry-pi-security-hardening` — System hardening
- `linux-security-audit` — Security auditing

## Backlog / Future Features

See `BACKLOG.md` in ops_council directory for planned enhancements:
- Calendar integration for travel detection
- ML-based anomaly detection
- Multi-node federation
- SIEM integration
- Compliance reporting (SOC2, etc.)
