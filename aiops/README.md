# AIOps Portable Package

Portable AIOps ITIL Incident & Problem Management system — deploy on any Hermes node.

## What's Included

```
~/.hermes/packages/aiops/
├── README.md                           # This file
├── install.sh                          # Main installer — copies files, creates DB, installs cron
│
├── skills/aiops-complete-deployment/   # Hermes skill — SKILL.md + references + scripts
│   ├── SKILL.md
│   ├── references/
│   │   ├── schema-drift-troubleshooting.md
│   │   ├── email-notifications-and-auto-closure.md
│   │   ├── telegram-button-troubleshooting.md
│   │   ├── dashboard-service-health.md
│   │   └── event-driven-playbook-schema.md
│   └── scripts/
│       └── verify_aiops_schema.py
│
├── database/
│   └── schema.sql                      # SQLite schema — 10 tables, views, triggers
│
├── handlers/
│   ├── __init__.py
│   ├── type_m_logger.py                # Monitoring-based incidents (Type-M)
│   ├── type_i_logger.py                # Implementation incidents (Type-I)
│   ├── escalation_engine.py             # Escalation + auto-approval workflow
│   └── problem_manager.py              # Pattern detection + problem lifecycle
│
├── cron/
│   ├── install.sh                      # Install cron jobs
│   ├── scheduler.py                    # Centralized task scheduler
│   └── notify_runner.py                # Security Council bridge notifications
│
└── dashboard/
    ├── generator.py                    # Static HTML dashboard generator
    ├── consolidated_work_index.py      # Cross-project work index
    ├── dashboard_server.py             # HTTP server with live API
    ├── watchdog.py                     # Health monitoring
    ├── main.py                         # Dashboard entry point
    ├── *_bridge.py                     # Data bridges (cost, model, OMI, pipeline, roadmap, the-map)
    ├── index.html                      # Main dashboard page
    └── *.html                          # Dashboard sub-pages (avatar, fanin, omi_notes, etc.)
```

## Prerequisites

- **Hermes Agent** running on a Linux host (Raspberry Pi, VPS, or any Linux box)
- **Python 3.9+** with `sqlite3` (built-in)
- **sqlite3** CLI tool (for schema deployment)
- **cron** daemon (for automated tasks)

## Installation

### 1. Install the hermetic skill

```bash
# Link the skill so Hermes can load it
mkdir -p ~/.hermes/skills/devops
cp -r ~/.hermes/packages/aiops/skills/aiops-complete-deployment ~/.hermes/skills/devops/
```

### 2. Run the main installer

```bash
cd ~/.hermes/packages/aiops
bash install.sh
```

This will:
- Create `~/.hermes/aiops/` with all handlers, dashboard, cron, and database directories
- Copy the schema, Python handlers, and dashboard scripts
- Deploy the SQLite schema at `~/.hermes/aiops/database/aiops.db`
- Install cron jobs for automation

### 3. Verify the installation

```bash
# Check database schema
sqlite3 ~/.hermes/aiops/database/aiops.db ".tables"

# Test a handler
cd ~/.hermes/aiops/handlers
python3 -c "from type_m_logger import TypeMIncidentLogger; print('OK')"

# Check cron jobs
crontab -l | grep Hermes-AIOps
```

## Architecture

```
┌──────────────────────────────────────────────────┐
│                  AIOps System                     │
├──────────────┬──────────────┬────────────────────┤
│  Type-M      │  Type-I      │  Escalation        │
│  Logger      │  Logger      │  Engine            │
│  (monitoring)│  (impl.)     │                    │
├──────────────┼──────────────┼────────────────────┤
│  Problem     │  Dashboard   │  Cron Automation   │
│  Manager     │  Generator   │  (7 jobs)          │
└──────┬───────┴──────┬───────┴─────────┬──────────┘
       │              │                 │
       ▼              ▼                 ▼
   aiops.db      index.html         scheduler.py
   (SQLite)      (static HTML)      (cron runner)
```

## Key Concepts

| Concept | Description |
|---------|-------------|
| **Type-M Incidents** | Monitoring-based — errors, resource alerts, anomaly detection |
| **Type-I Incidents** | Implementation-based — agent changes causing issues, with mandatory interview |
| **Escalation Engine** | Routes incidents to leads, manages auto-approval timeouts |
| **Problem Manager** | Pattern detection (>2/7d or >3/14d), deduplication, KEDB population |
| **Auto-Approval** | Problems auto-approve after 36 hours if no user action |
| **KEDB** | Known Error Database — quick resolution lookup from resolved problems |

## Configuration

Thresholds stored in `aiops_config` table (adjustable):

```sql
-- Update thresholds
INSERT OR REPLACE INTO aiops_config (key, value, updated_by)
VALUES ('problem_detection_threshold_7day', '3', 'admin');
```

| Key | Default | Description |
|-----|---------|-------------|
| `problem_detection_threshold_7day` | 2 | Incidents in 7 days to trigger problem |
| `problem_detection_threshold_14day` | 3 | Incidents in 14 days to trigger problem |
| `incident_auto_escalation_timeout_minutes` | 5 | Escalation timeout for medium/low |
| `security_incident_escalation_timeout_minutes` | 2 | Escalation timeout for critical/high |
| `problem_auto_approve_hours` | 36 | Auto-approve delay for proposed problems |
| `log_retention_days` | 30 | Log cleanup retention |

## Post-Install Steps

1. **Configure notifier** — See `skills/aiops-complete-deployment/references/email-notifications-and-auto-closure.md` for setting up email alerts
2. **Configure Security Council bridge** — Bridge findings from Security Council to AIOps
3. **Set up council-to-AIOps data bridges** — Ensure ops anomalies and security findings feed into AIOps
4. **Verify incident creation** — Manually create a test incident to confirm the pipeline works

## Dashboard

The dashboard runs as a Python HTTP server:

```bash
cd ~/.hermes/aiops/dashboard
python3 dashboard_server.py --port 8080
```

Or regenerate static HTML:

```bash
cd ~/.hermes/aiops/dashboard
python3 generator.py
```

## Removing

```bash
# Remove cron jobs
crontab -l | grep -v "Hermes-AIOps" | crontab -

# Remove AIOps directory
rm -rf ~/.hermes/aiops

# Remove package (optional)
rm -rf ~/.hermes/packages/aiops
```

## Troubleshooting

See the skill references for detailed troubleshooting:

- `skills/aiops-complete-deployment/references/schema-drift-troubleshooting.md`
- `skills/aiops-complete-deployment/references/telegram-button-troubleshooting.md`
- `skills/aiops-complete-deployment/scripts/verify_aiops_schema.py`

## License

Part of the Hermes AIOps System — internal deployment package.