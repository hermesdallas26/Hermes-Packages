#!/usr/bin/env python3
"""
Brainstorm Analyzer - Aligns AI research with user interests
Parses brainstorm.md to understand project goals and updates research priorities
"""

import re
import json
import sqlite3
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass, asdict
from collections import defaultdict

HERMES_HOME = Path.home() / ".hermes"
BRAINSTORM_FILE = HERMES_HOME / "brainstorm.md"
RESEARCH_DB = HERMES_HOME / "research_council" / "research.db"


@dataclass
class ProjectIdea:
    """Represents a project idea from brainstorm.md"""
    title: str
    description: str = ""
    status: str = "idea"  # idea, planned, in_progress, completed
    tags: List[str] = None
    priority: int = 1  # 1-5 scale
    source_section: str = ""
    requires_skills: List[str] = None
    alignment_score: float = 0.0
    
    def __post_init__(self):
        if self.tags is None:
            self.tags = []
        if self.requires_skills is None:
            self.requires_skills = []


@dataclass
class ResearchInterest:
    """Maps interests to research keywords"""
    interest: str
    keywords: List[str]
    priority_weight: float = 1.0
    related_projects: List[str] = None
    
    def __post_init__(self):
        if self.related_projects is None:
            self.related_projects = []


class BrainstormAnalyzer:
    """Analyzes brainstorm.md to align AI research with user interests"""
    
    # Interest-to-keyword mapping for research alignment
    INTEREST_PROFILES = {
        "calendar_automation": ResearchInterest(
            interest="Calendar Automation",
            keywords=["calendar", "scheduling", "invite", "briefing", "automation", "reminder"],
            priority_weight=1.5
        ),
        "google_drive": ResearchInterest(
            interest="Google Drive Integration",
            keywords=["drive", "google", "storage", "file", "upload", "sync", "cloud"],
            priority_weight=1.3
        ),
        "email_automation": ResearchInterest(
            interest="Email Automation",
            keywords=["email", "digest", "gmail", "imap", "notification", "smtp"],
            priority_weight=1.4
        ),
        "chatbot_integration": ResearchInterest(
            interest="Chatbot/Messaging Integration",
            keywords=["slack", "discord", "telegram", "bot", "messaging", "notification", "real-time"],
            priority_weight=1.2
        ),
        "ml_ops": ResearchInterest(
            interest="Machine Learning Operations",
            keywords=["machine learning", "ML", "predictive", "model", "training", "inference", "deployment"],
            priority_weight=1.3
        ),
        "security_automation": ResearchInterest(
            interest="Security Automation",
            keywords=["security", "posture", "scoring", "vulnerability", "audit", "hardening", "compliance"],
            priority_weight=1.4
        ),
        "multi_agent": ResearchInterest(
            interest="Multi-Agent Systems",
            keywords=["multi-agent", "orchestration", "council", "collaboration", "agent swarm", "distributed"],
            priority_weight=1.5
        ),
        "local_llm": ResearchInterest(
            interest="Local LLM & Edge AI",
            keywords=["local LLM", "raspberry pi", "edge", "quantization", "llama.cpp", "on-device", "portable"],
            priority_weight=1.5
        ),
        "document_processing": ResearchInterest(
            interest="Document Processing",
            keywords=["OCR", "document", "pdf", "extraction", "parsing", "text processing", "scanning"],
            priority_weight=1.3
        ),
        "web_automation": ResearchInterest(
            interest="Web Automation",
            keywords=["web scraping", "browser", "selenium", "playwright", "api", "integration"],
            priority_weight=1.2
        )
    }
    
    def __init__(self):
        self.brainstorm_path = BRAINSTORM_FILE
        self.db_path = RESEARCH_DB
        self.project_ideas: List[ProjectIdea] = []
        self.research_interests: Dict[str, ResearchInterest] = {}
        
    def load_brainstorm_file(self) -> str:
        """Read brainstorm.md content"""
        if not self.brainstorm_path.exists():
            raise FileNotFoundError(f"Brainstorm file not found: {self.brainstorm_path}")
        return self.brainstorm_path.read_text()
    
    def extract_project_ideas(self) -> List[ProjectIdea]:
        """Parse brainstorm.md for project concepts"""
        content = self.load_brainstorm_file()
        ideas = []
        
        # Find sections
        sections = re.split(r'\n##\s+', content)
        
        for section in sections:
            if not section.strip():
                continue
                
            section_title = section.split('\n')[0].strip()
            
            # Find checklist items (- [ ] or - [x])
            checklist_pattern = r'^-\s*\[([\sx])\]\s+(.+)$'
            matches = re.findall(checklist_pattern, section, re.MULTILINE)
            
            for status, title in matches:
                idea_status = "completed" if status == "x" else "idea"
                
                # Infer tags from title
                tags = self._infer_tags(title)
                
                # Infer required skills from tags
                skills = self._infer_skills(tags)
                
                idea = ProjectIdea(
                    title=title.strip(),
                    status=idea_status,
                    tags=tags,
                    priority=3,  # Default medium priority
                    source_section=section_title,
                    requires_skills=skills
                )
                ideas.append(idea)
            
            # Also find TODO items and future ideas
            future_pattern = r'(?:Future|TODO|IDEA):?\s*\n?([^\n]+)'
            future_matches = re.findall(future_pattern, section, re.IGNORECASE)
            
            for idea_text in future_matches:
                if not any(idea.title == idea_text.strip() for idea in ideas):
                    tags = self._infer_tags(idea_text)
                    skills = self._infer_skills(tags)
                    
                    idea = ProjectIdea(
                        title=idea_text.strip(),
                        status="idea",
                        tags=tags,
                        priority=2,
                        source_section=section_title,
                        requires_skills=skills
                    )
                    ideas.append(idea)
        
        self.project_ideas = ideas
        return ideas
    
    def _infer_tags(self, text: str) -> List[str]:
        """Infer tags from text content"""
        text_lower = text.lower()
        tags = []
        
        tag_mappings = {
            "calendar": ["calendar", "schedule", "invite", "event"],
            "email": ["email", "digest", "gmail", "message"],
            "drive": ["drive", "google drive", "storage", "file"],
            "chatbot": ["slack", "discord", "telegram", "bot", "messaging"],
            "ml": ["machine learning", "ml model", "predictive", "ai model"],
            "security": ["security", "vulnerability", "posture", "audit"],
            "automation": ["automation", "automated", "auto-create", "auto-"],
            "integration": ["integration", "connect", "synchronize"]
        }
        
        for tag, keywords in tag_mappings.items():
            if any(kw in text_lower for kw in keywords):
                tags.append(tag)
        
        return tags
    
    def _infer_skills(self, tags: List[str]) -> List[str]:
        """Map tags to required Hermes skills"""
        skill_mappings = {
            "calendar": ["google-workspace", "calendar-tools"],
            "email": ["google-workspace", "email-automation"],
            "drive": ["google-workspace", "drive-automation"],
            "chatbot": ["slack", "discord", "telegram-bot", "social-media"],
            "ml": ["mlops", "huggingface", "pytorch", "sklearn"],
            "security": ["security-council", "linux-security-audit", "vulnerability-scan"],
            "automation": ["cron-automation", "workflow-orchestration", "task-scheduler"],
            "integration": ["api-integration", "webhook", "mcp"]
        }
        
        skills = []
        for tag in tags:
            if tag in skill_mappings:
                skills.extend(skill_mappings[tag])
        
        return list(set(skills))
    
    def identify_required_skills(self) -> Dict[str, List[str]]:
        """Map project ideas to needed Hermes capabilities"""
        self.extract_project_ideas()
        
        skills_needed = defaultdict(list)
        for idea in self.project_ideas:
            for skill in idea.requires_skills:
                skills_needed[skill].append(idea.title)
        
        return dict(skills_needed)
    
    def align_research_findings(self, finding_title: str, finding_summary: str) -> Tuple[str, float]:
        """Match AI intel to user interests, returns (interest_key, relevance_score)"""
        text = f"{finding_title} {finding_summary}".lower()
        
        best_match = None
        best_score = 0.0
        
        for key, interest in self.INTEREST_PROFILES.items():
            score = 0.0
            matches = 0
            
            for keyword in interest.keywords:
                if keyword.lower() in text:
                    score += interest.priority_weight
                    matches += 1
            
            # Normalize by keyword count
            if matches > 0:
                score = score * (1 + matches * 0.1)  # Boost for multiple matches
                if score > best_score:
                    best_score = score
                    best_match = key
        
        return best_match, min(best_score, 2.0)  # Cap at 2.0
    
    def update_research_priorities(self):
        """Boost relevance for topics matching user interests"""
        self.extract_project_ideas()
        
        # Map projects to interest profiles
        for idea in self.project_ideas:
            for key, interest in self.INTEREST_PROFILES.items():
                # Check if idea tags match interest keywords
                idea_text = f"{idea.title} {' '.join(idea.tags)}".lower()
                
                matches = sum(1 for kw in interest.keywords if kw.lower() in idea_text)
                
                if matches > 0:
                    interest.related_projects.append(idea.title)
                    self.research_interests[key] = interest
        
        # Save to database
        self._save_interest_profile()
        
        return self.research_interests
    
    def _save_interest_profile(self):
        """Save user interest profile to database - using existing schema"""
        conn = sqlite3.connect(str(self.db_path))
        
        # Use existing schema: pattern_name, pattern_description, etc.
        for key, interest in self.research_interests.items():
            # Delete existing entry for this key to avoid conflicts
            conn.execute("DELETE FROM user_workflow_patterns WHERE pattern_name = ?", (key,))
            
            # Insert new entry
            conn.execute("""
                INSERT INTO user_workflow_patterns 
                (pattern_name, pattern_description, related_skills, detection_sources, confidence_score, detected_at, last_confirmed)
                VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """, (
                key,
                interest.interest,
                json.dumps(interest.keywords),
                json.dumps(interest.related_projects),
                interest.priority_weight
            ))
        
        conn.commit()
        conn.close()
    
    def suggest_automation_opportunities(self) -> List[Dict]:
        """Propose multi-agent setups based on project ideas"""
        self.extract_project_ideas()
        
        suggestions = []
        
        # Pattern: Calendar + Email + Briefing
        calendar_projects = [p for p in self.project_ideas if "calendar" in p.tags]
        email_projects = [p for p in self.project_ideas if "email" in p.tags]
        
        if calendar_projects and email_projects:
            suggestions.append({
                "opportunity": "Integrated Daily Briefing System",
                "description": "Multi-agent setup: Calendar Agent + Email Agent + Briefing Generator",
                "components": ["calendar-parser", "email-monitor", "content-aggregator", "briefing-writer"],
                "project_basis": [p.title for p in calendar_projects[:2] + email_projects[:2]],
                "complexity": "medium"
            })
        
        # Pattern: Security + Automation
        security_projects = [p for p in self.project_ideas if "security" in p.tags]
        
        if security_projects:
            suggestions.append({
                "opportunity": "Security Council with Auto-Remediation",
                "description": "Security monitoring agents with approval-based remediation",
                "components": ["auditor", "sentinel", "remediator", "archivist"],
                "project_basis": [p.title for p in security_projects[:3]],
                "complexity": "high"
            })
        
        # Pattern: Drive + Document Processing
        drive_projects = [p for p in self.project_ideas if "drive" in p.tags]
        doc_projects = [p for p in self.project_ideas if "document" in p.tags or "ocr" in p.tags]
        
        if drive_projects or doc_projects:
            suggestions.append({
                "opportunity": "Document Processing Pipeline",
                "description": "OCR → Extract → Store in Drive → Notify",
                "components": ["ocr-processor", "document-parser", "drive-uploader", "notification-agent"],
                "project_basis": [p.title for p in (drive_projects + doc_projects)[:3]],
                "complexity": "medium"
            })
        
        return suggestions
    
    def generate_research_alignment_report(self) -> str:
        """Report showing how AI research maps to your interests"""
        self.extract_project_ideas()
        self.update_research_priorities()
        
        lines = [
            "# Research Alignment Report",
            "",
            f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            f"**Source:** {self.brainstorm_path}",
            "",
            "## Your Project Ideas",
            ""
        ]
        
        for idea in self.project_ideas:
            status_icon = "✅" if idea.status == "completed" else "💡"
            lines.append(f"{status_icon} **{idea.title}**")
            lines.append(f"   Tags: {', '.join(idea.tags) if idea.tags else 'None'}")
            lines.append(f"   Skills needed: {', '.join(idea.requires_skills) if idea.requires_skills else 'TBD'}")
            lines.append("")
        
        lines.extend([
            "## Research Interest Profiles",
            ""
        ])
        
        for key, interest in self.research_interests.items():
            lines.append(f"### {interest.interest}")
            lines.append(f"Keywords: {', '.join(interest.keywords[:5])}...")
            lines.append(f"Priority Weight: {interest.priority_weight}")
            lines.append(f"Related Projects: {len(interest.related_projects)}")
            if interest.related_projects:
                lines.append(f"- {', '.join(interest.related_projects[:3])}")
            lines.append("")
        
        lines.extend([
            "## Recommended Automation Opportunities",
            ""
        ])
        
        for i, opp in enumerate(self.suggest_automation_opportunities(), 1):
            lines.append(f"{i}. **{opp['opportunity']}** (Complexity: {opp['complexity']})")
            lines.append(f"   {opp['description']}")
            lines.append(f"   Components: {', '.join(opp['components'])}")
            lines.append("")
        
        return '\n'.join(lines)
    
    def get_research_priority_boosts(self) -> Dict[str, float]:
        """Get boost multipliers per research category for finding ranking"""
        boosts = {}
        
        for key, interest in self.INTEREST_PROFILES.items():
            # Boost based on project count and priority weight
            project_count = len(interest.related_projects)
            boost = interest.priority_weight * (1 + project_count * 0.2)
            boosts[key] = min(boost, 2.0)  # Cap at 2x boost
        
        return boosts


def main():
    """CLI for brainstorm analyzer"""
    import argparse
    
    parser = argparse.ArgumentParser(description="Brainstorm Analyzer")
    parser.add_argument("command", choices=["analyze", "report", "skills", "opportunities"])
    
    args = parser.parse_args()
    
    analyzer = BrainstormAnalyzer()
    
    if args.command == "analyze":
        ideas = analyzer.extract_project_ideas()
        print(f"Found {len(ideas)} project ideas")
        for idea in ideas:
            print(f"  - {idea.title} ({idea.status})")
    
    elif args.command == "report":
        report = analyzer.generate_research_alignment_report()
        print(report)
    
    elif args.command == "skills":
        skills = analyzer.identify_required_skills()
        print("Skills needed by project:")
        for skill, projects in skills.items():
            print(f"  {skill}: {len(projects)} projects")
    
    elif args.command == "opportunities":
        opps = analyzer.suggest_automation_opportunities()
        print("Automation opportunities:")
        for opp in opps:
            print(f"  - {opp['opportunity']} ({opp['complexity']})")


if __name__ == "__main__":
    main()
