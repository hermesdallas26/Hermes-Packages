---
type: Reference
title: Devops Aiops Pmorg Enforcement
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

<!-- Merged from devops/aiops-pmorg-enforcement during curator consolidation pass -->

---
name: aiops-pmorg-enforcement
description: Enforce PMOrg project tracking for all AIOps multi-phase deployments. Blocks work proceed unless PMOrg-compliant with proper epics and phase dependencies.
category: devops
version: 1.0.0
---

# AIOps PMOrg Enforcement

Ensures every AIOps ITIL deployment (Incident/Problem Management) is tracked as a PMOrg project with proper epics, phases, and deliverables.

## The Problem This Solves

AIOps deployments were proceeding WITHOUT PMOrg tracking:
- 9 incidents logged in AIOps database
- 1 problem created awaiting approval
- 0 PMOrg projects tracking the deployment work
- No standardized implementation artifacts
- No deliverable tracking across phases

This prevents "shadow AIOps" systems.

## When to Use This Skill

REQUIRED for any AIOps deployment with more than 1 phase:
- Phase 1: Database Schema (SQLite)
- Phase 2: Incident Loggers (Type-I, Type-II, Type-M)
- Phase 3: Escalation Engine
- Phase 4: Problem Manager + Automation

## Quick Reference

### 1. Import and Gate (MANDATORY FIRST STEP)

```python
from aiops_integration import require_pmorg_before_work, enforce_aiops_phases

# This CREATES project if missing, BLOCKS until compliant
result = require_pmorg_before_work("AIOps ITIL Deployment")
if not result['allowed']:
    raise Exception(f"DEPLOYMENT BLOCKED: {result['error']}")
    
project_id = result['project_id']
epic_count = result['epic_count']
```

### 2. Check Phase Dependencies

```python
# Before starting Phase 2
check = enforce_aiops_phases(project_id, target_phase=2)
if not check['allowed']:
    print(f"BLOCKED: {check['missing_deps']}")
    # Cannot proceed until Phase 1 complete
```

### 3. Mark Phase Complete

```python
from aiops_integration import aiops_update_phase

# After Phase 1 finishes
aiops_update_phase(project_id, phase_number=1, status='completed')
```

## Default AIOps Epics (Auto-Created)

When you call `require_pmorg_before_work()`, it creates these 5 epics:

| Epic | Name | Council | Purpose |
|------|------|---------|---------|
| M1 | Database Foundation | dev | SQLite schema, tables, indexes |
| M2 | Logger Implementation | dev | Type-I, Type-II, Type-M loggers |
| M3 | Escalation Engine | ops | Notification, approval, auto-approval |
| M4 | Problem Manager | ops | Root cause analysis, problem creation |
| M5 | Automation & Security | ops | Cron jobs, Security Council bridge |

## Phase Dependency Rules

```
Phase 1 (Database)
  → No dependencies (entry point)

Phase 2 (Logger Implementation)
  → Requires M1: Database Foundation at least 'in_progress'

Phase 3 (Escalation Engine)
  → Requires M1: Database Foundation at least 'in_progress'

Phase 4 (Automation)
  → Requires M1-M3 epics all 'completed'
```

## Integration File

**Location:** `~/.hermes/pmorg/aiops_integration.py`

### Key Functions

#### `require_pmorg_before_work(project_name: str) -> dict`

**Purpose:** Hard gate - blocks AIOps work until PMOrg-compliant

**Returns:**
```python
{
    'allowed': bool,        # Only True if PMOrg-compliant
    'project_id': str,      # PMOrg project ID
    'epic_count': int,      # Number of epics (should be 5)
    'status': str,          # 'proposed', 'planning', 'active'
    'created_new': bool,    # True if just created
    'error': str,           # Only if not allowed
    'action': str           # What to do next
}
```

**Behavior:**
1. Checks if project exists in PMOrg
2. If not: auto-creates project + 5 AIOps epics
3. Returns project details
4. Never returns `allowed=False` (auto-creates)

#### `enforce_aiops_phases(project_id: str, target_phase: int) -> dict`

**Purpose:** Enforce sequential phase dependencies

**Returns:**
```python
{
    'allowed': bool,           # Can we start this phase?
    'target_phase': int,       # What was requested
    'missing_deps': [str],     # What's blocking us
    'completed_deps': [str],   # What's done
    'required_epic_status': {  # What each epic needs
        'M1': 'in_progress',
        'M2': 'in_progress',
        'M3': 'backlog'
    }
}
```

#### `aiops_update_phase(project_id: str, phase_number: int, status: str)`

**Purpose:** Mark AIOps phase complete for dependency tracking

**Status values:**
- `started` - Work begun
- `completed` - All deliverables done
- `blocked` - Waiting on external dependency

#### `aiops_register_project(project_name: str) -> dict`

**Purpose:** Manual project registration (use `require_pmorg_before_work()` instead)

**Creates:**
- Project record in `pm_projects`
- 5 epics in `pm_epics` linked to project
- All epics in 'backlog' status

#### `aiops_get_status(project_name: str) -> dict`

**Purpose:** Full status check for debugging

**Returns:**
```python
{
    'pmorg_compliant': bool,
    'project_id': str,
    'project_status': str,
    'epic_count': int,
    'current_phase': int,
    'completed_phases': [int],
    'epics': [
        {'name': str, 'status': str, 'council': str}
    ]
}
```

