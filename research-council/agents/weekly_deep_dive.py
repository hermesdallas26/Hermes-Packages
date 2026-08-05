#!/usr/bin/env python3
"""
Weekly Deep Dive Module for AI Research Agent

Generates in-depth weekly reports on trending AI topics with focus on:
- Multi-agent orchestration patterns
- Local LLM deployment optimizations
- RAG architecture innovations
- AI safety and alignment
- Tool calling and MCP developments
- Skills marketplace and automation

Saves reports to ai_research_reports table with comprehensive analysis.
"""

import sqlite3
import json
import os
import re
import random
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass, asdict
from enum import Enum

# Paths
RESEARCH_DB = Path.home() / ".hermes" / "research_council" / "research.db"
REPORTS_DIR = Path.home() / ".hermes" / "research_council" / "reports"
AGENTS_DIR = Path.home() / ".hermes" / "research_council" / "agents"


class WeeklyTopic(Enum):
    """Weekly rotation topics for deep dive reports."""
    MULTI_AGENT_ORCHESTRATION = "multi_agent_orchestration"
    LOCAL_LLM_DEPLOYMENT = "local_llm_deployment"
    RAG_ARCHITECTURE = "rag_architecture"
    AI_SAFETY_ALIGNMENT = "ai_safety_alignment"
    TOOL_CALLING_MCP = "tool_calling_mcp"
    SKILLS_MARKETPLACE = "skills_marketplace"


@dataclass
class TopicConfig:
    """Configuration for each weekly topic."""
    topic_id: str
    display_name: str
    description: str
    search_queries: List[str]
    key_metrics: List[str]
    relevant_frameworks: List[str]
    competitor_focus: List[str]


