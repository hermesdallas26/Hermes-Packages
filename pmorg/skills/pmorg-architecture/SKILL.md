---
type: Skill

name: pmorg-architecture
title: PMOrg - Project Management Organization with DevOrg Integration
description: Multi-agent project management system with pattern-based workflows, DevOrg auto-spawn, and daily briefing integration
version: 1.0.0
author: Chad Leonard
trigger: project management, multi-agent organization, council coordination, pattern-based workflows
---

# PMOrg Architecture

Multi-agent Project Management Organization that coordinates projects across Security, Operations, Research, Doc, and Dev councils with automated DevOrg agent spawning.

## PMOrg API Limitations & Client Library Quirks

**No DELETE endpoint for assignments.** The PMOrg API supports GET and POST for `/api/v1/pmorgan/assignments` but has no DELETE. To remove an assignment, SSH to the controller and delete the row directly:
```bash
ssh controller "sqlite3 ~/.hermes/research_council/research.db \"DELETE FROM pm_assignments WHERE assignment_id = '<id>';\""
```

**`list_assignments()` AND `list_epics()` return plain lists, not Pager objects.** Unlike `list_projects` which returns a dict-wrapped result normalized by `_list_response()`, both `list_assignments()` and `list_epics()` return bare Python `list` objects. Do not access `

For the full remote worker assignment workflow (creating projects/epics/assignments on the controller, handler registration on worker nodes, notification patterns, and validation checklist), see `references/remote-worker-assignment-workflow.md`..items` or `.total` on either — iterate the list directly with `len()` and for-loops. This caused two separate crashes in `si_assignment_worker.py` (Session 1: `list_assignments().items`, Session 2: `list_epics().items`). Any new consumer code of `pmorg_client.py` should assume list returns unless explicitly verified otherwise. on the result — iterate directly:
```python
assignments = client.list_assignments()  # returns list, not Pager
for a in assignments:
    if a.get("agent_id") == "hermes-si":
        ...
```

**Exception class is `PMOrgAPIError`, not `PMOrgError`.** The E4 implementation originally named it `PMOrgError`, but it was later renamed to `PMOrgAPIError`. Any code importing from `pmorg_client` must use `PMOrgAPIError`. See `references/post-e5-si-audit-2026-07-05.md` for the full audit and fix details.

## The 5-Agent System

| Agent | Role | Primary Function |
|-------|------|-----------------|
| **PM-PLANNER** | Project Planner | Creates epics, roadmaps, timelines from patterns |
| **PM-TRACKER** | Task Tracker | Syncs with DevOrg registry, updates task statuses |
| **PM-REPORTER** | Reporting | Burndown, velocity, dashboards |
| **PM-COORDINATOR** | Cross-Council Coordinator | Dependency management, blocker routing |
| **PM-PROCESSENGINEER** | Process Engineer ⭐ | Pattern design, optimization, RCA analysis |

## Communication Pattern: Hub-and-Spoke

```
        PM-COORDINATOR (Hub)
           /    |    \
    PLANNER  TRACKER  REPORTER
           \    |    /
        PROCESSENGINEER
```

## Project Patterns (5 Types)

Each project follows a predefined pattern with stages and gates:

| Pattern | Stages | Complexity | Est. Hours | Typical Use |
|---------|--------|-----------|------------|-------------|
| **technical** | 10 (req→**sec_review**→arch→imp→rev→test→**ops_mon**→doc→deploy→**retro**) | complex | 52 | Full software dev |
| **documentation** | 4 (content→review→publish→**retro**) | simple | 12 | Docs/writing |
| **brainstorming** | 5 (capture→categorize→prioritize→archive→**retro**) | simple | 8 | Ideation |
| **research** | 5 (hypothesis→experiment→results→analysis→**retro**) | medium | 24 | Experiments |
| **security** | 6 (assess→plan→implement→audit→certify→**retro**) | strategic | 96 | Compliance |

### Mandatory Epic Creation Before Work Begins (ENFORCED)

**User mandate (2026-06-26):** Epics MUST be created during the early stages of the project pipeline — after kickoff, before work begins. A project cannot transition to `in_progress` without at least one epic defined.

**Database enforcement:** A SQLite trigger (`trg_prevent_in_progress_without_epics`) on `pm_projects` blocks any `UPDATE ... SET status = 'in_progress'` when the project has zero rows in `pm_epics`. The trigger fires on transitions from non-`in_progress` TO `in_progress`.

**Verification after creating epics:**
```sql
-- Confirm epics exist before attempting status change
SELECT COUNT(*) FROM pm_epics WHERE project_id = ?;
-- Must return >= 1 before updating status to 'in_progress'
```

**Anti-pattern:**
```
# WRONG — project created, status set to in_progress, epics "added later"
INSERT INTO pm_projects (..., status='in_progress', ...);
-- ...work begins...
-- ...epics never get created, dashboard shows "no epics defined"

# CORRECT — project created as planning/proposed, epics created, THEN status updated
INSERT INTO pm_projects (..., status='planning', ...);
INSERT INTO pm_epics (...);  -- Create epic breakdown
UPDATE pm_projects SET status='in_progress' WHERE project_id = ?;  -- Now succeeds
```

**Historical context:** On 2026-06-26, 6 projects were discovered with zero epics despite real work being done. All were retroactively imported. This trigger prevents future occurrences.

---

### Mandatory Epic Completeness — ops_mon + documentation + retro (ENFORCED)

**User mandate (2026-06-02):** When creating PMOrg epics for any `pattern_type='technical'` project, the agent MUST include **operational_monitoring** and **documentation** stages before retro. This is not optional — the user will explicitly correct any project missing these epics.

**Canonical epic sequence for technical projects** (validated by `proj_approval_workflow_001`):
1. `assess` (system audit / foundations)
2. `security_review` (Security Council review of E1 findings — threats, risks, security requirements)
3. `plan` (architecture / design — informed by security review output)
4. `implement` (build + test)
5. `operational_monitoring` (health checks, event bus, service registration)
6. `documentation` (SKILL.md, deployment guide, RETRO.md)
7. `cleanup` (remove test infrastructure, orphaned code, temp artifacts, duplicate implementations — unless needed for long-term testing/validation)
8. `retro` (retrospective + process improvements — captures what was cleaned up)

**E1.5 Security Council Review** sits between discovery and design. The Security Council reviews E1 discovery findings for security implications — attack surface, threat model, secrets handling, access control gaps, compliance requirements. Output is a security requirements document that **must inform** the E2 design. E2 cannot start without E1.5 completion (lightweight gate, same enforcement model as ops_mon).

**Anti-pattern to avoid:**
```
# WRONG — leads to user correction
assess → plan → implement → retro

# WRONG — skips security review
assess → plan → implement → operational_monitoring → documentation → retro

# WRONG — skips cleanup (leaves test infrastructure, orphaned code, tech debt)
assess → plan → implement → operational_monitoring → documentation → retro

# CORRECT
assess → security_review → plan → implement → operational_monitoring → documentation → cleanup → retro
```

**Verification:** After creating epics, run:
```sql
SELECT epic_name, pattern_stage FROM pm_epics WHERE project_id = ? ORDER BY pattern_stage;
```
Ensure `security_review`, `operational_monitoring`, `documentation`, and `cleanup` rows exist.

### Well-Architected Stage Gates (ENFORCED)

**Added 2026-07-06** — Two stage transitions in technical projects require Well-Architected checklist completion before proceeding. PMOrg enforces the gate (when); the `well-architected-review` skill provides the checklist (what). No duplication.

**Gate 1: architecture → implementation (Pre-Implementation Gate)**
Before implementation can start, the design epic must include a Well-Architected pre-implementation review (run via `writing-plans` Step 6). All 5 pillars must be answered: Security (secrets strategy, .gitignore), Reliability (error handling, logging), Op Excellence (CI/CD, docs), Performance (minimal deps), Cost (no duplication).

**Gate 2: review → testing (Post-Implementation Gate)**
Before testing can start, the review epic must pass the `code-review` skill's 5-pillar post-implementation checklist. Catches issues before deployment.

**Gate enforcement is lightweight:** Same pattern as `operational_monitoring` enforcement — the agent cannot proceed to the next stage until the checklist is done. PMOrg doesn't re-run scans.

**Retro feedback loop:** During retro, review CIE findings from `hermes-central/dependency-reports/key-insights.md` for the project's repos. Findings that slipped through gates are noted in RETRO.md and fed back into `well-architected-review` checklist updates.

### Retro Stage (REQUIRED)
**Every project MUST conclude with a retrospective before final completion.**

**Retro deliverable**: `RETRO.md` stored with project artifacts including:
- What went well / What could be improved
- Lessons learned
- Documentation gaps discovered
- Automation opportunities
- Metrics and performance data
- Follow-up action items
- **Well-Architected retrospective**: Review the latest Continuous Improvement Engine findings for this project's repos (from `hermes-central/dependency-reports/key-insights.md`). Note any pillar findings that slipped through the proactive gates and should be added to the `well-architected-review` checklists.

**PM-PROCESSENGINEER responsibility**: Review retro findings for pattern improvements and process optimization opportunities. Feed Well-Architectured gate failures back into checklist updates.

**DevOrg Agent Mapping** (with retro + ops_mon + security_review):
```
requirements          → DEV-REQ
security_review       → SEC-COUNCIL (auditor + sentinel review)
architecture          → DEV-ARC-LEAD
implementation        → DEV-IMP-*  (BE/FE/DB/OPS/SEC/NET)
review                → DEV-REV-*
testing               → DEV-QA
operational_monitoring → DEV-IMP-OPS, OPS-COUNCIL
deployment            → DEV-IMP-OPS
documentation         → DEV-DOC
retro                 → PM-PROCESSENGINEER (collaborates with project lead)
```

## DevOrg Agent Mapping

Epic stage → DevOrg agent:

```
requirements          → DEV-REQ
security_review       → SEC-COUNCIL (auditor + sentinel review)
architecture          → DEV-ARC-LEAD
implementation        → DEV-IMP-*  (BE/FE/DB/OPS/SEC/NET)
review                → DEV-REV-*
testing               → DEV-QA
operational_monitoring → DEV-IMP-OPS, OPS-COUNCIL
deployment            → DEV-IMP-OPS
documentation         → DEV-DOC
retro                 → PM-PROCESSENGINEER (facilitates, project lead contributes)
```

## Operational Monitoring Stage (REQUIRED gate after testing)

**Added 2026-05-26** by user request — every technical project must include an
operational monitoring epic before documentation. This ensures no system ships
without health checks, event bus integration, and dashboard visibility.

### Requirements (what an ops_mon epic MUST deliver)

| Requirement | Description | Validation |
|-------------|-------------|------------|
| Service health check | Script or endpoint that reports up/degraded/down for all project components | `python health.py` exits 0 |
| Event bus integration | Publish key lifecycle events to Valkey `hermes:ops:*` channels | Redis SUBSCRIBE shows events |
| Ops.db registration | System services/crons registered in monitored list | `SELECT * FROM service_health` |
| State persistence | Health/metrics state file written to standard location | File exists, valid JSON |
| Dashboard metrics | Structured payload the ops dashboard can scrape | Contains timestamp, checks, overall_status |
| Alert thresholds | Documented thresholds for degraded vs down | Defined in code |
| Graceful fallback | System works when Valkey/Redis is unavailable | All publish calls have try/except |

### Typical Implementation Pattern

```python
def publish_health():
    checks = {
        'database': check_database_health(),
        'cron': check_cron_health(),
    }
    payload = {
        'type': 'project_health',
        'source': {'agent': 'project_name', 'node': 'hermes-dallas'},
        'payload': {'overall_status': overall, 'checks': checks}
    }
    try:
        import redis; redis.Redis().publish('hermes:ops:health', json.dumps(payload))
    except Exception:
        pass
    Path('monitoring_state.json').write_text(json.dumps(payload))
```

### Pilot — Interest Profiler

The Interest Profiler (interest_profiler_001) validated this pattern.
See `src/monitoring.py` for reference — 4 health checks, publishes to
`hermes:ops:profiler_health`, stores state at `data/monitoring_state.json`.

> See `references/interest-profiler-2026-05-26.md` for session reference covering:
> integration testing patterns, bundle watcher, PMOrg DB pitfalls, and user preferences.

### Batch Status Updates After Multi-Project Delegation

When completing work across multiple projects simultaneously (e.g., after a wave of subagent delegations), batch all PMOrg DB updates into a single transaction rather than per-project calls.

