---
type: Skill

name: research-council-architecture
description: Multi-agent Research Council system for comprehensive topic investigation with validated sources and synthesized reporting
category: devops
version: 1.1.3
tags: [research, multi-agent, council, orchestration, validation]
---

# Research Council Architecture

A multi-agent system for comprehensive research that investigates topics from multiple angles, validates sources, distinguishes consensus from isolated claims, and delivers actionable insights.

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                       Research Council                          │
│                     (Ephemeral Agent Model)                     │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  User Query                                                     │
│      │                                                          │
│      ▼                                                          │
│  ┌──────────────┐  Spawns, runs, terminates  ┌───────────────┐ │
│  │   Planner    │◀──────────────────────────▶│  Sub-Agents   │ │
│  │  (Main Task) │  delegate_task(tasks=[])   │  (Parallel)   │ │
│  └──────────────┘                            └───────────────┘ │
│         │                                │                      │
│         │                                │ On-demand spawn      │
│         │                                │ No background procs  │
│         ▼                                ▼                      │
│  ┌──────────────────┐           ┌──────────────────┐           │
│  │   Synthesize     │◀─────────│  Agent Findings  │           │
│  │   + Score        │           │   (SQLite)       │           │
│  └──────────────────┘           └──────────────────┘           │
│         │                                                      │
│         ▼                                                      │
│  ┌──────────────────┐                                          │
│  │  Report + Score  │                                          │
│  └──────────────────┘                                          │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
                    ┌───────────────────┐
                    │   SQLite Backend  │
                    │   research.db     │
                    └───────────────────┘
