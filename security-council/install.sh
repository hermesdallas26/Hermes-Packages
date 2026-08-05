#!/bin/bash
# =============================================================================
# Security Council - Installer
# =============================================================================
# Deploys the Security Council package to ~/.hermes/security_council/
#
# What it does:
#   1. Creates the skill directory under ~/.hermes/skills/devops/
#   2. Creates ~/.hermes/security_council/ with agents/, baselines/, logs/,
#      findings/, state/, rollback/, reports/
#   3. Copies agent scripts (auditor, sentinel, remediator, archivist)
#   4. Copies schema.sql and runs it to create security.db
#   5. Copies baseline templates
#   6. Installs crontab entries (via cron/install.sh)
#
# Usage:
#   bash install.sh            # Full install
#   bash install.sh --no-cron  # Skip crontab installation
# =============================================================================
set -euo pipefail

PACKAGE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HERMES_HOME="${HOME}/.hermes"
COUNCIL_DIR="${HERMES_HOME}/security_council"
SKILL_DEST="${HERMES_HOME}/skills/devops/security-council-architecture"
INSTALL_CRON=true

# Parse args
for arg in "$@"; do
    case "$arg" in
        --no-cron) INSTALL_CRON=false ;;
        *) echo "Unknown argument: $arg"; exit 1 ;;
    esac
done

echo "=============================================="
echo " Security Council Installer"
echo " Package: ${PACKAGE_DIR}"
echo " Target:  ${COUNCIL_DIR}"
echo "=============================================="

# --- 1. Install the skill ---------------------------------------------------
if [ -d "${PACKAGE_DIR}/skills/security-council-architecture" ]; then
    echo ""
    echo "[1/6] Installing skill → ${SKILL_DEST}"
    mkdir -p "$(dirname "${SKILL_DEST}")"
    rm -rf "${SKILL_DEST}"
    cp -r "${PACKAGE_DIR}/skills/security-council-architecture" "${SKILL_DEST}"
    echo "      ✓ Skill installed"
else
    echo "[1/6] Skipping skill (skills/ directory not found in package)"
fi

# --- 2. Create directory structure ------------------------------------------
echo ""
echo "[2/6] Creating council directory structure"
mkdir -p "${COUNCIL_DIR}"/{agents,baselines,logs,findings,state,rollback,reports}
echo "      ✓ ${COUNCIL_DIR}"
for d in agents baselines logs findings state rollback reports; do
    echo "        ├── ${d}/"
done

# --- 3. Copy agent scripts --------------------------------------------------
echo ""
echo "[3/6] Copying agent scripts"
if [ -d "${PACKAGE_DIR}/agents" ]; then
    cp -f "${PACKAGE_DIR}"/agents/*.py "${COUNCIL_DIR}/agents/" 2>/dev/null || true
    # Also place at top level for backwards compatibility with cron entries
    cp -f "${PACKAGE_DIR}"/agents/*.py "${COUNCIL_DIR}/" 2>/dev/null || true
    chmod +x "${COUNCIL_DIR}"/agents/*.py "${COUNCIL_DIR}"/*.py 2>/dev/null || true
    echo "      ✓ auditor.py, sentinel.py, remediator.py, archivist.py"
else
    echo "      ⚠️  No agents/ directory found — nothing to copy"
fi

# --- 4. Schema + database creation ------------------------------------------
echo ""
echo "[4/6] Initializing database"
if [ -f "${PACKAGE_DIR}/schema.sql" ]; then
    cp -f "${PACKAGE_DIR}/schema.sql" "${COUNCIL_DIR}/schema.sql"
    echo "      ✓ schema.sql copied"
    if command -v sqlite3 >/dev/null 2>&1; then
        sqlite3 "${COUNCIL_DIR}/security.db" < "${COUNCIL_DIR}/schema.sql"
        echo "      ✓ security.db created with schema"
    else
        echo "      ⚠️  sqlite3 not found — create the DB manually:"
        echo "         sqlite3 ${COUNCIL_DIR}/security.db < ${COUNCIL_DIR}/schema.sql"
    fi
else
    echo "      ⚠️  schema.sql not found in package"
fi

# --- 5. Baseline templates --------------------------------------------------
echo ""
echo "[5/6] Copying baseline templates"
if [ -d "${PACKAGE_DIR}/baselines" ]; then
    cp -f "${PACKAGE_DIR}"/baselines/* "${COUNCIL_DIR}/baselines/" 2>/dev/null || true
    echo "      ✓ Baselines copied to ${COUNCIL_DIR}/baselines/"
    echo "        (NOTE: hashes are placeholders — run auditor.py once to regenerate)"
else
    echo "      ⚠️  No baselines/ directory found"
fi

# --- 6. Crontab installation ------------------------------------------------
echo ""
echo "[6/6] Installing cron entries"
if [ "$INSTALL_CRON" = true ] && [ -f "${PACKAGE_DIR}/cron/install.sh" ]; then
    bash "${PACKAGE_DIR}/cron/install.sh"
elif [ "$INSTALL_CRON" = true ]; then
    echo "      ⚠️  cron/install.sh not found — skipping"
else
    echo "      Skipped (--no-cron)"
fi

echo ""
echo "=============================================="
echo " ✅ Security Council installed"
echo "=============================================="
echo ""
echo " Next steps:"
echo "   1. Run a manual audit:   python3 ${COUNCIL_DIR}/auditor.py"
echo "   2. Verify DB:            sqlite3 ${COUNCIL_DIR}/security.db '.tables'"
echo "   3. Start sentinel:       nohup python3 ${COUNCIL_DIR}/sentinel.py &"
echo "   4. Check cron:           crontab -l | grep security"
echo ""
echo " Customize thresholds/severity in ${COUNCIL_DIR}/agents/*.py as needed."
echo "=============================================="