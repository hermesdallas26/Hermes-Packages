---
type: Reference
title: Unified Collector Cpu Sampling
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Unified Collector + Interval CPU Sampling

Reference: session 2026-06-10 — consolidated `custodian.py + si_collector.py + controller_collector.py + service_health_collector.py` into a single script, plus continuous CPU sampler daemon. **v2.1**: added anomaly detection, baseline recalculation, and cron health monitoring directly into the unified collector, enabling full retirement of the `ops-custodian.service` systemd daemon.

## Problem Statement

Four separate cron-fired collectors + a service health checker were scheduled every 5 minutes, all firing at `:00`. Each collector spawned subprocesses (`ssh`, `df`, `ping`, `systemctl`), SQLite INSERTs, and SCP pushes within a 3-second window. The `top -bn1` command in `custodian.py` captured 100% CPU at `xx:00:02` despite the system actually being idle (loadavg <0.2). This produced:
- 14,000+ false anomalies in `anomaly_events`
- Useless rolling baselines (avg 50% CPU, huge σ)
- DB bloat: 850k rows / 174 MB in `system_metrics`

Additionally, `custodian.py` ran as a systemd user daemon (`ops-custodian.service`) providing:
- Dynamic baseline recalculation (`metric_baselines` table)
- Anomaly detection with consecutive-count tracking (`anomaly_events` table)
- Cron health monitoring (`jobs.json` staleness + `cron.service` status)
- Valkey event publishing (`hermes:ops:anomaly`, `hermes:ops:cron_failure`)

A naive consolidation that only merged collectors would silently drop all of this.

## Solution Overview

| Layer | Before | After |
|-------|--------|-------|
| Cron | 4+ `*/5` jobs firing simultaneously at `:00` | Single `unified_collector.py` at `:01`, staggered by minute for non-collector jobs |
| CPU sampling | `top -bn1` (instantaneous, burst-sensitive) | `cpu_sampler.py` daemon writes rolling 15-min avg to `/tmp/hermes_cpu_avg` |
| Collectors | `custodian.py` (local) + `si_collector.py` + `controller_collector.py` + `service_health_collector.py` | `unified_collector.py` — one script, all nodes, parallel remote collection via `ThreadPoolExecutor` |
| Anomaly/baseline | `custodian.py` daemon (`BaselineCalculator`, `AnomalyDetector` classes) | Ported into `unified_collector.py` as module-level functions, run after metric collection |
| Cron health | `custodian.py` daemon (`check_hermes_cron_health`, `check_system_cron_health`) | Ported into `unified_collector.py`, run after anomaly detection |
| DB writes | 4 separate connections per cycle | Single SQLite transaction to `ops.db` + `security.db` |
| DB retention | None (unbounded growth) | 30-day `DELETE + VACUUM` weekly via cron |
| Process model | Systemd daemon (`ops-custodian.service`, PID 1556) + 3 cron jobs | One cron-fired script; daemon retired |

## cpu_sampler.py

Continuous daemon. Samples every 5 seconds, keeps rolling 180-sample (15-min) window, writes running average to `/tmp/hermes_cpu_avg`.

```python
#!/usr/bin/env python3
import signal, time, psutil
from collections import deque
from pathlib import Path

STATE_FILE = Path("/tmp/hermes_cpu_avg")
SAMPLE_INTERVAL = 5
WINDOW_MAX = 180  # 15 minutes of 5-second samples

def main():
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    samples = deque(maxlen=WINDOW_MAX)
    running = True
    def _shutdown(*_): nonlocal running; running = False
    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)
    while running:
        pct = psutil.cpu_percent(interval=1)  # 1-second interval average
        samples.append(pct)
        avg = sum(samples) / len(samples)
        STATE_FILE.write_text(f"{avg:.1f}\n")
        time.sleep(SAMPLE_INTERVAL - 1)
```

Key properties:
- `psutil.cpu_percent(interval=1)` averages over 1 second, smoothing sub-second spikes
- Daemon survives SIGHUP (parent shell exit)
- `SIGTERM`/`SIGINT` cause clean shutdown
- Auto-started by `unified_collector.py` if not running

