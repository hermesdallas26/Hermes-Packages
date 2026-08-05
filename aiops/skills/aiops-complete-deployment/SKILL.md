---
type: Skill

name: aiops-complete-deployment
description: Complete AIOps deployment guide for ITIL Incident/Problem Management with all phases including automation and notification bridge. Uses Universal PMOrg Enforcement.
---

# Complete AIOps Deployment Guide (Universal PMOrg Enforcement)

## What This Skill Covers

This skill documents the complete, production-hardened approach to building an AIOps system learned from deploying Phases 1-4 with automation layer and Security Council integration.

**CRITICAL**: AIOps deployments are multi-phase projects requiring **Universal PMOrg Enforcement**. This skill uses the system-wide enforcement layer. No multi-phase work should bypass PMOrg tracking.

## Universal PMOrg Enforcement

This skill is protected by the universal enforcement layer. The workflow is:

1. **Entry Gate**: Validates project exists in PMOrg (auto-creates if missing)
2. **User Approval**: Pauses for your approval before any work begins
3. **Phase Gates**: Validates dependencies before EACH phase
4. **Automatic Tracking**: Updates PMOrg as phases complete

### Usage

```python
from universal_enforcement import UniversalPMOrgEnforcer

# Initialize enforcer
enforcer = UniversalPMOrgEnforcer(
    project_name="My AIOps System",
    project_type="aiops",
    estimated_phases=5,
    request_callback=send_message_to_user,  # Function to send approval request
    wait_callback=wait_for_user_response    # Function to wait for response
)

# Entry gate - may pause for approval
result = enforcer.entry_gate()
if not result.allowed:
    print(f"❌ Cannot proceed: {result.error}")
    return

# Execute phases with automatic gates
enforcer.execute_phase(1, deploy_database)
enforcer.execute_phase(2, deploy_loggers)
enforcer.execute_phase(3, deploy_escalation)
enforcer.execute_phase(4, deploy_problem_manager)
enforcer.execute_phase(5, deploy_automation)
```

### User Approval Commands

When a new project is created, you'll receive an approval request:

```
🔒 PMOrg Project Created - Approval Required

New project "My AIOps System" has been auto-created in PMOrg.

Reply with:
  "approve"      → Approve Phase 1 only (pauses before each phase)
  "approve all"  → Approve all 5 phases (automatic execution)
  "reject"       → Cancel deployment
```

### Default AIOps Epics (Auto-Created)

| Phase | Epic Name | Council | Dependencies |
|-------|-----------|---------|--------------|
| 1 | M1: Database Foundation | dev | None |
| 2 | M2: Logger Implementation | dev | Phase 1 complete |
| 3 | M3: Escalation Engine | ops | Phase 1-2 complete |
| 4 | M4: Problem Manager | ops | Phase 1-3 complete |
| 5 | M5: Automation & Security | ops | Phase 1-4 complete |

## Key Learnings from Deployment

### 1. Parallel vs Sequential Deployment Strategy

**Discovery**: Type-M, Type-I, and Escalation Engine can be built **simultaneously** using `delegate_task()` with isolated subagents because:
- They share stable schema (already deployed in Phase 1)
- They operate on different tables (no conflicts)
- Each is self-contained

```python
# WORKS: Parallel deployment
delegate_task([
    {"goal": "Build Type-M Logger", ...},
    {"goal": "Build Type-I Logger", ...},
    {"goal": "Build Escalation Engine", ...}
])

# But requires: Post-build critique with mixture_of_agents
# Catches: SQLite concurrency gaps, missing pessimistic/optimistic locking
```

### 2. The Automation Layer is NOT Optional

**Critical discovery**: Without cron jobs, the system **silently fails**:
- Problems stay in PROPOSED forever (no auto-approval)
- Users never know about CRITICAL incidents (no notifications)
- Dashboard grows stale
- No heartbeat = can't tell if system is alive

**Must deploy immediately after handlers**:
```bash
# Phase 5: Automation (required, not optional)
./cron/install.sh  # Sets up 7 scheduled tasks
```

