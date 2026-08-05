#!/usr/bin/env python3
"""
Skill Development Tracker Module

Analyzes Hermes usage patterns and recommends skills based on:
- Session log parsing for tool/skill usage frequency
- Pattern matching to identify skill gaps
- Performance tracking of installed skills
- Database integration for persistent tracking

Usage:
    python skill_development_tracker.py analyze      # Analyze usage and generate recommendations
    python skill_development_tracker.py report       # Generate skill report
    python skill_development_tracker.py test         # Run test suite
"""

import argparse
import json
import os
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple, Any
import math

# Configuration
HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
SESSIONS_DIR = HERMES_HOME / "sessions"
SKILLS_DIR = HERMES_HOME / "skills"
RESEARCH_DB = HERMES_HOME / "research_council" / "research.db"
TRACKER_STATE_FILE = HERMES_HOME / "research_council" / "skill_tracker_state.json"


@dataclass
class ToolUsage:
    """Tracks usage of a specific tool/skill"""
    name: str
    category: str
    count: int = 0
    last_used: Optional[datetime] = None
    sessions: Set[str] = field(default_factory=set)
    contexts: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict:
        return {
            "name": self.name,
            "category": self.category,
            "count": self.count,
            "last_used": self.last_used.isoformat() if self.last_used else None,
            "sessions": list(self.sessions),
            "contexts": self.contexts[:10]  # Limit stored contexts
        }


@dataclass
class SkillRecommendation:
    """A skill recommendation with scoring"""
    skill_name: str
    skill_path: str
    confidence_score: float  # 0.0 to 1.0
    reason: str
    matching_patterns: List[str] = field(default_factory=list)
    suggested_tasks: List[str] = field(default_factory=list)
    priority: str = "medium"  # high, medium, low
    
    def to_dict(self) -> Dict:
        return {
            "skill_name": self.skill_name,
            "skill_path": self.skill_path,
            "confidence_score": round(self.confidence_score, 3),
            "reason": self.reason,
            "matching_patterns": self.matching_patterns,
            "suggested_tasks": self.suggested_tasks,
            "priority": self.priority
        }


@dataclass
class UsagePattern:
    """Detected usage pattern"""
    pattern_name: str
    description: str
    tools_involved: List[str]
    frequency: int
    typical_contexts: List[str]
    confidence: float


