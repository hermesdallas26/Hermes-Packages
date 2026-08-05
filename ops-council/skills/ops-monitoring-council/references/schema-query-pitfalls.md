---
type: Reference

title: Schema Query Pitfalls
---

# Ops Council — Schema Query Pitfalls

## Column Name Traps

These are the most common column-name mismatches that cause `sqlite3.OperationalError: no such column` when querying the ops council DB.

### Table: `ops_findings`
- **Use `detected_at`** — NOT `created_at` (that column does not exist)
- **Use `resolved_at`** — for resolution timestamp

### Table: `anomaly_events`
- **Use `event_started_at`** — NOT `detected_at` or `created_at`
- **Use `event_ended_at`** — for when anomaly cleared
- **Use `is_active`** — to filter currently active anomalies (1 = active)

### Table: `system_metrics`
- **Use `timestamp`** — NOT `created_at` or `detected_at`
- **Use `metric_name`** — NOT `name`
- **Use `metric_type`** — NOT `type` (required, NOT NULL)

### Table: `update_queue`
- **Use `package_name`** — NOT `name`
- **Use `available_version`** — NOT `new_version`
- **Use `discovered_at`** — NOT `created_at`
- **Valid `status` values:** `pending`, `staged`, `approved`, `deferred`, `blocked`, `completed`
  - `'executed'` is **NOT valid** — use `'completed'`

### Table: `backup_history`
- **Use `completed_at`** — NOT `backup_time` or `timestamp`
- **Use `file_count`** — NOT `files_backed_up`

### Table: `metric_baselines`
- **Primary key:** `(metric_name, hour_of_day, day_of_week)`
- **Use `avg_value`** and `stddev_value`** — NOT `value` or `threshold`
- **Use `calculated_at`** — NOT `created_at`

### Table: `problems` (AIOps DB)
- **Use `title`** — NOT `summary` (column does not exist)
- **Use `root_cause_category`** — NOT `root_cause` (plain `root_cause` column does not exist)
- **Use `status`** values include: `OPEN`, `IN_PROGRESS`, `RESOLVED`, `CLOSED`, `CANCELLED`

### Table: `security_findings` (Security Council DB)
- **Use `affected_resource`** — NOT `asset` or `resource` (neither column exists)
- **Use `detected_at`** — NOT `created_at` or `discovered_at`
- **Use `severity`** values: `critical`, `high`, `medium`, `low`
- **Use `status`** values: `open`, `resolved`, `closed`

### Table: `service_health`
- **Use `last_status`** — for the health check result (`'up'`, `'down'`, `'retired'`, `'active'`, `'unknown'`)
- **Use `last_check_at`** — NOT `last_checked` or `last_check`
- **Use `status`** — for the current overall status (may differ from `last_status` — e.g., `status='up'` but `last_status='active'` if the collector wrote the systemd state instead of normalized health)
- **Use `service_name`** — NOT `name` or `display_name`
- **Use `consecutive_failures`** — NOT `failure_count`
- The dashboard topology query uses `last_status != 'up'` to count unhealthy services. A retired service row left in the table with `last_status='retired'` counts as unhealthy forever.

### Retired Service Rows Cause False "Degraded" Topology

**Symptom:** Dashboard topology shows Dallas (or any node) as "Degraded" even though all services are actually running fine.

**Root Cause:** The `service_health` table has rows for retired services with `last_status = 'retired'` (or other non-`'up'` values like `'active'` for systemd checks). The dashboard query `SUM(CASE WHEN last_status != 'up' THEN 1 ELSE 0 END)` counts these as unhealthy, making `healthy < total`, triggering the "Degraded" classification.

**Verified 2026-07-14:** Dallas showed "Degraded" because:
1. `HERMES_NODE/ops-custodian` — retired service, `last_status='retired'`, last checked 2026-05-21 (2 months stale)
2. `valkey-server.service` — `last_status='active'` (systemd active state) instead of `'up'` (health status), while `status='up'` — a collector bug writing the raw systemd state to `last_status`

**Diagnosis:**
```sql
SELECT service_name, last_status, status, last_check_at, last_error
FROM service_health
WHERE node = 'HERMES_NODE' AND last_status != 'up';
```

**Fix:**
1. Delete retired service rows: `DELETE FROM service_health WHERE last_status = 'retired';`
2. Fix collector to write `'up'` to `last_status` when the service is healthy, not the raw systemd `'active'` state
3. After fix, verify: `SELECT node, total, healthy, unhealthy FROM services_by_node WHERE node = 'HERMES_NODE'` — should show `unhealthy=0`
4. Regenerate snapshot: `cd ~/.hermes/dashboard/data && python3 data_bridge.py`
5. Sync to controller: `scp ~/.hermes/dashboard/data/snapshot.json controller:~/.hermes/dashboard/data/snapshot.json`

### Missing unified_collector Cron → Stale Service Health → False "Degraded"

**Symptom:** Same as above — topology shows "Degraded" — but the root cause is that `unified_collector.py` is not running at all. Service health rows are weeks or months stale because nobody updates them.

