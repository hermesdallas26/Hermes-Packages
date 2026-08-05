---
type: Reference
title: Security Council Sentinel
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

<!-- Merged from security-council-sentinel during curator consolidation pass -->

---
name: security-council-sentinel
description: Continuous security monitor for Hermes Security Council - real-time log analysis, anomaly detection, and immediate threat response
category: devops
tags: [security, monitoring, realtime, anomaly-detection, log-analysis]
---

# Security Council - Sentinel Agent

Continuous security monitoring that analyzes logs in real-time, detects anomalies, and triggers immediate alerts. Part of the Hybrid Security Council architecture for RPi5.

## Purpose

The Sentinel runs continuously as a background process to:
- Monitor authentication logs (`/var/log/auth.log`) for brute force attempts
- Watch security audit logs for policy violations
- Detect filesystem changes in critical directories
- Monitor network connections for unexpected activity
- Track resource usage (CPU/memory) for cryptomining indicators

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                        Sentinel Agent                        │
│                        (Continuous)                          │
├─────────────┬─────────────┬─────────────┬───────────────────┤
│ auth_tail   │ audit_tail  │ fs_watch    │ net_monitor       │
│             │             │             │                   │
│(/var/log/   │(/var/log/   │(~/.hermes/, │ (ss -tuln         │
│ auth.log)   │ audit.log)  │ /etc/ssh)   │  connections)     │
└──────┬──────┴──────┬──────┴──────┬──────┴─────────┬─────────┘
       │             │             │                │
       └─────────────┴──────┬──────┴────────────────┘
                            │
                            ▼
              ┌─────────────────────────┐
              │   Anomaly Detector      │
              │  (pattern matching)     │
              └───────────┬─────────────┘
                          │
              ┌───────────┴───────────┐
              │                       │
              ▼                       ▼
    ┌─────────────────┐   ┌─────────────────┐
    │   Elevate to    │   │   Immediate     │
    │   SEC-XXX       │   │   Alert         │
    │   (auditor.db)  │   │   (telegram)    │
    └─────────────────┘   └─────────────────┘
```

## Governance Rules

| Pattern | Severity | Response Time | Auto-action |
|---------|----------|---------------|-------------|
| Failed SSH login > 5/min | HIGH | Immediate | Alert only |
| Failed sudo > 3 in 10 min | CRITICAL | Immediate | Alert + notify |
| New SUID binary | HIGH | 30 sec | Elevate to SEC-XXX |
| /etc/shadow accessed | CRITICAL | Immediate | Alert + notify |
| Outbound connection to uncommon port | MEDIUM | 5 min | Log only |
| CPU spike > 90% for > 5 min | MEDIUM | 5 min | Alert |
| File in ~/.hermes deleted | LOW | Immediate | Elevate to SEC-XXX |

## Detection Patterns

### 1. Authentication Monitoring
```python
# Patterns detected
FAILED_SSH_PATTERN = r"Failed password for .* from (\d+\.\d+\.\d+\.\d+)"
INVALID_USER_PATTERN = r"Invalid user .* from (\d+\.\d+\.\d+\.\d+)"
ACCEPTED_KEY_PATTERN = r"Accepted publickey for .* from (\d+\.\d+\.\d+\.\d+)"
SUDO_VIOLATION_PATTERN = r".*sudo:.*authentication failure"
```

### 2. Auditd Integration
```python
# Syscall monitoring via auditd
auditctl -w /etc/passwd -p wa -k identity
auditctl -w /etc/shadow -p wa -k identity
auditctl -w /etc/sudoers -p wa -k sudoers
auditctl -w /usr/bin/sudo -p x -k sudo_exec
```

### 3. Filesystem Watch
Monitored paths:
- `/home/cleonard23/.hermes/` - Hermes configuration changes
- `/etc/ssh/` - SSH key/config modifications
- `/etc/sudoers.d/` - Sudo rule changes
- `/tmp/` - Suspicious executable creation

### 4. Network Monitoring
```python
# Track new listening ports
ss -tlnp | grep LISTEN

# Track established connections  
ss -tn | grep ESTAB

# Detect changes from baseline
```

## Usage

### Standalone Mode
```bash
# Start sentinel manually
python3 /home/cleonard23/.hermes/security_council/sentinel.py

# Run as systemd service
systemctl --user start security-sentinel
```

### Systemd Service
```ini
# ~/.config/systemd/user/security-sentinel.service
[Unit]
Description=Hermes Security Council Sentinel
After=network.target

[Service]
Type=simple
ExecStart=/home/cleonard23/.hermes/hermes-agent/venv/bin/python \
    /home/cleonard23/.hermes/security_council/sentinel.py
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
```

## Output Format

Sentinel generates two types of outputs:

### 1. Immediate Alerts (High/Critical)
```
🚨 **CRITICAL SECURITY EVENT**
**Sentinel Alert:** Sudo authentication failure spike
**Time:** 2026-04-01 14:32:15 UTC
**Details:**
- User: cleonard23
- Failed attempts: 5 in 2 minutes
- Source: local

**Action:** Review /var/log/auth.log
**Findings ID:** SEC-024 (auto-created)
```

### 2. Elevated Findings (Stored for Remediator)
```
⚠️ **SEC-024** - HIGH (Sentinel detected)
**Category:** auth
**Severity:** HIGH
**Resource:** /var/log/auth.log
**Anomaly:** Failed SSH from 192.168.1.100 (15 attempts)
**Auto-approvable:** No
**Pattern:** Brute force attack indicator
**Action:** Review and potentially block IP
```

## Anomaly Detection Thresholds

| Metric | Window | Threshold | Severity |
|--------|--------|-----------|----------|
| Failed SSH | 5 min | > 10 | HIGH |
| Failed sudo | 10 min | > 3 | CRITICAL |
| New outbound port | 1 hour | > 5 new | MEDIUM |
| File creation in /tmp | 1 hour | > 50 | MEDIUM |
| CPU usage | 5 min | > 90% | MEDIUM |
| Network bytes/sec | 5 min | > 10MB/s | HIGH |

## Integration Points

### From Auditor
- Receives: Baseline configurations (what "normal" looks like)
- Uses: Same SQLite database for SEC-XXX creation

### To Remediator
- Triggers: IP blocking, firewall rules, user lockout
- Handoff: SEC-XXX + supporting evidence

### To User (Telegram)
- Real-time alerts for HIGH/CRITICAL
- Daily digest of MEDIUM/LOW anomalies

## Resource Usage on RPi5

| Component | RAM | CPU | Notes |
|-----------|-----|-----|-------|
| Log tail | 10MB | 1-2% | Efficient line-by-line reading |
| Auditd stream | 5MB | <1% | Kernel-level, low overhead |
| fs_watch | 20MB | <1% | inotify on Linux |
| Network monitor | 10MB | 1% | Periodic polling |
| **Total** | ~50MB | 3-5% | Well within RPi5 limits |

## Performance Optimizations

1. **Log tailing**: Uses `tail -F` equivalent (only new lines)
2. **Rate limiting**: Batches events within 30-second windows
3. **SQLite WAL mode**: Non-blocking writes to security.db
4. **Selective alerting**: Only notify on threshold breach, not every event

## Exit Conditions

Sentinel runs continuously unless:
- SIGTERM/SIGINT received (graceful shutdown)
- Fatal error (logs to syslog, exits with code 2)
- Config reload requested (SIGHUP)

## Changelog

### 1.0.0 (2026-04-01)
- Initial sentinel implementation
- 4 monitoring modules
- Real-time anomaly detection
- SQLite-backed SEC-XXX elevation
