---
type: Skill

name: security-council-architecture
description: Multi-agent security council system for continuous vulnerability monitoring, configuration drift detection, and automated remediation on self-hosted systems
category: devops
version: 1.0.0
tags: [security, monitoring, automation, deployment-package]
---

# Security Council Architecture

A multi-agent security monitoring system designed for resource-constrained environments (Raspberry Pi, home servers). Combines scheduled audits, continuous monitoring, and automated remediation with human oversight.

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                    Security Council                         │
├─────────────┬─────────────┬─────────────┬───────────────────┤
│  Auditor    │  Sentinel   │ Remediator  │   Archivist       │
│  (Daily)    │ (Continuous)│ (On-demand) │  (Weekly)         │
├─────────────┼─────────────┼─────────────┼───────────────────┤
│ Package     │ Auth logs   │ Executes    │ Metrics/          │
│ vulns       │ File watch  │ approved    │ Compliance        │
│ Config      │ Resource    │ fixes       │ reporting         │
│ drift       │ monitoring  │ Rollback    │                   │
└─────────────┴─────────────┴─────────────┴───────────────────┘
              │
              ▼
    ┌─────────────────────┐
    │   SQLite Backend    │
    │  security.db        │
    └─────────────────────┘
              │
              ▼
    ┌─────────────────────┐
    │  User (Monarch)     │
    │  Telegram/CLI       │
    └─────────────────────┘
```

## Governance Model: The Monarch

User maintains veto/approval authority. Agents can recommend but not execute without authorization (except time-boxed low-risk items).

| Severity | Auto-approve | Time-box | Requires Approval |
|----------|-------------|----------|-------------------|
| Critical | No | N/A | Always |
| High | No | N/A | Always |
| Medium | No | 4h window | Yes |
| Low | Yes | 8h | After timeout |
| Info | Yes | 24h | After timeout |

## Database Schema

### Core Tables

**security_findings** - Central registry of all issues

```sql
- finding_id (SEC-001, SEC-002, etc.)
- severity, category, status
- affected_resource, current_state, recommended_action
- auto_approvable (INTEGER 0/1, NOT "auto_approved")
- time_box_hours
- created_at, detected_at, approved_at, executed_at, resolved_at
- rollback_command
- agent_source, detection_method
```

**Column name pitfalls:**
- Use `resolved_at` for resolution timestamp (there is NO `remediated_at` column)
- Use `auto_approvable` for auto-approval flag (NOT `auto_approved`)
- `created_at` and `detected_at` both exist; prefer `created_at` for date-range filters

**remediation_log** - Complete audit trail

```sql
- finding_id
- action_type (detected|notified|approved|executed|rolled_back|verified)
- performed_by, action_details
- stdout, stderr, exit_code
```

**config_baseline** - Known-good states

```sql
- resource_path, resource_type
- baseline_hash, baseline_permissions
- last_verified_at
```

### Views

**auto_approval_queue** - Findings eligible for automatic execution

```sql
SELECT * FROM security_findings
WHERE status = 'open' 
AND auto_approvable = 1 
AND datetime('now') >= datetime(detected_at, '+' || time_box_hours || ' hours')
```

**open_findings_summary** - Prioritized dashboard

```sql
-- Ordered by severity, then age
```

## Agent Specifications

### 1. Auditor (Scheduled)

**Frequency:** Daily at 09:00 via cron

**Modules:**
- `PackageScanner` - Query apt for outdated packages
- `ConfigScanner` - Compare file hashes to baselines
- `PermissionScanner` - Validate file permissions

**Output:**
- SQLite findings with SEC-XXX IDs
- Markdown report to `findings/audit_YYYYMMDD_HHMMSS.md`
- Telegram summary notification

**Key Code Pattern:**

```python
class PackageScanner:
    SEVERITY_MAP = {
        'critical': ['openssh', 'openssl', 'sudo', 'linux-image'],
        'high': ['chromium', 'firefox', 'curl', 'wget'],
        'medium': ['vim', 'nano', 'git'],
        'low': []  # Everything else
    }
    
    def is_auto_approvable(self, pkg, severity) -> (bool, int):
        if severity in ['critical', 'high']:
            return False, 0
        elif severity == 'medium':
            return False, 4
        else:
            return True, 8  # 8 hour time-box
