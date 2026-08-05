---
type: Reference
title: Security Council Auditor
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

<!-- Merged from security-council-auditor during curator consolidation pass -->

---
name: security-council-auditor
description: Daily security auditor for Hermes Security Council - scans system for vulnerabilities, config drift, and policy violations
version: 1.0.0
author: cleonard23
category: devops
tags: [security, monitoring, audit, hardening, raspberry-pi]
---

# Security Council - Auditor Agent

Daily security scanner that detects vulnerabilities, configuration drift, and policy violations. Part of the Hybrid Security Council architecture for RPi5.

## Purpose

The Auditor runs as a subagent on a scheduled basis (daily at 09:00) to:
- Scan for outdated packages with security vulnerabilities
- Detect configuration drift in critical files (/etc/ssh/, sudoers, UFW, etc.)
- Verify file permissions on sensitive paths
- Check for unauthorized users or services
- Validate security controls are active

## Architecture

```
┌─────────────────┐
│   Cron Trigger  │ 0 9 * * *
└────────┬────────┘
         │
         ▼
┌─────────────────┐     ┌─────────────────┐
│    Auditor      │────▶│  SQLite State   │
│   (Subagent)    │     │   (findings)    │
└────────┬────────┘     └─────────────────┘
         │
         ▼
┌─────────────────┐     ┌─────────────────┐
│  Notifications  │────▶│  User (Monarch) │
│   Telegram/Log  │     │  Approval/Review│
└─────────────────┘     └─────────────────┘
```

## Governance Rules

| Severity | Auto-fix | Time-box | Approval |
|----------|----------|----------|----------|
| critical | No | N/A | Immediate notification |
| high | No | N/A | 1 hour window |
| medium | No | N/A | 4 hour window |
| low | Yes | 8 hours | Auto-approve if no response |
| info | Yes | 24 hours | Auto-approve if no response |

## Detection Categories

### 1. Package Vulnerabilities
```bash
# Scanned
apt list --upgradable
apt-get changelog <package> | grep -i "security\|CVE"

# Baseline compared against
config_baseline.resource_type = 'package'
```

### 2. Configuration Drift
Monitored files:
- `/etc/ssh/sshd_config` + `sshd_config.d/`
- `/etc/sudoers` + `sudoers.d/`
- `/etc/ufw/*.rules`
- `/etc/audit/rules.d/`
- `~/.hermes/config.yaml`
- `~/.ssh/authorized_keys`

### 3. Permission Violations
Monitored paths:
- `~/.hermes/` (should be 700)
- `~/.hermes/state.db` (should be 600)
- `/etc/ssh/` (should be 755/644)
- SUID binaries in unexpected locations

### 4. Authentication Anomalies
- Failed login attempts (last 24h)
- New user accounts
- Password changes
- Sudo violations

### 5. System Hardening Status
- UFW state (active/inactive)
- Auditd state
- SSH Protocol version
- Root login status

## Usage

### Manual Invocation
```python
delegate_task(
    goal="Run full security audit and report all findings",
    context="Hermes Security Council - Daily Auditor scan. Use /home/cleonard23/.hermes/security_council/auditor.py",
    toolsets=["terminal", "file", "execute_code"]
)
```

### Scheduled (Cron)
```crontab
# Daily at 09:00
0 9 * * * cd /home/cleonard23/.hermes/hermes-agent && venv/bin/python -c "
from tools.delegate_tool import delegate_task
delegate_task(
    goal='Execute daily security audit',
    skills=['security-council-auditor']
)" >> ~/.hermes/logs/auditor_cron.log 2>&1
```

## Output Format

All findings use standardized SEC-XXX tagging:

```
⚠️ SEC-001 - CRITICAL: OpenSSH vulnerable to CVE-2024-XXXX
Category: package
Resource: openssh-server
Current: 1:10.0p1-7
Recommended: 1:10.0p1-7+deb13u1
Auto-approvable: No
Action Required: Run 'sudo apt upgrade openssh-server'

⚠️ SEC-002 - LOW: File permissions on ~/.hermes/logs
Category: permissions
Resource: /home/cleonard23/.hermes/logs
Current: 755 (world-readable)
Recommended: 700
Auto-approvable: Yes (8h time-box)
Action: chmod 700 ~/.hermes/logs
```

## Database Schema

See: `/home/cleonard23/.hermes/security_council/schema.sql`

Key tables:
- `security_findings` - All detected issues
- `remediation_log` - Audit trail of actions
- `config_baseline` - Known-good states
- `config_drift` - Unexpected changes

## Remediation Flow

```
Detect ──▶ Store in DB ──▶ Notify User ──▶ [Time-box] ──▶ Auto-fix
                │                             │
                └────── User Approves ◀───────┘
```

## Integration Points

### To Sentinel (Continuous Monitor)
- Consumes: Real-time anomaly alerts elevated to findings
- Produces: Baseline updates after approved changes

### To Remediator (Execution Agent)
- Triggered by: Approved findings with executable actions
- Handoff: finding_id + rollback_command

### To Archivist (Documentation)
- Weekly digest of all findings metrics
- Compliance report generation

## Exit Codes

| Code | Meaning |
|------|---------|
| 0 | Audit completed, no findings |
| 1 | Audit completed, findings recorded |
| 2 | Audit failed (system error) |
| 3 | Partial audit (some checks failed) |

## File Structure

```
~/.hermes/security_council/
├── schema.sql           # Database schema
├── auditor.py           # Main audit logic
├── scanner_modules/
│   ├── package_scanner.py
│   ├── config_scanner.py
│   ├── permission_scanner.py
│   └── auth_scanner.py
├── baselines/           # Per-resource baseline JSON files
├── templates/           # Report templates
└── logs/
    ├── auditor_YYYYMMDD.log
    └── findings_SEC-XXX.md
```

## Related Skills

- `security-council-sentinel` - Continuous monitoring
- `security-council-remediator` - Automated remediation
- `security-council-archivist` - Compliance & metrics

## Changelog

### 1.0.0 (2026-03-31)
- Initial auditor implementation
- 5 detection categories
- SQLite-backed state management
- Telegram notification integration
