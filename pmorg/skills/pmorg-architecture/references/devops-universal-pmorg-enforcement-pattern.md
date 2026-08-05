---
type: Reference
title: Devops Universal Pmorg Enforcement Pattern
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

<!-- Merged from devops/universal-pmorg-enforcement-pattern during curator consolidation pass -->

---
name: universal-pmorg-enforcement-pattern
description: Reference pattern for enforcing PMOrg tracking on ALL multi-phase skills with user approval workflow (redirect instead of fail)
category: devops
version: 1.0.0
---

# Universal PMOrg Enforcement Pattern

## Overview

This pattern enforces PMOrg project tracking on ALL multi-phase, multi-domain work with:
- **Entry-level gate**: Validates project exists with proper epics before ANY work begins  
- **Phase-level gates**: Validates dependencies before EACH phase transition
- **User approval workflow**: Auto-creates PMOrg project, pauses for approval, then continues
- **Redirect, don't fail**: If project missing, creates it and asks for approval rather than blocking

## Key Differences from Legacy Enforcement

| Aspect | Legacy (pmorg_gate.py) | Universal (This Pattern) |
|--------|----------------------|-------------------------|
| On missing project | Block + error | Auto-create + request approval |
| User approval | None | Required before work begins |
| Commands | N/A | `approve`, `approve all`, `reject` |
| Phase control | Manual checks | Automatic between phases |
| Context awareness | No | Remembers conversation context |

## The "Redirect Instead of Fail" Principle

**Legacy approach:**
```python
if not pmorg_compliant:
    raise Exception("BLOCKED - create PMOrg project first")
    # User must manually go create project, then retry
```

**Universal approach:**
```python
if not pmorg_compliant:
    create_pmorg_project()      # Auto-create
    request_user_approval()     # Pause for input  
    if approved:
        continue_with_work()    # Seamless continuation
```

## Enforcement Architecture

```
User Request: "Deploy AIOps System"
        ↓
┌─────────────────────────────┐
│  ENTRY GATE                 │
│  • Check PMOrg for project  │
│  • If missing: auto-create  │
│  • If created: PAUSE        │
│  • Request user approval    │
└─────────────────────────────┘
        ↓ APPROVED
┌─────────────────────────────┐
│  Phase 1 Execution          │
│  • Mark epic "in_progress"  │
│  • Do work...               │
│  • Mark epic "done"         │
└─────────────────────────────┘
        ↓
┌─────────────────────────────┐
│  PHASE 2 GATE               │
│  • Check Phase 1 complete   │
│  • Ask user: proceed?       │
│  • If approved: continue    │
└─────────────────────────────┘
        ↓
       ... (repeat for all phases)
```

## Implementation

### File: `~/.hermes/pmorg/universal_enforcement.py`

```python
#!/usr/bin/env python3
"""
Universal PMOrg Enforcement Layer

Enforces PMOrg tracking for ALL multi-phase work.
"""

from universal_enforcement import (
    UniversalPMOrgEnforcer,      # Main class
    require_pmorg_project,       # Convenience function
    pmorg_phase_gate,           # Check phase dependencies
    start_pmorg_phase,          # Mark epic in_progress
    complete_pmorg_phase,       # Mark epic done
    requires_pmorg_tracking     # Decorator
)
```

### Class: PMOrgEnforcer

```python
class UniversalPMOrgEnforcer:
    """
    Universal enforcement with user approval workflow.
    
    Usage in any skill:
        enforcer = UniversalPMOrgEnforcer(
            project_name="My System",
            project_type="technical",
            estimated_phases=4,
            request_callback=send_to_user,      # Send approval request
            wait_callback=wait_for_response     # Wait for user input
        )
        
        # Entry gate - may pause for approval
        result = enforcer.entry_gate()
        if not result.allowed:
            return  # User rejected
        
        # Execute phases with automatic gates
        for phase in range(1, enforcer.total_phases + 1):
            if not enforcer.execute_phase(phase, work_function):
                break
    """
```

### Convenience Functions

```python
# One-line enforcement
def require_pmorg_project(
    project_name: str,
    project_type: str = 'technical',  # technical, security, aiops, devorg, research, docs
    estimated_phases: int = 2,
    request_callback: Callable = None,  # Function to send message to user
    wait_callback: Callable = None      # Function to wait for user response
) -> Dict:
    """
    Returns:
        {
            'allowed': bool,
            'project_id': str,
            'project_name': str,
            'error': str or None,
            'requires_approval': bool,
            'approve_all_phases': bool,
            'action_taken': str  # 'verified', 'created', 'rejected'
        }
    """

# Check phase dependencies
def pmorg_phase_gate(project_id: str, phase: int) -> Dict:
    """
    Returns:
        {
            'allowed': bool,
            'epic_id': str,
            'epic_name': str,
            'dependencies': {epic_name: status},
            'error': str
        }
    """

# Mark phase statuses
def start_pmorg_phase(project_id: str, phase: int) -> bool
def complete_pmorg_phase(project_id: str, phase: int) -> bool
```