**Pattern:**
```python
import sqlite3
db = sqlite3.connect(str(Path.home() / ".hermes/research_council/research.db"))
cur = db.cursor()

# 1. Update all completed tasks in one transaction
updates = [
    ('task_mn_e4_t3', 'completed'),  # Minos CLI
    ('task_geo_e5_t1', 'completed'),  # Geo element fix
    # ... all tasks across all projects
]
for task_id, status in updates:
    cur.execute("UPDATE pm_tasks SET status = ?, end_time = CURRENT_TIMESTAMP WHERE task_id = ?", (status, task_id))

# 2. Update epic statuses
epic_updates = [
    ('proj_minos_v030_001', 'E4', 'completed'),
    # ... all completed epics
]
for project_id, epic_prefix, new_status in epic_updates:
    cur.execute("UPDATE pm_epics SET status = ?, completed_date = CURRENT_DATE WHERE project_id = ? AND epic_id LIKE ?", (new_status, project_id, f'%{epic_prefix.lower()}%'))

# 3. Update project statuses for fully completed projects
for project_id in ['proj_minos_v030_001', 'proj_geoip_firewall_001']:
    cur.execute("UPDATE pm_projects SET status = 'completed', actual_end_date = CURRENT_DATE WHERE project_id = ?", (project_id,))

db.commit()
db.close()
```

**Rules:**
- Always run tests to validate work BEFORE marking tasks complete in DB
- Use `end_time = CURRENT_TIMESTAMP` for tasks, `completed_date = CURRENT_DATE` for epics
- For epics, match on `epic_id LIKE '%e4%'` since epic IDs contain the epic number
- Check `cur.rowcount` after each update — if 0, the task_id doesn't exist in the DB
- Projects with pending hardware-dependent tasks stay `in_progress` even after E5/E6 completion

**Key Principle**: When stakeholder approves work and no resource conflicts exist, assignment happens immediately (same session), not after 24-48h delay.

### Auto-Assignment Matrix

| Work Type | Auto-Assign Role | Trigger |
|-----------|------------------|---------|
| Python/containers | DEV-IMP-PYTHON | Architecture approved + `language:python` tag |
| CloudFormation/IaC | DEV-IMP-CFN | Architecture approved + `platform:aws` tag |
| Security review | DEV-SEC | Any stage requires security audit |
| Architecture decisions | DEV-ARC-LEAD | Ambiguous or high-complexity work |
| Documentation | DEV-DOC | `pattern:documentation` detected |
| Research/analysis | DEV-RESEARCH | `pattern:research` or investigation tasks |
| **Operations monitoring** | **DEV-IMP-OPS, OPS-COUNCIL** | **`pattern_stage:operational_monitoring`** |

### Assignment Decision Tree

```
Stakeholder approves work
        ↓
Is assignment unambiguous?
    YES → Auto-assign per matrix → Start same session
    NO  → Assign DEV-ARC-LEAD → Clarify with stakeholder → Then assign
        ↓
Are resources available? (check for conflicts)
    YES → Begin work immediately
    NO  → Queue with reason flag → Notify stakeholder
```

### Real-World Validation (Email Sentinel Project, 2026-04-12)

**Before optimization**: 24-48h artificial delay between approval and assignment
**After optimization**: 0h delay, work started same session

**Key insight**: User explicitly requested optimization: "I would like to make sure that the process is working and that the assignments are flowing timely and smoothly... we should always seek out opportunities to improve and be more efficient, doing things like capturing performance metrics and implementing feedback loops"

**Result**: 
- 100% reduction in assignment latency
- 10 tasks completed in single session (normally 2-3 days)
- Zero stakeholder interruptions during implementation
- Clear metrics established for ongoing optimization

### Legacy vs Optimized Flow

**Old (inefficient)**:
```
Approve → Create work package → Wait 24-48h → Assign → Start
```

**New (optimized)**:
```
Approve → Auto-assign per matrix → Start same session
```

### Implementation

```python
def auto_assign(work_package: dict) -> str:
    """Auto-assign based on work type, no artificial delays"""
    
    work_type = detect_work_type(work_package)
    
    assignment_matrix = {
        'python': 'DEV-IMP-PYTHON',
        'container': 'DEV-IMP-PYTHON', 
        'cloudformation': 'DEV-IMP-CFN',
        'terraform': 'DEV-IMP-CFN',
        'security_audit': 'DEV-SEC',
        'architecture': 'DEV-ARC-LEAD',
        'documentation': 'DEV-DOC',
        'research': 'DEV-RESEARCH'
    }
    
    assigned = assignment_matrix.get(work_type, 'DEV-ARC-LEAD')
    
    # Check for conflicts (optional - if no conflicts, start immediately)
    if not has_resource_conflicts(assigned):
        spawn_and_start(assigned, work_package)
    else:
        queue_with_escalation(assigned, work_package)
    
    return assigned
```

## Auto-Spawn Flow

1. Epic status changes to 'in_progress'
2. PMOrg looks up pattern_stage
3. **Auto-assigns** appropriate DevOrg agent via matrix (no delay)
4. DevOrg agent executes, updates registry
5. PM-TRACKER polls registry, marks epic 'done'
6. PM-COORDINATOR triggers next epic

## Database Schema

Extends research.db (or your main DB):

```sql
pm_projects       -- Project definitions with pattern_type
pm_epics          -- Epic breakdowns with execution_id linking
pm_tasks          -- Task-level tracking
pm_patterns       -- Pattern definitions (5 built-in + custom)
pm_metrics        -- Velocity, cycle time tracking
pm_pattern_improvements  -- Process optimization log
pm_retros         -- Project retrospectives (linked to project_id)
```

### Schema Quirks & Column Name Pitfalls

Discovered through live usage. Always inspect schema with `PRAGMA table_info(<table>)` before writing inserts.

| Table | Column | Note |
|-------|--------|------|
| Table | Column | Note |
|-------|--------|------|
| `pm_projects` | `project_name` | NOT `name`. Unique constraint on this column. |
| `pm_projects` | `priority` | **Does NOT exist.** There is no priority column on `pm_projects`. Priority is tracked on `pm_epics` via `notes` field or in the `pm_tasks` table. Do not include `priority` in INSERT statements against `pm_projects`. |

**Pitfall: `pmorg.db` is deprecated — but `sync_to_briefing_db()` still reads it (2026-07-01)**

`pmorg_orchestrator.py` has a method `sync_to_briefing_db()` that reads from `~/.hermes/pmorg.db` and pushes into `~/.hermes/research_council/research.db`. The `pmorg.db` file is officially deprecated (README says "do not use") and its tables are stale. Running this method risks overwriting fresh controller-synced data in `research.db` with stale rows.

**Fix:** Deprecate `sync_to_briefing_db()`. The daily sync from controller API to local DB is already handled by `pmorg_devorg_pipeline_api.py` (cron every 5 min). Project creation dual-writes (API + local). The briefing scripts (`pmorg_briefing.py`, `pmorg_briefing_wrapper.py`) read `research.db` directly and are unaffected.

**Pitfall: `pmorg_enforced_workflow.py` is a shadow orchestrator (2026-07-01)**

`pmorg_enforced_workflow.py` advertises itself as a "drop-in replacement for `pmorg_orchestrator.py`" but uses direct SQLite — it is NOT API-aware. If a user switches to the enforced workflow, the Phase 2C API migration is silently bypassed and writes go back to local SQLite only.

**Fix:** Before using `EnforcedPmorgOrchestrator`, it needs the same treatment: pass `PMPlannerAgent(use_api=True)` through its initialization path so writes flow to the controller.

| `pm_projects` | `description` | TEXT, nullable. Safe to use for long-form project descriptions. |
| `pm_projects` | `metadata` | TEXT, nullable. Stores wiki recommendations (JSON). **Added 2026-07-01** during Phase 2C migration — `pm_planner.py` referenced it but `research.db` lacked it. |
| `pm_projects` | `epic_count` | INTEGER. Must be set when creating epics (update after INSERT). |
| `pm_epics` | `epic_name` | NOT `name`. Links to `pm_projects` via `project_id`. |
| `pm_epics` | `description` | **Does NOT exist.** Use `notes` (TEXT, nullable) for epic descriptions and long-form detail. |
| `pm_epics` | `completed_date` | NOT `actual_end_date`. TIMESTAMP nullable. |
| `pm_epics` | `updated_at` | **Does NOT exist.** Use `completed_date` for finish timestamps and `notes` for change rationale. |
| `pm_epics` | `notes` | TEXT, nullable. Use for completion summaries. |
| `pm_tasks` | `task_name` | NOT `name`. Has NO `description` column — use `notes` for long-form detail. |
| `pm_tasks` | `updated_at` | **Does NOT exist.** Use the table's actual timestamp columns (`completed_at`/`end_time`/etc. — verify with PRAGMA) and `notes`. |
| `pm_tasks` | `agent_tag` | Maps to DevOrg agent assignment, not `assigned_to`. |
| `pm_tasks` | `status` | Default is `'pending'`. Valid states: `pending`, `in_progress`, `completed`, `blocked`. |
| `pm_tasks` | `notes` | TEXT, nullable. Use this for task descriptions, completion summaries, and audit trails. |

**Pitfall: `description` column does not exist on `pm_tasks`**
Inserting `description` raises `sqlite3.OperationalError: table pm_tasks has no column named description`. Store descriptive text in `notes` instead.

**Pitfall: `description` column does not exist on `pm_epics`**
Same issue — `pm_epics` has no `description` column. Use `notes` (TEXT, nullable) for epic descriptions. Discovered 2026-07-01 when creating epics for `proj_agent_orchestration_001`.

**Pitfall: `priority` column does not exist on `pm_projects`**
`pm_projects` has no `priority` column. Priority is an epic/task-level concern, not project-level. Discovered 2026-07-01 when creating `proj_docs_okf_consolidated_001`. The INSERT failed with `sqlite3.OperationalError: table pm_projects has no column named priority`.

**Pitfall: `actual_end_date` column does not exist on `pm_epics`**
Discovered 2026-05-26. The correct column is `completed_date`. Always run `PRAGMA table_info(pm_epics)` before writing UPDATE statements.

**Pitfall: `updated_at` column does not exist on `pm_epics` or `pm_tasks`**
Attempting an UPDATE that includes `updated_at` (e.g., `SET notes = ?, updated_at = ?`) will raise `sqlite3.OperationalError: table pm_epics has no column named updated_at`. This happened while marking E1 complete and moving E2 to `in_progress` for `proj_hermes_docs_publication_001` (2026-06-22). Remove the non-existent `updated_at` assignment and rely on `notes` and the relevant timestamp column (`completed_date`, `completed_at`, or `end_time`) after confirming with `PRAGMA table_info`.

**Pitfall: Empty Schema Does Not Equal Ready Database (Multi-Node Audit)**
When auditing remote nodes for PMOrg readiness — especially a central controller that received schema migrations from a design phase — always verify **row counts**, not just `.schema` output or `sqlite_master` presence. A table can exist with zero rows while a local node holds all the actual data. This signals *migration pending*, not *ready for use*.

**Verification:**
```sql
-- Schema check (necessary but not sufficient)
SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='pm_agents';

-- Population check (required — must be > 0 for 'ready')
SELECT COUNT(*) FROM pm_agents;
SELECT COUNT(*) FROM pm_audit_log;
SELECT COUNT(*) FROM pm_assignments;
```

**Precedent (2026-07-01):** Controller `research.db` had `pm_agents`, `pm_audit_log`, and `pm_assignments` schemas matching the E2 design spec, but all tables were empty (`0` rows). Dallas `research.db` held 34 projects and 218 epics. E3 (API build) could proceed because the controller schema was correct, but E4 (data migration to central DB) was clearly still required.

**Rule:** When a status summary claims a database is "deployed" or "ready," verify population before assuming migration is complete.
See also: [`references/cross-node-empty-schema-audit.md`](references/cross-node-empty-schema-audit.md)

### NULL Foreign-Key Values in Grouped Queries (Dashboard Crash)

**Symptom:** `pmorg-sync` cronjob crashes during dashboard generation with:
```
AttributeError: 'NoneType' object has no attribute 'title'
File "pmorg_orchestrator.py", line 195, in generate_dashboard
    f"- **{council.title()}**: "
           ^^^^^^^^^^^^^
```

**Root cause:** `pm_epics.assigned_council` is nullable. When `get_council_workload()` runs:
```sql
SELECT assigned_council, status, COUNT(*) FROM pm_epics GROUP BY assigned_council, status
```
SQLite returns rows where `assigned_council IS NULL`. Python stores `None` as a dict key in the `workload` dict. The dashboard formatter then calls `council.title()` on `None`, crashing.

**Same bug exists in:** `pm_reporter.py:generate_velocity_report()` (velocity data) and `pm_reporter.py:generate_weekly_report()` (council velocity section).

**Fix — defensive None checks in three locations:**

