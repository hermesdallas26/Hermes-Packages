"""
AI Research Council - Specialist Agents

This package contains specialized research agents for the Research Council.

WikiAware Agents (Option B):
- WikiAwareResearchAgent: Base class for wiki-integrated research
- AIResearchSpecialistWiki: AI research specialist with wiki integration
- ResearchPlanner: Planner with wiki-aware agent selection

Usage:
    from agents import WikiAwareResearchAgent, create_wiki_aware_researcher
    
    # Create a wiki-aware researcher
    agent = create_wiki_aware_researcher(
        name="MyResearcher",
        agent_type="specialist",
        primary_wikis=['research', 'meta']
    )
    
    # Query the research wiki
    result = agent.query_research_wiki("papers on multi-agent systems")
    
    # Cross-reference a finding
    verified = agent.cross_reference_finding(
        finding="New LLM architecture announced",
        source="TechCrunch",
        confidence=0.7
    )
"""

# Original exports
from .weekly_deep_dive import (
    WeeklyDeepDive,
    WeeklyTopic,
    WeeklyReport,
    ResearchFinding,
    HermesAnalysis,
    TopicConfig,
    TOPIC_CONFIGS,
    generate_weekly_report,
    get_latest_report
)

from .advanced_newsletter_parser import (
    AdvancedNewsletterParser,
    Story,
    process_newsletters,
    get_recent_actionable_items
)

# WikiAware exports (Option B)
from .wiki_aware_research_agent import (
    WikiAwareResearchAgent,
    create_wiki_aware_researcher,
    WIKI_AWARE_AVAILABLE
)

# Try to import WikiAware specialist (may fail if dependencies missing)
try:
    from .ai_research_specialist_wiki import AIResearchSpecialistWiki
    WIKI_SPECIALIST_AVAILABLE = True
except ImportError:
    WIKI_SPECIALIST_AVAILABLE = False
    AIResearchSpecialistWiki = None

__all__ = [
    # Original agents
    'WeeklyDeepDive',
    'WeeklyTopic',
    'WeeklyReport',
    'ResearchFinding',
    'HermesAnalysis',
    'TopicConfig',
    'TOPIC_CONFIGS',
    'generate_weekly_report',
    'get_latest_report',
    'AdvancedNewsletterParser',
    'Story',
    'process_newsletters',
    'get_recent_actionable_items',
    # WikiAware agents (Option B)
    'WikiAwareResearchAgent',
    'create_wiki_aware_researcher',
    'WIKI_AWARE_AVAILABLE',
    'AIResearchSpecialistWiki',
    'WIKI_SPECIALIST_AVAILABLE',
]
