#!/usr/bin/env bash
#
# AIOps Portable Package Installer
#
# Deploys the AIOps ITIL Incident & Problem Management system to ~/.hermes/aiops/
#
# Usage:
#   bash install.sh              # Interactive (prompts before replacing)
#   bash install.sh --force      # Non-interactive, overwrites existing
#   bash install.sh --dry-run    # Show what would be done
#
set -e

# ── Colors ──
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# ── Paths ──
PKG_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AIOPS_DIR="$HOME/.hermes/aiops"
HERMES_HOME="$HOME/.hermes"

echo -e "${CYAN}"
echo "╔══════════════════════════════════════════╗"
echo "║  AIOps Portable Package Installer        ║"
echo "║  ITIL Incident & Problem Management       ║"
echo "╚══════════════════════════════════════════╝"
echo -e "${NC}"

# ── Flags ──
FORCE=false
DRY_RUN=false
for arg in "$@"; do
    case "$arg" in
        --force) FORCE=true ;;
        --dry-run) DRY_RUN=true ;;
    esac
done

# ── Helper ──
do_or_dry() {
    if $DRY_RUN; then
        echo -e "  ${YELLOW}[DRY-RUN]${NC} $1"
    else
        echo -e "  ${GREEN}✓${NC} $1"
        eval "$2"
    fi
}

confirm_or_force() {
    local prompt="$1"
    if $FORCE; then
        return 0
    fi
    echo -ne "${YELLOW}$prompt [y/N]${NC} "
    read -r response
    case "$response" in
        [Yy]*) return 0 ;;
        *) return 1 ;;
    esac
}

# ── Check if AIOps already installed ──
if [ -d "$AIOPS_DIR" ] && [ -f "$AIOPS_DIR/database/aiops.db" ]; then
    echo ""
    echo -e "${YELLOW}⚠️  Existing AIOps installation detected at $AIOPS_DIR${NC}"
    if ! confirm_or_force "Overwrite existing installation?"; then
        echo -e "${YELLOW}Installation cancelled.${NC}"
        exit 0
    fi
    echo ""
fi

echo ""
echo -e "${CYAN}Step 1/6: Creating ~/.hermes/aiops/ structure${NC}"
echo "──────────────────────────────────────────────"

do_or_dry "Creating handlers/ directory" \
    "mkdir -p $AIOPS_DIR/handlers"

do_or_dry "Creating database/ directory" \
    "mkdir -p $AIOPS_DIR/database"

do_or_dry "Creating dashboard/ directory" \
    "mkdir -p $AIOPS_DIR/dashboard"

do_or_dry "Creating cron/ directory" \
    "mkdir -p $AIOPS_DIR/cron"

do_or_dry "Creating notifications/ directory" \
    "mkdir -p $AIOPS_DIR/notifications"

echo ""
echo -e "${CYAN}Step 2/6: Copying handlers${NC}"
echo "──────────────────────────────────────────────"

for f in handlers/__init__.py handlers/type_m_logger.py handlers/type_i_logger.py \
         handlers/escalation_engine.py handlers/problem_manager.py; do
    do_or_dry "Copying $f" \
        "cp $PKG_DIR/$f $AIOPS_DIR/$f"
done

echo ""
echo -e "${CYAN}Step 3/6: Copying dashboard scripts${NC}"
echo "──────────────────────────────────────────────"

for f in dashboard/generator.py dashboard/consolidated_work_index.py \
         dashboard/dashboard_server.py dashboard/watchdog.py dashboard/main.py \
         dashboard/cost_bridge.py dashboard/model_metrics_bridge.py \
         dashboard/omi_notes_bridge.py dashboard/pipeline_bridge.py \
         dashboard/roadmap_bridge.py dashboard/the-map_bridge.py; do
    do_or_dry "Copying $f" \
        "cp $PKG_DIR/$f $AIOPS_DIR/$f"
done

# Copy HTML pages
for f in dashboard/index.html dashboard/avatar.html dashboard/fanin.html \
         dashboard/omi_notes.html dashboard/parking_lot.html dashboard/pipeline.html \
         dashboard/projects.html dashboard/roadmap.html dashboard/services.html \
         dashboard/the-map.html dashboard/the-map-spike.html; do
    do_or_dry "Copying $f" \
        "cp $PKG_DIR/$f $AIOPS_DIR/$f"
