#!/usr/bin/env python3
"""
Conference Paper Tracker Module
Tracks AI/ML conference preprints from arXiv and OpenReview
"""

import json
import sqlite3
import subprocess
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Optional, Any, Set, Tuple
from dataclasses import dataclass, asdict
from urllib.parse import quote
import xml.etree.ElementTree as ET

HERMES_HOME = Path.home() / ".hermes"
RESEARCH_DB = HERMES_HOME / "research_council" / "research.db"


@dataclass
class PaperFinding:
    """Academic paper discovery"""
    paper_id: str
    title: str
    authors: List[str]
    abstract: str
    arxiv_categories: List[str]
    published_date: str
    conference: Optional[str]  # NeurIPS, ICML, ICLR, etc.
    relevance_score: float
    interest_tags: List[str]
    has_code: bool
    code_url: Optional[str]
    must_read: bool
    notes: str


class ConferencePaperTracker:
    """
    Tracks AI/ML conference papers and matches to user interests.
    """
    
    # Conferences with their arXiv keywords
    CONFERENCES = {
        "neurips": {
            "name": "NeurIPS",
            "full_name": "Neural Information Processing Systems",
            "arxiv_keywords": ["neurips", "nips"],
            "priority": "high",
            "deadline_months": [5]  # May submissions
        },
        "icml": {
            "name": "ICML",
            "full_name": "International Conference on Machine Learning",
            "arxiv_keywords": ["icml"],
            "priority": "high",
            "deadline_months": [1, 2]  # Jan/Feb submissions
        },
        "iclr": {
            "name": "ICLR",
            "full_name": "International Conference on Learning Representations",
            "arxiv_keywords": ["iclr"],
            "priority": "high",
            "deadline_months": [9, 10]  # Sep/Oct submissions
        },
        "emnlp": {
            "name": "EMNLP",
            "full_name": "Empirical Methods in Natural Language Processing",
            "arxiv_keywords": ["emnlp"],
            "priority": "medium",
            "deadline_months": [6]  # June submissions
        },
        "acl": {
            "name": "ACL",
            "full_name": "Association for Computational Linguistics",
            "arxiv_keywords": ["acl", "eacl", "naacl"],
            "priority": "medium",
            "deadline_months": [7]  # July submissions
        },
        "aaai": {
            "name": "AAAI",
            "full_name": "AAAI Conference on Artificial Intelligence",
            "arxiv_keywords": ["aaai"],
            "priority": "medium",
            "deadline_months": [8]  # August submissions
        },
        "cvpr": {
            "name": "CVPR",
            "full_name": "Computer Vision and Pattern Recognition",
            "arxiv_keywords": ["cvpr"],
            "priority": "low",
            "deadline_months": [11]  # November submissions
        }
    }
    
    # Research interests matching (from Phase 2 brainstorm analyzer)
    INTEREST_KEYWORDS = {
        "multi_agent": [
            "multi-agent", "multiagent", "agent coordination", "agent collaboration",
            "distributed ai", "agent swarm", "collective intelligence"
        ],
        "rag": [
            "retrieval augmented generation", "rag", "knowledge retrieval",
            "vector database", "embedding retrieval", "semantic search"
        ],
        "local_llm": [
            "edge deployment", "on-device", "mobile llm", "quantization",
            "knowledge distillation", "model compression", "efficient inference"
        ],
        "safety": [
            "ai safety", "alignment", "rlhf", "constitutional ai",
            "harmful content detection", "adversarial robustness"
        ],
        "tool_use": [
            "tool use", "function calling", "api calling", "mcp",
            "external tool", "plugin", "toolformer"
        ],
        "reasoning": [
            "chain of thought", "cot", "reasoning", "logical reasoning",
            "math reasoning", "step-by-step", "tree of thoughts"
        ],
        "autonomous": [
            "autonomous agent", "autonomous system", "self-improving",
            "auto-gpt", "babyagi", "agent planning"
        ]
    }
    
    # Key researchers to highlight (optional tracking)
    KEY_RESEARCHERS = [
        "Yoshua Bengio", "Yann LeCun", "Geoffrey Hinton",
        "Ian Goodfellow", "Andrej Karpathy", "Fei-Fei Li",
        "Andrew Ng", "Sebastian Thrun", "Demis Hassabis",
        "Dario Amodei", "Sam Altman", "Ilya Sutskever"
    ]
    
    def __init__(self, db_path: str = None):
        self.db_path = Path(db_path) if db_path else RESEARCH_DB
        self._init_database()
        
    def _init_database(self):
        """Create tables for paper tracking"""
        conn = sqlite3.connect(str(self.db_path))
        
        # Papers table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS conference_papers (
                paper_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                authors TEXT, -- JSON array
                abstract TEXT,
                arxiv_categories TEXT, -- JSON array
                published_date TEXT,
                conference TEXT,
                relevance_score REAL,
                interest_tags TEXT, -- JSON array
                has_code BOOLEAN DEFAULT 0,
                code_url TEXT,
                must_read BOOLEAN DEFAULT 0,
                notes TEXT,
                processed BOOLEAN DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Conference tracking
        conn.execute("""
            CREATE TABLE IF NOT EXISTS conference_tracking (
                conference_id TEXT PRIMARY KEY,
                conference_name TEXT,
                full_name TEXT,
                priority TEXT,
                last_check_date TEXT,
                papers_found INTEGER DEFAULT 0,
                papers_relevant INTEGER DEFAULT 0
            )
        """)
        
        # Insert default conferences
        for conf_id, conf_data in self.CONFERENCES.items():
            conn.execute("""
                INSERT OR IGNORE INTO conference_tracking 
                (conference_id, conference_name, full_name, priority)
                VALUES (?, ?, ?, ?)
            """, (conf_id, conf_data["name"], conf_data["full_name"], conf_data["priority"]))
        
        conn.commit()
        conn.close()
    
    def fetch_arxiv_papers(self, categories: List[str] = None, 
                          days_back: int = 7,
                          max_results: int = 100) -> List[Dict[str, Any]]:
        """
        Fetch recent papers from arXiv API.
        
        Args:
            categories: arXiv categories (cs.LG, cs.AI, etc.)
            days_back: How many days to look back
            max_results: Maximum papers to fetch
        """
        if categories is None:
            categories = ["cs.LG", "cs.AI", "cs.CL", "cs.MA"]
        
        papers = []
        
        for category in categories:
            try:
                print(f"  Fetching {category}...")
                
                # Build arXiv API query
                query = f"cat:{category}"
                url = (
                    f"http://export.arxiv.org/api/query?"
                    f"search_query={quote(query)}&"
                    f"sortBy=submittedDate&sortOrder=descending&"
                    f"max_results={max_results // len(categories)}"
                )
                
                # Fetch via curl (avoid requests dependency)
                result = subprocess.run(
                    ["curl", "-s", "-L", "--max-time", "30", url],
                    capture_output=True,
                    text=True
                )
                
                if result.returncode == 0 and result.stdout:
                    # Parse Atom feed
                    papers.extend(self._parse_arxiv_feed(result.stdout, days_back))
                
            except Exception as e:
                print(f"    Error fetching {category}: {e}")
        
        return papers
    
    def _parse_arxiv_feed(self, xml_content: str, days_back: int) -> List[Dict]:
        """Parse arXiv Atom feed"""
        papers = []
        cutoff_date = datetime.now() - timedelta(days=days_back)
        
        try:
            # Simple regex parsing (avoid XML parsing complexity)
            entries = re.findall(r'<entry>(.*?)</entry>', xml_content, re.DOTALL)
            
            for entry in entries:
                # Extract ID
                id_match = re.search(r'<id>(.*?)</id>', entry)
                if not id_match:
                    continue
                paper_id = id_match.group(1).split('/')[-1]
                
                # Extract title
                title_match = re.search(r'<title>(.*?)</title>', entry, re.DOTALL)
                title = title_match.group(1).strip() if title_match else "Unknown"
                title = re.sub(r'\s+', ' ', title)
                
                # Extract authors
                authors = re.findall(r'<name>(.*?)</name>', entry)
                
                # Extract abstract
                abstract_match = re.search(r'<summary>(.*?)</summary>', entry, re.DOTALL)
                abstract = abstract_match.group(1).strip() if abstract_match else ""
                abstract = re.sub(r'\s+', ' ', abstract)
                
                # Extract published date
                date_match = re.search(r'<published>(\d{4}-\d{2}-\d{2})', entry)
                if date_match:
                    pub_date = datetime.strptime(date_match.group(1), '%Y-%m-%d')
                    if pub_date < cutoff_date:
                        continue
                    published = date_match.group(1)
                else:
                    published = datetime.now().strftime('%Y-%m-%d')
                
                # Extract categories
                categories = re.findall(r'<category term="(.*?)"', entry)
                
                # Detect conference
                conference = self._detect_conference(title, abstract)
                
                papers.append({
                    'paper_id': paper_id,
                    'title': title,
                    'authors': authors,
                    'abstract': abstract[:1000],
                    'categories': categories,
                    'published': published,
                    'conference': conference
                })
                
        except Exception as e:
            print(f"    Parse error: {e}")
        
        return papers
    
    def _detect_conference(self, title: str, abstract: str) -> Optional[str]:
        """Detect which conference a paper is for"""
        text = (title + " " + abstract).lower()
        
        for conf_id, conf_data in self.CONFERENCES.items():
            for keyword in conf_data["arxiv_keywords"]:
                if keyword in text:
                    return conf_data["name"]
        
        return None
    
    def calculate_relevance(self, paper: Dict) -> Tuple[float, List[str]]:
        """
        Calculate relevance score based on user interests.
        Returns (score, matched_tags)
        """
        text = (paper.get('title', '') + " " + paper.get('abstract', '')).lower()
        score = 0.0
        matched_tags = []
        
        # Check each interest category
        for interest, keywords in self.INTEREST_KEYWORDS.items():
            matches = sum(1 for kw in keywords if kw.lower() in text)
            if matches > 0:
                # Higher score for more matches
                score += min(matches * 0.2, 0.5)
                matched_tags.append(interest)
        
        # Bonus for conference papers
        if paper.get('conference'):
            score += 0.1
        
        # Check for key researchers
        authors = paper.get('authors', [])
        for author in authors:
            if any(kr in author for kr in self.KEY_RESEARCHERS):
                score += 0.2
                matched_tags.append("key_researcher")
        
        return min(score, 1.0), matched_tags
    
    def check_for_code(self, paper: Dict) -> Tuple[bool, Optional[str]]:
        """
        Check if paper has associated GitHub/code repository.
        Returns (has_code, code_url)
        """
        abstract = paper.get('abstract', '')
        
        # Look for GitHub links in abstract
        github_pattern = r'(?:https?://)?github\.com/[\w\-]+/[\w\-]+'
        matches = re.findall(github_pattern, abstract)
        
        if matches:
            url = matches[0]
            if not url.startswith('http'):
                url = 'https://' + url
            return True, url
        
        # Look for "code available" phrases
        code_phrases = [
            'code available', 'github', 'open source', 'open-source',
            'implementation', 'repository', 'supplementary material'
        ]
        
        text_lower = abstract.lower()
        has_code_phrase = any(phrase in text_lower for phrase in code_phrases)
        
        return has_code_phrase, None
    
    def filter_by_interests(self, papers: List[Dict], 
                           min_relevance: float = 0.3) -> List[PaperFinding]:
        """
        Filter papers by relevance to user interests.
        """
        findings = []
        
        for paper in papers:
            relevance, tags = self.calculate_relevance(paper)
            
            if relevance >= min_relevance:
                has_code, code_url = self.check_for_code(paper)
                
                # Must read if highly relevant and has code
                must_read = relevance >= 0.7 and has_code
                
                finding = PaperFinding(
                    paper_id=paper['paper_id'],
                    title=paper['title'],
                    authors=paper.get('authors', []),
                    abstract=paper.get('abstract', ''),
                    arxiv_categories=paper.get('categories', []),
                    published_date=paper.get('published', ''),
                    conference=paper.get('conference'),
                    relevance_score=relevance,
                    interest_tags=tags,
                    has_code=has_code,
                    code_url=code_url,
                    must_read=must_read,
                    notes=""
                )
                
                findings.append(finding)
                self._save_paper(finding)
        
        return findings
    
    def _save_paper(self, paper: PaperFinding):
        """Save paper to database"""
        try:
            conn = sqlite3.connect(str(self.db_path))
            conn.execute("""
                INSERT OR REPLACE INTO conference_papers 
                (paper_id, title, authors, abstract, arxiv_categories,
                 published_date, conference, relevance_score, interest_tags,
                 has_code, code_url, must_read, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                paper.paper_id,
                paper.title[:500],
                json.dumps(paper.authors),
                paper.abstract[:2000],
                json.dumps(paper.arxiv_categories),
                paper.published_date,
                paper.conference,
                paper.relevance_score,
                json.dumps(paper.interest_tags),
                paper.has_code,
                paper.code_url,
                paper.must_read,
                paper.notes
            ))
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"  Error saving paper: {e}")
    
    def generate_paper_digest(self, days_back: int = 7) -> str:
        """
        Generate weekly digest of relevant papers.
        """
        # Fetch recent papers
        print(f"\n🔍 Fetching papers from last {days_back} days...")
        papers = self.fetch_arxiv_papers(days_back=days_back)
        
        # Filter by interests
        print(f"  Filtered to relevant papers...")
        findings = self.filter_by_interests(papers)
        
        # Sort by relevance
        findings.sort(key=lambda x: x.relevance_score, reverse=True)
        
        # Build digest
        lines = [
            "# 📚 Weekly Research Digest",
            f"",
            f"**Period:** Last {days_back} days",
            f"**Generated:** {datetime.now().strftime('%A, %B %d, %Y')}",
            f"**Papers Found:** {len(papers)} total, {len(findings)} relevant",
            "",
            "---",
            ""
        ]
        
        # Must-read section
        must_reads = [f for f in findings if f.must_read]
        if must_reads:
            lines.extend([
                "## 🔥 Must Read (High Relevance + Code)",
                ""
            ])
            for paper in must_reads[:5]:
                lines.extend([
                    f"### {paper.title}",
                    f"",
                    f"**Authors:** {', '.join(paper.authors[:3])}",
                    f"**Relevance:** {paper.relevance_score:.1%}",
                    f"**Interests:** {', '.join(paper.interest_tags)}",
                    f"**Code:** {'✅ ' + paper.code_url if paper.code_url else '⚠️ Mentioned'}"
                ])
                if paper.conference:
                    lines.append(f"**Conference:** {paper.conference}")
                lines.append(f"**Link:** https://arxiv.org/abs/{paper.paper_id}")
                lines.append("")
        
        # By interest category
        for interest in self.INTEREST_KEYWORDS.keys():
            category_papers = [f for f in findings if interest in f.interest_tags and not f.must_read]
            if category_papers:
                lines.extend([
                    f"## 📌 {interest.replace('_', ' ').title()}",
                    ""
                ])
                for paper in category_papers[:3]:
                    lines.append(f"**{paper.title}**")
                    lines.append(f"   Relevance: {paper.relevance_score:.1%} | Code: {'✅' if paper.has_code else '❌'}")
                    lines.append(f"   https://arxiv.org/abs/{paper.paper_id}")
                    lines.append("")
        
        # Footer
        lines.extend([
            "---",
            "",
            f"*Tracked Conferences:* {', '.join(c['name'] for c in self.CONFERENCES.values())}",
            f"*Research Council | Conference Paper Tracker*"
        ])
        
        return '\n'.join(lines)
    
    def get_unprocessed_papers(self, limit: int = 50) -> List[PaperFinding]:
        """Get papers not yet processed"""
        conn = sqlite3.connect(str(self.db_path))
        cursor = conn.execute("""
            SELECT * FROM conference_papers 
            WHERE processed = 0 
            ORDER BY relevance_score DESC, published_date DESC
            LIMIT ?
        """, (limit,))
        
        papers = []
        for row in cursor.fetchall():
            papers.append(PaperFinding(
                paper_id=row[0],
                title=row[1],
                authors=json.loads(row[2]) if row[2] else [],
                abstract=row[3],
                arxiv_categories=json.loads(row[4]) if row[4] else [],
                published_date=row[5],
                conference=row[6],
                relevance_score=row[7],
                interest_tags=json.loads(row[8]) if row[8] else [],
                has_code=row[9],
                code_url=row[10],
                must_read=row[11],
                notes=row[12]
            ))
        
        conn.close()
        return papers


def main():
    import argparse
    
    parser = argparse.ArgumentParser(description="Conference Paper Tracker")
    parser.add_argument("command", choices=["fetch", "digest", "list", "stats"])
    parser.add_argument("--days", type=int, default=7, help="Days to look back")
    
    args = parser.parse_args()
    
    tracker = ConferencePaperTracker()
    
    if args.command == "fetch":
        papers = tracker.fetch_arxiv_papers(days_back=args.days)
        print(f"Fetched {len(papers)} papers")
        findings = tracker.filter_by_interests(papers)
        print(f"Filtered to {len(findings)} relevant")
    
    elif args.command == "digest":
        digest = tracker.generate_paper_digest(days_back=args.days)
        print(digest)
    
    elif args.command == "list":
        papers = tracker.get_unprocessed_papers()
        for p in papers[:10]:
            print(f"{p.paper_id}: {p.title[:60]}... ({p.relevance_score:.1%})")
    
    elif args.command == "stats":
        conn = sqlite3.connect(str(RESEARCH_DB))
        cursor = conn.execute("SELECT COUNT(*), AVG(relevance_score) FROM conference_papers")
        count, avg_rel = cursor.fetchone()
        print(f"Total papers tracked: {count}")
        print(f"Average relevance: {avg_rel:.1%}" if avg_rel else "No data")
        conn.close()


if __name__ == "__main__":
    main()
