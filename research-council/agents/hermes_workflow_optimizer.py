#!/usr/bin/env python3
"""
Hermes Workflow Optimizer
Deep analysis of brainstorm.md for automation opportunities and implementation roadmaps
"""

import json
import sqlite3
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Optional, Any, Tuple
from dataclasses import dataclass, asdict

HERMES_HOME = Path.home() / ".hermes"
BRAINSTORM_FILE = HERMES_HOME / "brainstorm.md"
RESEARCH_DB = HERMES_HOME / "research_council" / "research.db"


@dataclass
class ProjectAnalysis:
    """Detailed project analysis"""
    title: str
    description: str
    complexity: str  # simple, medium, complex, strategic
    estimated_hours: int
    prerequisites: List[str]
    required_skills: List[str]
    hermes_components: List[str]
    automation_value: str  # "high", "medium", "low"
    time_saved_per_week: str
    quick_win: bool  # Can be done in < 1 day
    strategic: bool  # Long-term important
    dependencies: List[str]  # Other projects this depends on
    blocked_by: List[str]  # Blocking prerequisites


@dataclass
class MultiAgentConfig:
    """Recommended multi-agent setup"""
    config_name: str
    use_case: str
    agents: List[Dict[str, Any]]  # Agent definitions
    communication_pattern: str  # hub_and_spoke, mesh, chain, etc.
    recommended_councils: List[str]
    estimated_setup_time: str
    complexity: str


