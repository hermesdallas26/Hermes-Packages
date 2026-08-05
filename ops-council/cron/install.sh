#!/usr/bin/env bash
#===============================================================================
# Ops Council — Cron Job Installer
#===============================================================================
# Installs all Operations & Monitoring Council cron jobs.
# Handles crontab safely: backs up existing, adds entries, avoids duplicates.
#
# Usage:
#   ./cron/install.sh                          # Install with defaults
#   ./cron/install.sh --ops-dir ~/custom/path  # Custom ops_council path
#   ./cron/install.sh --node my-node           # Custom node name
#   ./cron/install.sh --help                   # Show help
#===============================================================================

set -euo pipefail

# ── Parse arguments ──────────────────────────────────────────────────────────
OPS_COUNCIL_DIR="${OPS_COUNCIL_DIR:-$HOME/.hermes/ops_council}"
NODE_NAME="${NODE_NAME:-$(hostname)}"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --ops-dir) OPS_COUNCIL_DIR="$2"; shift 2 ;;
        --node)    NODE_NAME="$2"; shift 2 ;;
        --help)    grep '^#' "$0" | head -10 | sed 's/^#//'; exit 0 ;;
        *)         echo "Unknown option: $1"; exit 1 ;;
    esac
done

if [ ! -d "$OPS_COUNCIL_DIR/agents" ]; then
    echo "ERROR: Agents directory not found at $OPS_COUNCIL_DIR/agents"
    echo "Run the main install.sh first."
    exit 1
fi

# ── Cron command prefix ──────────────────────────────────────────────────────
# All jobs cd into ops_council dir and run the agent script
CD_CMD="cd $OPS_COUNCIL_DIR"
LOG_DIR="$OPS_COUNCIL_DIR/logs"
mkdir -p "$LOG_DIR"

# ── Cron entries ─────────────────────────────────────────────────────────────
# Each entry: LABEL, SCHEDULE, COMMAND
CRON_JOBS=()

# --- Custodian / Unified Collector: metrics every 5 minutes ---
# Staggered to avoid thundering herd (each at different :minute)
CRON_JOBS+=("unified-collector" "*/5 * * * *" "$CD_CMD && python3 agents/unified_collector.py --once >> $LOG_DIR/unified_collector.log 2>&1")

# --- Steward: daily maintenance scan at 08:30 ---
CRON_JOBS+=("steward-maintenance" "30 8 * * *" "$CD_CMD && python3 agents/steward.py --maintenance >> $LOG_DIR/steward.log 2>&1")

# --- Steward: auto-queue check hourly ---
CRON_JOBS+=("steward-auto-queue" "15 * * * *" "$CD_CMD && python3 agents/steward.py --auto-queue >> $LOG_DIR/steward_auto.log 2>&1")

# --- Verifier: full backup at 02:00 daily ---
CRON_JOBS+=("verifier-backup" "0 2 * * *" "$CD_CMD && python3 agents/verifier.py --full >> $LOG_DIR/verifier.log 2>&1")

# --- Archivist: dashboard refresh every 5 minutes ---
CRON_JOBS+=("archivist-dashboard" "*/5 * * * *" "$CD_CMD && python3 agents/ops_archivist.py >> $LOG_DIR/archivist.log 2>&1")

# --- Log Monitor: hourly check ---
CRON_JOBS+=("log-monitor-check" "0 * * * *" "$CD_CMD && python3 agents/log_monitor.py --check >> $LOG_DIR/log_monitor.log 2>&1")

# --- Log Monitor: weekly baseline calculation (Sunday 3:30am) ---
CRON_JOBS+=("log-monitor-baseline" "30 3 * * 0" "$CD_CMD && python3 agents/log_monitor.py --baseline >> $LOG_DIR/log_monitor.log 2>&1")

