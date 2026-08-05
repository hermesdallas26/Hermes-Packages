---
type: Reference
title: Baseline Recalibration
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Baseline Recalibration Reference

## When to Use This

Recalibrate ops council metric baselines when:
- **Every metric** shows as anomalous simultaneously (12+ active anomalies)
- Baselines were seeded during an idle deployment period and no longer match real workload
- The dashboard anomaly list is pure noise (e.g., disk 14% flagged vs baseline 2%)

## One-Command Fix

```bash
cd ~/.hermes/ops_council && python3 scripts/recalibrate_baselines.py
```

## What the Script Does

1. **Reads** the last 14 days of `system_metrics` from `ops.db`
2. **Computes** `AVG(value)` and `STDEV(value)` grouped by `(metric_name, hour_of_day, day_of_week)`
3. **Replaces** all rows in `metric_baselines` with the new statistics
4. **Clears** stale `anomaly_events` older than 1 day that were based on old thresholds
5. **Prints** a verification summary of key metrics

## Auto-Recalibration Cron (Implemented)

A weekly auto-recalibration cron runs Sundays at 05:00 to prevent stale baselines from accumulating:

```cron
# Baseline recalibration (weekly, Sundays 5am)
0 5 * * 0 cd ~/.hermes/ops_council && python3 scripts/recalibrate_baselines.py >> logs/recalibration.log 2>&1
```

**Job ID in Hermes internal cron:** `ops-baseline-recalibration` (`4ee6d99c3a0b`)
**Model:** `google/gemini-2.0-flash-001` (T1 mechanical)
**Script location:** `~/.hermes/scripts/recalibrate_ops_baselines.py` (unified location, not inside ops_council dir)

## Manual SQL Verification (Before/After)

**Count active anomalies before:**
```sql
SELECT COUNT(*) FROM anomaly_events WHERE is_active = 1;
```

**Recalculate manually (if script unavailable):**
```sql
DELETE FROM metric_baselines;

INSERT INTO metric_baselines (metric_name, hour_of_day, day_of_week, avg_value, stddev_value, sample_count, calculated_at)
SELECT
    metric_name,
    CAST(strftime('%H', timestamp) AS INTEGER) as hour_of_day,
    CAST(strftime('%w', timestamp) AS INTEGER) as day_of_week,
    AVG(value) as avg_value,
    SQRT(AVG(value*value) - AVG(value)*AVG(value)) as stddev_value,
    COUNT(*) as sample_count,
    datetime('now') as calculated_at
FROM system_metrics
WHERE timestamp >= datetime('now', '-14 days')
GROUP BY metric_name, hour_of_day, day_of_week
HAVING COUNT(*) >= 5;

DELETE FROM anomaly_events WHERE event_started_at < datetime('now', '-1 day') AND is_active = 1;
```

**Count active anomalies after:**
```sql
SELECT COUNT(*) FROM anomaly_events WHERE is_active = 1;
-- Expect near-zero.
```

## Prevention

- Weekly auto-recalibration cron prevents stale baseline accumulation
- If anomaly count stays >10 for 3+ consecutive days, verify the cron is active and run manually

## Session Context

- **First observed:** 2026-05-12
- **System:** Hermes-Dallas (RPi5 16GB, Debian trixie)
- **Symptom:** 12 anomalies active — disk 14% vs baseline 2%, memory ~30% vs baseline 6–15%, load 0.15 vs baseline 0.17, dns ~15ms vs baseline 8.6ms, temp ~52°C vs baseline ~47°C.
- **Resolution:** Baseline recalculation from 14-day history eliminated all false positives.
- **Auto-cron created:** 2026-05-12, job_id `4ee6d99c3a0b`, runs Sundays 05:00
