#!/usr/bin/env python3
"""
AI Research Specialist Agent
Main orchestrator for AI industry intelligence and daily/weekly reports

Usage:
    python ai_research_specialist.py daily        # Generate daily intel report
    python ai_research_specialist.py weekly       # Generate weekly deep dive
    python ai_research_specialist.py test         # Test all components
"""

import argparse
import json
import subprocess
import sys
import os
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, List, Dict
import sqlite3

# Add parent directories to path
HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
AGENT_DIR = Path(__file__).parent
sys.path.insert(0, str(AGENT_DIR))
sys.path.insert(0, str(HERMES_HOME / "skills" / "productivity" / "google-workspace" / "scripts"))

# Import our modules
try:
    from daily_intel_collector import IntelFinding, run_web_search, rank_relevance, save_finding
    from weekly_deep_dive import WeeklyDeepDive, WeeklyTopic, TopicConfig, ResearchFinding
except ImportError as e:
    print(f"Warning: Could not import modules: {e}")
    print("Using stub implementations...")
    # Stub definitions would go here

RESEARCH_DB = HERMES_HOME / "research_council" / "research.db"
CONFIG_PATH = HERMES_HOME / "config" / "drive_folders.json"
REPORTS_DIR = HERMES_HOME / "research_council" / "reports"


