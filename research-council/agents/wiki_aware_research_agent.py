#!/usr/bin/env python3
"""
WikiAware Research Agent Base Class

Base class for Research Council agents that enables dynamic querying of research wiki
for papers, findings, and researcher information.

Inherits from WikiAwareAgent with primary_wikis=['research', 'meta'] to enable:
- Dynamic paper lookup from research wiki
- Cross-referencing findings across research sessions
- Researcher profile and expertise queries
- Automatic context enrichment for research tasks
"""

import sys
from pathlib import Path
from typing import List, Dict, Optional, Any
from datetime import datetime

# Add memory system to path
HERMES_HOME = Path.home() / ".hermes"
sys.path.insert(0, str(HERMES_HOME / "memory"))

try:
    from agent_integration import WikiAwareAgent, WikiContext
    WIKI_AWARE_AVAILABLE = True
except ImportError as e:
    print(f"Warning: Could not import WikiAwareAgent: {e}")
    WIKI_AWARE_AVAILABLE = False
    WikiContext = dict


class WikiAwareResearchAgent:
    """
    Base class for Research Council agents with wiki integration.
    
    This agent can dynamically query the research wiki for:
    - Papers: Previous research papers, their findings, citations
    - Findings: Cross-reference new findings with existing knowledge
    - Researchers: Expertise profiles, research history
    - Topics: Related research topics and their evolution
    
    Attributes:
        primary_wikis: List of primary wikis to query (default: ['research', 'meta'])
        secondary_wikis: Additional wikis for cross-referencing
        research_context: Current research session context
    """
    
    primary_wikis: List[str] = ['research', 'meta']
    secondary_wikis: List[str] = []
    
    def __init__(self, agent_name: str, agent_type: str = "researcher"):
        """
        Initialize the WikiAware Research Agent.
        
        Args:
            agent_name: Unique name for this agent instance
            agent_type: Type of research agent (researcher, planner, specialist)
        """
        self.agent_name = agent_name
        self.agent_type = agent_type
        self.research_context: Optional[Dict] = None
        self._wiki_agent = None
        
        # Initialize WikiAwareAgent if available
        if WIKI_AWARE_AVAILABLE:
            try:
                # Create a dynamic subclass with research-specific wikis
                ResearchAgentClass = type(
                    f'{agent_name}WikiClass',
                    (WikiAwareAgent,),
                    {
                        'primary_wikis': self.primary_wikis,
                        'secondary_wikis': self.secondary_wikis
                    }
                )
                self._wiki_agent = ResearchAgentClass()
            except Exception as e:
                print(f"Warning: Could not initialize WikiAwareAgent: {e}")
    
    def query_research_wiki(
        self,
        question: str,
        wikis: Optional[List[str]] = None,
        use_cache: bool = True
    ) -> Dict[str, Any]:
        """
        Query the research wiki for information.
        
        Args:
            question: Natural language query about research
            wikis: Specific wikis to query (defaults to primary_wikis)
            use_cache: Whether to use cached results
            
        Returns:
            Dict with query results including sources, confidence, and context
        """
        if not self._wiki_agent:
            return {
                'query': question,
                'sources': [],
                'confidence': 0.0,
                'error': 'Wiki system not available',
                'timestamp': datetime.now().isoformat()
            }
        
        try:
            context = self._wiki_agent.query_memory(
                question=question,
                wikis=wikis or self.primary_wikis,
                use_cache=use_cache
            )
            
            return {
                'query': question,
                'sources': context.sources if hasattr(context, 'sources') else [],
                'confidence': context.confidence if hasattr(context, 'confidence') else 0.0,
                'wikis': context.wikis if hasattr(context, 'wikis') else self.primary_wikis,
                'timestamp': datetime.now().isoformat()
            }
        except Exception as e:
            return {
                'query': question,
                'sources': [],
                'confidence': 0.0,
                'error': str(e),
                'timestamp': datetime.now().isoformat()
            }
    
    def lookup_paper(self, paper_title: str, author: Optional[str] = None) -> Dict[str, Any]:
        """
        Look up a research paper in the wiki.
        
        Args:
            paper_title: Title of the paper to find
            author: Optional author name to narrow search
            
        Returns:
            Dict with paper information if found
        """
        query = f"paper: {paper_title}"
        if author:
            query += f" author: {author}"
        
        return self.query_research_wiki(query)
    
    def find_related_findings(self, topic: str, min_confidence: float = 0.5) -> List[Dict]:
        """
        Find research findings related to a topic.
        
        Args:
            topic: Research topic to search for
            min_confidence: Minimum confidence threshold for results
            
        Returns:
            List of related findings from the wiki
        """
        result = self.query_research_wiki(
            f"findings related to {topic}",
            wikis=['research']
        )
        
        sources = result.get('sources', [])
        if min_confidence > 0:
            sources = [s for s in sources if s.get('confidence', 0) >= min_confidence]
        
        return sources
    
    def get_researcher_info(self, researcher_name: str) -> Dict[str, Any]:
        """
        Get information about a researcher from the wiki.
        
        Args:
            researcher_name: Name of the researcher
            
        Returns:
            Dict with researcher profile information
        """
        return self.query_research_wiki(
            f"researcher profile: {researcher_name}",
            wikis=['research', 'meta']
        )
    
    def cross_reference_finding(
        self,
        finding: str,
        source: str,
        confidence: float = 0.5
    ) -> Dict[str, Any]:
        """
        Cross-reference a new finding with existing wiki knowledge.
        
        Args:
            finding: The finding to cross-reference
            source: Source of the finding
            confidence: Confidence level in the finding
            
        Returns:
            Dict with cross-reference results including:
            - confirmed: Whether the finding is confirmed by wiki
            - related: List of related findings
            - contradictions: Any contradictory information
        """
        # Query for related information
        related = self.query_research_wiki(
            f"verify: {finding}",
            wikis=self.primary_wikis
        )
        
        sources = related.get('sources', [])
        
        # Simple confirmation logic - can be enhanced
        confirmed = len(sources) > 0 and related.get('confidence', 0) > 0.6
        
        return {
            'finding': finding,
            'source': source,
            'confirmed': confirmed,
            'related_sources': sources,
            'wiki_confidence': related.get('confidence', 0),
            'timestamp': datetime.now().isoformat()
        }
    
    def enrich_research_context(
        self,
        research_topic: str,
        current_findings: Optional[List[Dict]] = None
    ) -> Dict[str, Any]:
        """
        Enrich research context with wiki knowledge.
        
        Args:
            research_topic: Current research topic
            current_findings: Any findings collected so far
            
        Returns:
            Enriched context with wiki-sourced background
        """
        # Query for background on the topic
        background = self.query_research_wiki(
            f"background on {research_topic}",
            wikis=['research']
        )
        
        # Query for related papers
        papers = self.query_research_wiki(
            f"papers on {research_topic}",
            wikis=['research']
        )
        
        # Query for key researchers
        researchers = self.query_research_wiki(
            f"key researchers in {research_topic}",
            wikis=['research', 'meta']
        )
        
        context = {
            'topic': research_topic,
            'background': background,
            'related_papers': papers,
            'key_researchers': researchers,
            'timestamp': datetime.now().isoformat()
        }
        
        # Cross-reference current findings if provided
        if current_findings:
            context['cross_references'] = [
                self.cross_reference_finding(f.get('content', str(f)), f.get('source', 'unknown'))
                for f in current_findings
            ]
        
        self.research_context = context
        return context
    
    def save_finding_to_wiki(
        self,
        finding: str,
        source: str,
        tags: Optional[List[str]] = None,
        confidence: float = 0.5
    ) -> bool:
        """
        Save a new finding to the research wiki.
        
        Args:
            finding: The finding to save
            source: Source of the finding
            tags: Optional tags for categorization
            confidence: Confidence level (0-1)
            
        Returns:
            True if saved successfully
        """
        if not self._wiki_agent:
            return False
        
        try:
            content = {
                'finding': finding,
                'source': source,
                'confidence': confidence,
                'agent': self.agent_name,
                'timestamp': datetime.now().isoformat()
            }
            
            return self._wiki_agent.ingest_to_wiki(
                source=source,
                content=content,
                wiki='research',
                tags=tags or ['finding', 'auto-ingested']
            )
        except Exception as e:
            print(f"Error saving finding to wiki: {e}")
            return False
    
    def get_research_history(self, topic: Optional[str] = None) -> List[Dict]:
        """
        Get research history from the wiki.
        
        Args:
            topic: Optional topic filter
            
        Returns:
            List of past research activities
        """
        query = "research history"
        if topic:
            query += f" for {topic}"
        
        result = self.query_research_wiki(query, wikis=['research', 'meta'])
        return result.get('sources', [])
    
    def get_memory_stats(self) -> Dict[str, Any]:
        """Get memory system statistics."""
        if not self._wiki_agent:
            return {'error': 'Wiki system not available'}
        
        try:
            return self._wiki_agent.get_memory_stats()
        except Exception as e:
            return {'error': str(e)}
    
    def get_cache_stats(self) -> Dict[str, Any]:
        """Get cache statistics."""
        if not self._wiki_agent:
            return {'error': 'Wiki system not available'}
        
        try:
            return self._wiki_agent.get_cache_stats()
        except Exception as e:
            return {'error': str(e)}


# Convenience function for creating wiki-aware research agents
def create_wiki_aware_researcher(
    name: str,
    agent_type: str = "researcher",
    primary_wikis: Optional[List[str]] = None
) -> WikiAwareResearchAgent:
    """
    Factory function to create a WikiAwareResearchAgent.
    
    Args:
        name: Agent name
        agent_type: Type of agent
        primary_wikis: Override default primary wikis
        
    Returns:
        Configured WikiAwareResearchAgent instance
    """
    agent = WikiAwareResearchAgent(name, agent_type)
    if primary_wikis:
        agent.primary_wikis = primary_wikis
    return agent


__all__ = [
    'WikiAwareResearchAgent',
    'create_wiki_aware_researcher',
    'WIKI_AWARE_AVAILABLE'
]
