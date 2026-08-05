---
type: Reference
title: Research Research Council Ai Agent Builder
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

<!-- Merged from research/research-council-ai-agent-builder during curator consolidation pass -->

---
name: research-council-ai-agent-builder
description: Build specialized AI research agents for the Research Council using parallel wave deployment, database extensions, and Google Drive integration
triggers:
  - "build research agent"
  - "research council agent"
  - "ai intelligence agent"
  - "automated research reports"
  - "daily research briefing"
depends_on:
  - "research-council-architecture"
  - "google-workspace"
  - "cron-automation"
---

# Research Council AI Agent Builder

Build specialized research agents within the Research Council framework. This pattern was battle-tested building the AI Research Specialist Agent (daily/weekly AI intelligence reports).

## When to Use

- Creating research agents that run on schedules (daily, weekly)
- Agents requiring multiple data sources (web, email, academic, social)
- Reports delivered via Google Drive + notifications
- Multi-module architecture with specific responsibilities

## Architecture Pattern

```
research_council/
├── agents/
│   ├── __init__.py              # Package exports
│   ├── {agent_name}.py         # Main orchestrator
│   ├── {task}_collector.py     # Data collection module
│   └── {task}_analyzer.py      # Analysis module (optional)
├── {agent_name}_schema.sql     # Database extensions
└── reports/                     # Generated outputs
```

## The Build Process (Parallel Wave Deployment)

### Wave 1: Foundation (Parallel)
All independent components built simultaneously:

```
Wave 1 Tasks (Parallel):
├── Task 1: Create Google Drive folder
│   └── Use: google_api.py drive mkdir --parent {parent_id} "Folder Name"
├── Task 2: Database schema extensions
│   └── Create {agent}_schema.sql with new tables
│   └── Apply: sqlite3 research.db < {agent}_schema.sql
├── Task 3: Data collection module
│   └── {task}_collector.py with IntelFinding dataclass
└── Task 4: Analysis/report module (if needed)
    └── {task}_analyzer.py or weekly_deep_dive.py
```

### Wave 2: Integration (Sequential)
After Wave 1 completes:

```
Wave 2 Tasks:
├── Task 5: Create main orchestrator
│   └── Import modules from Wave 1
│   └── Implement generate_report() methods
│   └── Add _upload_to_drive() helper
└── Task 6: Configure automation
    └── Cron jobs for scheduling
    └── Log file configuration
```

### Wave 3: Validation
Final integration testing:

```
Wave 3 Tasks:
└── Task 7: End-to-end test
    ├── Database connectivity
    ├── Module imports
    ├── Drive configuration
    └── Manual report generation test
```

## Implementation Guide

### Step 1: Database Schema Design

Create `{agent_name}_schema.sql`:

```sql
-- Agent-specific findings table
CREATE TABLE IF NOT EXISTS {agent}_findings (
    finding_id INTEGER PRIMARY KEY AUTOINCREMENT,
    collection_date DATE NOT NULL,
    category TEXT NOT NULL,
    source TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT,
    url TEXT,
    relevance_score REAL,
    is_featured BOOLEAN DEFAULT 0,
    metadata TEXT, -- JSON for extensibility
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Reports tracking
CREATE TABLE IF NOT EXISTS {agent}_reports (
    report_id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_type TEXT NOT NULL, -- daily, weekly
    report_date DATE NOT NULL,
    drive_file_id TEXT,
    drive_file_url TEXT,
    local_path TEXT,
    telegram_sent BOOLEAN DEFAULT 0,
    email_sent BOOLEAN DEFAULT 0,
    generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_findings_date ON {agent}_findings(collection_date);
CREATE INDEX IF NOT EXISTS idx_findings_featured ON {agent}_findings(collection_date, is_featured);
```

**Apply schema:**
```bash
cd ~/.hermes/research_council
sqlite3 research.db < {agent_name}_schema.sql
```

### Step 2: Google Drive Integration

**Critical syntax discovery:**

```bash
# CORRECT syntax:
python google_api.py drive mkdir --parent {PARENT_ID} "Folder Name"

# INCORRECT (will fail):
# python google_api.py drive create-folder  # ❌ Doesn't exist
# python google_api.py drive mkdir --name "Folder"  # ❌ Wrong flag
```

