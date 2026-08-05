#!/bin/bash
# =============================================================================
# Security Council - Cron Installer
# =============================================================================
# Installs the Security Council crontab entries.
#
# Behavior:
#   - Merges the package crontab with any existing user crontab
#     (does NOT overwrite existing entries)
#   - Removes any previously-installed Security Council entries first
#     (identified by the "# Hermes Security Council" marker)
#   - Logs installation to ~/.hermes/security_council/logs/cron_install.log
#
# Usage:
#   bash cron/install.sh
# =============================================================================
set -euo pipefail

PACKAGE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CRONTAB_SRC="${PACKAGE_DIR}/crontab.txt"
COUNCIL_DIR="${HOME}/.hermes/security_council"
LOG_DIR="${COUNCIL_DIR}/logs"
LOG_FILE="${LOG_DIR}/cron_install.log"
MARKER="# Hermes Security Council - Scheduled Jobs"

mkdir -p "${LOG_DIR}"

echo "=============================================="
echo " Security Council - Cron Installer"
echo "=============================================="

# Validate source crontab
if [ ! -f "${CRONTAB_SRC}" ]; then
    echo "❌ crontab.txt not found at ${CRONTAB_SRC}"
    exit 1
fi

# Backup existing crontab
BACKUP_FILE="${LOG_DIR}/crontab.backup.$(date +%Y%m%d_%H%M%S)"
if crontab -l >/dev/null 2>&1; then
    crontab -l > "${BACKUP_FILE}"
    echo "  ✓ Existing crontab backed up to ${BACKUP_FILE}"
fi

# Build new crontab: existing entries (minus old Security Council block) + new
TMPFILE="$(mktemp)"
crontab -l 2>/dev/null | grep -v -F "${MARKER}" | grep -v "^# Security Council" | grep -v "security_council" > "${TMPFILE}" || true

# Check for and remove any lingering security_council lines from old installs
# (any line referencing the council dir that isn't part of the new block)
cat "${CRONTAB_SRC}" >> "${TMPFILE}"

# Install
crontab "${TMPFILE}"
rm -f "${TMPFILE}"

echo "  ✓ Security Council cron entries installed:"
echo "    - 0 9 * * *     Daily security audit (auditor.py)"
echo "    - 0 * * * *     Auto-approval queue check (remediator.py --auto-queue)"
echo "    - 0 8 * * *     Daily digest report (archivist.py --daily)"
echo "    - 0 9 * * 0     Weekly report (archivist.py --weekly)"
echo "    - 0 10 1 * *    Monthly compliance (archivist.py --compliance)"

# Verify
echo ""
echo "  Verifying installation:"
crontab -l | grep "security_council" && echo "  ✓ Verified" || echo "  ⚠️  NOT FOUND in crontab!"

echo ""
echo "  Installed: $(date -Is)" >> "${LOG_FILE}"
echo "=============================================="
echo " ✅ Cron installation complete"
echo "=============================================="