### Decorator Pattern

```python
from universal_enforcement import requires_pmorg_tracking

@requires_pmorg_tracking(project_type='aiops', phases=5)
def deploy_aiops(project_name: str, _pmorg_enforcer=None, **kwargs):
    """
    Deploy AIOps with automatic PMOrg enforcement.
    Decorator handles entry gate and approval.
    """
    enforcer = _pmorg_enforcer
    
    # Phase 1
    if enforcer.execute_phase(1, deploy_database):
        # Phase 2 (only if Phase 1 succeeded)
        if enforcer.execute_phase(2, deploy_loggers):
            # Phase 3
            if enforcer.execute_phase(3, deploy_escalation):
                # Phase 4
                if enforcer.execute_phase(4, deploy_problem_manager):
                    # Phase 5
                    enforcer.execute_phase(5, deploy_automation)
```

## User Approval Commands

When a new project is created, user receives:

```
═══════════════════════════════════════════════════════════════════
  🔒 PMOrg Project Created - Approval Required
═══════════════════════════════════════════════════════════════════

New project "My AIOps System" has been auto-created in PMOrg.

Project ID: aiops_3f8a9b2c
Type: aiops
Phases: 5

Epics Created:
  • Phase 1: M1: Database Foundation
  • Phase 2: M2: Logger Implementation
  • Phase 3: M3: Escalation Engine
  • Phase 4: M4: Problem Manager
  • Phase 5: M5: Automation & Security

───────────────────────────────────────────────────────────────────
  APPROVAL OPTIONS:

  "approve"      → Approve Phase 1 only
                   (Will pause before each subsequent phase)
  
  "approve all"  → Approve ALL 5 phases
                   (Automatic execution of all phases)
  
  "reject"       → Cancel deployment
                   (PMOrg project will be deleted)

  Auto-reject in 8 hours if no response.
───────────────────────────────────────────────────────────────────
```

### Context-Aware Commands

When responding to a **specific prompt** (system knows which project):
- `approve` → Approve current/next phase
- `approve all` → Approve all remaining phases
- `reject` → Cancel this project

When used **out-of-band** (no context):
- `approve <project_id>` → Approve specific project's next phase
- `approve <project_id> all` → Approve all phases of specific project
- `status` → List all pending approvals

## Project Types and Default Epics

| Type | Phases | Default Epic Structure |
|------|--------|----------------------|
| `technical` | 4 | Requirements → Implementation → Testing → Deployment |
| `security` | 4 | Assessment → Implementation → Testing → Deployment |
| `aiops` | 5 | Database → Loggers → Escalation → Problem Mgr → Automation |
| `devorg` | 4 | Architecture → Implementation → Testing → Deployment |
| `documentation` | 3 | Research → Content → Review |
| `research` | 3 | Literature → Analysis → Documentation |

## Usage Examples

### Example 1: Simple Enforcement

```python
from universal_enforcement import UniversalPMOrgEnforcer

def deploy_system(project_name: str, context):
    """Deploy with full enforcement"""
    
    enforcer = UniversalPMOrgEnforcer(
        project_name=project_name,
        project_type="technical",
        estimated_phases=4,
        request_callback=context.send_message,
        wait_callback=context.wait_for_approval
    )
    
    # Entry gate - may pause for approval
    result = enforcer.entry_gate()
    if not result.allowed:
        context.send_message(f"❌ Cannot proceed: {result.error}")
        return False
    
    context.send_message(f"✅ PMOrg verified: {result.project_id}")
    
    # Execute all phases
    for phase in range(1, 5):
        if not enforcer.execute_phase(phase, do_phase_work):
            context.send_message(f"Phase {phase} failed")
            return False
    
    return True
```

### Example 2: Custom Logic Between Phases

```python
def deploy_with_validation(project_name: str, context):
    """Deploy with custom validation between phases"""
    
    enforcer = UniversalPMOrgEnforcer(
        project_name=project_name,
        project_type="aiops",
        estimated_phases=5,
        request_callback=context.send_message,
        wait_callback=context.wait_for_approval
    )
    
    result = enforcer.entry_gate()
    if not result.allowed:
        return False
    
    # Phase 1
    if not enforcer.execute_phase(1, deploy_database):
        return False
    
    # Custom validation
    if not validate_database():
        context.send_message("Database validation failed!")
        return False
    
    # Phase 2-3: Parallel (with custom logic)
    if not enforcer.execute_phase(2, deploy_loggers_parallel):
        return False
    
    # Phase 4
    if not enforcer.execute_phase(4, deploy_problem_manager):
        return False
    
    return True
```