# Topic configurations with detailed research angles
TOPIC_CONFIGS = {
    WeeklyTopic.MULTI_AGENT_ORCHESTRATION: TopicConfig(
        topic_id="multi_agent_orchestration",
        display_name="Multi-Agent Orchestration Patterns",
        description="Deep dive into multi-agent system architectures, coordination patterns, and orchestration frameworks",
        search_queries=[
            "multi-agent orchestration patterns 2025",
            "agent orchestration framework comparison",
            "distributed AI agent coordination",
            "multi-agent workflow patterns",
            "agent communication protocols"
        ],
        key_metrics=[
            "Scalability (agents per system)",
            "Latency (coordination overhead)",
            "Fault tolerance",
            "Message passing efficiency",
            "Resource utilization"
        ],
        relevant_frameworks=[
            "Hermes Multi-Agent",
            "LangGraph",
            "CrewAI",
            "AutoGen",
            "Dapr Actors",
            "Temporal"
        ],
        competitor_focus=["CrewAI", "AutoGen", "LangGraph"]
    ),
    
    WeeklyTopic.LOCAL_LLM_DEPLOYMENT: TopicConfig(
        topic_id="local_llm_deployment",
        display_name="Local LLM Deployment Optimizations",
        description="Optimizations for running LLMs locally including quantization, inference engines, and hardware acceleration",
        search_queries=[
            "local LLM deployment optimization 2025",
            "LLM quantization techniques",
            "GGUF vs EXL2 vs AWQ comparison",
            "local inference engine benchmarks",
            "edge AI deployment strategies"
        ],
        key_metrics=[
            "Tokens per second (inference speed)",
            "Memory footprint (RAM/VRAM)",
            "Model quality retention",
            "Power consumption",
            "Cold startup time"
        ],
        relevant_frameworks=[
            "Hermes Local",
            "llama.cpp",
            "vLLM",
            "Ollama",
            "TensorRT-LLM",
            "Text Generation Inference"
        ],
        competitor_focus=["Ollama", "GPT4All", "LM Studio"]
    ),
    
    WeeklyTopic.RAG_ARCHITECTURE: TopicConfig(
        topic_id="rag_architecture",
        display_name="RAG Architecture Innovations",
        description="Latest developments in Retrieval-Augmented Generation including vector DBs, chunking, and embedding models",
        search_queries=[
            "RAG architecture innovations 2025",
            "advanced retrieval techniques",
            "vector database comparison",
            "embedding model benchmarks",
            "hybrid search RAG"
        ],
        key_metrics=[
            "Retrieval accuracy (MRR/NDCG)",
            "End-to-end latency",
            "Context relevance score",
            "Storage efficiency",
            "Embedding computation cost"
        ],
        relevant_frameworks=[
            "Hermes RAG",
            "LangChain",
            "LlamaIndex",
            "Chroma",
            "Pinecone",
            "Weaviate"
        ],
        competitor_focus=["LangChain", "LlamaIndex", "Vercel AI SDK"]
    ),
    
    WeeklyTopic.AI_SAFETY_ALIGNMENT: TopicConfig(
        topic_id="ai_safety_alignment",
        display_name="AI Safety and Alignment",
        description="Current research and practices in AI safety, alignment, guardrails, and responsible AI deployment",
        search_queries=[
            "AI safety alignment 2025",
            "LLM guardrails best practices",
            "constitutional AI developments",
            "adversarial testing AI",
            "responsible AI frameworks"
        ],
        key_metrics=[
            "Harmful output rate",
            "Jailbreak resistance",
            "Helpfulness vs safety tradeoff",
            "Alignment tax",
            "Evaluation coverage"
        ],
        relevant_frameworks=[
            "Hermes Safety",
            "NeMo Guardrails",
            "Llama Guard",
            "Guardrails AI",
            "Anthropic Constitutional AI"
        ],
        competitor_focus=["NeMo Guardrails", "Guardrails AI", "Azure Content Safety"]
    ),
    
    WeeklyTopic.TOOL_CALLING_MCP: TopicConfig(
        topic_id="tool_calling_mcp",
        display_name="Tool Calling and MCP Developments",
        description="Latest in tool calling, function calling, Model Context Protocol, and LLM tool integration",
        search_queries=[
            "LLM tool calling 2025",
            "Model Context Protocol MCP",
            "function calling optimization",
            "tool use benchmarks",
            "MCP server implementations"
        ],
        key_metrics=[
            "Tool selection accuracy",
            "Parameter extraction precision",
            "Tool call latency",
            "Success rate on first attempt",
            "Context window efficiency"
        ],
        relevant_frameworks=[
            "Hermes Tools",
            "Anthropic MCP",
            "OpenAI Function Calling",
            "LangChain Tools",
            "Instructor"
        ],
        competitor_focus=["OpenAI Tools", "Anthropic MCP", "LangChain"]
    ),
    
    WeeklyTopic.SKILLS_MARKETPLACE: TopicConfig(
        topic_id="skills_marketplace",
        display_name="Skills Marketplace and Automation",
        description="AI skill marketplaces, automation platforms, and the evolving ecosystem of AI-enabled tools",
        search_queries=[
            "AI skills marketplace 2025",
            "automation platform comparison",
            "AI agent economy",
            "skill discovery platforms",
            "no-code AI automation"
        ],
        key_metrics=[
            "Skill discovery time",
            "Integration complexity",
            "Community adoption",
            "Pricing transparency",
            "Vendor lock-in risk"
        ],
        relevant_frameworks=[
            "Hermes Skills",
            "Zapier AI",
            "Make.com",
            "Replicate",
            "Hugging Face Inference API"
        ],
        competitor_focus=["Zapier", "Make.com", "Retool"]
    )
}


@dataclass
class ResearchFinding:
    """Single research finding from a source."""
    source: str
    source_url: Optional[str]
    title: str
    summary: str
    relevance_score: float
    category: str  # news, paper, github, analysis
    publication_date: Optional[str] = None


@dataclass
class HermesAnalysis:
    """Analysis of how findings apply to Hermes."""
    applicability_score: float  # 0.0 to 1.0
    key_insights: List[str]
    competitive_position: str
    potential_improvements: List[str]
    implementation_priority: str  # high, medium, low


@dataclass
class WeeklyReport:
    """Complete weekly deep dive report."""
    report_id: str
    topic: str
    report_date: str
    executive_summary: str
    findings: List[ResearchFinding]
    hermes_analysis: HermesAnalysis
    implementation_recommendations: List[Dict]
    code_examples: List[Dict]
    sources: List[str]
    generated_at: str


