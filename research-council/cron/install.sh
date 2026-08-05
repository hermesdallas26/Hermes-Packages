#!/usr/bin/env bash
# Research Council - Cron Job Installer
# Installs scheduled cron jobs for research agents.
#
# Usage: bash cron/install.sh [--help]
#   --help  Show this message
#
# Design Principle: Each node has a distinct role.
# - Primary node: Runs scheduled reports (daily AI research reporter, briefings)
# - Secondary node: Runs research on-demand, typically via PMOrg work assignment
#
# Do NOT blindly duplicate cron jobs from the primary node.
# Toggle ENABLE_* variables below to match this node's role.

set -euo pipefail

HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"

echo "╔══════════════════════════════════════════════════════════╗"
echo "║  Research Council - Cron Job Installer                  ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""

# ═══════════════════════════════════════════════════════════════
# CONFIGURATION
# ═══════════════════════════════════════════════════════════════
# Set to "yes" or "no" based on this node's role.
# PRIMARY NODE: Enable ENABLE_AI_REPORTER and ENABLE_NEWSLETTER
# SECONDARY NODE: Leave all as "no" (add PMOrg-specific jobs instead)

# AI Research Reporter - Daily AI industry intelligence report
ENABLE_AI_REPORTER="no"

# Newsletter Processing - The Neuron and Lenny's newsletter parsing
ENABLE_NEWSLETTER="no"

# Social Media Intelligence - Periodic sentiment/trend analysis
ENABLE_SOCIAL_MEDIA="no"

# ═══════════════════════════════════════════════════════════════
# Cron Jobs
# ═══════════════════════════════════════════════════════════════

CRON_JOBS=""

if [ "$ENABLE_AI_REPORTER" = "yes" ]; then
    CRON_JOBS="${CRON_JOBS}
# AI Research Reporter - Daily at 11:00 AM (generation), 12:00 PM (delivery)
0 11 * * * cd ${HERMES_HOME} && python3 research_council/agents/ai_research_specialist.py daily >> ${HERMES_HOME}/logs/ai_research_daily.log 2>&1

# Weekly deep dive - Friday at 3:00 PM
0 15 * * 5 cd ${HERMES_HOME} && python3 research_council/agents/ai_research_specialist.py weekly >> ${HERMES_HOME}/logs/ai_research_weekly.log 2>&1
"
fi

if [ "$ENABLE_NEWSLETTER" = "yes" ]; then
    CRON_JOBS="${CRON_JOBS}
# Newsletter Processing - Daily at 8:00 AM
0 8 * * * cd ${HERMES_HOME} && python3 research_council/agents/advanced_newsletter_parser.py >> ${HERMES_HOME}/logs/newsletter_parser.log 2>&1
"
fi

if [ "$ENABLE_SOCIAL_MEDIA" = "yes" ]; then
    CRON_JOBS="${CRON_JOBS}
# Social Media Intelligence - Daily at 9:00 AM
0 9 * * * cd ${HERMES_HOME} && python3 research_council/agents/social_media_intelligence.py >> ${HERMES_HOME}/logs/social_intel.log 2>&1
"
fi

# ═══════════════════════════════════════════════════════════════

if [ -z "$CRON_JOBS" ]; then
    echo "⚠️  No cron jobs enabled for this node."
    echo "   Edit this script and set ENABLE_* variables to 'yes' as appropriate."
    echo ""
    echo "   For a PRIMARY NODE (scheduled research reports):"
    echo "      ENABLE_AI_REPORTER=\"yes\""
    echo "      ENABLE_NEWSLETTER=\"yes\""
    echo ""
    echo "   For a SECONDARY NODE:"
    echo "      Leave all as 'no' — add PMOrg-specific jobs instead."
    echo "      Research runs on-demand via delegation, not cron."
    echo ""
    echo "   Available cron job templates:"
    echo "   ┌──────────────────────┬──────────────────────────────────┐"
    echo "   │ Job                  │ Schedule                         │"
    echo "   ├──────────────────────┼──────────────────────────────────┤"
    echo "   │ AI Research Reporter │ Daily 11:00 AM (daily) / Fri 3PM (weekly) │"
    echo "   │ Newsletter Parser    │ Daily 8:00 AM                   │"
    echo "   │ Social Media Intel   │ Daily 9:00 AM                   │"
    echo "   └──────────────────────┴──────────────────────────────────┘"
    echo ""
    echo "   To install manually:"
    echo "      crontab -e"
    echo "      (paste the relevant lines from this script)"
    exit 0
fi

echo "📋 Cron jobs to install:"
echo "$CRON_JOBS"
echo ""

# Offer to install
read -p "Install these cron jobs? [y/N] " -n 1 -r
echo ""
if [[ $REPLY =~ ^[Yy]$ ]]; then
    # Save existing crontab
    if crontab -l 2>/dev/null > /tmp/old_crontab.txt; then
        echo "   Existing crontab saved"
    else
        touch /tmp/old_crontab.txt
    fi

    # Append new jobs (avoid duplicates by checking if already present)
    NEW_JOBS=0
    while IFS= read -r line; do
        # Skip empty lines and comments
        [ -z "$line" ] && continue
        [[ "$line" == \#* ]] && continue

        # Check if this command is already in crontab
        cmd=$(echo "$line" | awk '{for(i=6;i<=NF;i++) printf "%s ", $i}')
        if grep -Fq "$cmd" /tmp/old_crontab.txt 2>/dev/null; then
            echo "   ⏩ Skipping (already exists): $cmd"
        else
            echo "$line" >> /tmp/old_crontab.txt
            NEW_JOBS=$((NEW_JOBS + 1))
        fi
    done <<< "$CRON_JOBS"

    if [ "$NEW_JOBS" -gt 0 ]; then
        crontab /tmp/old_crontab.txt
        echo "   ✅ Added $NEW_JOBS new cron job(s)"
    else
        echo "   ✅ No new jobs to add (all already present)"
    fi

    rm -f /tmp/old_crontab.txt

    echo ""
    echo "📊 Verify with: crontab -l"
    echo ""
    echo "⚠️  If using Hermes cron scheduler instead of system crontab,"
    echo "   configure jobs via: hermes cron create"
else
    echo "   Installation cancelled."
fi

echo ""
echo "✅ Done."