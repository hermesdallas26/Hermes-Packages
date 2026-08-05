---
type: Reference
title: Security Council Archivist
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

<!-- Merged from security-council-archivist during curator consolidation pass -->

---
name: security-council-archivist
description: Metrics and reporting agent for Hermes Security Council - generates periodic reports, tracks compliance, and optimizes monitoring
category: devops
tags: [security, metrics, reporting, compliance, analytics]
---

# Security Council - Archivist Agent

Documentation and metrics agent that generates reports, tracks resolution SLAs, and provides data for Security Council optimization.

## Purpose

The Archivist runs on schedule to:
- Generate daily digest summaries for Telegram
- Create weekly trend reports
- Maintain compliance documentation
- Track resolution time metrics
- Identify recurring issues

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                   Archivist Agent                    │
│                                                      │
├───────────────┬───────────────┬─────────────────────┤
│ Daily Digest  │ Weekly Report │ Compliance Report   │
│               │               │                     │
│ (Telegram)    │ (Markdown)    │ (Markdown)          │
└───────┬───────┴───────┬───────┴───────────┬─────────┘
        │               │                   │
        └───────────────┼───────────────────┘
                        │
                        ▼
              ┌─────────────────┐
              │  SQLite Metrics │
              │    Storage      │
              └─────────────────┘
```

## Report Types

### 1. Daily Digest
**Schedule:** Daily at 08:00  
**Format:** Telegram markdown  
**Content:**
```
📊 **Security Council - Daily Digest**
📅 2026-04-01

**New Findings:** 23
  🔴 Critical: 0
  🟠 High: 1
  🟡 Medium: 0
  🟢 Low: 22

**Open Findings:** 23
⚠️ SEC-013 - HIGH
  python3-libcamera outdated...

**Recent Activity:**
✅ SEC-001: executed
👤 SEC-002: approved
```

### 2. Weekly Report
**Schedule:** Sunday at 09:00  
**Format:** Markdown file  
**File:** `reports/weekly_report_YYYYMMDD_HHMMSS.md`  
**Sections:**
- Executive Summary (counts by severity)
- Findings by Category
- Status Breakdown
- Resolution Time Metrics
- Recommendations

### 3. Compliance Report
**Schedule:** First of month  
**Format:** Markdown file  
**File:** `reports/compliance_report_YYYYMMDD_HHMMSS.md`  
**Sections:**
- Current Open Findings (by severity)
- SLA Compliance
- Remediation Audit Trail
- Long-standing Issues

## Metrics Tracked

| Metric | Description | Optimization Use |
|--------|-------------|------------------|
| Total Findings | Count per period | Trend analysis |
| By Severity | Critical/High/Med/Low | Resource allocation |
| By Category | Package/Config/Permission | Target hardening |
| By Status | Open/Resolved/etc | Backlog health |
| Avg Resolution Time | Hours to resolve | SLA tuning |
| Auto vs User Resolved | Automation rate | Time-box optimization |
| Findings by Day | Temporal patterns | Scheduling optimization |

## Usage

### Manual Report Generation
```bash
# Daily digest (Telegram format)
cd ~/.hermes/security_council && python3 archivist.py --daily

# Weekly report (saved to file)
python3 archivist.py --weekly

# Compliance report
python3 archivist.py --compliance

# Metrics JSON
python3 archivist.py --metrics
```

### Scheduled (Cron)
```crontab
# Daily digest at 08:00
0 8 * * * cd ~/.hermes/security_council && python3 archivist.py --daily | telegram-send

# Weekly report Sundays at 09:00
0 9 * * 0 cd ~/.hermes/security_council && python3 archivist.py --weekly

# Monthly compliance report
0 9 1 * * cd ~/.hermes/security_council && python3 archivist.py --compliance
```

## Optimization Recommendations

The Archivist generates contextual recommendations:

**If critical findings > 0:**
> "Action Required: Critical findings detected. Review immediately."

**If avg resolution > 48h:**
> "Optimization: Average resolution time exceeds 48 hours. Consider lowering time-box thresholds."

**If auto-resolution > 50%:**
> "Efficiency: 70% auto-resolution rate is healthy."

**If open backlog growing:**
> "Backlog Alert: Open findings increasing. Consider review session."

## Database Schema

**security_metrics table:**
```sql
metric_date DATE PRIMARY KEY,
total_findings INTEGER,
critical_count INTEGER,
high_count INTEGER,
medium_count INTEGER,
low_count INTEGER,
auto_resolved INTEGER,
user_resolved INTEGER,
avg_time_to_resolution REAL,
findings_by_category TEXT  -- JSON
```

## SLA Targets

| Severity | Target Resolution | Escalation If Exceeded |
|----------|-------------------|-------------------------|
| Critical | 24 hours | Page notification |
| High | 72 hours | Daily reminder |
| Medium | 7 days | Weekly digest highlight |
| Low | 30 days | Auto-approve eligible |

## Integration Points

### From Auditor/Sentinel
- Consumes: Finding creation events
- Consumes: Resolution completions

### To User (Telegram)
- Daily digest messages
- Urgent SLA breach alerts

### To Remediator
- Advisory: backlog trends
- Advisory: recurring issues

## File Structure

```
~/.hermes/security_council/reports/
├── weekly_report_20260401_090000.md
├── compliance_report_20260401_090000.md
└── archive/
    ├── 2026-04/
    └── 2026-05/
```

## Resource Usage on RPi5

| Operation | RAM | Duration |
|-----------|-----|----------|
| Daily digest | 20MB | <1s |
| Weekly report | 30MB | 2-3s |
| Compliance report | 40MB | 3-5s |

Minimal impact - safe to run frequently.

## Changelog

### 1.0.0 (2026-04-01)
- Initial archivist implementation
- 3 report types
- SQLite metrics aggregation
- Optimization recommendations
