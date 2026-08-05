-- Research Council Database Schema
-- Purpose: Track research queries, findings, sources, and reports
-- Tag format: RES-XXX (RES-001, RES-002, etc.)

-- Main research queries table
CREATE TABLE IF NOT EXISTS research_queries (
    query_id TEXT PRIMARY KEY,  -- RES-001, RES-002, etc.
    title TEXT NOT NULL,
    description TEXT,
    topic_category TEXT,  -- tech, news, legal, medical, finance, general
    status TEXT DEFAULT 'pending',  -- pending, researching, validating, completed, cancelled
    priority TEXT DEFAULT 'medium',  -- critical, high, medium, low
    requested_by TEXT DEFAULT 'user',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    started_at TIMESTAMP,
    completed_at TIMESTAMP,
    assigned_agents TEXT,  -- JSON array of agent types
    final_report_path TEXT,
    metadata TEXT  -- JSON for extensibility
);

-- Research findings from individual agents
CREATE TABLE IF NOT EXISTS research_findings (
    finding_id INTEGER PRIMARY KEY AUTOINCREMENT,
    query_id TEXT NOT NULL,
    agent_type TEXT NOT NULL,  -- news_analyst, social_media, technical, academic, fact_checker, legal, medical, general
    source_url TEXT,
    source_title TEXT,
    source_credibility TEXT,  -- high, medium, low, unknown
    finding_summary TEXT,
    finding_details TEXT,
    consensus_status TEXT,  -- confirmed, disputed, isolated, consensus
    collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    verified_against TEXT,  -- JSON array of cross-reference finding_ids
    FOREIGN KEY (query_id) REFERENCES research_queries(query_id)
);

-- Source credibility tracking
CREATE TABLE IF NOT EXISTS source_credibility (
    domain TEXT PRIMARY KEY,
    source_type TEXT,  -- academic_journal, news_outlet, government, blog, social_media, forum, etc.
    credibility_rating TEXT,  -- high, medium, low
    bias_assessment TEXT,  -- left, center, right, technical, unknown
    last_assessed TIMESTAMP,
    assessment_notes TEXT
);

-- Research reports (final aggregated output)
CREATE TABLE IF NOT EXISTS research_reports (
    report_id INTEGER PRIMARY KEY AUTOINCREMENT,
    query_id TEXT NOT NULL,
    report_title TEXT NOT NULL,
    report_summary TEXT,
    report_path TEXT,  -- markdown file path
    key_findings TEXT,  -- JSON array
    consensus_points TEXT,  -- JSON array
    disputed_points TEXT,  -- JSON array
    confidence_score REAL,  -- 0.0 to 1.0
    generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    reviewed_by TEXT,  -- user, agent, or hybrid
    FOREIGN KEY (query_id) REFERENCES research_queries(query_id)
);