## unified_collector.py

Single script that replaces all four legacy collectors **and** the anomaly/cron-health daemon.

### Architecture

```
unified_collector.py --once
  ├─ ensure_sampler()              # start cpu_sampler.py daemon if not running
  ├─ collect_local_metrics()       # psutil-based, fast, no subprocesses
  ├─ ThreadPoolExecutor(max_workers=2)
  │   ├─ collect_remote_metrics("HERMES_SI_NODE")
  │   ├─ collect_remote_metrics("HERMES_CONTROLLER_NODE")
  │   ├─ collect_remote_updates("HERMES_SI_NODE")
  │   ├─ collect_remote_updates("HERMES_CONTROLLER_NODE")
  │   ├─ collect_services_for_node("HERMES_NODE")
  │   ├─ collect_services_for_node("HERMES_SI_NODE")
  │   ├─ collect_services_for_node("HERMES_CONTROLLER_NODE")
  │   ├─ collect_remote_security("HERMES_SI_NODE")
  │   └─ collect_remote_security("HERMES_CONTROLLER_NODE")
  ├─ calculate_baselines()         # 5-day rolling, by (hour, dow)
  ├─ anomaly detection loop        # per-metric: check → record → alert threshold
  ├─ check_hermes_cron_health()    # jobs.json staleness
  ├─ check_system_cron_health()    # cron.service + AIOps log activity
  └─ store(metrics, updates, services, findings, anomaly_map)  # single DB tx
```

### Why psutil for local metrics

Before: `top -bn1`, `df -h`, `cat /proc/meminfo`, `cat /proc/loadavg` — 4 subprocess calls
After: `psutil.cpu_percent()`, `psutil.virtual_memory()`, `psutil.disk_usage()`, `os.getloadavg()` — all in-process, ~10x faster, no fork/spawn overhead that disturbs the metric being measured.

### Node definitions (configurable dict)

```python
NODES = {
    "HERMES_NODE":   {"local": True,  "name": "HERMES_NODE"},
    "HERMES_SI_NODE":       {"local": False, "ssh_key": "~/.ssh/HERMES_NODE",       "ssh_host": "HERMES_USER@HERMES_SI_IP",      "name": "HERMES_SI_NODE"},
    "HERMES_CONTROLLER_NODE": {"local": False, "ssh_key": "~/.ssh/HERMES_CONTROLLER_NODE",  "ssh_host": "HERMES_NODE@HERMES_CONTROLLER_NODE", "name": "HERMES_CONTROLLER_NODE"},
}
```

### Service definitions per node

```python
NODE_SERVICES = {
    "HERMES_NODE": [
        ("hermes-gateway.service", "Hermes Gateway", "user", True),
        ("hermes-watcher.service", "Hermes Watcher", "system", True),
        ("valkey-server.service", "Valkey Server", "system", True),
        ("ziti-edge-tunnel.service", "Ziti Edge Tunnel", "system", True),
    ],
    "HERMES_SI_NODE": [
        ("hermes-gateway.service", "Hermes Gateway SI", "user", True),
        ("sshd.service", "SSH Daemon SI", "system", False),
        ("ziti-edge-tunnel.service", "Ziti Edge Tunnel SI", "system", True),
    ],
    "HERMES_CONTROLLER_NODE": [
        ("openziti-controller.service", "OpenZiti Controller", "system", True),
        ("openziti-do-transit.service", "OpenZiti DO Transit Router", "system", True),
        ("sshd.service", "SSH Daemon", "system", True),
        ("unattended-upgrades.service", "Unattended Upgrades", "system", False),
    ],
}
```

### Anomaly Detection Functions (ported from custodian.py)

These run after metric collection and before DB storage:

```python
BASELINE_WINDOW_DAYS = 5
ANOMALY_THRESHOLD_STDDEV = 2.0
ANOMALY_ALERT_AFTER = 3

def calculate_baselines():
    """Recompute rolling 5-day baselines per (metric_name, hour, day_of_week)."""
    with sqlite3.connect(str(OPS_DB), timeout=10.0) as conn:
        # SELECT DISTINCT metric_name → GROUP BY hour, dow → INSERT OR REPLACE metric_baselines
        ...

def check_metric_anomaly(metric_name: str, value: float) -> Tuple[bool, float, float]:
    """Check if value exceeds baseline + 2σ for current (hour, dow)."""
    ...

def record_anomaly(metric_name, value, threshold, severity):
    """Upsert anomaly_events; publish Valkey event if severity != 'info'."""
    ...

def check_alert_threshold(metric_name) -> Optional[Dict]:
    """Return alert dict if consecutive_count >= ANOMALY_ALERT_AFTER."""
    ...
```

### Cron Health Functions (ported from custodian.py)

```python
def check_hermes_cron_health() -> Optional[Dict]:
    """Check jobs.json exists, has entries, and has a run within 26h."""
    ...

def check_system_cron_health() -> Optional[Dict]:
    """Check cron.service active, crontab has Hermes entries, AIOps logs recent."""
    ...
```

Both publish `hermes_events.publish_cron_failure()` on failure.

### Single-transaction DB store with anomaly annotations

```python
def store(metrics, updates, services, findings, anomaly_map=None):
    with sqlite3.connect(str(OPS_DB), timeout=10.0) as ops_conn, \
         sqlite3.connect(str(SEC_DB), timeout=10.0) as sec_conn:
        # metrics → system_metrics (with is_anomaly, baseline_at_time, threshold_at_time)
        # updates → update_queue
        # services → service_health (consecutive_failures tracking + Valkey on down)
        # findings → security_findings
        ops_conn.commit()
        sec_conn.commit()
```

This eliminates "database locked" errors and preserves the `baseline_at_time` / `threshold_at_time` columns that the old custodian wrote.

## Crontab Changes

### Before (thundering herd)
```cron
# At :00 — 9+ jobs fire simultaneously
*/5 * * * * cd ~/.hermes/ops_council && python3 agents/custodian.py --once
*/5 * * * * cd ~/.hermes/ops_council && python3 agents/si_collector.py
*/5 * * * * cd ~/.hermes/ops_council && python3 agents/controller_collector.py
*/5 * * * * python3 .../service_health_collector.py
*/5 * * * * ...data_bridge.py && scp ...
*/5 * * * * ...fw_scorer.py
*/5 * * * * ...fw_metrics.py
*/5 * * * * ...scheduler.py heartbeat
*/5 * * * * ...pmorg_devorg_pipeline.py
```

### After (staggered)
```cron
# Unified collector replaces 4 scripts + daemon
1-59/5 * * * * cd ~/.hermes/ops_council && python3 agents/unified_collector.py --once >> logs/unified_collector.log 2>&1

# Non-collector jobs spread across the window
0-59/5  * * * * ...scheduler.py heartbeat           # :00
2-59/5  * * * * ...fw_scorer.py --auto-block        # :02
3-59/5  * * * * ...data_bridge.py && scp ...        # :03
4-59/5  * * * * ...scheduler.py dashboard           # :04
4-59/5  * * * * ...pmorg_devorg_pipeline.py         # :04
```

## DB Retention Policy

Weekly cron prunes `system_metrics` older than 30 days and reclaims space:

```cron
30 2 * * 0 sqlite3 /home/HERMES_USER/.hermes/ops_council/ops.db \
  "DELETE FROM system_metrics WHERE timestamp < datetime('now', '-30 days'); VACUUM;" \
  >> /home/HERMES_USER/.hermes/ops/logs/db_retention.log 2>&1
```

**Immediate cleanup (one-time):**
```bash
sqlite3 ~/.hermes/ops_council/ops.db \
  "DELETE FROM system_metrics WHERE timestamp < datetime('now', '-30 days'); VACUUM;"
```

Result: 850k rows → ~300k rows, 174 MB → ~160 MB.

