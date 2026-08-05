---
type: Reference
title: Aiops Dashboard Discrepancy Analysis
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# AIOps Dashboard vs Database Discrepancy Analysis

## Investigation Pattern

When dashboard counts don't match user expectations or seem inconsistent, use systematic database investigation to resolve discrepancies.

### Root Cause Discovery Process

1. **Check actual schema first** - Never assume column names
2. **Query with exact data bridge filters** - Use same SQL as the reporting system
3. **Compare status enums** - Dashboard looks for specific status values
4. **Verify data freshness** - Check timestamps vs expected update cycles

### Example Investigation: "2 Incidents, 1 Problem" Analysis

**Dashboard Display:** 2 active incidents, 1 open problem
**User Assumption:** "This seems wrong, should be 0"
**Investigation Result:** Dashboard was accurate - real operational issues

```sql
-- Exact query from data_bridge.py for incidents
SELECT COUNT(*) as total,
       SUM(CASE WHEN priority_score >= 90 THEN 1 ELSE 0 END) as critical,
       SUM(CASE WHEN priority_score >= 70 AND priority_score < 90 THEN 1 ELSE 0 END) as high
FROM incidents
WHERE status IN ('NEW', 'IN_PROGRESS');

-- Check what statuses actually exist
SELECT status, COUNT(*) FROM incidents GROUP BY status;

-- Exact query for problems
SELECT COUNT(*) as total
FROM problems
WHERE status IN ('PROPOSED', 'ACTIVE');
```

## Status Value Validation

**AIOps Database Status Enums:**

Incidents:
- `NEW` - Just detected, needs triage
- `IN_PROGRESS` - Being worked on
- `CLOSED` - Resolved

Problems:
- `PROPOSED` - Pattern detected, needs approval
- `ACTIVE` - Approved for investigation
- `RESOLVED` - Root cause fixed
- `CANCELLED` - Pattern deemed invalid

**Key Insight:** Dashboard queries are precise. If it shows N items, there are exactly N items matching the filter criteria in the database.

## Detailed Issue Analysis Template

```sql
-- Get full details of active incidents
SELECT id, summary, priority_score, detected_at, created_at, incident_type
FROM incidents 
WHERE status = 'IN_PROGRESS'
ORDER BY created_at DESC;

-- Get problem details with relationships
SELECT id, title, description, incident_count, created_at, activated_at, 
       related_incidents, root_cause_category
FROM problems 
WHERE status = 'ACTIVE';

-- Check recent pattern detection
SELECT COUNT(*) as total
FROM incident_patterns
WHERE detected_at >= datetime('now', '-7 days');
```

## Common Discrepancy Sources

1. **Status confusion** - User expects different status values than system uses
2. **Timing windows** - Data may be fresh but user expects older state
3. **Hidden relationships** - Problems link to incidents via `related_incidents` JSON
4. **Priority thresholds** - Dashboard may filter by severity user isn't aware of

## Real Example (2026-05-31)

**Found Issues:**
- 2 HIGH priority incidents: Daily briefing workflow health check failures
- 1 ACTIVE problem: "Recurring issues in hermes-cron" (RESOURCE_EXHAUSTION)
- Pattern: Problem was triggered by the 2 related incidents

**Root Cause:** Daily briefing scripts failing since May 24th - genuine operational issue requiring attention, not a dashboard bug.

## Dashboard Trust Principle

When dashboard shows items but user expects zero:
1. **Trust the dashboard first** - It's querying real data
2. **Investigate the items** - They likely represent real issues
3. **Check if user expectations are wrong** - System may have issues they're unaware of
4. **Verify with direct database queries** - Confirm dashboard logic is correct

The dashboard serves as an early warning system. Unexpected counts usually indicate operational issues requiring attention, not display bugs.