**Save to config:**
```python
config_path = HERMES_HOME / "config" / "drive_folders.json"
config = json.loads(config_path.read_text())
config["{agent_key}"] = new_folder_id
config_path.write_text(json.dumps(config))
```

### Step 3: Data Collection Module

Structure for `{task}_collector.py`:

```python
from dataclasses import dataclass
from datetime import datetime
from typing import List, Dict, Optional
import json
import sqlite3

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
RESEARCH_DB = HERMES_HOME / "research_council" / "research.db"

@dataclass
class IntelFinding:
    source: str
    category: str  # top_story, research_paper, etc.
    title: str
    summary: str
    url: str
    relevance_score: float  # 0.0 to 1.0
    is_featured: bool
    timestamp: datetime
    metadata: str  # JSON

def run_web_search(query: str, limit: int = 5) -> List[Dict]:
    """Wrapper for web search with fallbacks"""
    try:
        # Try ddgr first (if installed)
        import subprocess
        result = subprocess.run(
            ["ddgr", "--json", "--num", str(limit), query],
            capture_output=True, text=True, timeout=30
        )
        if result.returncode == 0:
            return json.loads(result.stdout)
    except:
        pass
    
    # Fallback: Simulated/empty results for development
    return []

def save_finding(finding: IntelFinding or Dict):
    """Save finding to database"""
    conn = sqlite3.connect(str(RESEARCH_DB))
    conn.execute("""
        INSERT INTO {agent}_findings 
        (collection_date, category, source, title, summary, url, relevance_score, is_featured, metadata)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        datetime.now().date(),
        finding.get("category", "general"),
        finding.get("source", "Unknown"),
        finding.get("title", "")[:150],
        finding.get("summary", "")[:500],
        finding.get("url", ""),
        finding.get("relevance_score", 0.5),
        finding.get("is_featured", False),
        json.dumps(finding.get("metadata", {}))
    ))
    conn.commit()
    conn.close()
```

### Step 4: Main Orchestrator

Key methods for `{agent_name}.py`:

```python
class AIResearchSpecialist:
    def __init__(self):
        self.hermes_home = HERMES_HOME
        self.db_path = RESEARCH_DB
        self.drive_folders = self._load_drive_config()
    
    def generate_daily_report(self) -> Path:
        """Generate and upload report"""
        # 1. Collect data
        findings = self.collect_daily_intel()
        
        # 2. Build markdown
        report_lines = self._build_markdown(findings)
        
        # 3. Save local
        report_path = self._save_report(report_lines)
        
        # 4. Upload to Drive
        self._upload_to_drive(report_path)
        
        # 5. Send notifications
        self.send_notifications(report_path)
        
        return report_path
    
    def _upload_to_drive(self, file_path: Path, folder_id: str):
        """Upload file to Google Drive"""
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
            return response.get("id")
    
    def send_notifications(self, report_path: Path):
        """Send Telegram and email notifications"""
        # Telegram message (saved for gateway to send)
        tg_message = self._build_telegram_summary()
        tg_path = self.reports_dir / f"tg_message_{datetime.now():%Y%m%d}.txt"
        tg_path.write_text(tg_message)
        
        # Email via Gmail API
        self._send_email_with_link(drive_url)
```

### Step 5: Cron Configuration

**Add to crontab:**

```bash
# Daily report - 11:00 AM generation, 12:00 PM delivery
0 11 * * * cd ~/.hermes && python3 research_council/agents/{agent_name}.py daily >> ~/.hermes/logs/{agent}_daily.log 2>&1

# Weekly report - Fridays 3:00 PM generation, 4:00 PM delivery  
0 15 * * 5 cd ~/.hermes && python3 research_council/agents/{agent_name}.py weekly >> ~/.hermes/logs/{agent}_weekly.log 2>&1
```

## Google Drive API Reference

Based on experience building the AI Research Agent:

| Command | Syntax | Example |
|---------|--------|---------|
| Create folder | `drive mkdir --parent {ID} "Name"` | `drive mkdir --parent 1ZPV... "AI Reports"` |
| Upload file | `drive upload {file} --parent {ID}` | `drive upload report.md --parent 1fys...` |
| Search | `drive search "query" --max 10` | `drive search "report" --max 5` |
| Share | `drive share {file_id} --role reader` | `drive share 123... --role reader` |

