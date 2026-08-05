---
type: Reference
title: Data Bridge Accuracy Fix 2026 07 15
description: Reference document for ops-monitoring-council skill
tags: [reference]
timestamp: 2026-07-16T13:00:06Z
node: HERMES_NODE
okf_version: "0.1"
---

# Data Bridge Accuracy & Stale Findings Cleanup (2026-07-15)

## Bug: Security findings counted regardless of status

**Symptom:** Dashboard security card showed 20 critical findings and 1,011 open findings, causing alarm. In reality all 20 criticals were already resolved, and most "open" findings were stale.

**Root Cause:** `data_bridge.py` `query_security()` counted findings by severity across ALL statuses (resolved, open, acknowledged, remediating), but only filtered `status = 'open'` for the `open` count field. The `critical` and `high` counters included resolved findings.

**Fix:** Added `WHERE status = 'open'` to the entire security findings query:

```python
# BEFORE (buggy — counts all findings regardless of status):
cursor.execute("""
    SELECT COUNT(*) as total,
           SUM(CASE WHEN severity = 'critical' THEN 1 ELSE 0 END) as critical,
           SUM(CASE WHEN severity = 'high' THEN 1 ELSE 0 END) as high,
           SUM(CASE WHEN status = 'open' THEN 1 ELSE 0 END) as open
    FROM security_findings
""")

# AFTER (correct — only counts open findings):
cursor.execute("""
    SELECT COUNT(*) as total,
           SUM(CASE WHEN severity = 'critical' THEN 1 ELSE 0 END) as critical,
           SUM(CASE WHEN severity = 'high' THEN 1 ELSE 0 END) as high,
           COUNT(*) as open
    FROM security_findings
    WHERE status = 'open'
""")
```

**Lesson:** When a dashboard metric shows an alarming count, always verify against the raw DB query. The data bridge may be counting across all statuses, not just active ones.

## Stale Findings Accumulation Pattern

After a crontab wipe (like the July 1 incident), cron-driven collectors stop running but their findings remain in the DB indefinitely. This causes:

1. **Policy drift findings** — `fw_drift_detector` stops running, but old drift entries accumulate (1,003 medium findings in this case)
2. **Watchdog failures** — stale watchdog findings reference retired services (e.g., `ops-custodian`)
3. **Package update findings** — duplicate package findings from multiple collection runs

**Cleanup pattern:**
```sql
-- Bulk-resolve stale network drift findings
UPDATE security_findings
SET status = 'resolved', resolved_at = datetime('now')
WHERE status IN ('open', 'remediating')
  AND category = 'network' AND severity = 'medium';

-- Resolve stale watchdog failures for retired services
UPDATE security_findings
SET status = 'resolved', resolved_at = datetime('now')
WHERE finding_id IN ('WATCHDOG-...');

-- Resolve duplicate package findings (keep latest only)
UPDATE security_findings
SET status = 'resolved', resolved_at = datetime('now')
WHERE finding_id IN ('SEC-CTRL-2026-07-14-PKG', 'SEC-SI-2026-07-14-PKG');
```

## Stale Update Queue Pattern

Same issue: `update_queue` entries go stale when `unified_collector` cron is wiped. The queue shows 115 pending updates with "unknown" versions that no longer match reality.

**Cleanup pattern:**
```sql
-- Clear stale queue
UPDATE update_queue
SET status = 'completed',
    executed_at = datetime('now'),
    execution_result = 'Cleared: stale entry from crontab outage.'
WHERE status = 'pending';
```

Then run `unified_collector.py --once` to refresh the queue with current data from all nodes.

## Post-Crontab-Wipe Recovery Checklist

When recovering from a crontab wipe that lasted days/weeks:

1. **Security findings:** Check for stale `open`/`remediating` findings that accumulated during the outage
2. **Update queue:** Clear stale entries and refresh via `unified_collector`
3. **AIOps problems:** Check for stale `ACTIVE` problems (e.g., cron resource exhaustion) that should be resolved
4. **Service health:** Check for retired service rows and orphaned bare-name entries
5. **Data bridge accuracy:** Verify the data bridge queries filter by status correctly
6. **Package updates:** Apply actual pending updates on all nodes, then mark findings resolved
