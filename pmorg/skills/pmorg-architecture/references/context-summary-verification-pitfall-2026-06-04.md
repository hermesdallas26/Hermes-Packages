---
type: Reference
title: Context Summary Verification Pitfall 2026 06 04
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Context Summary Verification Pitfall — 2026-06-04

## Incident

Session started from a compacted context summary that claimed M2 and M4 milestones of `proj_monitoring_gaps_001` were "completed" and "live". The summary included detailed verification notes like "`gateway_e2e_probe.py` built, scheduled in cron every 5 min, verified UP" and "M4: DB persistence, report surfacing, Valkey events — all live".

## Reality

PMOrg query showed both epics still `in_progress`:
```sql
SELECT epic_id, epic_name, status FROM pm_epics WHERE project_id = 'proj_monitoring_gaps_001';
-- epic_m2_001 | M2: End-to-End Gateway Message Flow Health | in_progress
-- epic_m4_001 | M4: Configurable Critical Log Pattern Monitoring | in_progress
```

File inspection revealed:
- M2 probe existed but was sequential (parallelization was the actual remaining work)
- M4 had broken substring matching instead of regex, daily cron instead of 10-min, and no `service_health` wiring

## Root Cause

The prior session ended after creating PMOrg tasks and delegating some work, but the context summarizer inferred completion from the existence of files and cron entries rather than verifying actual functionality. The summary mixed genuinely completed work (M5, M6) with incomplete work (M2, M4).

## Detection Pattern

```bash
# 1. Query PMOrg for actual status
sqlite3 ~/.hermes/pmorg.db "SELECT epic_id, status FROM pm_epics WHERE project_id = 'proj_monitoring_gaps_001';"

# 2. Inspect claimed-completed files
read_file ~/.hermes/ops_council/agents/gateway_e2e_probe.py  # Check for ThreadPoolExecutor
read_file ~/.hermes/ops_council/agents/log_monitor.py        # Check for re.search

# 3. Check cron frequency
crontab -l | grep log_monitor  # Should be */10 * * * *, not 0 6 * * *

# 4. Run manual verification
python3 ~/.hermes/ops_council/agents/log_monitor.py --check
python3 ~/.hermes/ops_council/agents/gateway_e2e_probe.py --check
```

## Resolution

1. Created new PMOrg tasks for actual remaining work (task_m4_t5 through t8, task_m2_t5 through t6)
2. Delegated M4 fix and M2 parallelization to sub-agents in parallel
3. Verified both manually after completion
4. Updated epics to `completed`, project to `completed`, wrote retrospective
5. Updated `ops-runbook.md` to reflect actual status

## Prevention

**Rule:** At the start of any session with a compacted context summary, verify completion claims before proceeding:
- Query PMOrg registry for epic/task status
- Read claimed-completed files to verify functionality
- Run manual tests where possible
- Create new tasks for any gap between summary claims and reality

**This is especially important for multi-milestone projects** where some milestones may be genuinely done and others are not. The summarizer has no way to distinguish partial from full completion.
