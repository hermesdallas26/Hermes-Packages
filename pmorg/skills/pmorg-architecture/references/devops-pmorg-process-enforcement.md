---
type: Reference
title: Devops Pmorg Process Enforcement
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

<!-- Merged from devops/pmorg-process-enforcement during curator consolidation pass -->

---
name: pmorg-process-enforcement
description: Enforce PMOrg database-first workflow while maintaining file-based work packages for git versioning and distributed deployment.
category: devops
version: 1.0.0
---

# PMOrg Process Enforcement

Hybrid approach: PMOrg SQLite database is source of truth, DEVORG_WORK_PACKAGE.md files are generated artifacts with bidirectional sync.

## Problem Solved

Prevents "shadow system" where multi-phase work proceeds without PMOrg tracking:
- Projects deployed without project_id → orphaned from daily briefings
- Duplicate/conflicting project records across systems
- Missing velocity metrics and epic tracking
- Bypassed approval workflows
- AIOps systems with no PMOrg record (what happened here)

### Critical Discovery

`.installed_flag` existing ≠ database initialized. PMOrg DB at `~/.hermes/research_council/research.db` can be 0 bytes even after "installation". Always verify with `stat().st_size > 0`.

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  USER REQUEST ("Create Email Sentinel project")               │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│  pmorg_gate.py                                              │
│  ├─ validate_create_project() → Check unique name, pattern  │
│  ├─ validate_create_epics() → Check epics defined           │
│  └─ validate_create_work_package() → Gate before file write │
└─────────────────────────────────────────────────────────────┘
              ↓ BLOCKED              ↓ ALLOWED
         Return error + fix     ┌──────────────────────────┐
         command                │  pmorg_enforced_workflow │
                                │  ├─ Create project record│
                                │  ├─ Create epics         │
                                │  └─ Generate .md file    │
                                └──────────────────────────┘
                                           ↓
                                ┌──────────────────────────┐
                                │  File with PMOrg header  │
                                │  <!-- PMORG TRACKED... -->│
                                └──────────────────────────┘
                                           ↓
                                ┌──────────────────────────┐
                                │  pre_commit_hook.py      │
                                │  Validates on git commit │
                                └──────────────────────────┘
```

## Gate Rules

| Operation | Requirement | Failure Mode |
|-----------|-------------|--------------|
| Create Project | Unique name, valid pattern (technical/security/research/docs/brainstorm) | Block, show existing |
| Create Epic | Valid project_id, council (security/ops/research/doc/dev), unique name | Block, list valid councils |
| Create Work Package | Project exists + epics defined + status active/planning | Block, provide create-epic command |
| Update Epic Status | Valid transition (backlog→planned→in_progress→review→done) | Block, show valid transitions |
| Git Commit | File has PMORG TRACKED header, links to database | Commit rejected |

## Usage

### Critical: Verify PMOrg Initialized First

ALWAYS check PMOrg database is initialized before enforcement:

```python
import sqlite3
from pathlib import Path

pmorg_db = Path("~/.hermes/research_council/research.db").expanduser()
if not pmorg_db.exists() or pmorg_db.stat().st_size < 4096:
    # Database not initialized - run setup
    subprocess.run(["python3", "~/.hermes/pmorg/init_database.py"], check=True)
```

### Daily Sync API

For automated daily synchronization (e.g., cron jobs), use the correct orchestrator method:

```python
from pmorg.pmorg_orchestrator import PMOrgOrchestrator

o = PMOrgOrchestrator()

# CORRECT: Use sync_devorg() for DevOrg synchronization
result = o.sync_devorg()

# INCORRECT: sync_all_projects() does not exist
# result = o.sync_all_projects()  # AttributeError

# Generate dashboard after sync
dashboard = o.generate_dashboard()
```

**Cron Job Configuration:**
```bash
# Correct command for daily sync
cd /home/cleonard23/.hermes && python3 -c "
from pmorg.pmorg_orchestrator import PMOrgOrchestrator
o = PMOrgOrchestrator()
o.sync_devorg()
" >> /home/cleonard23/.hermes/logs/pmorg_sync.log 2>&1
```

**Preferred: use the bundled runner script** (`scripts/daily-sync-runner.py`) — it sequences `sync_devorg()` + `generate_dashboard()` with proper logging headers:
```bash
cd /home/cleonard23/.hermes && python3 \
  ~/.hermes/skills/devops/pmorg-process-enforcement/scripts/daily-sync-runner.py \
  >> /home/cleonard23/.hermes/logs/pmorg_sync.log 2>&1