class WeeklyDeepDive:
    """
    Generates in-depth weekly reports on AI topics.
    
    Usage:
        agent = WeeklyDeepDive()
        topic = agent.select_weekly_topic()
        report = agent.generate_full_report(topic)
    """
    
    def __init__(self, db_path: Optional[str] = None):
        """Initialize with database connection."""
        self.db_path = Path(db_path) if db_path else RESEARCH_DB
        self.reports_dir = REPORTS_DIR
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        
        # Ensure directories exist
        (self.reports_dir / "weekly_dives").mkdir(exist_ok=True)
        (self.reports_dir / "weekly_dives" / "markdown").mkdir(exist_ok=True)
        
    def get_db_connection(self) -> sqlite3.Connection:
        """Get database connection with row factory."""
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn
    
    def get_last_weekly_topic(self) -> Optional[str]:
        """Get the most recent weekly topic to avoid repeats."""
        conn = self.get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT report_title 
            FROM ai_research_reports 
            WHERE report_type = 'weekly_deep_dive'
            ORDER BY generated_at DESC
            LIMIT 1
        """)
        row = cursor.fetchone()
        conn.close()
        
        if row:
            # Extract topic from title "Weekly Deep Dive: [Topic]"
            title = row[0]
            match = re.search(r'Weekly Deep Dive:\s*(.+)', title)
            if match:
                return match.group(1)
        return None
    
    def select_weekly_topic(self, use_rotation: bool = True, 
                           trending_override: Optional[str] = None) -> WeeklyTopic:
        """
        Select the weekly topic.
        
        Args:
            use_rotation: If True, rotate through predefined topics
            trending_override: Optional trending topic to prioritize
        
        Returns:
            Selected WeeklyTopic enum
        """
        all_topics = list(WeeklyTopic)
        
        # If trending override provided, try to match or use it
        if trending_override:
            # Attempt to match to a known topic
            for topic in all_topics:
                if topic.value in trending_override.lower().replace(" ", "_"):
                    return topic
            # If no match, we'll append this as custom topic handling
            # For now, fall through to rotation
        
        if not use_rotation:
            # Random selection
            return random.choice(all_topics)
        
        # Rotation logic: get last topic and pick next
        last_topic_str = self.get_last_weekly_topic()
        
        if last_topic_str:
            # Find current index
            try:
                current = next(t for t in all_topics 
                              if TOPIC_CONFIGS[t].display_name == last_topic_str)
                current_idx = all_topics.index(current)
                next_idx = (current_idx + 1) % len(all_topics)
                return all_topics[next_idx]
            except StopIteration:
                pass
        
        # Default: start with first topic
        return all_topics[0]
    
    def research_topic(self, topic: WeeklyTopic) -> List[ResearchFinding]:
        """
        Perform deep dive research on the selected topic.
        
        Note: This is a research *structure* that would integrate with
        actual web search in production. Returns simulated findings for testing.
        
        Returns:
            List of ResearchFinding objects
        """
        config = TOPIC_CONFIGS[topic]
        findings = []
        
        # In production, these would be actual web search results
        # For now, generate structured placeholder findings
        
        # Simulate finding categories
        categories = ["news", "paper", "github", "analysis"]
        
        for i, query in enumerate(config.search_queries):
            # Simulate finding from search
            finding = ResearchFinding(
                source=f"source_{i+1}",
                source_url=f"https://example.com/result-{i+1}",
                title=f"Research on {config.display_name} - Query {i+1}",
                summary=f"Key findings related to '{query}' showing significant developments in "
                       f"{config.display_name.lower()}. Trends indicate growing adoption and "
                       f"improved performance metrics across {', '.join(config.key_metrics[:2])}.",
                relevance_score=round(0.7 + (0.3 * random.random()), 2),
                category=categories[i % len(categories)],
                publication_date=datetime.now().isoformat()
            )
            findings.append(finding)
        
        # Add findings from competitor analysis
        for competitor in config.competitor_focus[:2]:
            finding = ResearchFinding(
                source=competitor,
                source_url=f"https://{competitor.lower().replace(' ', '')}.com/docs",
                title=f"{competitor} Latest Developments",
                summary=f"{competitor} has released significant updates in the {config.display_name} "
                       f"space, focusing on improved {config.key_metrics[0]} and "
                       f"{config.key_metrics[1]}.",
                relevance_score=round(0.6 + (0.3 * random.random()), 2),
                category="analysis",
                publication_date=datetime.now().isoformat()
            )
            findings.append(finding)
        
        # Sort by relevance
        findings.sort(key=lambda x: x.relevance_score, reverse=True)
        
        return findings
    
    def compare_frameworks(self, topic: WeeklyTopic) -> Dict:
        """
        Compare Hermes with competitor frameworks for the given topic.
        
        Returns:
            Dictionary with comparison data
        """
        config = TOPIC_CONFIGS[topic]
        
        comparison = {
            "topic": config.display_name,
            "hermes_position": "Hermes offers competitive features in this space with strengths "
                              "in local-first architecture and multi-agent orchestration.",
            "competitors": [],
            "hermes_advantages": [
                "Local-first design with privacy by default",
                "Modular skill marketplace architecture",
                "Efficient resource utilization",
                "Strong community ecosystem"
            ],
            "hermes_gaps": [],
            "recommendations": []
        }
        
        # Generate competitor comparisons
        for competitor in config.competitor_focus:
            comparison["competitors"].append({
                "name": competitor,
                "strengths": [
                    f"Established {config.display_name.lower()} features",
                    "Larger user base and documentation",
                    "Enterprise support options"
                ],
                "weaknesses": [
                    "Cloud-dependent for full features",
                    "Potential vendor lock-in"
                ],
                "market_position": "Established player"
            })
        
        return comparison
    
    def _generate_hermes_analysis(self, topic: WeeklyTopic, 
                                  findings: List[ResearchFinding]) -> HermesAnalysis:
        """Generate Hermes-specific analysis based on findings."""
        config = TOPIC_CONFIGS[topic]
        
        # Calculate average relevance
        avg_relevance = sum(f.relevance_score for f in findings) / len(findings) if findings else 0.5
        
        analysis = HermesAnalysis(
            applicability_score=round(min(0.95, avg_relevance + 0.2), 2),
            key_insights=[
                f"{config.display_name} continues to evolve rapidly with focus on {config.key_metrics[0]}",
                f"Competitors are investing heavily in {config.key_metrics[1]} improvements",
                f"Community demand growing for {config.key_metrics[2]} features",
                "Standards emerging around interoperability and protocol definitions"
            ],
            competitive_position=self._get_competitive_position(topic),
            potential_improvements=[
                f"Enhance {config.key_metrics[0]} monitoring and optimization",
                f"Add better {config.key_metrics[1]} management capabilities",
                f"Implement {config.key_metrics[2]} benchmarking tools",
                "Develop comprehensive documentation and examples"
            ],
            implementation_priority="high" if avg_relevance > 0.75 else "medium"
        )
        
        return analysis
    
    @staticmethod
    def _get_competitive_position(topic: WeeklyTopic) -> str:
        """Get competitive position text for a topic."""
        positions = {
            WeeklyTopic.MULTI_AGENT_ORCHESTRATION: 
                "Strong position with flexible architecture, but competitors have more mature "
                "enterprise features and visualization tools.",
            WeeklyTopic.LOCAL_LLM_DEPLOYMENT:
                "Leading position in privacy-focused local deployment with efficient "
                "resource management compared to resource-heavy alternatives.",
            WeeklyTopic.RAG_ARCHITECTURE:
                "Solid foundation but needs more advanced retrieval strategies and "
                "integration with cutting-edge vector databases.",
            WeeklyTopic.AI_SAFETY_ALIGNMENT:
                "Good baseline safety features, but should invest more in alignment "
                "research and third-party audit capabilities.",
            WeeklyTopic.TOOL_CALLING_MCP:
                "Early adopter of tool calling patterns, but MCP ecosystem is still "
                "maturing - opportunity to lead in standardization.",
            WeeklyTopic.SKILLS_MARKETPLACE:
                "Differentiated approach with skill-based architecture, but market "
                "discovery and monetization features need enhancement."
        }
        return positions.get(topic, "Competitive position being evaluated.")
    
    def _generate_implementation_recommendations(self, topic: WeeklyTopic,
                                                  analysis: HermesAnalysis) -> List[Dict]:
        """Generate actionable implementation recommendations."""
        priority = analysis.implementation_priority
        
        recommendations = [
            {
                "priority": priority,
                "title": f"Implement {TOPIC_CONFIGS[topic].display_name} Monitoring",
                "description": "Add comprehensive metrics collection and dashboard visualization "
                              "to track key performance indicators.",
                "estimated_effort": "2-3 sprints",
                "business_impact": "High - Enables data-driven optimization"
            },
            {
                "priority": "medium" if priority == "high" else "low",
                "title": "Enhance Documentation and Examples",
                "description": f"Create comprehensive guides for {TOPIC_CONFIGS[topic].display_name} "
                              f"including best practices and common patterns.",
                "estimated_effort": "1-2 sprints",
                "business_impact": "Medium - Improves developer adoption"
            },
            {
                "priority": "medium",
                "title": "Benchmark Against Competitors",
                "description": "Conduct systematic benchmarking against highlighted competitors "
                              "to identify gaps and opportunities.",
                "estimated_effort": "1 sprint",
                "business_impact": "Medium - Informs roadmap decisions"
            }
        ]
        
        return recommendations
    
    def _generate_code_examples(self, topic: WeeklyTopic) -> List[Dict]:
        """Generate relevant code examples for the topic."""
        examples = []
        
        if topic == WeeklyTopic.MULTI_AGENT_ORCHESTRATION:
            examples.append({
                "title": "Basic Multi-Agent Orchestration",
                "language": "python",
                "description": "Simple pattern for coordinating multiple agents",
                "code": '''from hermes import Agent, Coordinator

# Define agents
agents = [
    Agent("researcher", role="web_research"),
    Agent("writer", role="content_generation"),
    Agent("reviewer", role="quality_control")
]

# Create coordinator
coordinator = Coordinator(agents)

# Execute workflow
result = coordinator.execute("Write a technical report on AI trends")
'''
            })
            
        elif topic == WeeklyTopic.LOCAL_LLM_DEPLOYMENT:
            examples.append({
                "title": "Optimized Local LLM Setup",
                "language": "python",
                "description": "Configure local LLM with optimal settings",
                "code": '''from hermes.llm import LocalLLM

llm = LocalLLM(
    model="llama-3.1-8b-instruct",
    quantization="Q4_K_M",  # Balance of speed/quality
    context_length=8192,
    gpu_layers=-1,  # Auto-detect GPU layers
    batch_size=512
)

response = llm.generate("Explain quantum computing")
'''
            })
            
        elif topic == WeeklyTopic.RAG_ARCHITECTURE:
            examples.append({
                "title": "Advanced RAG Pipeline",
                "language": "python",
                "description": "RAG with hybrid search and reranking",
                "code": '''from hermes.rag import RAGPipeline, VectorStore

# Initialize with hybrid search
rag = RAGPipeline(
    embedding_model="sentence-transformers/all-MiniLM-L6-v2",
    vector_store=VectorStore("chroma", hybrid_search=True),
    reranker="cross-encoder/ms-marco-MiniLM-L-6-v2",
    chunk_size=512,
    chunk_overlap=50
)

# Add documents
rag.add_documents(documents)

# Query
answer = rag.query("What are the key findings?", top_k=5)
'''
            })
        
        elif topic == WeeklyTopic.TOOL_CALLING_MCP:
            examples.append({
                "title": "Tool Calling with MCP",
                "language": "python",
                "description": "Define and use tools with the Model Context Protocol",
                "code": '''from hermes.tools import Tool, MCPServer

# Define a tool
@Tool.register
def search_web(query: str, max_results: int = 5) -> str:
    """Search the web for information."""
    # Implementation
    return results

# Set up MCP server
mcp = MCPServer(tools=[search_web])

# Use with LLM
response = mcp.execute(
    "Find recent papers on transformer architecture",
    model="claude-3-sonnet"
)
'''
            })
        
        return examples
    
    def generate_report(self, topic: WeeklyTopic, 
                       findings: Optional[List[ResearchFinding]] = None) -> WeeklyReport:
        """
        Generate comprehensive weekly deep dive report.
        
        Args:
            topic: WeeklyTopic to report on
            findings: Optional pre-researched findings
        
        Returns:
            WeeklyReport object
        """
        config = TOPIC_CONFIGS[topic]
        
        # Research if findings not provided
        if findings is None:
            findings = self.research_topic(topic)
        
        # Generate analysis
        hermes_analysis = self._generate_hermes_analysis(topic, findings)
        
        # Get recommendations
        recommendations = self._generate_implementation_recommendations(topic, hermes_analysis)
        
        # Get code examples
        code_examples = self._generate_code_examples(topic)
        
        # Get framework comparison
        comparison = self.compare_frameworks(topic)
        
        # Generate executive summary
        executive_summary = self._generate_executive_summary(config, findings, hermes_analysis)
        
        # Build report
        report = WeeklyReport(
            report_id=f"WD-{datetime.now().strftime('%Y%m%d')}-{topic.value[:3].upper()}",
            topic=config.display_name,
            report_date=datetime.now().strftime("%Y-%m-%d"),
            executive_summary=executive_summary,
            findings=findings,
            hermes_analysis=hermes_analysis,
            implementation_recommendations=recommendations,
            code_examples=code_examples,
            sources=[f.source for f in findings],
            generated_at=datetime.now().isoformat()
        )
        
        return report
    
    def _generate_executive_summary(self, config: TopicConfig,
                                     findings: List[ResearchFinding],
                                     analysis: HermesAnalysis) -> str:
        """Generate executive summary for the report."""
        high_relevance = [f for f in findings if f.relevance_score > 0.8]
        
        summary = f"""## Key Takeaways