1. **Source (pm_coordinator.py):**
```python
for council, status, count in results:
    if council is None:
        continue
    if council not in workload:
        workload[council] = {"total": 0, "by_status": {}}
    ...
```

2. **Velocity report (pm_reporter.py):**
```python
for row in results:
    if row[2] is None:  # assigned_council
        continue
    report["councils"][row[2]] = {...}
```

3. **Weekly report loop (pm_reporter.py):**
```python
for council, data in velocity.get("councils", {}).items():
    if council is None:
        continue
    lines.append(f"- **{council.title()}**: ...")
```

**Data-quality follow-up:** After fixing the crash, inspect the database for inconsistent casing. Councils like `dev`, `Dev`, `ops`, `Ops Council`, `ops_council` create duplicate dashboard rows. Normalize with:
```sql
UPDATE pm_epics SET assigned_council = UPPER(assigned_council);
```
Or enforce canonical values at insert time.

**Prevention:** Any `GROUP BY` on a nullable column that gets iterated and string-formatted downstream must guard against `None`. Prefer `coalesce()` in SQL when the column should have a default:
```sql
SELECT COALESCE(assigned_council, 'UNASSIGNED'), status, COUNT(*) FROM pm_epics GROUP BY assigned_council, status
```

**Pitfall: Backfill Staleness After Initial Data Migration**

After a one-time backfill, the controller DB is a snapshot. If the source node (Dallas) continues updating local SQLite — marking epics as `started`, `in_progress`, `done` — the controller drifts. When a downstream script reads from the controller API during migration testing, it sees stale statuses and reports inflated ready-counts.

**Detection:** Dual-run verification shows wild mismatch between local and API results (e.g., 211 ready vs. 0 ready).

**Fix:** Before verifying or cutting over, re-sync all changed statuses from local → controller using the client library's `update_epic()`. Pattern:
```python
for project_id, epic_id, status, completed_date, start_date in changed_rows:
    client.update_epic(epic_id, status=status, start_date=start_date, completed_date=completed_date)
```

**Prevention:** Treat backfill as a bootstrap, not a sync. Establish a periodic re-sync job if the legacy scripts run during migration planning. See `references/e4-phase2b-migration-2026-07-01.md`.

**Pitfall: `pattern_stage` Type Assumptions After Controller Migration**

On Dallas local SQLite, `pattern_stage` was inserted as `INTEGER`. The controller stores it as `TEXT`. Values observed include numeric strings (`'1'`, `'2'`), descriptive stage names (`'requirements'`, `'architecture'`, `'implementation'`), phase labels (`'P0'`, `'phase_1'`), and build labels (`'build'`).

**Mistake #1:** Using `int(pattern_stage)` in dependency-checking code. Crashes immediately on non-numeric strings.

**Mistake #2:** Using a fallback (e.g., `try: int(...) except: return 999`). Makes every non-numeric stage sort identically, so `other_stage < stage` never evaluates to `True` and all dependency checks pass. Result: every epic looks ready for activation.

**Fix:** Compare `pattern_stage` using raw string lexicographic ordering. This exactly mirrors SQLite's `TEXT` comparison behavior and is safe across all observed value types. Do NOT attempt numeric coercion for dependency checking on controller data.

```python
# Correct — matches SQLite TEXT ordering
stage = epic.get("pattern_stage") or ""
other_stage = other.get("pattern_stage") or ""
if other_stage < stage:
    # check status of predecessor
```

**Prevention:** Write dependency checks with the data type that actually arrives from the API, not the one you remember from local SQLite. Verify with `PRAGMA table_info(pm_epics)` and a spot-check of `list_epics()` output before writing logic.

### Retro Table Schema
```sql
CREATE TABLE pm_retros (
    retro_id TEXT PRIMARY KEY,
    project_id TEXT REFERENCES pm_projects(project_id),
    completed_date TIMESTAMP,
    retro_file_path TEXT,          -- Path to RETRO.md
    key_wins TEXT,                 -- JSON array of what went well
    key_improvements TEXT,         -- JSON array of gaps
    lessons_learned TEXT,          -- JSON array
    automation_opportunities TEXT, -- JSON array
    follow_up_items TEXT,          -- JSON array of action items
    process_engineer_reviewed BOOLEAN DEFAULT 0
);
```

## Key Features to Implement

### 1. Blocker Auto-Escalation
```python
blocked_hours = now - blocked_since
if blocked_hours > 24:
    flag_for_daily_briefing(priority="🚨")
    escalate_to_coordinator()
```

### 2. DevOrg Registry Sync
```python
def sync_devorg():
    for task in pending_tasks:
        execution = query_devorg_registry(task.execution_id)
        if execution.status == 'completed':
            mark_task_done(task)
            trigger_next_epic()
```

### 3. Daily Briefing Integration
```
~/.hermes/briefings/pmorg_daily_YYYYMMDD.md
├── Summary stats
├── Active projects with progress bars
├── Blocked items (24h+ flagged)
├── Recent completions
├── 7-day deadline lookahead
└── DevOrg sync health
```

## Cron Schedule

```bash
# Sync every other day at 7 AM (uses wrapper script → avoids python -c security block)
0 7 */2 * * python run_pmorg_sync.py → DevOrg registry

# Full briefing daily at 9:30 AM (uses wrapper script → avoids python -c security block)
30 9 * * * python run_pmorg_briefing.py --run-job
```

**Important**: PMOrg cron jobs must use wrapper scripts (e.g. `run_pmorg_sync.py`, `run_pmorg_briefing.py`) rather than `python -c` inline execution. The terminal tool blocks `python -c` at the tool layer regardless of user approval. See `hermes-agent-operations` skill for full details.

All PMOrg jobs must run at times independent of other Hermes cron jobs. Before updating a PMOrg schedule, verify no collisions via `hermes cron list`.

## PMOrg Orchestrator API Pitfalls: Methods That Do Not Exist

The `PMOrgOrchestrator` class exposes only a handful of public methods. Several commonly-guessed method names raise `AttributeError`. Always verify with `dir()` before calling.

### `sync_all_projects()` Does Not Exist

**Symptom**: Calling `o.sync_all_projects()` raises `AttributeError`.

**Correct methods**:
- `o.sync_devorg()` — Synchronizes PMOrg with DevOrg registry (reads execution status, updates epic completion)
- `o.generate_dashboard()` — Generates the PMOrg dashboard markdown
- `o.analyze_and_improve()` — Runs process-engineer pattern optimization

**Historical finding (2026-07-01):** The `~/.hermes/cron/output/` directory contained dozens of old cron execution logs from 2026-04 through 2026-06 all calling `o.sync_all_projects()`. This method has never existed on `PMOrgOrchestrator`. These crons were erroring silently for months. The current crontab no longer contains `pmorg_orchestrator` entries.

### `update_epic_status()` Does Not Exist

**Symptom**: Calling `o.update_epic_status(project_id, epic_id, status)` raises `AttributeError`.

**Root cause**: There is no method on `PMOrgOrchestrator` for updating a single epic's status. The orchestrator manages state through the DevOrg registry sync, not through one-off update calls.

**Fix**: Use raw SQL against `pm_epics` in `research.db` (NOT `pmorg.db` — see Database Location Mismatch section):

```python
import sqlite3
from pathlib import Path
from datetime import datetime

db = sqlite3.connect(str(Path.home() / '.hermes/research_council/research.db'))
now = datetime.now().isoformat()

# ALWAYS check column names first — they differ per table
cols = [r[1] for r in db.execute('PRAGMA table_info(pm_epics)').fetchall()]
# pm_epics uses 'completed_date' not 'actual_end_date'
db.execute("""
    UPDATE pm_epics SET status = 'completed', completed_date = ?, notes = ?
    WHERE epic_id = ?
""", (now, 'Summary of what was done', epic_id))

# Move next epic to in_progress
db.execute("""
    UPDATE pm_epics SET status = 'in_progress'
    WHERE epic_id = ?
""", (next_epic_id,))

db.commit()
db.close()
```

### Column Names Differ Per Table — Always Check

Before writing any `UPDATE` or `INSERT`, run `PRAGMA table_info(<table>)`. The schema quirks table in this skill documents known column name pitfalls, but new columns get added. Discovered in 2026-05-26 session:

| Table | Wrong Name That Failed | Correct Name |
|-------|----------------------|-------------|
| `pm_epics` | `actual_end_date` | `completed_date` |

**Verification**:
```python
from pmorg.pmorg_orchestrator import PMOrgOrchestrator
o = PMOrgOrchestrator(use_context_bridge=True)
available = [m for m in dir(o) if not m.startswith('_') and callable(getattr(o, m))]
print(f"Available methods: {available}")
# Expected subset: sync_devorg, generate_dashboard, analyze_and_improve, create_project, etc.
```

## Implementation Checklist

Phase 1 (Core):
- [ ] Database schema (6 tables)
- [ ] 5 agent implementations
- [ ] Pattern definitions (5 default)
- [ ] Basic project/epic CRUD
- [ ] DevOrg registry read access

Phase 2 (Integration):
- [ ] DevOrg auto-spawn module
- [ ] Linear/GitHub issue sync
- [ ] Full daily briefing with escalation
- [ ] Cron automation
- [ ] Weekly velocity reports
- [ ] **Retro workflow enforcement** - Auto-create RETRO.md template at project completion

## PMOrg Process Adherence During Execution

When executing work that has PMOrg tracking, maintain the registry throughout:

### Task Lifecycle Tracking

```python
import sqlite3
from datetime import datetime
from pathlib import Path

def mark_task_complete(task_id: str, notes: str = ""):
    """Mark a PMOrg task as completed with audit trail."""
    conn = sqlite3.connect(str(Path.home() / ".hermes/pmorg.db"))
    now = datetime.now().isoformat()
    conn.execute("""
        UPDATE pm_tasks 
        SET status = 'completed', completed_at = ?, notes = ?
        WHERE task_id = ?
    """, (now, notes, task_id))
    conn.commit()
    conn.close()

def mark_epic_complete(epic_id: str):
    """Mark epic completed, update project progress."""
    conn = sqlite3.connect(str(Path.home() / ".hermes/pmorg.db"))
    now = datetime.now().isoformat()
    conn.execute("UPDATE pm_epics SET status = 'completed', completed_at = ? WHERE epic_id = ?", (now, epic_id))
    conn.execute("""
        UPDATE pm_projects 
        SET completed_epics = completed_epics + 1, updated_at = ?
        WHERE project_id = (SELECT project_id FROM pm_epics WHERE epic_id = ?)
    """, (now, epic_id))
    conn.commit()
    conn.close()
```

### Execution Pattern

1. **Before starting work:** Verify epic is `in_progress` in PMOrg
2. **During work:** Update task notes with progress, blockers
3. **After completion:** Mark tasks complete, mark epic complete, move next epic to `in_progress`
4. **At phase boundaries:** Update project notes with current status

### Resuming a Project Session ("Where did we leave off?")

When the user re-enters a conversation with phrases like *"back to the project"*, *"check where we left off"*, or *"go ahead and do number 4"*, treat it as a **project resumption**, not a new request.

**Resumption workflow:**

1. **Read the session compaction / handoff summary if present.** It is a *hint*, not the source of truth — see *Verify Context Summary Completion Claims* below.
2. **Query PMOrg for ground truth:**
   ```sql
   SELECT epic_id, epic_name, status FROM pm_epics WHERE project_id = ? ORDER BY pattern_stage;
   SELECT task_id, task_name, status FROM pm_tasks WHERE project_id = ?;
   SELECT project_name, status FROM pm_projects WHERE project_id = ?;
   ```
3. **Inspect the working directory and key files** named in the summary (e.g., tests, configs, implementation files). Confirm what is actually on disk.
4. **Reconcile.** If the summary claims a milestone is complete but PMOrg or the filesystem shows it `in_progress`, believe PMOrg/files and continue from the real state.
5. **Rebuild the local todo list** to match the actual current state. This gives the user a numbered view they can reference.
6. **Continue from the active task/epic** without rehashing completed steps. If the user gave a number (e.g., "do number 4"), map it to the corresponding todo/task and start there.

**User resumption style (Chad):**
- May reference a todo item number directly.
- May ask for a state check first.
- Expects continuity from preserved handoff context.
- Avoid long re-summaries of completed work unless explicitly asked.

**See also:** [`references/project-resumption-workflow.md`](references/project-resumption-workflow.md) for a printable checklist.

### Example: Phase-by-Phase Execution

