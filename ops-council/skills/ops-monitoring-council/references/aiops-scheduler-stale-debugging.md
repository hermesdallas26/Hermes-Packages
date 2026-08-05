---
type: Reference
title: Aiops Scheduler Stale Debugging
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# AIOps Scheduler Stale Alert Debugging

## Problem Pattern: "AIOps scheduler stale (25m ago)"

**Alert Source**: Operations Council custodian agent (`~/.hermes/ops_council/agents/custodian.py`)  
**Alert Trigger**: No AIOps scheduler activity detected in last 20 minutes  

## Root Cause: Silent Function Pattern

The heartbeat function was running correctly every 5 minutes via cron but **not logging its activity**. The custodian monitors AIOps by parsing log files for recent timestamp entries, not by checking the database directly.

### Failing Pattern
```python
def heartbeat():
    """Record scheduler heartbeat for health monitoring.""" 
    task_name = "HEARTBEAT"
    
    try:
        # Database update (works)
        with sqlite3.connect(DB_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute(...)
            conn.commit()
        return True  # ← Silent success
        
    except Exception as e:
        log_message(task_name, f"Failed: {str(e)}", "ERROR")  # ← Only errors logged
        return False
```

**Result**: Function succeeds silently, database gets updated, but custodian sees no log entries and reports "stale."

### Fixed Pattern  
```python
def heartbeat():
    """Record scheduler heartbeat for health monitoring."""
    task_name = "HEARTBEAT" 
    log_message(task_name, "Recording heartbeat")  # ← Log start
    
    try:
        # Database update
        with sqlite3.connect(DB_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute(...)
            conn.commit()
        
        log_message(task_name, "Heartbeat recorded successfully")  # ← Log success
        return True
        
    except Exception as e:
        log_message(task_name, f"Failed: {str(e)}", "ERROR")
        return False
```

## Diagnostic Steps

### 1. Check Cron Schedule
```bash
crontab -l | grep heartbeat
# Expected: */5 * * * * cd "/home/HERMES_USER/.hermes/aiops" && python3 cron/scheduler.py heartbeat >> cron/logs/scheduler.log 2>&1
```

### 2. Check Database Activity
```bash
sqlite3 ~/.hermes/aiops/database/aiops.db "SELECT key, value, updated_at FROM aiops_config WHERE key = 'scheduler_last_heartbeat';"
# Expected: Recent timestamp (within 5 minutes)
```

### 3. Check Log Files  
```bash
grep -E "(HEARTBEAT|DASHBOARD)" ~/.hermes/aiops/cron/logs/scheduler.log | tail -10
# If empty: Function running but not logging
```

### 4. Manual Test
```bash  
cd /home/HERMES_USER/.hermes/aiops && python3 cron/scheduler.py heartbeat
# Should produce output like:
# [2026-06-01 11:59:00] [HEARTBEAT] Recording heartbeat
# [2026-06-01 11:59:00] [HEARTBEAT] Heartbeat recorded successfully
```

### 5. Check Log File Routing
The `log_message()` function writes to daily files: `~/.hermes/aiops/cron/logs/YYYY-MM-DD.log`
```bash
tail -5 ~/.hermes/aiops/cron/logs/$(date +%Y-%m-%d).log
# Should show recent HEARTBEAT entries after fix
```

## Custodian Detection Logic

The custodian checks for AIOps activity by:

1. **Reading log files**: Scans `~/.hermes/aiops/cron/logs/*.log` (3 most recent)
2. **Parsing timestamps**: Looks for `[YYYY-MM-DD HH:MM:SS]` pattern in lines
3. **Calculating staleness**: If newest timestamp > 20 minutes ago, triggers alert
4. **Publishing event**: Calls `hermes_events.publish_cron_failure()` with "system-cron" name

**Critical insight**: The custodian does NOT check the database directly — it only monitors log file activity. A function that updates the database successfully but logs nothing will be flagged as stale.

## Prevention Pattern

When writing AIOps scheduler functions:

1. **Always log function entry**: `log_message(task_name, "Starting [task description]")`
2. **Always log success**: `log_message(task_name, "Completed successfully")` 
3. **Always log errors**: `log_message(task_name, f"Failed: {str(e)}", "ERROR")`
4. **Use consistent task names**: "HEARTBEAT", "AUTO_APPROVAL", "DASHBOARD"
5. **Test logging**: Run manually and verify log output before deploying

## Related Files

- **Scheduler**: `~/.hermes/aiops/cron/scheduler.py`
- **Custodian**: `~/.hermes/ops_council/agents/custodian.py` (lines 451-481)
- **Log Directory**: `~/.hermes/aiops/cron/logs/`
- **Cron Schedule**: User crontab (`crontab -l`)

## Session Reference

This pattern was identified and fixed in session 2026-06-01, resolving repeated "AIOps scheduler stale" alerts that occurred despite the scheduler running correctly via cron.