**Root Cause:** The `unified_collector.py` was supposed to run via `*/5 * * * *` cron, but a **crontab wipe incident** (2026-07-01 — a `sed` pipe failure during PMOrg API migration deleted ~40 crontab entries) removed it. The collector was never restored. It ran manually once on 2026-07-10 but the cron entry was never re-added.

**Diagnosis:**
```bash
# 1. Check if unified_collector is in crontab
crontab -l | grep unified_collector

# 2. Check when it last ran
tail -5 ~/.hermes/ops_council/logs/unified_collector.log

# 3. Check for stale service_health rows (last_check_at days/weeks old)
sqlite3 ~/.hermes/ops_council/ops.db "SELECT service_name, last_check_at FROM service_health WHERE last_check_at < datetime('now', '-1 day') ORDER BY last_check_at;"
```

**Fix:**
1. Restore the cron entry:
```bash
(crontab -l 2>/dev/null; echo "*/5 * * * * cd ~/.hermes/ops_council && python3 agents/unified_collector.py --once >> logs/unified_collector.log 2>&1") | crontab -
```
2. Run once manually to refresh stale rows:
```bash
cd ~/.hermes/ops_council && python3 agents/unified_collector.py --once
```
3. Regenerate snapshot + sync to controller (see fix steps 4-5 above)

**Prevention:** After any crontab incident (wipe, migration, sed failure), audit the full crontab against the known-good entry list. The crontab wipe recovery document (`~/.hermes/skills/devops/homelab-service-operations/references/crontab-wipe-recovery-2026-07-01.md`) lists all affected systems — use it as a checklist. Do NOT assume a system is running just because it has a log file — check `crontab -l` for the actual entry.

**Also check for duplicate service_health rows:** The `unified_collector` uses `service_name = f"{node}/{svc_name}"` (e.g., `HERMES_NODE/valkey-server.service`), but older collectors may have inserted bare-name rows (e.g., `valkey-server.service`). These duplicates never get updated by the current collector and accumulate as stale "unhealthy" rows. Query for duplicates:
```sql
SELECT service_name, last_check_at FROM service_health
WHERE node = 'HERMES_NODE'
ORDER BY last_check_at ASC;
```
Delete any bare-name rows that have node-prefixed counterparts.

## Verification Before Querying

Always inspect the live schema before writing a new query:

```sql
PRAGMA table_info(ops_findings);
PRAGMA table_info(anomaly_events);
PRAGMA table_info(system_metrics);
PRAGMA table_info(update_queue);
PRAGMA table_info(backup_history);
```

Or use the companion file `SCHEMA_NOTES.md` in `~/.hermes/ops_council/`.

## Baseline Recalibration Procedure

When baselines are stale (seeded during idle deployment), every metric appears anomalous. The fix is to rebuild `metric_baselines` from recent `system_metrics` history.

### Symptoms
- `anomaly_events` shows ~12 active anomalies (one per metric)
- `custodian.jsonl` logs repeated "Detected N anomalies" every 5 minutes
- Dashboard shows all metrics in red

### Manual Recalibration (used successfully in session 2026-05-12)

```python
import sqlite3, os, math

db_path = os.path.expanduser("~/.hermes/ops_council/ops.db")
conn = sqlite3.connect(db_path)
c = conn.cursor()

# Compute new baselines from last 14 days
c.execute("""
    SELECT
        metric_name,
        CAST(strftime('%H', timestamp) AS INTEGER) as hour_of_day,
        CAST(strftime('%w', timestamp) AS INTEGER) as day_of_week,
        AVG(value) as avg_val,
        AVG(value * value) as avg_sq,
        COUNT(*) as cnt
    FROM system_metrics
    WHERE timestamp >= datetime('now', '-14 days')
    GROUP BY metric_name, hour_of_day, day_of_week
    HAVING cnt >= 5
""")

new_baselines = []
for row in c.fetchall():
    metric_name, hour, dow, avg_val, avg_sq, cnt = row
    variance = avg_sq - (avg_val * avg_val)
    stddev = math.sqrt(max(0, variance))
    new_baselines.append((metric_name, hour, dow, avg_val, stddev, cnt))

# Replace old baselines
c.execute("DELETE FROM metric_baselines")
c.executemany("""
    INSERT INTO metric_baselines
    (metric_name, hour_of_day, day_of_week, avg_value, stddev_value, sample_count, calculated_at)
    VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
""", new_baselines)

# Clear stale anomaly events
c.execute("DELETE FROM anomaly_events WHERE event_started_at < datetime('now', '-1 day') AND is_active = 1")
conn.commit()
conn.close()
```

### Post-Fix Verification

Wait one custodian cycle (5 minutes), then confirm:

```sql
SELECT COUNT(*) FROM anomaly_events WHERE is_active = 1;
-- Should drop to 0 or near 0.
```

### Prevention

Consider adding a weekly auto-recalibration cron if active anomaly count stays >10 for 7+ consecutive days.
