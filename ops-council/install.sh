#!/usr/bin/env bash
#===============================================================================
# Operations & Monitoring Council — One-shot Installer
#===============================================================================
# This script installs the Ops Council package on a new Hermes node.
# It creates the ~/.hermes/ops_council/ directory structure, copies agent
# scripts, initializes the database, and sets up cron jobs.
#
# Usage:
#   chmod +x install.sh
#   ./install.sh                 # Interactive install
#   ./install.sh --non-interactive  # Silent install (uses defaults)
#   ./install.sh --help          # Show help
#
# Environment variables (override defaults):
#   HERMES_HOME           — default: ~/.hermes
#   OPS_COUNCIL_DIR       — default: $HERMES_HOME/ops_council
#   HERMES_NODE           — default: $(hostname)
#   HERMES_USER           — default: $(whoami)
#   HERMES_SI_IP          — default: <not set>
#   HERMES_GW_IP          — default: 192.168.1.1
#===============================================================================

set -euo pipefail

# ── Configuration (overridable via env) ──────────────────────────────────────
HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
OPS_COUNCIL_DIR="${OPS_COUNCIL_DIR:-$HERMES_HOME/ops_council}"
HERMES_NODE="${HERMES_NODE:-$(hostname)}"
HERMES_USER="${HERMES_USER:-$(whoami)}"
HERMES_GW_IP="${HERMES_GW_IP:-192.168.1.1}"

PACKAGE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INTERACTIVE=true

# ── Help ─────────────────────────────────────────────────────────────────────
show_help() {
    grep '^#' "$0" | head -20 | sed 's/^#//'
    echo ""
    echo "Environment variables:"
    echo "  HERMES_HOME        Current: $HERMES_HOME"
    echo "  OPS_COUNCIL_DIR    Current: $OPS_COUNCIL_DIR"
    echo "  HERMES_NODE        Current: $HERMES_NODE"
    echo "  HERMES_USER        Current: $HERMES_USER"
    echo "  HERMES_GW_IP       Current: $HERMES_GW_IP"
    exit 0
}

[[ "${1:-}" == "--help" ]] && show_help
[[ "${1:-}" == "--non-interactive" ]] && INTERACTIVE=false

# ── Pre-flight checks ────────────────────────────────────────────────────────
echo "=== Ops Council Installer ==="
echo ""

# Check Python3
if ! command -v python3 &>/dev/null; then
    echo "ERROR: python3 is required. Install it first."
    exit 1
fi

# Check SQLite3
if ! command -v sqlite3 &>/dev/null; then
    echo "ERROR: sqlite3 is required. Install it first."
    exit 1
fi

# Check psutil (used by most agents)
if ! python3 -c "import psutil" 2>/dev/null; then
    echo "WARNING: Python 'psutil' not found. Install with: pip3 install psutil"
    if $INTERACTIVE; then
        read -rp "Continue without psutil? [y/N] " ans
        [[ "$ans" =~ ^[yY] ]] || exit 1
    fi
fi

# ── Confirm installation ─────────────────────────────────────────────────────
echo "Will install Ops Council to: $OPS_COUNCIL_DIR"
echo "  Node name:    $HERMES_NODE"
echo "  User:         $HERMES_USER"
echo "  Gateway IP:   $HERMES_GW_IP"
echo ""

if $INTERACTIVE; then
    read -rp "Continue? [Y/n] " ans
    [[ "$ans" =~ ^[nN] ]] && echo "Aborted." && exit 0
fi

# ── Create directory structure ───────────────────────────────────────────────
echo "=== Creating directories ==="
mkdir -p "$OPS_COUNCIL_DIR"/{agents,dashboard,logs,backups,state}

