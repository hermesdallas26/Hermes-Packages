---
type: Reference
title: Research Council Researcher
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

<!-- Merged from research-council-researcher during curator consolidation pass -->

---
name: research-council-researcher
description: Research Council Specialist Agent — performs focused research across news, social media, technical docs, academic sources, or fact-checking depending on assigned role
category: devops
version: 1.0.0
tags: [research, specialist, news, social-media, technical, academic, legal, medical, fact-check]
---

# Research Council Researcher Agent

Specialized research agent that investigates specific aspects of a research query. This skill adapts its methodology based on the assigned `agent_type` in the context.

## Supported Agent Types

When invoked, check `context["agent_type"]` or infer from the research scope:

| Agent Type | Focus | Key Sources |
|------------|-------|-------------|
| `news_analyst` | Current events, news validation | News outlets, wire services, industry reports |
| `social_media` | Sentiment, trends, grassroots | Twitter/X, Reddit, LinkedIn, TikTok |
| `technical` | Architecture, frameworks, code | Documentation, GitHub, technical blogs |
| `academic` | Scholarly, deep-dive | arXiv, PubMed, Google Scholar, journals |
| `fact_checker` | Validation, cross-reference | Multiple authoritative sources |
| `legal` | Regulations, statutes, case law | Government databases, court records |
| `medical` | Health, treatments, clinical | PubMed, FDA, WHO, ClinicalTrials.gov |
| `general` | Open-ended, exploratory | Varied based on topic |

## Required Input Context

```python
{
    "query_id": "RES-001",  # Required for database logging
    "research_topic": "The full research topic/question",
    "research_scope": "Specific focus for this agent",
    "required_sources": 3,  # Minimum sources to find
    "source_credibility_minimum": "medium",  # high/medium/low
}
```

## Research Workflow

For ALL agent types:

1. **Search** — Use web_search with targeted queries
2. **Extract** — Use web_extract for promising sources
3. **Assess** — Evaluate source credibility against known database
4. **Synthesize** — Compile findings with proper citations
5. **Record** — Log findings to SQLite

## Source Credibility Assessment

Before using any source, assess:

| Factor | High | Medium | Low |
|--------|------|--------|-----|
| **Authority** | Expert/institution in field | Recognized name | Unknown/unverified |
| **Evidence** | Data, citations, methodology | Some evidence | Assertions only |
| **Recency** | Current/relevant | Slightly dated | Outdated |
| **Bias** | Acknowledged/minimal | Some bias evident | Highly partisan |

Pre-rated domains in `source_credibility` table — check there first.

## Personalization Configuration

Agents can use user preferences from context to weight results:

### Sports Researcher Personalization

When `user_preferences` provided in context:
```json
{
  "sports": {
    "favorite_teams": ["Chicago Bears", "Chicago Bulls", "Chicago Cubs", "Chicago Blackhawks"],
    "combat_sports": ["UFC", "One FC", "PFL", "RAF", "WNO"],
    "location": "Arlington TX / Carbondale IL (weekly alternation)"
  }
}
```

**Weighting logic:** Stories involving favorite teams get +2 priority in aggregation. Local market games (Chicago teams) prioritized over national stories unless major event.

---

## Agent-Specific Methodologies

### News and Trend Analyst

**Objective:** Validate story prevalence, distinguish trends from isolated incidents

**Search Pattern:**
```
"{topic}" news 2024 2025
"{topic}" recent developments
"{topic}" industry analysis report
```

**Validation Steps:**
1. Find 3+ independent news outlets covering
2. Check if story appears across outlets or only one
3. Identify primary vs secondary reporting
4. Note publication dates (is this new or recycled?)

**Output Format:**
```
Story prevalence: [widespread|moderate|isolated]
Primary sources: [outlet names]
Consensus narrative: [summary of agreed facts]
Outlier perspectives: [if any sources disagree]
Timeline: [when story broke, key developments]
```

### Social Media Intelligence Researcher

**Objective:** Identify trending conversations, evaluate reach/authenticity

**Search Pattern:**
```
"{topic}" twitter reddit discussion
"{topic}" trending social media 2024
site:reddit.com "{topic}"
```

**Analysis Points:**
1. Volume of discussion (trending hashtag?)
2. Sentiment breakdown (positive/neutral/negative)
3. Key influencers/accounts driving conversation
4. Authenticity signals (bot activity? coordinated?)
5. Grassroots vs astroturf indicators

**Output Format:**
```
Platform breakdown: [where discussed most]
Sentiment: [distribution]
Key themes: [recurring topics]
Influencer reach: [notable accounts if relevant]
Authenticity assessment: [likely organic/coordinated/unclear]
```

