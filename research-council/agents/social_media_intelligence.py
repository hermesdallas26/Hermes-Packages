"""
Social Media Intelligence Module

Tracks AI thought leaders across Twitter/X and other platforms via web search.
Collects, ranks, categorizes and stores social media findings.
"""

import re
import json
import asyncio
from datetime import datetime
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, asdict


@dataclass
class SocialMediaFinding:
    """Represents a single social media finding from an AI thought leader."""
    account: str
    platform: str
    content: str
    url: str
    timestamp: Optional[str] = None
    relevance_score: float = 0.0
    category: str = "uncategorized"
    topics: List[str] = None
    
    def __post_init__(self):
        if self.topics is None:
            self.topics = []


class SocialMediaIntelligence:
    """
    Tracks AI thought leaders and their social media content.
    Searches for recent posts, ranks by relevance, categorizes, and saves findings.
    """
    
    # 15 AI-focused accounts to track
    TRACKED_ACCOUNTS = {
        # Founders and Executives
        "@karpathy": {
            "handle": "karpathy",
            "name": "Andrej Karpathy",
            "platform": "x.com",
            "description": "Former Tesla Autopilot, OpenAI founder - AI education",
            "keywords": ["AI", "neural networks", "Tesla", "OpenAI", "education", "LLM"]
        },
        "@ylecun": {
            "handle": "ylecun",
            "platform": "x.com",
            "name": "Yann LeCun",
            "description": "Meta AI Chief Scientist - Deep learning pioneer",
            "keywords": ["deep learning", "Meta AI", "LLaMA", "open source", "AI safety"]
        },
        "@sama": {
            "handle": "sama",
            "platform": "x.com",
            "name": "Sam Altman",
            "description": "OpenAI CEO",
            "keywords": ["OpenAI", "GPT", "AGI", "ChatGPT", "AI policy"]
        },
        "@DarioAmodei": {
            "handle": "DarioAmodei",
            "platform": "x.com",
            "name": "Dario Amodei",
            "description": "Anthropic CEO - AI safety research",
            "keywords": ["Claude", "Anthropic", "AI safety", "constitutional AI", "alignment"]
        },
        
        # Research Leaders
        "@goodside": {
            "handle": "goodside",
            "platform": "x.com",
            "name": "Riley Goodside",
            "description": "Prompt engineering pioneer",
            "keywords": ["prompt engineering", "LLM", "GPT", "jailbreak", "AI tips"]
        },
        "@jeremyphoward": {
            "handle": "jeremyphoward",
            "platform": "x.com",
            "name": "Jeremy Howard",
            "description": "fast.ai co-founder - Democratizing AI",
            "keywords": ["fast.ai", "deep learning", "education", "ML", "practical AI"]
        },
        "@DrJimFan": {
            "handle": "DrJimFan",
            "platform": "x.com",
            "name": "Jim Fan",
            "description": "NVIDIA - Agent research and embodied AI",
            "keywords": ["NVIDIA", "AI agents", "embodied AI", "robotics", "Voyager"]
        },
        "@PPathole": {
            "handle": "PPathole",
            "platform": "x.com",
            "name": "Prafulla Dhariwal",
            "description": "OpenAI researcher - DALL-E, GPT, Jukebox",
            "keywords": ["DALL-E", "generative AI", "OpenAI", "multimodal", "GPT"]
        },
        
        # Technical Experts
        "@hardmaru": {
            "handle": "hardmaru",
            "platform": "x.com",
            "name": "David Ha",
            "description": "Stability AI, formerly Google Brain - Generative ML",
            "keywords": ["generative models", "Stability AI", "world models", "reinforcement learning"]
        },
        "@Simonw": {
            "handle": "Simonw",
            "platform": "x.com",
            "name": "Simon Willison",
            "description": "Data journalist, creator of Datasette - AI tools",
            "keywords": ["Datasette", "LLM tools", "SQLite", "AI utilities", "open source"]
        },
        "@swyx": {
            "handle": "swyx",
            "platform": "x.com",
            "name": "swyx",
            "description": "Latent Space podcast - AI engineering",
            "keywords": ["AI engineering", "Latent Space", "podcast", "AI trends", "tooling"]
        },
        
        # Ethics and Policy
        "@Emily_Bender": {
            "handle": "Emily_Bender",
            "platform": "x.com",
            "name": "Emily M. Bender",
            "description": "Linguist, AI ethics - Stochastic parrots paper",
            "keywords": ["AI ethics", "linguistics", "LLM critique", "responsible AI", "bias"]
        },
        
        # AI Researchers (using alternative handles)
        "@ian goodfellow": {
            "handle": "goodfellow_ian",
            "platform": "x.com",
            "name": "Ian Goodfellow",
            "description": "Deep learning researcher - GAN inventor",
            "keywords": ["GAN", "deep learning", "adversarial", "Apple AI", "security"]
        },
        
        # News and Aggregators
        "@feedly": {
            "handle": "feedly",
            "platform": "x.com",
            "name": "Feedly",
            "description": "AI-powered news aggregator",
            "keywords": ["AI news", "machine learning", "RSS", "AI industry", "trends"]
        },
        
        # Bonus expert
        "@rustybrick": {
            "handle": "rustybrick",
            "platform": "x.com",
            "name": "Barry Schwartz",
            "description": "AI news coverage - Search Engine Land",
            "keywords": ["Google AI", "Bard", "Gemini", "search AI", "industry news"]
        }
    }
    
    # Content category patterns
    CATEGORY_PATTERNS = {
        "research": [
            r"paper\s+(?:on|about)",
            r"new\s+research",
            r"arxiv",
            r"results\s+show",
            r"benchmark",
            r"we\s+(?:propose|introduce|present)",
            r"neural",
            r"training",
            r"model\s+architecture",
            r"SOTA",
            r"state.?of.?the.?art"
        ],
        "product": [
            r"launch",
            r"announc(?:e|ing)",
            r"new\s+(?:feature|product|release)",
            r"available\s+now",
            r"beta",
            r"API",
            r"pricing",
            r"waitlist",
            r"rolling\s+out",
            r"live\s+now",
            r"try\s+it"
        ],
        "opinion": [
            r"i\s+(?:think|believe)",
            r"in\s+my\s+opinion",
            r"imo",
            r"honestly",
            r"feels\s+like",
            r"hot\s+take",
            r"thread\s+on",
            r"thread:\s*",
            r"thoughts\s+on",
            r"my\s+take",
            r"contrarian",
            r"unpopular\s+opinion"
        ],
        "news": [
            r"breaking",
            r"just\s+(?:announced|released|happened)",
            r"according\s+to",
            r"reports",
            r"sources\s+say",
            r"exclusive",
            r"confirmed",
            r"development",
            r"update",
            r"latest"
        ]
    }
    
    # AI relevance keywords for scoring
    RELEVANCE_KEYWORDS = {
        "high": [
            "artificial intelligence", "AI", "machine learning", "deep learning",
            "neural network", "LLM", "GPT", "transformer", "AGI",
            "generative AI", "GenAI", "prompt engineering", "fine-tuning",
            "training", "inference", "model weights", "open source AI"
        ],
        "medium": [
            "automation", "robotics", "NLP", "computer vision", "data science",
            "algorithm", "reinforcement learning", "supervised learning",
            "unsupervised learning", "embeddings", "vector", "RAG",
            "ChatGPT", "Claude", "Gemini", "Llama", "GPT-4", "GPT-5"
        ],
        "low": [
            "tech", "technology", "software", "startup", "coding",
            "python", "API", "cloud", "scaling", "optimization"
        ]
    }
    
    def __init__(self, search_provider: Optional[Any] = None, storage_provider: Optional[Any] = None):
        """
        Initialize the Social Media Intelligence module.
        
        Args:
            search_provider: Optional search client (e.g., web search API)
            storage_provider: Optional database/storage client for saving findings
        """
        self.search_provider = search_provider
        self.storage_provider = storage_provider
        self.findings: List[SocialMediaFinding] = []
        
    def get_search_queries(self, account_handle: str, account_info: Dict[str, Any]) -> List[str]:
        """
        Generate search queries for a tracked account.
        
        Args:
            account_handle: The social media handle
            account_info: Dictionary with account metadata
            
        Returns:
            List of search query strings
        """
        handle = account_info["handle"]
        platform = account_info.get("platform", "x.com")
        keywords = account_info.get("keywords", [])
        
        queries = []
        
        # Primary query: direct site search
        queries.append(f"site:{platform}/{handle} artificial intelligence generative AI")
        queries.append(f"site:{platform}/{handle} machine learning")
        
        # Add keyword-specific queries
        for keyword in keywords[:2]:  # Use top 2 keywords
            queries.append(f"site:{platform}/{handle} {keyword}")
        
        return queries
    
    async def collect_account_updates(self, accounts: Optional[List[str]] = None) -> List[SocialMediaFinding]:
        """
        Search for recent posts from tracked accounts.
        
        Args:
            accounts: Optional list of account handles to search. If None, searches all tracked.
            
        Returns:
            List of SocialMediaFinding objects
        """
        findings = []
        target_accounts = accounts if accounts else list(self.TRACKED_ACCOUNTS.keys())
        
        for account_key in target_accounts:
            if account_key not in self.TRACKED_ACCOUNTS:
                continue
                
            account_info = self.TRACKED_ACCOUNTS[account_key]
            handle = account_info["handle"]
            platform = account_info.get("platform", "x.com")
            
            queries = self.get_search_queries(handle, account_info)
            
            # Simulate or perform search
            if self.search_provider:
                # Real search implementation would go here
                search_results = await self._perform_search(queries)
            else:
                # Placeholder for demonstration
                search_results = self._simulate_search_results(account_key, account_info, queries)
            
            # Process results into findings
            for result in search_results:
                finding = SocialMediaFinding(
                    account=account_key,
                    platform=platform,
                    content=result.get("content", ""),
                    url=result.get("url", ""),
                    timestamp=result.get("timestamp", datetime.now().isoformat())
                )
                finding.relevance_score = self._calculate_relevance(finding)
                finding.category = self._detect_category(finding)
                finding.topics = self._extract_topics(finding)
                findings.append(finding)
        
        self.findings.extend(findings)
        return findings
    
    async def _perform_search(self, queries: List[str]) -> List[Dict[str, Any]]:
        """Perform actual web search using search provider."""
        results = []
        if self.search_provider and hasattr(self.search_provider, 'search'):
            for query in queries:
                try:
                    search_result = await self.search_provider.search(query, num_results=5)
                    results.extend(search_result)
                except Exception as e:
                    print(f"Search error for query '{query}': {e}")
        return results
    
    def _simulate_search_results(self, account_key: str, account_info: Dict[str, Any], 
                                  queries: List[str]) -> List[Dict[str, Any]]:
        """Simulate search results for testing/demo purposes."""
        # In production, this would call actual search APIs
        # Returns empty list as placeholder - replace with real search implementation
        return []
    
    def _calculate_relevance(self, finding: SocialMediaFinding) -> float:
        """
        Score a post by AI industry relevance (0.0 to 1.0).
        
        Args:
            finding: SocialMediaFinding to score
            
        Returns:
            Relevance score between 0.0 and 1.0
        """
        content_lower = finding.content.lower()
        score = 0.0
        
        # High value keywords
        for keyword in self.RELEVANCE_KEYWORDS["high"]:
            if keyword.lower() in content_lower:
                score += 0.25
        
        # Medium value keywords
        for keyword in self.RELEVANCE_KEYWORDS["medium"]:
            if keyword.lower() in content_lower:
                score += 0.15
        
        # Low value keywords
        for keyword in self.RELEVANCE_KEYWORDS["low"]:
            if keyword.lower() in content_lower:
                score += 0.05
        
        # Account expertise multiplier
        account_info = self.TRACKED_ACCOUNTS.get(finding.account, {})
        if "keywords" in account_info:
            for keyword in account_info["keywords"]:
                if keyword.lower() in content_lower:
                    score += 0.1
        
        # Boost for technical content indicators
        technical_indicators = ["paper", "arxiv", "github", "model", "training", "architecture"]
        for indicator in technical_indicators:
            if indicator in content_lower:
                score += 0.05
        
        return min(score, 1.0)  # Cap at 1.0
    
    def _detect_category(self, finding: SocialMediaFinding) -> str:
        """
        Detect content category based on patterns.
        
        Args:
            finding: SocialMediaFinding to categorize
            
        Returns:
            Category string
        """
        content_lower = finding.content.lower()
        scores = {category: 0 for category in self.CATEGORY_PATTERNS}
        
        for category, patterns in self.CATEGORY_PATTERNS.items():
            for pattern in patterns:
                if re.search(pattern, content_lower, re.IGNORECASE):
                    scores[category] += 1
        
        if max(scores.values()) > 0:
            return max(scores, key=scores.get)
        return "general"
    
    def _extract_topics(self, finding: SocialMediaFinding) -> List[str]:
        """Extract AI topics mentioned in the content."""
        content_lower = finding.content.lower()
        topics = []
        
        topic_keywords = {
            "LLMs": ["llm", "large language model", "gpt", "claude", "llama"],
            "Computer Vision": ["vision", "image", "diffusion", "dall-e", "stable diffusion"],
            "Robotics": ["robot", "embodied", "manipulation", "navigation"],
            "AI Safety": ["safety", "alignment", "constitutional", "rlhf", "red team"],
            "Training": ["training", "fine-tuning", "pre-training", "weights"],
            "Research": ["paper", "arxiv", "research", "sota", "benchmark"],
            "Product": ["launch", "release", "feature", "api", "beta"]
        }
        
        for topic, keywords in topic_keywords.items():
            for keyword in keywords:
                if keyword in content_lower:
                    topics.append(topic)
                    break
        
        return topics
    
    def rank_by_relevance(self, findings: Optional[List[SocialMediaFinding]] = None, 
                          threshold: float = 0.3) -> List[SocialMediaFinding]:
        """
        Score and rank posts by AI industry relevance.
        
        Args:
            findings: List of findings to rank. Uses self.findings if None.
            threshold: Minimum relevance score to include
            
        Returns:
            List of findings sorted by relevance (highest first)
        """
        target_findings = findings if findings else self.findings
        
        # Filter by threshold and sort
        ranked = [f for f in target_findings if f.relevance_score >= threshold]
        ranked.sort(key=lambda x: x.relevance_score, reverse=True)
        
        return ranked
    
    def categorize_content(self, findings: Optional[List[SocialMediaFinding]] = None) -> Dict[str, List[SocialMediaFinding]]:
        """
        Tag findings as research, product, opinion, or news.
        
        Args:
            findings: List of findings to categorize. Uses self.findings if None.
            
        Returns:
            Dictionary with category keys and lists of findings
        """
        target_findings = findings if findings else self.findings
        
        categorized = {
            "research": [],
            "product": [],
            "opinion": [],
            "news": [],
            "general": []
        }
        
        for finding in target_findings:
            category = finding.category
            if category in categorized:
                categorized[category].append(finding)
            else:
                categorized["general"].append(finding)
        
        return categorized
    
    async def save_social_findings(self, findings: Optional[List[SocialMediaFinding]] = None) -> Dict[str, Any]:
        """
        Store findings in ai_intel_findings table.
        
        Args:
            findings: List of findings to save. Uses self.findings if None.
            
        Returns:
            Dictionary with save results (count, any errors)
        """
        target_findings = findings if findings else self.findings
        saved_count = 0
        errors = []
        
        for finding in target_findings:
            try:
                record = {
                    "category": "social_media",
                    "source": "Twitter/X",
                    "account": finding.account,
                    "platform": finding.platform,
                    "title": f"Post by {finding.account}",
                    "content": finding.content[:1000] if len(finding.content) > 1000 else finding.content,
                    "url": finding.url,
                    "relevance_score": finding.relevance_score,
                    "content_category": finding.category,
                    "topics": json.dumps(finding.topics),
                    "timestamp": finding.timestamp,
                    "collected_at": datetime.now().isoformat()
                }
                
                if self.storage_provider and hasattr(self.storage_provider, 'insert'):
                    await self.storage_provider.insert("ai_intel_findings", record)
                elif self.storage_provider and hasattr(self.storage_provider, 'execute'):
                    # SQL insert path
                    await self._execute_sql_insert(record)
                else:
                    # Log/print if no storage provider
                    print(f"[SAVE] {record['account']}: {record['content'][:100]}...")
                
                saved_count += 1
                
            except Exception as e:
                errors.append({"finding": finding.account, "error": str(e)})
        
        return {
            "saved_count": saved_count,
            "total": len(target_findings),
            "errors": errors
        }
    
    async def _execute_sql_insert(self, record: Dict[str, Any]):
        """Execute SQL insert for database storage."""
        # This would contain actual SQL insert logic based on schema
        # Placeholder implementation
        pass
    
    def get_tracked_accounts(self) -> Dict[str, Dict[str, Any]]:
        """Return all tracked accounts with metadata."""
        return self.TRACKED_ACCOUNTS.copy()
    
    def add_account(self, handle: str, name: str, platform: str, 
                    description: str, keywords: List[str]) -> bool:
        """
        Add a new account to track.
        
        Args:
            handle: Social media handle (without @)
            name: Full name of the person/organization
            platform: Platform domain (e.g., 'x.com', 'twitter.com')
            description: Brief description
            keywords: List of AI-related keywords for relevance
            
        Returns:
            True if added successfully
        """
        account_key = f"@{handle}"
        self.TRACKED_ACCOUNTS[account_key] = {
            "handle": handle,
            "platform": platform,
            "name": name,
            "description": description,
            "keywords": keywords
        }
        return True
    
    def remove_account(self, account_key: str) -> bool:
        """Remove an account from tracking."""
        if account_key in self.TRACKED_ACCOUNTS:
            del self.TRACKED_ACCOUNTS[account_key]
            return True
        return False
    
    def filter_findings(self, min_relevance: float = 0.5,
                       categories: Optional[List[str]] = None,
                       accounts: Optional[List[str]] = None,
                       topics: Optional[List[str]] = None) -> List[SocialMediaFinding]:
        """
        Filter findings by multiple criteria.
        
        Args:
            min_relevance: Minimum relevance score
            categories: Optional list of content categories to include
            accounts: Optional list of accounts to filter by
            topics: Optional list of topics to require
            
        Returns:
            Filtered list of findings
        """
        filtered = self.findings
        
        if min_relevance > 0:
            filtered = [f for f in filtered if f.relevance_score >= min_relevance]
        
        if categories:
            filtered = [f for f in filtered if f.category in categories]
        
        if accounts:
            filtered = [f for f in filtered if f.account in accounts]
        
        if topics:
            filtered = [
                f for f in filtered 
                if any(topic in f.topics for topic in topics)
            ]
        
        return filtered
    
    def export_findings(self, format: str = "json") -> str:
        """
        Export findings to JSON or other format.
        
        Args:
            format: Export format ('json' or 'csv')
            
        Returns:
            Exported data as string
        """
        if format == "json":
            data = [asdict(f) for f in self.findings]
            return json.dumps(data, indent=2, default=str)
        elif format == "csv":
            import csv
            import io
            output = io.StringIO()
            if self.findings:
                writer = csv.writer(output)
                writer.writerow(["account", "platform", "category", "relevance_score", 
                               "topics", "timestamp", "url", "content"])
                for f in self.findings:
                    writer.writerow([
                        f.account, f.platform, f.category, f.relevance_score,
                        "|".join(f.topics), f.timestamp, f.url, f.content[:500]
                    ])
            return output.getvalue()
        else:
            raise ValueError(f"Unsupported format: {format}")
    
    def generate_summary_report(self) -> Dict[str, Any]:
        """Generate a summary report of collected findings."""
        if not self.findings:
            return {"message": "No findings collected yet"}
        
        categorized = self.categorize_content()
        top_findings = self.rank_by_relevance(threshold=0.6)[:10]
        
        return {
            "total_findings": len(self.findings),
            "by_category": {cat: len(items) for cat, items in categorized.items()},
            "by_account": {},
            "avg_relevance": sum(f.relevance_score for f in self.findings) / len(self.findings),
            "top_findings": [
                {
                    "account": f.account,
                    "score": f.relevance_score,
                    "category": f.category,
                    "preview": f.content[:200] + "..." if len(f.content) > 200 else f.content
                }
                for f in top_findings
            ],
            "tracked_accounts": list(self.TRACKED_ACCOUNTS.keys())
        }