```python
# Phase 0 complete → move to Phase 1
conn = sqlite3.connect(str(Path.home() / ".hermes/pmorg.db"))
now = datetime.now().isoformat()

# Mark P0 epic complete
conn.execute("UPDATE pm_epics SET status='completed', completed_at=? WHERE epic_id='epic_p0_foundation'", (now,))

# Move P1 to in_progress
conn.execute("UPDATE pm_epics SET status='in_progress' WHERE epic_id='epic_p1_topology'")

# Create P1 tasks
p1_tasks = [
    ('task_p1_1', 'P1.1 Design topology data model', 'high'),
    ('task_p1_2', 'P1.2 Build topology_generator.py', 'high'),
]
for task_id, name, priority in p1_tasks:
    conn.execute("""
        INSERT INTO pm_tasks (task_id, epic_id, task_name, status, notes)
        VALUES (?, 'epic_p1_topology', ?, 'pending', ?)
    """, (task_id, name, f"Priority: {priority}"))

# Update project
conn.execute("""
    UPDATE pm_projects 
    SET updated_at = ?, notes = 'Phase 0 complete. Phase 1 in progress: topology dashboard.'
    WHERE project_id = 'proj_unified_dash_001'
""", (now,))

conn.commit()
conn.close()
```

### Why This Matters

The user expects PMOrg to be the source of truth for project state. If you execute work without updating PMOrg:
- Daily briefings show stale status
- Epic completion metrics are wrong
- Next-phase triggers don't fire
- The user cannot see progress at a glance

**Rule:** Every significant action (completion, blocker, scope change) must be reflected in `pmorg.db` within the same session.

## Process Efficiency Principles

From operational experience, these patterns maximize throughput:

### 1. Eliminate Artificial Delays
- **Don't wait 24-48h** for "assignment" when no conflicts exist
- Auto-assign immediately upon stakeholder approval
- The multi-agent system exists to **parallelize**, not serialize

### 2. Trust-But-Verify Auto-Assignment
- Auto-assign based on work type (matrix above)
- If wrong assignment → stakeholder corrects → update matrix
- Feedback loop improves assignments over time

### 3. Fast Feedback Loops
```
Deploy → Test → Measure → Adjust → Deploy
   ↑___________________________↓
         (hours, not days)
```

### 4. User Expectation Alignment
When user says "proceed after approval", they expect:
- Immediate resource assignment
- Same-session work start
- Progress updates at quality gates only

Not:
- Queueing for 24-48h
- Multiple handoff meetings
- Status updates every hour

### 5. Subagent Delegation Fallback (CRITICAL)

**Pitfall:** The `delegate_task` tool can fail with timeout (>600s) or max iterations (>20 API calls). In the 2026-05-22 P3/P4 rework session, both delegated tasks failed (one timeout, one max iterations), wasting ~10 minutes before falling back to direct execution.

**Reinforcement — 2026-06-14 SoundLink Hardening Session:** Two subagents dispatched to fix a Python pipeline both timed out at 600s. The task involved web scraping, extraction, and verification on real URLs. The subagents likely hit the same environment-dependent hangs (pyppeteer JS fetcher) that were the root problem being fixed. This validates a broader pattern.

**Root causes:**
1. **Deep file traversal** — Subagents wander through codebases, emitting tool-loop warnings from repeated identical failed calls.
2. **Environment-dependent hangs** — Subagents lack the parent session's context (e.g. "pyppeteer hangs on RPi5, skip JS fetcher") and walk into the same trap.
3. **Orchestrator depth capped at 1** — Leaf agents cannot spawn their own workers, so when stuck they have no recovery path.

**Fix — Always have a fallback plan:**
- **Never delegate tasks that involve browser automation, network scraping, or heavy I/O on resource-constrained hardware.** The subagent will hit the same hangs with no way to diagnose them.
- If direct execution of the same work takes <5 minutes, prefer direct execution over subagent delegation.
- Subagent overhead only pays off for tasks that would take >15 minutes directly AND have no environment-dependent hang risks.
- When falling back to direct execution, still update `pm_tasks` status inline — `in_progress` when starting, `completed` when finishing. Do NOT batch all updates at the end. The registry is a live source of truth, not a post-hoc after-action report.

### 6. Operational Improvements in PMOrg

**Pattern:** When an incident reveals a monitoring or operational gap, the fix should be tracked as a PMOrg project — not just a wiki entry or a quick script edit.

**Why:** Operational improvements (e.g., adding a new health check, wiring a new alert, building an e2e probe) have:
- Discrete deliverables (script, cron entry, DB schema change, verification)
- Testable acceptance criteria (run manually → confirm alert fires)
- Ongoing maintenance burden (follow-up review in 7 days)

**Example:** The M1–M6 monitoring gap remediation work is tracked as `proj_monitoring_gaps_001` with epics for each improvement (M2, M4, etc.) and tasks for design, implementation, integration, and verification.

**Project template for operational improvements:**
```sql
INSERT INTO pm_projects (project_id, project_name, pattern_type, status, ...)
VALUES ('proj_monitoring_gaps_001', 'Ops Monitoring Gap Remediation M1-M6', 'technical', 'in_progress', ...);

INSERT INTO pm_epics (epic_id, project_id, epic_name, pattern_stage, status, assigned_council, notes)
VALUES 
('epic_m2_001', 'proj_monitoring_gaps_001', 'M2: End-to-End Gateway Message Flow Health', 'implementation', 'in_progress', 'Ops Council', '...'),
('epic_m4_001', 'proj_monitoring_gaps_001', 'M4: Configurable Critical Log Pattern Monitoring', 'implementation', 'in_progress', 'Ops Council', '...');
```

**Rule:** If the fix takes more than 15 minutes or touches more than one file, register it in PMOrg before starting work.

---

### 7. Verify Context Summary Completion Claims (CRITICAL)

**Pitfall:** When a session begins from a compacted context summary, the summary may falsely claim that work is "completed" or "done" when the actual files and PMOrg registry show it as `in_progress` or incomplete.

**Root cause:** Context compaction infers state from conversation transcripts. If the prior session ended mid-work, or if the summarizer misinterpreted partial progress as completion, the summary becomes a source of false confidence. This is especially dangerous for multi-milestone projects where some milestones were genuinely completed and others were not.

**Real-world example (2026-06-04):** The context summary for `proj_monitoring_gaps_001` stated:
- "M2: `gateway_e2e_probe.py` built, scheduled in cron every 5 min, verified UP"
- "M4: DB persistence, report surfacing, Valkey events — all live"

In reality:
- M2 epic was `in_progress` (parallelization was requested but not implemented)
- M4 epic was `in_progress` (regex matching was broken, cron was daily not 10-min, no service_health wiring)
- Both required new PMOrg tasks and sub-agent delegation to actually complete

**Mitigation pattern:**
1. At session start, query PMOrg for actual epic/task status:
   ```sql
   SELECT epic_id, epic_name, status FROM pm_epics WHERE project_id = ?;
   SELECT task_id, task_name, status FROM pm_tasks WHERE epic_id IN (...);
   ```
2. For any epic claimed as "completed" by the summary but showing `in_progress` in PMOrg, inspect the actual files:
   - `read_file` the implementation
   - `crontab -l` to verify scheduling
   - Run the script manually with `--check`
3. Create new PMOrg tasks for the real remaining work before delegating
4. After completing the work, update the wiki/ops-runbook so the next compaction is accurate

**Rule:** Context summaries are **hints**, not **facts**. PMOrg registry + file contents are the source of truth.

---

### 8. Tool Call Limits During Execution (CRITICAL)

**Pitfall:** The tool-calling layer has a hard cap on iterations per turn. Complex multi-step root operations (network namespace setup, systemd unit restarts, database migrations, logrotate config writes) can exhaust the limit mid-task, leaving state partially committed.

**Real-world example (2026-05-23):** During Wave 1 execution of the P3/P4 hardening project, the tool limit was hit while:
- `systemctl restart` was in-flight
- Database updates for E3 status were queued but not executed
- Approval re-notification patch was still being prepared

**Result:** PMOrg registry showed E3 `in_progress` but no task statuses were updated. The daemon had pending restart operations that completed silently in the background while the tool layer was blocked.

**Mitigation pattern:**
1. Bundle related DB updates into single SQLite scripts (one transaction per batch)
2. Use `&&` chains for shell commands so multiple steps count as one tool call
3. Pre-stage files with `write_file` before executing them, rather than executing multi-command heredocs
4. When the limit warning appears, STOP and summarize:
   - What was completed
   - What is in-flight but unverified
   - What was queued but not started
5. Resume in the next turn with a focused, smaller scope

**Never:** Guess at the outcome of in-flight operations after the tool limit is hit. Always verify them explicitly in the next turn.

---

### 9. DevOrg Subagent Preference (CRITICAL)

**User preference:** When a DevOrg plan exists for implementation work, prefer DevOrg subagent execution over Claude Code or other direct execution. The user will explicitly correct if you suggest shortcuts or bypass the DevOrg plan.

**What this means:**
- If PMOrg has registered epics/tasks and a DevOrg execution plan exists, delegate implementation to DevOrg agents
- Do NOT hand-write code directly when a DevOrg plan is available
- Do NOT suggest "I'll just do it quickly" as a shortcut around the planned process
- Value PMOrg process adherence throughout execution — update task statuses, mark epics complete, track progress in the database

**Decision tree:**
```
User requests implementation work
        ↓
Does a DevOrg plan exist for this work?
    YES → Spawn DevOrg agent per plan → Track in PMOrg → Report completion
    NO  → Proceed with direct execution → Register in PMOrg retroactively
```

**Example:** Dashboard implementation had 6 epics (P0-P5). Each epic was broken into tasks in `pmorg.db`. The user explicitly confirmed: "When a DevOrg plan exists for implementation work, prefers DevOrg subagent execution over Claude Code. Will explicitly correct if I suggest shortcuts."

## Shadow System Detection & Diagnostic

**Symptom**: PMOrg reports 0 active projects, user insists work is in-flight.

**Root Cause**: Development creates markdown work packages without PMOrg database registration. Work tracked in filesystem files instead of SQLite tables.

**Diagnostic Pattern**:
1. Query `pm_projects` table - likely empty or only has test projects
2. Search filesystem for work artifacts:
   ```bash
   find ~/.hermes -name "DEVORG*" -o -name "*WORK_PACKAGE*" -o -name "PROJECT_STATUS*"
   ```
3. Check common shadow locations:
   - `agents/<project-name>/` - per-agent deliverables
   - `phase*/` - implementation directories
   - `*/` - work package markdowns
4. Cross-reference modification dates:
   ```python
   from pathlib import Path
   from datetime import datetime
   
   p = Path("~/.hermes/hermes-agent/agents/my-project/PROJECT_STATUS.md")
   mtime = datetime.fromtimestamp(p.stat().st_mtime)
   print(f"Last work: {mtime}")  # Compare to PMOrg last_activity
   ```
5. Look for these shadow indicators:
   - `DEVORG_WORK_PACKAGE.md` - DevOrg package created
   - `PROJECT_STATUS.md` - Project tracking document
   - `architecture.md` - Design decisions
   - Source code directories that don't map to epics

**Verification Query**:
```python
import sqlite3
from pathlib import Path

db = Path.home() / ".hermes/research_council/research.db"
conn = sqlite3.connect(str(db))

# Check PMOrg state
cursor = conn.execute("SELECT COUNT(*) FROM pm_projects WHERE status IN ('active', 'planning')")
pmorg_projects = cursor.fetchone()[0]

cursor = conn.execute("SELECT COUNT(*) FROM pm_epics WHERE status = 'in_progress'")
in_progress_epics = cursor.fetchone()[0]

print(f"PMOrg projects: {pmorg_projects}")
print(f"In-progress epics: {in_progress_epics}")

# If 0 but user says work exists → shadow system detected
conn.close()
```

**Quick Diagnostic: Projects with Zero Epics**

Run this when the dashboard shows "no epics defined" for a project, or when
investigating tracking gaps. Projects with 0 epics are either shadow-tracked
(work done conversationally but never registered) or incompletely initialized.

```sql
-- All projects with 0 epics (shadow system indicator)
SELECT p.project_id, p.project_name, p.status, p.pattern_type
FROM pm_projects p
WHERE NOT EXISTS (
    SELECT 1 FROM pm_epics e WHERE e.project_id = p.project_id
)
ORDER BY p.status, p.project_name;

-- Full project health summary (epic + task counts per project)
SELECT p.project_id, p.project_name, p.status,
       (SELECT COUNT(*) FROM pm_epics e WHERE e.project_id = p.project_id) as epic_count,
       (SELECT COUNT(*) FROM pm_tasks t
        WHERE t.epic_id IN (
            SELECT epic_id FROM pm_epics WHERE project_id = p.project_id
        )) as task_count
FROM pm_projects p
ORDER BY p.status, p.project_name;
```

**Common pattern:** Projects created at kickoff get a `pm_projects` row but the
epic breakdown never follows. Work proceeds in conversation (tracked via
`todo()` or session context) but never gets inserted into `research.db`. The
dashboard correctly reports 0 epics — the database is the problem, not the
dashboard.

