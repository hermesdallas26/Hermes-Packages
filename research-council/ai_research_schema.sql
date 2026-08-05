-- AI Research Specialist Agent - Database Schema Extensions
-- For Research Council
-- Created: 2026-04-11

-- AI Research Agent specific findings (daily intel)
CREATE TABLE IF NOT EXISTS ai_intel_findings (
    finding_id INTEGER PRIMARY KEY AUTOINCREMENT,
    intel_date DATE NOT NULL,
    category TEXT NOT NULL, -- top_story, company_update, research_paper, github_repo, skill_recommendation, tool_alert, llm_optimization
    source TEXT NOT NULL,
    source_url TEXT,
    title TEXT NOT NULL,
    summary TEXT,
    relevance_score REAL, -- 0.0 to 1.0
    hermes_relevance TEXT, -- How it relates to Hermes/your workflows
    action_required BOOLEAN DEFAULT 0,
    is_featured BOOLEAN DEFAULT 0, -- Top 5 stories
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Tracked companies and their updates
CREATE TABLE IF NOT EXISTS company_tracking (
    company_name TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    last_update_date DATE,
    last_update_summary TEXT,
    update_count INTEGER DEFAULT 0,
    priority TEXT DEFAULT 'medium', -- high for Anthropic/OpenAI, medium for others
    tracking_categories TEXT -- JSON array of what to track
);

-- User's workflow patterns (learned over time)
CREATE TABLE IF NOT EXISTS user_workflow_patterns (
    pattern_id INTEGER PRIMARY KEY AUTOINCREMENT,
    pattern_name TEXT,
    pattern_description TEXT,
    related_skills TEXT, -- JSON array
    detection_sources TEXT, -- JSON array of files/log patterns
    confidence_score REAL,
    detected_at TIMESTAMP,
    last_confirmed TIMESTAMP
);

-- Newsletter tracking
CREATE TABLE IF NOT EXISTS newsletter_tracking (
    source TEXT PRIMARY KEY, -- 'theneuron', 'lennys'
    source_email TEXT NOT NULL,
    last_issue_date DATE,
    last_issue_url TEXT,
    stories_extracted INTEGER DEFAULT 0,
    subscription_status TEXT DEFAULT 'active'
);

-- Tool/MCP integration alerts
CREATE TABLE IF NOT EXISTS tool_integration_alerts (
    alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tool_name TEXT NOT NULL,
    tool_type TEXT, -- mcp, api, skill, integration
    alert_type TEXT NOT NULL, -- new_release, deprecation, breaking_change, security_update
    version_from TEXT,
    version_to TEXT,
    alert_summary TEXT,
    affect_scope TEXT, -- JSON: which of your workflows are affected
    severity TEXT, -- critical, high, medium, low
    detected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    acknowledged_at TIMESTAMP,
    action_taken TEXT
);

-- Local LLM optimization opportunities
CREATE TABLE IF NOT EXISTS llm_optimizations (
    optimization_id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL, -- quantization, inference, memory, training, rag
    technique_name TEXT NOT NULL,
    description TEXT,
    potential_benefit TEXT,
    complexity TEXT, -- low, medium, high
    affected_models TEXT, -- JSON array
    source_url TEXT,
    relevance_score REAL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Skill usage and recommendations
CREATE TABLE IF NOT EXISTS skill_tracking (
    skill_name TEXT PRIMARY KEY,
    usage_count INTEGER DEFAULT 0,
    last_used TIMESTAMP,
    last_recommended TIMESTAMP,
    recommendation_reason TEXT,
    install_status TEXT DEFAULT 'installed', -- installed, available, recommended
    enhancement_opportunities TEXT -- JSON: potential improvements
);

-- Reports generated (tracking)
CREATE TABLE IF NOT EXISTS ai_research_reports (
    report_id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_type TEXT NOT NULL, -- daily_intel, weekly_deep_dive
    report_date DATE NOT NULL,
    report_title TEXT NOT NULL,
    drive_file_id TEXT, -- Google Drive file ID
    drive_file_url TEXT, -- Shareable URL
    local_path TEXT, -- Backup local path
    telegram_sent BOOLEAN DEFAULT 0,
    email_sent BOOLEAN DEFAULT 0,
    findings_count INTEGER,
    featured_stories TEXT, -- JSON array of top stories
    generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- arXiv paper tracking
CREATE TABLE IF NOT EXISTS arxiv_papers (
    paper_id TEXT PRIMARY KEY, -- arXiv ID
    title TEXT NOT NULL,
    authors TEXT, -- JSON array
    abstract TEXT,
    categories TEXT, -- JSON array (cs.LG, cs.AI, etc.)
    published_date DATE,
    relevance_score REAL,
    hermes_applicability TEXT, -- How applicable to Hermes/your work
    processed BOOLEAN DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- GitHub trending repositories
CREATE TABLE IF NOT EXISTS github_trending (
    repo_name TEXT PRIMARY KEY,
    description TEXT,
    language TEXT,
    stars_gained INTEGER,
    trending_date DATE,
    ai_relevance TEXT,
    potential_hermes_integration TEXT,
    processed BOOLEAN DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_intel_findings_date ON ai_intel_findings(intel_date);
CREATE INDEX IF NOT EXISTS idx_intel_findings_category ON ai_intel_findings(category);
CREATE INDEX IF NOT EXISTS idx_intel_findings_featured ON ai_intel_findings(intel_date, is_featured);
CREATE INDEX IF NOT EXISTS idx_papers_unprocessed ON arxiv_papers(processed, published_date);
CREATE INDEX IF NOT EXISTS idx_reports_date ON ai_research_reports(report_date);

-- Insert default company tracking
INSERT OR IGNORE INTO company_tracking (company_name, display_name, priority, tracking_categories) VALUES
('anthropic', 'Anthropic', 'high', '["claude", "api", "research_papers", "safety"]'),
('openai', 'OpenAI', 'high', '["gpt", "chatgpt", "api", "dev_updates", "research"]'),
('google', 'Google / DeepMind', 'high', '["gemini", "vertex_ai", "deepmind", "research"]'),
('meta', 'Meta AI', 'high', '["llama", "pytorch", "open_source", "research"]'),
('mistral', 'Mistral AI', 'medium', '["models", "partnerships", "enterprise"]'),
('cohere', 'Cohere', 'medium', '["command", "embed", "enterprise", "rag"]'),
('stability_ai', 'Stability AI', 'low', '["image_models", "open_source"]'),
('microsoft', 'Microsoft AI', 'medium', '["azure_openai", "copilot", "autogen"]'),
('amazon', 'Amazon / AWS', 'medium', '["bedrock", "sagemaker", "trainium"]'),
('nvidia', 'NVIDIA', 'medium', '["hardware", "software", "optimization"]');

-- Insert default newsletter tracking
INSERT OR IGNORE INTO newsletter_tracking (source, source_email, subscription_status) VALUES
('theneuron', 'theneuron@theneuron.ai', 'active'),
('lennys', 'newsletter@lennysnewsletter.com', 'active');

-- Update agent registry with new specialist
INSERT OR IGNORE INTO agent_registry (agent_type, agent_name, description, capabilities, is_active) VALUES
('ai_research_specialist', 'AI Research Specialist', 
 'Specialized agent for AI industry intelligence, Hermes optimization, and daily intelligence reports',
 '["ai_industry", "hermes_optimization", "skill_recommendations", "trend_analysis", "research_papers", "competitive_intelligence"]',
 1);

-- Views for common queries

-- Daily featured stories (Top 5)
CREATE VIEW IF NOT EXISTS daily_top_stories AS
SELECT 
    f.*,
    CASE 
        WHEN f.relevance_score >= 0.8 THEN '🔥 High'
        WHEN f.relevance_score >= 0.5 THEN '📊 Medium'
        ELSE '❄️ Low'
    END as relevance_badge
FROM ai_intel_findings f
WHERE f.is_featured = 1
ORDER BY f.relevance_score DESC, f.created_at DESC;

-- Unprocessed arXiv papers
CREATE VIEW IF NOT EXISTS unprocessed_papers AS
SELECT * FROM arxiv_papers
WHERE processed = 0
ORDER BY published_date DESC;

-- Latest report status
CREATE VIEW IF NOT EXISTS latest_reports AS
SELECT * FROM ai_research_reports
ORDER BY generated_at DESC
LIMIT 10;

-- Skill recommendations pending
CREATE VIEW IF NOT EXISTS skill_recommendations_pending AS
SELECT * FROM skill_tracking
WHERE install_status = 'recommended'
ORDER BY last_recommended DESC;