# Convenience functions for direct usage
def create_intelligence(search_provider=None, storage_provider=None):
    """Factory function to create SocialMediaIntelligence instance."""
    return SocialMediaIntelligence(search_provider, storage_provider)


async def collect_and_save(search_provider=None, storage_provider=None):
    """
    Convenience function to collect, rank, categorize and save in one call.
    
    Returns:
        Summary of operations performed
    """
    intel = SocialMediaIntelligence(search_provider, storage_provider)
    
    # Collect updates
    findings = await intel.collect_account_updates()
    
    # Rank by relevance
    ranked = intel.rank_by_relevance(findings)
    
    # Categorize
    categorized = intel.categorize_content(ranked)
    
    # Save
    result = await intel.save_social_findings(ranked)
    
    return {
        "findings_collected": len(findings),
        "high_relevance_count": len(ranked),
        "categorized": {cat: len(items) for cat, items in categorized.items()},
        "save_result": result
    }


# Module metadata
__version__ = "1.0.0"
__author__ = "Research Council AI Agent"
__all__ = [
    "SocialMediaIntelligence",
    "SocialMediaFinding",
    "create_intelligence",
    "collect_and_save"
]


if __name__ == "__main__":
    # Demo/Test usage
    print("Social Media Intelligence Module")
    print("================================")
    print(f"Version: {__version__}")
    print(f"\nTracking {len(SocialMediaIntelligence.TRACKED_ACCOUNTS)} AI thought leaders:\n")
    
    for handle, info in SocialMediaIntelligence.TRACKED_ACCOUNTS.items():
        print(f"  {handle}")
        print(f"    Name: {info['name']}")
        print(f"    Platform: {info['platform']}")
        print(f"    Description: {info['description']}")
        print()