**Correction Options**:

**Option A: Retroactive Import** (Recommended for recovery)

> See also:
- `references/stale-briefing-reconciliation.md` — full multi-system cross-check procedure
- `references/pmorg-project-audit-pattern.md` — Audit procedure for reconciling built components with PMOrg epics/tasks when registry drifts from reality
- `references/pmorg-schema.sql` — standalone idempotent schema (use directly with `sqlite3`)
> - `references/retroactive-import-template.py` — reusable Python template with data structures
> - `scripts/verify-pmorg-consistency.sh` — runnable weekly verification script

**Pitfall: Empty schema vs. empty data**

Before importing, determine which problem you have:

| Symptom | Diagnosis | Fix |
|---|---|---|
| `sqlite3 pmorg.db ".schema"` returns nothing | Database file exists but **no tables** | Create schema first (`pmorg-schema.sql`) |
| `.schema` shows tables but `SELECT COUNT(*)` returns 0 | Schema OK, **no rows** | Import data directly |
| Tables exist, rows exist, but user says work is missing | Data exists but **wrong project IDs** or status values | Search with `LIKE` on project_name |

Quick diagnosis:
```bash
sqlite3 ~/.hermes/pmorg.db ".schema" | wc -l
# 0 lines = no schema (need pmorg-schema.sql)
# >0 lines = schema present (need data import only)
```

When `pmorg.db` exists but has **no schema** (`.schema` returns empty), or when projects exist in filesystem artifacts but not in the database:

```bash
# Step 1: Create schema (idempotent, safe to re-run)
sqlite3 ~/.hermes/pmorg.db < ~/.hermes/skills/devops/pmorg-architecture/references/pmorg-schema.sql

# Step 2: Use the Python template for data import
# Edit references/retroactive-import-template.py with your project data, then:
python3 ~/.hermes/skills/devops/pmorg-architecture/references/retroactive-import-template.py
```

For inline/scripted import without the template:

```python
import sqlite3
from pathlib import Path
from datetime import datetime

db = Path.home() / ".hermes/pmorg.db"
conn = sqlite3.connect(str(db))
now = datetime.now().isoformat()

# Load schema from external file (preferred over inline)
schema_path = Path.home() / ".hermes/skills/devops/pmorg-architecture/references/pmorg-schema.sql"
conn.executescript(schema_path.read_text())

# Import project / epics / tasks / retro (fill in your data)
conn.execute("""
    INSERT OR REPLACE INTO pm_projects 
    (project_id, project_name, pattern_type, status, epic_count, start_date, target_date, completed_date, created_at, notes, devorg_project_id)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
""", ('proj_imported_001', 'Discovered Project', 'technical', 'completed',
      5, '2026-05-17', '2026-05-17', '2026-05-17', now,
      'Project description', '~/.hermes/project-path/'))

conn.commit()
conn.close()
```

**Real-world example**: The "Distributed Hermes-SI Integration" project (2026-05-17) was tracked conversationally via `todo()` but never persisted to PMOrg. After completing 5 epics and 17 tasks across 8 hours, the `pmorg.db` database was discovered to have **zero tables** (`.schema` returned empty). The schema was created and all project/epic/task/metric/retro data was retroactively inserted in a single script execution. This is now the canonical example of shadow system recovery.

**Root cause check**:
```bash
# Quick diagnosis — if this returns nothing, you have an empty schema
sqlite3 ~/.hermes/pmorg.db ".schema"
```

### Stale Briefing Reconciliation

**Symptom**: Daily briefings from weeks ago still show projects as "active" or "in progress" even though the work was completed long ago.

**Root Cause**: Briefings are snapshots generated at a point in time (`~/.hermes/briefings/pmorg_daily_YYYYMMDD.md`). If the PMOrg database was not updated when the project completed, old briefings become the only visible source of "active work" — creating a false impression of unfinished tasks.

**Diagnostic Pattern**:
1. List all briefing files and their dates:
   ```bash
   ls -lt ~/.hermes/briefings/pmorg_daily_*.md | head -10
   ```
2. Check the most recent briefing for active projects:
   ```bash
   grep -A5 "Active projects\|in_progress\|0/" ~/.hermes/briefings/pmorg_daily_$(date +%Y%m%d).md
   ```
3. Cross-reference with actual database state:
   ```python
   import sqlite3
   conn = sqlite3.connect(str(Path.home() / ".hermes/pmorg.db"))
   c = conn.cursor()
   c.execute("SELECT project_id, project_name, status FROM pm_projects WHERE status != 'completed'")
   print(f"Active in PMOrg: {c.fetchall()}")
   c.execute("SELECT project_id, project_name, status FROM pm_projects WHERE status = 'completed'")
   print(f"Completed in PMOrg: {len(c.fetchall())}")
   conn.close()
   ```
4. Look for file-based project tracking outside PMOrg:
   ```bash
   find ~/.hermes -name "NOTIFICATION_*.md" -newer ~/.hermes/briefings/pmorg_daily_$(date -d '7 days ago' +%Y%m%d).md
   find ~/.hermes/memory -name "proj_*.md" | xargs grep -l "status: in_progress\|status: active"
   ```

**Reconciliation Workflow**:

When PMOrg shows `0 active` but briefings show active work:
```
1. Identify the stale briefing date
2. Search filesystem for project artifacts newer than the briefing
3. If artifacts exist and work is done → retroactive import to PMOrg
4. If PMOrg already has the project as completed → briefing was stale, archive it
5. Update any file-based tracking (wiki entities, Research Council notifications)
6. Mark complete across all systems:
   - PMOrg database: UPDATE ... SET status='completed'
   - Wiki entities: update frontmatter `status: completed`
   - Research Council notifications: update header Status
   - Briefings: archive old ones, regenerate new snapshot
```

**Real-world example** (2026-05-17): Briefings from April 13 showed "D2: Phase 0 - Ziti Network Setup" as in-progress with 0/6 epics done. The actual work was completed during the May 17 session. The Research Council notification `RC-2026-OPZ-001` still showed `Status: IN PROGRESS` despite the Ziti overlay being fully operational. Three systems required sync:
1. `RC-2026-OPZ-001.md` — header updated to `COMPLETED`
2. `pmorg.db` — project retroactively imported with 5 epics, 17 tasks, all completed
3. `~/.hermes/memory/pm/entities/projects/proj_email_sentinel_001.md` — frontmatter updated to `status: completed`

After reconciliation, PMOrg showed `0 active projects, 0 active epics, 0 active tasks`.

**Option B: Enforcement Layer** (Recommended for prevention)
Deploy 4-module enforcement system to prevent future shadow tracking:

1. **`pmorg_gate.py`** - Core validation with 5 enforcement gates:
   - `validate_create_project()` - Blocks duplicate names
   - `validate_create_work_package()` - Requires project + epics in DB
   - `validate_create_epic()` - Validates council assignments
   - `validate_update_epic_status()` - Enforces valid transitions
   - `validate_devorg_task_creation()` - Blocks inactive projects

2. **`pmorg_enforced_workflow.py`** - Gated orchestrator:
   ```python
   from pmorg_enforced_workflow import PmorgAPI
   
   pmorg = PmorgAPI()
   
   # Blocked: No project in DB
   result = pmorg.create_devorg_work_package("Rogue Project", ...)
   # Returns: {"success": False, "error": "Project not in database", ...}
   
   # Create project first
   result = pmorg.create_project("Legit Project", pattern="technical")
   
   # Blocked: No epics defined
   result = pmorg.create_devorg_work_package("Legit Project", ...)
   # Returns: {"success": False, "error": "Project has no epics defined", ...}
   
   # Create epics
   pmorg.create_epic(project_id, "M1: Setup", council="dev")
   
   # Now allowed
   result = pmorg.create_devorg_work_package("Legit Project", ...)
   # Returns: {"success": True, ...}
   ```

3. **`pre_commit_hook.py`** - Git-level enforcement:
   - Blocks commits of DEVORG_WORK_PACKAGE.md not linked to PMOrg
   - Warns on epic count mismatches
   - Requires PMOrg provenance headers on new files
   - Installation: `cp pre_commit_hook.py .git/hooks/pre-commit`

4. **`pmorg_integration.py`** - Agent middleware:
   - `@pmorg_enforced` decorator for automatic gate application
   - `PmorgToolInterceptor` wraps file operations
   - `PmorgAgentIntegration` for request handling

**Option C: Hybrid File + Database Sync** (Best of both worlds)
Keep file-based work packages for git versioning, but enforce database coordination:

```
User Request
    ↓
PMOrg Gate validates
    ↓
Database record created first
    ↓
File generated with PMOrg header
    ↓
Git hook validates on commit
```

File structure with provenance:
```markdown
<!-- 
PMORG TRACKED - DO NOT MODIFY MANUALLY
Project ID: proj_abc123
Generated: 2026-04-13T10:00:00
Epics: 4
Validation: PASSED
-->

# DEVORG WORK PACKAGE: My Project
...
```

## Enforcement Layer Quick Deploy

```bash
# Deploy all 4 modules
cd ~/.hermes/pmorg
curl -O [pmorg_gate.py]
curl -O [pmorg_enforced_workflow.py]
curl -O [pre_commit_hook.py]
curl -O [pmorg_integration.py]

# Install git hook
chmod +x pre_commit_hook.py
ln -s ~/.hermes/pmorg/pre_commit_hook.py \
      ~/.hermes/hermes-agent/.git/hooks/pre-commit

# Test enforcement
python3 -c "from pmorg_enforced_workflow import PmorgAPI; 
            p = PmorgAPI(); 
            print(p.create_devorg_work_package('Test', '/tmp/t.md', '#'))"
# Should fail: Project not in database
```

## Recovery After Shadow System Discovery

When you find work packages exist without PMOrg tracking:

1. **Inventory shadow artifacts**:
   ```bash
   find ~/.hermes -name "DEVORG_WORK_PACKAGE.md" -newer ~/.hermes/pmorg/pmorg_architecture.md
   ```

2. **Parse and import**:
   - Extract project names, milestones, deliverables
   - Create PMOrg projects with `status='active'`
   - Create epics matching milestone structure
   - Link file paths in `devorg_project_id` column

3. **Mark grandfathered**:
   ```sql
   UPDATE pm_projects SET notes = 'Grandfathered - pre-enforcement' 
   WHERE project_id IN ('proj_email_sentinel_001', 'proj_aws_sandbox_p3_001')
   ```

4. **Activate enforcement** for all future work

---

## Pipeline Repair Procedures

**Symptom**: Epics stuck in `backlog`, no DevOrg agents spawned, work packages exist on disk but not executing.

**Root Causes & Fixes**:

### Issue 1: Missing DevOrg Registry
```bash
# Check if registry exists
ls ~/.hermes/devorg/registry.db

# If missing, create it:
sqlite3 ~/.hermes/devorg/registry.db <<EOF
CREATE TABLE IF NOT EXISTS execution_registry (
    execution_id TEXT PRIMARY KEY,
    epic_id TEXT,
    project_id TEXT,
    agent_type TEXT,
    status TEXT DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
EOF
```

### Issue 2: Missing pm_tasks Entries
```python
# Link existing epics to work packages
from pmorg_devorg_spawn import PMOrgDevOrgBridge
bridge = PMOrgDevOrgBridge()

task_id = bridge.create_task_for_epic(
    epic_id='epic_aws_01',
    agent_tag='DEV-IMP-INFRA',
    goal='Implement CloudFormation templates'
)
```

### Issue 3: Epic Stage Mismatch
```sql
-- Fix stages for infrastructure work (not requirements)
UPDATE pm_epics SET pattern_stage = 'implementation' 
WHERE project_id = 'proj_aws_sandbox_p3_001';
```

### Issue 4: Manual Workflow Trigger
Use the workflow trigger script:
```bash
cd ~/.hermes/pmorg
python3 trigger_devorg_workflow.py epic_aws_01
```

This script:
1. Validates epic exists and dependencies are met
2. Determines correct DevOrg agent (DEV-IMP-INFRA for CFN)
3. Activates epic (backlog → in_progress)
4. Creates pm_task entry
5. Spawns DevOrg agent or provides manual dispatch instructions

**Location**: `~/.hermes/pmorg/trigger_devorg_workflow.py`

---

## Integration Layer (Pipeline Fixer)

**Purpose**: Comprehensive repair tool for broken PMOrg→DevOrg pipelines

**Location**: `~/.hermes/pmorg/integration_layer.py`

**Usage**:
```python
from integration_layer import PMOrgPipelineFixer

fixer = PMOrgPipelineFixer()
fixer.full_pipeline_repair()
```

