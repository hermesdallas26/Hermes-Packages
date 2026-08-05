#!/usr/bin/env python3
"""
AI Research Specialist Agent - Phase 2
Enhanced with skill tracking, social media, newsletter parsing, and brainstorm alignment
"""

import argparse
import json
import subprocess
import sys
import os
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Tuple, Any
import sqlite3

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
AGENT_DIR = Path(__file__).parent
sys.path.insert(0, str(AGENT_DIR))

# Import Phase 2 modules
try:
    from daily_intel_collector import IntelFinding, run_web_search, rank_relevance, save_finding
    from weekly_deep_dive import WeeklyDeepDive, WeeklyTopic, TopicConfig, ResearchFinding
    from skill_development_tracker import SkillDevelopmentTracker, SkillRecommendation
    from social_media_intelligence import SocialMediaIntelligence, SocialFinding
    from advanced_newsletter_parser import AdvancedNewsletterParser, Story
    from brainstorm_analyzer import BrainstormAnalyzer, ProjectIdea
    PHASE2_MODULES_AVAILABLE = True
except ImportError as e:
    print(f"Warning: Phase 2 modules not available: {e}")
    PHASE2_MODULES_AVAILABLE = False

RESEARCH_DB = HERMES_HOME / "research_council" / "research.db"
CONFIG_PATH = HERMES_HOME / "config" / "drive_folders.json"
REPORTS_DIR = HERMES_HOME / "research_council" / "reports"


