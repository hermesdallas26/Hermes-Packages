---
type: Reference
title: Workflow Monitor Pattern
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Workflow Monitor Agent — Full Pattern

## Overview

The Workflow Monitor is an Operations Council agent that inspects Hermes cron job output files to detect silent failures, empty output, and degraded content. It writes health metrics to `system_metrics`, creates `ops_findings` when unhealthy, and bridges to AIOps incidents for critical failures.

## Architecture

```
Hermes Cron (jobs.json + output/<job_id>/*.md)
    ↓
workflow_monitor.py --check
    ↓
    ├─ system_metrics   (metric_type='workflow', value=1.0|0.0)
    ├─ ops_findings     (if unhealthy — deduplicated, auto-resolved)
    └─ aiops.db/incidents (MONITORING type, HIGH priority)
```

## Source Location

- Agent: `~/.hermes/ops_council/agents/workflow_monitor.py`
- Wrapper (for cron): `~/.hermes/scripts/workflow_monitor_wrapper.py`
- Dashboard integration: `ops_archivist.py` (already has `get_workflow_health()`)

## Adding a New Workflow

1. Edit `MONITORED_WORKFLOWS` in `workflow_monitor.py`:

```python
MONITORED_WORKFLOWS = [
    ("6a67fd349180", "daily-briefing-morning", "Morning Briefing", "06:30 daily"),
    ("781799508311", "daily-briefing-evening", "Evening Briefing", "20:30 daily"),
    # Add yours:
    ("YOUR_JOB_ID", "your-workflow-name", "Expected Marker", "Schedule"),
]
```

2. Choose a marker that appears only in successful output.
3. Run `python3 workflow_monitor.py` to test.
4. Verify dashboard shows the new workflow.

## Health Check Logic

```python
def check_workflow_health(job: dict, marker: str) -> Tuple[bool, List[str]]:
    issues = []
    # 1. last_status must be "ok"
    if job.get("last_status") != "ok":
        issues.append(f"last_status='{job.get('last_status')}'")
    # 2. last_run_at within MAX_AGE_HOURS (default 25h)
    # 3. Output file > MIN_OUTPUT_BYTES (default 800)
    # 4. Output contains expected marker
    return len(issues) == 0, issues
```

## Database Writes

### system_metrics
```sql
INSERT INTO system_metrics (metric_type, metric_name, value, unit, timestamp, node)
VALUES ('workflow', 'workflow_daily_briefing_morning_health', 1.0, 'status', datetime('now'), 'HERMES_NODE');
```

### ops_findings (created when unhealthy)
- `finding_id`: auto-generated like `OPS-WF-DAILY_BRIEFING_MORNING-001`
- `severity`: 'high' or 'medium'
- `category`: 'service'
- `status`: 'open' (auto-resolved to 'resolved' when healthy again)
- `resource`: the workflow name
- Deduplicated: updates existing open finding rather than creating duplicates

### aiops.db incidents (created when unhealthy)
- `incident_type`: 'MONITORING'
- `priority_score`: 70 (HIGH)
- `detected_by`: 'OPS-WORKFLOW-MONITOR'
- `tags`: `["workflow", "daily-briefing", "cron"]`
- Deduplicated: reuses existing NEW/IN_PROGRESS incident within 24h

## Cron Setup

```bash
# Via hermes cron create (script must be in ~/.hermes/scripts/)
hermes cron create --name workflow-monitor --schedule "5 7,21 * * *" \
  --script workflow_monitor_wrapper.py --no-agent --deliver local
```

Runs at 7:05 AM and 9:05 PM — shortly after daily briefing windows.

## Verification Commands

```bash
# Run manually
cd ~/.hermes/ops_council && python3 agents/workflow_monitor.py

# Check metrics
sqlite3 ~/.hermes/ops_council/ops.db \
  "SELECT metric_name, value, timestamp FROM system_metrics WHERE metric_type='workflow' ORDER BY timestamp DESC;"

# Check findings
sqlite3 ~/.hermes/ops_council/ops.db \
  "SELECT finding_id, severity, title, status, resource FROM ops_findings WHERE category='service' ORDER BY detected_at DESC;"

# Check incidents
sqlite3 ~/.hermes/aiops/database/aiops.db \
  "SELECT id, summary, status, priority_score, detected_at FROM incidents WHERE detected_by='OPS-WORKFLOW-MONITOR' ORDER BY detected_at DESC;"

# Regenerate dashboard
cd ~/.hermes/ops_council && python3 agents/ops_archivist.py --dashboard
```

## Extending for Custom Checks

For workflows with complex success criteria, extend `check_workflow_health()`:

```python
def check_workflow_health(job: dict, marker: str) -> Tuple[bool, List[str]]:
    issues = []
    # ... existing checks ...
    if job.get("name") == "my-special-workflow":
        if not check_custom_condition():
            issues.append("Custom condition failed")
    return len(issues) == 0, issues
```

## Key Design Decisions

- **File-based over API-based:** Reads `jobs.json` and output `.md` files directly rather than calling a Hermes API. This avoids circular dependencies and works even if the gateway is temporarily down.
- **Marker-based validation:** Requires a unique string in output to distinguish real success from LLM hallucination or empty output.
- **Deduplication:** Ops findings and AIOps incidents are deduplicated so repeated monitor runs don't spam.
- **Auto-resolution:** When a workflow becomes healthy again, its open ops_finding is automatically resolved.
