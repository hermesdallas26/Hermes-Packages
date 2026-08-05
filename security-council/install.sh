#!/bin/bash
# Security Council Package Installer
set -e

HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
PACKAGE_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "=== Security Council Package Installer ==="

echo "[1/4] Installing skill..."
mkdir -p "$HERMES_HOME/skills/devops/"
cp -r "$PACKAGE_DIR/skills/security-council-architecture" "$HERMES_HOME/skills/devops/"
echo "  ✓ security-council-architecture"

echo "[2/4] Creating workspace..."
mkdir -p "$HERMES_HOME/security_council"/{agents,baselines,logs,findings,state,rollback}
cp "$PACKAGE_DIR"/agents/*.py "$HERMES_HOME/security_council/agents/"
cp "$PACKAGE_DIR"/baselines/* "$HERMES_HOME/security_council/baselines/" 2>/dev/null || true
echo "  ✓ agents + baselines"

echo "[3/4] Initializing database..."
sqlite3 "$HERMES_HOME/security_council/security.db" < "$PACKAGE_DIR/schema.sql"
echo "  ✓ security.db created"

echo "[4/4] Cron setup..."
echo "  ⚠ Run: bash $PACKAGE_DIR/cron/install.sh"
echo ""
echo "=== Installation complete ==="
echo "Next: bash cron/install.sh"
