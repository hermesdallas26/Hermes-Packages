---
type: Reference
title: Monitoring Gap Remediation
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Monitoring Gap Remediation — M1-M6 Framework

Reference for the systematic feedback loop established in `~/.hermes/memory/meta/wiki/ops-runbook.md`. Every incident that escapes auto-detection becomes a learning opportunity to close a monitoring gap.

## The Five-Question Post-Incident Review

Ask these for every incident, regardless of severity:

1. **What failed?** — The specific technical failure mode.
2. **When did it start?** — Exact timeline with log evidence.
3. **Why didn't we detect it?** — Which monitoring layer had the gap.
4. **How do we detect it next time?** — Specific metric, check, or alert to add.
5. **How do we prevent recurrence?** — Guardrails, validations, or process changes.

Do not skip question 3. "We didn't know" is the starting point, not the answer.

## Monitoring Layer Reference

| Layer | What It Checks | Frequency | Owned By | Typical Gap |
|-------|---------------|-----------|----------|-------------|
| **Log Monitoring** (`log_monitor.py`) | Error rates, log rotation, backup failures, critical patterns | Every 30 min | Ops Council | Did not pattern-match critical errors |
| **Service Health** (`service_health_collector.py`) | systemd service state, process health, Telegram polling | Every 5 min | Ops Council | No process count or app-specific metrics |
| **System Metrics** (`custodian.py`) | CPU, memory, disk, temp, latency, DNS | Every 5 min | Ops Council | No zombie count or application metrics |
| **Security Monitoring** (`sentinel.py`) | Auth failures, config drift, audit anomalies | Continuous | Security Council | Not applicable to infra incidents |
| **AIOps Scheduler** (`aiops.py`) | Problem catalog, auto-approval, escalation | Every 15 min | AIOps | Gateway/platform health not in catalog |
| **Event Bus** (`p3p4_engine.py`) | Valkey pub/sub for anomaly, service_failure, cron_failure | Event-driven | Ops Council | Missing event types for new failure modes |
| **Gateway Self-Check** (`gateway/platforms/telegram.py`) | Retry logic for transient failures | Per-poll cycle | Gateway | Retry logic masks permanent failures |
| **End-to-End Probe** (`gateway_e2e_probe.py`) | Send test message, verify receipt, detect polling conflicts | Every 5 min | Ops Council | Did not exist before M2 |

**Rule:** An incident that reaches the user before any layer fires is a **P0 monitoring gap**. Fix within 24 hours.

## Gap Remediation Workflow

When a gap is identified:

1. **Document** in `incidents.md` with the five-question review.
2. **Classify** the gap by monitoring layer (see table above).
3. **Propose** a fix with one of these patterns:
   - **Pattern A: Extend existing collector** — Add check to `service_health_collector.py`, `custodian.py`, or `log_monitor.py`
   - **Pattern B: New event type** — Add event publisher + p3p4_engine handler
   - **Pattern C: Gateway enhancement** — Modify retry logic or add self-monitoring
   - **Pattern D: End-to-end probe** — New standalone check (highest confidence, highest cost)
4. **Implement** the fix with schema migration if needed.
5. **Verify** by running the collector manually and checking output.
6. **Update wiki** — `decisions.md` for the decision, `homelab.md` for operational context.
7. **Schedule** follow-up review in 7 days to verify the new check is firing correctly and not creating noise.
8. **Track in PMOrg** — Register as a project/epic so the improvement is visible and accountable.

## Active Monitoring Improvements (M1–M6)

Status tracking for the canonical monitoring gap improvements:

| ID | Improvement | Status | Owner | Verification |
|----|------------|--------|-------|-------------|
| M1 | Telegram polling conflict detection | **LIVE** | Ops Council | `service_health_collector.py` checks `errors.log` for `getUpdates` conflicts; publishes Valkey event if ≥3 in 10min |
| M2 | End-to-end gateway message flow health | **LIVE (FIXED)** | Ops Council | `gateway_e2e_probe.py` sends `getMe` + outbound message test, passively detects conflicts from gateway.log (was using `getUpdates`, which caused 574 conflicts in 48h; fixed 2026-06-09) |
| M3 | Process count / zombie / duplicate monitoring | **LIVE** | Ops Council | `service_health_collector.py` checks zombie count and duplicate processes |
| M4 | Configurable critical log pattern monitoring | **LIVE** | Log Monitor | `log_monitor.py` reads `critical_log_patterns.json`, matches against `errors.log`, persists to DB, prints in report, publishes Valkey events |
| M5 | Gateway retry logic escalation | Planned | Gateway | Repeated conflicts → ERROR log + optional exit |
| M6 | AIOps problem catalog expansion | Planned | AIOps | Add gateway/platform health categories |