**Common mistakes to avoid:**
- ❌ `create-folder` → ✅ `mkdir`
- ❌ `--name "Folder"` → ✅ positional argument
- ❌ `--folder {ID}` → ✅ `--parent {ID}`

## Database Integration

**Query patterns:**

```python
# Get recent featured findings
conn.execute("""
    SELECT * FROM {agent}_findings 
    WHERE is_featured = 1 
    ORDER BY created_at DESC 
    LIMIT 5
""")

# Get reports by type
conn.execute("""
    SELECT * FROM {agent}_reports 
    WHERE report_type = ? 
    ORDER BY generated_at DESC
""", ("daily",))

# Check for processed items
conn.execute("""
    SELECT COUNT(*) FROM {agent}_findings 
    WHERE source = ? AND created_at > datetime('now', '-1 day')
""")
```

## Module Import Strategy

**Handle import failures gracefully:**

```python
try:
    from daily_intel_collector import IntelFinding, run_web_search
    from weekly_deep_dive import WeeklyDeepDive
except ImportError as e:
    print(f"Warning: Could not import modules: {e}")
    print("Using stub implementations...")
    # Define stub classes/functions here
```

## Testing Checklist

Before declaring complete:

- [ ] Database schema applied without errors
- [ ] Google Drive folder created and ID saved
- [ ] Module imports work (or stubs in place)
- [ ] Manual test: `python agent.py test`
- [ ] Manual test: `python agent.py collect`
- [ ] Manual test: `python agent.py daily` (generates report)
- [ ] Report appears in Google Drive
- [ ] Cron jobs added and validated (`crontab -l`)
- [ ] Log files created in `~/.hermes/logs/`

## Pitfalls & Lessons Learned

### 1. Google Drive API Syntax
The google_api.py uses specific subcommands. Always verify:
```python
# Run help to see available commands
subprocess.run([python, google_api.py, "drive", "--help"])
```

### 2. Import Paths
When running from cron, use absolute paths:
```python
HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
sys.path.insert(0, str(HERMES_HOME / "research_council" / "agents"))
```

### 3. Database Connections
Always use context managers or explicit close():
```python
conn = sqlite3.connect(str(self.db_path))
try:
    # ... operations
    conn.commit()
finally:
    conn.close()
```

### 4. Web Search Rate Limiting
Add delays between searches to avoid rate limits:
```python
import time
time.sleep(1)  # Between searches
```

### 5. Report Formatting
Use markdown consistently for Drive preview:
```python
report_lines = [
    "# Report Title",
    f"**Date:** {datetime.now()}",
    "",
    "## Section",  # ## for H2 (Google Drive handles well)
]
```

## Extension Ideas

Based on the AI Research Specialist Agent, consider adding:

1. **Sentiment Analysis** - Score news tone over time
2. **Trend Detection** - Compare daily findings for emerging patterns  
3. **Action Items** - Extract TODOs from findings
4. **Skill Recommendations** - Map findings to Hermes capabilities
5. **Multi-format Output** - PDF, HTML in addition to markdown
6. **Archive Management** - Auto-cleanup old reports

## Example: Creating Another Agent

To create a "Security Intelligence Agent":

```bash
# Wave 1 (Parallel)
delegate_task([
    "Create Drive folder 'Security Intel'",
    "Create security_intel_schema.sql with CVE, threat_actor tables",
    "Create threat_collector.py for CVE feeds, threat intel",
    "Create incident_analyzer.py for pattern analysis"
])

# Wave 2 (After Wave 1)
delegate_task([
    "Create security_intel_agent.py orchestrator",
    "Add cron: daily 6AM, weekly Monday 9AM"
])

# Wave 3
# Test end-to-end
```

## References

- Original implementation: `~/.hermes/research_council/agents/ai_research_specialist.py`
- Schema template: `~/.hermes/research_council/ai_research_schema.sql`
- Parallel wave deployment: see `parallel-wave-deployment` skill
- Research Council architecture: see `research-council-architecture` skill

---

**Created:** April 11, 2026  
**Source:** AI Research Specialist Agent build  
**Pattern:** Parallel Wave Deployment (Wave 1: 4 tasks, Wave 2: 2 tasks, Wave 3: 1 task)