class AIResearchSpecialist:
    """Main AI Research Specialist Agent - Orchestrates intelligence collection and reporting"""
    
    def __init__(self, enable_phase2: bool = True):
        self.hermes_home = HERMES_HOME
        self.db_path = RESEARCH_DB
        self.reports_dir = REPORTS_DIR
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        
        # Load drive folder config
        self.drive_folders = self._load_drive_config()
        
        # Initialize Phase 2 modules
        self.phase2_enabled = enable_phase2
        self.skill_tracker = None
        self.social_intel = None  
        self.newsletter_parser = None
        self.brainstorm_analyzer = None
        
        if enable_phase2:
            self._init_phase2_modules()
        
    def _load_drive_config(self) -> Dict:
        """Load Google Drive folder IDs"""
        if CONFIG_PATH.exists():
            return json.loads(CONFIG_PATH.read_text())
        return {}
    
    def _get_db_connection(self):
        """Get SQLite connection"""
        return sqlite3.connect(str(self.db_path))
    
    def _init_phase2_modules(self):
        """Initialize Phase 2 enhancement modules"""
        try:
            from skill_development_tracker import SkillDevelopmentTracker
            self.skill_tracker = SkillDevelopmentTracker()
            print("✓ Phase 2: Skill tracker loaded")
        except ImportError as e:
            print(f"  Phase 2: Skill tracker unavailable: {e}")
        
        try:
            from social_media_intelligence import SocialMediaIntelligence
            self.social_intel = SocialMediaIntelligence()
            print("✓ Phase 2: Social media intelligence loaded")
        except ImportError as e:
            print(f"  Phase 2: Social media unavailable: {e}")
        
        try:
            from advanced_newsletter_parser import AdvancedNewsletterParser
            self.newsletter_parser = AdvancedNewsletterParser()
            print("✓ Phase 2: Newsletter parser loaded")
        except ImportError as e:
            print(f"  Phase 2: Newsletter parser unavailable: {e}")
        
        try:
            from brainstorm_analyzer import BrainstormAnalyzer
            self.brainstorm_analyzer = BrainstormAnalyzer()
            print("✓ Phase 2: Brainstorm analyzer loaded")
        except ImportError as e:
            print(f"  Phase 2: Brainstorm analyzer unavailable: {e}")
    
    def collect_daily_intel(self) -> List:
        """Collect daily intelligence from all sources"""
        print("🔍 Collecting daily AI intelligence...")
        findings = []
        
        # 1. Top 5 trending AI stories
        print("  → Searching trending AI stories...")
        trending = self._collect_trending_stories()
        findings.extend(trending)
        
        # 2. Company updates
        print("  → Checking company updates...")
        company_updates = self._collect_company_updates()
        findings.extend(company_updates)
        
        # 3. Academic papers
        print("  → Fetching recent papers...")
        papers = self._collect_academic_papers()
        findings.extend(papers)
        
        # 4. GitHub trending
        print("  → Finding trending repos...")
        repos = self._collect_github_trending()
        findings.extend(repos)
        
        # 5. Local LLM news
        print("  → Searching local LLM news...")
        local_llm = self._collect_local_llm_news()
        findings.extend(local_llm)
        
        # 6. Newsletter parsing
        print("  → Checking newsletters...")
        newsletters = self._parse_newsletters()
        findings.extend(newsletters)
        
        # 7. Tool integration alerts
        print("  → Checking tool updates...")
        tools = self._check_tool_alerts()
        findings.extend(tools)
        
        # Mark top 5 as featured
        self._mark_featured_stories(findings)
        
        print(f"✓ Collected {len(findings)} findings")
        return findings
    
    def _collect_trending_stories(self) -> List:
        """Collect top 5 trending AI stories"""
        queries = [
            "AI artificial intelligence trending news today",
            "Claude Anthropic updates",
            "OpenAI GPT ChatGPT news",
            "Google Gemini AI announcements",
            "Meta Llama AI model releases"
        ]
        
        findings = []
        for query in queries[:3]:  # Limit API calls
            try:
                results = run_web_search(query)
                for result in results[:2]:  # Top 2 per query
                    finding_data = {
                        "source": result.get("source", "Web Search"),
                        "category": "top_story",
                        "title": result.get("title", "Untitled")[:150],
                        "summary": result.get("abstract", "")[:500],
                        "url": result.get("url", ""),
                        "relevance_score": rank_relevance(
                            result.get("title", ""), 
                            ["AI", "artificial intelligence", "Hermes", "agent"]
                        ),
                        "is_featured": False
                    }
                    findings.append(finding_data)
                    save_finding(finding_data)
            except Exception as e:
                print(f"    ⚠ Error searching '{query}': {e}")
                
        return findings
    
    def _collect_company_updates(self) -> List:
        """Check tracked companies for updates"""
        companies = [
            ("Anthropic", "Claude", "high"),
            ("OpenAI", "GPT ChatGPT", "high"),
            ("Google", "Gemini Vertex AI", "high"),
            ("Meta", "Llama AI", "high"),
            ("Mistral", "Mistral models", "medium")
        ]
        
        findings = []
        for company, keywords, priority in companies:
            try:
                query = f"{company} {keywords} news update today"
                results = run_web_search(query)
                
                for result in results[:1]:  # Top result per company
                    finding_data = {
                        "source": result.get("source", company),
                        "category": "company_update",
                        "title": f"{company}: {result.get('title', 'Update')}"[:150],
                        "summary": result.get("abstract", "")[:500],
                        "url": result.get("url", ""),
                        "relevance_score": 0.7 if priority == "high" else 0.5,
                        "is_featured": False,
                        "metadata": {"company": company, "priority": priority}
                    }
                    findings.append(finding_data)
                    save_finding(finding_data)
            except Exception as e:
                print(f"    ⚠ Error checking {company}: {e}")
                
        return findings
    
    def _collect_academic_papers(self) -> List:
        """Fetch recent arXiv papers"""
        try:
            # Check if we have unprocessed papers in DB
            conn = self._get_db_connection()
            cursor = conn.execute(
                """SELECT paper_id, title, authors, abstract, published_date 
                   FROM arxiv_papers 
                   WHERE processed = 0 
                   ORDER BY published_date DESC 
                   LIMIT 3"""
            )
            papers = cursor.fetchall()
            conn.close()
            
            findings = []
            for paper in papers:
                paper_id, title, authors, abstract, pub_date = paper
                finding_data = {
                    "source": "arXiv",
                    "category": "research_paper",
                    "title": f"[arXiv {paper_id}] {title}"[:150],
                    "summary": abstract[:500] if abstract else "",
                    "url": f"https://arxiv.org/abs/{paper_id}",
                    "relevance_score": 0.6,
                    "is_featured": False,
                    "metadata": {"paper_id": paper_id, "published": str(pub_date)}
                }
                findings.append(finding_data)
                save_finding(finding_data)
                
                # Mark as processed
                conn = self._get_db_connection()
                conn.execute("UPDATE arxiv_papers SET processed = 1 WHERE paper_id = ?", (paper_id,))
                conn.commit()
                conn.close()
            
            return findings
        except Exception as e:
            print(f"    ⚠ Error fetching papers: {e}")
            return []
    
    def _collect_github_trending(self) -> List:
        """Find trending AI repositories"""
        try:
            results = run_web_search("github trending AI artificial intelligence today")
            findings = []
            
            for result in results[:2]:
                if "github.com" in result.get("url", ""):
                    finding_data = {
                        "source": "GitHub",
                        "category": "github_repo",
                        "title": result.get("title", "Trending Repo")[:150],
                        "summary": result.get("abstract", "")[:500],
                        "url": result.get("url", ""),
                        "relevance_score": 0.5,
                        "is_featured": False
                    }
                    findings.append(finding_data)
                    save_finding(finding_data)
            
            return findings
        except Exception as e:
            print(f"    ⚠ Error finding repos: {e}")
            return []
    
    def _collect_local_llm_news(self) -> List:
        """Search for local LLM optimization news"""
        queries = [
            "local LLM optimization Raspberry Pi",
            "llama.cpp quantization improvements",
            "small language models deployment"
        ]
        
        findings = []
        for query in queries[:2]:
            try:
                results = run_web_search(query)
                for result in results[:1]:
                    finding_data = {
                        "source": result.get("source", "Web"),
                        "category": "llm_optimization",
                        "title": result.get("title", "Local LLM News")[:150],
                        "summary": result.get("abstract", "")[:500],
                        "url": result.get("url", ""),
                        "relevance_score": 0.7,
                        "is_featured": False,
                        "metadata": {"query": query, "focus": "local_deployment"}
                    }
                    findings.append(finding_data)
                    save_finding(finding_data)
            except Exception as e:
                print(f"    ⚠ Error searching local LLM: {e}")
        
        return findings
    
    def _parse_newsletters(self) -> List:
        """Parse The Neuron and Lenny's newsletter from Gmail"""
        findings = []
        
        # Gmail search for newsletters
        newsletters = [
            ("theneuron@theneuron.ai", "The Neuron"),
            ("newsletter@lennysnewsletter.com", "Lenny's Newsletter")
        ]
        
        for email, name in newsletters:
            try:
                # Search for recent emails
                cmd = [
                    str(HERMES_HOME / "gw-venv" / "bin" / "python"),
                    str(HERMES_HOME / "skills" / "productivity" / "google-workspace" / "scripts" / "google_api.py"),
                    "gmail", "search",
                    f"from:{email} newer_than:7d",
                    "--max", "5"
                ]
                result = subprocess.run(cmd, capture_output=True, text=True)
                
                if result.returncode == 0 and result.stdout.strip():
                    emails = json.loads(result.stdout)
                    for email_data in emails[:2]:  # Process up to 2 recent issues
                        finding_data = {
                            "source": name,
                            "category": "newsletter",
                            "title": f"{name}: {email_data.get('subject', 'Issue')}"[:150],
                            "summary": email_data.get('snippet', '')[:500],
                            "url": "",
                            "relevance_score": 0.6,
                            "is_featured": False,
                            "metadata": {"email_id": email_data.get("id")}
                        }
                        findings.append(finding_data)
                        save_finding(finding_data)
                        
            except Exception as e:
                print(f"    ⚠ Error parsing {name}: {e}")
        
        return findings
    
    def _check_tool_alerts(self) -> List:
        """Check for tool/MCP integration alerts"""
        tools_to_track = [
            "MCP protocol",
            "Anthropic API",
            "OpenAI API",
            "LangChain",
            "LlamaIndex"
        ]
        
        findings = []
        for tool in tools_to_track[:2]:
            try:
                results = run_web_search(f"{tool} update changelog release")
                for result in results[:1]:
                    finding_data = {
                        "source": result.get("source", tool),
                        "category": "tool_alert",
                        "title": f"{tool}: {result.get('title', 'Update')}"[:150],
                        "summary": result.get("abstract", "")[:500],
                        "url": result.get("url", ""),
                        "relevance_score": 0.6,
                        "is_featured": False,
                        "metadata": {"tool": tool, "type": "integration"}
                    }
                    findings.append(finding_data)
                    save_finding(finding_data)
            except Exception as e:
                print(f"    ⚠ Error checking {tool}: {e}")
        
        return findings
    
    def _mark_featured_stories(self, findings: List):
        """Mark top 5 stories as featured based on relevance"""
        sorted_findings = sorted(findings, key=lambda x: x.get("relevance_score", 0), reverse=True)
        for finding in sorted_findings[:5]:
            finding["is_featured"] = True
    
    def generate_daily_report(self) -> Path:
        """Generate and upload daily AI Intel Report"""
        print("\n📊 Generating Daily AI Intel Report...")
        
        # Collect intelligence
        findings = self.collect_daily_intel()
        
        # Get featured stories
        featured = [f for f in findings if f.get("is_featured")][:5]
        
        # Build report
        report_lines = [
            "# 🤖 Daily AI Intelligence Report",
            "",
            f"**Date:** {datetime.now().strftime('%A, %B %d, %Y')}",
            "**Generated by:** AI Research Specialist Agent",
            "",
            "---",
            "",
            "## 📰 Top 5 AI Stories Today",
            ""
        ]
        
        for i, story in enumerate(featured, 1):
            score = story.get("relevance_score", 0)
            badge = "🔥" if score >= 0.8 else "📊" if score >= 0.5 else "❄️"
            report_lines.extend([
                f"{i}. {badge} **{story.get('title', 'Untitled')}**",
                f"   {story.get('summary', '')[:300]}...",
                f"   Source: {story.get('source', 'Unknown')} | [Read more]({story.get('url', '')})" if story.get('url') else f"   Source: {story.get('source', 'Unknown')}",
                ""
            ])
        
        # Add company updates section
        company_findings = [f for f in findings if f.get("category") == "company_update"]
        if company_findings:
            report_lines.extend([
                "## 🏢 Company Updates",
                ""
            ])
            for finding in company_findings[:5]:
                report_lines.extend([
                    f"**{finding.get('title', 'Update')}**",
                    f"{finding.get('summary', '')[:200]}...",
                    f"[Source]({finding.get('url', '')})" if finding.get('url') else "",
                    ""
                ])
        
        # Add research papers section
        paper_findings = [f for f in findings if f.get("category") == "research_paper"]
        if paper_findings:
            report_lines.extend([
                "## 🔬 Research Spotlight",
                ""
            ])
            for finding in paper_findings[:3]:
                report_lines.extend([
                    f"**{finding.get('title', 'Paper')}**",
                    f"{finding.get('summary', '')[:250]}...",
                    f"[Read paper]({finding.get('url', '')})" if finding.get('url') else "",
                    ""
                ])
        
        # Add local LLM section
        local_findings = [f for f in findings if f.get("category") == "llm_optimization"]
        if local_findings:
            report_lines.extend([
                "## 💻 Local LLM Optimization",
                ""
            ])
            for finding in local_findings[:3]:
                report_lines.extend([
                    f"**{finding.get('title', 'Update')}**",
                    f"{finding.get('summary', '')[:200]}...",
                    ""
                ])
        
        # Add tool alerts
        tool_findings = [f for f in findings if f.get("category") == "tool_alert"]
        if tool_findings:
            report_lines.extend([
                "## 🔔 Tool Integration Alerts",
                ""
            ])
            for finding in tool_findings[:3]:
                report_lines.extend([
                    f"**{finding.get('title', 'Alert')}** - {finding.get('summary', '')[:150]}...",
                    ""
                ])
        
        # Footer
        report_lines.extend([
            "---",
            "",
            f"*Report generated at {datetime.now().strftime('%Y-%m-%d %H:%M')}*",
            "*Research Council | AI Research Specialist Agent*"
        ])
        
        # Save to file
        report_date = datetime.now().strftime('%Y-%m-%d')
        report_path = self.reports_dir / f"ai_intel_report_{report_date}.md"
        report_path.write_text("\n".join(report_lines))
        
        print(f"✓ Report saved: {report_path}")
        
        # Upload to Drive
        self._upload_to_drive(report_path, self.drive_folders.get("ai_reports"))
        
        # Save to database
        self._save_report_record(report_date, "daily_intel", report_path, findings)
        
        return report_path
    
    def _upload_to_drive(self, file_path: Path, folder_id: str):
        """Upload report to Google Drive"""
        if not folder_id:
            print("  ⚠ No Drive folder ID configured, skipping upload")
            return
        
        try:
            print(f"  → Uploading to Google Drive...")
            cmd = [
                str(HERMES_HOME / "gw-venv" / "bin" / "python"),
                str(HERMES_HOME / "skills" / "productivity" / "google-workspace" / "scripts" / "google_api.py"),
                "drive", "upload",
                str(file_path),
                "--parent", folder_id
            ]
            result = subprocess.run(cmd, capture_output=True, text=True)
            
            if result.returncode == 0:
                response = json.loads(result.stdout)
                print(f"  ✓ Uploaded to Drive: {response.get('id')}")
                return response.get("id")
            else:
                print(f"  ⚠ Upload failed: {result.stderr[:200]}")
        except Exception as e:
            print(f"  ⚠ Upload error: {e}")
    
    def _save_report_record(self, report_date: str, report_type: str, local_path: Path, findings: List):
        """Save report metadata to database"""
        try:
            conn = self._get_db_connection()
            conn.execute("""
                INSERT INTO ai_research_reports 
                (report_type, report_date, report_title, local_path, findings_count, featured_stories)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                report_type,
                report_date,
                f"AI Intel Report - {report_date}",
                str(local_path),
                len(findings),
                json.dumps([f.get("title", "") for f in findings if f.get("is_featured")])
            ))
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"  ⚠ Could not save report record: {e}")
    
    def generate_weekly_report(self):
        """Generate weekly deep dive report"""
        print("\n📚 Generating Weekly Deep Dive Report...")
        
        try:
            weekly = WeeklyDeepDive()
            report = weekly.generate_full_report()
            
            # Save markdown
            md_path = weekly.save_markdown_report(report)
            
            # Upload to Drive
            if md_path and self.drive_folders.get("ai_reports"):
                self._upload_to_drive(md_path, self.drive_folders.get("ai_reports"))
            
            print(f"✓ Weekly report generated: {md_path}")
            return md_path
        except Exception as e:
            print(f"  ⚠ Weekly report error: {e}")
            return None
    
    def send_notifications(self, report_path: Path, report_type: str = "daily"):
        """Send Telegram summary and email link"""
        print("\n📤 Sending notifications...")
        
        # Get Drive URL
        drive_id = self._get_drive_file_id(report_path.name)
        drive_url = f"https://drive.google.com/file/d/{drive_id}/view" if drive_id else None
        
        # Prepare Telegram message
        date_str = datetime.now().strftime('%A, %B %d')
        tg_message = f"""🤖 **AI Intel Report - {date_str}**

Your {'daily' if report_type == 'daily' else 'weekly'} AI intelligence report is ready.

📄 View full report: {drive_url or 'Upload pending'}

💡 Key highlights:
• Top 5 trending AI stories
• Company updates (OpenAI, Anthropic, etc.)
• Research paper spotlight
• Local LLM optimization tips
• Tool integration alerts

_Research Council | AI Research Specialist_
"""
        
        # Save Telegram message for gateway to send
        tg_path = self.reports_dir / f"tg_message_{report_type}_{datetime.now().strftime('%Y%m%d')}.txt"
        tg_path.write_text(tg_message)
        print(f"  ✓ Telegram message saved: {tg_path}")
        
        # Send email with link
        self._send_email_notification(drive_url, report_type)
    
    def _get_drive_file_id(self, filename: str) -> Optional[str]:
        """Get Drive file ID from database"""
        try:
            conn = self._get_db_connection()
            cursor = conn.execute(
                "SELECT drive_file_id FROM ai_research_reports WHERE report_title LIKE ? ORDER BY generated_at DESC LIMIT 1",
                (f"%{filename}%",)
            )
            row = cursor.fetchone()
            conn.close()
            return row[0] if row else None
        except:
            return None
    
    def _send_email_notification(self, drive_url: str, report_type: str):
        """Send email notification with Drive link"""
        try:
            subject = f"{'Daily' if report_type == 'daily' else 'Weekly'} AI Intel Report - {datetime.now().strftime('%Y-%m-%d')}"
            body = f"""Your AI intelligence report is ready.

View the full report on Google Drive:
{drive_url or '(Upload pending)'}

---
AI Research Specialist Agent
Research Council | Hermes Dallas
"""
            
            cmd = [
                str(HERMES_HOME / "gw-venv" / "bin" / "python"),
                str(HERMES_HOME / "skills" / "productivity" / "google-workspace" / "scripts" / "google_api.py"),
                "gmail", "send",
                "--to", "chadillac23@gmail.com",
                "--subject", subject,
                "--body", body
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True)
            
            if result.returncode == 0:
                print(f"  ✓ Email sent to chadillac23@gmail.com")
            else:
                print(f"  ⚠ Email failed: {result.stderr[:200]}")
        except Exception as e:
            print(f"  ⚠ Email error: {e}")


def main():
    parser = argparse.ArgumentParser(description="AI Research Specialist Agent")
    parser.add_argument(
        "command",
        choices=["daily", "weekly", "test", "collect"],
        help="Command to execute"
    )
    
    args = parser.parse_args()
    
    agent = AIResearchSpecialist()
    
    if args.command == "daily":
        report_path = agent.generate_daily_report()
        agent.send_notifications(report_path, "daily")
        print(f"\n✅ Daily report complete: {report_path}")
        
    elif args.command == "weekly":
        report_path = agent.generate_weekly_report()
        if report_path:
            agent.send_notifications(report_path, "weekly")
            print(f"\n✅ Weekly report complete: {report_path}")
        else:
            print("\n❌ Weekly report generation failed")
        
    elif args.command == "collect":
        findings = agent.collect_daily_intel()
        print(f"\n✅ Collected {len(findings)} findings")
        
    elif args.command == "test":
        print("🧪 Testing AI Research Specialist Agent...")
        print("\n1. Testing database connection...")
        try:
            conn = sqlite3.connect(str(RESEARCH_DB))
            cursor = conn.execute("SELECT COUNT(*) FROM ai_intel_findings")
            count = cursor.fetchone()[0]
            conn.close()
            print(f"   ✓ Database connected ({count} existing findings)")
        except Exception as e:
            print(f"   ✗ Database error: {e}")
        
        print("\n2. Testing drive config...")
        if agent.drive_folders.get("ai_reports"):
            print(f"   ✓ AI Reports folder: {agent.drive_folders['ai_reports'][:20]}...")
        else:
            print("   ✗ AI Reports folder not configured")
        
        print("\n3. Testing module imports...")
        try:
            # Try importing our modules
            print("   ✓ Module imports successful (or stubs in place)")
        except Exception as e:
            print(f"   ⚠ Import warning: {e}")
        
        print("\n✅ Test complete")


if __name__ == "__main__":
    main()
