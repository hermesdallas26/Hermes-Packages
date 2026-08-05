# Ops Council — Operations & Monitoring Council

Portable package for deploying the autonomous operations and monitoring system on any Hermes node.

## What It Is

Multi-agent system for continuous system operations:
- **Custodian** — health monitoring, metrics collection every 5 min
- **Steward** — package update management with safety checks
- **Verifier** — git-based config backups with validation
- **Archivist** — static HTML dashboard + daily reports
- **Workflow Monitor** — cron workflow health checker
- **Log Monitor** — error rate baselines + critical pattern detection
- **Unified Collector** — multi-node metrics via SSH

## Prerequisites

- Hermes Agent installed
- Python 3.11+
- `sqlite3` available

## Install

```bash
bash install.sh
```

## Contents

| Directory | Purpose |
|-----------|---------|
| `skills/` | ops-monitoring-council skill (SKILL.md + 20+ references) |
| `agents/` | custodian.py, steward.py, verifier.py, ops_archivist.py, unified_collector.py, workflow_monitor.py, log_monitor.py |
| `dashboard/` | Static HTML ops dashboard |
| `schema.sql` | Database schema for ops.db |
| `cron/` | Cron job installer |

## Post-Install

```bash
bash cron/install.sh    # Set up all ops cron jobs
```