```

## Ephemeral Agent Model

Unlike Security/Operations Councils (which run continuous Sentinel daemons), Research Council uses **ephemeral on-demand agents**:

| Aspect | Security Council | Research Council |
|--------|-----------------|------------------|
| **Runtime** | Persistent (Sentinel daemon) | Ephemeral (spawn on query) |
| **Memory** | Continuous 50MB background | Zero when idle |
| **Activation** | Event-driven | Query-driven |
| **Lifecycle** | `systemd --user` service | `delegate_task()` calls |
| **Parallelism** | N/A | Up to 3 agents simultaneously |

**Rationale:** Research is inherently bursty (queries on-demand, not continuous monitoring). Ephemeral agents consume resources only during active research, making this feasible for RPi5 16GB shared with other councils.

### Resource Impact (Estimated)

| Phase | RAM | CPU | Duration |
|-------|-----|-----|----------|
| Planner (analysis) | 30MB | 5% | 10s |
| 3 Agents parallel | 150MB | 40% | 1-3 min |
| Synthesis | 50MB | 20% | 30s |
| **Total per query** | **~200MB peak** | **~40% peak** | **2-4 min** |
| **Idle** | **0MB** | **0%** | **N/A** |

Zero baseline overhead when not researching.

## Tag Format: RES-XXX

All research queries are tracked with unique IDs:
- RES-001, RES-002, RES-003, etc.
- Tracked in `research_queries` table
- Findings logged to `research_findings` table
- Reports saved as `RES-XXX_title_YYYYMMDD.md`

## Specialized Agents

| Agent | Focus Area | Key Sources |
|-------|------------|-------------|
| **News and Trend Analyst** | Current events, story prevalence | News outlets, wire services, industry reports |
| **Social Media Intelligence** | Sentiment, trends, authenticity | Twitter/X, Reddit, LinkedIn, TikTok |
| **Sports Researcher** | Team stats, injuries, game analysis | ESPN, The Athletic, team feeds, fan communities |
| **Fantasy Football Researcher** | Player intel, matchup analysis, draft strategy | Injury reports, snap counts, Vegas lines |
| **Technical Architecture** | Patterns, frameworks, implementations | Documentation, GitHub, technical blogs |
| **Academic and Deep Dive** | Scholarly sources, theories | arXiv, PubMed, Google Scholar, journals |
| **Fact Checker** | Cross-validation, consensus | Multiple authoritative sources |
| **Legal Specialist** | Statutes, case law, compliance | Government databases, court records |
| **Medical Specialist** | Clinical research, treatments | PubMed, FDA, WHO, ClinicalTrials.gov |
| **Travel Researcher** | Flights, hotels, events, seasonal intel | Google Flights/Hotels, event calendars |
- **General Researcher** | Open-ended, exploratory | Varied based on topic |

## Legal Research Workflow (PROJ-2026-07-24-0001 Pattern)

When performing foundational legal research for a new platform or service:
1. **Define Jurisdictional Pillars:** US Federal (Section 230), US State (CCPA), EU (DSA/GDPR), and UK (OSA).
2. **Evaluate Liability Safe Harbors:** Specifically the "Editorial vs. Evaluative" distinction for algorithmic systems (see *Roommates.com*).
3. **Data Privacy Mapping:** Map location/identity data collection to specific GDPR/CCPA articles and lawful bases.
4. **B2B Licensing Analysis:** Determine if data licensing constitutes a "sale" under CCPA or requires a DPA under GDPR.
5. **Entity Alignment:** Match corporate structure (C-Corp vs PBC vs LLC) to funding and mission requirements.

See [`references/legal-framework-research-pattern.md`](references/legal-framework-research-pattern.md) for jurisdictional specifics and risk matrices.

## Database Schema

### research_queries — Central query registry
```sql
- query_id (RES-001, RES-002, etc.)
- title, description, topic_category
- status (pending|researching|validating|completed|cancelled)
- priority (critical|high|medium|low)
- assigned_agents (JSON array)
- created_at, started_at, completed_at
- final_report_path
```

### research_findings — Individual agent findings
```sql
- finding_id (auto-increment)
- query_id, agent_type
- source_url, source_title, source_credibility (high|medium|low)
- finding_summary, finding_details
- consensus_status (confirmed|disputed|consensus|isolated)
- verified_against (JSON array of finding IDs)
- collected_at
```

### research_reports — Final aggregated reports
```sql
- report_id, query_id, report_title
- report_summary, report_path
- key_findings, consensus_points, disputed_points (JSON)
- confidence_score (0.0 to 1.0)
- generated_at, reviewed_by
```

### source_credibility — Pre-rated domains
```sql
- domain (primary key)
- source_type (academic_journal|news_outlet|government|technical|...)
- credibility_rating (high|medium|low)
- bias_assessment (left|center|right|technical|unknown)
- last_assessed
```

## Source Requirements

Every finding must meet minimum standards:

| Agent Type | Min Sources | Min Credibility |
|------------|-------------|-----------------|
| News Analyst | 3 | Medium |
| Social Media | 5 | Low (assessed differently) |
| Technical | 3 | Medium |
| Academic | 3 | High |
| Fact Checker | 2 | High |
| Legal | 2 | High |
| Medical | 3 | High |
| General | 3 | Medium |

## Content Scoring Framework (v0.1)

Initial scoring algorithm ready for future enhancement. Current implementation calculates confidence; future versions will add multi-factor content quality scoring.

### Score Dimensions (Extensible)

| Dimension | Weight | Current | Future |
|-----------|--------|---------|--------|
| **Source Quality** | 25% | Domain credibility check | ML-based authority ranking |
| **Cross-Validation** | 25% | Manual consensus tracking | Automated claim matching |
| **Recency** | 15% | Publication date | Freshness vs. evergreen scoring |
| **Depth** | 15% | Source count | Analysis granularity |
| **Bias Balance** | 10% | Domain reputation | Cross-spectrum coverage |
| **Citation Quality** | 10% | N/A | Backlink graph analysis |

### Current Confidence Calculation

```python
confidence = (
    (high_cred_findings / total) * 0.35 +      # Quality
    (consensus_count / total) * 0.35 +          # Agreement
    min(total_findings / 10, 1.0) * 0.15 +      # Volume
    (verified_count / total) * 0.15             # Cross-validation
)
```

### Future Integration Points

The database schema includes `metadata` JSON fields for score storage:

```sql
-- research_queries.metadata
{
  "scoring_version": "1.0",
  "content_score": 0.78,
  "score_breakdown": {
    "source_quality": 0.85,
    "cross_validation": 0.70,
    "recency": 0.80,
    "depth": 0.75
  }
}
```

Scoring will be extensible via plugin architecture. Agents can add scoring modules without changing core logic.

## Consensus Status Labels

- **Consensus**: 3+ independent sources agree
- **Confirmed**: 1-2 high-credibility sources
- **Disputed**: Sources actively disagree
- **Isolated**: Single source or low credibility

## Using the Research Council

### From Main Hermes Agent

```python
# Create a research query
delegate_task(
    goal="Research the latest AI model releases in 2025 suitable for local deployment",
    context={
        "research_mode": True,
        "topic_category": "tech",
        "priority": "high",
        "required_sources": 5
    },
    skills=['research-council-planner']
)
```

### Agent Selection Logic

The Planner automatically selects agents based on keywords in the research topic:

- "news", "trending", "latest" → News Analyst
- "sentiment", "twitter", "reddit" → Social Media
- "architecture", "framework", "code" → Technical
- "study", "research", "paper" → Academic
- "law", "regulation", "compliance" → Legal
- "medical", "treatment", "FDA" → Medical
- High-stakes topics → Automatically includes Fact Checker

### Query Lifecycle (Pre-Delegation)

Before launching a `delegate_task` for research, register the query in `research.db`:

```sql
INSERT INTO research_queries
  (query_id, title, description, topic_category, status, priority, requested_by, assigned_agents, metadata)