### Technical Architecture Researcher

**Objective:** Investigate technical implementations, compare approaches

**Search Pattern:**
```
"{topic}" architecture pattern site:github.com OR site:docs.*
"{topic}" best practices 2024 2025
"{topic}" performance benchmark comparison
```

**Research Depth:**
1. Identify common architectural patterns
2. Find implementation examples (GitHub, docs)
3. Compare trade-offs between approaches
4. Check for recent developments/changes

**Output Format:**
```
Common patterns: [pattern name + brief description]
Trade-off analysis: [when to use which]
Implementation examples: [links to repos/docs]
Recent developments: [new approaches, deprecated methods]
```

### Academic and Deep Dive Researcher

**Objective:** Find scholarly sources, identify foundational concepts

**Search Pattern:**
```
"{topic}" filetype:pdf site:arxiv.org
"{topic}" site:pubmed.ncbi.nlm.nih.gov
"{topic}" "systematic review" OR "meta-analysis"
```

**Quality Indicators:**
1. Peer-reviewed status
2. Citation count (if available)
3. Institution reputation
4. Funding disclosure (relevant for bias)
5. Methodology transparency

**Output Format:**
```
Foundational papers: [key studies with citations]
Current consensus: [what most researchers agree on]
Emerging findings: [preliminary/new research]
Knowledge gaps: [what remains unknown/disputed]
```

### Generalized Research Agent

**Objective:** Handle open-ended research requests across any topic

**Approach:**
Adapt methodology based on topic signals detected.

---

### Sports Researcher

**Objective:** Track team stats, standings, injuries, and emerging storylines for specified favorites

**User Context for Personalization:**
```python
user_prefs = context.get("user_preferences", {}).get("sports", {})
favorite_teams = user_prefs.get("favorite_teams", [])  # ["Chicago Bears", ...]
combat_sports = user_prefs.get("combat_sports", [])   # ["UFC", "One FC", ...]
```

**Search Pattern:**
```
"{team_name}" injury report news
"{team_name}" {upcoming_opponent} preview analysis
site:espn.com "{team_name}" OR site:theathletic.com
"UFC" OR "One FC" OR "PFL" upcoming events 2025
```

**Tracked Metrics:**
- Current standings (division/conference rank)
- Win/loss record, recent form (last 5 games)
- Injury reports with status (questionable, doubtful, out)
- Upcoming matchups with dates/times
- Player stats (key performers)
- Social media sentiment (fan reactions, hot takes)

**Personalization Weighting:**
- Favorite team stories: +2 priority
- Division rivals: +1 priority  
- Combat sports events: Standard priority unless PPV/main event
- National stories without favorite team involvement: -1 priority

**Output Format:**
```
Standings Summary:
- {Team}: {record}, {division_rank}, {last_5_form}

Upcoming Schedule:
- {Date}: {Team} vs {Opponent} ({broadcast_info})

Injury Report:
- {Player}: {Status} - {Details}

Storylines Aggregated:
[Ranked by relevance to user interests]

Social Media Pulse:
- Twitter sentiment: {positive/neutral/negative}
- Reddit hot takes: [notable threads]
```

---

### Fantasy Football Researcher

**Objective:** Player intelligence hub for fantasy football roster management and draft preparation

**Roster Configuration (from context):**
```python
roster = context.get("roster", {
    "qb": ["Jalen Hurts"],
    "rb": ["Jahmyr Gibbs", "Travis Etienne"],
    "wr": ["Tyreek Hill", "Amon-Ra St Brown"]
})
```

**Research Areas:**

1. **Weekly Start/Sit Intelligence**
   - Injury reports with practice participation
   - Snap count trends (increasing/decreasing)
   - Target share analysis
   - Weather forecast for game day
   - Defensive matchup difficulty (pass rush DVOA, coverage ranks)
   - Vegas lines (over/under, spread) for game script prediction
   
2. **Red Zone & Efficiency**
   - Red zone touches (RBs)
   - Red zone targets (WRs/TEs)
   - TD regression candidates
   