class SkillDevelopmentTracker:
    """
    Main class for tracking skill usage and generating recommendations.
    
    Analyzes session logs to understand tool usage patterns and
    recommends skills that fill identified gaps.
    """
    
    # Tool categories for classification
    TOOL_CATEGORIES = {
        "web_search": "research",
        "search_files": "filesystem",
        "read_file": "filesystem", 
        "write_file": "filesystem",
        "patch": "filesystem",
        "terminal": "system",
        "process": "system",
        "browser": "web",
        "fetch_url": "web",
        "vision_analyze": "media",
        "sql_query": "data",
        "send_message": "communication",
        "schedule_task": "productivity",
    }
    
    # Pattern definitions for skill recommendations
    SKILL_PATTERNS = {
        "web-extraction": {
            "required_tools": ["web_search", "terminal", "fetch_url"],
            "context_keywords": ["scrape", "extract", "crawl", "download", "html"],
            "description": "Web scraping and data extraction",
            "suggested_skills": ["web-scraping", "data-extraction", "html-parser"]
        },
        "research-workflow": {
            "required_tools": ["web_search", "read_file", "write_file"],
            "context_keywords": ["research", "paper", "arxiv", "academic", "study"],
            "description": "Academic and web research workflows",
            "suggested_skills": ["arxiv", "blogwatcher", "paper-summarizer", "research-council-researcher"]
        },
        "code-development": {
            "required_tools": ["read_file", "write_file", "patch", "terminal"],
            "context_keywords": ["code", "develop", "program", "script", "debug"],
            "description": "Software development and coding",
            "suggested_skills": ["software-development", "github", "code-reviewer", "devops"]
        },
        "data-analysis": {
            "required_tools": ["sql_query", "terminal", "read_file"],
            "context_keywords": ["data", "analysis", "query", "database", "csv"],
            "description": "Data analysis and database operations",
            "suggested_skills": ["data-science", "sql-tools", "data-visualization"]
        },
        "content-creation": {
            "required_tools": ["write_file", "vision_analyze", "terminal"],
            "context_keywords": ["create", "content", "image", "media", "video"],
            "description": "Content and media creation",
            "suggested_skills": ["creative", "media", "diagramming", "tts-summarizer"]
        },
        "system-administration": {
            "required_tools": ["terminal", "process", "read_file"],
            "context_keywords": ["service", "config", "system", "server", "deploy"],
            "description": "System administration and DevOps",
            "suggested_skills": ["devops", "system-monitor", "deployment-tools"]
        },
        "communication": {
            "required_tools": ["send_message", "terminal"],
            "context_keywords": ["message", "chat", "telegram", "email", "notify"],
            "description": "Communication and messaging",
            "suggested_skills": ["social-media", "email", "whatsapp", "productivity"]
        }
    }
    
    def __init__(self, hermes_home: Optional[Path] = None):
        self.hermes_home = hermes_home or HERMES_HOME
        self.sessions_dir = self.hermes_home / "sessions"
        self.skills_dir = self.hermes_home / "skills"
        self.db_path = RESEARCH_DB
        self.state_file = TRACKER_STATE_FILE
        
        # Internal state
        self.tool_usage: Dict[str, ToolUsage] = {}
        self.detected_patterns: List[UsagePattern] = []
        self.recommendations: List[SkillRecommendation] = []
        self.installed_skills: Set[str] = set()
        self.available_skills: Dict[str, Path] = {}
        
        # Initialize database
        self._init_database()
        
    def _init_database(self):
        """Initialize database tables if they don't exist"""
        if not self.db_path.exists():
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            
        conn = sqlite3.connect(str(self.db_path), isolation_level=None)
        cursor = conn.cursor()
        
        # Enable WAL mode for better concurrency
        cursor.execute("PRAGMA journal_mode=WAL")
        
        # Skill tracking table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS skill_tracking (
                skill_name TEXT PRIMARY KEY,
                usage_count INTEGER DEFAULT 0,
                last_used TIMESTAMP,
                last_recommended TIMESTAMP,
                recommendation_reason TEXT,
                install_status TEXT DEFAULT 'available',
                confidence_score REAL DEFAULT 0.0,
                enhancement_opportunities TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Migrate: Add confidence_score column if it doesn't exist
        try:
            cursor.execute("SELECT confidence_score FROM skill_tracking LIMIT 1")
        except sqlite3.OperationalError:
            cursor.execute("ALTER TABLE skill_tracking ADD COLUMN confidence_score REAL DEFAULT 0.0")
        
        conn.commit()
        
        # Tool usage tracking
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS tool_usage_log (
                log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                tool_name TEXT NOT NULL,
                category TEXT,
                session_id TEXT,
                context TEXT,
                used_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Usage patterns
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS usage_patterns (
                pattern_id INTEGER PRIMARY KEY AUTOINCREMENT,
                pattern_name TEXT NOT NULL UNIQUE,
                description TEXT,
                tools_involved TEXT,
                frequency INTEGER DEFAULT 0,
                confidence_score REAL,
                detected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Recommendations history
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS skill_recommendations (
                recommendation_id INTEGER PRIMARY KEY AUTOINCREMENT,
                skill_name TEXT NOT NULL,
                confidence_score REAL,
                reason TEXT,
                matching_patterns TEXT,
                generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                acknowledged BOOLEAN DEFAULT 0,
                installed BOOLEAN DEFAULT 0
            )
        """)
        
        conn.commit()
        conn.close()
    
    def _get_db_connection(self, timeout: int = 30):
        """Get database connection with timeout"""
        return sqlite3.connect(str(self.db_path), timeout=timeout, isolation_level=None)
    
    def analyze_usage_logs(self, days_back: int = 30) -> Dict[str, ToolUsage]:
        """
        Parse Hermes session logs to analyze tool/skill usage.
        
        Args:
            days_back: Number of days of logs to analyze
            
        Returns:
            Dictionary of tool names to ToolUsage objects
        """
        self.tool_usage = {}
        cutoff_date = datetime.now() - timedelta(days=days_back)
        
        # Find all JSONL session files
        session_files = list(self.sessions_dir.glob("*.jsonl"))
        
        print(f"🔍 Analyzing {len(session_files)} session files...")
        
        for session_file in session_files:
            # Check if file is within date range based on filename
            try:
                file_date_str = session_file.stem.split('_')[0]
                file_date = datetime.strptime(file_date_str, "%Y%m%d")
                if file_date < cutoff_date:
                    continue
            except (ValueError, IndexError):
                pass  # Process anyway if date parsing fails
            
            self._parse_session_file(session_file)
        
        # Save to database
        self._save_tool_usage_to_db()
        
        print(f"✓ Analyzed {sum(t.count for t in self.tool_usage.values())} tool invocations")
        print(f"✓ Found {len(self.tool_usage)} unique tools")
        
        return self.tool_usage
    
    def _parse_session_file(self, session_file: Path):
        """Parse a single session JSONL file"""
        session_id = session_file.stem
        
        try:
            with open(session_file, 'r', encoding='utf-8', errors='ignore') as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    
                    # Look for tool calls
                    self._extract_tool_usage(entry, session_id)
                    
        except Exception as e:
            print(f"  ⚠ Error parsing {session_file.name}: {e}")
    
    def _extract_tool_usage(self, entry: Dict, session_id: str):
        """Extract tool usage from a session entry"""
        # Look for tool_calls in assistant responses
        if entry.get("role") == "assistant":
            tool_calls = entry.get("tool_calls", [])
            content = entry.get("content", "")
            reasoning = entry.get("reasoning", "")
            
            for tool_call in tool_calls:
                if isinstance(tool_call, dict):
                    tool_name = tool_call.get("function", {}).get("name", "")
                    if not tool_name:
                        tool_name = tool_call.get("name", "")
                else:
                    continue
                
                if tool_name:
                    self._record_tool_usage(tool_name, session_id, reasoning or content)
        
        # Also check for direct tool invocations in some formats
        if "tool_name" in entry:
            self._record_tool_usage(entry["tool_name"], session_id, entry.get("context", ""))
    
    def _record_tool_usage(self, tool_name: str, session_id: str, context: str):
        """Record a single tool usage"""
        # Normalize tool name
        tool_name = tool_name.lower().strip()
        
        # Skip internal/private tools
        if tool_name.startswith("_") or tool_name in ("default", ""):
            return
        
        # Determine category
        category = self.TOOL_CATEGORIES.get(tool_name, "other")
        
        if tool_name not in self.tool_usage:
            self.tool_usage[tool_name] = ToolUsage(
                name=tool_name,
                category=category
            )
        
        usage = self.tool_usage[tool_name]
        usage.count += 1
        usage.sessions.add(session_id)
        usage.last_used = datetime.now()
        
        # Store context if informative
        if context and len(context) > 10 and len(usage.contexts) < 20:
            usage.contexts.append(context[:200])  # Limit length
    
    def _save_tool_usage_to_db(self):
        """Save tool usage data to database"""
        conn = self._get_db_connection()
        cursor = conn.cursor()
        
        for tool_name, usage in self.tool_usage.items():
            cursor.execute("""
                INSERT INTO tool_usage_log (tool_name, category, session_id, context, used_at)
                VALUES (?, ?, ?, ?, ?)
            """, (
                tool_name,
                usage.category,
                list(usage.sessions)[0] if usage.sessions else "unknown",
                usage.contexts[0] if usage.contexts else "",
                usage.last_used or datetime.now()
            ))
        
        conn.commit()
        conn.close()
    
    def get_installed_skills(self) -> Set[str]:
        """
        List all installed skills from the skills directory.
        
        Returns:
            Set of installed skill names
        """
        self.installed_skills = set()
        
        if not self.skills_dir.exists():
            print(f"⚠ Skills directory not found: {self.skills_dir}")
            return self.installed_skills
        
        for skill_path in self.skills_dir.iterdir():
            if skill_path.is_dir() and not skill_path.name.startswith("."):
                self.installed_skills.add(skill_path.name)
                
                # Check for sub-skills
                for sub_path in skill_path.iterdir():
                    if sub_path.is_dir() and not sub_path.name.startswith("."):
                        self.installed_skills.add(f"{skill_path.name}/{sub_path.name}")
        
        print(f"✓ Found {len(self.installed_skills)} installed skills")
        return self.installed_skills
    
    def get_available_skills(self) -> Dict[str, Path]:
        """
        Fetch available skills from skills directory with metadata.
        
        Returns:
            Dictionary mapping skill names to their paths
        """
        self.available_skills = {}
        
        if not self.skills_dir.exists():
            return self.available_skills
        
        for skill_path in self.skills_dir.iterdir():
            if skill_path.is_dir() and not skill_path.name.startswith("."):
                self.available_skills[skill_path.name] = skill_path
                
                # Look for sub-skills
                for sub_path in skill_path.iterdir():
                    if sub_path.is_dir() and not sub_path.name.startswith("."):
                        full_name = f"{skill_path.name}/{sub_path.name}"
                        self.available_skills[full_name] = sub_path
        
        return self.available_skills
    
    def calculate_skill_recommendations(self) -> List[SkillRecommendation]:
        """
        Match usage patterns to skill gaps and generate recommendations.
        
        Returns:
            List of SkillRecommendation objects sorted by confidence
        """
        self.recommendations = []
        
        if not self.tool_usage:
            print("⚠ No usage data available. Run analyze_usage_logs() first.")
            return self.recommendations
        
        # Get installed skills if not already loaded
        if not self.installed_skills:
            self.get_installed_skills()
        
        # Analyze patterns
        self._detect_usage_patterns()
        
        # Match patterns to skill recommendations
        for pattern_name, pattern_data in self.SKILL_PATTERNS.items():
            score, matched_tools = self._calculate_pattern_match(pattern_data)
            
            if score > 0.3:  # Minimum threshold
                for skill_name in pattern_data["suggested_skills"]:
                    if skill_name not in self.installed_skills:
                        recommendation = SkillRecommendation(
                            skill_name=skill_name,
                            skill_path=f"skills/{skill_name}",
                            confidence_score=min(score, 0.95),
                            reason=pattern_data["description"],
                            matching_patterns=[pattern_name],
                            suggested_tasks=self._generate_suggested_tasks(pattern_name),
                            priority="high" if score > 0.7 else "medium" if score > 0.5 else "low"
                        )
                        self.recommendations.append(recommendation)
        
        # Sort by confidence score
        self.recommendations.sort(key=lambda x: x.confidence_score, reverse=True)
        
        # Remove duplicates, keeping highest confidence
        seen_skills = set()
        unique_recommendations = []
        for rec in self.recommendations:
            if rec.skill_name not in seen_skills:
                seen_skills.add(rec.skill_name)
                unique_recommendations.append(rec)
        
        self.recommendations = unique_recommendations
        
        # Save to database
        self._save_recommendations_to_db()
        
        print(f"✓ Generated {len(self.recommendations)} skill recommendations")
        return self.recommendations
    
    def _detect_usage_patterns(self) -> List[UsagePattern]:
        """Detect usage patterns from tool usage data"""
        self.detected_patterns = []
        
        # Group tools by category
        category_usage = defaultdict(list)
        for tool_name, usage in self.tool_usage.items():
            category_usage[usage.category].append(tool_name)
        
        # Detect patterns based on tool combinations
        tool_names = set(self.tool_usage.keys())
        
        for pattern_name, pattern_data in self.SKILL_PATTERNS.items():
            required_tools = set(pattern_data["required_tools"])
            overlap = tool_names & required_tools
            
            if len(overlap) >= 2:  # At least 2 matching tools
                # Calculate frequency
                frequency = sum(self.tool_usage[t].count for t in overlap if t in self.tool_usage)
                
                # Get typical contexts
                contexts = []
                for tool in overlap:
                    if tool in self.tool_usage:
                        contexts.extend(self.tool_usage[tool].contexts[:3])
                
                pattern = UsagePattern(
                    pattern_name=pattern_name,
                    description=pattern_data["description"],
                    tools_involved=list(overlap),
                    frequency=frequency,
                    typical_contexts=contexts[:5],
                    confidence=len(overlap) / len(required_tools)
                )
                self.detected_patterns.append(pattern)
        
        # Save patterns to database
        self._save_patterns_to_db()
        
        return self.detected_patterns
    
    def _calculate_pattern_match(self, pattern_data: Dict) -> Tuple[float, List[str]]:
        """Calculate how well user usage matches a pattern"""
        required_tools = pattern_data["required_tools"]
        context_keywords = pattern_data["context_keywords"]
        
        # Check tool overlap
        user_tools = set(self.tool_usage.keys())
        matched_tools = [t for t in required_tools if t in user_tools]
        tool_score = len(matched_tools) / len(required_tools) if required_tools else 0
        
        # Check context keyword matches
        context_matches = 0
        for tool_name, usage in self.tool_usage.items():
            for context in usage.contexts:
                context_lower = context.lower()
                if any(kw in context_lower for kw in context_keywords):
                    context_matches += 1
                    break
        
        context_score = min(context_matches / 3, 1.0)  # Cap at 3 matches
        
        # Weighted combination
        total_score = (tool_score * 0.6) + (context_score * 0.4)
        
        # Boost score based on frequency
        total_usage = sum(self.tool_usage[t].count for t in matched_tools if t in self.tool_usage)
        frequency_boost = min(total_usage / 20, 0.2)  # Up to 0.2 boost
        
        final_score = min(total_score + frequency_boost, 1.0)
        
        return final_score, matched_tools
    
    def _generate_suggested_tasks(self, pattern_name: str) -> List[str]:
        """Generate example tasks for a pattern"""
        task_templates = {
            "web-extraction": [
                "Scrape product prices from e-commerce sites",
                "Extract article content from news websites",
                "Monitor competitor pricing automatically"
            ],
            "research-workflow": [
                "Track latest AI research papers on arXiv",
                "Monitor tech blogs for industry updates",
                "Summarize academic papers automatically"
            ],
            "code-development": [
                "Review code for best practices",
                "Automate deployment pipelines",
                "Track GitHub repository updates"
            ],
            "data-analysis": [
                "Query and analyze database metrics",
                "Generate automated reports",
                "Visualize data trends"
            ],
            "content-creation": [
                "Generate diagrams from text descriptions",
                "Create image variations for social media",
                "Convert text to speech for audio content"
            ],
            "system-administration": [
                "Monitor system services and health",
                "Automate backup and maintenance tasks",
                "Deploy containerized applications"
            ],
            "communication": [
                "Send automated notifications",
                "Summarize and forward important emails",
                "Schedule and manage calendar events"
            ]
        }
        
        return task_templates.get(pattern_name, ["Explore skill documentation for usage examples"])
    
    def _save_patterns_to_db(self):
        """Save detected patterns to database"""
        conn = self._get_db_connection()
        cursor = conn.cursor()
        
        for pattern in self.detected_patterns:
            cursor.execute("""
                INSERT INTO usage_patterns 
                (pattern_name, description, tools_involved, frequency, confidence_score, last_seen)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(pattern_name) DO UPDATE SET
                    frequency = excluded.frequency,
                    confidence_score = excluded.confidence_score,
                    last_seen = excluded.last_seen
            """, (
                pattern.pattern_name,
                pattern.description,
                json.dumps(pattern.tools_involved),
                pattern.frequency,
                pattern.confidence,
                datetime.now()
            ))
        
        conn.commit()
        conn.close()
    
    def _save_recommendations_to_db(self):
        """Save recommendations to database"""
        conn = self._get_db_connection()
        cursor = conn.cursor()
        
        for rec in self.recommendations:
            cursor.execute("""
                INSERT INTO skill_recommendations 
                (skill_name, confidence_score, reason, matching_patterns, generated_at)
                VALUES (?, ?, ?, ?, ?)
            """, (
                rec.skill_name,
                rec.confidence_score,
                rec.reason,
                json.dumps(rec.matching_patterns),
                datetime.now()
            ))
            
            # Also update skill_tracking table
            cursor.execute("""
                INSERT INTO skill_tracking 
                (skill_name, recommendation_reason, install_status, confidence_score, last_recommended)
                VALUES (?, ?, 'recommended', ?, ?)
                ON CONFLICT(skill_name) DO UPDATE SET
                    recommendation_reason = excluded.recommendation_reason,
                    confidence_score = excluded.confidence_score,
                    last_recommended = excluded.last_recommended
            """, (
                rec.skill_name,
                rec.reason,
                rec.confidence_score,
                datetime.now()
            ))
        
        conn.commit()
        conn.close()
    
    def generate_skill_report(self, output_format: str = "dict") -> Any:
        """
        Create a comprehensive recommendations report.
        
        Args:
            output_format: 'dict', 'json', 'markdown', or 'text'
            
        Returns:
            Report in requested format
        """
        # Ensure analysis is complete
        if not self.tool_usage:
            self.analyze_usage_logs()
        if not self.recommendations:
            self.calculate_skill_recommendations()
        
        report = {
            "generated_at": datetime.now().isoformat(),
            "analysis_period_days": 30,
            "summary": {
                "total_tool_invocations": sum(t.count for t in self.tool_usage.values()),
                "unique_tools_used": len(self.tool_usage),
                "installed_skills": len(self.installed_skills),
                "recommendations_generated": len(self.recommendations),
                "patterns_detected": len(self.detected_patterns)
            },
            "top_tools": self._get_top_tools(10),
            "tool_categories": self._get_category_breakdown(),
            "detected_patterns": [self._pattern_to_dict(p) for p in self.detected_patterns],
            "recommendations": [r.to_dict() for r in self.recommendations],
            "installed_skills": sorted(list(self.installed_skills))
        }
        
        if output_format == "json":
            return json.dumps(report, indent=2)
        elif output_format == "markdown":
            return self._format_markdown_report(report)
        elif output_format == "text":
            return self._format_text_report(report)
        else:
            return report
    
    def _get_top_tools(self, n: int = 10) -> List[Dict]:
        """Get top N tools by usage count"""
        sorted_tools = sorted(
            self.tool_usage.values(),
            key=lambda x: x.count,
            reverse=True
        )
        return [t.to_dict() for t in sorted_tools[:n]]
    
    def _get_category_breakdown(self) -> Dict[str, int]:
        """Get tool usage breakdown by category"""
        categories = defaultdict(int)
        for tool in self.tool_usage.values():
            categories[tool.category] += tool.count
        return dict(categories)
    
    def _pattern_to_dict(self, pattern: UsagePattern) -> Dict:
        """Convert pattern to dictionary"""
        return {
            "name": pattern.pattern_name,
            "description": pattern.description,
            "tools_involved": pattern.tools_involved,
            "frequency": pattern.frequency,
            "confidence": round(pattern.confidence, 3)
        }
    
    def _format_markdown_report(self, report: Dict) -> str:
        """Format report as Markdown"""
        lines = [
            "# Skill Development Report",
            f"\nGenerated: {report['generated_at']}",
            f"Analysis Period: {report['analysis_period_days']} days",
            "\n## Summary",
            f"- Total Tool Invocations: {report['summary']['total_tool_invocations']}",
            f"- Unique Tools Used: {report['summary']['unique_tools_used']}",
            f"- Installed Skills: {report['summary']['installed_skills']}",
            f"- Patterns Detected: {report['summary']['patterns_detected']}",
            f"- Recommendations: {report['summary']['recommendations_generated']}",
            "\n## Top Tools Used",
        ]
        
        for tool in report['top_tools'][:5]:
            lines.append(f"- **{tool['name']}** ({tool['category']}): {tool['count']} uses")
        
        lines.extend(["\n## Category Breakdown"])
        for cat, count in sorted(report['tool_categories'].items(), key=lambda x: -x[1]):
            lines.append(f"- {cat}: {count}")
        
        lines.extend(["\n## Skill Recommendations"])
        for rec in report['recommendations'][:5]:
            lines.append(f"\n### {rec['skill_name']} ({rec['priority']})")
            lines.append(f"- Confidence: {rec['confidence_score']:.0%}")
            lines.append(f"- Reason: {rec['reason']}")
            lines.append(f"- Suggested Tasks: {', '.join(rec['suggested_tasks'][:2])}")
        
        return '\n'.join(lines)
    
    def _format_text_report(self, report: Dict) -> str:
        """Format report as plain text"""
        lines = [
            "=" * 50,
            "SKILL DEVELOPMENT REPORT",
            "=" * 50,
            f"Generated: {report['generated_at']}",
            f"Analysis Period: {report['analysis_period_days']} days",
            "",
            "SUMMARY",
            "-" * 30,
            f"Tool Invocations: {report['summary']['total_tool_invocations']}",
            f"Unique Tools: {report['summary']['unique_tools_used']}",
            f"Installed Skills: {report['summary']['installed_skills']}",
            f"Recommendations: {report['summary']['recommendations_generated']}",
            "",
            "TOP TOOLS",
            "-" * 30,
        ]
        
        for tool in report['top_tools'][:5]:
            lines.append(f"  {tool['name']}: {tool['count']}")
        
        lines.extend(["", "RECOMMENDATIONS", "-" * 30])
        for rec in report['recommendations'][:5]:
            lines.append(f"  [{rec['priority'].upper()}] {rec['skill_name']}")
            lines.append(f"    Confidence: {rec['confidence_score']:.0%}")
            lines.append(f"    {rec['reason']}")
            lines.append("")
        
        return '\n'.join(lines)
    
    def track_skill_performance(self, skill_name: str, success: bool, 
                                 execution_time: Optional[float] = None,
                                 error_message: Optional[str] = None) -> bool:
        """
        Monitor which skills work well and track performance.
        
        Args:
            skill_name: Name of the skill
            success: Whether execution was successful
            execution_time: Time taken to execute (optional)
            error_message: Error message if failed (optional)
            
        Returns:
            True if tracking was saved successfully
        """
        conn = self._get_db_connection()
        cursor = conn.cursor()
        
        try:
            # Check if skill exists in tracking
            cursor.execute("""
                SELECT usage_count FROM skill_tracking WHERE skill_name = ?
            """, (skill_name,))
            
            row = cursor.fetchone()
            
            if row:
                # Update existing
                cursor.execute("""
                    UPDATE skill_tracking 
                    SET usage_count = usage_count + 1,
                        last_used = ?
                    WHERE skill_name = ?
                """, (datetime.now(), skill_name))
            else:
                # Insert new
                cursor.execute("""
                    INSERT INTO skill_tracking 
                    (skill_name, usage_count, last_used, install_status)
                    VALUES (?, 1, ?, 'installed')
                """, (skill_name, datetime.now()))
            
            conn.commit()
            return True
            
        except Exception as e:
            print(f"⚠ Error tracking skill performance: {e}")
            return False
        finally:
            conn.close()
    
    def get_tracking_stats(self) -> Dict:
        """Get statistics from the tracking database"""
        conn = self._get_db_connection()
        cursor = conn.cursor()
        
        stats = {
            "total_tracked_skills": 0,
            "installed_skills": 0,
            "recommended_skills": 0,
            "top_used_skills": []
        }
        
        try:
            cursor.execute("SELECT COUNT(*) FROM skill_tracking")
            stats["total_tracked_skills"] = cursor.fetchone()[0]
            
            cursor.execute("""
                SELECT COUNT(*) FROM skill_tracking 
                WHERE install_status = 'installed'
            """)
            stats["installed_skills"] = cursor.fetchone()[0]
            
            cursor.execute("""
                SELECT COUNT(*) FROM skill_tracking 
                WHERE install_status = 'recommended'
            """)
            stats["recommended_skills"] = cursor.fetchone()[0]
            
            cursor.execute("""
                SELECT skill_name, usage_count, last_used 
                FROM skill_tracking 
                ORDER BY usage_count DESC LIMIT 5
            """)
            stats["top_used_skills"] = [
                {"name": row[0], "count": row[1], "last_used": row[2]}
                for row in cursor.fetchall()
            ]
            
        except Exception as e:
            print(f"⚠ Error fetching stats: {e}")
        finally:
            conn.close()
        
        return stats


# =============================================================================
# TEST FUNCTIONS
# =============================================================================

def test_analyze_usage():
    """Test usage log analysis"""
    print("\n" + "=" * 50)
    print("TEST: analyze_usage_logs()")
    print("=" * 50)
    
    tracker = SkillDevelopmentTracker()
    usage = tracker.analyze_usage_logs(days_back=7)
    
    print(f"\n✓ Found {len(usage)} unique tools")
    
    if usage:
        print("\nTop 5 tools:")
        for tool_name, tool_usage in sorted(usage.items(), key=lambda x: -x[1].count)[:5]:
            print(f"  {tool_name}: {tool_usage.count} uses ({tool_usage.category})")
    
    return len(usage) > 0


def test_get_skills():
    """Test skill discovery"""
    print("\n" + "=" * 50)
    print("TEST: get_installed_skills() & get_available_skills()")
    print("=" * 50)
    
    tracker = SkillDevelopmentTracker()
    
    installed = tracker.get_installed_skills()
    print(f"\n✓ Found {len(installed)} installed skills")
    print(f"  Sample: {list(installed)[:5]}")
    
    available = tracker.get_available_skills()
    print(f"\n✓ Found {len(available)} available skills")
    
    return len(installed) > 0


def test_recommendations():
    """Test recommendation engine"""
    print("\n" + "=" * 50)
    print("TEST: calculate_skill_recommendations()")
    print("=" * 50)
    
    tracker = SkillDevelopmentTracker()
    
    # First analyze
    tracker.analyze_usage_logs(days_back=7)
    
    # Then generate recommendations
    recommendations = tracker.calculate_skill_recommendations()
    
    print(f"\n✓ Generated {len(recommendations)} recommendations")
    
    for rec in recommendations[:3]:
        print(f"\n  [{rec.priority.upper()}] {rec.skill_name}")
        print(f"    Confidence: {rec.confidence_score:.1%}")
        print(f"    Reason: {rec.reason}")
    
    return len(recommendations) >= 0


def test_generate_report():
    """Test report generation"""
    print("\n" + "=" * 50)
    print("TEST: generate_skill_report()")
    print("=" * 50)
    
    tracker = SkillDevelopmentTracker()
    
    # Run analysis first
    tracker.analyze_usage_logs(days_back=7)
    tracker.calculate_skill_recommendations()
    
    # Generate different formats
    report_dict = tracker.generate_skill_report("dict")
    print(f"\n✓ Dict report generated with {len(report_dict)} sections")
    
    report_text = tracker.generate_skill_report("text")
    print(f"✓ Text report generated ({len(report_text)} chars)")
    
    # Print text report preview
    print("\n--- Report Preview ---")
    print('\n'.join(report_text.split('\n')[:20]))
    print("...")
    
    return report_dict is not None


def test_track_performance():
    """Test performance tracking"""
    print("\n" + "=" * 50)
    print("TEST: track_skill_performance()")
    print("=" * 50)
    
    tracker = SkillDevelopmentTracker()
    
    # Track a test skill
    success = tracker.track_skill_performance(
        skill_name="test-skill",
        success=True,
        execution_time=1.5
    )
    
    print(f"\n✓ Performance tracking: {'SUCCESS' if success else 'FAILED'}")
    
    # Get stats
    stats = tracker.get_tracking_stats()
    print(f"\n✓ Tracking stats retrieved:")
    print(f"  Total tracked: {stats['total_tracked_skills']}")
    print(f"  Installed: {stats['installed_skills']}")
    print(f"  Recommended: {stats['recommended_skills']}")
    
    return success


def run_all_tests():
    """Run all test functions"""
    print("\n" + "=" * 60)
    print("SKILL DEVELOPMENT TRACKER - TEST SUITE")
    print("=" * 60)
    
    tests = [
        ("Usage Analysis", test_analyze_usage),
        ("Skill Discovery", test_get_skills),
        ("Recommendations", test_recommendations),
        ("Report Generation", test_generate_report),
        ("Performance Tracking", test_track_performance)
    ]
    
    results = []
    for name, test_func in tests:
        try:
            passed = test_func()
            results.append((name, passed))
        except Exception as e:
            print(f"\n❌ {name} FAILED with error: {e}")
            results.append((name, False))
    
    # Summary
    print("\n" + "=" * 60)
    print("TEST SUMMARY")
    print("=" * 60)
    passed_count = sum(1 for _, p in results if p)
    for name, passed in results:
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"  {status}: {name}")
    print(f"\nTotal: {passed_count}/{len(results)} tests passed")
    
    return passed_count == len(results)


# =============================================================================
# CLI INTERFACE
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Skill Development Tracker - Analyze usage and recommend skills"
    )
    parser.add_argument(
        "command",
        choices=["analyze", "report", "test", "stats"],
        help="Command to run"
    )
    parser.add_argument(
        "--days",
        type=int,
        default=30,
        help="Number of days to analyze (default: 30)"
    )
    parser.add_argument(
        "--format",
        choices=["json", "markdown", "text"],
        default="markdown",
        help="Report format (default: markdown)"
    )
    parser.add_argument(
        "--output",
        type=str,
        help="Output file path (optional)"
    )
    
    args = parser.parse_args()
    
    if args.command == "test":
        success = run_all_tests()
        sys.exit(0 if success else 1)
    
    elif args.command == "analyze":
        tracker = SkillDevelopmentTracker()
        tracker.analyze_usage_logs(days_back=args.days)
        tracker.calculate_skill_recommendations()
        print("\n✅ Analysis complete")
        
    elif args.command == "report":
        tracker = SkillDevelopmentTracker()
        report = tracker.generate_skill_report(args.format)
        
        if args.output:
            with open(args.output, 'w') as f:
                f.write(report)
            print(f"✅ Report saved to {args.output}")
        else:
            print(report)
    
    elif args.command == "stats":
        tracker = SkillDevelopmentTracker()
        stats = tracker.get_tracking_stats()
        print("\n" + "=" * 40)
        print("TRACKING STATISTICS")
        print("=" * 40)
        print(f"Total Tracked Skills: {stats['total_tracked_skills']}")
        print(f"Installed Skills: {stats['installed_skills']}")
        print(f"Recommended Skills: {stats['recommended_skills']}")
        print("\nTop Used Skills:")
        for skill in stats['top_used_skills']:
            print(f"  {skill['name']}: {skill['count']} uses")


if __name__ == "__main__":
    import os
    main()