### 3. Council-to-AIOps Data Bridge Pattern

**Critical discovery**: An AIOps system with fully deployed cron automation can still be **effectively idle** if no external data feeds into it. In a multi-council architecture, Ops Council anomalies and Security Council findings are generated continuously, but AIOps incident loggers never see them. The AIOps DB remains nearly empty (e.g., 9 incidents after weeks of ops activity) and pattern detection cannot function.

**Root cause:** Each council writes to its own SQLite database (`ops.db`, `security.db`). AIOps only sees incidents that are explicitly created by its own handlers or manual entry. There is no automatic bridge.

**Fix:** Build explicit bridge agents:

```python
# ops_to_aiops_bridge.py — runs every 10 minutes
# Reads ops_council/ops.db → anomaly_events + ops_findings
# Creates Type-M incidents in aiops.db

# security_to_aiops_bridge.py — runs every 10 minutes
# Reads security_council/security.db → security_findings
# Creates Type-I incidents in aiops.db
```

**Bridge rules:**
- Skip anomalies that are already `is_active = 0` (resolved)
- Skip findings with `status != 'open'`
- Deduplicate by `(source_db, source_id, node)` — don't create duplicate AIOps incidents for the same underlying finding
- Map severity directly: ops `critical` ↔ AIOps `critical`, security `high` ↔ AIOps `high`
- Tag with `source_council: ops` or `source_council: security` for traceability

**Without this bridge:** AIOps is a hollow shell — dashboards render empty, pattern detection never triggers, problem manager has no candidates, and the escalation engine has nothing to escalate. Always verify incident counts grow after the first week of deployment.

### 4. Email Notification Infrastructure Pattern

**Critical Discovery (May 2026)**: The existing daily briefing Gmail API infrastructure can be replicated for real-time AIOps alerts. This eliminates dependency on file-based polling and provides immediate notifications.

**Implementation Pattern:**
```python
# ~/.hermes/scripts/aiops_email_notifier.py
class AIOpsEmailNotifier:
    def __init__(self):
        self.user_email = "aiops@example.com"
        # Use same Gmail API infrastructure as daily briefing
        self.gapi_base = [
            HERMES_HOME / "gw-venv" / "bin" / "python",
            HERMES_HOME / "skills" / "productivity" / "google-workspace" / "scripts" / "google_api.py"
        ]
    
    def _send_email(self, subject: str, body: str) -> bool:
        gapi_cmd = list(self.gapi_base) + [
            "gmail", "send",
            "--to", self.user_email,
            "--subject", subject,
            "--body", body
        ]
        result = subprocess.run(gapi_cmd, capture_output=True, text=True, timeout=30)
        return result.returncode == 0
    
    def check_for_notifications(self):
        # Check for new incidents/problems and status changes
        # Send formatted emails for each notification
        pass
```

**Email Format Template:**
```
Subject: [AIOps Alert] Incident 2026-05-24-INC000002 - Summary

🚨 AIOps Incident Notification
📢 Reason: New incident created

🟠 Incident: 2026-05-24-INC000002  
📋 Summary: Workflow failed health check
⚠️ Priority: HIGH
📊 Status: IN_PROGRESS
🕐 Created: 2026-05-24 22:30:15

---
Dashboard: https://localhost:8443
```

**Cron Schedule:** Every 10 minutes (`*/10 * * * *`) for near real-time alerts.

**State Tracking:** Use JSON file to prevent duplicate notifications:
```python
# Track what's been notified
state = {
    "notified_incidents": {"INC000001": {"status": "NEW", "notified_at": "..."}},
    "notified_problems": {"PRB000001": {"status": "PROPOSED", "notified_at": "..."}}
}
```

### 5. Security Findings Auto-Closure Pattern

**Discovery**: High-volume security findings (SSH auto-blocks) need automated lifecycle management to prevent database bloat while maintaining audit visibility.

