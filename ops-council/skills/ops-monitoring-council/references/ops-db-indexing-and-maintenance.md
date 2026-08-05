---
type: Reference
title: Ops Db Indexing And Maintenance
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# ops.db Indexing and Lightweight Maintenance

## Problem

By mid-2026 `~/.hermes/ops_council/ops.db` had grown to ~850k rows / 180+ MB in `system_metrics`.

Two hot query paths hurt RPi5 performance because they relied on single-column indexes:

- `latest_metrics` view uses a correlated subquery to find the newest value per `(metric_name, node, timestamp)`.
- `calculate_baselines()` scans `system_metrics` for each metric with `WHERE metric_name = ? AND timestamp >= datetime('now', '-5 days')`.

`idx_metrics_time(timestamp)` and `idx_metrics_type(metric_name)` alone force the planner to either:
- scan all timestamps and filter by name, or
- scan all rows for a name and filter by timestamp.

## Composite Indexes to Add

Run once against `ops.db` with a long busy timeout; the database is written to every minute by cron jobs.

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

Expected query-plan improvement:

```bash
sqlite3 ~/.hermes/ops_council/ops.db "EXPLAIN QUERY PLAN SELECT * FROM latest_metrics;"
# should show the subquery using a COVERING INDEX on idx_system_metrics_name_node_ts_desc

sqlite3 ~/.hermes/ops_council/ops.db "EXPLAIN QUERY PLAN
  SELECT strftime('%H', timestamp) as hour,
         strftime('%w', timestamp) as day_of_week,
         value
  FROM system_metrics
  WHERE metric_name = 'cpu_percent'
    AND timestamp >= datetime('now', '-5 days');"
# should use idx_system_metrics_name_ts with both columns
```

## One-Time Optimization Script

```python
#!/usr/bin/env python3
import sqlite3
import time
from pathlib import Path

DB = Path.home() / ".hermes/ops_council/ops.db"
assert DB.exists(), f"{DB} not found"

start = time.time()
conn = sqlite3.connect(str(DB), timeout=120.0, isolation_level=None)
conn.execute("PRAGMA busy_timeout = 120000;")

conn.execute(
    "CREATE INDEX IF NOT EXISTS idx_system_metrics_name_ts "
    "ON system_metrics(metric_name, timestamp)"
)
conn.execute(
    "CREATE INDEX IF NOT EXISTS idx_system_metrics_name_node_ts_desc "
    "ON system_metrics(metric_name, node, timestamp DESC)"
)
conn.execute(
    "CREATE INDEX IF NOT EXISTS idx_anomaly_metric_active_started "
    "ON anomaly_events(metric_name, is_active, event_started_at DESC)"
)
conn.execute(
    "CREATE INDEX IF NOT EXISTS idx_service_health_history_service_time "
    "ON service_health_history(service_id, check_timestamp DESC)"
)

cur = conn.execute(
    "DELETE FROM system_metrics WHERE timestamp < datetime('now', '-30 days')"
)
deleted = cur.rowcount
print(f"deleted {deleted} rows")

conn.execute("VACUUM")
conn.execute("ANALYZE")
conn.close()
print(f"done in {time.time() - start:.1f}s")
```

`VACUUM` requires autocommit isolation because it cannot run inside a transaction. `isolation_level=None` provides that.

## Weekly Cron Maintenance

The existing ops.db retention job should end with `ANALYZE` so the planner has fresh statistics after `VACUUM`:

```cron
30 2 * * 0 sqlite3 /home/HERMES_USER/.hermes/ops_council/ops.db \
  "DELETE FROM system_metrics WHERE timestamp < datetime('now', '-30 days'); VACUUM; ANALYZE;" \
  >> /home/HERMES_USER/.hermes/ops/logs/db_retention.log 2>&1
```

A lightweight weekly script at `~/.hermes/scripts/weekly_db_maintenance.sh` runs `PRAGMA integrity_check`, `PRAGMA optimize`, and `ANALYZE` on both `ops.db` and `state.db`.

```cron
0 3 * * 0 /home/HERMES_USER/.hermes/scripts/weekly_db_maintenance.sh \
  >> /home/HERMES_USER/.hermes/logs/weekly_db_maintenance.log 2>&1
```

## Trade-Off

The new composite indexes add ~80-90 MB of disk overhead but eliminate the full-row scans that run every 5 minutes for the dashboard and baseline calculations. On an SD-card-backed RPi5 this is usually the right side of the trade-off.

## Safety Checklist

1. Back up `ops.db` before adding indexes or running `VACUUM`.
2. Use a long `busy_timeout` (≥120s) because cron writers may hold the WAL.
3. Run `VACUUM` with autocommit isolation.
4. Verify query plans with `EXPLAIN QUERY PLAN` and verify `PRAGMA integrity_check;` after `VACUUM`.

## Related References

- [`references/unified-collector-cpu-sampling.md`](references/unified-collector-cpu-sampling.md) — eliminates the cron thundering herd that originally caused the false 100% CPU spikes.
