---
type: Reference
title: Security Council Remediator
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

<!-- Merged from security-council-remediator during curator consolidation pass -->

---
name: security-council-remediator
description: Execution agent for Hermes Security Council - executes approved SEC-XXX findings with rollback capability and audit logging
category: devops
tags: [security, remediation, execution, automation]
---

# Security Council - Remediator Agent

Execution agent that carries out approved security remediations with automatic rollback capability and full audit logging. Part of the Hybrid Security Council architecture for RPi5.

## Purpose

The Remediator is triggered manually or automatically (after time-box) to:
- Execute approved package updates
- Fix permission violations
- Apply configuration changes
- Block malicious IPs via firewall
- Generate rollback commands for every action

## Architecture

```
┌──────────────────────────────────────────────┐
│         Remediator Agent (On-Demand)         │
│                                              │
│  ┌─────────────┐    ┌────────────────────┐  │
│  │  Scheduler  │ or │  Manual Trigger    │  │
│  │ (time-box)  │    │  (/remediate cmd)  │  │
│  └──────┬──────┘    └─────────┬──────────┘  │
│         │                     │             │
│         └──────────┬──────────┘             │
│                    ▼                        │
│         ┌─────────────────────┐             │
│         │  Lock Acquisition   │             │
│         │ (prevent conflicts) │             │
│         └──────────┬──────────┘             │
│                    ▼                        │
│         ┌─────────────────────┐             │
│         │   Pre-execution     │             │
│         │   (backup/snapshot) │             │
│         └──────────┬──────────┘             │
│                    ▼                        │
│         ┌─────────────────────┐             │
│         │   Execute Action    │             │
│         └──────────┬──────────┘             │
│                    ▼                        │
│         ┌─────────────────────┐             │
│         │   Verify Success    │             │
│         └──────────┬──────────┘             │
│                    ▼                        │
│         ┌─────────────────────┐             │
│         │   Log to Database   │             │
│         └─────────────────────┘             │
└──────────────────────────────────────────────┘
```

## Governance Rules

### Execution Authorization

| Severity | Source | Execution |
|----------|--------|-----------|
| Critical | Never auto | Requires explicit user approval |
| High | Never auto | Requires explicit user approval |
| Medium | Never auto | Requires explicit user approval |
| Low | Time-box | Auto-execute after 8 hours if no response |
| Info | Always auto | Execute immediately |

### Lock Mechanism

Before any remediation:
```sql
INSERT INTO council_locks (lock_id, expires_at, acquired_by, purpose)
VALUES ('remediation:SEC-001', datetime('now', '+1 hour'), 'remediator', 'package upgrade')
```

This prevents:
- Concurrent remediations
- Conflicting changes
- Double-execution of same finding

## Execution Modules

### 1. PackageRemediator

Handles apt package operations:
```bash
# Before (rollback)
dpkg -l package-name > /backup/package.pre.state
apt-get download package-name

# Execute
apt upgrade -y package-name

# Verify
dpkg -l package-name | grep -q "^ii"
```

Rollback command stored: `apt install -y package-name=old-version`

### 2. PermissionRemediator

Fixes file permissions:
```bash
# Before (rollback)
stat -c "%a" file > /backup/permission.pre.state

# Execute
chmod 700 file

# Verify
stat -c "%a" file | grep -q "700"
```

Rollback command stored: `chmod old-perm file`

### 3. ConfigRemediator (Manual only)

Applies configuration changes:
```bash
# Before (rollback)
cp config config.backup.$(date +%s)

# Manual only - no auto-execute for configs
```

### 4. FirewallRemediator

Blocks IPs via UFW:
```bash
# Before (rollback)
ufw status numbered

# Execute
ufw insert 1 deny from ip-address

# Rollback
ufw delete deny from ip-address
```

## Usage

### Manual Trigger
```python
# Via Telegram command
/remediate SEC-001

# Via direct invocation
cd ~/.hermes/security_council && python3 remediator.py --finding SEC-001
```

### Auto-execution (from Sentinel/Auditor)
```python
delegate_task(
    goal="Execute remediation for SEC-XXX after time-box expires",
    context={"finding_id": "SEC-001", "auto_approved": True},
    skills=['security-council-remediator']
)
```

### Time-box Scheduler
```cron
# Check auto-approval queue every hour
0 * * * * cd ~/.hermes/security_council && python3 remediator.py --auto-queue
```

## Output Format