## Database Schema

### Projects Table (`pm_projects`)

```sql
CREATE TABLE pm_projects (
    project_id TEXT PRIMARY KEY,
    project_name TEXT NOT NULL,
    pattern_type TEXT DEFAULT 'technical',
    status TEXT DEFAULT 'proposed',
    epic_count INTEGER DEFAULT 0,
    target_date TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### Epics Table (`pm_epics`)

```sql
CREATE TABLE pm_epics (
    epic_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    epic_name TEXT NOT NULL,
    status TEXT DEFAULT 'backlog',
    assigned_council TEXT,
    estimated_hours INTEGER,
    FOREIGN KEY (project_id) REFERENCES pm_projects(project_id)
);
```

## Complete Example: AIOps Deployment

```python
from aiops_integration import (
    require_pmorg_before_work,
    enforce_aiops_phases,
    aiops_update_phase
)

# ===== PHASE 0: PMOrg Compliance Check =====
print("Checking PMOrg compliance...")
result = require_pmorg_before_work("AIOps Production Deployment")

if not result['allowed']:
    raise Exception(f"Cannot proceed: {result['error']}")

project_id = result['project_id']
print(f"✅ PMOrg compliant: {project_id} with {result['epic_count']} epics")

# ===== PHASE 1: Database Foundation =====
print("\nPhase 1: Database Foundation")
check = enforce_aiops_phases(project_id, target_phase=1)
print(f"Check result: {check['allowed']}")  # Always True for Phase 1

# Execute Phase 1 work...
# - Create SQLite schema
# - Set up tables, indexes
# - Verify connectivity

aiops_update_phase(project_id, 1, 'completed')
print("✅ Phase 1 complete")

# ===== PHASE 2: Logger Implementation =====
print("\nPhase 2: Logger Implementation")
check = enforce_aiops_phases(project_id, target_phase=2)

if not check['allowed']:
    print(f"BLOCKED: {check['missing_deps']}")
    print("Must complete Phase 1 first!")
    # Deployment stops here
    
# Execute Phase 2 work...
# - Deploy Type-I Logger
# - Deploy Type-II Logger
# - Deploy Type-M Logger

aiops_update_phase(project_id, 2, 'completed')
print("✅ Phase 2 complete")

# Continue for Phases 3-4...
```

## Troubleshooting

### Issue: "Project not found" in aiops_get_status()

**Cause:** Database not initialized

**Fix:**
```bash
python3 ~/.hermes/pmorg/init_database.py
```

### Issue: enforce_aiops_phases returns allowed=False

**Diagnose:**
```python
from aiops_integration import aiops_get_status

status = aiops_get_status("My Project")
print(f"Current phase: {status['current_phase']}")
print(f"Epics status:")
for epic in status['epics']:
    print(f"  {epic['name']}: {epic['status']}")
```

**Common fixes:**
- Call `aiops_update_phase(project_id, previous_phase, 'completed')`
- Mark epic as started: Update epic status in PMOrg database

### Issue: Epic count shows 0

**Cause:** Project created but epic creation failed

**Fix:**
```python
from pmorg_enforced_workflow import pmorg_create_standard_epics

pmorg_create_standard_epics(project_id, project_name, 'aiops')
```

## Testing Enforcement

```python
def test_enforcement():
    # Test 1: Auto-create on first call
    result = require_pmorg_before_work("Test-AIOps-Project")
    assert result['allowed'] is True
    assert result['epic_count'] == 5
    
    # Test 2: Phase 1 always allowed
    check = enforce_aiops_phases(result['project_id'], 1)
    assert check['allowed'] is True
    
    # Test 3: Phase 2 blocked until Phase 1 started
    check = enforce_aiops_phases(result['project_id'], 2)
    assert check['allowed'] is False
    assert 'M1 not started' in str(check['missing_deps'])
    
    # Test 4: Mark Phase 1 complete
    aiops_update_phase(result['project_id'], 1, 'completed')
    
    # Test 5: Phase 2 now allowed
    check = enforce_aiops_phases(result['project_id'], 2)
    assert check['allowed'] is True
    
    print("✅ All enforcement tests pass")
```

## Migration: Add PMOrg to Existing AIOps

If you have AIOps running without PMOrg tracking:

```python
from aiops_integration import aiops_register_project

# Register existing deployment
result = aiops_register_project("AIOps ITIL System (Retroactive)")
project_id = result['project_id']

# Backfill phase completion based on existing state
aiops_update_phase(project_id, 1, 'completed')  # Database complete
aiops_update_phase(project_id, 2, 'completed')  # Loggers complete
aiops_update_phase(project_id, 3, 'in_progress')  # Escalation ongoing

print(f"Retroactive PMOrg registration: {project_id}")
```

## See Also

- `pmorg-process-enforcement` - General PMOrg enforcement patterns
- `aiops-complete-deployment` - Full AIOps deployment guide (must use this enforcement)
- `pmorg_architecture` - PMOrg system design

## Implementation Notes

- Database: `~/.hermes/research_council/research.db`
- Integration: `~/.hermes/pmorg/aiops_integration.py`
- Must initialize PMOrg before using: `python3 ~/.hermes/pmorg/init_database.py`
- Default epics: 5 (see table above)
- Auto-creation: `require_pmorg_before_work()` never fails, always ensures project exists