class WorkflowOptimizer:
    """
    Optimizes Hermes workflows by analyzing brainstorm.md and suggesting
    multi-agent configurations and implementation roadmaps.
    """
    
    # Skill mappings from brainstorm tags
    SKILL_MAPPINGS = {
        "email": ["google-workspace", "email-automation", "imap-tools"],
        "calendar": ["google-workspace", "calendar-tools", "scheduling"],
        "drive": ["google-workspace", "drive-automation", "file-management"],
        "slack": ["slack", "messaging", "notifications"],
        "discord": ["discord", "messaging", "notifications"],
        "telegram": ["telegram-bot", "gateway", "messaging"],
        "security": ["security-council", "vulnerability-scan", "audit-tools"],
        "ml": ["mlops", "huggingface", "pytorch", "sklearn"],
        "automation": ["cron-automation", "workflow-orchestration", "task-scheduler"],
        "document": ["docorg", "markdown-tools", "pandoc"],
        "project": ["linear", "github-issues", "todo-management", "planning"],
        "ocr": ["ocr-and-documents", "vision", "document-parser"],
        "web": ["web-scraping", "browser-automation", "api-integration"],
        "api": ["api-integration", "webhook", "mcp"],
    }
    
    # Component options for projects
    HERMES_COMPONENTS = {
        "council_architecture": "Use multi-council pattern (Security/Ops/Research)",
        "gateway_integration": "Connect via Telegram/Discord/Slack gateway",
        "cron_scheduling": "Schedule via existing cron infrastructure",
        "skill_marketplace": "Leverage existing skills (~124 available)",
        "drive_sync": "Use Google Drive automation for storage",
        "briefing_integration": "Add updates to daily morning/evening briefings",
        "database_storage": "Use research.db or SQLite for persistence",
        "subagent_delegation": "Use delegate_task for parallel work",
        "mcp_tools": "Model Context Protocol for external tools",
        "code_execution": "Use execute_code sandbox for scripts"
    }
    
    def __init__(self, db_path: str = None):
        self.db_path = Path(db_path) if db_path else RESEARCH_DB
        self.projects: List[ProjectAnalysis] = []
        self._init_database()
    
    def _init_database(self):
        """Create workflow optimization tables"""
        conn = sqlite3.connect(str(self.db_path))
        
        conn.execute("""
            CREATE TABLE IF NOT EXISTS workflow_optimization (
                project_id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_name TEXT NOT NULL,
                complexity TEXT,
                estimated_hours INTEGER,
                automation_value TEXT,
                time_saved_weekly TEXT,
                status TEXT DEFAULT 'proposed', -- proposed, in_progress, completed, on_hold
                priority_score REAL,
                quick_win BOOLEAN,
                strategic BOOLEAN,
                implementation_order INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        conn.execute("""
            CREATE TABLE IF NOT EXISTS multi_agent_configs (
                config_id INTEGER PRIMARY KEY AUTOINCREMENT,
                config_name TEXT NOT NULL,
                use_case TEXT,
                agents_json TEXT, -- JSON array of agent definitions
                communication_pattern TEXT,
                recommended_councils TEXT, -- JSON array
                estimated_setup_time TEXT,
                complexity TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_suggestions (
                suggestion_id INTEGER PRIMARY KEY AUTOINCREMENT,
                suggestion_type TEXT, -- quick_win, skill_learning, project_start
                title TEXT NOT NULL,
                description TEXT,
                estimated_time TEXT,
                command_or_action TEXT,
                generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                shown_at TIMESTAMP,
                completed BOOLEAN DEFAULT 0
            )
        """)
        
        conn.commit()
        conn.close()
    
    def deep_parse_brainstorm(self) -> List[ProjectAnalysis]:
        """
        Deep semantic parsing of brainstorm.md for project details.
        """
        content = BRAINSTORM_FILE.read_text()
        projects = []
        
        # Find project sections (### headers)
        project_sections = re.findall(
            r'###\s+([^\n]+)\n\*\*Status:\*\*\s*([^\n]+)(.*?)(?=###|\Z)',
            content,
            re.DOTALL
        )
        
        for title, status, body in project_sections:
            title = title.strip()
            status = status.strip()
            
            # Skip already implemented projects
            if "✅ Implemented" in status:
                continue
            
            # Extract tags from body
            tags = self._extract_tags(body)
            
            # Analyze complexity
            complexity = self._estimate_complexity(title, body, tags)
            
            # Estimate hours
            hours = self._estimate_hours(complexity)
            
            # Calculate automation value
            auto_value, time_saved = self._calculate_automation_value(title, body, tags)
            
            # Check if quick win
            quick_win = complexity == "simple" and hours <= 8
            
            # Check if strategic
            strategic = self._is_strategic(title, body)
            
            # Get required skills
            skills = []
            for tag in tags:
                skills.extend(self.SKILL_MAPPINGS.get(tag, []))
            skills = list(set(skills))
            
            # Recommend Hermes components
            components = self._recommend_components(tags, complexity)
            
            # Find dependencies
            prereqs, blocked = self._find_dependencies(title, body, content)
            
            project = ProjectAnalysis(
                title=title,
                description=body[:500].strip(),
                complexity=complexity,
                estimated_hours=hours,
                prerequisites=prereqs,
                required_skills=skills,
                hermes_components=components,
                automation_value=auto_value,
                time_saved_per_week=time_saved,
                quick_win=quick_win,
                strategic=strategic,
                dependencies=prereqs,
                blocked_by=blocked
            )
            
            projects.append(project)
            self._save_project_analysis(project)
        
        self.projects = projects
        return projects
    
    def _extract_tags(self, text: str) -> List[str]:
        """Extract technology tags from project description"""
        text_lower = text.lower()
        tags = []
        
        for tag in self.SKILL_MAPPINGS.keys():
            if tag in text_lower:
                tags.append(tag)
        
        return tags
    
    def _estimate_complexity(self, title: str, body: str, tags: List[str]) -> str:
        """Estimate project complexity"""
        text = (title + " " + body).lower()
        
        # Complex indicators
        complex_indicators = ["multi-council", "organization", "infrastructure", "framework", "platform"]
        if any(ind in text for ind in complex_indicators):
            return "complex"
        
        # Strategic indicators
        if any(word in text for word in ["pmorg", "organization", "system"]):
            return "strategic"
        
        # Medium indicators
        medium_indicators = ["integration", "automation", "bot", "api", "workflow"]
        if any(ind in text for ind in medium_indicators):
            return "medium"
        
        return "simple"
    
    def _estimate_hours(self, complexity: str) -> int:
        """Estimate implementation hours"""
        estimates = {
            "simple": 4,
            "medium": 16,
            "complex": 40,
            "strategic": 80
        }
        return estimates.get(complexity, 16)
    
    def _calculate_automation_value(self, title: str, body: str, tags: List[str]) -> Tuple[str, str]:
        """Calculate automation value and time saved"""
        text = (title + " " + body).lower()
        
        # High value indicators
        high_value = ["daily", "automated", "digest", "notification", "real-time", "security"]
        if any(hv in text for hv in high_value):
            return "high", "5-10 hours/week"
        
        # Medium value
        medium_value = ["tracking", "monitoring", "organization", "integration"]
        if any(mv in text for mv in medium_value):
            return "medium", "2-5 hours/week"
        
        return "low", "< 2 hours/week"
    
    def _is_strategic(self, title: str, body: str) -> bool:
        """Determine if project is strategic/long-term"""
        strategic_keywords = ["organization", "platform", "framework", "pmorg", "council"]
        text = (title + " " + body).lower()
        return any(sk in text for sk in strategic_keywords)
    
    def _recommend_components(self, tags: List[str], complexity: str) -> List[str]:
        """Recommend Hermes components for project"""
        components = []
        
        if complexity in ["complex", "strategic"]:
            components.append(self.HERMES_COMPONENTS["council_architecture"])
        
        if "slack" in tags or "discord" in tags or "telegram" in tags:
            components.append(self.HERMES_COMPONENTS["gateway_integration"])
        
        if "automation" in tags:
            components.append(self.HERMES_COMPONENTS["cron_scheduling"])
        
        if complexity == "simple":
            components.append(self.HERMES_COMPONENTS["skill_marketplace"])
        
        if "drive" in tags:
            components.append(self.HERMES_COMPONENTS["drive_sync"])
        
        if "daily" in tags or "briefing" in tags:
            components.append(self.HERMES_COMPONENTS["briefing_integration"])
        
        if "ml" in tags:
            components.append(self.HERMES_COMPONENTS["code_execution"])
        
        return components
    
    def _find_dependencies(self, title: str, body: str, full_content: str) -> Tuple[List[str], List[str]]:
        """Find project dependencies and blockers"""
        prereqs = []
        blocked = []
        
        text = (title + " " + body).lower()
        
        # Check for common dependencies
        if any(word in text for word in ["email digest", "notification"]):
            prereqs.append("Gmail automation setup")
        
        if any(word in text for word in ["security council"]):
            prereqs.append("Security Council deployed (✅)")
        
        if "pmorg" in text or "project management" in text:
            prereqs.append("Linear or GitHub integration (optional)")
            blocked.append("Requires data model design")
        
        if "bot" in text:
            prereqs.append("Telegram/Discord bot tokens")
        
        return prereqs, blocked
    
    def suggest_multi_agent_configs(self) -> List[MultiAgentConfig]:
        """
        Suggest multi-agent configurations for complex projects.
        """
        configs = []
        
        # PMOrg Configuration
        pmorg_config = MultiAgentConfig(
            config_name="PMOrg Project Management System",
            use_case="Unified project tracking across all councils",
            agents=[
                {"name": "pm_planner", "role": "Project planner and roadmap manager", "council": "Research"},
                {"name": "pm_tracker", "role": "Task tracking and status updates", "council": "Operations"},
                {"name": "pm_reporter", "role": "Generate burndown charts and reports", "council": "Research"},
                {"name": "pm_coordinator", "role": "Cross-council dependency coordination", "council": "Operations"}
            ],
            communication_pattern="hub_and_spoke",
            recommended_councils=["Operations", "Research"],
            estimated_setup_time="2-3 days",
            complexity="complex"
        )
        configs.append(pmorg_config)
        
        # Daily Briefing System
        briefing_config = MultiAgentConfig(
            config_name="Intelligent Daily Briefing System",
            use_case="Multi-source daily updates",
            agents=[
                {"name": "calendar_agent", "role": "Monitor and parse calendar invites", "council": "Operations"},
                {"name": "email_agent", "role": "Process email digests and newsletters", "council": "Operations"},
                {"name": "intel_agent", "role": "Aggregate AI research findings", "council": "Research"},
                {"name": "briefing_writer", "role": "Compose unified morning/evening briefings", "council": "Research"}
            ],
            communication_pattern="pipeline",
            recommended_councils=["Operations", "Research"],
            estimated_setup_time="1-2 days",
            complexity="medium"
        )
        configs.append(briefing_config)
        
        # Security Monitoring
        security_config = MultiAgentConfig(
            config_name="Enhanced Security Monitoring",
            use_case="Proactive security with auto-remediation",
            agents=[
                {"name": "security_auditor", "role": "Daily security audits", "council": "Security"},
                {"name": "threat_sentinel", "role": "Real-time threat monitoring", "council": "Security"},
                {"name": "auto_remediator", "role": "Execute approved remediation", "council": "Security"},
                {"name": "compliance_archivist", "role": "Document security posture", "council": "Security"}
            ],
            communication_pattern="hierarchical",
            recommended_councils=["Security"],
            estimated_setup_time="Already deployed (✅)",
            complexity="complex"
        )
        configs.append(security_config)
        
        return configs
    
    def generate_implementation_roadmap(self) -> str:
        """
        Generate prioritized implementation roadmap.
        """
        if not self.projects:
            self.deep_parse_brainstorm()
        
        # Sort projects: quick wins first, then by value
        sorted_projects = sorted(
            self.projects,
            key=lambda p: (
                not p.quick_win,  # Quick wins first
                p.automation_value != "high",  # High value next
                p.estimated_hours
            )
        )
        
        lines = [
            "# 🎯 Hermes Implementation Roadmap",
            "",
            f"**Generated:** {datetime.now().strftime('%A, %B %d, %Y')}",
            f"**Projects Analyzed:** {len(sorted_projects)}",
            "",
            "---",
            "",
            "## 🚀 Quick Wins (Do First)",
            ""
        ]
        
        quick_wins = [p for p in sorted_projects if p.quick_win]
        for i, project in enumerate(quick_wins[:3], 1):
            lines.extend([
                f"{i}. **{project.title}**",
                f"   ⏱️  {project.estimated_hours} hours | 💰 {project.automation_value} value ({project.time_saved_per_week})",
                f"   🔧 Skills: {', '.join(project.required_skills[:3])}",
                ""
            ])
        
        # Strategic projects
        lines.extend([
            "## 🏗️ Strategic Projects (High Impact)",
            ""
        ])
        
        strategic = [p for p in sorted_projects if p.strategic and not p.quick_win]
        for i, project in enumerate(strategic[:3], 1):
            lines.extend([
                f"{i}. **{project.title}**",
                f"   ⏱️  {project.estimated_hours} hours | Complexity: {project.complexity}",
                f"   🎯 Components: {', '.join(project.hermes_components[:2])}",
                ""
            ])
        
        # By complexity
        lines.extend([
            "## 📋 All Projects by Complexity",
            ""
        ])
        
        for complexity in ["simple", "medium", "complex", "strategic"]:
            projects_of_type = [p for p in sorted_projects if p.complexity == complexity]
            if projects_of_type:
                lines.append(f"### {complexity.title()} ({len(projects_of_type)} projects)")
                for p in projects_of_type:
                    icon = "✅" if p.quick_win else "🎯" if p.strategic else "⏳"
                    lines.append(f"{icon} {p.title} ({p.estimated_hours}h)")
                lines.append("")
        
        # Multi-agent configs
        lines.extend([
            "## 🤖 Recommended Multi-Agent Configurations",
            ""
        ])
        
        configs = self.suggest_multi_agent_configs()
        for config in configs:
            lines.extend([
                f"### {config.config_name}",
                f"**Use Case:** {config.use_case}",
                f"**Pattern:** {config.communication_pattern}",
                f"**Time:** {config.estimated_setup_time}",
                "",
                "**Agents:**"
            ])
            for agent in config.agents:
                lines.append(f"- **{agent['name']}** ({agent['council']} Council): {agent['role']}")
            lines.append("")
        
        # Footer
        lines.extend([
            "---",
            "",
            f"*Next: Run `hermes_workflow_optimizer.py generate_daily_suggestion` for actionable next steps*",
            f"*Workflow Optimizer | Research Council*"
        ])
        
        return '\n'.join(lines)
    
    def generate_daily_suggestion(self) -> Dict[str, Any]:
        """
        Generate one actionable suggestion for today.
        """
        if not self.projects:
            self.deep_parse_brainstorm()
        
        # Pick highest priority uncompleted project
        quick_wins = [p for p in self.projects if p.quick_win]
        
        if quick_wins:
            project = quick_wins[0]
            return {
                "type": "quick_win",
                "title": f"Complete: {project.title}",
                "description": f"Estimated {project.estimated_hours} hours. Skills needed: {', '.join(project.required_skills[:3])}",
                "estimated_time": f"{project.estimated_hours} hours",
                "command_or_action": f"Start with: hermes skills install {project.required_skills[0] if project.required_skills else 'relevant-skill'}",
                "auto_value": project.automation_value,
                "time_saved": project.time_saved_per_week
            }
        
        # If no quick wins, suggest learning a skill
        all_skills = []
        for p in self.projects:
            all_skills.extend(p.required_skills)
        
        from collections import Counter
        skill_counts = Counter(all_skills)
        top_skill = skill_counts.most_common(1)[0] if skill_counts else ("web-scraping", 1)
        
        return {
            "type": "skill_learning",
            "title": f"Learn: {top_skill[0]}",
            "description": f"Required by {top_skill[1]} projects in your roadmap",
            "estimated_time": "30 minutes",
            "command_or_action": f"hermes skills view {top_skill[0]} && hermes skills enable {top_skill[0]}"
        }
    
    def _save_project_analysis(self, project: ProjectAnalysis):
        """Save analysis to database"""
        try:
            conn = sqlite3.connect(str(self.db_path))
            conn.execute("""
                INSERT INTO workflow_optimization 
                (project_name, complexity, estimated_hours, automation_value,
                 time_saved_weekly, quick_win, strategic, priority_score)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                project.title[:100],
                project.complexity,
                project.estimated_hours,
                project.automation_value,
                project.time_saved_per_week,
                project.quick_win,
                project.strategic,
                1.0 if project.quick_win else 0.5
            ))
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"  Error saving project: {e}")


