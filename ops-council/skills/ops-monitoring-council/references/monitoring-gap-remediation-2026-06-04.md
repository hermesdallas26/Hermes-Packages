---
type: Reference
title: Monitoring Gap Remediation 2026 06 04
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Monitoring Gap Remediation Session — 2026-06-04

## Context

Project: `proj_monitoring_gaps_001` — Ops Monitoring Gap Remediation M1-M6
Prior context summary falsely claimed M2 and M4 were completed. File inspection revealed both were `in_progress` with real remaining work.

## What Was Broken

### M4 — Critical Log Pattern Monitoring

**File:** `~/.hermes/ops_council/agents/log_monitor.py`

**Bug 1: Substring matching instead of regex**
```python
# BROKEN — silently fails on regex patterns
if pattern_str.lower() in line.lower():
    ...

# FIXED — proper regex matching
import re
if re.search(pattern_str, line, re.IGNORECASE):
    ...
```

Patterns like `"ziti-edge-tunnel.*failed|ziti tunnel.*error"` and `"database is locked|IntegrityError|database disk image is malformed"` would never match as literal substrings.

**Bug 2: Daily cron (too slow for real-time alerts)**
```cron
# BROKEN
0 6 * * * cd ~/.hermes/ops_council && python3 agents/log_monitor.py --check

# FIXED
*/10 * * * * cd ~/.hermes/ops_council && python3 agents/log_monitor.py --check
```

**Bug 3: No dashboard wiring**
Critical pattern alerts published Valkey events but did NOT write to `service_health` table. Dashboard showed no pattern alerts.

**Fix:** Added `update_service_health_for_patterns()` method that writes `critical_pattern/<ID>` rows to `service_health` with `last_status`, `consecutive_failures`, `last_error`.

### M2 — End-to-End Gateway Probe Parallelization

**File:** `~/.hermes/ops_council/agents/gateway_e2e_probe.py`

**Before:** 3 sequential API checks (getMe → sendMessage → getUpdates). Wall time = sum of latencies (~6.3s).

**After:** 3 parallel checks via `ThreadPoolExecutor(max_workers=3)`. Wall time = max latency (~5.4s, dominated by getUpdates timeout).

**Key preservation:**
- Per-check urllib timeouts live inside worker threads
- Exception handling maps thread failures to `status: down`
- DB upserts and Valkey events run identically
- `overall_status` aggregation: `down > degraded > unknown > up`
- Results reassembled in deterministic order for consistent `print_report()` output

## Verification Commands

```bash
# Verify M2 probe works
python3 ~/.hermes/ops_council/agents/gateway_e2e_probe.py --check

# Verify M4 pattern matching works
python3 ~/.hermes/ops_council/agents/log_monitor.py --check

# Verify service_health has pattern rows
sqlite3 ~/.hermes/ops_council/ops.db "SELECT service_name, last_status, last_error FROM service_health WHERE service_name LIKE 'critical_pattern%';"

# Verify cron schedules
crontab -l | grep -E "e2e_probe|log_monitor"
```

## PMOrg Tasks Created

| Task | Description | Status |
|------|-------------|--------|
| task_m4_t5 | Fix log_monitor pattern matching to use regex | completed |
| task_m4_t6 | Reduce log_monitor cron frequency to every 10 min | completed |
| task_m4_t7 | Wire critical pattern alerts to service_health table | completed |
| task_m4_t8 | Verify M4 fixes end-to-end | completed |
| task_m2_t5 | Parallelize gateway_e2e_probe checks with threading | completed |
| task_m2_t6 | Verify parallel probe still respects timeouts | completed |

## Lessons Learned

1. **Never trust context summary completion claims.** Always verify by checking PMOrg registry + actual files.
2. **Regex patterns require `re.search()`, not substring `in`.** This bug was silent — no errors, just never-matching patterns.
3. **Daily cron is too slow for critical alerting.** Immediate patterns need 10-minute or faster cycles.
4. **Valkey events alone are insufficient.** Dashboard visibility requires `service_health` table writes.
5. **ThreadPoolExecutor is safe for health checks** if timeouts are inside worker threads and exceptions are caught.