```

**Critical pitfall — stale method names in cron prompts:**
The Hermes internal cron job prompt (in `jobs.json`) has historically referenced `o.sync_all_projects()`, which does not exist. This causes a silent `AttributeError` on every run, leaving the log full of tracebacks while the sync never actually completes. When diagnosing PMOrg sync failures, always:
1. Check the tail of `~/.hermes/logs/pmorg_sync.log` for repeated `AttributeError`
2. If found, update the cron job prompt or point it to the runner script above
3. Verify by running the corrected command manually before waiting for the next scheduled tick

### Universal Enforcement (All Domains)

For any multi-phase, multi-domain work effort, use the universal enforcer:

```python
from universal_enforcement import (
    require_pmorg_project,    # Primary gate - use this
    pmorg_phase_gate,         # Check phase dependencies
    start_pmorg_phase,        # Mark phase started
    complete_pmorg_phase,     # Mark phase complete
    requires_pmorg_tracking   # Decorator for functions
)

# Enforce before ANY multi-phase work
result = require_pmorg_project(
    project_name="My Complex Project",
    project_type="technical",  # technical, security, aiops, devorg, docs, research
    estimated_phases=4,
    auto_create=True  # Creates project + epics if missing
)

if not result['allowed']:
    raise Exception(f"BLOCKED: {result['error']}")
    
project_id = result['project_id']

# Check if Phase 2 can start (Phase 1 must be done/in_progress)
gate = pmorg_phase_gate(project_id, phase=2)
if not gate['allowed']:
    print(f"Previous phases not ready: {gate['previous_phases_status']}")
```

### Pattern 1: Hard Gate (Blocks Until Compliant)

For multi-phase projects that MUST be tracked:

```python
from aiops_integration import require_pmorg_before_work, enforce_aiops_phases

# This BLOCKS execution if not PMOrg-compliant
result = require_pmorg_before_work("My AIOps System")
if not result['allowed']:
    raise Exception(f"DEPLOYMENT BLOCKED: {result['error']}")

# Project created with 5 default epics automatically
project_id = result['project_id']

# Check phase dependencies before starting work
check = enforce_aiops_phases(project_id, target_phase=2)
if not check['allowed']:
    print(f"Missing dependencies: {check['missing_deps']}")
    # Block until Phase 1 complete
```

### Pattern 2: Domain-Specific Enforcement

Each domain has specialized enforcement:

**AIOps Projects:**
```python
from aiops_integration import (
    aiops_register_project,      # Creates project + 5 epics
    require_pmorg_before_work,   # Hard gate
    enforce_aiops_phases,        # Phase dependency check
    aiops_update_phase           # Mark phase complete
)
```

**DevOrg Projects:**
```python
from devorg_integration import (
    devorg_register_project,     # Creates with council-specific epics
    require_devorg_before_work,  # Enforces work package registration
    spawn_with_pmorg_tracking    # Wraps agent spawning
)
```

**DocOrg Projects:**
```python
from docorg_integration import (
    docorg_register_project,
    require_docorg_before_work
)
```

### Pattern 3: Legacy API (Optional)

```python
from pmorg_integration import PmorgAPI

pmorg = PmorgAPI()

# Manual gate checking (doesn't auto-block)
result = pmorg.create_project("My Project", pattern="technical")
if not result['success']:
    print(result['error'])
    print(result['fix_command'])
```

### Git Pre-Commit Hook

```bash
# Automatically installed at:
/home/cleonard23/.hermes/hermes-agent/.git/hooks/pre-commit

