#!/usr/bin/env python3
"""
Ops Council Baseline Recalibration Script

Recalculates metric_baselines from recent system_metrics history,
replaces stale baselines, and clears false-positive anomaly events.

Usage:
    cd ~/.hermes/ops_council && python3 scripts/recalibrate_baselines.py

Signals handled:
    - Stale baseline flood: all metrics flagged as anomalous simultaneously
    - Post-deployment drift: initial idle baselines no longer match real workload
"""

import sqlite3
import os
import math
import sys

DB_PATH = os.path.expanduser("~/.hermes/ops_council/ops.db")
LOOKBACK_DAYS = 14


def main():
    if not os.path.exists(DB_PATH):
        print(f"Database not found: {DB_PATH}")
        sys.exit(1)

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Verify required tables exist
    c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('system_metrics', 'metric_baselines', 'anomaly_events')")
    found = {r[0] for r in c.fetchall()}
    required = {'system_metrics', 'metric_baselines', 'anomaly_events'}
    if not required <= found:
        missing = required - found
        print(f"Missing tables: {missing}")
        sys.exit(1)

    # Compute new baselines from recent history
    c.execute("""
        SELECT
            metric_name,
            CAST(strftime('%H', timestamp) AS INTEGER) as hour_of_day,
            CAST(strftime('%w', timestamp) AS INTEGER) as day_of_week,
            AVG(value) as avg_val,
            AVG(value * value) as avg_sq,
            COUNT(*) as cnt
        FROM system_metrics
        WHERE timestamp >= datetime('now', '-{} days')
        GROUP BY metric_name, hour_of_day, day_of_week
        HAVING cnt >= 5
    """.format(LOOKBACK_DAYS))

    new_baselines = []
    for row in c.fetchall():
        metric_name, hour, dow, avg_val, avg_sq, cnt = row
        variance = avg_sq - (avg_val * avg_val)
        stddev = math.sqrt(max(0, variance))
        new_baselines.append((metric_name, hour, dow, avg_val, stddev, cnt))

    print(f"Computed {len(new_baselines)} baseline entries from {LOOKBACK_DAYS}-day history")

    # Delete old baselines and insert new ones
    c.execute("DELETE FROM metric_baselines")
    c.executemany("""
        INSERT INTO metric_baselines
            (metric_name, hour_of_day, day_of_week, avg_value, stddev_value, sample_count, calculated_at)
        VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
    """, new_baselines)
    conn.commit()
    print(f"Replaced metric_baselines with {len(new_baselines)} entries")

    # Clear stale anomaly events older than 1 day
    c.execute("""
        DELETE FROM anomaly_events
        WHERE event_started_at < datetime('now', '-1 day')
        AND is_active = 1
    """)
    conn.commit()
    print(f"Cleared {c.rowcount} stale anomaly events")

    # Also clear any anomaly events >7 days regardless of active state
    c.execute("DELETE FROM anomaly_events WHERE event_started_at < datetime('now', '-7 days')")
    conn.commit()
    print(f"Cleared {c.rowcount} old anomaly events (>7 days)")

    # Verification summary
    for metric in ['cpu_percent', 'memory_percent', 'disk_root_percent',
                   'temperature_c', 'sd_tb_written', 'load_1min', 'dns_resolution_ms']:
        c.execute("""
            SELECT AVG(avg_value), AVG(stddev_value), SUM(sample_count)
            FROM metric_baselines
            WHERE metric_name = ?
        """, (metric,))
        row = c.fetchone()
        if row and row[0] is not None:
            print(f"  {metric}: avg={row[0]:.2f}, stddev={row[1]:.2f}, samples={row[2]}")

    conn.close()
    print("Baseline recalibration complete.")


if __name__ == "__main__":
    main()