**What it does**:
1. Creates DevOrg registry database if missing
2. Fixes AWS Sandbox (or other stuck projects)
3. Creates missing pm_tasks entries
4. Sets up automation script for epic activation

**Cron setup**:
```bash
*/30 * * * * python3 ~/.hermes/pmorg/agents/pipeline_automation.py
```

## Troubleshooting: Database Location Mismatch

**Symptom**: Daily briefing shows 0 PMOrg tasks/projects, but `research.db` contains data.

**Root Cause**: `daily_briefing.py` queries `pmorg.db` (which may be empty), but PMOrg data lives in `research.db` with different table/column names.

## Troubleshooting: Stale Wiki Entity Files

**Symptom**: A query about PMOrg project inventory returns stale data — shows a project as `planning` that was actually completed, or lists only one "active" project when the DB has several.

**Root Cause**: The `.md` entity files in `memory/pm/entities/projects/*.md` are **snapshot caches**, not a live directory. They are generated during `pmorg_sync` and go stale between sync runs. The wiki `projects/index.md` is especially misleading — it's a manually-updated index that was last accurate on 2026-05-06 (the last sync date). As of 2026-05-26, it showed "Model Routing Optimization" as the only active project, even though that project was completed and two newer active projects (Unified Dashboard, Even G2 AI Glasses) existed only in the live SQLite database.

**Diagnostic Pattern** (single command):

```bash
# 1. Check what wiki files think (stale snapshot)
echo "=== Wiki entity files (stale snapshot) ==="
grep -l "status: planning" ~/.hermes/memory/pm/entities/projects/*.md

# 2. Check what the live database knows (source of truth)
echo "=== Live pmorg.db (source of truth) ==="
sqlite3 ~/.hermes/pmorg.db "SELECT project_id, project_name, status FROM pm_projects ORDER BY status, project_name;"

# 3. Compare — look for projects in DB not in wiki, or status differences
echo "=== Cross-reference check ==="
sqlite3 ~/.hermes/pmorg.db "SELECT project_name FROM pm_projects WHERE status IN ('active','planning','in_progress');"
```

**Correction Options**:

**Option A: Update wiki files** (recommended when you need accurate docs in memory).
Use the live DB as source of truth, update the `.md` frontmatter `status` fields, and regenerate `projects/index.md`:

```bash
# Regenerate index from live data
sqlite3 ~/.hermes/pmorg.db "SELECT '| ' || project_name || ' | ' || status || ' | ' || epic_count || ' |' FROM pm_projects ORDER BY status, project_name;"
```

**Option B: Query DB directly** (recommended for one-off questions).
Never parse the wiki entity files for current status. Always read from the SQLite database.

**Option C: Don't rely on session search for non-tasks** (important nuance).
The session search tool finds concepts discussed in conversation transcripts — useful for ideas like "Software Factory as a Service" that were discussed but never formalized as PMOrg projects. But these hits are digital smoke, not PMOrg records. Cross-reference DB hits against session-search hits: if a concept appears in session search but not in the DB, it was discussed but never projectized.

**Known stale entries (as of 2026-05-26)**:

| Wiki File | Stale Status | Actual Status (DB) |
|-----------|-------------|-------------------|
| `proj_interest_profiler_for_lincollector.md` | planning | completed (just finished) |
| `proj_business_incubator_custom_software_consu.md` | planning | planning (correct, but 20 days idle) |
| `proj_hermes_si_001.md` | planning | completed |
| `proj_5331ef80.md` (PMOrg Phase 1) | cancelled | not in DB (correctly removed) |
| **Not in wiki at all** | — | `proj_unified_dash_001` (active) |
| **Not in wiki at all** | — | `proj_even_g2_001` (in_progress) |

**Pitfall: DB may also be incomplete**. The `pmorg.db` database only had 5 projects while the wiki had 19. Some projects (like Test-AIOps-Project, AIOps ITIL Deployment) existed in wiki but not in DB. The complete picture requires: DB (+wiki entities not in DB for historical completeness). This dual-check is the only reliable pattern.

**Root cause prevention**: The wiki files are generated by `pmorg_sync`, which hasn't been confirmed to be running as a cron job. Checking the cron configuration is step one of the fix:

```bash
hermes cron list | grep pmorg
# If missing, add: pmorg-sync  (every 2 days)
```

**Diagnostic Pattern**:
```bash
# Check both databases
ls -lh ~/.hermes/pmorg/pmorg.db ~/.hermes/research_council/research.db

# Check pmorg.db (what briefing queries)
sqlite3 ~/.hermes/pmorg/pmorg.db ".tables"  # May show 'tasks' or be empty

# Check research.db (where data actually lives)
sqlite3 ~/.hermes/research_council/research.db ".tables"  # Shows pm_projects, pm_epics, pm_tasks

# Verify data exists
sqlite3 ~/.hermes/research_council/research.db "SELECT COUNT(*) FROM pm_projects"
```

**Schema Differences**:

| Attribute | pmorg.db (briefing expects) | research.db (actual data) |
|-----------|----------------------------|---------------------------|
| Database | `~/.hermes/pmorg/pmorg.db` | `~/.hermes/research_council/research.db` |
| Table | `tasks` | `pm_tasks` |
| Task name column | `title` | `task_name` |
| Assignee column | `assigned_to` | `agent_tag` |

**Resolution Options**:

**Option A: Fix briefing script** (Recommended)
Update `daily_briefing.py` to query `research.db` with correct table/column names:
```python
RESEARCH_DB = HERMES_HOME / "research_council" / "research.db"
conn = sqlite3.connect(str(RESEARCH_DB))
cursor.execute("""
    SELECT task_id, task_name as title, status, agent_tag as assigned_to
    FROM pm_tasks
    WHERE status IN ('pending', 'in_progress', 'blocked')
""")
```

**Option B: Create sync view**
Create a view in `pmorg.db` that queries `research.db` via ATTACH:
```sql
ATTACH DATABASE '/home/user/.hermes/research_council/research.db' AS research;
CREATE VIEW tasks AS 
SELECT task_id, task_name as title, status, 'medium' as priority, 
       NULL as project_name, agent_tag as assigned_to, created_at
FROM research.pm_tasks;
```

**Option C: Migrate data** (Not recommended)
Moving data from `research.db` to `pmorg.db` breaks other integrations that expect it in research.db.

## Common Issues & Solutions

**SQLite schema mismatches:**
- Query actual schema before assuming columns
- Add missing columns via ALTER TABLE
- Use PRAGMA table_info() to check

**DevOrg agent tag conflicts:**
- Clear stale entries: `DELETE FROM agents WHERE tag LIKE 'PMORG%'`
- Use UNIQUE constraint-safe tagging

**Sync timing issues:**
- DevOrg execution may take 5-15 minutes
- Poll registry, don't wait synchronously
- Update PMOrg status async via tracker

**"Why is assignment taking 24-48h?"** (Process Theater)
- Root cause: Treating simulated multi-agent as external team
- Fix: Self-assign when unambiguous, track metrics to prove efficiency
- User expectation: Work starts when they approve, not days later

## Performance Metrics & Feedback Loops

Track these to optimize the PMOrg → DevOrg pipeline:

| Metric | Target | Measurement |
|--------|--------|-------------|
| **Approval → Assignment** | < 1 hour | Timestamp delta |
| **Assignment → Start** | < 4 hours | When dev picks up work |
| **Gate-to-Gate time** | Per spec | Milestone completion |
| **Stakeholder interruptions** | < 2/day | Count clarifications needed |
| **Re-assignments** | < 10% | Wrong initial assignment rate |

### Feedback Loops

**Weekly Process Review** (5 minutes):
```
What slowed us down this week?
├── Assignment delays? → Update auto-assign matrix
├── Blockers? → Improve upfront requirements
├── Re-work? → Better review gates
└── Confusion? → Clearer documentation
```

**Auto-Assignment Calibration**:
- Track initial assignment accuracy
- If wrong assignment > 20% → matrix needs tuning
- Update patterns based on actual work types observed

## File-Based Work Package Pattern (Best Practice)

**Problem**: You want git versioned work packages (for diffs, reviews, history) BUT need PMOrg coordination (tracking, reporting, velocity).

**Solution**: Hybrid "Database-First, File-Second" pattern:

```
Project creates PMOrg record in SQLite
           ↓
Epics defined in database
           ↓
Work package file generated WITH database metadata
           ↓
File committed to git (with PMOrg header)
           ↓
Git hook validates on every commit
```

**Why This Works**:
- **Git benefits**: Version history, diffs, branches, code review
- **PMOrg benefits**: Cross-project visibility, velocity tracking, resource allocation
- **Hermes-SI ready**: Work packages can be synced to worker nodes via git
- **Enforceable**: Gates prevent creation without database backing

**Implementation**:
```python
# In pmorg_enforced_workflow.py

def create_devorg_work_package(self, project_name, file_path, template_content):
    # Gate: Project must exist in DB
    # Gate: Epics must be defined
    # Gate: Project must be active/planning
    
    # Add provenance header (machine-readable)
    header = f"""<!-- 
PMORG TRACKED - DO NOT MODIFY MANUALLY
Project ID: {project_id}
Generated: {datetime.now().isoformat()}
Epics: {epic_count}
Validation: PASSED
-->
"""
    
    # Write file
    Path(file_path).write_text(header + template_content)
    
    # Update DB with file reference
    conn.execute("UPDATE pm_projects SET devorg_project_id = ? WHERE project_id = ?",
                 (file_path, project_id))
```

**Migration Path**:
1. Legacy projects: Grandfather in, link files retroactively
2. New projects: Enforcement layer blocks non-compliant creation
3. All projects: Benefit from unified tracking + git versioning

### Project Closure Checklist (REQUIRED for ALL Projects)

**User mandate (2026-05-28):** Every PMOrg project MUST complete the following before final status change to `completed`.

**CRITICAL PITFALL: Project closure is ADMINISTRATIVE, NOT operational teardown.**

When a user says "close the project" or "close out the project", they mean update PMOrg registry status to `completed`, write the retro, and verify documentation. They do **NOT** mean stop running services, remove cron jobs, kill processes, or delete deployed infrastructure.

**Real-world example (2026-05-28):** The Security Council Email Sentinel project (`proj_email_sentinel_001`) was marked `completed` in PMOrg. I interpreted "close" as operational teardown and attempted to:
- Kill running `hermes_watcher.py` and `webhookd.py` processes
- Remove `/etc/cron.d/email-sentinel`

The user corrected: *"I didn't want to remove all of the email sentinel things that had been implemented. I only wanted to close out the project. Please make sure that anything that was implemented is NOT cleaned up."*

**Rule:** Unless the user explicitly says "decommission", "tear down", "remove", or "clean up", project closure is PMOrg-only. Running services stay running. Cron jobs stay active. Files stay on disk.

**Decision tree:**
```
User says "close the project"
        ↓
Does user also say "decommission / tear down / remove / clean up"?
    YES → Administrative closure + operational teardown
    NO  → Administrative closure ONLY (update PMOrg, write retro, verify docs)
```

### Closure Gates

| Gate | What to Verify | How to Validate |
|------|---------------|----------------|
| **G1: Pending Items** | All open tasks/epics resolved or explicitly deferred | `SELECT COUNT(*) FROM pm_tasks WHERE status != 'completed' AND project_id = ?` returns 0 |
| **G2: Documentation** | README.md, DECISIONS.md, and any architecture docs written | `ls PROJECT_DIR/README.md PROJECT_DIR/DECISIONS.md` |
| **G3: Operational Monitoring** | Metrics collecting, health checks running, alerts configured | Query metrics DB for recent data points; verify cron jobs active |
| **G4: Retrospective** | RETRO.md written with lessons learned, metrics, next steps | `ls PROJECT_DIR/RETRO.md` and verify sections |
| **G5: PMOrg Registry** | All tasks/epics marked `completed`, project status updated | `SELECT status FROM pm_projects WHERE project_id = ?` returns `completed` |

### Closure Execution Pattern

```python
from datetime import datetime, timezone
import sqlite3
from pathlib import Path

def close_project(project_id: str, project_dir: Path):
    """Execute mandatory closure checklist."""
    now = datetime.now(timezone.utc).isoformat()
    db = sqlite3.connect(str(Path.home() / ".hermes/pmorg.db"))
    
    # G1: Verify zero pending tasks
    pending = db.execute(
        "SELECT COUNT(*) FROM pm_tasks WHERE status != 'completed' AND project_id = ?",
        (project_id,)
    ).fetchone()[0]
    assert pending == 0, f"{pending} tasks still pending"
    
    # G2: Verify docs exist
    assert (project_dir / "README.md").exists(), "README.md missing"
    assert (project_dir / "DECISIONS.md").exists(), "DECISIONS.md missing"
    assert (project_dir / "RETRO.md").exists(), "RETRO.md missing"
    
    # G3: Verify monitoring (project-specific)
    # Example: fw_metrics.db has recent rows
    
    # G4: Retro already written (G2 checked for file)
    
    # G5: Update PMOrg registry
    db.execute("""
        UPDATE pm_tasks SET status = 'completed', completed_at = ?
        WHERE project_id = ?
    """, (now, project_id))
    db.execute("""
        UPDATE pm_epics SET status = 'completed', completed_at = ?
        WHERE project_id = ?
    """, (now, project_id))
    db.execute("""
        UPDATE pm_projects SET status = 'completed', completed_date = ?, updated_at = ?
        WHERE project_id = ?
    """, (now, now, project_id))
    db.commit()
    db.close()
```

