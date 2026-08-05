#!/usr/bin/env bash
#
# PMOrg Package Installer
# ========================
# Installs PMOrg skills, creates the local database, and copies
# housekeeping scripts. Does NOT deploy or configure the PMOrg
# Controller API — that runs separately on agent-lab-controller.
#
# Usage:
#   bash install.sh              # Interactive mode
#   bash install.sh --yes        # Non-interactive (auto-confirm)
#
# Environment:
#   HERMES_HOME  — Override Hermes home directory (default: ~/.hermes)
#

set -euo pipefail

# ────────────────────────────────────────────────────────────────────────
# Configuration
# ────────────────────────────────────────────────────────────────────────

HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
PACKAGE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DB_DIR="$HERMES_HOME/research_council"
DB_PATH="$DB_DIR/research.db"
SCRIPTS_DIR="$HERMES_HOME/bin"
SKILLS_DIR="$HERMES_HOME/skills"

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
# Pre-flight checks
# ────────────────────────────────────────────────────────────────────────

if ! command -v sqlite3 &>/dev/null; then
    fail "sqlite3 is required but not installed. Install it with: sudo apt install sqlite3"
fi

if [ ! -d "$PACKAGE_DIR/skills/pmorg-architecture" ]; then
    fail "Package skills missing. Run this script from within the pmorg package directory."
fi

# ────────────────────────────────────────────────────────────────────────
# Installation
# ────────────────────────────────────────────────────────────────────────

echo ""
echo "  ╔══════════════════════════════════════════════╗"
echo "  ║        PMOrg Package Installation            ║"
echo "  ╚══════════════════════════════════════════════╝"
echo ""

confirm "${1:-}" "Install PMOrg to $HERMES_HOME?" || {
    info "Installation cancelled."
    exit 0
}

# Step 1: Install skills
info "Installing pmorg-architecture skill..."
if [ -d "$SKILLS_DIR/devops" ]; then
    cp -r "$PACKAGE_DIR/skills/pmorg-architecture" "$SKILLS_DIR/devops/pmorg-architecture"
    ok "Copied pmorg-architecture to skills/devops/pmorg-architecture"
else
    mkdir -p "$SKILLS_DIR"
    cp -r "$PACKAGE_DIR/skills/pmorg-architecture" "$SKILLS_DIR/pmorg-architecture"
    ok "Copied pmorg-architecture to skills/pmorg-architecture"
fi

info "Installing pmorg-execution-discipline skill..."
if [ -d "$SKILLS_DIR/devops" ]; then
    cp -r "$PACKAGE_DIR/skills/pmorg-execution-discipline" "$SKILLS_DIR/devops/pmorg-execution-discipline"
    ok "Copied pmorg-execution-discipline to skills/devops/pmorg-execution-discipline"
else
    mkdir -p "$SKILLS_DIR"
    cp -r "$PACKAGE_DIR/skills/pmorg-execution-discipline" "$SKILLS_DIR/pmorg-execution-discipline"
    ok "Copied pmorg-execution-discipline to skills/pmorg-execution-discipline"
fi

# Step 2: Create research_council directory
info "Setting up database directory..."
mkdir -p "$DB_DIR"
ok "Ensured $DB_DIR exists"

# Step 3: Run schema
info "Applying schema..."
if [ -f "$DB_PATH" ]; then
    warn "Database already exists at $DB_PATH — applying schema (safe: all CREATE IF NOT EXISTS)"
fi
sqlite3 "$DB_PATH" < "$PACKAGE_DIR/schema.sql"
ok "Schema applied to $DB_PATH"

# Step 4: Copy housekeeping script
info "Installing housekeeping script..."
mkdir -p "$SCRIPTS_DIR"
cp "$PACKAGE_DIR/scripts/pmorg-project-housekeeping.py" "$SCRIPTS_DIR/pmorg-project-housekeeping.py"
chmod +x "$SCRIPTS_DIR/pmorg-project-housekeeping.py"
ok "Installed pmorg-project-housekeeping.py → $SCRIPTS_DIR/pmorg-project-housekeeping.py"

# Step 5: Cron registration hint
if [ -d "$HERMES_HOME/cron" ]; then
    info "Hermes cron directory detected."
    info "  To register the housekeeping cron, run: bash $(dirname "$0")/cron/install.sh"
else
    warn "No $HERMES_HOME/cron directory found."
    warn "  If using Hermes cron, run: bash $(dirname "$0")/cron/install.sh"
    warn "  Otherwise, add a system crontab entry for the housekeeping script manually."
fi

echo ""
echo "  ╔══════════════════════════════════════════════╗"
echo "  ║      PMOrg Installation Complete             ║"
echo "  ╚══════════════════════════════════════════════╝"
echo ""
echo "  Database:    $DB_PATH"
echo "  Script:      $SCRIPTS_DIR/pmorg-project-housekeeping.py"
echo "  Skills:      $SKILLS_DIR/devops/pmorg-architecture/"
echo "               $SKILLS_DIR/devops/pmorg-execution-discipline/"
echo ""
echo "  ── Controller API Dependency ──"
echo "  The PMOrg Controller API runs on agent-lab-controller (DO droplet)"
echo "  at https://<controller-host>:8443/api/v1/pmorgan/ and is NOT"
echo "  included in this package."
echo ""
echo "  What needs the controller:"
echo "    • REST API endpoints (projects/epics/tasks CRUD)"
echo "    • Agent registration + heartbeat (The Map)"
echo "    • Epic logging data contract"
echo "    • Assignment management"
echo "    • Cross-node coordination"
echo ""
echo "  What works locally:"
echo "    • Local SQLite CRUD on $DB_PATH"
echo "    • Project/epic/task creation via direct SQL"
echo "    • Housekeeping auto-completion"
echo "    • Skill-based execution workflows"
echo ""

# ────────────────────────────────────────────────────────────────────────
# Verification
# ────────────────────────────────────────────────────────────────────────

info "Verifying installation..."
TABLES=$(sqlite3 "$DB_PATH" ".tables")
if echo "$TABLES" | grep -q "pm_projects"; then
    ok "Database tables present: $TABLES"
else
    warn "Database created but no tables found — check schema.sql"
fi

if [ -x "$SCRIPTS_DIR/pmorg-project-housekeeping.py" ]; then
    ok "Housekeeping script is executable"
fi

echo ""