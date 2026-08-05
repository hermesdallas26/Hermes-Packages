---
type: Reference
title: Schema Drift Troubleshooting
description: 
node: hermes-node
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# AIOps Schema Drift Troubleshooting

## Symptom: Repeated `no such table` Errors in Cron Logs

Scheduler log shows the same error every cycle:
```
ERROR:escalation_engine:Error escalating incident 2026-04-17-INC000004: no such table: incident_escalation_log
```

The error repeats for the *same* incident IDs across days or weeks, even though the cron job is running.

## Root Cause: Production DB Missing Tables That Exist in Test Schema

The `test_aiops.py` test suite creates a *fresh* temp database with the full schema (including `incident_escalation_log`, `security_notifications`, `problem_approval_log`). But the production `aiops.db` may have been initialized earlier with a smaller schema, or the schema was evolved after the database was created.

When `escalation_engine.py` tries to escalate an incident:
1. It `INSERT INTO incident_escalation_log` — this fails with `no such table`
2. The exception is caught by `escalate_incident()` and logged
3. The `incidents` row is **never updated** (transaction rolled back or abandoned)
4. The incident stays in `NEW` status
5. Next cron cycle → same incident is picked up again → same error

## Stuck-Incident Pattern (Session 2026-05-21)

**Discovery:** Six April 17 test incidents stayed in `NEW` for 33 days because of a missing `incident_escalation_log` table. Every 15-minute cron cycle retried all six, logged six errors, and left them in `NEW` for the next cycle. After creating the table and running the scheduler once, all six escalated cleanly and the error stream stopped permanently.

**Lesson:** When you see repeated errors for the *same* incident IDs, the table write is failing and the incident is stuck. Fix the schema first, then re-run the scheduler to clear the backlog.

## Affected Tables

| Missing Table | Referenced By | Failure Symptom |
|---------------|---------------|-----------------|
| `incident_escalation_log` | `escalation_engine.py::escalate_incident()` | Repeated escalation errors; incidents stuck in `NEW` |
| `security_notifications` | `escalation_engine.py::_notify_security_council()` | Critical/High incidents never notify Security Council |
| `problem_approval_log` | `escalation_engine.py::process_problem_approval()` | Problem approval history missing; no audit trail |

## Fix

1. **Verify missing tables** (see `scripts/verify_aiops_schema.py`)
2. **Create missing tables** using schema from `tests/test_aiops.py`:
   ```sql
   CREATE TABLE IF NOT EXISTS incident_escalation_log (
       id INTEGER PRIMARY KEY AUTOINCREMENT,
       incident_id TEXT NOT NULL,
       from_status TEXT,
       to_status TEXT,
       escalated_to TEXT,
       escalation_reason TEXT,
       escalated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
       FOREIGN KEY (incident_id) REFERENCES incidents(id) ON DELETE CASCADE
   );

   CREATE TABLE IF NOT EXISTS security_notifications (
       id INTEGER PRIMARY KEY AUTOINCREMENT,
       incident_id TEXT NOT NULL,
       notification_type TEXT,
       priority_level TEXT,
       message TEXT,
       notified_at DATETIME DEFAULT CURRENT_TIMESTAMP,
       FOREIGN KEY (incident_id) REFERENCES incidents(id) ON DELETE CASCADE
   );

   CREATE TABLE IF NOT EXISTS problem_approval_log (
       id INTEGER PRIMARY KEY AUTOINCREMENT,
       problem_id TEXT NOT NULL,
       approved_by TEXT,
       approved_at DATETIME DEFAULT CURRENT_TIMESTAMP,
       is_auto_approve BOOLEAN DEFAULT FALSE,
       FOREIGN KEY (problem_id) REFERENCES problems(id) ON DELETE CASCADE
   );
   ```
3. **Re-run auto-approval** to clear backlog: `python3 cron/scheduler.py auto-approval`
4. **Verify** incidents transition to `IN_PROGRESS` and escalation log has entries.

## Prevention

- Always run `scripts/verify_aiops_schema.py` after any schema change or deployment.
- If a handler references a table, the table must exist in production before the handler is deployed.
- The test suite (`test_aiops.py`) is the authoritative schema source of truth.
