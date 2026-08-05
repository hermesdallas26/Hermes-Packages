---
type: Reference
name: multi-node-deployment
title: Multi-Node Research Council Deployment
description: Step-by-step checklist for deploying a Research Council mirror to a second Hermes instance
tags: [research, multi-node, deployment, hermes-si]
---

# Multi-Node Research Council Deployment

Discovered during Hermes-SI Research Council deployment (2026-07-01, updated 2026-07-05).

## Prerequisites on the Target Node

| Requirement | How to Verify | Fix if Missing |
|---|---|---|
| SSH access from Dallas | `ssh <alias> hostname` | Configure SSH alias + key |
| Hermes Agent installed | `ssh <alias> "hermes --version"` | Run install script |
| OpenRouter API key | `ssh <alias> "grep -i OPENROUTER ~/.hermes/.env"` | Copy from Dallas `.env` |
| Tavily API key | `ssh <alias> "grep -i TAVILY ~/.hermes/.env"` | Copy from Dallas `.env` |
| NewsAPI key | `ssh <alias> "grep -i NEWSAPI ~/.hermes/.env"` | Copy from Dallas `.env` |
| sqlite3 | `ssh <alias> "sqlite3 --version"` | `sudo apt install sqlite3` |
| Python requests | `ssh <alias> "python3 -c 'import requests'"` | `pip install requests` |
| Python yaml | `ssh <alias> "python3 -c 'import yaml'"` | `pip install pyyaml` |
| Gateway running | `ssh <alias> "systemctl --user is-active hermes-gateway"` | `hermes gateway start` |

### API Key Location Quirk

On some nodes, the OpenRouter API key lives in `config.yaml` (as `model.api_key`)
rather than in `.env` (as `OPENROUTER_API_KEY`). Both work for model calls, but
cron jobs and scripts that read from env will fail silently if the key isn't in `.env`.

**Fix:** Ensure `OPENROUTER_API_KEY` is set in `~/.hermes/.env` on the target node.

### Research API Keys (Beyond OpenRouter)

Research scripts require additional API keys beyond OpenRouter. These are shared
service keys, not node-specific:

- `TAVILY_API_KEY` — primary search for AI research reporter
- `NEWSAPI_KEY` — secondary search fallback

Copy both to the target node's `~/.hermes/.env`.

### chattr +i Blocker

The target node's `.env` may have the immutable flag set (`chattr +i`), preventing
any writes including API key additions. Check with `lsattr ~/.hermes/.env`. If set:

```bash
ssh <alias> "sudo chattr -i ~/.hermes/.env"
```

### SSH Timeout with Sudo

`sudo` commands over SSH can hang indefinitely waiting for a password prompt that
never appears in the non-interactive session. Use short timeouts and run sudo
commands as separate SSH calls:

```bash
ssh -o ConnectTimeout=5 -o ServerAliveInterval=3 <alias> "sudo chattr -i ~/.hermes/.env"
```

If a sudo command times out, it likely succeeded but the SSH session hung on the
sudo prompt. Verify with a follow-up non-sudo command.

## Step 1: Create Directory Structure

```bash
ssh <alias> 'mkdir -p ~/.hermes/research_council/{reports,queries,logs,state,agents}'
```

## Step 2: Sync Database Schema

### For Fresh Installs (no existing research.db)

```bash
# From source node:
scp ~/.hermes/research_council/schema.sql <alias>:~/.hermes/research_council/
scp ~/.hermes/research_council/ai_research_schema.sql <alias>:~/.hermes/research_council/
ssh <alias> '
  sqlite3 ~/.hermes/research_council/research.db < ~/.hermes/research_council/schema.sql
  sqlite3 ~/.hermes/research_council/ai_intel.db < ~/.hermes/research_council/ai_research_schema.sql
'
```

### For Existing Installations (partial schema — table count mismatch)