```

### 2. Sentinel (Continuous)

**Runtime:** Background daemon via systemd user service

**Monitors:**
- `/var/log/auth.log` - SSH brute force, sudo abuse
- Critical files - `~/.hermes/config.yaml`, `/etc/ssh/sshd_config`
- System resources - CPU > 90% sustained

**State Management:**

```python
# Track file positions for tail -F behavior
state_file = STATE_DIR / "auth_monitor.position"

# Sliding window for rate detection
failed_ssh = deque(maxlen=100)  # (timestamp, ip) pairs
```

**Anomaly Thresholds:**

```python
THRESHOLDS = {
    'failed_ssh_per_5min': 10,
    'failed_sudo_per_10min': 3,
    'cpu_percent_sustained': 90,
}
```

### 3. Remediator (On-Demand)

**Triggers:**
- Manual: Telegram command `/remediate SEC-001`
- Auto: Cron checks `auto_approval_queue` every hour
- Delegated: `delegate_task()` for complex remediations

**Safety Mechanisms:**
1. **Lock acquisition** - Prevents concurrent remediations
2. **Pre-execution backup** - `dpkg -l`, file copies
3. **Dry-run mode** - Test before execute
4. **Automatic rollback** - On failure, execute stored rollback command
5. **Verification** - Confirm fix before marking resolved

**Rollback Storage:**

```bash
~/.hermes/security_council/rollback/
├── SEC-001.sh           # Generated rollback script
├── SEC-002.sh
└── archive/
    └── YYYY-MM/
        └── SEC-XXX.rollback.tar.gz
```

## Implementation Steps

### Phase 1: Foundation

1. **Create database schema**
   ```bash
   mkdir -p ~/.hermes/security_council/{baselines,logs,findings,state,rollback}
   sqlite3 ~/.hermes/security_council/security.db < schema.sql
   ```

2. **Implement Auditor**
   - Run `python3 ~/.hermes/security_council/auditor.py`
   - Verify SEC-XXX tagging and SQLite persistence

3. **Schedule daily runs**
   ```cron
   0 9 * * * cd ~/.hermes/security_council && python3 auditor.py
   ```

### Phase 2: Continuous Monitoring

1. **Implement Sentinel**
   - Run `python3 ~/.hermes/security_council/sentinel.py &`
   - Create systemd user service

2. **Establish baselines**
   - Sentinel will auto-create on first run

### Phase 3: Remediation

1. **Implement Remediator**
   - Test: `python3 remediator.py --finding SEC-001 --dry-run`
   - Verify rollback generation

2. **Configure auto-execution**
   ```cron
   0 * * * * python3 ~/.hermes/security_council/remediator.py --auto-queue
   ```

### Phase 4: Optimization

1. **Implement Archivist**
   - Weekly metrics aggregation
   - Compliance reports

2. **Tune thresholds**
   - Review first month of findings
   - Adjust severity mappings

## Critical Lessons Learned

### 1. Tag Serialization
SQLite doesn't support Python lists. Serialize to JSON:

```python
tags_json = json.dumps(finding.tags) if finding.tags else '[]'
```

### 2. Deduplication
Check for existing open findings before creating new:

```python
def finding_exists(self, resource, category, title_pattern):
    cursor = conn.execute(
        "SELECT COUNT(*) FROM security_findings
         WHERE affected_resource = ? AND category = ?
         AND title LIKE ? AND status = 'open'",
        (resource, category, f"%{title_pattern}%")
    )
    return cursor.fetchone()[0] > 0
