"""
Advanced Newsletter Parser Module for AI Research Agent.

This module performs deep parsing of The Neuron and Lenny's newsletters
from Gmail, extracting structured stories with full metadata.

Supported newsletters:
- The Neuron (theneuron@theneuron.ai)
- Lenny's Newsletter (newsletter@lennysnewsletter.com)

Usage:
    parser = AdvancedNewsletterParser()
    stories = parser.process_newsletters()
"""

import re
import json
import sqlite3
import base64
import subprocess
import sys
from datetime import datetime
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, asdict
from email.header import decode_header
from html.parser import HTMLParser
from urllib.parse import unquote
import imaplib
import email
from email.message import EmailMessage
from pathlib import Path

HERMES_HOME = Path.home() / ".hermes"


@dataclass
class Story:
    """Data class for parsed newsletter stories."""
    headline: str
    content: str
    category: str  # product_launch, research, tool, industry_news, opinion
    source_url: str
    source_newsletter: str  # 'the_neuron' or 'lennys'
    is_actionable: bool
    is_sponsored: bool
    collected_at: str
    metadata: Dict[str, Any]


class MLStripper(HTMLParser):
    """Strip HTML tags from text."""
    
    def __init__(self):
        super().__init__()
        self.reset()
        self.fed = []
    
    def handle_data(self, d):
        self.fed.append(d)
    
    def get_data(self):
        return ''.join(self.fed)


def strip_html(html: str) -> str:
    """Remove HTML tags from text."""
    s = MLStripper()
    try:
        s.feed(html)
        return s.get_data()
    except:
        # Fallback: simple regex
        return re.sub(r'<[^>]+>', '', html)


