---
type: Reference
title: Security Findings Lifecycle Management
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Security Findings Lifecycle Management

## Problem: Infinite Accumulation of Auto-Block Findings

**Symptom:** Security dashboard shows thousands of open findings (e.g., 4,089 total, 3,745 open) with ~555 new findings per day from SSH intrusion detection.

**Root Cause:** Security system creates a HIGH severity finding for each blocked IP, but findings never auto-close. The security system is working perfectly (detecting and blocking threats), but administrative lifecycle management is missing.

## Finding Categories and Lifecycle Rules

### Auto-Block SSH Intrusions
- **Source:** Fail2ban, SSH honeypot, intrusion detection
- **Typical pattern:** "Auto-block IP 152.32.252.65 (3 failed attempts)"
- **Severity:** HIGH (configurable)
- **Current behavior:** Stay open forever
- **Recommended lifecycle:** Auto-close after 24-48 hours

### Rationale for Auto-Close
1. **IP is already blocked** - The security action was successful
2. **Finding serves its purpose** - It documented the threat and response
3. **Administrative cleanup** - Prevents infinite accumulation
4. **Audit trail preserved** - Closed findings remain in database for compliance

## Implementation Patterns

### Pattern 1: Lifecycle Policy in Security Council
Add auto-closure rules to the security council's finding processor:

```python
# In security council agent
FINDING_LIFECYCLE_RULES = {
    'auto_block': {
        'auto_close_after_hours': 48,
        'reason': 'IP blocked successfully, administrative cleanup'
    },
    'intrusion_detected': {
        'auto_close_after_hours': 24,
        'reason': 'Threat mitigated, no further action needed'
    }
}
```

### Pattern 2: Severity Adjustment
Consider reducing auto-block findings from HIGH to MEDIUM:
- **Rationale:** System is working as designed, not an emergency
- **Benefit:** Reduces "alert fatigue" on dashboard
- **Audit:** Still tracked for compliance and trend analysis

### Pattern 3: Bulk Cleanup Script
One-time cleanup for existing findings:

```sql
-- Close old auto-block findings
UPDATE security_findings 
SET status = 'closed', 
    closed_at = datetime('now'),
    closure_reason = 'Administrative cleanup - IP successfully blocked'
WHERE status = 'open' 
    AND finding_type = 'auto_block'
    AND detected_at < datetime('now', '-48 hours');
```

## Dashboard Impact

**Before cleanup:**
- 4,089 total findings
- 3,745 open findings
- HIGH severity flood dominates dashboard

**After lifecycle management:**
- ~50-100 open findings (last 1-2 days of activity)
- Real security issues more visible
- Clean, actionable dashboard

## Monitoring Effectiveness

The security system's effectiveness should be measured by:
1. **Block rate** - How many IPs blocked per day (trending up = more threats detected)
2. **Response time** - How quickly threats are blocked (should be <1 minute)
3. **False positive rate** - Legitimate traffic blocked (should be near zero)

**Not measured by:**
- Number of open findings (administrative metric only)
- Total findings count (includes resolved threats)

## User Communication

When explaining high finding counts:
1. **Emphasize security system is working** - High count = good detection
2. **Explain administrative vs operational** - Open findings don't mean open threats
3. **Show actual security posture** - Blocked IPs, prevention metrics
4. **Implement lifecycle management** - Proper finding hygiene going forward