```

### 3. File Position Tracking
For log tailing without missing lines:

```python
with open(log_file, 'r') as f:
    f.seek(last_position)
    new_lines = f.readlines()
    new_position = f.tell()
state_file.write_text(str(new_position))
```

### 4. Severity Mapping Nuances
Initial assumption: Python packages are HIGH. Reality: `python3-libcamera` is HIGH due to pattern matching but is just a camera library.

**Solution:** Refine `SEVERITY_MAP` with explicit exclusions or reduce Python packages to MEDIUM unless in specific list.

### 5. Config Drift Resolution Requires Baseline Update
When manually resolving a config drift finding as "intentional", you **must** also update the security baseline hash file.

**Pattern:**

```bash
python3 -c "
import hashlib
from pathlib import Path
h = hashlib.sha256(Path('~/.hermes/config.yaml').expanduser().read_bytes()).hexdigest()
Path('~/.hermes/security_council/baselines/config.yaml.baseline').expanduser().write_text(h + '\n')
"
```

### 6. Stale Package Findings After External Updates
Unattended-upgrades or manual `apt upgrade` can resolve packages independently, leaving findings permanently open.

**Fix:** `SecurityDatabase.reconcile_stale_package_findings()` runs at the start of every Auditor cycle.

### 7. Remediator Lifecycle: `remediating` → `resolved` Transition Gap
The remediator can execute fixes successfully yet the DB row remains `remediating`. Run this weekly:

```python
conn.execute('SELECT COUNT(*) FROM security_findings WHERE status="remediating" AND executed_at IS NOT NULL')
```

## Resource Requirements (RPi5)

| Component | RAM | CPU | Storage/Year |
|-----------|-----|-----|--------------|
| SQLite DB | 10MB | - | <10MB |
| Auditor | 50MB | 20% for 2min | Negligible |
| Sentinel | 50MB | 3-5% continuous | 100MB logs |
| Remediator | 100MB | 20% during exec | Negligible |
| **Total** | **~100MB** | **<10% avg** | **<200MB** |

## Integration with Hermes

### From Main Agent

```python
delegate_task(
    goal="Execute security audit and remediate low-risk findings",
    context={"mode": "full_audit_with_auto_remediation"},
    skills=['security-council-architecture']
)
```

### Telegram Commands

| Command | Action |
|---------|--------|
| `/remediate SEC-001` | Execute specific finding |
| `/approve SEC-001` | Approve for remediation |
| `/reject SEC-001` | Mark as false positive |
| `/status` | Show all open findings |
| `/queue` | Show auto-approval queue |
| `/baseline-update` | Refresh config baselines |

### Cron Integration

```cron
# Daily audit
0 9 * * * python3 ~/.hermes/security_council/auditor.py

# Check auto-approval queue
0 * * * * python3 ~/.hermes/security_council/remediator.py --auto-queue

# Weekly metrics report
0 10 * * 0 python3 ~/.hermes/security_council/archivist.py --weekly-report
```

## Files Required

```
~/.hermes/security_council/
├── schema.sql              # Database schema
├── auditor.py              # Daily scanner
├── sentinel.py             # Continuous monitor
├── remediator.py           # Execution agent
├── archivist.py            # (optional) Reports
├── baselines/              # Config hash baselines
├── logs/                   # Agent logs
├── findings/               # Markdown reports
├── state/                  # Runtime state
└── rollback/               # Rollback scripts
```

## References

See the `references/` directory for:
- `cross-council-status-queries.md` — Unified cross-council query patterns
- `unexpected-ssh-connection-response.md` — Unknown SSH connection blocking patterns
- Agent-specific docs: auditor, sentinel, remediator, archivist
- Email sentinel design and deployment guides
- File integrity monitoring patterns
- Stale findings triage workflows

## Deployment Package

A portable deployment package is available:
`~/.hermes/packages/security-council/`

Includes all agent scripts, schema, baselines, skill, and install scripts.
Run `bash install.sh` to deploy on a new node.