When the target node already has some tables but is missing others (e.g., 20 tables
vs source's 38), dump the full schema from the source and pipe it to the target.
Existing tables will throw "already exists" parse errors — **this is expected and
safe**. New tables and views will be created successfully.

```bash
# Dump full schema from source node
sqlite3 ~/.hermes/research_council/research.db ".schema" > /tmp/research_schema.sql

# Transfer and apply to target
scp /tmp/research_schema.sql <alias>:/tmp/
ssh <alias> 'sqlite3 ~/.hermes/research_council/research.db < /tmp/research_schema.sql 2>&1 | grep -v "already exists" || true'
```

Verify table count matches source:
```bash
ssh <alias> 'sqlite3 ~/.hermes/research_council/research.db ".tables" | tr " " "\n" | grep -v "^$" | wc -l'
```

### Schema Sync for ai_intel.db (if needed)

Same approach — dump `.schema` from source and pipe to target's `ai_intel.db`.

## Step 3: Sync Agent Registry

The agent registry may be incomplete on the target node. Compare agent counts
between source and target, then add missing agents via SQL.

```bash
# Check source agent count (should be 12)
sqlite3 ~/.hermes/research_council/research.db "SELECT COUNT(*) FROM agent_registry;"

# Check target agent count
ssh <alias> 'sqlite3 ~/.hermes/research_council/research.db "SELECT COUNT(*) FROM agent_registry;"'
```

If target is missing agents, add them:
```sql
INSERT OR IGNORE INTO agent_registry (agent_type, agent_name, description, capabilities, is_active)
VALUES
('sports', 'Sports Researcher', 'Tracks team standings, player stats, injury reports, and fan sentiment for specified teams and leagues', '["sports","nfl","nba","mlb","nhl","mma","ufc","entertainment","general"]', 1),
('fantasy_football', 'Fantasy Football Researcher', 'Player intelligence hub for fantasy football - injury reports, matchup analysis, draft strategy', '["fantasy_sports","nfl","football","sports","general"]', 1),
('travel', 'Travel Researcher', 'Monitors flight prices, hotels, events, weather, and local intel for travel planning', '["travel","flights","hotels","events","weather","general"]', 1);
```

Full agent list (12 agents): news_analyst, social_media, technical, academic,
fact_checker, legal, medical, general, sports, fantasy_football, travel,
ai_research_specialist.

## Step 4: Install the Research Council Skill

The skill must exist on the target node so the agent loads it when research work arrives.

```bash
scp -r ~/.hermes/skills/research-council-architecture <alias>:~/.hermes/skills/
```

Verify:
```bash
ssh <alias> 'ls ~/.hermes/skills/research-council-architecture/SKILL.md'
```

## Step 5: Verify Platform Toolsets

**Check first — don't assume missing.** Some nodes already have full toolsets from
initial setup. The original "CRITICAL" warning about fresh installs having only
`[hermes-telegram]` is valid for truly fresh installs, but partially-configured
nodes may already have the full set.

```bash
ssh <alias> 'grep -A20 "platform_toolsets:" ~/.hermes/config.yaml'
```

If telegram is missing research-capable toolsets, add them:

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

Apply via `hermes config edit` or direct YAML patch, then restart the gateway:
```bash
ssh <alias> 'systemctl --user restart hermes-gateway'
```

## Step 6: Copy Agent Scripts + Planner

### Transfer Method: tar Archive (Preferred)

`scp` of many individual files can timeout over slow links. Use tar:

```bash
# On source node:
cd ~/.hermes/research_council
tar czf /tmp/research_agents.tar.gz \
  --exclude='__pycache__' --exclude='test_*' --exclude='debug_*' \
  agents/ planner.py
scp /tmp/research_agents.tar.gz <alias>:/tmp/

# On target node:
ssh <alias> 'cd ~/.hermes/research_council && tar xzf /tmp/research_agents.tar.gz'
```

### CRITICAL: Sanitize Node-Specific References

Agent scripts copied from the source node may contain hardcoded paths and
node-specific strings. **After copying, scan and fix all of these.**

```bash
# Check for hardcoded /home/<user> paths
ssh <alias> 'grep -rn "/home/cleonard23" ~/.hermes/research_council/agents/ 2>/dev/null'

# Check for source node name in report headers
ssh <alias> 'grep -rn -i "hermes dallas\|hermes-dallas" ~/.hermes/research_council/agents/ 2>/dev/null'
```

Known files that need sanitization (as of 2026-07-05):

| File | Issue | Fix |
|---|---|---|
| `ai_research_specialist.py` | "Hermes Dallas" in report header | `sed -i 's/Hermes Dallas/Hermes SI/'` |
| `daily_intel_collector.py` | Hardcoded `/home/<user>/.hermes/...` default param | Replace with `str(Path.home() / ".hermes" / ...)` |
| `advanced_newsletter_parser.py` | Same hardcoded path | Same fix |
| `process_newsletters_now.py` | Hardcoded `sys.path.insert` path | Replace with `os.path.expanduser('~/.hermes/...')` |

Most scripts already use `HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))`
which resolves correctly on any node. Only the files above have hardcoded paths.

### Also Copy: Reporter Script

If the node will run its own daily AI intel reports, also copy the reporter script:

```bash
scp ~/.hermes/scripts/ai_research_reporter_v2.py <alias>:~/.hermes/scripts/
```

## Step 7: Set Up Cron

### Method A: Via Hermes CLI (if you have shell access on the target node)

```bash
hermes cron create \
  --name "ai-research-reporter" \
  --schedule "0 12 * * *" \
  --model "google/gemini-3-flash-preview" \
  --deliver "telegram:<chat-id>"
```

### Method B: Direct jobs.json Edit (when working over SSH from source node)

When you can't run `hermes cron create` on the target node directly, write to
its `~/.hermes/cron/jobs.json` via SSH + Python:

```python
import json, os, uuid

jobs_path = os.path.expanduser("~/.hermes/cron/jobs.json")
with open(jobs_path) as f:
    data = json.load(f)

new_job = {
    "id": uuid.uuid4().hex[:12],
    "name": "ai-research-reporter",
    "description": "Daily AI industry intelligence report",
    "enabled": True,
    "schedule": {"kind": "cron", "expr": "0 12 * * *", "display": "0 12 * * *"},
    "prompt": "Run the AI Research Reporter v2...\nCommand:\ncd ~/.hermes && ~/.hermes/hermes-agent/venv/bin/python scripts/ai_research_reporter_v2.py 2>&1 | tee -a ~/.hermes/logs/ai_research.log",
    "model": "google/gemini-3-flash-preview",
    "deliver": "telegram:-5484202803",
    "script": None,
    "skills": [],
    "enabled_toolsets": ["terminal", "file", "web"],
    "no_agent": False
}
data["jobs"].append(new_job)
with open(jobs_path, "w") as f:
    json.dump(data, f, indent=2)
```

**Delivery target for secondary nodes:**
- `telegram:-5392135843` — Agent-Lab-Chat (preferred for secondary nodes —
  multi-agent visibility: both bots + user see results)
- `telegram:-5484202803` — Ops-Dallas (for the primary node's own cron notifications)
- Same node's DM (keeps reports isolated)

**Design principle:** Do NOT enable the same cron job on both nodes. The
secondary node should run research only when assigned work via PMOrg, not on
an autonomous schedule that duplicates the primary's effort. Copy the reporter
script (for on-demand use) but disable the cron job on secondary nodes.

**Gateway restart required** after direct jobs.json edit:
```bash
ssh <alias> 'systemctl --user restart hermes-gateway'
```

## Step 8: Validation

| Check | Command | Pass Criteria |
|---|---|---|
| Database tables | `sqlite3 ~/.hermes/research_council/research.db ".tables" \| wc -w` | >= 38 (matches source) |
| Agent registry | `sqlite3 ~/.hermes/research_council/research.db "SELECT COUNT(*) FROM agent_registry"` | 12 (all agents) |
| Sources seeded | `sqlite3 ~/.hermes/research_council/research.db "SELECT COUNT(*) FROM source_credibility"` | >= 19 |
| Skill installed | `ls ~/.hermes/skills/research-council-architecture/SKILL.md` | File exists |
| Agent scripts | `ls ~/.hermes/research_council/agents/*.py \| wc -l` | >= 14 (excluding tests) |
| Planner | `ls ~/.hermes/research_council/planner.py` | File exists |
| Reporter script | `ls ~/.hermes/scripts/ai_research_reporter_v2.py` | File exists |
| Platform toolsets | `grep -A20 "platform_toolsets:" ~/.hermes/config.yaml` | Telegram has web, delegation, file, terminal |
| API keys | `grep -cE 'OPENROUTER\|TAVILY\|NEWSAPI' ~/.hermes/.env` | >= 3 |
| No hardcoded paths | `grep -rn "/home/cleonard23" ~/.hermes/research_council/agents/` | No results |
| No source node refs | `grep -rn -i "hermes dallas" ~/.hermes/research_council/agents/` | No results |
| Gateway active | `systemctl --user is-active hermes-gateway` | active |
| Cron jobs | `cat ~/.hermes/cron/jobs.json` | ai-research-reporter present |

## What NOT to Copy

- **research.db data** — Each node builds its own query history (RES-XXX IDs)
- **ai_intel.db data** — Each node builds its own intel timeline
- **Reports** — Node-local; don't pollute with source node's history
- **PMorg configs** — Only the primary node connects to the PMOrg controller API
- **Cron job IDs** — Each node's scheduler is independent
- **Test/debug scripts** — `test_*.py`, `debug_*.py` are development artifacts, exclude from tar

## Post-Deployment: Remaining Components to Audit

After the Research Council is deployed, check whether the target node also needs:

- **Research sub-skills**: Copy from source `~/.hermes/skills/research/` — the
  following are needed for autonomous research (not just PMOrg-assigned tasks):
  - `hermes-memory-system`, `link-extraction-fallback-strategies`, `ml-paper-writing`,
    `multi-agent-model-routing`, `multi-wiki-memory-architecture`, `research-reporting`,
    `web-research-subagent-optimization`
  - Also top-level: `research-reporter-research-intel-workflow`
  - SI already had: `arxiv`, `blogwatcher`, `llm-wiki`, `polymarket`, `research-paper-writing`
- **User profile**: `~/.hermes/user_profile.json` — sports teams, travel prefs, etc.
  Used by planner for personalization. User data, not node-specific — safe to copy
  as-is. Verify by checking `Keys:` match between source and target after copy.
- **Wiki memory**: Researcher agent pages under `~/.hermes/memory/research/entities/researchers/`
  — needed if agents look up reference sources in the wiki. For multi-node wiki sync,
  see `remote-node-onboarding/references/wiki-sync-architecture.md` for the hybrid
  shared-core + node-local pattern (manifest-driven rsync push, node-local file protection).
- **Daily briefing scripts**: `daily_briefing.py` — only if the node should generate
  its own morning/evening briefings. Typically NOT needed on secondary nodes (the
  primary handles briefings). Do NOT duplicate.
- **Copied skills sanitization**: After copying skills from source, check for
  node-specific frontmatter (e.g., `node: hermes-dallas` in reference docs). These
  are informational/historical, not operational — safe to leave as-is.

## Resource Impact

Research Council uses ephemeral agents (zero baseline overhead). Peak per-query:
~200MB RAM, ~40% CPU, 2-4 min duration. Safe for RPi5 16GB with other council loads.

## Deployment Log

- **2026-07-01**: Initial deployment — directory structure, DB schema, skill install, source credibility seed
- **2026-07-05**: Full deployment — schema sync (20→45 tables), 3 missing agents added, 15 agent scripts + planner copied, hardcoded paths sanitized, API keys added, chattr +i removed, ai-research-reporter cron created then **disabled** (don't duplicate primary node's work). User profile + 8 missing research sub-skills installed. Cron delivery set to Agent-Lab-Chat for multi-agent visibility.