VALUES
  ('RES-XXX', 'Title', 'Description', 'tech', 'researching', 'medium', 'chad',
   '["technical", "general"]', '{"park_id": "PARK-YYYY-DD-MM-XXXX"}');
```

After the subagent completes and the report file is written, update the query:

```sql
UPDATE research_queries
SET status='completed', completed_at=CURRENT_TIMESTAMP,
    final_report_path='~/.hermes/research_council/reports/RES-XXX_title_YYYYMMDD.md'
WHERE query_id='RES-XXX';
```

If linking from a parking lot item, also update the PARK item's frontmatter: `status: "Researching"`, `research_query: "RES-XXX"`, `stage: 3`.

### Subagent Timeout: Incremental Writing Pattern (CRITICAL)

`delegate_task` subagents have a **600-second (10-minute) timeout**. Web research with 6+ questions and multiple API calls per question will frequently exceed this limit.

**The problem:** If a subagent does all research first and writes the report at the end, a timeout means **total data loss** — 20+ API calls of research with zero output on disk.

**The fix — instruct subagents to write incrementally:**

When constructing the `delegate_task` goal for research, include this instruction block:

```
CRITICAL: You have a 10-minute timeout. Work efficiently. Write the report file 
FIRST as you go — do not wait until the end. Write partial findings to the report 
file after each research question. Use write_file to create the file after your 
first finding, then use patch to append each subsequent section.
```

**Observed results (2026-06-24):**
- Without incremental writing: subagent did 26 API calls, wrote nothing, timed out — complete loss
- With incremental writing: subagent did 14 API calls, wrote report incrementally via write_file + patch, completed in 286s

**When to use:** Any research delegation with >3 questions, web fetches, or multi-step analysis. For simple single-question lookups, the pattern is unnecessary overhead.

**Parallel delegation:** Multiple research subagents can be launched simultaneously via separate `delegate_task` calls. Each runs independently with its own 600s timer. Check all results after both return — one may timeout while the other succeeds.

### Post-Timeout Recovery

If a subagent times out:
1. Check for partial output — `ls -la ~/.hermes/research_council/reports/RES-*` and `sqlite3 research.db "SELECT * FROM research_findings WHERE query_id='RES-XXX';"`
2. If a report file exists but is incomplete, relaunch with instructions to complete only the missing sections
3. If no report exists, relaunch with the incremental writing pattern above and a tighter scope (fewer questions or more focused research per question)

### Report Structure

Generated reports include:
1. **Executive Summary** — 2-3 sentence overview
2. **Research Methodology** — Agents consulted, source distribution
3. **Key Findings** — Grouped by consensus status
4. **Source Assessment** — Credibility and bias notes
5. **Limitations** — Acknowledged constraints
6. **Recommendations** — Next steps based on confidence

## Integration with Other Councils

### Security Council Integration
- Research Council finds CVE details, mitigation strategies
- Security Council uses findings for prioritization

### Operations Council Integration
- Research Council investigates best practices
- Operations Council implements recommendations

## Confidence Scoring

Reports include a confidence score (0-100%):

```python
# Calculation factors
high_cred_findings = count(source_credibility == 'high')
consensus_count = count(consensus_status == 'consensus')
total_findings = count(all)

