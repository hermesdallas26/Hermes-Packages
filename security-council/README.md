# Security Council — Portable Deployment Package

A multi-agent security monitoring system for constrained environments (Raspberry Pi, home servers, small VPS). Combines scheduled audits, continuous monitoring, and automated remediation with human oversight (Monarch governance model).

## What's Included

| Component | Description |
|-----------|-------------|
| **Auditor** (agents/auditor.py) | Daily scheduled scanner — package vulns, config drift, permission violations |
| **Sentinel** (agents/sentinel.py) | Continuous monitor — auth log analysis, file integrity, anomaly detection |
| **Remediator** (agents/remediator.py) | On-demand execution agent with rollback capability and lock safety |
| **Archivist** (agents/archivist.py) | Metrics, reporting, compliance documentation (daily/weekly/monthly) |
| **Schema** (schema.sql) | SQLite database schema with findings, remediation log, baselines, locks |
| **Skill** (skills/) | SKILL.md + 12 reference documents for Hermes agent context |
| **Baselines** (baselines/) | Example baseline templates for config drift detection |
| **Crontab** (cron/) | Scheduled job templates + installer |

## Governance Model: The Monarch

The user maintains veto/approval authority. Agents recommend but do not execute without authorization (except time-boxed low-risk items).

| Severity | Auto-approve | Time-box | Requires Approval |
|----------|-------------|----------|-------------------|
| Critical | No | N/A | Always |
| High | No | N/A | Always |
| Medium | No | 4h window | Yes |
| Low | Yes | 8h | After timeout |
| Info | Yes | 24h | After timeout |

## Prerequisites

- **OS:** Debian 12+ or Ubuntu 22.04+
- **Python:** 3.11+
- **SQLite3:** Available on PATH
- **Hermes Agent** (recommended) for skill integration, or manual cron setup
- **UFW or nftables** (optional, for firewall remediation)
- **Docker** (optional, for Email Sentinel sub-component)

## Resources (RPi5-class hardware)

| Component | RAM | CPU | Storage/Year |
|-----------|-----|-----|--------------|
| SQLite DB | 10MB | — | <10MB |
| Auditor | 50MB | 20% for 2min | Negligible |
| Sentinel | 50MB | 3-5% continuous | 100MB logs |
| Remediator | 100MB | 20% during exec | Negligible |
| **Total** | **~100MB** | **<10% avg** | **<200MB** |

## Quick Install

```bash
# 1. Run the install script (creates directory structure, DB, cron)
cd ~/.hermes/packages/security-council
bash install.sh

# 2. Verify the database was created
sqlite3 ~/.hermes/security_council/security.db ".tables"

# 3. Run a manual audit
cd ~/.hermes/security_council && python3 auditor.py

# 4. Verify cron is active
crontab -l | grep security
```

## Customizing for Your Environment

All agent scripts use `Path.home() / ".hermes/security_council/"` — fully portable.

Things you may want to customize:

1. **SEVERITY_MAP** (auditor.py): Which package names map to critical/high/medium
2. **MONITORED_FILES** (auditor.py, sentinel.py): Files to watch for config drift
3. **PERMISSION_RULES** (auditor.py): Paths and expected permissions
4. **THRESHOLDS** (sentinel.py): Alert sensitivity (failed SSH per 5min, etc.)
5. **Package scanner severity** (auditor.py's `SEVERITY_MAP`)
6. **Cron schedule** (crontab.txt/crontab)

## Integration with Hermes Agent

Load the skill to give Hermes agent full context:

```bash
# Install the skill from the package
cp -r skills/security-council-architecture ~/.hermes/skills/devops/
```

Then in Hermes:

```python
delegate_task(
    goal="Execute security audit and remediate low-risk findings",
    context={"mode": "full_audit_with_auto_remediation"},
    skills=['security-council-architecture']
)
```

## Directory Structure (after install)

```
~/.hermes/security_council/
├── security.db              # SQLite database (created by installer)
├── schema.sql               # Database schema
├── auditor.py               # Daily scanner
├── sentinel.py              # Continuous monitor
├── remediator.py            # Execution agent
├── archivist.py             # Metrics & reporting
├── agents/                  # Agent scripts (symlinked or copied)
├── baselines/               # Config hash baselines
├── logs/                    # Agent logs
├── findings/                # Markdown reports
├── state/                   # Runtime state (file positions, baselines)
└── rollback/                # Rollback scripts
```