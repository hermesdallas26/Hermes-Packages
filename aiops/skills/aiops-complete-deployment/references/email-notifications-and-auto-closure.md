---
type: Reference
title: Email Notifications And Auto Closure
description: 
node: hermes-node
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Email Notifications & Auto-Closure Implementation (May 2026)

> **Note:** The `aiops-email-notifications` cron job referenced in this document was retired on 2026-07-18 as part of system optimization. The email notification infrastructure described here is still valid but no longer has an active cron trigger. The `security-auto-closer` cron job was also retired. This document is preserved for reference.

This document captures the specific implementation details for deploying real-time email notifications and automated security findings lifecycle management.

## Session Context

**Date:** May 31, 2026  
**User Request:** Email notifications for incidents/problems and 12-hour auto-closure of security findings  
**Result:** Working email notification system + 95% complete auto-closer  

## Email Notification System - WORKING

### Files Created
- `~/.hermes/scripts/aiops_email_notifier.py` (10,925 bytes)
- Cron job: `aiops-email-notifications` (every 10 minutes)

### Key Implementation Details

**Email Target:** `aiops@example.com` (user's existing operational email)

**Gmail API Pattern (Replicated from Daily Briefing):**
```python
GAPI_BASE = [
    HERMES_HOME / "gw-venv" / "bin" / "python", 
    HERMES_HOME / "skills" / "productivity" / "google-workspace" / "scripts" / "google_api.py"
]

def _send_email(self, subject: str, body: str) -> bool:
    gapi_cmd = list(GAPI_BASE) + [
        "gmail", "send",
        "--to", USER_EMAIL,
        "--subject", subject,
        "--body", body
    ]
    result = subprocess.run(gapi_cmd, capture_output=True, text=True, timeout=30)
    return result.returncode == 0
```

**Database Schema Corrections Made:**
- `incidents.incident_id` → `incidents.id`
- `problems.problem_id` → `problems.id`  
- `problems.summary` → `problems.title`

**State Tracking:**
```json
{
  "last_check": "2026-05-31T15:06:49.276122",
  "notified_incidents": {
    "2026-05-24-INC000001": {
      "status": "IN_PROGRESS",
      "notified_at": "2026-05-31T15:06:49.276122"
    }
  },
  "notified_problems": {
    "2026-05-25-PRB000001": {
      "status": "PROPOSED", 
      "notified_at": "2026-05-31T15:06:49.276122"
    }
  }
}
```

**Testing Results:**
```
✅ Email sent: [AIOps Alert] Incident 2026-05-24-INC000002 - Workflow 'daily-briefing-evening' failed health check
✅ Email sent: [AIOps Alert] Incident 2026-05-24-INC000001 - Workflow 'daily-briefing-morning' failed health check
✅ Email sent: [AIOps Alert] Problem 2026-05-25-PRB000001 - Recurring issues in hermes-cron
...
✅ Sent 14 notification(s)
```

## Security Auto-Closer - 95% WORKING

### Files Created
- `~/.hermes/scripts/security_auto_closer.py` (10,940 bytes)
- Cron job: `security-auto-closer` (every 2 hours)

### Implementation Details

**Target Findings:** "Auto-block:" SSH intrusion blocks
```python
AUTO_CLOSE_RULES = {
    "auto_block": {
        "delay_hours": 12,
        "match_criteria": {"title_contains": ["Auto-block:"]},
        "close_reason": "Auto-closure: SSH intrusion blocked and monitored for 12 hours"
    }
}
```

**Eligible Findings Identified:** 3,323 findings ready for auto-closure  
**Current Status:** Logic working, timestamp parsing needs refinement

**Schema Corrections Made:**
- Removed references to non-existent `auto_resolved` column
- Updated to use `auto_approvable` and `time_box_hours` columns
- Status change: `closed` → `resolved` (matches actual schema options)
- Resolution field: `resolution` → `resolution_notes`

**Database Schema Challenge:**
Security findings use microsecond precision timestamps:
```
2026-05-28T20:56:43.142690+00:00
```

Current parsing handles basic ISO format but needs refinement for microseconds.

**Audit Logging:**
```
2026-05-31T15:07:27.717159 | 📊 Pre-closure stats: 3746 open, 3323 eligible
2026-05-31T15:07:27.740736 | 📊 Evaluating 3746 open findings for auto-closure
2026-05-31T15:07:27.741413 | ✅ No findings eligible for auto_block rule
```

## Database Schema Debugging Workflow (Refined)

### Problem Pattern
New scripts fail with "no such column" errors when assumptions don't match production schema.

### Systematic Fix Process
1. **Inspect actual schema:** `sqlite3 db.db ".schema table_name"`
2. **Sample real data:** `sqlite3 db.db "SELECT * FROM table LIMIT 5"`
3. **Compare column names:** Look for `id` vs `incident_id`, `title` vs `summary`
4. **Update queries systematically:** Fix all column references before testing
5. **Test incrementally:** Run script manually, then deploy to cron

### Common Schema Differences
| Expected | AIOps Actual | Security Actual |
|----------|-------------|-----------------|
| `incident_id` | `id` | `finding_id` |
| `problem_id` | `id` | N/A |
| `summary` (problems) | `title` | `title` |
| `status = 'closed'` | `status = 'resolved'` | `status = 'resolved'` |
| `resolution` | N/A | `resolution_notes` |
| `auto_resolved` | N/A | `auto_approvable` |

### Prevention
Always inspect production schema before writing queries, especially when replicating patterns across different database systems.

## Next Steps

1. **Email System:** ✅ Deployed and working (10-minute notifications active)
2. **Auto-Closer:** Fix timestamp parsing for microseconds, then 3,323 findings will auto-close
3. **Monitoring:** Both systems have cron jobs with logging for operational visibility

## Files Reference

**Scripts:**
- `~/.hermes/scripts/aiops_email_notifier.py` - Email notification system
- `~/.hermes/scripts/security_auto_closer.py` - Auto-closure system

**Cron Jobs:**
- `aiops-email-notifications` (job_id: 2cf6c9d37429) - Every 10 minutes
- `security-auto-closer` (job_id: ac8ed15be044) - Every 2 hours

**State Files:**
- `~/.hermes/aiops/email_notifier_state.json` - Notification tracking
- `~/.hermes/security_council/logs/auto_closer.log` - Auto-closure audit log