### Stale Python Process Pitfall (CRITICAL)

**Symptom:** After patching a Python module used by a cron job, old behavior persists.

**Root cause:** A running Python process loaded the old module into memory. Python's import system caches modules per-process. The cron job may spawn a new process (which loads the patched module), but a long-running daemon or a previous cron instance may still be executing with the old code.

**Real-world example (2026-05-28):**
1. Patched `fw_notify.py` to remove Telegram sends from `notify_auto_block()`
2. Confirmed code change on disk
3. User received 4 more auto-block Telegram messages over next 10 minutes
4. Root cause: A `fw_scorer.py` process started *before* the patch was still running its event loop
5. Fix: `pkill -f "python3.*fw_scorer.py.*auto-block"` — killed stale process
6. Next cron run (5 min later) started fresh process with patched module

**Mitigation:**
- After patching any module used by a daemon or cron job, **always kill existing processes** before declaring the fix complete
- Use `ps aux | grep <process_pattern>` to check for running instances
- For cron jobs: `pkill -f <pattern>` is safe — cron will respawn on next interval
- For systemd services: `systemctl --user restart <service>`
- **Never assume** "the code is patched, so it's fixed" — verify no stale processes exist

### Notification Routing Convention

**User preference (2026-05-28):** Operational alerts must never go to the main Telegram DM. Route them as follows:

| Alert Type | Route | Rationale |
|-----------|-------|-----------|
| **Actionable approval requests** | Main Telegram DM (inline keyboard) | Requires human interaction |
| **Auto-blocks, drift, health checks** | Security Council DB + local logs only | Routine/systematic, no real-time attention needed |
| **Weekly summaries** | Main DM with `disable_notification=True` (silent) | User-visible but not intrusive |
| **Critical failures** | Main DM (immediate, non-silent) | True emergencies only |

**Implementation:** Use `send_message(text, disable_notification=True)` for silent sends. Use DB-only paths for operational noise.

## Extension Points

1. **Custom Patterns**: PM-PROCESSENGINEER creates new patterns
2. **ML Predictions**: Train on completion times for estimates
3. **Resource Conflicts**: Detect overallocated councils
4. **Cross-Project Dependencies**: Link epics across projects
5. **Hermes-SI Distribution**: Sync work packages to worker nodes via git

## Distributed PMOrg Access — Controller as API (Option 3)

When multiple agents (Dallas RPi, Hermes-SI, future nodes) need PMOrg access, direct SQLite from each agent causes write conflicts. Three architectural options:

| Option | Model | Pros | Cons |
|--------|-------|------|------|
| 1 | Centralized DB on controller via Ziti SSH | Simple, single source | Agent depends on controller availability |
| 2 | Per-agent DBs with sync | Resilient | Sync conflicts need handling |
| 3 | Controller as REST API | Cleanest separation, language-agnostic | Requires building API layer |

**Option 3 (selected 2026-07-01):** Add PMOrg CRUD endpoints to the controller's existing FastAPI app. Both agents authenticate via `X-API-Key` header and call HTTP endpoints. The controller writes directly to `research.db` (single writer, no conflicts).

### Architecture

```
Dallas Agent ──→ HTTPS POST /api/v1/pmorgan/projects ──→ Controller FastAPI
Hermes-SI   ──→ HTTPS POST /api/v1/pmorgan/projects ──→ Controller FastAPI
                                                              │
                                                              ▼
                                                       SQLite (research.db)
```

### Config.yaml (per agent)

```yaml
pmorg:
  enabled: true
  api_url: "https://161-35-120-171.nip.io:8443/api/v1/pmorgan"
  api_key: "<shared-secret>"
  agent_id: "hermes-dallas"    # or "hermes-si"
  timeout: 30
```

### Client Library Pattern

`pmorg_client.py` reads config.yaml and wraps HTTP calls. Skills migrate from direct SQLite to client calls:

```python
# Old (local only):
import sqlite3
conn = sqlite3.connect("~/.hermes/research_council/research.db")
conn.execute("INSERT INTO pm_projects ...")

# New (distributed):
from pmorg_client import PMOrgClient
client = PMOrgClient.from_config()
client.create_project(project_id="...", name="...", ...)
```

### Agent Registry

New `pm_agents` table tracks known agents: `agent_id`, `node_name`, `ip_address`, `capabilities` (JSON), `last_heartbeat`, `status`, `skills_installed` (JSON). Heartbeat endpoint: `POST /api/v1/agents/{id}/heartbeat`.

### Audit Logging

Every write records: `agent_id`, `timestamp`, `action`, `table`, `record_id`, `before_value`, `after_value` — in a `pm_audit_log` table. This is critical for multi-agent conflict resolution and compliance.

### Migration Path

1. Build API on controller (add to existing FastAPI `main.py`)
2. Build `pmorg_client.py` client library
3. Migrate Dallas skills from direct SQLite to client
5. Onboard Hermes-SI: install client, configure config.yaml, and register agent.
   - **Full mirror nodes** (e.g. Dallas): also initialize local `research.db`.
   - **Thin client nodes** (e.g. SI workers): skip local DB — use API-only Pattern B.
### Thin Client (API-Only) Node Deployment

For worker nodes that only need to *read* assignments and *update* epic status — not create projects or hold a local mirror.

**Decision tree:**
```
Node needs to create projects?
  YES → Full mirror (see references/remote-node-pmorg-onboarding.md)
  NO  → Thin client (below)
```

**What a thin client needs:**
1. `pmorg_client.py` — copied from Dallas `~/.hermes/scripts/`
2. `.env` — `PMORG_API_KEY`, `PMORG_API_URL`, `PMORG_AGENT_ID`  
3. `config.yaml` — `pmorg:` block with `agent_id`, `api_url`, `verify_ssl: false`
4. **NO local `research.db`** — all reads/writes go through API
5. Optional: `si_assignment_worker.py` — cron-driven job that polls controller for assignments

**Deployment steps (SSH-based):**
```bash
# On source node (Dallas)
scp ~/.hermes/scripts/pmorg_client.py hermes-si:~/.hermes/scripts/

# Generate SI .env locally, write via SSH stdin to avoid credential leak in terminal
python3 -c "
import subprocess
env_content = 'PMORG_API_KEY=<key>\nPMORG_API_URL=<url>\nPMORG_AGENT_ID=hermes-si\n'
subprocess.run(['ssh', 'hermes-si', 'cat > ~/.hermes/.env'], input=env_content, text=True)
"

# Append config block
ssh hermes-si 'cat >> ~/.hermes/config.yaml' <<'EOF'
pmorg:
  api_url: https://161-35-120-171.nip.io:8443
  api_key: <key>
  agent_id: hermes-si
  verify_ssl: false
EOF

# Verify
ssh hermes-si "python3 -c 'import sys; sys.path.insert(0, \"/home/cleonard23/.hermes/scripts\"); from pmorg_client import PMOrgClient; c = PMOrgClient.from_config(); print(f\"Agent: {c.agent_id}\"); print(f\"Health: {c.health_check()}\")'"
```

**Key security rule:** Never run `ssh node "cat ~/.env"` to verify credential deployment — terminal output is permanently logged. Instead, test functionality (health check) without echoing secrets.

**See also:**
- `references/remote-node-pmorg-onboarding.md` — **full mirror** variant (includes local `research.db` init)
- `references/remote-node-pmorg-onboarding-v2.md` — earlier thin client draft (superseded by this section)
- `references/thin-client-worker-pattern-example-2026-07-01.md` — concrete World Cup test deployment with full transcript
5. Deploy heartbeat monitoring (same pattern as `homelab-service-operations` watchdog)

**Full concrete design spec:** See `references/controller-api-design-spec.md` — complete endpoint catalog, request/response schemas, new table DDL (pm_agents, pm_audit_log, pm_assignments), full `pmorg_client.py` implementation, config.yaml format, and error handling conventions.

**See also:** `proj_agent_orchestration_001` PMOrg project for full epic breakdown.
**Implementation spec:** [`references/controller-api-design-spec.md`](references/controller-api-design-spec.md) — concrete endpoint catalog, new table schemas (pm_agents, pm_audit_log, pm_assignments), dual-auth pattern, client library design, and schema deployment steps.

**See also:** `proj_agent_orchestration_001` PMOrg project for full epic breakdown.
**Implementation spec:** [`references/controller-api-design-spec.md`](references/controller-api-design-spec.md) — concrete endpoint catalog, new table schemas (pm_agents, pm_audit_log, pm_assignments), dual-auth pattern, client library design, and schema deployment steps.

### Controller API Implementation Checklist (E3)

When moving from E2 design to E3 build on the controller:

1. **Schema verification** — Confirm `pm_agents`, `pm_audit_log`, and `pm_assignments` tables exist and match the E2 spec via `.schema`. Verify they are **populated** vs. empty schema (see "Pitfall: Empty Schema Does Not Equal Ready Database").

2. **Environment** — Generate a strong `PMORG_API_KEY` (`base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()`). Write it to controller `~/.hermes/.env`.

3. **Router isolation** — Create a separate `pmorg_api.py` file (not inline in `main.py`) with:
   - `APIRouter(prefix="/api/v1/pmorgan")` for projects, epics, tasks, assignments
   - `APIRouter(prefix="/api/v1/agents")` for agent list, register, heartbeat
   - `require_api_key` dependency injected per route
   - `audit_log()` helper that inserts into `pm_audit_log`

4. **Minimal `main.py` changes** — Only add to `main.py`:
   - `import sqlite3`
   - `PMORG_API_KEY = os.environ.get("PMORG_API_KEY", "")`
   - `require_api_key` dependency function
   - `from pmorg_api import pmorg_router, agents_router, audit_log` + `app.include_router(...)`
   - Audit middleware

5. **Syntax check** — Run `python3 -m py_compile main.py` inside the venv before restarting.

6. **Process lifecycle** — Find running uvicorn PIDs (use a Python script that walks `/proc/*/cmdline`, not `pgrep`). Kill stale processes. Restart with updated code. Beware: `main.py` may have a bare `uvicorn.run()` call at the bottom — using the `uvicorn main:app` CLI avoids double-start issues.

7. **Smoke test** — Verify from Dallas:
   ```bash
   curl -sk -H "X-API-Key: <key>" -H "X-Agent-Id: hermes-dallas" \
        https://161-35-120-171.nip.io:8443/api/v1/agents
   ```

**Tool-call limit pitfall:** Steps 1-7 together can exceed the tool-call iteration limit. If the limit warning fires mid-sequence, STOP, summarize what was completed vs. queued, and resume in the next turn with a narrow scope (e.g., just "restart + test").

**Environment variable inheritance pitfall:** `nohup` and `systemd` services running `uvicorn main:app` do NOT automatically inherit environment variables from `~/.hermes/.env`. When `PMORG_API_KEY` is set via shell sourcing but uvicorn is launched via `nohup` or systemd, the key is unavailable and all API routes return `401` even with a correct key. Always either:
1. Export the key inline in the start command: `export PMORG_API_KEY=... && uvicorn ...`
2. Or use `EnvironmentFile` in a systemd unit pointing at `.env`
3. Or bake the key as a Python constant (not recommended for production)

Verify with: `cat /proc/$(pgrep -f 'main:app')/environ | tr '\0' '\n' | grep PMORG`

**SSH quoting hell:** Commands containing single quotes, double quotes, and backslashes (e.g., Python one-liners with `base64.urlsafe_b64encode`) fail via `ssh` due to `bash -c` escaping conflicts. Use base64-encoded script files instead of inline commands. Write a script locally, base64-encode it, pipe through SSH to a file, then execute the file.

**Process lifecycle across SSH:** Finding uvicorn PIDs via `pgrep` fails on some hosts (permission or binary not in PATH). A Python script that walks `/proc/*/cmdline` and greps for "main:app" is more reliable cross-node.