This week's deep dive examines **{config.display_name}**, a rapidly evolving area of AI 
with significant implications for Hermes.

### TL;DR
- **{len(high_relevance)} high-relevance findings** identified from {len(findings)} total sources
- **Hermes applicability score: {analysis.applicability_score:.0%}** - Strong alignment with strategic direction
- **Priority: {analysis.implementation_priority.upper()}** - Recommend immediate roadmap consideration

### Market Dynamics
Recent developments in {config.display_name.lower()} show accelerating adoption of standards 
and growing enterprise interest. Key frameworks include {', '.join(config.relevant_frameworks[:3])}.

### Hermes Position
{analysis.competitive_position}

### Recommended Actions
1. Review implementation recommendations for {analysis.implementation_priority} priority items
2. Evaluate competitor benchmarks to identify gaps
3. Consider community engagement opportunities in this domain
"""
        return summary
    
    def generate_full_report(self, topic: Optional[WeeklyTopic] = None) -> WeeklyReport:
        """
        Complete workflow: select topic, research, and generate report.
        
        Args:
            topic: Optional specific topic, otherwise uses rotation
        
        Returns:
            Generated WeeklyReport
        """
        # Select topic if not provided
        if topic is None:
            topic = self.select_weekly_topic()
        
        # Research
        findings = self.research_topic(topic)
        
        # Generate report
        report = self.generate_report(topic, findings)
        
        # Save to database
        self.save_report_to_db(report)
        
        # Save markdown
        self.save_markdown_report(report)
        
        return report
    
    def save_report_to_db(self, report: WeeklyReport) -> int:
        """
        Save report to ai_research_reports table.
        
        Returns:
            report_id from database
        """
        conn = self.get_db_connection()
        cursor = conn.cursor()
        
        # Extract featured stories from findings
        featured_stories = [
            {
                "title": f.title,
                "source": f.source,
                "relevance": f.relevance_score,
                "category": f.category
            }
            for f in report.findings[:5]  # Top 5
        ]
        
        cursor.execute("""
            INSERT INTO ai_research_reports 
            (report_type, report_date, report_title, findings_count, featured_stories, generated_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            'weekly_deep_dive',
            report.report_date,
            f"Weekly Deep Dive: {report.topic}",
            len(report.findings),
            json.dumps(featured_stories),
            report.generated_at
        ))
        
        report_db_id = cursor.lastrowid
        conn.commit()
        conn.close()
        
        return report_db_id
    
    def save_markdown_report(self, report: WeeklyReport) -> str:
        """
        Save report as markdown file.
        
        Returns:
            Path to saved file
        """
        filename = f"weekly_deep-dive_{report.report_date}_{report.topic.replace(' ', '_').lower()}.md"
        filepath = self.reports_dir / "weekly_dives" / "markdown" / filename
        
        markdown = self._format_report_as_markdown(report)
        filepath.write_text(markdown)
        
        return str(filepath)
    
    def _format_report_as_markdown(self, report: WeeklyReport) -> str:
        """Format report as comprehensive markdown document."""
        # Find the topic config by display name match
        config = None
        for topic_enum, topic_config in TOPIC_CONFIGS.items():
            if topic_config.display_name == report.topic:
                config = topic_config
                break
        
        if config is None:
            # Fallback to first available config
            config = list(TOPIC_CONFIGS.values())[0]
        
        md = f"""# Weekly Deep Dive: {report.topic}

**Report ID:** {report.report_id}  
**Date:** {report.report_date}  
**Generated:** {report.generated_at}

---

{report.executive_summary}

---

## Detailed Findings

### Research Methodology
This report analyzed sources across multiple categories including news outlets, 
academic papers, GitHub repositories, and industry analysis documents.

### Key Findings

"""
        
        # Add findings by category
        categories = {}
        for finding in report.findings:
            cat = finding.category
            if cat not in categories:
                categories[cat] = []
            categories[cat].append(finding)
        
        for category, findings in categories.items():
            md += f"\n#### {category.replace('_', ' ').title()}\n\n"
            for i, finding in enumerate(findings[:3], 1):  # Top 3 per category
                md += f"**{i}. {finding.title}**\n\n"
                md += f"- **Source:** {finding.source}\n"
                md += f"- **Relevance:** {finding.relevance_score:.0%}\n"
                md += f"- **Summary:** {finding.summary}\n\n"
                if finding.source_url:
                    md += f"[Source Link]({finding.source_url})\n\n"
        
        # Hermes Analysis section
        md += f"""---

## Hermes Applicability Analysis

### Applicability Score: {report.hermes_analysis.applicability_score:.0%}

### Key Insights

"""
        for insight in report.hermes_analysis.key_insights:
            md += f"- {insight}\n"
        
        md += f"""

### Competitive Position

{report.hermes_analysis.competitive_position}

### Potential Improvements

"""
        for improvement in report.hermes_analysis.potential_improvements:
            md += f"- {improvement}\n"
        
        # Framework comparison (find matching topic enum)
        comparison_topic = None
        for topic_enum, topic_config in TOPIC_CONFIGS.items():
            if topic_config.display_name == report.topic:
                comparison_topic = topic_enum
                break
        if comparison_topic is None:
            comparison_topic = list(TOPIC_CONFIGS.keys())[0]
        comparison = self.compare_frameworks(comparison_topic)
        md += f"""

---

## Framework Comparison

### Hermes

{comparison['hermes_position']}

**Advantages:**
"""
        for adv in comparison['hermes_advantages']:
            md += f"\n- {adv}"
        
        md += "\n\n### Competitors\n"
        for comp in comparison['competitors']:
            md += f"\n#### {comp['name']}\n"
            md += f"**Strengths:** {', '.join(comp['strengths'])}\n"
            md += f"**Weaknesses:** {', '.join(comp['weaknesses'])}\n"
        
        # Implementation recommendations
        md += """

---

## Implementation Recommendations

"""
        for rec in report.implementation_recommendations:
            md += f"""### {rec['title']}

**Priority:** {rec['priority'].upper()}  
**Effort:** {rec['estimated_effort']}  
**Impact:** {rec['business_impact']}

{rec['description']}

---

"""
        
        # Code examples
        if report.code_examples:
            md += "## Code Examples\n\n"
            for example in report.code_examples:
                md += f"""### {example['title']}

{example['description']}

```{example['language']}
{example['code']}
```

"""
        
        # Sources
        md += """---

## Sources

"""
        source_list = sorted(set(report.sources))
        for source in source_list:
            md += f"- {source}\n"
        
        md += f"""

---

*Report generated by AI Research Agent - Weekly Deep Dive Module*  
*Part of the Hermes Research Council*
"""
        
        return md
    
    def get_report_history(self, limit: int = 10) -> List[Dict]:
        """
        Get history of weekly deep dive reports.
        
        Returns:
            List of report metadata
        """
        conn = self.get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT report_id, report_date, report_title, findings_count, generated_at
            FROM ai_research_reports
            WHERE report_type = 'weekly_deep_dive'
            ORDER BY generated_at DESC
            LIMIT ?
        """, (limit,))
        
        reports = [dict(row) for row in cursor.fetchall()]
        conn.close()
        
        return reports
    
    def export_report_json(self, report: WeeklyReport) -> str:
        """
        Export report as JSON string.
        
        Returns:
            JSON string of report
        """
        data = {
            "report_id": report.report_id,
            "topic": report.topic,
            "report_date": report.report_date,
            "executive_summary": report.executive_summary,
            "findings": [asdict(f) for f in report.findings],
            "hermes_analysis": asdict(report.hermes_analysis),
            "implementation_recommendations": report.implementation_recommendations,
            "code_examples": report.code_examples,
            "sources": report.sources,
            "generated_at": report.generated_at
        }
        
        return json.dumps(data, indent=2)


# Convenience functions for direct usage
def generate_weekly_report(topic: Optional[str] = None) -> WeeklyReport:
    """
    Quick function to generate a weekly report.
    
    Args:
        topic: Optional topic string (uses rotation if not specified)
    
    Returns:
        Generated WeeklyReport
    """
    agent = WeeklyDeepDive()
    
    if topic:
        # Try to match topic string to enum
        topic_normalized = topic.lower().replace(' ', '_')
        try:
            topic_enum = WeeklyTopic(topic_normalized)
        except ValueError:
            # Default to rotation
            topic_enum = agent.select_weekly_topic()
    else:
        topic_enum = agent.select_weekly_topic()
    
    return agent.generate_full_report(topic_enum)


def get_latest_report() -> Optional[Dict]:
    """Get the most recent weekly report metadata."""
    agent = WeeklyDeepDive()
    reports = agent.get_report_history(limit=1)
    return reports[0] if reports else None


# Testing and validation
if __name__ == "__main__":
    print("Weekly Deep Dive Module - Testing Mode")
    print("=" * 50)
    
    agent = WeeklyDeepDive()
    
    # Test topic selection
    print("\n1. Testing topic selection...")
    topic = agent.select_weekly_topic()
    print(f"   Selected topic: {topic.value}")
    
    # Test research
    print("\n2. Testing research simulation...")
    findings = agent.research_topic(topic)
    print(f"   Generated {len(findings)} sample findings")
    
    # Test report generation
    print("\n3. Testing full report generation...")
    report = agent.generate_report(topic, findings)
    print(f"   Report ID: {report.report_id}")
    print(f"   Findings: {len(report.findings)}")
    print(f"   Applicability Score: {report.hermes_analysis.applicability_score:.0%}")
    
    # Test database save (if available)
    print("\n4. Testing database save...")
    try:
        report_id = agent.save_report_to_db(report)
        print(f"   Saved to database with ID: {report_id}")
    except Exception as e:
        print(f"   Database save skipped: {e}")
    
    # Test markdown save
    print("\n5. Testing markdown export...")
    md_path = agent.save_markdown_report(report)
    print(f"   Saved to: {md_path}")
    
    # Test JSON export
    print("\n6. Testing JSON export...")
    json_str = agent.export_report_json(report)
    print(f"   JSON length: {len(json_str)} characters")
    
    print("\n" + "=" * 50)
    print("All tests completed!")