def main():
    import argparse
    
    parser = argparse.ArgumentParser(description="Hermes Workflow Optimizer")
    parser.add_argument("command", choices=["analyze", "roadmap", "configs", "suggest", "stats"])
    
    args = parser.parse_args()
    
    optimizer = WorkflowOptimizer()
    
    if args.command == "analyze":
        projects = optimizer.deep_parse_brainstorm()
        print(f"Analyzed {len(projects)} projects:")
        for p in projects:
            icon = "✅" if p.quick_win else "🎯" if p.strategic else "⏳"
            print(f"  {icon} {p.title} ({p.complexity}, {p.estimated_hours}h)")
    
    elif args.command == "roadmap":
        roadmap = optimizer.generate_implementation_roadmap()
        print(roadmap)
    
    elif args.command == "configs":
        configs = optimizer.suggest_multi_agent_configs()
        for c in configs:
            print(f"\n{c.config_name}")
            print(f"  Agents: {len(c.agents)}")
            print(f"  Pattern: {c.communication_pattern}")
            print(f"  Time: {c.estimated_setup_time}")
    
    elif args.command == "suggest":
        suggestion = optimizer.generate_daily_suggestion()
        print(f"\n🎯 Today's Suggestion:")
        print(f"Type: {suggestion['type']}")
        print(f"Title: {suggestion['title']}")
        print(f"Description: {suggestion['description']}")
        print(f"Time: {suggestion['estimated_time']}")
        print(f"Action: {suggestion['command_or_action']}")
    
    elif args.command == "stats":
        conn = sqlite3.connect(str(RESEARCH_DB))
        cursor = conn.execute("""
            SELECT complexity, COUNT(*), AVG(estimated_hours) 
            FROM workflow_optimization 
            GROUP BY complexity
        """)
        print("Projects by complexity:")
        for row in cursor.fetchall():
            print(f"  {row[0]}: {row[1]} projects, avg {row[1]:.1f}h")
        conn.close()


if __name__ == "__main__":
    main()