confidence = (
    (high_cred_findings / total) * 0.35 +  # Quality weight
    (consensus_count / total) * 0.35 +      # Agreement weight
    min(total / 10, 1.0) * 0.15 +           # Volume bonus
    (verified_count / total) * 0.15         # Cross-validation
)
```

| Score | Interpretation |
|-------|----------------|
| 80-100% | High confidence — well-supported by multiple credible sources |
| 50-79% | Moderate confidence — key findings reliable, gaps remain |
| <50% | Low confidence — consider additional research |

## File Locations

```
~/.hermes/research_council/
├── schema.sql              # Database schema
├── planner.py              # Coordinator agent ( loaded as skill)
├── research.db             # SQLite database
├── queries/                # Query specifications (JSON)
├── reports/                # Generated markdown reports
├── logs/                   # Activity logs
└── state/                  # Runtime state
```

## Skills Available

- **research-council-planner** — Load when coordinating research
- **research-council-researcher** — Load when acting as specialist agent

## Example Queries

| Query | Agents Selected | Confidence |
|-------|-----------------|------------|
| "Best open source LLMs for coding 2025" | Technical, Academic | High |
| "Public opinion on new AI regulations" | News, Social Media, Legal | Moderate |
| "COVID vaccine side effects latest" | Medical, Fact Checker | High |
| "New SEC crypto compliance requirements" | Legal, News | High |
| "Is Python 4.0 coming soon?" | Technical, Social Media | Moderate |
| "Bears vs Packers injury report" | Sports, News | High |
| "Fantasy football week 5 start sit advice" | Fantasy Football, Sports | High |
| "Flights to Tokyo in April" | Travel, Social Media | Moderate |

## Personalization Integration

Agents accept `user_preferences` in context to weight results:

```python
user_preferences = {
    "sports": {
        "favorite_teams": ["Chicago Bears", "Chicago Bulls", "Chicago Cubs", "Chicago Blackhawks"],
        "combat_sports": ["UFC", "One FC", "PFL", "RAF", "WNO"]
    },
    "travel": {
        "departure_locations": ["Arlington TX", "Carbondale IL"]
    },
    "fantasy": {
        "roster": {"qb": [], "rb": [], "wr": [], "te": []}
    }
}
```

Sports agent uses this to weight stories (+2 for favorites). Travel agent checks both departure locations when flight research requested.

## Source Evaluation Workflow

When a user asks to evaluate an external source (dataset, database, API, publication) for potential inclusion as a Research Council reference source:

### Step 1: Gather Source Metadata

Before delegating to agents, collect the source's own documentation:
- Fetch the source URL (dataset card, README, about page, API docs)
- Extract: stated purpose, scale/coverage, methodology, license, author/affiliation, publication date
- Note any self-disclosed limitations

### Step 2: Dual-Agent Delegation

Delegate to two agents in parallel via `delegate_task()`:

1. **Domain Specialist** (the agent whose territory the source covers — Legal Specialist for legal sources, Medical for medical, etc.):
   - Rate source credibility (High/Medium/Low) against the council's source requirements table
   - Assess coverage scope and gaps
   - Identify accuracy risks (OCR, model-labeling, stale data, etc.)
   - Evaluate license implications for council use
   - Recommend: approve / conditionally approve / reject, with caveats

2. **Fact Checker** (always included, regardless of domain):
   - Independently verify key claims (scale figures, author credentials, methodology, license)
   - Check if the source is actually accessible/available
   - Search for independent third-party reviews, critiques, or discussions
   - Flag any overstatements in how the source was described (social media claims vs. reality)

### Step 3: Synthesize and Present

Combine both agents' findings into a single evaluation:
- Source overview (what it is, who made it, how)
- Domain specialist verdict (credibility rating + caveats)
- Fact checker verdict (claim verification results)
- Overall recommendation (conditional approval with caveats, or rejection)

### Step 4: Wiki Integration

On user approval, add the source to the wiki:

- **Location:** `~/.hermes/memory/research/entities/researchers/<agent_type>.md` under a `## Reference Sources` section
- **Update frontmatter:** bump `updated` date, add `reference-sources` tag
- **Entry structure:**
  - Source name, URL, paper/citation
  - Scale and coverage (with explicit scope limitations)
  - Methodology (how data was collected/processed)
  - Schema/fields (for datasets)
  - Credibility rating and license
  - Evaluation metadata (which agents evaluated, date)
  - Usage guidelines (use for / do NOT use as / always verify against)
  - Related links (paper, discussions, derivative projects)
- **Also update** `~/.hermes/memory/research/index.md` if adding a new researcher agent page to the index

### Pitfalls