done

# Copy JS files
for f in dashboard/roadmap_cards.js dashboard/roadmap_dragdrop.js \
         dashboard/roadmap_lanes.js; do
    do_or_dry "Copying $f" \
        "cp $PKG_DIR/$f $AIOPS_DIR/$f"
done

echo ""
echo -e "${CYAN}Step 4/6: Copying cron scripts${NC}"
echo "──────────────────────────────────────────────"

do_or_dry "Copying cron/scheduler.py" \
    "cp $PKG_DIR/cron/scheduler.py $AIOPS_DIR/cron/scheduler.py"

do_or_dry "Copying cron/notify_runner.py" \
    "cp $PKG_DIR/cron/notify_runner.py $AIOPS_DIR/cron/notify_runner.py"

do_or_dry "Copying cron/install.sh" \
    "cp $PKG_DIR/cron/install.sh $AIOPS_DIR/cron/install.sh"

echo ""
echo -e "${CYAN}Step 5/6: Deploying database schema${NC}"
echo "──────────────────────────────────────────────"

if command -v sqlite3 &>/dev/null; then
    do_or_dry "Running schema.sql against $AIOPS_DIR/database/aiops.db" \
        "cp $PKG_DIR/database/schema.sql $AIOPS_DIR/database/schema.sql && sqlite3 $AIOPS_DIR/database/aiops.db < $AIOPS_DIR/database/schema.sql"

    if ! $DRY_RUN; then
        # Verify schema was deployed
        TABLE_COUNT=$(sqlite3 "$AIOPS_DIR/database/aiops.db" ".tables" 2>/dev/null | wc -w)
        if [ "$TABLE_COUNT" -ge 7 ]; then
            echo -e "  ${GREEN}✓${NC} Schema verified: $TABLE_COUNT tables created"
        else
            echo -e "  ${YELLOW}⚠️  Schema may be incomplete: $TABLE_COUNT tables found${NC}"
        fi
    fi
else
    echo -e "  ${RED}✗ sqlite3 CLI not found. Install it and manually run:${NC}"
    echo "    sqlite3 ~/.hermes/aiops/database/aiops.db < database/schema.sql"
    do_or_dry "Copying schema.sql only" \
        "cp $PKG_DIR/database/schema.sql $AIOPS_DIR/database/schema.sql"
fi

echo ""
echo -e "${CYAN}Step 6/6: Installing cron jobs${NC}"
echo "──────────────────────────────────────────────"

if $DRY_RUN; then
    echo -e "  ${YELLOW}[DRY-RUN]${NC} Would run: bash $AIOPS_DIR/cron/install.sh"
else
    echo -e "  ${GREEN}✓${NC} Running cron installer..."
    cd "$AIOPS_DIR" && bash cron/install.sh
fi

echo ""
echo -e "${GREEN}╔══════════════════════════════════════════╗${NC}"
echo -e "${GREEN}║  AIOps Installation Complete!             ║${NC}"
echo -e "${GREEN}╚══════════════════════════════════════════╝${NC}"
echo ""
echo -e "${CYAN}Summary:${NC}"
echo "  Handlers:    $AIOPS_DIR/handlers/"
echo "  Dashboard:   $AIOPS_DIR/dashboard/"
echo "  Cron:        $AIOPS_DIR/cron/"
echo "  Database:    $AIOPS_DIR/database/aiops.db"
echo "  Schema:      $AIOPS_DIR/database/schema.sql"
echo ""
echo -e "${CYAN}Quick test:${NC}"
echo "  python3 -c \"import sys; sys.path.insert(0, '$AIOPS_DIR/handlers'); from type_m_logger import TypeMIncidentLogger; print('✅ Type-M Logger OK')\""
echo ""
echo -e "${CYAN}Run dashboard:${NC}"
echo "  cd $AIOPS_DIR && python3 dashboard/dashboard_server.py --port 8080"
echo ""
echo -e "${CYAN}View cron jobs:${NC}"
echo "  crontab -l | grep Hermes-AIOps"
echo ""