# ── Copy agent scripts (sanitize placeholders) ──────────────────────────────
echo "=== Copying agent scripts ==="
if [ -d "$PACKAGE_DIR/agents" ]; then
    for src in "$PACKAGE_DIR/agents"/*.py; do
        fname="$(basename "$src")"
        dest="$OPS_COUNCIL_DIR/agents/$fname"
        echo "  Installing: $fname"
        # Replace placeholders with actual values
        sed -e "s/HERMES_NODE/$HERMES_NODE/g" \
            -e "s/HERMES_USER/$HERMES_USER/g" \
            -e "s/HERMES_SI_IP/${HERMES_SI_IP:-localhost}/g" \
            -e "s/HERMES_GW_IP/$HERMES_GW_IP/g" \
            -e "s/HERMES_SI_NODE/hermes-si/g" \
            -e "s/HERMES_CONTROLLER_NODE/agent-lab-controller/g" \
            -e "s/HOME_LOCATION/home/g" \
            -e "s/TRAVEL_LOCATION/travel/g" \
            "$src" > "$dest"
        chmod +x "$dest"
    done
fi

# ── Copy dashboard ───────────────────────────────────────────────────────────
echo "=== Copying dashboard ==="
if [ -d "$PACKAGE_DIR/dashboard" ]; then
    cp "$PACKAGE_DIR/dashboard/"* "$OPS_COUNCIL_DIR/dashboard/" 2>/dev/null || true
    # Sanitize dashboard too
    for f in "$OPS_COUNCIL_DIR/dashboard/"*; do
        if [ -f "$f" ]; then
            sed -i -e "s/HERMES_NODE/$HERMES_NODE/g" \
                   -e "s/HERMES_USER/$HERMES_USER/g" \
                   -e "s/HOME_LOCATION/home/g" \
                   -e "s/TRAVEL_LOCATION/travel/g" \
                   "$f" 2>/dev/null || true
        fi
    done
    echo "  Dashboard files installed."
fi

# ── Initialize database ──────────────────────────────────────────────────────
echo "=== Initializing database ==="
if [ -f "$PACKAGE_DIR/schema.sql" ]; then
    if [ ! -f "$OPS_COUNCIL_DIR/ops.db" ]; then
        sqlite3 "$OPS_COUNCIL_DIR/ops.db" < "$PACKAGE_DIR/schema.sql"
        echo "  Database created: $OPS_COUNCIL_DIR/ops.db"
    else
        # Apply schema (safe: CREATE IF NOT EXISTS)
        sqlite3 "$OPS_COUNCIL_DIR/ops.db" < "$PACKAGE_DIR/schema.sql"
        echo "  Database exists — schema applied (safe upsert)."
    fi

    # Add node column to anomaly_events if missing
    sqlite3 "$OPS_COUNCIL_DIR/ops.db" \
        "ALTER TABLE anomaly_events ADD COLUMN node TEXT DEFAULT 'local'" \
        2>/dev/null || true

    # Add composite indexes for performance
    sqlite3 "$OPS_COUNCIL_DIR/ops.db" "
        CREATE INDEX IF NOT EXISTS idx_system_metrics_name_ts
            ON system_metrics(metric_name, timestamp);
        CREATE INDEX IF NOT EXISTS idx_system_metrics_name_node_ts_desc
            ON system_metrics(metric_name, node, timestamp DESC);
        CREATE INDEX IF NOT EXISTS idx_anomaly_metric_active_started
            ON anomaly_events(metric_name, is_active, event_started_at DESC);
    "
    echo "  Database indexes created."
else
    echo "  WARNING: schema.sql not found in package. Skipping DB init."
fi

# ── Install cron jobs ────────────────────────────────────────────────────────
echo "=== Installing cron jobs ==="
if [ -f "$PACKAGE_DIR/cron/install.sh" ]; then
    bash "$PACKAGE_DIR/cron/install.sh" \
        --ops-dir "$OPS_COUNCIL_DIR" \
        --node "$HERMES_NODE"
    echo "  Cron jobs installed."
else
    echo "  WARNING: cron/install.sh not found. Skipping cron setup."
fi

# ── Install skill to Hermes skills directory ─────────────────────────────────
echo "=== Installing skill ==="
if [ -d "$PACKAGE_DIR/skills/ops-monitoring-council" ]; then
    SKILL_DEST="$HERMES_HOME/skills/devops/ops-monitoring-council"
    mkdir -p "$SKILL_DEST"

    # Copy SKILL.md
    cp "$PACKAGE_DIR/skills/ops-monitoring-council/SKILL.md" "$SKILL_DEST/SKILL.md"

    # Copy references
    if [ -d "$PACKAGE_DIR/skills/ops-monitoring-council/references" ]; then
        mkdir -p "$SKILL_DEST/references"
        cp "$PACKAGE_DIR/skills/ops-monitoring-council/references/"* "$SKILL_DEST/references/" 2>/dev/null || true
    fi

    # Copy scripts
    if [ -d "$PACKAGE_DIR/skills/ops-monitoring-council/scripts" ]; then
        mkdir -p "$SKILL_DEST/scripts"
        cp "$PACKAGE_DIR/skills/ops-monitoring-council/scripts/"* "$SKILL_DEST/scripts/" 2>/dev/null || true
    fi

    echo "  Skill installed to: $SKILL_DEST"
fi

# ── Install logging_config.py (if present in package) ────────────────────────
if [ -f "$PACKAGE_DIR/agents/logging_config.py" ]; then
    cp "$PACKAGE_DIR/agents/logging_config.py" "$OPS_COUNCIL_DIR/agents/logging_config.py"
    echo "  logging_config.py installed."
fi

# ── Final checks ─────────────────────────────────────────────────────────────
echo ""
echo "=== Installation complete! ==="
echo ""
echo "What's installed:"
echo "  Ops council dir:  $OPS_COUNCIL_DIR"
echo "  Agents:           $OPS_COUNCIL_DIR/agents/"
echo "  Dashboard:        $OPS_COUNCIL_DIR/dashboard/"
echo "  Database:         $OPS_COUNCIL_DIR/ops.db"
echo "  Logs:             $OPS_COUNCIL_DIR/logs/"
echo "  Backups:          $OPS_COUNCIL_DIR/backups/"
echo "  State:            $OPS_COUNCIL_DIR/state/"
echo ""
echo "Next steps:"
echo "  1. Configure nodes in: $OPS_COUNCIL_DIR/agents/unified_collector.py"
echo "     (Add your remote node SSH hosts, keys, and IPs)"
echo "  2. Verify metrics collection:"
echo "     cd $OPS_COUNCIL_DIR && python3 agents/custodian_original.py --once"
echo "  3. Generate initial dashboard:"
echo "     cd $OPS_COUNCIL_DIR && python3 agents/ops_archivist.py"
echo "  4. View dashboard:"
echo "     open $OPS_COUNCIL_DIR/dashboard/index.html"
echo ""
echo "See the skill documentation for full usage:"
echo "  cd $HERMES_HOME/skills/devops/ops-monitoring-council"
echo "  or: hermes skill view ops-monitoring-council"