# Validates:
# - DEVORG_WORK_PACKAGE.md files link to PMOrg projects
# - Epic counts match between file and database
# - Files have PMORG TRACKED headers
```

## File Locations

```
~/.hermes/pmorg/
├── init_database.py           # ⚠️ MUST RUN FIRST if DB empty
├── universal_enforcement.py   # NEW: Universal enforcement for ALL domains
├── pmorg_gate.py              # Core validation (5 gates)
├── pmorg_enforced_workflow.py # Orchestrator API
├── pre_commit_hook.py         # Git enforcement
├── pmorg_integration.py       # Legacy agent middleware
├── aiops_integration.py       # AIOps domain enforcement (LEGACY - use universal)
└── ENFORCEMENT_LAYER.md       # Full documentation
```

**Key Files:**
- `universal_enforcement.py` — Primary enforcement for all new work (use this)
- `aiops_integration.py` — Legacy AIOps-specific enforcement (kept for compatibility)
- `init_database.py` — MUST run if `research.db` is 0 bytes

**IMPORTANT:** Check database initialization status:
```bash
# Quick check
ls -la ~/.hermes/research_council/research.db

# If 0 bytes, run:
python3 ~/.hermes/pmorg/init_database.py
```

## Database Schema

Projects table requires:
- `project_id`, `project_name`, `pattern_type`, `status`
- `epic_count` (enforced > 0 before work package)
- `devorg_project_id` (path to work package file)

Epics table requires:
- `project_id` (FK), `epic_name`, `pattern_stage`
- `assigned_council`, `estimated_hours`, `actual_hours`
- `status` (backlog/planned/in_progress/review/done)

## Error Messages

All violations return:
```python
{
    "success": False,
    "error": "❌ PMOrg Process Violation: ...",
    "fix_command": "pmorg.create_project('...')"  # or similar
}
```

## Testing

```python
# Valid workflow
api = PmorgAPI()
assert api.create_project("Test")['success']
assert api.create_epic(pid, "M1")['success']
assert api.create_devorg_work_package("Test", ...)['success']

# Invalid - blocked
assert not api.create_devorg_work_package("NonExistent", ...)['success']
assert not api.create_devorg_work_package("NoEpicsProject", ...)['success']
```

## Enforcement Implementation Pattern

When building a new domain-specific integration (e.g., `aiops_integration.py`):

### Step 1: Create Domain-Specific Project Function

```python
def aiops_register_project(project_name: str, auto_create_epics: bool = True)
    """
    Creates PMOrg project with 5 default AIOps epics:
    - M1: Database Foundation (dev)
    - M2: Logger Implementation (dev)
    - M3: Escalation Engine (ops)
    - M4: Problem Manager (ops)
    - M5: Automation & Security (ops)
    
    Returns: {project_id, status, epics_created, epic_ids}
    """
```

### Step 2: Create Hard Gate Function

```python
def require_pmorg_before_work(project_name: str) -> dict:
    """
    CRITICAL: Must be called BEFORE any work begins.
    
    Returns:
    {
        'allowed': bool,
        'project_id': str (if allowed),
        'epic_count': int,
        'error': str (if blocked),
        'action': str (what to do)
    }
    
    Behavior:
    - Checks if project exists in PMOrg
    - If not: auto-creates with default epics
    - Returns allowed=True ONLY if PMOrg-compliant
    """
```

### Step 3: Create Phase Enforcement

```python
def enforce_aiops_phases(project_id: str, target_phase: int) -> dict:
    """
    Enforces sequential phase dependencies:
    - Phase 1: Database → No deps
    - Phase 2-3: Loggers/Escalation → Requires Phase 1 epic started
    - Phase 4: Automation → Requires Phases 1-3 complete
    
    Returns:
    {
        'allowed': bool,
        'missing_deps': [str],
        'completed_deps': [str]
    }
    """
```

### Step 4: Embed in Skill

Update the skill's SKILL.md to enforce at entry points:

```markdown
## Execution Flow

1. **PMOrg Preflight Check** (MANDATORY)
   ```python
   from aiops_integration import require_pmorg_before_work
   result = require_pmorg_before_work(project_name)
   if not result['allowed']:
       raise Exception(f"DEPLOYMENT BLOCKED: {result['error']}")
   project_id = result['project_id']
   ```

2. **Phase 1: Database Foundation**
   ```python
   check = enforce_aiops_phases(project_id, target_phase=1)
   # Phase 1 always allowed (no deps)
   execute_phase_1()
   aiops_update_phase(project_id, 1, 'completed')
   ```

