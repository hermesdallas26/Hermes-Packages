#!/usr/bin/env bash
# Research Council Package Installer
# Installs: skill, schemas, agent scripts, and documents post-install steps
#
# Usage: bash install.sh [--help]
#   --help  Show this message

set -euo pipefail

HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
PACKAGE_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "╔══════════════════════════════════════════════════════════╗"
echo "║        Research Council Package Installer               ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""

# --- Step 1: Install skill ---
echo "📦 Step 1: Installing Research Council skill..."
SKILL_DEST="$HERMES_HOME/skills/research-council-architecture"
mkdir -p "$SKILL_DEST/references"
cp "$PACKAGE_DIR/skills/research-council-architecture/SKILL.md" "$SKILL_DEST/"
cp "$PACKAGE_DIR/skills/research-council-architecture/references/"*.md "$SKILL_DEST/references/"
echo "  ✅ Skill installed to $SKILL_DEST"

# --- Step 2: Create directory structure ---
echo "📁 Step 2: Creating research_council directory structure..."
mkdir -p "$HERMES_HOME/research_council/"{reports,queries,logs,state,agents}
echo "  ✅ Directories created"

# --- Step 3: Copy agent scripts (sanitized) ---
echo "🤖 Step 3: Copying agent scripts..."
AGENT_DEST="$HERMES_HOME/research_council/agents"

# Copy all agents
cp "$PACKAGE_DIR/agents/"*.py "$AGENT_DEST/"
echo "  ✅ Agent scripts copied to $AGENT_DEST"

# --- Step 3b: Sanitize hardcoded paths ---
echo "🧹 Step 3b: Sanitizing node-specific references..."

# Fix hardcoded /home/cleonard23 default parameters → Path.home()
if grep -q '/home/cleonard23' "$AGENT_DEST/advanced_newsletter_parser.py" 2>/dev/null; then
    # Fix db_path default parameter
    # Pattern: db_path: str = "/home/cleonard23/.hermes/research_council/ai_intel.db"
    sed -i "s|/home/cleonard23/.hermes|~/.hermes|g" "$AGENT_DEST/advanced_newsletter_parser.py" 2>/dev/null || true
    echo "  ✅ Sanitized advanced_newsletter_parser.py"
fi

if grep -q '/home/cleonard23' "$AGENT_DEST/daily_intel_collector.py" 2>/dev/null; then
    sed -i "s|/home/cleonard23/.hermes|~/.hermes|g" "$AGENT_DEST/daily_intel_collector.py" 2>/dev/null || true
    echo "  ✅ Sanitized daily_intel_collector.py"
fi

# Fix "Hermes Dallas" reference
if grep -q -i 'hermes dallas' "$AGENT_DEST/ai_research_specialist.py" 2>/dev/null; then
    sed -i 's|Hermes Dallas|Research Council|g; s|Hermes-Dallas|Research-Council|g' "$AGENT_DEST/ai_research_specialist.py" 2>/dev/null || true
    echo "  ✅ Sanitized ai_research_specialist.py"
fi

echo ""

# --- Step 4: Create fresh research.db ---
echo "🗄️  Step 4: Creating database from schema..."
DB_PATH="$HERMES_HOME/research_council/research.db"

# Create fresh database
rm -f "$DB_PATH"

if command -v sqlite3 &>/dev/null; then
    sqlite3 "$DB_PATH" < "$PACKAGE_DIR/schema.sql"
    echo "  ✅ Main schema applied to $DB_PATH"

    sqlite3 "$DB_PATH" < "$PACKAGE_DIR/ai_research_schema.sql"
    echo "  ✅ AI research schema extensions applied"

    # Verify
    TABLE_COUNT=$(sqlite3 "$DB_PATH" ".tables" | wc -w)
    echo "  📊 Tables created: $TABLE_COUNT"
else
    echo "  ⚠️  sqlite3 not found. Schema not applied."
    echo "     Install sqlite3 and run manually:"
    echo "       sqlite3 \$HERMES_HOME/research_council/research.db < $PACKAGE_DIR/schema.sql"
    echo "       sqlite3 \$HERMES_HOME/research_council/research.db < $PACKAGE_DIR/ai_research_schema.sql"
fi

