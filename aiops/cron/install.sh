#!/usr/bin/env bash
#
# AIOps Cron Installation Script
# Sets up automated scheduling for AIOps tasks
#

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AIOPS_DIR="$(dirname "$SCRIPT_DIR")"
CRON_TAG="# Hermes-AIOps-Scheduler"

echo "🔧 AIOps Cron Installer"
echo "======================="
echo ""
echo "This will install the following cron jobs:"
echo ""
echo "1. Auto-approval checks      - Every 15 minutes"
echo "2. Heartbeat monitoring      - Every 5 minutes"
echo "3. Dashboard refresh         - Every 5 minutes"
echo "4. Problem detection         - Daily at 6:00 AM"
echo "5. Weekly reporting          - Sundays & Wednesdays at 8:00 AM"
echo "6. Log cleanup               - Sundays at 2:00 AM"
echo ""

# Check for existing crontab
if crontab -l 2>/dev/null | grep -q "$CRON_TAG"; then
    echo "⚠️  Existing AIOps cron jobs found."
    read -p "Replace existing jobs? (y/N): " REPLACE
    if [[ ! "$REPLACE" =~ ^[Yy]$ ]]; then
        echo "Installation cancelled."
        exit 0
    fi
    
    # Remove existing jobs
    echo "Removing existing jobs..."
    crontab -l 2>/dev/null | grep -v "$CRON_TAG" | crontab -
fi

# Generate new crontab entries
echo "Installing new cron jobs..."

CRON_ENTRY=$(cat <<EOF
$CRON_TAG - Auto-approval checks (every 15 min)
*/15 * * * * cd "$AIOPS_DIR" && python3 cron/scheduler.py auto-approval >> cron/logs/scheduler.log 2>&1
$CRON_TAG - Heartbeat (every 5 min)
*/5 * * * * cd "$AIOPS_DIR" && python3 cron/scheduler.py heartbeat >> cron/logs/scheduler.log 2>&1
$CRON_TAG - Dashboard refresh (every 5 min)
*/5 * * * * cd "$AIOPS_DIR" && python3 cron/scheduler.py dashboard >> cron/logs/scheduler.log 2>&1
$CRON_TAG - Problem detection (daily 6 AM)
0 6 * * * cd "$AIOPS_DIR" && python3 cron/scheduler.py problem-detect >> cron/logs/scheduler.log 2>&1
$CRON_TAG - Weekly reporting (Sun/Wed 8 AM)
0 8 * * 0,3 cd "$AIOPS_DIR" && python3 cron/scheduler.py weekly-report >> cron/logs/scheduler.log 2>&1
$CRON_TAG - Log cleanup (Sun 2 AM)
0 2 * * 0 cd "$AIOPS_DIR" && python3 cron/scheduler.py log-cleanup >> cron/logs/scheduler.log 2>&1
EOF
)

# Append to crontab
(crontab -l 2>/dev/null || echo "") | echo "$CRON_ENTRY" | crontab -

echo ""
echo "✅ Cron jobs installed successfully!"
echo ""
echo "To verify:"
echo "  crontab -l | grep '$CRON_TAG'"
echo ""
echo "To view logs:"
echo "  tail -f $AIOPS_DIR/cron/logs/scheduler.log"
echo ""
echo "To run manually:"
echo "  cd $AIOPS_DIR && python3 cron/scheduler.py all"
echo ""

# Create log directory
mkdir -p "$AIOPS_DIR/cron/logs"

# Test scheduler run
echo "Running test execution..."
cd "$AIOPS_DIR"
python3 cron/scheduler.py heartbeat

echo ""
echo "✨ Installation complete!"