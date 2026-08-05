---
type: Reference
title: Service Health Integration
description: Reference document for ops-monitoring-council skill
tags: [reference]
timestamp: 2026-07-16T13:00:06Z
node: HERMES_NODE
okf_version: "0.1"
---

# Service Health Table — Integration Pattern

Every health-check script that wants to appear on the ops monitoring dashboard writes to the `service_health` table in `~/.hermes/ops_council/ops.db`.

## Schema (`service_health`)

```sql
CREATE TABLE IF NOT EXISTS service_health (
    service_name        TEXT PRIMARY KEY,      -- e.g. "coordinator_liveness", "pmorg_api_reachability"
    display_name        TEXT,                  -- e.g. "Coordinator: Liveness", "PMOrg: api_reachability"
    check_type          TEXT,                  -- e.g. "coordinator", "pmorg", "systemd"
    check_target        TEXT,                  -- specific target the check validates
    expected_result     TEXT,                  -- what "healthy" looks like ("up", "closed", "running")
    last_check_at       TEXT,                  -- ISO 8601 timestamp
    last_status         TEXT,                  -- "up" | "down" | "degraded" | "unknown"
    last_response_time_ms INTEGER,
    last_error          TEXT,                  -- error message when status != "up"
    consecutive_failures INTEGER DEFAULT 0,
    is_critical         INTEGER DEFAULT 0,     -- 1 = alert immediately on first failure
    alert_after_failures INTEGER DEFAULT 3,    -- alert after N consecutive failures
    node                TEXT DEFAULT 'HERMES_NODE',
    status              TEXT DEFAULT 'unknown' -- redundant with last_status; kept for query convenience
);
```

## Registration Pattern

Run once at deployment (idempotent — `INSERT ... ON CONFLICT DO UPDATE`):

```python
conn.execute("""
    INSERT INTO service_health
        (service_name, display_name, check_type, check_target, expected_result,
         last_check_at, last_status, consecutive_failures, is_critical, node)
    VALUES (?, ?, ?, ?, ?, ?, 'up', 0, 0, 'local')
    ON CONFLICT(service_name) DO UPDATE SET
        last_check_at = excluded.last_check_at,
        status = 'up',
        last_error = NULL
""", (service_key, display_name, check_type, target, expected, now_iso))
```

## Health-Check Write Pattern

Run every ~5 minutes from cron. Silent on success (watchdog), alert on failure:

```python
# For each check result:
conn.execute("""
    INSERT INTO service_health
        (service_name, display_name, check_type, check_target, expected_result,
         last_check_at, last_status, last_error, consecutive_failures,
         is_critical, alert_after_failures, node, status)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?,
        CASE WHEN ? IN ('up', 'unknown') THEN 0 ELSE 1 END,
        CASE WHEN ? = 'down' THEN 1 ELSE 0 END,
        1, 'local', ?)
    ON CONFLICT(service_name) DO UPDATE SET
        last_check_at = excluded.last_check_at,
        last_status = excluded.last_status,
        last_error = excluded.last_error,
        status = excluded.status,
        consecutive_failures = CASE
            WHEN excluded.last_status = 'up' THEN 0
            ELSE service_health.consecutive_failures + 1
        END
""", (service_key, display_name, check_type, target, expected,
      now_iso, status, error, status, status, status))
```

The `consecutive_failures` counter auto-resets to zero on any "up" result. The dashboard highlights any row where `consecutive_failures >= alert_after_failures`.

## Health-Check Monitors Using This Pattern

| Script | Location | Checks |
|--------|----------|--------|
| `pmorg_health_monitor.py` | `~/.hermes/scripts/` | PMOrg API reachability, agent heartbeats, audit log, sync integrity |
| `health_check.py` | `~/.hermes/projects/project-coordinator/implementation/` | Coordinator liveness, last standup, circuit breaker, API reachability, Telegram delivery, failed delegations |

## Pitfalls

- **Service name collision**: Prefix with component name (e.g. `coordinator_`, `pmorg_`, `systemd_`) to avoid clashes between unrelated monitors.
- **consecutive_failures never resets if status is "unknown"**: The CASE in the write query only resets on `"up"`. A monitor that transitions "down" → "unknown" → "up" may retain stale failure count if intermediate "unknown" writes don't reset. Fix: ensure your monitor writes "up" once the service recovers.
- **Check table existence**: Always gate the write with `SELECT name FROM sqlite_master WHERE type='table' AND name='service_health'` to avoid errors on DBs without the table.
- **ON CONFLICT requires a unique constraint**: `service_name` is the PRIMARY KEY, so DO UPDATE works. Don't rely on a separate UNIQUE index.