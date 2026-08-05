#!/bin/bash
# DevOrg Cron Installer
set -e

echo "=== DevOrg Cron Setup ==="
echo ""

# Delegation scanner — every 5 minutes
CRON_JOB="*/5 * * * * cd $HOME/.hermes/devorg && python3 delegation_scanner.py >> logs/scanner.log 2>&1"

# Create log dir
mkdir -p "$HOME/.hermes/devorg/logs"

# Check if already installed
if crontab -l 2>/dev/null | grep -q "delegation_scanner.py"; then
    echo "✓ Delegation scanner cron already installed"
else
    (crontab -l 2>/dev/null; echo "$CRON_JOB") | crontab -
    echo "✓ Delegation scanner cron installed (every 5 min)"
fi

echo ""
echo "Verify: crontab -l | grep delegation_scanner"