# --- Log Monitor: critical pattern check every 10 minutes ---
CRON_JOBS+=("log-monitor-critical" "*/10 * * * *" "$CD_CMD && python3 agents/log_monitor.py --check >> $LOG_DIR/log_monitor_critical.log 2>&1")

# --- Workflow Monitor: check after briefing/output windows ---
CRON_JOBS+=("workflow-monitor" "5 7,21 * * *" "$CD_CMD && python3 agents/workflow_monitor.py >> $LOG_DIR/workflow_monitor.log 2>&1")

# --- Baseline recalibration: weekly Sunday 5am ---
CRON_JOBS+=("baseline-recalibration" "0 5 * * 0" "$CD_CMD && python3 scripts/recalibrate_baselines.py >> $LOG_DIR/recalibration.log 2>&1")

# --- Database retention: weekly cleanup Sunday 2:30am ---
CRON_JOBS+=("db-retention" "30 2 * * 0" "cd $OPS_COUNCIL_DIR && sqlite3 ops.db \"DELETE FROM system_metrics WHERE timestamp < datetime('now', '-30 days'); VACUUM; ANALYZE;\" >> $LOG_DIR/db_retention.log 2>&1")

# --- Gateway E2E probe: every 5 minutes ---
CRON_JOBS+=("gateway-e2e-probe" "*/5 * * * *" "$CD_CMD && python3 agents/gateway_e2e_probe.py --once >> $LOG_DIR/gateway_probe.log 2>&1")

# --- Gateway liveness probe: every 5 minutes ---
CRON_JOBS+=("gateway-liveness" "*/5 * * * *" "$CD_CMD && python3 agents/gateway_liveness_probe.py --once >> $LOG_DIR/gateway_liveness.log 2>&1")

# --- Close Wait Monitor: every 5 minutes ---
CRON_JOBS+=("close-wait-monitor" "*/5 * * * *" "$CD_CMD && python3 agents/close_wait_monitor.py --once >> $LOG_DIR/close_wait.log 2>&1")

# ── Backup existing crontab ──────────────────────────────────────────────────
crontab -l 2>/dev/null > /tmp/crontab_backup_ops_council.txt || true
echo "=== Current crontab backed up to /tmp/crontab_backup_ops_council.txt ==="

# ── Remove old ops council entries ───────────────────────────────────────────
# Remove any lines referencing ops_council to avoid duplicates
if [ -s /tmp/crontab_backup_ops_council.txt ]; then
    grep -v "ops_council" /tmp/crontab_backup_ops_council.txt > /tmp/crontab_clean.txt
else
    touch /tmp/crontab_clean.txt
fi

# ── Add new entries with labels ──────────────────────────────────────────────
echo "=== Installing cron jobs ==="
{
    cat /tmp/crontab_clean.txt
    echo ""
    echo "# ── Ops Council Jobs ──"
    echo "# Installed by ops-council package cron/install.sh"
    echo "# Each line labeled for easy identification"
    echo ""
    for ((i = 0; i < ${#CRON_JOBS[@]}; i+=3)); do
        label="${CRON_JOBS[i]}"
        schedule="${CRON_JOBS[i+1]}"
        command="${CRON_JOBS[i+2]}"
        echo "# --- $label ---"
        echo "$schedule $command"
    done
    echo "# ── End Ops Council ──"
} | crontab -

echo "   Installed ${#CRON_JOBS[@]} cron jobs."

# ── Verify installation ─────────────────────────────────────────────────────
echo ""
echo "=== Installed cron jobs (ops council section) ==="
crontab -l | grep -A 1 "^# ---" | head -40 || echo "  (none found)"

echo ""
echo "=== Cron installation complete ==="
echo "To verify all jobs are running, check logs in: $LOG_DIR"
echo ""
echo "To remove all ops council cron jobs, run:"
echo "  crontab -l | grep -v 'ops_council' | crontab -"
echo "Or restore from backup:"
echo "  crontab /tmp/crontab_backup_ops_council.txt"