## Critical Log Pattern Configuration

File: `~/.hermes/ops_council/critical_log_patterns.json`

```json
{
  "patterns": [
    {
      "id": "TG_POLL_CONFLICT",
      "pattern": "Conflict: terminated by other getUpdates request",
      "severity": "critical",
      "category": "telegram_polling_conflict",
      "alert_threshold_count": 3,
      "alert_threshold_window_minutes": 10,
      "description": "Multiple Telegram bots polling with same token"
    }
  ]
}
```

**Integration points:**
- `log_monitor.py` `check_critical_patterns()` reads this file and matches against `~/.hermes/logs/errors.log`
- Matches are persisted to `log_health_findings` table with category from the pattern
- Valkey events are published via `hermes_events.publish_anomaly()`
| **End-to-End Probe** (`gateway_e2e_probe.py`) | Token validity (`getMe`), outbound message test, passive conflict detection from gateway.log | Every 5 min | Ops Council | Originally used active `getUpdates`, which itself caused conflicts (see M2-Fixed below) |

### M2-Fixed: Passive Conflict Detection Pattern (2026-06-09)

The original M2 probe called `getUpdates(limit=1, timeout=5)`, which caused the probe to **become the source of the conflicts it was trying to detect** — 574 conflicts in 48 hours. The probe was rewritten with a two-stage passive check:

1. **Token/API health** via `getMe` (~400 ms, read-only, no poll state)
2. **Conflict evidence** via `tail gateway.log` for "terminated by other getUpdates request" lines within the last 10 minutes

This eliminates the 409-causing behavior while still detecting actual secondary pollers. See `references/telegram-health-probe-pattern.md` in the `event-driven-operations` skill for the full implementation.

**Rule:** Never call `getUpdates` from any process other than the gateway itself. Use `getMe` + log scraping instead.

## Quick Diagnostic Commands

**Check for Telegram polling conflicts:**
```bash
grep "Conflict: terminated by other getUpdates" ~/.hermes/logs/errors.log | tail -5
```

**Check running Telegram-related processes:**
```bash
ps aux | grep -E "(run_polling|getUpdates|telegram|approval_agent|fw-telegram)" | grep -v grep
```

**Check systemd Telegram services:**
```bash
systemctl --user list-units | grep -i telegram
```

**Check zombie processes:**
```bash
ps aux | awk '$8 == "Z" {print}'
```

**Check for duplicate daemon processes:**
```bash
ps aux | grep -E "(custodian\.py|gateway run|approval_agent)" | grep -v grep
```

**Run service health collector manually:**
```bash
cd ~/.hermes/ops_council && python3 agents/service_health_collector.py
```

**Run log monitor manually:**
```bash
cd ~/.hermes/ops_council && python3 agents/log_monitor.py --check
```

**Run e2e probe manually:**
```bash
cd ~/.hermes/ops_council && python3 agents/gateway_e2e_probe.py --check
```

**Check service health database:**
```bash
sqlite3 ~/.hermes/ops_council/ops.db "SELECT service_name, last_status, consecutive_failures, last_error FROM service_health WHERE last_status != 'up';"
```

## Prevention Checklists

### Before Enabling Any New Telegram Bot Service
- [ ] Verify dedicated bot token (not main gateway token)
- [ ] Run `systemctl --user list-units | grep -i telegram`
- [ ] Run `ps aux | grep -E "(run_polling|getUpdates|telegram)"`
- [ ] Add `ConditionPathExists` + `ExecStartPre` token validation to service unit
- [ ] Document in `homelab.md` under **Telegram Bot Token Management**
- [ ] Add to `service_health_collector.py` SERVICES list if it should be monitored

### Before Modifying Any Cron-Invoked Script
- [ ] Verify `--once` / `--check` argument parsing exists and exits cleanly
- [ ] Test: `timeout 30 script.py --once` → verify exit code 0
- [ ] Verify no orphan processes: `ps aux | grep script.py`
- [ ] Update crontab comment to document the flag

### Before Modifying service_health Schema
- [ ] Update `schema.sql` with new CHECK constraints
- [ ] Migrate existing data if CHECK constraint changes
- [ ] Test collector manually after migration
- [ ] Document change in `decisions.md`