**Credential leak via SSH verification (CRITICAL):** Never run `ssh node "cat ~/.env"` or `ssh node "cat ~/.hermes/.env"` to verify credential deployment — terminal output including API keys is permanently logged in conversational history. The leak is immediate and irreversible.
**Correct pattern:** Write via SSH stdin (Python `subprocess.run(..., input=..., capture_output=True)`), then verify by testing functionality (e.g., `python3 -c "from pmorg_client import PMOrgClient; c=PMOrgClient.from_config(); print(c.agent_id)"`) instead of reading secrets back. If a key is ever echoed to terminal output, treat it as compromised and rotate it immediately on the controller.

**Session reference:** See `references/controller-api-impl-e3-2026-07-01.md` for full deployment transcript, `pmorg_api.py` structure, and process-kill script.
### Client Library Method Signatures (Pitfalls)

The `PMOrgClient` class uses `**fields` kwargs for update methods, not positional args. Several method names differ from common guesses.

| Method | Correct Signature | Common Mistake |
|--------|-------------------|----------------|
| `update_epic` | `update_epic(epic_id='...', status='completed', notes='...')` | `update_epic('proj_id', 'epic_id', {...})` → TypeError: takes 2 positional args but 4 were given |
| `list_epics` | `list_epics(project_id='...')` | `get_epics('...')` → AttributeError |
| `list_assignments` | `list_assignments(agent_id='hermes-si')` | `list_assignments('hermes-si')` — may work but kwarg is explicit |
| `list_projects` | `list_projects()` | `get_projects()` → AttributeError |
| `list_agents` | `list_agents()` | `get_agents()` → AttributeError |
| `list_tasks` | `list_tasks(project_id='...')` | `get_tasks('...')` → AttributeError |
| `heartbeat` | `heartbeat()` | `heartbeat(agent_id='...')` — agent_id is from config, not arg |
| `create_task` | `create_task(project_id='...', epic_id='...', task_name='...', ...)` | `create_task('proj_id', 'epic_id', 'name')` — positional args fail |
| `register_agent` | `register_agent(agent_id='...', node_name='...', ...)` | `register_agent('hermes-si')` — positional arg fails |

**Rule:** Always verify with `dir(client)` before calling a method for the first time.

### SSH Timeout Fallback Pattern

When running `pmorg_client.py` over SSH and the command times out (>15s), the Python client may be hanging on the requests library. Fall back to `curl` with `--max-time` to isolate whether the issue is the Python client or the network:

```bash
ssh <node> 'curl -sk --max-time 5 -H "X-API-Key: <key>" "https://<controller>/api/v1/agents/" | python3 -m json.tool'
```

If curl returns data but the Python client hangs, the issue is in the client code (e.g., URL routing, session handling), not connectivity.

### Heartbeat Cron Deployment

Both Dallas and SI should have a heartbeat cron to keep their agent status `online` in the controller's `pm_agents` table:

```bash
# Add heartbeat cron (every 5 minutes)
(crontab -l 2>/dev/null; echo "*/5 * * * * cd ~/.hermes/scripts && python3 pmorg_client.py --heartbeat >> ~/.hermes/logs/pmorg_heartbeat.log 2>&1") | crontab -
```

Verify both nodes:
```bash
crontab -l | grep pmorg_heartbeat
ssh <node> 'crontab -l | grep pmorg_heartbeat'
```

**Pitfall:** Dallas may already have an AIOps scheduler heartbeat cron (`0-59/5 * * * * .../scheduler.py heartbeat`). The PMOrg client heartbeat is separate and also needed. Both can coexist on different schedules.

### Partial-State Remediation (E5 Finding)

When onboarding a node that already has a *partial* PMOrg config (e.g., config block exists but is incomplete), check for these common gaps:

| Gap | Symptom | Fix |
|-----|---------|-----|
| Missing `enabled: true` | `Error: PMOrg is not enabled in config.yaml` | `sed -i '/^pmorg:/a\  enabled: true' config.yaml` |
| `api_url` missing `/api/v1/pmorgan` path | Health check works but endpoints return 404 | Fix URL to include full API path |
| `api_url` ends at port only (no path) | Client initialized but all endpoint calls fail | Append `/api/v1/pmorgan` to the URL |
| `.env` has `PMORG_API_KEY` but config `api_key` differs | Auth works from one source but not another | Ensure both sources have the same key |

**See also:** `references/e5-si-onboarding-2026-07-05.md` — concrete E5 execution transcript with partial-state remediation.

**E4 client library notes:** See `references/e4-client-library-implementation.md` for Dallas-side `pmorg_client.py` build, config setup, and API response format findings.
**E4 Phase 2C orchestrator migration notes:** See `references/e4-phase2c-orchestrator-migration-2026-07-01.md` for the `pm_planner.py` / `pmorg_orchestrator.py` write-path migration, the "always dual-write" pattern, and the `metadata` column schema fix.
**E4 Phase 2B migration dependency notes:** See `references/multi-script-migration-dependency.md` for the multi-script coordination pattern, dual-run verification, and dormancy-as-signal technique. See `references/e4-phase2b-migration-2026-07-01.md` for the full session transcript including backfill staleness recovery and pattern_stage type handling.

### API Response Format Pitfall

The controller's list endpoints return **dict-wrapped arrays**, not bare JSON arrays:
```json
{"projects": [...], "total": N}
{"agents": [...], "total": N}
```
Client libraries must normalize this before iterating. See `references/e4-client-library-implementation.md` for the `_list_response()` pattern.

This differs from the E2 spec which showed bare arrays. The implementation chose dict-wrapping to allow future pagination metadata without breaking the schema.

### Client Library Auth Chain

`pmorg_client.py` resolves credentials in this priority order:
1. Constructor override (`PMOrgClient(api_key=...)`)
2. Shell environment variable (`$PMORG_API_KEY`)
3. `~/.hermes/.env` dotenv file (parsed by `_read_env_file()`)
4. `~/.hermes/config.yaml` `pmorg.api_key` field (not recommended for secrets)

Note: Python's `os.getenv()` does **NOT** auto-read `~/.hermes/.env`. The client must explicitly parse the file.

### Self-Signed Certificate Handling

The controller uses a self-signed SSL certificate. Client libraries must set `verify=False` on requests sessions. Configure this in `config.yaml`:
```yaml
pmorg:
  verify_ssl: false
```

### Client Library URL Routing (Dual-Router Pattern)

The controller's FastAPI app has **two separate API routers** with different prefixes:

| Router | Prefix | Endpoints |
|--------|--------|-----------|
| `pmorg_router` | `/api/v1/pmorgan` | projects, epics, tasks, assignments |
| `agents_router` | `/api/v1/agents` | agent list, register, heartbeat |

The `pmorg_client.py` client library is initialized with the PMOrg URL (`/api/v1/pmorgan`). When calling agents endpoints (list_agents, register_agent, heartbeat, health_check), the client must **swap the URL prefix** from `/api/v1/pmorgan` to `/api/v1` and then append `/agents/...`.

**Pattern:**
```python
# In pmorg_client.py — agents endpoints swap URL prefix
orig_url = self.api_url
self.api_url = orig_url.replace("/api/v1/pmorgan", "/api/v1")
try:
    result = self._request("GET", "/agents/")
finally:
    self.api_url = orig_url  # Always restore
```

**Pitfall (CRITICAL — substring replacement on URL paths):** The string "pmorg" is a prefix of "pmorgan". ANY `str.replace()` that targets the short segment name will also match inside the longer segment, producing corrupted paths. Three observed failures:

| Attempt | Input | Output | Why |
|---------|-------|--------|-----|
| `.replace("/pmorg", "")` | `/api/v1/pmorgan/projects` | `/api/v1an/projects` | "pmorgan" → "an" left behind |
| `.replace("/pmorg", "/agents/")` | `/api/v1/pmorgan` | `/api/v1/agents/an` | Same prefix match, then appends |
| `.replace("/api/v1/pmorgan", "/api/v1")` | `/api/v1/pmorgan` | `/api/v1` | ✅ Works — full string match |

**Rule:** NEVER use substring replacement on URL paths where one segment name is a prefix of another. Use one of:
- `.replace("/api/v1/pmorgan", "/api/v1")` — full prefix match (safe)
- `api_url.rsplit("/", 1)[0] + "/agents/"` — split on last segment (safe, no string matching)
- `urllib.parse.urlparse(api_url)._replace(path="/api/v1/agents")` — proper URL manipulation

**Health check** uses the PMOrg `/projects` endpoint (no URL swap needed) rather than the agents endpoint — simpler and tests the same auth + connectivity path.

### Health Monitor Deployment (E6)

`pmorg_health_monitor.py` runs on each agent node and checks orchestration health. Deployed alongside `pmorg_client.py` in `~/.hermes/scripts/`.

**Four checks:**
1. **API reachability** — GET `/projects`, confirms controller is up and auth works
2. **Agent heartbeat freshness** — checks all agents' `last_heartbeat` < 600s threshold
3. **Audit log activity** — gracefully skips if endpoint returns 404 (not yet implemented), no false alert
4. **Sync integrity** — verifies this node can read projects + orchestration epics through the client

**Deployment pattern:**
- Cron: staggered across nodes to avoid API contention
  - Dallas: `2-59/5 * * * *` (minutes 2, 7, 12, ...)
  - SI: `3-59/5 * * * *` (minutes 3, 8, 13, ...)
- Silent on success (no Telegram notification), alerts on failure
- Writes to `service_health` table in `ops.db`
- Heartbeat crons run on minute 0/5, health monitors on minutes 2-3/7-8 to avoid log interleaving

**Graceful degradation:** When an endpoint is not yet implemented (e.g., audit log returns 404), the monitor logs a `SKIP` status rather than reporting `FAIL`. This prevents false alerts during incremental API rollouts.

**E6 session reference:** See `references/e6-health-monitor-2026-07-05.md` for the full build transcript including the URL substring bug reproduction, health check implementation, cron staggering rationale, and sync validation procedure.

## Integration with Briefing System

```python
briefing_content = {
    "active_projects": [...],
    "blocked_items": [...],      # >24h flagged
    "completed_24h": [...],
    "upcoming_deadlines": [...], # 7-day lookahead
    "devorg_status": "healthy|stale|disconnected"
}
```

Save to: `~/.hermes/briefings/pmorg_daily_YYYYMMDD.md`

## Usage Example

```python
from pmorg_orchestrator import PMOrgOrchestrator

orch = PMOrgOrchestrator()

# Create project with auto-pattern detection
result = orch.create_project(
    "My Feature",
    "Build new API endpoint for...",  # PROCESSENGINEER picks pattern
)

# Status updates auto-sync from DevOrg
status = orch.planner.get_project_status(result['project_id'])

# Daily briefing auto-generated via cron
briefing = get_briefing_for_daily_report()
```


## Complete Service Delivery Pattern

See `references/complete-service-delivery-pattern.md` for the full 6-epic methodology demonstrated with SoundLink service delivery. This shows how to execute complex projects with parallel development tracks, achieving 25% time savings through proper epic dependencies and delegation strategies.

### Absorbed Subskills

The following narrower skills have been consolidated into this umbrella. Their full bodies are preserved as reference files in `references/`.

### Autonomous Build Execution

Original skill: `devops/pmorg-autonomous-build-execution` → archived. See [`references/devops-pmorg-autonomous-build-execution.md`](references/devops-pmorg-autonomous-build-execution.md) for the complete original SKILL.md body.

### Documentation Requirements

Original skill: `devops/pmorg-documentation-requirements` → archived. See [`references/devops-pmorg-documentation-requirements.md`](references/devops-pmorg-documentation-requirements.md) for the complete original SKILL.md body.

### Multi-Agent PM Workflows

Original skill: `devops/pmorg-multi-agent-project-management` → archived. See [`references/devops-pmorg-multi-agent-project-management.md`](references/devops-pmorg-multi-agent-project-management.md) for the complete original SKILL.md body.

### Parallel Phase Execution

Original skill: `devops/pmorg-parallel-phase-execution` → archived. See [`references/devops-pmorg-parallel-phase-execution.md`](references/devops-pmorg-parallel-phase-execution.md) for the complete original SKILL.md body.

### Process Enforcement

Original skill: `devops/pmorg-process-enforcement` → archived. See [`references/devops-pmorg-process-enforcement.md`](references/devops-pmorg-process-enforcement.md) for the complete original SKILL.md body.

### Universal Enforcement Pattern

Original skill: `devops/universal-pmorg-enforcement-pattern` → archived. See [`references/devops-universal-pmorg-enforcement-pattern.md`](references/devops-universal-pmorg-enforcement-pattern.md) for the complete original SKILL.md body.

### AIOps PMOrg Enforcement

Original skill: `devops/aiops-pmorg-enforcement` → archived. See [`references/devops-aiops-pmorg-enforcement.md`](references/devops-aiops-pmorg-enforcement.md) for the complete original SKILL.md body.