### Example 3: Using Decorator

```python
from universal_enforcement import requires_pmorg_tracking

@requires_pmorg_tracking(project_type='security', phases=4)
def deploy_security_scanner(project_name: str, _pmorg_enforcer=None):
    """
    Decorator handles PMOrg enforcement automatically.
    Function only executes after user approval.
    """
    enforcer = _pmorg_enforcer
    
    enforcer.execute_phase(1, assess_threats)
    enforcer.execute_phase(2, implement_controls)
    enforcer.execute_phase(3, run_security_tests)
    enforcer.execute_phase(4, deploy_monitoring)
```

## User Experience Scenarios

### Scenario 1: New Project (Redirect Flow)

**User:** "Deploy Email Sentinel AIOps"

**System:**
1. Checks PMOrg → Project not found
2. Auto-creates project + 5 epics
3. **PAUSES** → Sends approval request to user
4. User responds: `"approve all"`
5. Continues execution automatically through all phases

### Scenario 2: Existing Project (Verified Flow)

**User:** "Continue Email Sentinel AIOps"

**System:**
1. Checks PMOrg → Project exists, 2 phases done
2. No approval needed (already tracking)
3. Asks: "Phase 3 ready. Approve to proceed?"
4. User: `"approve"` or `"approve all"`
5. Executes approved phase(s)

### Scenario 3: Blocked (Dependencies)

**System tries Phase 4:**
```
❌ Phase 4 blocked:
   - Phase 1 (Database): done ✓
   - Phase 2 (Loggers): done ✓
   - Phase 3 (Escalation): in_progress ⚠️

Phase 3 must complete before Phase 4 can start.
```

## Integration with PMOrg→DevOrg Pipeline

The universal enforcement integrates with the execution pipeline:

```python
# When epic moves to 'in_progress', DevOrg work spawns automatically
# in ~/.hermes/pmorg/pmorg_devorg_pipeline.py

from pmorg_devorg_pipeline import PMOrgToDevOrgPipeline

pipeline = PMOrgToDevOrgPipeline()

# When user approves Phase 2:
result = pipeline.activate_epic(epic_id, auto_spawn=True)
# Creates DevOrg work package + spawns agents
```

## Error Handling

All functions return structured results:

```python
# Success
{
    'allowed': True,
    'project_id': 'aiops_3f8a9b2c',
    'action_taken': 'created_and_approved_all',
    'approve_all_phases': True,
    'error': None
}

# Failure
{
    'allowed': False,
    'error': 'Dependencies not met: Phase 1 not started',
    'fix_command': 'Run Phase 1 first'
}
```

## Testing

```python
# Test enforcement
from universal_enforcement import require_pmorg_project

result = require_pmorg_project(
    project_name="Test Project",
    project_type="technical",
    estimated_phases=3
)

assert result['allowed'] or 'not found' in result['error']
assert 'project_id' in result
print(f"Result: {result}")
```

## Migration from Legacy

Update existing skills from:
```python
from aiops_integration import require_pmorg_before_work  # Legacy
```

To:
```python
from universal_enforcement import UniversalPMOrgEnforcer  # Universal
```

The universal layer is backward-compatible - it can handle legacy projects.

## Summary

| Feature | Behavior |
|---------|----------|
| Project missing | Auto-create with default epics, then request approval |
| User commands | `approve`, `approve all`, `reject` (context-aware) |
| Phase dependencies | Automatically checked before each phase |
| Per-phase approval | Default (pauses between phases) |
| All-phase approval | Available via `"approve all"` |
| Timeout | 8 hours auto-reject |
| Integration | PMOrg→DevOrg pipeline spawns work automatically |

## Files

- `~/.hermes/pmorg/universal_enforcement.py` - Main enforcement layer
- `~/.hermes/pmorg/pmorg_devorg_pipeline.py` - Execution bridge
- `~/.hermes/pmorg/UNIVERSAL_ENFORCEMENT_PATTERN.md` - This documentation

## References

- PMOrg database: `~/.hermes/research_council/research.db`
- DevOrg registry: `~/.hermes/devorg/registry.db`
- Legacy enforcement: `~/.hermes/pmorg/pmorg_gate.py`
- Daily briefing integration: Shows pending approvals
