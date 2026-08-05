#!/bin/bash
# DevOrg Package Installer
# Deploy the multi-agent software development organization on a Hermes node
set -e

HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
PACKAGE_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "=== DevOrg Package Installer ==="
echo ""

# 1. Install skills
echo "[1/5] Installing skills..."
mkdir -p "$HERMES_HOME/skills/devops/"
cp -r "$PACKAGE_DIR/skills/devorg-architecture" "$HERMES_HOME/skills/devops/"
cp -r "$PACKAGE_DIR/skills/devorg-delegation-consumer" "$HERMES_HOME/skills/devops/"
echo "  ✓ devorg-architecture"
echo "  ✓ devorg-delegation-consumer"

# 2. Install plugin
echo "[2/5] Installing model-router plugin..."
mkdir -p "$HERMES_HOME/plugins/"
cp -r "$PACKAGE_DIR/plugins/devorg-model-router" "$HERMES_HOME/plugins/"
echo "  ✓ devorg-model-router"

# 3. Create DevOrg workspace
echo "[3/5] Creating DevOrg workspace..."
mkdir -p "$HERMES_HOME/devorg/dashboard"
cp "$PACKAGE_DIR/agents/delegation_scanner.py" "$HERMES_HOME/devorg/"
cp "$PACKAGE_DIR/dashboard/index.html" "$HERMES_HOME/devorg/dashboard/"
echo "  ✓ delegation_scanner.py"
echo "  ✓ dashboard/index.html"

# 4. Enable plugin in config
echo "[4/5] Config check..."
if ! grep -q "devorg-model-router" "$HERMES_HOME/config.yaml" 2>/dev/null; then
    echo "  ⚠ Add 'devorg-model-router' to plugins.enabled in config.yaml"
fi

# 5. Cron reminder
echo "[5/5] Cron setup..."
echo "  ⚠ Add delegation_scanner.py to cron (see cron/install.sh)"
echo ""
echo "=== Installation complete ==="
echo ""
echo "Next steps:"
echo "  1. Enable plugin: add devorg-model-router to plugins.enabled in ~/.hermes/config.yaml"
echo "  2. Install cron: bash $PACKAGE_DIR/cron/install.sh"
echo "  3. Verify: ls ~/.hermes/devorg/"