echo ""
echo "╔══════════════════════════════════════════════════════════╗"
echo "║  Post-Install Steps                                     ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""

# --- Step 5: API keys ---
echo "🔑 Required API Keys"
echo "   Set these in $HERMES_HOME/.env:"
echo ""
echo "   ┌──────────────────────────┬──────────────────────────────────────┐"
echo "   │ Variable                 │ Required?                           │"
echo "   ├──────────────────────────┼──────────────────────────────────────┤"
echo "   │ OPENROUTER_API_KEY       │ ✅ Required (LLM model access)       │"
echo "   │ TAVILY_API_KEY           │ ✅ Required (web search for agents)  │"
echo "   │ NEWSAPI_KEY              │ 🔷 Recommended (news search fallback)│"
echo "   └──────────────────────────┴──────────────────────────────────────┘"
echo ""

# Check which keys are already set
MISSING_KEYS=0
for key in OPENROUTER_API_KEY TAVILY_API_KEY NEWSAPI_KEY; do
    if grep -q "^${key}=" "$HERMES_HOME/.env" 2>/dev/null; then
        echo "   ✅ $key is set"
    else
        echo "   ❌ $key is NOT set"
        MISSING_KEYS=$((MISSING_KEYS + 1))
    fi
done

if [ "$MISSING_KEYS" -gt 0 ]; then
    echo ""
    echo "   ⚠️  Add them now:"
    echo "      echo 'OPENROUTER_API_KEY=sk-or-v1-...' >> $HERMES_HOME/.env"
    echo "      echo 'TAVILY_API_KEY=tvly-...' >> $HERMES_HOME/.env"
    echo "      echo 'NEWSAPI_KEY=...' >> $HERMES_HOME/.env"
    echo ""
    echo "   If $HERMES_HOME/.env has chattr +i, remove it first:"
    echo "      sudo chattr -i $HERMES_HOME/.env"
fi

echo ""

# --- Step 6: Cron jobs ---
echo "⏰ Cron Jobs"
echo "   Research agents use cron for scheduled intelligence collection."
echo "   Install research-related cron jobs:"
echo "      bash $PACKAGE_DIR/cron/install.sh"
echo ""
echo "   ⚠️  Design note: If deploying to a secondary node, do NOT"
echo "      duplicate cron jobs from the primary. Secondary nodes should"
echo "      run research only when assigned work via PMOrg."
echo ""

# --- Step 7: Platform toolsets ---
echo "🔧 Platform Toolsets Check"
echo "   Verify Telegram has research-capable toolsets:"
echo "      grep -A20 'platform_toolsets:' $HERMES_HOME/config.yaml"
echo ""
echo "   If missing, add to config.yaml manually under platform_toolsets.telegram:"
echo "      - web"
echo "      - delegation"
echo "      - file"
echo "      - terminal"
echo ""

# --- Step 8: Gateway restart ---
echo "🔄 Gateway Restart"
echo "   If config.yaml was modified (platform_toolsets), restart:"
echo "      systemctl --user restart hermes-gateway"
echo ""

echo "╔══════════════════════════════════════════════════════════╗"
echo "║  Verification                                            ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""
echo "   Run these checks to verify installation:"
echo ""
echo "   # Database tables:"
echo "      sqlite3 $DB_PATH '.tables' | wc -w"
echo ""
echo "   # Agent registry count:"
echo "      sqlite3 $DB_PATH 'SELECT COUNT(*) FROM agent_registry;'"
echo ""
echo "   # Sources seeded:"
echo "      sqlite3 $DB_PATH 'SELECT COUNT(*) FROM source_credibility;'"
echo ""
echo "   # Skill installed:"
echo "      ls -la $SKILL_DEST/SKILL.md"
echo ""
echo "   # Agent scripts:"
echo "      ls $AGENT_DEST/*.py | wc -l"
echo ""
echo "   # No hardcoded paths:"
echo "      grep -rn '/home/cleonard23' $HERMES_HOME/research_council/ 2>/dev/null || echo 'Clean'"
echo ""
echo "   # No source node refs:"
echo "      grep -rn -i 'hermes dallas' $HERMES_HOME/research_council/ 2>/dev/null || echo 'Clean'"
echo ""

echo "✅ Research Council installation complete!"
echo "   See README.md for full documentation."