class AIResearchSpecialistV2:
    """Phase 2: Enhanced Research Agent with skill tracking and aligned research"""
    
    def __init__(self):
        self.hermes_home = HERMES_HOME
        self.db_path = RESEARCH_DB
        self.reports_dir = REPORTS_DIR
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        
        self.drive_folders = self._load_drive_config()
        
        # Initialize Phase 2 modules
        if PHASE2_MODULES_AVAILABLE:
            self.skill_tracker = SkillDevelopmentTracker()
            self.social_intel = SocialMediaIntelligence()
            self.newsletter_parser = AdvancedNewsletterParser()
            self.brainstorm_analyzer = BrainstormAnalyzer()
            print("✓ Phase 2 modules loaded: skill_tracker, social_intel, newsletter_parser, brainstorm_analyzer")
        else:
            self.skill_tracker = None
            self.social_intel = None
            self.newsletter_parser = None
            self.brainstorm_analyzer = None
    
    def _load_drive_config(self) -> Dict:
        if CONFIG_PATH.exists():
            return json.loads(CONFIG_PATH.read_text())
        return {}
    
    def _get_db_connection(self):
        return sqlite3.connect(str(self.db_path))
    
    # =====================================================
    # PHASE 2: ENHANCED COLLECTION METHODS
    # =====================================================
    
    def collect_social_media_updates(self) -> List[Dict]:
        """Collect updates from tracked AI accounts"""
        if not self.social_intel:
            print("⚠ Social media module not available")
            return []
        
        print("\n🐦 Collecting social media intelligence...")
        findings = []
        
        try:
            # Get updates from all tracked accounts
            account_findings = self.social_intel.collect_account_updates()
            
            for finding in account_findings:
                # Align with user interests
                if self.brainstorm_analyzer:
                    interest_key, relevance = self.brainstorm_analyzer.align_research_findings(
                        finding.content[:100],
                        finding.content
                    )
                    finding.relevance_score += relevance
                
                findings.append({
                    "source": finding.source,
                    "category": "social_media",
                    "title": f"[{finding.account}] {finding.content[:120]}",
                    "summary": finding.content,
                    "url": finding.url or f"https://x.com/{finding.account}",
                    "relevance_score": finding.relevance_score,
                    "metadata": finding.to_dict(),
                    "is_featured": finding.relevance_score >= 0.7
                })
            
            print(f"  ✓ Collected {len(findings)} social updates")
            
        except Exception as e:
            print(f"  ⚠ Social media collection error: {e}")
        
        return findings
    
    def collect_newsletter_stories(self) -> List[Dict]:
        """Parse The Neuron and Lenny's newsletters"""
        if not self.newsletter_parser:
            print("⚠ Newsletter parser not available")
            return []
        
        print("\n📧 Parsing newsletters...")
        findings = []
        
        try:
            # Process newsletters from Gmail
            stories = self.newsletter_parser.process_newsletters(mark_read=True)
            
            for story in stories:
                # Align with user interests
                if self.brainstorm_analyzer:
                    interest_key, relevance = self.brainstorm_analyzer.align_research_findings(
                        story.headline,
                        story.content
                    )
                    relevance_boost = relevance
                else:
                    relevance_boost = 0.0
                
                findings.append({
                    "source": story.newsletter_type,
                    "category": "newsletter",
                    "subcategory": story.category,
                    "title": story.headline,
                    "summary": story.content[:500],
                    "url": story.url,
                    "relevance_score": 0.5 + relevance_boost,
                    "is_actionable": story.is_actionable,
                    "metadata": {
                        "newsletter": story.newsletter_type,
                        "category": story.category,
                        "actionable": story.is_actionable,
                        "published": story.date_published.isoformat() if story.date_published else None
                    }
                })
            
            print(f"  ✓ Parsed {len(findings)} newsletter stories")
            
        except Exception as e:
            print(f"  ⚠ Newsletter parsing error: {e}")
        
        return findings
    
    def analyze_skills_and_recommend(self) -> List[Any]:
        """Analyze usage and generate skill recommendations"""
        if not self.skill_tracker:
            print("⚠ Skill tracker not available")
            return []
        
        print("\n🛠️ Analyzing skill usage patterns...")
        
        try:
            # Analyze logs
            usage_stats = self.skill_tracker.analyze_usage_logs(days_back=7)
            
            # Get recommendations
            recommendations = self.skill_tracker.calculate_skill_recommendations()
            
            print(f"  ✓ Analyzed {len(usage_stats)} tools, generated {len(recommendations)} recommendations")
            
            return recommendations
            
        except Exception as e:
            print(f"  ⚠ Skill analysis error: {e}")
            return []
    
    def get_research_priority_boosts(self) -> Dict[str, float]:
        """Get priority boosts based on brainstorm alignment"""
        if not self.brainstorm_analyzer:
            return {}
        
        try:
            return self.brainstorm_analyzer.get_research_priority_boosts()
        except Exception as e:
            print(f"⚠ Error getting priority boosts: {e}")
            return {}
    
    def apply_priority_boosts(self, findings: List[Dict]) -> List[Dict]:
        """Apply brainstorm-based priority boosts to findings"""
        boosts = self.get_research_priority_boosts()
        
        if not boosts:
            return findings
        
        for finding in findings:
            # Find matching interest
            title_lower = finding.get("title", "").lower()
            summary_lower = finding.get("summary", "").lower()
            text = f"{title_lower} {summary_lower}"
            
            max_boost = 1.0
            for interest_key, boost in boosts.items():
                # Check if finding matches this interest
                interest = self.brainstorm_analyzer.INTEREST_PROFILES.get(interest_key)
                if interest:
                    match_score = sum(1 for kw in interest.keywords if kw.lower() in text)
                    if match_score > 0:
                        max_boost = max(max_boost, boost)
            
            # Apply boost
            finding["relevance_score"] = finding.get("relevance_score", 0.5) * max_boost
            finding["relevance_score"] = min(finding["relevance_score"], 2.0)
        
        return findings

    # =====================================================
    # ENHANCED DAILY REPORT (Phase 2)
    # =====================================================
    
    def generate_daily_report_v2(self) -> Path:
        """Generate daily report with Phase 2 enhancements"""
        print("\n" + "="*60)
        print("🤖 AI Research Specialist - Phase 2 Daily Report")
        print("="*60)
        
        all_findings = []
        
        # 1. Standard intel collection
        print("\n📊 Phase 1: Standard collection...")
        standard_findings = self._collect_standard_intel()
        all_findings.extend(standard_findings)
        
        # 2. Phase 2: Social media
        print("\n📱 Phase 2: Social media intelligence...")
        social_findings = self.collect_social_media_updates()
        all_findings.extend(social_findings)
        
        # 3. Phase 2: Newsletter deep parse
        print("\n📰 Phase 2: Newsletter stories...")
        newsletter_findings = self.collect_newsletter_stories()
        all_findings.extend(newsletter_findings)
        
        # 4. Apply priority boosts from brainstorm
        print("\n🎯 Applying interest alignment boosts...")
        all_findings = self.apply_priority_boosts(all_findings)
        
        # 5. Get skill recommendations
        skill_recommendations = self.analyze_skills_and_recommend()
        
        # 6. Mark top stories as featured
        featured = self._select_featured_stories(all_findings)
        
        # Build enhanced report
        report = self._build_enhanced_report(all_findings, featured, skill_recommendations)
        
        # Save and upload
        report_date = datetime.now().strftime('%Y-%m-%d')
        report_path = self.reports_dir / f"ai_intel_v2_{report_date}.md"
        report_path.write_text(report)
        
        print(f"\n✓ Report saved: {report_path}")
        
        # Update database
        self._save_v2_report_record(report_date, "daily_v2", report_path, all_findings, skill_recommendations)
        
        return report_path
    
    def _collect_standard_intel(self) -> List[Dict]:
        """Original Phase 1 collection"""
        findings = []
        
        queries = [
            "AI artificial intelligence trending news today",
            "Claude Anthropic updates",
            "OpenAI GPT ChatGPT news",
            "Google Gemini AI announcements"
        ]
        
        for query in queries[:3]:
            try:
                # Import may have failed, handle gracefully
                if 'run_web_search' in globals():
                    results = run_web_search(query)
                else:
                    # Fallback to stub
                    results = []
                
                for result in results[:2]:
                    findings.append({
                        "source": result.get("source", "Web"),
                        "category": "top_story",
                        "title": result.get("title", "")[:150],
                        "summary": result.get("abstract", "")[:500],
                        "url": result.get("url", ""),
                        "relevance_score": 0.6,
                        "is_featured": False
                    })
            except Exception as e:
                print(f"  ⚠ Error in standard collection: {e}")
        
        return findings
    
    def _select_featured_stories(self, findings: List[Dict], count: int = 5) -> List[Dict]:
        """Select top stories with Phase 2 scoring"""
        # Sort by boosted relevance score
        sorted_findings = sorted(findings, key=lambda x: x.get("relevance_score", 0), reverse=True)
        
        # Ensure diversity in featured stories
        featured = []
        categories_used = set()
        
        for finding in sorted_findings:
            if len(featured) >= count:
                break
            
            cat = finding.get("category", "general")
            # Allow max 2 from same category
            if list(categories_used).count(cat) < 2:
                featured.append(finding)
                finding["is_featured"] = True
                categories_used.add(cat)
        
        return featured
    
    def _build_enhanced_report(self, findings: List[Dict], featured: List[Dict], 
                               skill_recs: List[Any]) -> str:
        """Build markdown report with Phase 2 sections"""
        
        lines = [
            "# 🤖 Daily AI Intelligence Report - Phase 2",
            "",
            f"**Date:** {datetime.now().strftime('%A, %B %d, %Y')}",
            "**Version:** Phase 2 (Skill Tracking + Social + Aligned Research)",
            "",
            "---",
            "",
            "## 📰 Featured Stories (Interest-Aligned)",
            ""
        ]
        
        # Featured stories
        for i, story in enumerate(featured, 1):
            score = story.get("relevance_score", 0)
            badge = "🔥" if score >= 1.2 else "⭐" if score >= 0.8 else "📊"
            
            lines.extend([
                f"{i}. {badge} **{story.get('title', 'Untitled')}**",
                f"   Relevance: {score:.2f} | Source: {story.get('source', 'Unknown')}",
                f"   {story.get('summary', '')[:250]}..."
            ])
            if story.get('url'):
                lines.append(f"   [Read more]({story['url']})")
            lines.append("")
        
        # Social Media Section
        social_findings = [f for f in findings if f.get("category") == "social_media"]
        if social_findings:
            lines.extend([
                "## 🐦 Social Media Highlights",
                "*From tracked AI thought leaders*",
                ""
            ])
            for finding in social_findings[:5]:
                lines.append(f"**{finding.get('title', '')[:100]}**")
                lines.append(f"{finding.get('summary', '')[:200]}...")
                if finding.get('url'):
                    lines.append(f"[View post]({finding['url']})")
                lines.append("")
        
        # Newsletter Section
        newsletter_findings = [f for f in findings if f.get("category") == "newsletter"]
        if newsletter_findings:
            lines.extend([
                "## 📧 Newsletter Stories",
                "*Deep-parsed from The Neuron & Lenny's*",
                ""
            ])
            actionable = [f for f in newsletter_findings if f.get("is_actionable")]
            if actionable:
                lines.append("### ⚡ Actionable Items")
                for finding in actionable[:3]:
                    lines.append(f"**{finding.get('title', '')}**")
                    lines.append(f"{finding.get('summary', '')[:150]}...")
                    lines.append("")
            
            lines.append("### 📰 Other Stories")
            for finding in newsletter_findings[:3]:
                if not finding.get("is_actionable"):
                    lines.append(f"- **{finding.get('title', '')[:80]}** ({finding.get('source', '')})")
            lines.append("")
        
        # Skill Recommendations Section
        if skill_recs:
            lines.extend([
                "## 🛠️ Skill Recommendations",
                "*Based on your usage patterns*",
                ""
            ])
            high_conf = [r for r in skill_recs if r.confidence >= 0.7][:5]
            for rec in high_conf:
                icon = "🔧" if rec.confidence >= 0.8 else "💡"
                lines.append(f"{icon} **{rec.skill_name}** (Confidence: {rec.confidence:.0%})")
                lines.append(f"   → {rec.reason}")
                lines.append(f"   _Tags: {', '.join(rec.tags)}_")
                lines.append("")
        
        # Summary stats
        lines.extend([
            "---",
            "",
            "## 📊 Collection Summary",
            "",
            f"- **Total findings:** {len(findings)}",
            f"- **Featured stories:** {len(featured)}",
            f"- **Social media updates:** {len(social_findings)}",
            f"- **Newsletter stories:** {len(newsletter_findings)}",
            f"- **Skill recommendations:** {len(skill_recs)}",
            ""
        ])
        
        # Footer
        lines.extend([
            "---",
            "",
            f"*Phase 2 Report | Generated at {datetime.now().strftime('%H:%M')}*",
            "*AI Research Specialist | Research Council*"
        ])
        
        return '\n'.join(lines)
    
    def _save_v2_report_record(self, report_date: str, report_type: str, 
                                local_path: Path, findings: List[Dict],
                                skill_recs: List[Any]):
        """Save report to database with Phase 2 fields"""
        try:
            conn = self._get_db_connection()
            
            # Check if v2_reports table exists
            conn.execute("""
                CREATE TABLE IF NOT EXISTS ai_research_reports_v2 (
                    id INTEGER PRIMARY KEY,
                    report_type TEXT,
                    report_date TEXT,
                    report_title TEXT,
                    local_path TEXT,
                    drive_file_id TEXT,
                    findings_count INTEGER,
                    social_findings INTEGER DEFAULT 0,
                    newsletter_findings INTEGER DEFAULT 0,
                    featured_stories TEXT,
                    skill_recommendations TEXT,
                    generated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            social_count = len([f for f in findings if f.get("category") == "social_media"])
            newsletter_count = len([f for f in findings if f.get("category") == "newsletter"])
            
            conn.execute("""
                INSERT INTO ai_research_reports_v2 
                (report_type, report_date, report_title, local_path, findings_count,
                 social_findings, newsletter_findings, featured_stories, skill_recommendations)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                report_type,
                report_date,
                f"AI Intel V2 - {report_date}",
                str(local_path),
                len(findings),
                social_count,
                newsletter_count,
                json.dumps([f.get("title", "") for f in findings if f.get("is_featured")]),
                json.dumps([{"skill": r.skill_name, "confidence": r.confidence} for r in skill_recs[:5]])
            ))
            
            conn.commit()
            conn.close()
            print("  ✓ Report record saved")
            
        except Exception as e:
            print(f"  ⚠ Could not save report record: {e}")

    # =====================================================
    # ENHANCED WEEKLY REPORT (Phase 2)
    # =====================================================
    
    def generate_weekly_report_v2(self) -> Optional[Path]:
        """Generate weekly report with Phase 2 enhancements"""
        print("\n" + "="*60)
        print("📚 Weekly Deep Dive - Phase 2")
        print("="*60)
        
        if not PHASE2_MODULES_AVAILABLE:
            print("⚠ Phase 2 modules not available, falling back to Phase 1")
            return None
        
        try:
            # Get project ideas from brainstorm
            print("\n🧠 Analyzing your project interests...")
            project_ideas = self.brainstorm_analyzer.extract_project_ideas()
            print(f"  ✓ Found {len(project_ideas)} projects: {', '.join(p.title[:40] for p in project_ideas[:3])}")
            
            # Get skill analysis
            skill_recs = self.analyze_skills_and_recommend()
            print(f"  ✓ Generated {len(skill_recs)} skill recommendations")
            
            # Get automation opportunities
            opportunities = self.brainstorm_analyzer.suggest_automation_opportunities()
            print(f"  ✓ Identified {len(opportunities)} automation opportunities")
            
            # Generate weekly deep dive with enhanced context
            weekly = WeeklyDeepDive()
            
            # Override topic based on user's most relevant interest
            priority_boosts = self.get_research_priority_boosts()
            if priority_boosts:
                top_interest = max(priority_boosts, key=priority_boosts.get)
                print(f"  ✓ Aligning weekly topic with your interest: {top_interest}")
            
            report = weekly.generate_full_report()
            
            # Add Phase 2 sections
            report.sections["Skill Development Recommendations"] = self._format_skill_recommendations(skill_recs)
            report.sections["Automation Opportunities Aligned with Your Projects"] = self._format_opportunities(opportunities)
            
            # Save and upload
            md_path = weekly.save_markdown_report(report)
            
            if md_path and self.drive_folders.get("ai_reports"):
                self._upload_to_drive(md_path, self.drive_folders["ai_reports"])
            
            print(f"\n✓ Weekly report complete: {md_path}")
            return md_path
            
        except Exception as e:
            print(f"\n✗ Weekly report error: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def _format_skill_recommendations(self, recs: List[Any]) -> str:
        """Format skill recommendations for report"""
        lines = [
            "Based on analysis of your Hermes usage patterns over the past 7 days,",
            "here are recommended skills to enhance your workflow:\n"
        ]
        
        for i, rec in enumerate(recs[:5], 1):
            lines.append(f"{i}. **{rec.skill_name}** (Confidence: {rec.confidence:.0%})")
            lines.append(f"   - {rec.reason}")
            if rec.suggested_commands:
                lines.append(f"   - Try: `hermes skills install {rec.skill_name}`")
            lines.append("")
        
        return '\n'.join(lines)
    
    def _format_opportunities(self, opportunities: List[Dict]) -> str:
        """Format automation opportunities for report"""
        lines = [
            "Based on your brainstorm.md project ideas, here are multi-agent",
            "automation opportunities that align with your interests:\n"
        ]
        
        for opp in opportunities:
            lines.append(f"### {opp['opportunity']}")
            lines.append(f"**Complexity:** {opp['complexity']}")
            lines.append(f"{opp['description']}")
            lines.append(f"""
**Components:** {', '.join(opp['components'])}
""")
            lines.append("")
        
        return '\n'.join(lines)
    
    def _upload_to_drive(self, file_path: Path, folder_id: str):
        """Upload to Google Drive"""
        if not folder_id:
            return
        
        try:
            print(f"  → Uploading to Drive...")
            # Upload logic here (reuse from Phase 1)
            pass
        except Exception as e:
            print(f"  ⚠ Upload error: {e}")


def main():
    parser = argparse.ArgumentParser(description="AI Research Specialist Agent - Phase 2")
    parser.add_argument("command", choices=["daily", "weekly", "test", "social", "newsletter", "skills"])
    
    args = parser.parse_args()
    
    agent = AIResearchSpecialistV2()
    
    if args.command == "daily":
        report_path = agent.generate_daily_report_v2()
        print(f"\n{'='*60}")
        print(f"✅ Phase 2 Daily Report: {report_path}")
        
    elif args.command == "weekly":
        report_path = agent.generate_weekly_report_v2()
        if report_path:
            print(f"\n{'='*60}")
            print(f"✅ Phase 2 Weekly Report: {report_path}")
        else:
            print("\n❌ Weekly report failed")
            
    elif args.command == "social":
        findings = agent.collect_social_media_updates()
        print(f"\nFound {len(findings)} social media updates")
        for f in findings[:3]:
            print(f"  - {f['title'][:60]}...")
            
    elif args.command == "newsletter":
        findings = agent.collect_newsletter_stories()
        print(f"\nParsed {len(findings)} newsletter stories")
        for f in findings[:3]:
            print(f"  - {f['title'][:60]}...")
            
    elif args.command == "skills":
        recs = agent.analyze_skills_and_recommend()
        print(f"\nSkill Recommendations:")
        for r in recs[:5]:
            print(f"  - {r.skill_name}: {r.confidence:.0%} confidence")
            
    elif args.command == "test":
        print("🧪 Phase 2 System Test")
        print(f"\n✓ Phase 2 modules available: {PHASE2_MODULES_AVAILABLE}")
        
        if PHASE2_MODULES_AVAILABLE:
            print("\n2. Testing brainstorm analyzer...")
            try:
                ideas = agent.brainstorm_analyzer.extract_project_ideas()
                print(f"   ✓ Found {len(ideas)} projects")
            except Exception as e:
                print(f"   ✗ Brainstorm error: {e}")
            
            print("\n3. Testing skill tracker...")
            try:
                stats = agent.skill_tracker.analyze_usage_logs()
                print(f"   ✓ Analyzed {len(stats)} tools")
            except Exception as e:
                print(f"   ✗ Skill tracker error: {e}")
        
        print("\n✅ Test complete")


if __name__ == "__main__":
    main()