### Success
```
✅ **SEC-001 Remediation Complete**

**Action:** sudo apt upgrade libcamera-ipa
**Executed:** 2026-04-01 15:30:22
**Duration:** 45 seconds
**Exit Code:** 0

**Verification:** Package upgraded to 0.7.0+rpt20260205-1
**Rollback Command:** `sudo apt install libcamera-ipa=0.6.0+rpt20251202-1`
**Rollback Stored:** /home/cleonard23/.hermes/security_council/rollback/SEC-001.sh

**Status:** RESOLVED
```

### Failure
```
❌ **SEC-001 Remediation Failed**

**Action:** sudo apt upgrade libcamera-ipa
**Executed:** 2026-04-01 15:30:22
**Exit Code:** 100

**Error:** Package dependencies cannot be resolved
**Stdout:** [output]
**Stderr:** [errors]

**Status:** ROLLBACK EXECUTED
**Rollback Result:** System restored to previous state
**Next Step:** Manual review required
```

## Safety Mechanisms

### 1. Dry-run Mode
```bash
# Test before executing
python3 remediator.py --finding SEC-001 --dry-run
```

### 2. Backup Creation
- Package states: `dpkg -l > backup/SEC-XXX.pre.dpkg`
- File backups: `cp file file.backup.SEC-XXX`
- Config backups: `tar czf backup/SEC-XXX.pre.tar.gz /etc/ssh`

### 3. Verification Steps
Every remediation includes post-execution verification:
- Package: `dpkg -l | grep package`
- Permission: `stat -c "%a" file`
- Config: `diff expected actual`
- Firewall: `ufw status | grep rule`

### 4. Automatic Rollback
On failure:
1. Log failure to remediation_log
2. Execute predefined rollback command
3. Verify rollback success
4. Mark finding as "rollback_executed"
5. Notify user

## Rollback Storage

```
~/.hermes/security_council/rollback/
├── SEC-001.sh      # Rollback script
├── SEC-002.sh
└── archive/
    └── 2026-04/
        └── SEC-001.rollback.tar.gz
```

Each rollback script:
```bash
#!/bin/bash
# Rollback for SEC-001
# Created: 2026-04-01 15:30:22

apt install -y libcamera-ipa=0.6.0+rpt20251202-1
echo "Rollback complete"
```

## Integration Points

### From Auditor/Sentinel
- Inputs: SEC-XXX ID, action to execute, rollback command
- Trigger: Time-box expiration or manual approval

### To User (Telegram)
- Success/failure notifications
- Rollback command for manual execution
- Verification results

### To Database
- `security_findings.status` → 'resolved' or 'rollback_executed'
- `remediation_log` → detailed execution record

## Error Handling

| Error | Response |
|-------|----------|
| Lock unavailable | Wait 5 min, retry |
| Command not found | Log, mark as 'failed', alert user |
| Dependency conflict | Attempt rollback, alert user |
| Permission denied | Log, escalate to CRITICAL |
| Verification failed | Execute rollback, alert user |
| Network failure | Retry 3x, then alert |

## Resource Usage on RPi5

| Operation | RAM | Duration | Notes |
|-----------|-----|----------|-------|
| Package upgrade | 100MB | 30-120s | Limited by SD card I/O |
| Permission fix | 5MB | <1s | Instant |
| Config change | 10MB | <5s | Depends on service restart |
| Firewall rule | 5MB | <1s | Instant |
| Full system update | 200MB | 5-15min | Major operation, manual only |

## Known Pitfalls

### Database View Column Mismatch
The `auto_approval_queue` VIEW only exposes these columns:
- `finding_id`, `title`, `severity`, `detected_at`
- `auto_approve_at`, `is_eligible_now`

It does **NOT** include `time_box_hours` from the base table.

**Bug:** Code that tries to access `finding['time_box_hours']` from auto-queue results will raise KeyError.

**Fix:** Use generic log messages or query the base table separately if you need time_box_hours:
```python
# WRONG - will crash
self.db.log_remediation(
    finding_id, 'approved', 'system',
    f"Auto-approved after {finding['time_box_hours']} hour time-box"
)

# CORRECT
self.db.log_remediation(
    finding_id, 'approved', 'system',
    "Auto-approved after time-box expired"
)
```

### Crontab Not Installed
Having `crontab.txt` in the security_council directory ≠ installed crontab.

**Check:** `crontab -l | grep security`
**Fix:** `crontab ~/.hermes/security_council/crontab.txt`

## Changelog

### 1.0.0 (2026-04-01)
- Initial remediator implementation
- 4 execution modules
- Automatic rollback capability
- Time-box auto-execution