## Retiring Legacy Scripts: Dependency Audit Checklist

Before removing a script that may have hidden dependencies, run this audit:

### 1. Check if a systemd service is still running
```bash
systemctl --user is-active <service-name> 2>/dev/null && echo "ACTIVE" || echo "NOT ACTIVE"
systemctl --user is-enabled <service-name> 2>/dev/null && echo "ENABLED" || echo "NOT ENABLED"
systemctl --user show <service-name> -p MainPID 2>/dev/null
```

The old `custodian.py` was **not just a cron job** — it was the `ExecStart` of `ops-custodian.service` (PID 1556). Stopping only the cron entry would leave the daemon running, creating duplicate metric writes and conflicting anomaly events.

### 2. Search for code references
```bash
# Python imports
grep -rn "from agents.custodian import\|import custodian\|from.*custodian" ~/.hermes --include="*.py"

# Shell script references
find ~/.hermes -name "*.sh" -exec grep -l "custodian\|si_collector\|controller_collector\|service_health_collector" {} \;

# systemd units
find ~/.config/systemd -name "*.service" -exec grep -l "custodian" {} \;

# crontab
crontab -l | grep -nE "custodian|si_collector|controller_collector|service_health_collector"
```

### 3. Read the script to identify lost functionality
If the retiring script contains classes like `BaselineCalculator`, `AnomalyDetector`, `check_hermes_cron_health`, or `check_system_cron_health`, that logic must be ported or the features are lost.

### 4. Clean retirement sequence
```bash
# Stop and disable systemd unit (if any)
systemctl --user stop ops-custodian.service
systemctl --user disable ops-custodian.service
rm ~/.config/systemd/user/ops-custodian.service

# Remove from crontab
crontab -l | grep -v "custodian.py" | crontab -

# Rename to retired (don't delete immediately — keep for 1 week)
mv custodian.py _custodian.py.retired
```

## Verification

After deployment, confirm smooth CPU readings:
```sql
SELECT strftime('%H:%M', timestamp) as t, value, node
FROM system_metrics
WHERE metric_name = 'cpu_percent'
  AND timestamp >= datetime('now', '-1 hour')
ORDER BY timestamp;
```

Expected: values in the 5–20% range for Dallas, no 100% spikes at `:00`.

Check load average independently:
```bash
uptime
# If load < 0.2, the CPU percentage can be trusted as realistic
```

Confirm baselines are updating:
```sql
SELECT metric_name, hour_of_day, day_of_week, avg_value, sample_count
FROM metric_baselines
WHERE calculated_at > datetime('now', '-1 hour')
ORDER BY metric_name, hour_of_day;
```

Confirm anomaly events are tracking (not flooding):
```sql
SELECT COUNT(*) FROM anomaly_events WHERE is_active = 1 AND detected_at > datetime('now', '-1 hour');
-- Should be 0 or low single digits, not 12+ (all metrics)
```

## Key Takeaways

1. **Never trust `top -bn1` for baseline monitoring.** It's a single-point-in-time snapshot that captures transient spikes caused by monitoring itself.
2. **Stagger `*/5` jobs by minute.** Even a 1-minute offset eliminates thundering herd.
3. **Consolidate overlapping collectors.** One script with parallel threads uses fewer resources than 4 sequential scripts.
4. **Always pair retention with `VACUUM`.** SQLite `DELETE` marks rows as free space but doesn't shrink the file.
5. **psutil > subprocess for local metrics.** In-process reads avoid fork/spawn overhead that contaminates the measurement.
6. **Audit before retiring.** Check systemd services, grep for cross-references, and read the script for hidden functionality (baselines, anomaly detection, cron health) before deleting.
7. **Port daemon logic into the replacement.** If the old script ran as a systemd service with `BaselineCalculator`, `AnomalyDetector`, or cron health checks, the unified replacement must include equivalent logic or those features silently disappear.
5. **psutil > subprocess for local metrics.** In-process reads avoid fork/spawn overhead that contaminates the measurement.