**12-Hour Auto-Closure Rule:**
```python
# ~/.hermes/scripts/security_auto_closer.py  
class SecurityFindingsAutoCloser:
    def __init__(self):
        self.rules = {
            "auto_block": {
                "delay_hours": 12,
                "match_criteria": {"title_contains": ["Auto-block:"]},
                "close_reason": "Auto-closure: SSH intrusion blocked and monitored for 12 hours"
            }
        }
    
    def process_auto_closures(self):
        # Find findings older than 12 hours matching criteria
        # Update status from 'open' to 'resolved'
        # Log all actions for audit trail
        pass
```

**Cron Schedule:** Every 2 hours (`0 */2 * * *`) to process eligible findings.

**Audit Requirements:** All auto-closures logged with reasoning and timestamp for compliance tracking.

### 6. Database Schema Debugging Workflow

**Common Failure:** New notification systems fail with "no such column" errors due to schema mismatches between development expectations and production reality.

**Systematic Debugging Approach:**
1. **Check actual schema:** `sqlite3 db.db ".schema table_name"`
2. **Compare expected vs actual columns:** Look for renamed fields (`incident_id` vs `id`, `summary` vs `title`)  
3. **Fix column references:** Update queries to match actual schema
4. **Test incrementally:** Run scripts manually before deploying to cron

**Example Schema Mismatch Fix:**
```python
# WRONG (assumes generic column names)
SELECT incident_id, summary FROM incidents

# RIGHT (uses actual AIOps schema)  
SELECT id, summary FROM incidents

# WRONG (assumes problems have summary)
SELECT problem_id, summary FROM problems

# RIGHT (problems use title, not summary)
SELECT id, title FROM problems
```

**Prevention:** Always inspect actual database schema before writing queries, especially when replicating patterns across different systems.

### 7. Security Council Bridge Pattern

For centralized notifications (per your convention of "Hermes in DMs over separate bots"):

```python
class SecurityCouncilBridge:
    def _send_notification(self, notif):
        # Dual-write: Database (audit) + File (pickup)
        cursor.execute("INSERT INTO notifications ...")
        
        filepath = notify_dir / f"{timestamp}_{notif.entity_id}.json"
        filepath.write_text(json.dumps(notif.__dict__))
        # Hermes polls this directory and sends DMs
```

**Why file-based**: Decouples AIOps from Hermes runtime. AIOps writes, Hermes reads.

**Note:** Email notification pattern (section 4) provides faster alternative for critical alerts.

### 5. Pattern Detection Thresholds

Policy discovered: **>2 incidents in 7 days OR >3 incidents in 14 days = Problem candidate**

```python
def evaluate_candidates():
    for pattern in detected_patterns:
        count_7d = count_in_window(pattern.incidents, days=7)
        count_14d = count_in_window(pattern.incidents, days=14)
        
        meets_threshold = (count_7d >= 2) or (count_14d >= 3)
        if meets_threshold and confidence >= 0.7:
            auto_create_problem(pattern)
```

### 5. Production SQLite Requirements (Non-Negotiable)

All handlers MUST have this connection pattern:
```python
def _get_connection(self):
    conn = sqlite3.connect(db_path, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")      # Without: locks under load
    conn.execute("PRAGMA foreign_keys=ON")       # Without: orphaned records
    conn.execute("PRAGMA busy_timeout=30000")    # Without: instant failures
    return conn
```

## Phase 5+: Event-Driven Alternative (Valkey Pub/Sub)

The cron-polling automation in Phase 5 works but has scaling limits: wasted CPU on empty polls, multi-process fragmentation, and ~5 min latency. An **event-driven Valkey pub/sub architecture** replaces the cron layer with a unified asyncio daemon:

```
┌──────────────────────────────────────────────────────────────┐
│              Event-Driven AIOps (Valkey Backbone)             │
├──────────────────────────────────────────────────────────────┤
│  custodian.py                hermes:ops:anomaly               │
│  si_collector.py    ───PUBLISH──►  Valkey 127.0.0.1:6379     │
│  controller_collector.py     hermes:ops:service_failure       │
│                              hermes:ops:cron_failure          │
│                              hermes:security:finding          │
├──────────────────────────────────────────────────────────────┤
│                         p3p4_engine.py                        │
│  (asyncio daemon — one process, ~40 MB RAM)                   │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────┐   │
│  │ Subscriber  │  │ Architect   │  │ Approval Router     │   │
│  │ (pubsub)    │  │ (rules)     │  │ (inline keyboards)  │   │
│  └──────┬──────┘  └──────┬──────┘  └──────────┬──────────┘   │
│         │                │                    │              │
│  ┌──────▼────────────────▼────────────────────▼──────────┐   │
│  │              Callback Handler (asyncio)               │   │
│  │         Persistent getUpdates long-polling            │   │
│  └───────────────────────┬───────────────────────────────┘   │
│                          │                                   │
│  ┌───────────────────────▼───────────────────────────────┐   │
│  │              Playbook Executor                        │   │
│  │         (auto-execute or queue for human)             │   │
│  └───────────────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────────────┘
```

**Key design decisions:**
- **`redis-py` client** — purpose-built for Valkey compatibility (user preference: protocol-stable, largest ecosystem)
- **Direct publish from collectors** — `custodian.py` calls `hermes_events.publish_anomaly()` immediately after SQLite INSERT. No bridge daemon needed.
- **Single asyncio daemon** — replaces cron trigger scanner, notification router, approval processor, and callback handler systemd service
- **Foundation-wide event schema** — channels prefixed `hermes:ops:*` and `hermes:security:*` so P5 (hardening/chaos) can subscribe without schema changes

**Migration path from cron:**
1. Deploy `shared/hermes_events.py` — reusable EventBus for all producers
2. Modify collectors to publish after DB write (one `PUBLISH` call per anomaly)
3. Build `p3p4_engine.py` — asyncio daemon with subscriber + architect + callback handler + executor
4. Create systemd unit for daemon
5. **Remove old crons** — `playbook_trigger.py`, `notification_router.py`, `approval_processor.py` crons
6. **Remove old callback service** — `callback-handler.service` systemd unit
7. Test: publish synthetic anomaly, verify daemon receives it, validates architect review, routes correctly

**When to use event-driven vs cron:**
- **Cron** — fine for <10 playbooks, simple infra, no real-time requirement
- **Valkey pub/sub** — required when latency matters, scaling beyond 10 playbooks, integrating multiple councils, or building P5 self-monitoring

## Complete Architecture (Legacy Cron Model)

```
┌────────────────────────────────────────────────────────────────────┐
│                         AIOps Complete System                       │
├───────────────┬───────────────┬───────────────┬────────────────────┤
│  Phase 2A     │  Phase 2B     │  Phase 3      │  Phase 4           │
│  Type-M       │  Type-I       │  Escalation   │  Problem Manager   │
│  Logger       │  Logger       │  Engine       │                    │
├───────────────┼───────────────┼───────────────┼────────────────────┤
│ • Monitoring  │ • Interviews  │ • 8hr/36hr    │ • Pattern detect   │
│   incidents   │ • Lessons     │   auto-       │ • Auto-problems    │
│ • KEDB        │ • Timeouts    │   approve     │ • KEDB from        │
│ • Priority    │               │ • Security    │   resolved         │
│   scoring     │               │   Council     │                    │
└───────┬───────┴───────┬───────┴───────┬───────┴───────────┬────────┘
        │               │               │                   │
        └───────────────┴───────────────┴───────────────────┘
                          │
              ┌───────────▼──────────┐       ┌──────────────┐
              │   aiops.db (SQLite)  │◄──────│  Security    │
              │   • incidents        │       │  Council     │
              │   • problems         │       │  Bridge      │
              │   • interviews       │       └──────────────┘
              │   • patterns         │            │
              │   • notifications    │            ▼
              └──────────────────────┘       Hermes DM
                          │
              ┌───────────▼──────────┐
              │  Cron Automation     │
              │  • Every 15 min:     │
              │    auto-approvals    │
              │  • Every 10 min:     │
              │    notifications     │
              │  • Daily 6 AM:       │
              │    problem detect    │
              └──────────────────────┘
```

## File Layout (Final)