- **Tweet/social media overstatement:** Social media posts routinely overstate dataset coverage ("every law in America" when it's actually 2,309 of 3,144 counties). The Fact Checker agent exists to catch this — always include it.
- **Preprint ≠ peer-reviewed:** arXiv papers are not peer-reviewed. Note this in credibility assessments. A preprint from credible academic authors is Medium, not High.
- **License scope:** CC-BY-NC-4.0 means non-commercial only. If there is any commercial intent in the platform, flag it explicitly and recommend seeking separate licensing.
- **Model-assigned labels:** Datasets with ML-generated labels (not human-validated) must carry a label caveat in the wiki entry. Labels are search/filter aids, not authoritative classifications.
- **Snapshot datasets:** Point-in-time datasets with no update cadence need a recency-check caveat. Always advise verifying against the primary source.

### Reference File

See [`references/source-evaluation-example-locus-v1.md`](references/source-evaluation-example-locus-v1.md) for a complete worked example of this workflow (LOCUS-v1 legal dataset evaluation, 2026-06-23).

## Best Practices

1. **Always verify critical claims** — Use Fact Checker for high-stakes decisions
2. **Check source credibility** — Prefer high-rated sources when available
3. **Note consensus gaps** — What's unknown is as important as what's known
4. **Consider bias** — Every source has perspective; note it when relevant
5. **Re-verify older research** — Check publication dates for time-sensitive topics
6. **Document reference sources in the wiki** — Evaluated sources go under the relevant researcher agent's page with caveats (see Source Evaluation Workflow above)

## Memory Management for RPi5

The built-in memory system has ~2,200 character limits. For detailed user personas (sports teams, travel preferences, hobby lists), use a dedicated JSON profile file:

```
~/.hermes/user_profile.json  # Comprehensive persona/interests
```

**Pattern:**
- Keep critical operational facts in built-in memory (auto-loaded)
- Store detailed persona/interests in JSON (reference when needed)
- Planner loads `user_preferences` from JSON before delegating

This avoids memory pressure while preserving personalization.

## Parallel Wave Deployment Pattern

For building multi-module Research Council enhancements, use **parallel wave deployment**:

### Wave Structure

```
WAVE 1 (Parallel, 3-4 modules):
├── Module A → Sub-agent 1
├── Module B → Sub-agent 2
├── Module C → Sub-agent 3
└── Module D → Sub-agent 4 (optional)

WAVE 2 (Integration):
├── Fix import chains
├── Normalize type hints
├── Create unified orchestrator
└── Add graceful fallbacks

WAVE 3 (Deployment):
├── Test full pipeline
├── Update cron jobs
├── Document completion
```

**delegate_task pattern:**
```python
delegate_task(
    tasks=[
        {"goal": "Build module A...", "toolsets": ["terminal", "file"]},
        {"goal": "Build module B...", "toolsets": ["terminal", "file"]},
        {"goal": "Build module C...", "toolsets": ["terminal", "file"]}
    ]
)
```

### Critical Implementation Lessons

**1. Import Chain Refactoring**
- Start with standalone utility functions at module top-level
- Avoid circular dependencies between modules
- Use `try/except ImportError` for graceful degradation
- Patch type hints to use `Any` when classes aren't importable cross-module

**2. Graceful Degradation**
```python
try:
    from module_a import FeatureA
    feature_a_available = True
except ImportError:
    feature_a_available = False

# In initialization
def _init_optional_features(self):
    self.feature_a = None
    if feature_a_available:
        self.feature_a = FeatureA()
```

**3. Type Hint Normalization**
When using modules that import each other, avoid forward reference issues:
```python
# Instead of:
def method(self) -> List[SpecificClass]:  # NameError if not imported

# Use:
from typing import Any
def method(self) -> List[Any]:  # Works regardless of import order
```

**4. Phase-Based Enhancement**
- Phase 1: Basic functionality (already works)
- Phase 2: Optional enhancements (can fail gracefully)
- Phase 3: Advanced features (builds on Phase 2)

Each phase adds `enable_phaseX` parameter with default True, falls back to Phase 1 if Phase 2 fails.

## File Organization Pattern

```
~/.hermes/research_council/agents/
├── ai_research_specialist.py      # Main orchestrator
├── daily_intel_collector.py       # Base module
├── weekly_deep_dive.py            # Base module
└── enhancements/                  # Phase 2+ modules
    ├── __init__.py               # Re-exports all enhancements
    ├── skill_development_tracker.py
    ├── social_media_intelligence.py
    ├── advanced_newsletter_parser.py
    └── brainstorm_analyzer.py
```

## Multi-Node Deployment

When a second Hermes instance (e.g. Hermes-SI) needs its own local Research Council
to avoid cross-node delegation latency, deploy a mirror.

### Why Mirror vs. Delegate

Cross-node delegation (Dallas → SI) adds SSH/network latency, requires both nodes
to be awake, and serializes work that could run locally. A local Research Council
on the receiving node lets it handle research requests autonomously.

### Node Role Differentiation (Design Principle)

When deploying Research Council to a secondary node, **do not blindly duplicate
cron jobs from the primary node.** Each node should have a distinct role:

- **Primary node (Dallas):** Runs daily AI research reporter, daily briefings,
  PMOrg briefings. Delivers to Ops-Dallas for centralized ops notifications.
- **Secondary node (SI):** Runs research only when assigned work via PMOrg.
  Cron delivery goes to Agent-Lab-Chat for multi-agent visibility (both bots +
  user see results), NOT to Ops-Dallas (which is for the primary node's ops
  notifications).

Copying the AI research reporter cron to a secondary node and enabling it
duplicates effort and produces redundant reports. The reporter *script* should
be copied (so the secondary node can run it on-demand if needed), but the *cron
job* should be disabled or omitted unless the secondary node has a distinct
research beat the primary doesn't cover.

### What to Copy vs. What Stays Node-Local

| Copy to new node | Stays node-local |
|---|---|
| `schema.sql` | `research.db` (existing query history) |
| `ai_research_schema.sql` | `ai_intel.db` (existing intel findings) |
| `research-council-architecture` skill | Reports (RES-XXX files) |
| Agent scripts (`planner.py`, specialists) | PMOrg integration configs |
| Source credibility seed data | Cron job IDs (each node has its own) |
| `user_profile.json` (user data, not node-specific) | Daily briefing scripts (unless secondary node needs its own) |
| Research sub-skills (arxiv, blogwatcher, etc.) | Node-specific wiki content |

### Deployment Checklist

See [`references/multi-node-deployment.md`](references/multi-node-deployment.md) for
the full step-by-step checklist, including platform toolset requirements, API key
verification, schema sync methods for existing installations, agent script
sanitization, and validation queries discovered during the Hermes-SI deployment.

### Critical Pitfall: Telegram Platform Toolsets

A fresh Hermes install often has `platform_toolsets.telegram` set to only
`[hermes-telegram]` (the adapter itself). This means the node can receive messages
but **cannot do research work** — it lacks `web`, `delegation`, `file`, `terminal`,
and other toolsets needed by research agents.

Before attempting research on a new node via Telegram, verify and extend the
platform toolset list. **However, don't assume missing — verify first.** Some
partially-configured nodes already have the full toolset. See the deployment
reference for the exact config diff.

### Critical Pitfall: Hardcoded Paths in Agent Scripts

When copying agent scripts between nodes, scan for hardcoded `/home/<user>/` paths
and node-specific strings (e.g., "Hermes Dallas" in report headers). Sanitize all
of these after copying. See the deployment reference for the known list of files
and their fixes.

## Next Steps

1. Test with sample queries to validate agent selection
2. Tune source credibility ratings based on experience
3. Add more pre-rated domains as research expands
4. Implement automated re-research for stale queries
5. Extend with skill tracking for Research Council agent usage patterns


## Absorbed Subskills

The following narrower skills have been consolidated into this umbrella. Their full bodies are preserved as reference files in `references/`.

### Planner Agent

Original skill: `research-council-planner` → archived. See [`references/research-council-planner.md`](references/research-council-planner.md) for the complete original SKILL.md body.

### Specialist Researcher Agents

Original skill: `research-council-researcher` → archived. See [`references/research-council-researcher.md`](references/research-council-researcher.md) for the complete original SKILL.md body.

### Shopping & Product Research

Original skill: `research-council-shopping` → archived. See [`references/research-council-shopping.md`](references/research-council-shopping.md) for the complete original SKILL.md body.

### AI Agent Builder Integration

Original skill: `research/research-council-ai-agent-builder` → archived. See [`references/research-research-council-ai-agent-builder.md`](references/research-research-council-ai-agent-builder.md) for the complete original SKILL.md body.

### Shopping Research (alt location)

Original skill: `research/research-council-shopping` → archived. See [`references/research-research-council-shopping.md`](references/research-research-council-shopping.md) for the complete original SKILL.md body.