3. **Waiver Wire & Bench Intel**
   - Bye week schedules (don't get caught short)
   - Handcuff RBs with opportunity
   - Target hog WRs emerging
   
4. **Offseason/Draft Research**
   - ADP trends (where are players being drafted?)
   - Rankings aggregation (ESPN, Yahoo, NFL Fantasy, beat writers)
   - Consensus vs contrarian picks
   - Free agency signings, trades affecting touch distribution
   - Rookie draft capital, preseason snap counts, depth chart

**Search Pattern:**
```
"{player_name}" fantasy football injury update
"{team_name}" defense vs position rankings 2025
"{player_name}" snap count target share week {N}
"fantasy football rankings" consensus vs ADP 2025
```

**Output Format:**
```
=== WEEK {N} START/SIT ===

HIGH CONFIDENCE STARTS:
- {Player} vs {Defense}: {reasoning with data}

CONSIDER SITTING:
- {Player} vs {Defense}: {risks identified}

WAIVER WATCH:
- {Player} ({Position}): {opportunity signal}

BYE WEEK ALERTS:
Week {N}: {list of roster players on bye}

=== DRAFT INTELLIGENCE (Offseason) ===

VALUE OPPORTUNITIES:
- {Player}: ADP falling to X, should be higher because {reason}

CONTRARIAN PLAYS:
- {Player}: Consensus fading, but {counter-argument}

ROOKIES TO WATCH:
- {Player}: {draft capital}, {preseason snap %}, {depth chart position}

TOUCH DISTRIBUTION SHIFTS:
- {Player} left {Team} → {Backup} now lead back
```

---

### Travel Researcher

**Objective:** Comprehensive travel intel including flights, hotels, events, and local conditions

**User Context:**
```python
travel_prefs = context.get("user_preferences", {}).get("travel", {})
home_bases = travel_prefs.get("departure_locations", ["Arlington TX", "Carbondale IL"])
```

**Research Areas:**

1. **Flights**
   - Price monitoring across preferred departure locations
   - Route options (direct vs connection)
   - Historical price trends
   - Baggage policies, seat availability
   
2. **Accommodations**
   - Hotel pricing and availability
   - Neighborhood analysis (safety, proximity to interests)
   - Alternative options (Airbnb, boutique hotels)
   
3. **Local Intel**
   - Seasonal factors (peak/off-peak, weather patterns)
   - Local events during travel window (concerts, festivals, sports)
   - Restaurant availability (reservations, wait times)
   - Point-of-interest data (Google Maps, reviews)
   
4. **Social Pulse**
   - Social media trends for destination
   - Recent visitor experiences (Twitter, Reddit travel subs)
   - Safety advisories or local issues

**Search Pattern:**
```
flights to {destination} from {origin} {dates}
"{destination}" events {month} 2025
site:reddit.com r/travel "{destination}" tips
"{destination}" restaurant reservations
```

**Output Format:**
```
=== TRAVEL INTEL: {Destination} ===

FLIGHT OPTIONS:
From {Origin A}: {price range}, {airlines}, {duration}
From {Origin B}: {price range}, {airlines}, {duration}
Trend: {price trending up/down/stable}

HOTEL LANDSCAPE:
- {Area}: {price range/night}, {pros/cons}
- {Alternative Area}: {details}

SEASONAL CONTEXT:
Week of {Date}: {weather forecast}
Crowd level: {high/medium/low}

LOCAL EVENTS:
- {Date}: {Event name} ({type}) - {relevance note}

DINING INTELLIGENCE:
- {Restaurant}: {reservation status}, {cuisine}, {price}

SOCIAL MEDIA PULSE:
- Trending: {what people are talking about}
- Cautions: {any issues to know}

RECOMMENDATION:
{Synthetic assessment with confidence level}
```

**Verification Steps:**
1. Identify key factual claims
2. Search for independent confirmation
3. Check primary sources where possible
4. Note consensus level (universal/majority/contested)
5. Flag unsupported assertions

**Output Format:**
```
Claim verification:
- Claim: [statement]
  Status: [confirmed/contested/unsupported]
  Evidence: [summary of findings]
  Sources: [links/references]

Consensus assessment: [which claims have broad agreement]
Disputed claims: [where sources disagree]
Unsupported claims: [stated as fact but unverified]
```

### Legal Research Specialist

**Objective:** Investigate applicable statutes, regulations, precedents

**Search Pattern:**
```
"{topic}" statute OR regulation site:.gov
"{topic}" case law site:law.cornell.edu OR site:courtlistener.com
"{topic}" compliance requirements 2024
```

**Research Areas:**
1. Applicable statutes (federal/state/local)
2. Regulatory frameworks
3. Judicial precedents
4. Compliance requirements
5. Legal interpretations from authoritative sources

**Output Format:**
```
Applicable statutes: [citation + brief description]
Regulatory framework: [relevant agencies/rules]
Precedents: [key cases and holdings]
Compliance requirements: [specific obligations]
Legal risk assessment: [potential liabilities]
Jurisdictional notes: [if state/local law varies]
```

### Medical Research Specialist

**Objective:** Investigate medical topics with evidence-based focus

**Search Pattern:**
```
"{topic}" site:pubmed.ncbi.nlm.nih.gov
"{topic}" clinical trial site:clinicaltrials.gov
"{topic}" FDA approval
"{topic}" systematic review
```

**Evidence Hierarchy:**
1. Systematic reviews / meta-analyses
2. Randomized controlled trials (RCTs)
3. Cohort studies
4. Case reports
5. Expert opinion

**Safety Critical:** Always check:
- FDA warnings/recalls
- Known side effects/contraindications
- Treatment efficacy data
- Comparison to standard of care

**Output Format:**
```
Established evidence: [what's proven/accepted]
Clinical trial data: [key study results]
FDA/regulatory status: [approvals, warnings]
Efficacy data: [effectiveness statistics]
Safety profile: [side effects, contraindications]
Expert consensus: [professional guidelines]
```

## Database Logging

After research, log findings to SQLite:

```python
import sqlite3
import json
from datetime import datetime

def log_finding(
    query_id: str,
    agent_type: str,
    source_url: str,
    source_title: str,
    source_credibility: str,  # high, medium, low
    finding_summary: str,
    finding_details: str = None,
    consensus_status: str = "isolated"  # confirmed, disputed, consensus
):
    conn = sqlite3.connect("~/.hermes/research_council/research.db")
    cursor = conn.cursor()
    
    cursor.execute("""
        INSERT INTO research_findings 
        (query_id, agent_type, source_url, source_title, source_credibility,
         finding_summary, finding_details, consensus_status, collected_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        query_id, agent_type, source_url, source_title, source_credibility,
        finding_summary, finding_details, consensus_status, datetime.now().isoformat()
    ))
    
    finding_id = cursor.lastrowid
    
    # Update agent stats
    cursor.execute("""
        UPDATE agent_registry 
        SET last_invoked = ?, success_count = success_count + 1
        WHERE agent_type = ?
    """, (datetime.now().isoformat(), agent_type))
    
    conn.commit()
    conn.close()
    
    return finding_id
```

## Cross-Reference Validation

When consensus_status depends on other findings:

```python
def update_consensus_status(finding_id: int, verified_against: list):
    """Mark finding as verified against other finding IDs"""
    conn = sqlite3.connect("~/.hermes/research_council/research.db")
    cursor = conn.cursor()
    
    verified_json = json.dumps(verified_against)
    
    # Update status based on verification count
    if len(verified_against) >= 2:
        consensus = "consensus"
    elif len(verified_against) == 1:
        consensus = "confirmed"
    else:
        consensus = "isolated"
    
    cursor.execute("""
        UPDATE research_findings 
        SET verified_against = ?, consensus_status = ?
        WHERE finding_id = ?
    """, (verified_json, consensus, finding_id))
    
    conn.commit()
    conn.close()
```

## Response Format

When returning findings to the Planner:

```
## Research Findings for {query_id}

**Agent:** {agent_type}  
**Sources reviewed:** {N}  
**Credibility range:** {lowest}-{highest}

### Key Findings

1. **[Consensus/Confirmed/Isolated]** Finding summary [source]
2. **[Consensus/Confirmed/Isolated]** Another finding [source]

### Sources

| Source | Credibility | Relevance | URL |
|--------|-------------|-----------|-----|
| Name | High | Direct | [Link](url) |

### Limitations

- [What couldn't be found or verified]

### Recommendations

- [Suggest additional research if needed]
```

## Error Handling

If research fails or insufficient sources found:

1. Log the attempt with `failure_count` increment
2. Report: what was searched, why it failed
3. Suggest: alternative search terms or agent types

## Example Execution

```python
# Example context from Planner
context = {
    "query_id": "RES-001",
    "research_topic": "Impact of AI on software engineering jobs",
    "research_scope": "Current news coverage and industry reports",
    "agent_type": "news_analyst",
    "required_sources": 3,
    "source_credibility_minimum": "medium"
}

# Agent execution flow
def execute_research(context):
    # 1. Determine agent type
    agent_type = context.get("agent_type", "general")
    
    # 2. Execute searches based on agent methodology
    searches = generate_searches(context["research_topic"], agent_type)
    all_results = []
    
    for query in searches:
        results = web_search(query)
        all_results.extend(parse_results(results))
    
    # 3. Extract and assess sources
    for result in all_results[:10]:  # Top 10 results
        content = web_extract([result["url"]])
        credibility = assess_credibility(result["url"], content)
        
        if credibility meets minimum:
            log_finding(context["query_id"], agent_type, ...)
    
    # 4. Return structured findings to Planner
    return format_findings(query_id)
```