```
~/.hermes/aiops/
├── database/aiops.db              # 10 tables, ~200 KB
├── handlers/
│   ├── type_m_logger.py           # 641 lines (OPS-MON-MGR)
│   ├── type_i_logger.py           # 728 lines (OPS-IMP-MGR)
│   ├── escalation_engine.py       # 596 lines
│   ├── problem_manager.py         # 850 lines (OPS-PRB-MGR)
│   └── __init__.py
├── security/bridge.py             # 824 lines (notifications)
├── cron/
│   ├── scheduler.py               # Task runner
│   ├── notify_runner.py           # Notification wrapper
│   └── install.sh                 # Cron installer
├── dashboard/generator.py         # Static HTML dashboard
└── notifications/                 # Pending notification queue
```

## Critical Deployment Sequence (PMOrg Enforced)

Each phase requires PMOrg phase gate check:

### Phase 1: Database ONLY
Deploy schema first. Everything else fails without it.

```python
from aiops_integration import enforce_aiops_phases, aiops_update_phase

# PMOrg gate check
check = enforce_aiops_phases(project_id, target_phase=1)
assert check['allowed'], check['error']

# Mark phase started
aiops_update_phase(project_id, phase=1, status='started')

# Deploy database...
# ... deployment work ...

# Mark phase complete
aiops_update_phase(project_id, phase=1, status='completed',
                   notes='Schema deployed, tables created')
```

### Phase 2-3: Parallel Loggers + Escalation
Use `delegate_task()` with 3 subagents simultaneously.

```python
# Check phase 2 allowed (requires phase 1 complete)
check = enforce_aiops_phases(project_id, target_phase=2)
assert check['allowed'], check['error']

aiops_update_phase(project_id, phase=2, status='started')

# Deploy Type-M, Type-I Loggers in parallel...
# ... deployment work ...

aiops_update_phase(project_id, phase=2, status='completed')
```

### Phase 4: Problem Manager
Sequential (depends on patterns from loggers).

```python
# Check phase 4 (requires phases 1-3)
check = enforce_aiops_phases(project_id, target_phase=4)
assert check['allowed'], check['error']

aiops_update_phase(project_id, phase=3, status='completed')  # Mark escalation done
aiops_update_phase(project_id, phase=4, status='started')

# Deploy automation and Security Council bridge
```

### Phase 5: Automation Layer (CRITICAL)
```bash
cd ~/.hermes/aiops && bash cron/install.sh
```
Sets up 7 cron jobs immediately. Without this, system is incomplete.

After automation deployed:
```python
aiops_update_phase(project_id, phase=4, status='completed',
                   notes='Cron automation + Security Council bridge active')
```

### Phase 6: Security Council Bridge
Notification infrastructure. Without this, user doesn't know about incidents.

## Testing Requirements

```python
def test_problem_created_from_pattern_threshold():
    """>2 in 7 days OR >3 in 14 days triggers auto-creation"""
    
def test_notification_queued_for_critical():
    """Score >= 70 → notification PENDING in DB + file"""
    
def test_cron_heartbeat_refreshing():
    """Heartbeat < 10 min old indicates healthy system"""
```

## Common Failures Prevented

1. **No WAL mode** → "database is locked" errors
2. **No automation** → Problems sit in PROPOSED forever
3. **No notifications** → User unaware of CRITICAL incidents
4. **No UTC** → Auto-approvals fire wrong time (DST)

## Python Enforcement Example

Create a wrapper for any AIOps deployment:

```python
#!/usr/bin/env python3
"""AIOps deployment with mandatory PMOrg enforcement"""

import sys
sys.path.insert(0, str(Path.home() / ".hermes/pmorg"))

from aiops_integration import (
    require_pmorg_before_work,
    enforce_aiops_phases,
    aiops_update_phase,
    AIOpsPMOrgViolation
)

def deploy_aiops(project_name: str, start_phase: int = 1):
    """AIOps deployment with PMOrg gates"""
    
    # MANDATORY: PMOrg preflight
    result = require_pmorg_before_work(project_name)
    if not result['allowed']:
        raise AIOpsPMOrgViolation(f"PMOrg violation: {result['error']}")
    
    project_id = result['project_id']
    print(f"✅ PMOrg verified: {project_id}")
    
    # Phase gate check
    check = enforce_aiops_phases(project_id, target_phase=start_phase)
    if not check['allowed']:
        print(f"❌ Phase {start_phase} blocked:")
        for dep in check.get('missing_deps', []):
            print(f"   - {dep}")
        return False
    
    # Update PMOrg status
    aiops_update_phase(project_id, phase=start_phase, status='in_progress')
    
    # ... do deployment work ...
    
    # Mark complete
    aiops_update_phase(project_id, phase=start_phase, status='completed')
    print(f"✅ Phase {start_phase} complete")
    
    return True

if __name__ == "__main__":
    try:
        deploy_aiops("My AIOps System", start_phase=1)
    except AIOpsPMOrgViolation as e:
        print(f"DEPLOYMENT BLOCKED: {e}")
        sys.exit(1)
```

## Failure Modes

| Violation | Enforcement Action |
|-----------|-------------------|
| Project not in PMOrg |❌ BLOCKED - Must register first |
| No epics defined |❌ BLOCKED - Must define phases |
| Phase 2 without Phase 1 |❌ BLOCKED - Dependencies not met |
| Phase 4 without 1-3 |❌ BLOCKED - Prerequisites missing |
| Active but no PMOrg update |⚠️ WARN - Status not tracked |

## Common Failures Prevented

1. **No WAL mode** → "database is locked" errors
2. **No automation** → Problems sit in PROPOSED forever
3. **No notifications** → User unaware of CRITICAL incidents
4. **No UTC** → Auto-approvals fire wrong time (DST)
5. **No problem deduplication** → Multiple problems created from same incidents (see below)
6. **Schema drift (production vs test)** → Missing tables cause stuck incidents and repeated cron errors. See `references/schema-drift-troubleshooting.md` and run `scripts/verify_aiops_schema.py` after any deployment.

## Production Bug: Duplicate Problems

**Symptom:** Multiple problems created on different days with identical incident sets.
**Root Cause:** Problem Manager doesn't check if incidents are already in a PROPOSED/ACTIVE problem.

**Fix:** Add deduplication check in `evaluate_problem_candidates()`:

```python
def _incidents_already_in_open_problem(self, incident_ids: List[str]) -> bool:
    """Check if any of these incidents are already in a PROPOSED or ACTIVE problem."""
    if not incident_ids:
        return False
    
    with self._get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT related_incidents FROM problems 
            WHERE status IN ('PROPOSED', 'ACTIVE')
        """)
        
        for row in cursor.fetchall():
            problem_incidents = json.loads(row['related_incidents'] or '[]')
            if set(incident_ids) & set(problem_incidents):
                return True
    return False
```

Then in `evaluate_problem_candidates()`:
```python
if meets_7d or meets_14d:
    incident_ids = json.loads(pattern['incident_ids'])
    
    # DEDUPLICATION CHECK
    if self._incidents_already_in_open_problem(incident_ids):
        logger.info(f"Skipping duplicate problem candidate")
        continue
    
    candidate = self._create_problem_candidate(pattern, count_7d, count_14d)
    candidates.append(candidate)
```

## References

- ITIL 4 Incident & Problem Management
- Original deployment: 2026-04-17, ~5,000 lines Python, 4 phases, 7 cron jobs
- PMOrg integration: `~/.hermes/pmorg/aiops_integration.py`
- **Schema drift troubleshooting**: `references/schema-drift-troubleshooting.md` — how to diagnose and fix missing tables in production vs test schema
- **Schema verification script**: `scripts/verify_aiops_schema.py` — run after any deployment to catch drift early
- **Email notifications & auto-closure**: `references/email-notifications-and-auto-closure.md` — complete implementation guide for real-time email alerts and automated security findings lifecycle (May 2026)
- **Telegram button troubleshooting**: `references/telegram-button-troubleshooting.md` — debug "Unknown action" failures in cron-delivered notifications with auto-generated buttons