class AdvancedNewsletterParser:
    """
    Advanced parser for AI newsletters from Gmail.
    
    Attributes:
        db_path (str): Path to SQLite database
        gmail_user (str): Gmail address to check
        processed_ids (set): Set of already processed email IDs
    """
    
    # Newsletter sender configurations
    NEWSLETTER_CONFIGS = {
        'the_neuron': {
            'from_emails': ['theneuron@theneuron.ai', 'theneuron@mg.theneurondaily.com', 'theneuron@newsletter.theneurondaily.com'],
            'display_name': 'The Neuron',
            'top_stories_patterns': [
                r'Top stories?.*?\n(.*?)(?=\n\n|$)',
                r'Here are the top stories?.*?\n(.*?)(?=\n{2,}|$)',
                r'what you need to know.*?\n(.*?)(?=\n{2,}|$)',
            ]
        },
        'lennys': {
            'from_emails': ['newsletter@lennysnewsletter.com', 'lenny@lennysnewsletter.com', 'lenny@substack.com', 'lenny+how-i-ai@substack.com'],
            'display_name': "Lenny's Newsletter",
            'top_stories_patterns': [
                r"This week['']s top picks?.*?\n(.*?)(?=\n{2,}|$)",
                r'This week.*?\n(.*?)(?=\n{2,}|Quick bites|$)',
                r"What['']s new\??.*?\n(.*?)(?=\n{2,}|$)",
            ]
        }
    }
    
    # AI-related keywords for filtering Lenny's content
    AI_KEYWORDS = [
        'artificial intelligence', 'machine learning', 'llm', 'gpt-',
        'claude', 'openai', 'anthropic', 'ai agent', 'agents', 'autonomous',
        'copilot', 'codex', 'chatbot', 'generative ai', 'genai', 'rag ',
        'vector database', 'embedding', 'fine-tuning', 'prompt engineering',
        'chain of thought', 'reasoning model', 'multimodal', 'tokenizer',
        'inference', 'foundation model', 'large language model',
        'slm', 'small language model', 'mcp', 'model context protocol',
        'ai tool', 'ai model', 'ai system', 'ai platform', 'ai startup',
        'ai product', 'ai feature', 'ai capability', 'ai research'
    ]
    
    def _is_ai_related(self, text: str) -> bool:
        """Check if text contains AI-related keywords."""
        text_lower = text.lower()
        return any(keyword in text_lower for keyword in self.AI_KEYWORDS)
    
    # Action keywords for detecting actionable content
    ACTION_KEYWORDS = [
        'try it', 'sign up', 'apply now', 'get started', 'download',
        'free trial', 'beta access', 'early access', 'join waitlist',
        'available now', 'launching today', 'just released',
        'open source', 'github', 'demo', 'free', 'pricing'
    ]
    
    # Sponsored indicators
    SPONSORED_INDICATORS = [
        'sponsored', 'advertisement', 'partner', 'promoted',
        'paid content', 'in partnership', 'brought to you by'
    ]
    
    def __init__(self, 
                 db_path: str = "/home/cleonard23/.hermes/research_council/ai_intel.db",
                 gmail_user: str = "chadillac23@gmail.com"):
        """
        Initialize the parser.
        
        Args:
            db_path: Path to SQLite database
            gmail_user: Gmail address to check
        """
        self.db_path = db_path
        self.gmail_user = gmail_user
        self.processed_ids = self._load_processed_ids()
        self._ensure_table_schema()
    
    def _load_processed_ids(self) -> set:
        """Load previously processed email IDs from database."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Ensure table exists with email_id column
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS processed_newsletters (
                    email_id TEXT PRIMARY KEY,
                    processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    newsletter_type TEXT
                )
            ''')
            
            cursor.execute('SELECT email_id FROM processed_newsletters')
            ids = {row[0] for row in cursor.fetchall()}
            conn.close()
            return ids
        except Exception as e:
            print(f"Error loading processed IDs: {e}")
            return set()
    
    def _mark_email_processed(self, email_id: str, newsletter_type: str) -> bool:
        """Mark an email as processed."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                INSERT OR REPLACE INTO processed_newsletters (email_id, newsletter_type)
                VALUES (?, ?)
            ''', (email_id, newsletter_type))
            
            conn.commit()
            conn.close()
            self.processed_ids.add(email_id)
            return True
        except Exception as e:
            print(f"Error marking email processed: {e}")
            return False
    
    def _ensure_table_schema(self) -> None:
        """Ensure database tables have correct schema."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Main findings table - extend if needed
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS ai_intel_findings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,
                category TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT,
                url TEXT,
                relevance_score REAL DEFAULT 0.0,
                is_featured INTEGER DEFAULT 0,
                collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                metadata TEXT
            )
        ''')
        
        # Processed newsletters table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS processed_newsletters (
                email_id TEXT PRIMARY KEY,
                processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                newsletter_type TEXT
            )
        ''')
        
        # Newsletter stories table (detailed storage)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS newsletter_stories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email_id TEXT,
                headline TEXT NOT NULL,
                content TEXT,
                category TEXT,
                source_url TEXT,
                source_newsletter TEXT,
                is_actionable INTEGER DEFAULT 0,
                is_sponsored INTEGER DEFAULT 0,
                collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                metadata TEXT,
                FOREIGN KEY (email_id) REFERENCES processed_newsletters(email_id)
            )
        ''')
        
        conn.commit()
        conn.close()
    
    def fetch_full_content(self, email_id: str) -> Optional[Dict[str, Any]]:
        """
        Fetch complete email body from Gmail using Google API.
        
        Args:
            email_id: Gmail message ID
            
        Returns:
            Dict with subject, from, date, html_body, text_body
        """
        try:
            # Use Google API CLI to fetch email
            google_api_path = HERMES_HOME / "skills" / "productivity" / "google-workspace" / "scripts" / "google_api.py"
            python_path = HERMES_HOME / "gw-venv" / "bin" / "python"
            cmd = [str(python_path), str(google_api_path), "gmail", "get", email_id, "--format", "json"]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            
            if result.returncode == 0 and result.stdout:
                data = json.loads(result.stdout)
                return {
                    'subject': data.get('subject', ''),
                    'from': data.get('from', ''),
                    'date': data.get('date', ''),
                    'html_body': data.get('html_body', data.get('body', '')),
                    'text_body': data.get('body', ''),
                    'email_id': email_id
                }
        except Exception as e:
            print(f"Google API error for {email_id}: {e}")
        
        # Fallback: return minimal data
        return None
    
    def get_unread_newsletters(self) -> List[Dict[str, Any]]:
        """
        Get unread newsletters from Gmail using Google API.
        
        Returns:
            List of email metadata dicts
        """
        emails = []
        
        # Build search query for both newsletters
        from_query = " OR ".join([
            "from:theneuron@theneuron.ai",
            "from:theneuron@mg.theneurondaily.com",
            "from:theneuron@newsletter.theneurondaily.com",
            "from:newsletter@lennysnewsletter.com",
            "from:lenny@lennysnewsletter.com",
            "from:lenny@substack.com",
            "from:lenny+how-i-ai@substack.com"
        ])
        
        search_query = f"{from_query} is:unread"
        
        try:
            # Use Google API CLI to search emails
            google_api_path = HERMES_HOME / "skills" / "productivity" / "google-workspace" / "scripts" / "google_api.py"
            python_path = HERMES_HOME / "gw-venv" / "bin" / "python"
            cmd = [str(python_path), str(google_api_path), "gmail", "search", search_query, "--max", "20"]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            
            if result.returncode == 0 and result.stdout:
                email_list = json.loads(result.stdout)
                for email_data in email_list:
                    email_id = email_data.get('id', '')
                    
                    if email_id and email_id not in self.processed_ids:
                        emails.append({
                            'id': email_id,
                            'subject': email_data.get('subject', ''),
                            'from': email_data.get('from', ''),
                            'date': email_data.get('date', ''),
                            'snippet': email_data.get('snippet', '')
                        })
        except Exception as e:
            print(f"Error fetching unread newsletters: {e}")
        
        print(f"Found {len(emails)} unread newsletter emails")
        return emails
    
    def parse_neuron_content(self, body: str) -> List[Story]:
        """
        Extract ALL structured stories from The Neuron newsletter.
        Captures: main features, bullet points, tips, tools, Around the Horn, Midweek Wisdom.
        Filters out: sponsored content, ads, partner sections.
        """
        stories = []
        body = strip_html(body) if '<' in body else body
        
        # Track sponsored sections to exclude
        sponsored_sections = self._identify_sponsored_sections(body)
        
        # 1. Extract "Here's what happened in AI today" bullet points
        today_section = re.search(
            r"(?:Here's what happened in AI today|What happened in AI today|Top stories today)[:\s]*\n+((?:\*\s+.+\n+)+)",
            body, re.IGNORECASE
        )
        if today_section:
            bullets = re.findall(r'\*\s+(.+?)(?=\n\*|\n{2,}|$)', today_section.group(1), re.DOTALL)
            for bullet in bullets:
                bullet = bullet.strip()
                if bullet and len(bullet) > 20:
                    url = self._extract_url(bullet)
                    # Clean up the bullet text
                    headline = bullet.split('.')[0] if '.' in bullet else bullet[:100]
                    if len(headline) > 150:
                        headline = headline[:150] + "..."
                    
                    is_sponsored = self._is_sponsored_content(bullet, headline)
                    if not is_sponsored:
                        stories.append(Story(
                            headline=headline,
                            content=bullet[:2000],
                            category='daily_brief',
                            source_url=url,
                            source_newsletter='the_neuron',
                            is_actionable=self.detect_action_items(bullet, headline),
                            is_sponsored=False,
                            collected_at=datetime.now().isoformat(),
                            metadata={'section': 'daily_brief', 'type': 'bullet'}
                        ))
        
        # 2. Extract main feature stories (headlines with # or **)
        # Pattern: # Headline followed by content until next # or major section
        feature_pattern = r'(?:^|\n)(?:#|##)\s+([^\n]+)\n+((?:(?!\n(?:#|##)\s|Treats to Try|Around the Horn|Midweek Wisdom|FROM OUR PARTNERS|A Cat\'s Commentary).)*?)\n*(?=\n(?:#|##)\s|Treats to Try|Around the Horn|Midweek Wisdom|FROM OUR PARTNERS|A Cat\'s Commentary|$)'
        for match in re.finditer(feature_pattern, body, re.DOTALL | re.IGNORECASE):
            headline = match.group(1).strip()
            content = match.group(2).strip()
            
            # Skip section headers and short content
            skip_patterns = [
                'treats to try', 'around the horn', 'midweek wisdom', 
                'from our partners', 'cat', 'trivia', 'meme', 
                'trending:', 'podcast eps', 'new from the neuron:',
                'why reflection ai', 'intelligent insights:'
            ]
            if len(content) < 100 or any(skip in headline.lower() for skip in skip_patterns):
                continue
            
            # Skip if in sponsored section
            if self._is_in_sponsored_section(match.start(), sponsored_sections):
                continue
            
            url = self._extract_url(content)
            is_sponsored = self._is_sponsored_content(content, headline)
            
            if not is_sponsored:
                stories.append(Story(
                    headline=headline[:200],
                    content=content[:4000],
                    category=self._categorize_neuron_content(headline, content),
                    source_url=url,
                    source_newsletter='the_neuron',
                    is_actionable=self.detect_action_items(content, headline),
                    is_sponsored=False,
                    collected_at=datetime.now().isoformat(),
                    metadata={'section': 'main_feature', 'word_count': len(content.split())}
                ))
        
        # 3. Extract "Around the Horn" items
        around_horn = re.search(
            r'(?:Around the Horn|Around the horn)[:\s]*\n+((?:(?!Midweek Wisdom|FROM OUR PARTNERS|A Cat\'s Commentary).)*?)(?=\n(?:Midweek Wisdom|FROM OUR PARTNERS|A Cat\'s Commentary|$))',
            body, re.DOTALL | re.IGNORECASE
        )
        if around_horn:
            horn_content = around_horn.group(1)
            # Find numbered items
            horn_items = re.findall(r'\d+\.\s+(.+?)(?=\n\d+\.|\n{2,}|$)', horn_content, re.DOTALL)
            for item in horn_items:
                item = item.strip()
                if item and len(item) > 20:
                    url = self._extract_url(item)
                    headline = item.split('.')[0] if '.' in item else item[:100]
                    if len(headline) > 150:
                        headline = headline[:150] + "..."
                    
                    is_sponsored = self._is_sponsored_content(item, headline)
                    if not is_sponsored:
                        stories.append(Story(
                            headline=headline,
                            content=item[:1500],
                            category='industry_news',
                            source_url=url,
                            source_newsletter='the_neuron',
                            is_actionable=self.detect_action_items(item, headline),
                            is_sponsored=False,
                            collected_at=datetime.now().isoformat(),
                            metadata={'section': 'around_the_horn', 'type': 'numbered_item'}
                        ))
        
        # 4. Extract "Midweek Wisdom" / wisdom items
        wisdom_section = re.search(
            r'(?:Midweek Wisdom|Midweek wisdom)[:\s]*\n+((?:(?!A Cat\'s Commentary|FROM OUR PARTNERS).)*?)(?=\n(?:A Cat\'s Commentary|FROM OUR PARTNERS|$))',
            body, re.DOTALL | re.IGNORECASE
        )
        if wisdom_section:
            wisdom_content = wisdom_section.group(1)
            wisdom_items = re.findall(r'\*\s+(.+?)(?=\n\*|\n{2,}|$)', wisdom_content, re.DOTALL)
            for item in wisdom_items:
                item = item.strip()
                if item and len(item) > 30:
                    url = self._extract_url(item)
                    headline = item.split('.')[0] if '.' in item else item[:100]
                    if len(headline) > 150:
                        headline = headline[:150] + "..."
                    
                    is_sponsored = self._is_sponsored_content(item, headline)
                    if not is_sponsored:
                        stories.append(Story(
                            headline=headline,
                            content=item[:1500],
                            category='opinion_analysis',
                            source_url=url,
                            source_newsletter='the_neuron',
                            is_actionable=self.detect_action_items(item, headline),
                            is_sponsored=False,
                            collected_at=datetime.now().isoformat(),
                            metadata={'section': 'midweek_wisdom', 'type': 'bullet'}
                        ))
        
        # 5. Extract "Prompt Tip of the Day"
        prompt_tip = re.search(
            r'(?:Prompt Tip of the Day|# Prompt Tip)[:\s]*\n+((?:(?!Treats to Try|Around the Horn).)*?)(?=\n(?:Treats to Try|Around the Horn|$))',
            body, re.DOTALL | re.IGNORECASE
        )
        if prompt_tip:
            tip_content = prompt_tip.group(1).strip()
            if len(tip_content) > 50:
                url = self._extract_url(tip_content)
                stories.append(Story(
                    headline="Prompt Tip of the Day",
                    content=tip_content[:2500],
                    category='tool',
                    source_url=url,
                    source_newsletter='the_neuron',
                    is_actionable=True,
                    is_sponsored=False,
                    collected_at=datetime.now().isoformat(),
                    metadata={'section': 'prompt_tip', 'type': 'tip'}
                ))
        
        # 6. Extract "Treats to Try" (tools) - but filter sponsored
        treats_section = re.search(
            r'(?:Treats to Try|# Treats to Try)[:\s]*\n+((?:(?!Around the Horn|Midweek Wisdom).)*?)(?=\n(?:Around the Horn|Midweek Wisdom|$))',
            body, re.DOTALL | re.IGNORECASE
        )
        if treats_section:
            treats_content = treats_section.group(1)
            # Find numbered tool items
            tool_items = re.findall(r'\d+\.\s*\*?\[?([^\]]+)\]?\*?\s*\(?([^\)]*)\)?\s*[:\-]?\s*(.+?)(?=\n\d+\.|\n{2,}|$)', treats_content, re.DOTALL)
            for i, (name, url_part, desc) in enumerate(tool_items):
                # Check if marked as sponsored/partner
                is_sponsored = '*' in name or 'partner' in desc.lower() or i == 0  # First item usually sponsored
                if not is_sponsored:
                    url = self._extract_url(desc) or url_part
                    stories.append(Story(
                        headline=f"Tool: {name.strip()[:100]}",
                        content=desc.strip()[:1500],
                        category='tool',
                        source_url=url,
                        source_newsletter='the_neuron',
                        is_actionable=True,
                        is_sponsored=False,
                        collected_at=datetime.now().isoformat(),
                        metadata={'section': 'treats_to_try', 'type': 'tool'}
                    ))
        
        return stories
    
    def _identify_sponsored_sections(self, body: str) -> List[Tuple[int, int]]:
        """Identify start/end positions of sponsored sections."""
        sections = []
        
        # Pattern: FROM OUR PARTNERS, Advertisement, Sponsored, etc.
        sponsored_headers = [
            r'FROM OUR PARTNERS',
            r'\*\*FROM OUR PARTNERS\*\*',
            r'#.*Advertisement',
            r'\*\*Advertisement\*\*',
            r'SPONSORED',
            r'\*Asterisk \*= from our partners',
            r'Want to show up in The Neuron\?.*advertise',
            r'Want to reach.*readers.*advertise',
        ]
        
        for pattern in sponsored_headers:
            for match in re.finditer(pattern, body, re.IGNORECASE):
                # Find the end of this section (next major header or double newline)
                start = match.start()
                end_match = re.search(r'\n#{1,2}\s|\n\n[A-Z][^a-z]{3,}|\n---', body[start:start+5000])
                end = start + end_match.start() if end_match else min(start + 3000, len(body))
                sections.append((start, end))
        
        return sections
    
    def _is_in_sponsored_section(self, pos: int, sections: List[Tuple[int, int]]) -> bool:
        """Check if a position is within a sponsored section."""
        return any(start <= pos <= end for start, end in sections)
    
    def _is_sponsored_content(self, content: str, headline: str) -> bool:
        """Check if content is sponsored based on indicators."""
        text = (headline + " " + content).lower()
        
        # Check against sponsored indicators
        for indicator in self.SPONSORED_INDICATORS:
            if indicator.lower() in text:
                return True
        
        # Additional patterns for The Neuron
        sponsored_patterns = [
            r'\*\s*asterisk.*partner',
            r'from our partners',
            r'advertise to.*readers',
            r'sponsored by',
            r'in partnership with',
            r'brought to you by',
        ]
        
        for pattern in sponsored_patterns:
            if re.search(pattern, text, re.IGNORECASE):
                return True
        
        return False
    
    def _categorize_neuron_content(self, headline: str, content: str) -> str:
        """Categorize Neuron content based on headline and content."""
        text = (headline + " " + content).lower()
        
        if any(kw in text for kw in ['security', 'vulnerability', 'hack', 'cyber', 'bug', 'exploit']):
            return 'security'
        elif any(kw in text for kw in ['research', 'study', 'paper', 'arxiv', 'university', 'researchers']):
            return 'research'
        elif any(kw in text for kw in ['launched', 'released', 'announced', 'new product', 'new feature']):
            return 'product_launch'
        elif any(kw in text for kw in ['coding', 'developer', 'api', 'github', 'code', 'programming']):
            return 'tool'
        elif any(kw in text for kw in ['prompt', 'tip', 'how to', 'guide', 'tutorial']):
            return 'tool'
        else:
            return 'industry_news'
    
    def _parse_neuron_alt(self, body: str) -> List[Story]:
        """Alternative parsing for The Neuron when standard patterns don't match."""
        stories = []
        
        # Split by double newlines for sections
        sections = re.split(r'\n{2,}', body)
        
        current_story = None
        for section in sections:
            section = section.strip()
            if not section or len(section) < 30:
                continue
            
            # Check if this looks like a headline (short, capitalized)
            lines = section.split('\n')
            first_line = lines[0].strip()
            
            if len(first_line) < 100 and first_line and first_line[0].isupper():
                # Save previous story if exists
                if current_story:
                    stories.append(current_story)
                
                content = '\n'.join(lines[1:]) if len(lines) > 1 else section
                url = self._extract_url(section)
                
                current_story = Story(
                    headline=first_line[:200],
                    content=content[:4000],
                    category=self.categorize_story_by_type(content, first_line),
                    source_url=url,
                    source_newsletter='the_neuron',
                    is_actionable=self.detect_action_items(content, first_line),
                    is_sponsored=False,
                    collected_at=datetime.now().isoformat(),
                    metadata={'parsed_method': 'alt'}
                )
            elif current_story:
                # Append to current story
                current_story.content += '\n' + section[:2000]
        
        if current_story:
            stories.append(current_story)
        
        return stories
    
    def parse_lennys_content(self, body: str) -> List[Story]:
        """
        Extract stories from Lenny's Newsletter.
        
        Lenny's format:
        - "This week's top picks" section
        - Numbered lists with links
        - "Quick bites" section
        - Sponsored content clearly marked
        
        Args:
            body: Email body text
            
        Returns:
            List of Story objects
        """
        stories = []
        body = strip_html(body) if '<' in body else body
        
        # Find main content sections
        # Look for "top picks" or story indicators
        sections = re.split(r'\n{2,}', body)
        
        in_top_picks = False
        in_quick_bites = False
        
        for i, section in enumerate(sections):
            section_lower = section.lower()
            
            # Detect section markers
            if any(marker in section_lower for marker in ["top picks", "this week", "what's new"]):
                in_top_picks = True
                in_quick_bites = False
                continue
            
            if "quick bites" in section_lower:
                in_top_picks = False
                in_quick_bites = True
                continue
            
            if "sponsor" in section_lower or "advertisement" in section_lower:
                in_top_picks = False
                in_quick_bites = False
                continue
            
            # Parse numbered items
            numbered_match = re.match(r'^\s*(?:\d+\.|[\(\[]\d+[\)\]])\s*(.+)', section, re.DOTALL)
            if numbered_match:
                content = numbered_match.group(1).strip()
                lines = content.split('\n')
                headline = lines[0][:200]
                full_content = content[:4000]
                
                url = self._extract_url(content)
                
                # Quick bites are shorter summaries
                category = 'industry_news' if in_quick_bites else self.categorize_story_by_type(full_content, headline)
                
                is_sponsored = any(ind.lower() in section_lower for ind in self.SPONSORED_INDICATORS)
                
                # Filter for AI-related content only
                combined_text = f"{headline} {full_content}"
                if not self._is_ai_related(combined_text):
                    continue
                
                story = Story(
                    headline=headline,
                    content=full_content,
                    category=category,
                    source_url=url,
                    source_newsletter='lennys',
                    is_actionable=self.detect_action_items(full_content, headline),
                    is_sponsored=is_sponsored,
                    collected_at=datetime.now().isoformat(),
                    metadata={
                        'section': 'quick_bites' if in_quick_bites else 'top_picks',
                        'list_position': i
                    }
                )
                stories.append(story)
        
        # Fallback: try link extraction
        if not stories:
            stories = self._parse_lennys_links(body)
        
        return stories
    
    def _parse_lennys_links(self, body: str) -> List[Story]:
        """Parse Lenny's by extracting all significant links with context."""
        stories = []
        
        # Find URLs with surrounding context
        url_pattern = r'(https?://[^\s<>"\']+)'
        for match in re.finditer(url_pattern, body):
            url = match.group(1)
            
            # Get surrounding text (100 chars before and after)
            start = max(0, match.start() - 100)
            end = min(len(body), match.end() + 100)
            context = body[start:end]
            
            # Extract potential headline (text before URL)
            before = body[start:match.start()].strip()
            lines = before.split('\n')
            headline = lines[-1][:200] if lines else "Link from Lenny's Newsletter"
            
            # Skip if just a footer/social link
            if any(skip in url.lower() for skip in ['twitter.com', 'facebook.com', 'unsubscribe']):
                continue
            
            # Filter for AI-related content only
            combined_text = f"{headline} {context}"
            if not self._is_ai_related(combined_text):
                continue
            
            # Skip very short fragments (likely just links)
            if len(headline) < 30:
                continue
            
            # Skip social media profile links
            if any(social in url.lower() for social in ['twitter.com', 'x.com/jack', 'x.com/jeremys', 'linkedin.com/in/']):
                continue
            
            # Skip obvious non-AI content (TV shows, movies, general products)
            non_ai_patterns = ['prime video', 'netflix', 'hulu', 'disney+', 'season 1', 'on apple tv', 'on hbo']
            if any(pattern in headline.lower() for pattern in non_ai_patterns):
                continue
            
            story = Story(
                headline=headline or "Article from Lenny's Newsletter",
                content=context[:4000],
                category='industry_news',
                source_url=url,
                source_newsletter='lennys',
                is_actionable=self.detect_action_items(context, headline),
                is_sponsored=False,
                collected_at=datetime.now().isoformat(),
                metadata={'parsed_method': 'link_extraction'}
            )
            stories.append(story)
        
        # Remove duplicates by URL
        seen_urls = set()
        unique_stories = []
        for s in stories:
            if s.source_url not in seen_urls:
                seen_urls.add(s.source_url)
                unique_stories.append(s)
        
        return unique_stories
    
    def extract_stories_with_html(self, html_body: str, newsletter_type: str) -> List[Story]:
        """
        Parse stories from HTML email body.
        
        Args:
            html_body: HTML email content
            newsletter_type: 'the_neuron' or 'lennys'
            
        Returns:
            List of Story objects
        """
        stories = []
        
        # Convert HTML to text first
        text_body = strip_html(html_body)
        
        if newsletter_type == 'the_neuron':
            stories = self.parse_neuron_content(text_body)
            # Try to extract links from HTML for better URL capture
            for story in stories:
                if not story.source_url:
                    story.source_url = self._extract_first_link_from_html(html_body, story.headline)
        elif newsletter_type == 'lennys':
            stories = self.parse_lennys_content(text_body)
            for story in stories:
                if not story.source_url:
                    story.source_url = self._extract_first_link_from_html(html_body, story.headline)
        
        return stories
    
    def _extract_url(self, text: str) -> str:
        """Extract URL from text."""
        url_pattern = r'(https?://[^\s<>"\'\)\]]+)'
        match = re.search(url_pattern, text)
        if match:
            url = match.group(1).rstrip('.,;')
            # Remove tracking parameters
            url = re.sub(r'\?utm_[^&]*(&|$)', '?', url)
            url = re.sub(r'&utm_[^&]*', '', url)
            return url
        return ""
    
    def _extract_first_link_from_html(self, html: str, near_text: str) -> str:
        """Extract link near specific text from HTML."""
        # Find the text in HTML and get nearest <a> tag
        safe_text = re.escape(near_text[:50])
        pattern = rf'{safe_text}.*?<a[^>]+href=["\']([^"\']+)["\']'
        match = re.search(pattern, html, re.DOTALL | re.IGNORECASE)
        if match:
            return match.group(1)
        
        # Fallback: find any link
        return self._extract_url(html)
    
    def categorize_story_by_type(self, content: str, headline: str = "") -> str:
        """
        Categorize story by type based on content analysis.
        
        Categories:
        - product_launch: New product/feature announcements
        - research: Academic or technical research
        - tool: Developer tools, libraries, frameworks
        - industry_news: Business/funding/industry updates
        - opinion: Analysis, commentary, predictions
        
        Args:
            content: Story content
            headline: Story headline
            
        Returns:
            Category string
        """
        text = (headline + " " + content).lower()
        
        # Pattern matching for categories
        # Check funding/industry news first (override product launches that mention funding)
        if any(word in text for word in ['funding', 'raises', 'raised', 'million', 'billion', 
                                         'series', 'seed', 'valuation',
                                         'acquired', 'ipo', 'investment', 'investors']):
            return 'industry_news'
        
        if any(word in text for word in ['launch', 'announced', 'released', 'introducing', 'new product']):
            if any(word in text for word in ['paper', 'research', 'study', 'arxiv']):
                return 'research'
            return 'product_launch'
        
        if any(word in text for word in ['research', 'paper', 'study', 'arxiv', 'university', 
                                         'researchers', 'published', 'findings']):
            return 'research'
        
        if any(word in text for word in ['tool', 'library', 'sdk', 'api', 'framework', 
                                         'open source', 'github', 'plugin', 'extension']):
            return 'tool'
        
        if any(word in text for word in ['opinion', 'think', 'perspective', 'analysis', 
                                         'predict', 'future', 'why', 'how to']):
            return 'opinion'
        
        # Default to industry_news
        return 'industry_news'
    
    def detect_action_items(self, content: str, headline: str = "") -> bool:
        """
        Detect if story contains actionable items for the user.
        
        Args:
            content: Story content
            headline: Story headline
            
        Returns:
            True if actionable, False otherwise
        """
        text = (headline + " " + content).lower()
        
        # Check for action keywords
        for keyword in self.ACTION_KEYWORDS:
            if keyword.lower() in text:
                return True
        
        # Check for immediate availability language
        if any(phrase in text for phrase in ['available now', 'live today', 'just launched']):
            return True
        
        # Check for cost/free indicators
        if any(phrase in text for phrase in ['free tier', 'free access', 'pricing', 'cost']):
            return True
        
        return False
    
    def save_parsed_stories(self, stories: List[Story], email_id: str = "") -> int:
        """
        Save parsed stories to database with full metadata.
        
        Args:
            stories: List of Story objects
            email_id: Original email ID
            
        Returns:
            Number of stories saved
        """
        if not stories:
            return 0
        
        saved = 0
        
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            for story in stories:
                # Calculate relevance score
                relevance = self._calculate_relevance(story)
                
                # Save to main findings table
                cursor.execute('''
                    INSERT INTO ai_intel_findings 
                    (source, category, title, content, url, relevance_score, is_featured, collected_at, metadata)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    f"newsletter_{story.source_newsletter}",
                    story.category,
                    story.headline,
                    story.content,
                    story.source_url,
                    relevance,
                    1 if story.is_actionable else 0,
                    story.collected_at,
                    json.dumps({
                        **story.metadata,
                        'is_actionable': story.is_actionable,
                        'is_sponsored': story.is_sponsored,
                        'source_newsletter': story.source_newsletter,
                        'email_id': email_id
                    })
                ))
                
                # Save to detailed newsletter_stories table
                cursor.execute('''
                    INSERT INTO newsletter_stories 
                    (email_id, headline, content, category, source_url, source_newsletter, 
                     is_actionable, is_sponsored, collected_at, metadata)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    email_id,
                    story.headline,
                    story.content,
                    story.category,
                    story.source_url,
                    story.source_newsletter,
                    1 if story.is_actionable else 0,
                    1 if story.is_sponsored else 0,
                    story.collected_at,
                    json.dumps(story.metadata)
                ))
                
                saved += 1
            
            conn.commit()
            conn.close()
            
            print(f"Saved {saved} stories to database")
            return saved
            
        except Exception as e:
            print(f"Error saving stories: {e}")
            return 0
    
    def _calculate_relevance(self, story: Story) -> float:
        """Calculate relevance score for a story."""
        score = 0.5  # Base score
        
        # Boost for actionable items
        if story.is_actionable:
            score += 0.2
        
        # Boost for certain categories
        if story.category in ['product_launch', 'tool']:
            score += 0.1
        
        # Reduce for sponsored content
        if story.is_sponsored:
            score -= 0.1
        
        # Boost for length (more substantive content)
        word_count = len(story.content.split())
        if word_count > 100:
            score += 0.05
        
        return min(max(score, 0.0), 1.0)
    
    def _identify_newsletter_type(self, email_from: str, subject: str = "") -> Optional[str]:
        """Identify newsletter type from sender email."""
        email_from_lower = email_from.lower()
        subject_lower = subject.lower()
        
        for nl_type, config in self.NEWSLETTER_CONFIGS.items():
            # Check email
            for from_email in config['from_emails']:
                if from_email.lower() in email_from_lower:
                    return nl_type
            
            # Check subject for backup identification
            if nl_type == 'the_neuron' and 'neuron' in subject_lower:
                return nl_type
            if nl_type == 'lennys' and 'lenny' in subject_lower:
                return nl_type
        
        return None
    
    def mark_email_read(self, email_id: str) -> bool:
        """
        Mark email as read in Gmail.
        
        Args:
            email_id: Gmail message ID
            
        Returns:
            True if successful
        """
        try:
            cmd = f'gmi mark-read {email_id} 2>/dev/null'
            result = subprocess.run(cmd, shell=True, capture_output=True, timeout=15)
            return result.returncode == 0
        except Exception as e:
            print(f"Error marking email read: {e}")
            return False
    
    def process_newsletters(self, mark_read: bool = True) -> Dict[str, Any]:
        """
        Main entry point: Process all unread newsletters.
        
        Args:
            mark_read: Whether to mark processed emails as read
            
        Returns:
            Dict with processing results
        """
        print("=" * 60)
        print("Advanced Newsletter Parser - Starting")
        print("=" * 60)
        
        results = {
            'processed': 0,
            'total_stories': 0,
            'by_newsletter': {},
            'actionable_stories': 0,
            'errors': []
        }
        
        # Get unread newsletters
        emails = self.get_unread_newsletters()
        
        if not emails:
            print("No unread newsletters found")
            return results
        
        for email_data in emails:
            email_id = email_data['id']
            email_from = email_data['from']
            subject = email_data['subject']
            
            print(f"\nProcessing: {subject[:60]}...")
            print(f"  From: {email_from}")
            
            # Identify newsletter type
            nl_type = self._identify_newsletter_type(email_from, subject)
            
            if not nl_type:
                print(f"  Skipping: Unknown newsletter type")
                continue
            
            print(f"  Type: {nl_type}")
            
            # Fetch full content
            full_content = self.fetch_full_content(email_id)
            
            if not full_content:
                # Try using snippet as fallback
                snippet = email_data.get('snippet', '')
                full_content = {
                    'subject': subject,
                    'text_body': snippet,
                    'html_body': '',
                    'email_id': email_id
                }
            
            # Extract stories based on type
            try:
                body = full_content.get('html_body', '') or full_content.get('text_body', '')
                
                if nl_type == 'the_neuron':
                    stories = self.extract_stories_with_html(body, 'the_neuron')
                else:
                    stories = self.extract_stories_with_html(body, 'lennys')
                
                print(f"  Extracted {len(stories)} stories")
                
                # Save stories
                saved = self.save_parsed_stories(stories, email_id)
                
                # Mark as processed
                self._mark_email_processed(email_id, nl_type)
                
                # Mark as read if requested
                if mark_read:
                    self.mark_email_read(email_id)
                
                # Update results
                results['processed'] += 1
                results['total_stories'] += saved
                
                if nl_type not in results['by_newsletter']:
                    results['by_newsletter'][nl_type] = {'emails': 0, 'stories': 0}
                results['by_newsletter'][nl_type]['emails'] += 1
                results['by_newsletter'][nl_type]['stories'] += saved
                
                results['actionable_stories'] += sum(1 for s in stories if s.is_actionable)
                
            except Exception as e:
                error_msg = f"Error processing {email_id}: {str(e)}"
                print(f"  ERROR: {error_msg}")
                results['errors'].append(error_msg)
        
        print("\n" + "=" * 60)
        print("Processing Complete")
        print(f"  Emails processed: {results['processed']}")
        print(f"  Total stories extracted: {results['total_stories']}")
        print(f"  Actionable stories: {results['actionable_stories']}")
        if results['errors']:
            print(f"  Errors: {len(results['errors'])}")
        print("=" * 60)
        
        return results
    
    def get_stories_by_category(self, category: str, limit: int = 20) -> List[Dict]:
        """
        Retrieve stories by category from database.
        
        Args:
            category: Category to filter by
            limit: Maximum results
            
        Returns:
            List of story dicts
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT title, content, url, source_newsletter, is_actionable, 
                       is_sponsored, collected_at, metadata
                FROM newsletter_stories
                WHERE category = ?
                ORDER BY collected_at DESC
                LIMIT ?
            ''', (category, limit))
            
            rows = cursor.fetchall()
            conn.close()
            
            stories = []
            for row in rows:
                try:
                    metadata = json.loads(row[7]) if row[7] else {}
                except:
                    metadata = {}
                
                stories.append({
                    'headline': row[0],
                    'content': row[1][:500] + '...' if len(row[1]) > 500 else row[1],
                    'url': row[2],
                    'source': row[3],
                    'actionable': bool(row[4]),
                    'sponsored': bool(row[5]),
                    'collected_at': row[6],
                    'metadata': metadata
                })
            
            return stories
            
        except Exception as e:
            print(f"Error retrieving stories: {e}")
            return []
    
    def get_actionable_items(self) -> List[Dict]:
        """
        Get all actionable items from newsletters.
        
        Returns:
            List of actionable story dicts
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT title, content, url, source_newsletter, category, collected_at
                FROM newsletter_stories
                WHERE is_actionable = 1
                ORDER BY collected_at DESC
                LIMIT 50
            ''')
            
            rows = cursor.fetchall()
            conn.close()
            
            return [
                {
                    'headline': row[0],
                    'content': row[1][:500] + '...' if len(row[1]) > 500 else row[1],
                    'url': row[2],
                    'source': row[3],
                    'category': row[4],
                    'collected_at': row[5]
                }
                for row in rows
            ]
            
        except Exception as e:
            print(f"Error retrieving actionable items: {e}")
            return []


# Convenience functions for standalone usage
def process_newsletters(mark_read: bool = True) -> Dict[str, Any]:
    """
    Process all unread newsletters - convenience function.
    
    Args:
        mark_read: Whether to mark emails as read after processing
        
    Returns:
        Processing results dict
    """
    parser = AdvancedNewsletterParser()
    return parser.process_newsletters(mark_read=mark_read)


def get_recent_actionable_items() -> List[Dict]:
    """Get recent actionable items from newsletters."""
    parser = AdvancedNewsletterParser()
    return parser.get_actionable_items()


def main():
    """Main entry point for command-line usage."""
    import sys
    
    parser = AdvancedNewsletterParser()
    
    if len(sys.argv) > 1:
        command = sys.argv[1]
        
        if command == 'process':
            mark_read = '--no-mark-read' not in sys.argv
            results = parser.process_newsletters(mark_read=mark_read)
            print(json.dumps(results, indent=2))
        
        elif command == 'actionable':
            items = parser.get_actionable_items()
            print(f"Found {len(items)} actionable items:")
            for item in items[:10]:
                print(f"\n- {item['headline'][:80]}")
                print(f"  Source: {item['source']}")
                print(f"  URL: {item['url']}")
        
        elif command == 'category':
            if len(sys.argv) < 3:
                print("Usage: python advanced_newsletter_parser.py category <category>")
                print("Categories: product_launch, research, tool, industry_news, opinion")
            else:
                cat = sys.argv[2]
                stories = parser.get_stories_by_category(cat)
                print(f"Found {len(stories)} stories in category '{cat}':")
                for story in stories:
                    action = "[ACTION]" if story['actionable'] else ""
                    print(f"\n- {story['headline'][:80]} {action}")
        
        elif command == 'test-parse':
            # Test parsing with sample content
            sample = """
            📰 OpenAI launches GPT-5 with revolutionary features
            
            TL;DR: OpenAI announced GPT-5 today with massive improvements in reasoning.
            
            The new model features improved context window and multimodal capabilities.
            Try it today at https://openai.com/gpt-5
            
            📰 New AI coding tool raises $50M
            
            A new startup just launched their AI coding assistant with impressive benchmarks.
            Sign up for the beta at https://example.com/beta
            """
            stories = parser.parse_neuron_content(sample)
            print(f"Parsed {len(stories)} stories from sample:")
            for s in stories:
                print(f"\n- {s.headline}")
                print(f"  Category: {s.category}")
                print(f"  Actionable: {s.is_actionable}")
                print(f"  URL: {s.source_url}")
        
        else:
            print(f"Unknown command: {command}")
            print("Available: process, actionable, category, test-parse")
    else:
        # Run full processing
        results = parser.process_newsletters()
        print(f"\nSummary: Processed {results['processed']} emails, extracted {results['total_stories']} stories")


if __name__ == '__main__':
    main()