-- Research activity log for audit trail
CREATE TABLE IF NOT EXISTS research_activity_log (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    query_id TEXT,
    agent_type TEXT,
    action TEXT,  -- assigned, started, completed, validated, rejected, etc.
    details TEXT,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Agent availability and specialization
CREATE TABLE IF NOT EXISTS agent_registry (
    agent_type TEXT PRIMARY KEY,
    agent_name TEXT,
    description TEXT,
    capabilities TEXT,  -- JSON array of topic_categories supported
    is_active INTEGER DEFAULT 1,
    last_invoked TIMESTAMP,
    success_count INTEGER DEFAULT 0,
    failure_count INTEGER DEFAULT 0
);

-- Content scoring for research findings (extensible scoring framework)
CREATE TABLE IF NOT EXISTS content_scores (
    score_id INTEGER PRIMARY KEY AUTOINCREMENT,
    query_id TEXT NOT NULL,
    scoring_version TEXT DEFAULT '0.1',
    overall_score REAL,  -- 0.0 to 1.0 composite score
    confidence_score REAL,  -- Current confidence calculation
    quality_breakdown TEXT,  -- JSON: {source_quality, cross_validation, recency, depth, bias_balance}
    raw_signals TEXT,  -- JSON: all input signals for debugging/audit
    scored_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    scored_by TEXT DEFAULT 'planner',  -- Which agent/version did scoring
    FOREIGN KEY (query_id) REFERENCES research_queries(query_id)
);

-- Source performance tracking (for adaptive scoring)
CREATE TABLE IF NOT EXISTS source_performance (
    domain TEXT PRIMARY KEY,
    times_used INTEGER DEFAULT 0,
    verified_correct INTEGER DEFAULT 0,  -- When cross-checked, was accurate
    disputed_count INTEGER DEFAULT 0,    -- Times flagged in disputed claims
    avg_credibility_boost REAL,          -- Average credibility assigned
    last_used TIMESTAMP,
    performance_rating TEXT GENERATED ALWAYS AS (
        CASE 
            WHEN times_used < 5 THEN 'insufficient_data'
            WHEN verified_correct / CAST(times_used AS REAL) > 0.8 THEN 'highly_reliable'
            WHEN verified_correct / CAST(times_used AS REAL) > 0.6 THEN 'reliable'
            WHEN disputed_count / CAST(times_used AS REAL) > 0.3 THEN 'unreliable'
            ELSE 'mixed'
        END
    ) STORED
);

-- Views for common queries

-- Active research queries
CREATE VIEW IF NOT EXISTS active_queries AS
SELECT * FROM research_queries
WHERE status IN ('pending', 'researching', 'validating')
ORDER BY 
    CASE priority 
        WHEN 'critical' THEN 1
        WHEN 'high' THEN 2
        WHEN 'medium' THEN 3
        WHEN 'low' THEN 4
    END,
    created_at;

-- Findings by consensus status
CREATE VIEW IF NOT EXISTS findings_by_consensus AS
SELECT 
    query_id,
    consensus_status,
    COUNT(*) as count,
    GROUP_CONCAT(agent_type, ', ') as agents
FROM research_findings
GROUP BY query_id, consensus_status;

-- High credibility sources summary
CREATE VIEW IF NOT EXISTS high_credibility_findings AS
SELECT 
    rf.*,
    rq.title as query_title,
    rq.topic_category
FROM research_findings rf
JOIN research_queries rq ON rf.query_id = rq.query_id
WHERE rf.source_credibility = 'high'
ORDER BY rf.collected_at DESC;

-- Pending queries ready for assignment
CREATE VIEW IF NOT EXISTS pending_assignment AS
SELECT 
    query_id,
    title,
    topic_category,
    priority,
    created_at,
    datetime('now') - datetime(created_at) as age_seconds
FROM research_queries
WHERE status = 'pending'
ORDER BY priority, created_at;

-- Insert default agent registry
INSERT OR IGNORE INTO agent_registry (agent_type, agent_name, description, capabilities) VALUES
('news_analyst', 'News and Trend Analyst', 
 'Monitors news sources and validates story prevalence across multiple outlets',
 '["news", "current_events", "trends", "general"]'),
('social_media', 'Social Media Intelligence Researcher',
 'Analyzes Twitter, Reddit, LinkedIn, TikTok for conversations and sentiment',
 '["social", "sentiment", "trends", "public_perception", "general"]'),
('technical', 'Technical Architecture Researcher',
 'Investigates architectural patterns, frameworks, and technical implementations',
 '["tech", "architecture", "coding", "infrastructure", "general"]'),
('academic', 'Academic and Deep Dive Researcher',
 'Conducts deep exploration of scholarly sources and technical documentation',
 '["academic", "deep_dive", "science", "technical", "general"]'),
('fact_checker', 'Fact Checker and Source Validator',
 'Cross-references claims across multiple authoritative sources',
 '["validation", "fact_checking", "source_analysis", "general"]'),
('legal', 'Legal Research Specialist',
 'Investigates legal frameworks, regulations, statutes, and case law',
 '["legal", "regulatory", "compliance", "general"]'),
('medical', 'Medical Research Specialist',
 'Investigates medical topics, clinical research, treatment protocols',
 '["medical", "health", "pharmaceuticals", "general"]'),
('general', 'Generalized Research Agent',
 'Handles open-ended research requests across any topic',
 '["general", "mixed", "exploratory"]');

-- Insert some default credible sources
INSERT OR IGNORE INTO source_credibility (domain, source_type, credibility_rating, bias_assessment) VALUES
('arxiv.org', 'academic_journal', 'high', 'technical'),
('pubmed.ncbi.nlm.nih.gov', 'academic_journal', 'high', 'technical'),
('clinicaltrials.gov', 'government', 'high', 'technical'),
('fda.gov', 'government', 'high', 'technical'),
('who.int', 'government', 'high', 'technical'),
('nature.com', 'academic_journal', 'high', 'technical'),
('science.org', 'academic_journal', 'high', 'technical'),
('reuters.com', 'news_outlet', 'high', 'center'),
('apnews.com', 'news_outlet', 'high', 'center'),
('bloomberg.com', 'news_outlet', 'high', 'center'),
('ft.com', 'news_outlet', 'high', 'center'),
('wsj.com', 'news_outlet', 'high', 'center-right'),
('nytimes.com', 'news_outlet', 'high', 'center-left'),
('github.com', 'technical', 'high', 'technical'),
('docs.python.org', 'technical', 'high', 'technical'),
('docs.aws.amazon.com', 'technical', 'high', 'technical'),
('scholar.google.com', 'academic_journal', 'high', 'technical'),
('law.cornell.edu', 'government', 'high', 'technical'),
('courtlistener.com', 'legal_database', 'high', 'technical');
