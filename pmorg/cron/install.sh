#!/usr/bin/env bash
#
# PMOrg Cron Installer
# ====================
# Registers the PMOrg housekeeping cron with Hermes cron system.
#
# The housekeeping script runs every 20 min (:18, :38, :58) — offset
# by 1 min from the parking lot housekeeping (:17, :37, :57) so that
# project completions propagate to the parking lot on the very next tick.
#
# Usage:
#   bash cron/install.sh          # Interactive
#   bash cron/install.sh --yes    # Non-interactive
#
# Environment:
#   HERMES_HOME  — Override Hermes home directory (default: ~/.hermes)
#

set -euo pipefail

# ────────────────────────────────────────────────────────────────────────
# Configuration
# ────────────────────────────────────────────────────────────────────────

HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
PACKAGE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CRON_DIR="$HERMES_HOME/cron"
CRON_FILE="$CRON_DIR/pmorg-housekeeping.toml"
SCRIPTS_DIR="$HERMES_HOME/bin"

# ────────────────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────────────────

info()  { printf "  \033[1;36m•\033[0m %s\n" "$1"; }
ok()    { printf "  \033[1;32m✓\033[0m %s\n" "$1"; }
warn()  { printf "  \033[1;33m⚠\033[0m %s\n" "$1"; }
fail()  { printf "  \033[1;31m✗\033[0m %s\n" "$1"; exit 1; }

confirm() {
    if [ "${1:-}" = "--yes" ]; then
        return 0
    fi
    printf "\033[1;33m?\033[0m %s [Y/n] " "$1"
    read -r ans
    case "${ans:-Y}" in
        [Yy]*|"") return 0 ;;
        *) return 1 ;;
    esac
}

# ────────────────────────────────────────────────────────────────────────
# Pre-flight
# ────────────────────────────────────────────────────────────────────────

SCRIPT_PATH="$SCRIPTS_DIR/pmorg-project-housekeeping.py"
if [ ! -f "$SCRIPT_PATH" ]; then
    fail "Housekeeping script not found at $SCRIPT_PATH. Run install.sh first."
fi

# ────────────────────────────────────────────────────────────────────────
# Install cron
# ────────────────────────────────────────────────────────────────────────

echo ""
echo "  ╔══════════════════════════════════════════════╗"
echo "  ║   PMOrg Housekeeping Cron Installation       ║"
echo "  ╚══════════════════════════════════════════════╝"
echo ""

confirm "${1:-}" "Register PMOrg housekeeping cron to $HERMES_HOME?" || {
    info "Cron installation cancelled."
    exit 0
}

mkdir -p "$CRON_DIR"

cat > "$CRON_FILE" << 'CRONEOF'
# PMOrg Housekeeping Cron
# Runs every 20 min, offset from parking lot by 1 min
# Auto-completes projects when all epics + tasks are done
#
# Hermes cron format: minute hour day month weekday

# Pattern: :18, :38, :58 — always on
schedule = "18,38,58 * * * *"

[task]
command = "python3 {{HERMES_HOME}}/bin/pmorg-project-housekeeping.py"
CRONEOF

# Replace placeholder with actual path
sed -i "s|{{HERMES_HOME}}|$HERMES_HOME|g" "$CRON_FILE"

ok "Cron file created at $CRON_FILE"

echo ""
echo "  ╔══════════════════════════════════════════════╗"
echo "  ║   Cron Installation Complete                  ║"
echo "  ╚══════════════════════════════════════════════╝"
echo ""
echo "  Cron file: $CRON_FILE"
echo "  Schedule:  :18, :38, :58 (every 20 min)"
echo "  Script:    $SCRIPT_PATH"
echo ""
echo "  ── If using Hermes cron ──"
echo "  The cron file should auto-register with Hermes cron system."
echo "  If not, restart the Hermes session or run:"
echo "    hermes cron reload"
echo ""
echo "  ── Non-Hermes cron (system crontab) ──"
echo "  Add this line to your crontab (crontab -e):"
echo "    18,38,58 * * * * python3 $SCRIPT_PATH"
echo ""