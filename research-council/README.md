# Research Council Package

**Portable multi-agent Research Council system for Hermes Agent nodes.**

A comprehensive research framework that investigates topics from multiple angles, validates sources, distinguishes consensus from isolated claims, and delivers actionable insights via structured reports.

## What's Included

| Component | Description |
|-----------|-------------|
| `schema.sql` | Main Research Council database schema (8 tables + 4 views + seed data) |
| `ai_research_schema.sql` | AI Research Specialist agent schema extensions (10 tables + 4 views + seed data) |
| `agents/*.py` | 14 research agent scripts (orchestrators + specialist collectors) |
| `skills/research-council-architecture/` | Hermes skill (SKILL.md + 8 reference docs) |
| `install.sh` | Automated install script |
| `cron/install.sh` | Cron job installer for scheduled research tasks |

### Agents Included

- `ai_research_specialist.py` — AI industry intelligence daily/weekly reporter
- `ai_research_specialist_v2.py` — Updated version of the AI reporter
- `ai_research_specialist_wiki.py` — Wiki-aware variant with memory integration
- `daily_intel_collector.py` — Daily news and intelligence collection
- `weekly_deep_dive.py` — Weekly analysis and trend aggregation
- `social_media_intelligence.py` — Social media sentiment and trend analysis
- `advanced_newsletter_parser.py` — Newsletter processing (The Neuron, Lenny's)
- `hermes_workflow_optimizer.py` — Hermes workflow pattern analysis
- `conference_paper_tracker.py` — Academic conference and paper tracking
- `openclaw_competitive_intelligence.py` — Competitive intelligence gathering
- `project_idea_analyzer.py` — Project brainstorm analysis and prioritization
- `skill_development_tracker.py` — Skill usage and development tracking
- `wiki_aware_research_agent.py` — Wiki-aware general research agent
- `__init__.py` — Package init

## Prerequisites

### System Requirements

- Hermes Agent installed and running on the target node
- Python 3.10+
- sqlite3
- Python packages: `requests`, `pyyaml`

### API Keys Required

Set these in `~/.hermes/.env` on the target node:

| Variable | Purpose | Required |
|----------|---------|----------|
| `OPENROUTER_API_KEY` | LLM model access for agent reasoning | Yes |
| `TAVILY_API_KEY` | Primary web search for researching | Yes (for most agents) |
| `NEWSAPI_KEY` | Secondary news search fallback | Recommended |

The key may be set as `model.api_key` in `config.yaml` instead of `.env` (depending on Hermes setup), but cron jobs and scripts that read from env will fail silently if the key isn't in `.env`. Ensure `OPENROUTER_API_KEY` is present in `~/.hermes/.env`.

## Quick Install

```bash
# Run the automated installer
bash install.sh
```

The installer will:
1. Create the skill directory and copy skill files
2. Create `~/.hermes/research_council/` directory structure
3. Copy agent scripts to `~/.hermes/research_council/agents/`
4. Create a fresh `research.db` from schema.sql and ai_research_schema.sql
5. List API keys that need to be set
6. Document required cron jobs

### Manual Step: Cron Jobs

After install, review and install cron jobs:

```bash
bash cron/install.sh
```

See [cron/install.sh](cron/install.sh) for the list of scheduled jobs and their descriptions.

## Platform Toolsets Requirements

For research agents to work properly (e.g., when triggered via Telegram), the target node's `config.yaml` must include research-capable toolsets in the Telegram platform config:

```yaml
platform_toolsets:
  telegram:
    - browser
    - clarify
    - code_execution
    - cronjob
    - delegation
    - file
    - image_gen
    - memory
    - session_search
    - skills
    - terminal
    - todo
    - tts
    - vision
    - web
```

Verify current settings with:
```bash
grep -A20 "platform_toolsets:" ~/.hermes/config.yaml
```

## Post-Install Sanitization

After installing on any new node, scan for remaining node-specific strings from the source installation:

```bash
# Check for hardcoded /home/<user> paths
grep -rn "/home/cleonard23" ~/.hermes/research_council/agents/ 2>/dev/null

# Check for source node name in report headers
grep -rn -i "hermes dallas\|hermes-dallas" ~/.hermes/research_council/agents/ 2>/dev/null
```

Known files that need sanitization:

| File | Issue |
|------|-------|
| `advanced_newsletter_parser.py` | Hardcoded `db_path` default parameter |
| `daily_intel_collector.py` | Hardcoded `db_path` default parameter |
| `ai_research_specialist.py` | "Hermes Dallas" in report header |

These are cleaned automatically by `install.sh`.

## Verification

After install, verify with:

```bash
# Database tables
sqlite3 ~/.hermes/research_council/research.db ".tables" | wc -w

# Agent registry count (should be 8+)
sqlite3 ~/.hermes/research_council/research.db "SELECT COUNT(*) FROM agent_registry;"

# Sources seeded
sqlite3 ~/.hermes/research_council/research.db "SELECT COUNT(*) FROM source_credibility;"

# Skill installed
ls -la ~/.hermes/skills/research-council-architecture/SKILL.md

# Agent scripts installed
ls ~/.hermes/research_council/agents/*.py | wc -l

# No hardcoded source paths
grep -rn "/home/cleonard23" ~/.hermes/research_council/ 2>/dev/null || echo "Clean"

# No source node references
grep -rn -i "hermes dallas" ~/.hermes/research_council/ 2>/dev/null || echo "Clean"
```

## Architecture Overview

```
User Query
     │
     ▼
 ┌──────────────┐  Spawns, runs, terminates  ┌───────────────┐
 │   Planner    │◀──────────────────────────▶│   Sub-Agents  │
 │  (Main Task) │  delegate_task(tasks=[])    │   (Parallel)  │
 └──────────────┘                            └───────────────┘
        │                                │
        │                                │ On-demand spawn
        ▼                                ▼
 ┌──────────────────┐           ┌──────────────────────┐
 │   Synthesize     │◀─────────│   Agent Findings     │
 │   + Score        │           │   (SQLite research.db)│
 └──────────────────┘           └──────────────────────┘
        │
        ▼
 ┌──────────────────┐
 │  Report + Score  │
 └──────────────────┘
```

Research Council uses **ephemeral on-demand agents** — spawned per query, zero resource usage when idle.

## What NOT to Copy Between Nodes

When deploying to a secondary Hermes node, do NOT copy:
- `research.db` data — each node builds its own query history
- `ai_intel.db` data — each node builds its own intel timeline
- Reports (RES-XXX files) — node-local storage
- PMOrg integration configs — primary node only
- Cron job IDs — each node's scheduler is independent
- Test/debug scripts (they are excluded from this package)

## Design Principle: Node Role Differentiation

When deploying to a secondary node, do not blindly duplicate cron jobs from the primary node:
- **Primary node:** Runs scheduled reports (daily AI research reporter, briefings)
- **Secondary node:** Runs research on-demand, typically via PMOrg work assignment

Copy the reporter scripts (for on-demand use), but disable or omit cron jobs
that duplicate the primary node's scheduled work unless the secondary node has
a distinct research beat.

## Source Files (Original Locations)

| Package Path | Source Location |
|---|---|
| `schema.sql` | `~/.hermes/research_council/schema.sql` |
| `ai_research_schema.sql` | `~/.hermes/research_council/ai_research_schema.sql` |
| `skills/` | `~/.hermes/skills/research-council-architecture/` |
| `agents/*.py` | `~/.hermes/research_council/agents/*.py` |

## License

Part of the Hermes Agent ecosystem. Internal tooling.