3. **Phase 2: Logger Implementation**
   ```python
   check = enforce_aiops_phases(project_id, target_phase=2)
   if not check['allowed']:
       return {'error': check['missing_deps']}
   execute_phase_2()
   aiops_update_phase(project_id, 2, 'completed')
   ```
```

## Debugging Enforcement Failures

```python
# Check PMOrg status manually
from aiops_integration import aiops_get_status

status = aiops_get_status("My Project")
print(f"PMOrg Compliant: {status['pmorg_compliant']}")
print(f"Phases Complete: {status['completed_phases']}")
print(f"Current Phase: {status['current_phase']}")
print(f"Epics Status:")
for epic in status['epics']:
    print(f"  {epic['name']}: {epic['status']}")
```

## Retroactive Registration (Option A) - When Work Bypassed PMOrg

If work was completed without PMOrg tracking (shadow system discovered post-completion):

### Recovery Process

1. **Verify Database State First**
   ```python
   # Check if database is actually empty or just queried wrong
   sqlite3 ~/.hermes/research_council/research.db ".tables"
   sqlite3 ~/.hermes/research_council/research.db "SELECT COUNT(*) FROM pm_projects;"
   
   # Common false alarm: components query pmorg.db instead of research.db
   # See "Database Architecture Issue" below
   ```

2. **Create Project Record**
   ```python
   from universal_enforcement import require_pmorg_project
   
   result = require_pmorg_project(
       project_name="[RETRO] Original Project Name",
       project_type="technical",
       estimated_phases=N,
       auto_create=True
   )
   ```

3. **Assess and Document**
   - Delegate to PMOrg agent to review deliverables
   - Identify missing documentation and QA
   - Create assessment report
   - Mark epics "completed - backfill pending"

4. **Create Backfill Work Package**
   - Generate WP-{PROJECT}-QA-BACKFILL-NNN.md
   - Define tasks for missing docs/tests
   - Queue for normal pipeline execution

5. **Execute Backfill Through Normal Pipeline**
   - Tasks go to assigned councils (DEV-TEST, DEV-QA, DOC-LEAD)
   - QA validates, docs completed
   - Mark epics fully complete

### Critical: Don't Duplicate Work

Before creating retroactive project, verify it doesn't already exist:
```bash
sqlite3 ~/.hermes/research_council/research.db \
  "SELECT project_id FROM pm_projects WHERE project_name LIKE '%keyword%';"
```

## Known Issues

### Database Architecture Issue (Recurring)

**Symptom:** "no such table" errors despite PMOrg being "initialized"

**Root Cause:** Two databases exist with different schemas:
- `~/.hermes/pmorg/pmorg.db` — Empty (0 bytes), deprecated
- `~/.hermes/research_council/research.db` — Contains actual PMOrg data

**Some components query:** `pmorg.db` expecting tables `tasks`, `projects`, `epics`
**Actual tables in:** `research.db` with names `pm_tasks`, `pm_projects`, `pm_epics`

**Detection:**
```bash
# If this returns 0, database is truly uninitialized
sqlite3 ~/.hermes/research_council/research.db "SELECT COUNT(*) FROM pm_projects;"

# If this errors with "no such table", wrong database queried
sqlite3 ~/.hermes/pmorg/pmorg.db ".tables"
```

**Fix:** Update component to use `research.db` with `pm_` prefixed tables.

**History:**
- April 27, 2026: Issue identified, no fix implemented
- May 6, 2026: Issue recurred during Karpathy project registration

## Backwards Compatibility

Existing work packages created before enforcement:
1. Can be imported via retroactive sync (Option A)
2. Continue to work normally after import
3. New projects must follow enforcement gates

## Future Enhancements

- [x] AIOps domain enforcement (completed)
- [ ] DevOrg domain enforcement (needs implementation)
- [ ] DocOrg domain enforcement (needs implementation)
- [ ] Security Council enforcement (needs implementation)
- [ ] Automatic epic extraction from work package content
- [ ] Bidirectional sync (file modification → database update)
- [ ] PMOrg CLI for fix_command execution
- [ ] Slack/Discord notifications on gate violations