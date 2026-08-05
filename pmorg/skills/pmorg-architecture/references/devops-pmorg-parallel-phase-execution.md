---
type: Reference
title: Devops Pmorg Parallel Phase Execution
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

<!-- Merged from devops/pmorg-parallel-phase-execution during curator consolidation pass -->

---
name: pmorg-parallel-phase-execution
title: PMOrg Parallel Phase Execution with Dependency-Aware Preparation
description: Execute current phase deliverables while simultaneously preparing next phase work packages based on established contracts/interfaces. Maximizes efficiency by eliminating serial wait times between phases.
version: 1.0.0
author: Chad Leonard
trigger: multi-phase project, parallel execution, phase overlap, dependency-based preparation
---

# PMOrg Parallel Phase Execution

Execute current phase implementation while preparing next phase work packages in parallel, based on interface contracts and known dependencies.

## When to Use

- Multi-phase PMOrg projects where next phase dependencies are known
- API/backend phase preceding frontend phase
- Architecture phase preceding implementation phase
- Any situation where Phase N+1 preparation can proceed from Phase N contracts without waiting for full completion

## Key Principle

**Don't wait for 100% phase completion before starting preparation work.**

If Phase 2 defines API contracts in epic 2.5, Phase 3 frontend work packages can be created as soon as 2.5's interface is defined—no need to wait for 2.1-2.4 to finish.

## Execution Pattern

### Step 1: Identify Parallelization Opportunities

Analyze phase dependencies:

```
Phase 2: Backend Implementation
├── 2.1: Middleware (independent)
├── 2.2: Database (independent) 
├── 2.3: Aggregation (depends on 2.2)
├── 2.4: Projection (depends on 2.2)
└── 2.5: API Endpoints (depends on 2.3, 2.4)

Phase 3: Frontend Implementation  
├── 3.1: UI Structure (depends on 2.5 API contract)
├── 3.2: Metric Cards (depends on 2.5 API contract)
└── ... all depend on 2.5 interface
```

**Insight:** Phase 3 prep can start as soon as 2.5 API specification is known.

### Step 2: Split Into Parallel Tracks

**Maximum 3 concurrent tracks** (respect `max_concurrent_children=3`):

```python
tracks = [
    # Track 1: Independent backend work
    ["2.1_middleware", "2.2_database"],
    
    # Track 2: Services (can use mocks initially)  
    ["2.3_aggregation", "2.4_projection"],
    
    # Track 3: API + Phase 3 prep (API contract enables frontend prep)
    ["2.5_api_endpoints", "3.x_prep_work_packages"]
]
```

### Step 3: Delegate with Fallback

```python
# Attempt 1: Try all 4 tracks (will fail if >3)
try:
    delegate_task(tasks=[track1, track2, track3, track4])
except TooManyTasks:
    # Fallback: Run 3 implementation tracks first
    delegate_task(tasks=[track1, track2, track3])
    # Then run preparation track
    delegate_task(tasks=[track4])
```

### Step 4: Manage Dependencies

**For work packages:** Reference contracts, not implementations:

```markdown
## API Dependencies (from Phase 2.5)
- `GET /api/v1/costs/total` → returns {total, currency, period}
- `GET /api/v1/costs/history?days=7` → returns [{date, cost}]
- `WS /ws/costs` → real-time updates every 5s

**Note:** Implementation in progress. Frontend should handle:
- 503 Service Unavailable (backend not ready)
- Empty data states (insufficient history)
- WebSocket reconnection logic
```

### Step 5: Update PMOrg Database

After parallel execution:

```sql
-- Mark completed phase as done
UPDATE pm_epics SET status='done' WHERE phase=2;

-- Mark next phase as ready (work packages exist)
UPDATE pm_epics SET status='ready' WHERE phase=3;
```

## Real-World Example: Cost Analysis Dashboard

**User Request:** "Proceed with phase 2 deliverables and initiate phase 3 kickoff as much as possible, based on dependencies"

**Execution:**

1. **Identified:** Phase 3 depends only on Phase 2.5 API contract
2. **Split into 3 tracks:**
   - Track A: CAD-2.1 + CAD-2.2 (middleware + DB)
   - Track B: CAD-2.3 + CAD-2.4 (aggregation + projection)  
   - Track C: CAD-2.5 (API endpoints)
3. **Hit limit:** Attempted 4 tracks (including Phase 3 prep), exceeded max_concurrent_children=3
4. **Adjusted:** Ran 3 implementation tracks first
5. **Follow-up:** Executed Phase 3 prep after Track C completed
6. **Result:** Phase 2 deliverables complete + Phase 3 work packages ready simultaneously

## Benefits

| Metric | Serial Execution | Parallel Execution |
|--------|-----------------|-------------------|
| Phase 2 Duration | 40 hours | 40 hours |
| Phase 3 Prep Duration | 12 hours | 0 hours (overlapped) |
| **Total Time** | **52 hours** | **40 hours** |
| Time Savings | - | **23%** |

## Risks & Mitigations

| Risk | Mitigation |
|------|-----------|
| API contract changes | Version work packages (v1, v2), use CHANGELOG |
| Implementation diverges from spec | Daily sync on interface definitions |
| Frontend builds to wrong contract | Include API schema validation in tests |
| Database schema changes | Freeze schema before Phase 3 prep starts |

## Code Template

```python
# parallel_phase_execution.py

def execute_parallel_phases(current_phase, next_phase, max_concurrent=3):
    """
    Execute current phase while preparing next phase in parallel.
    
    Args:
        current_phase: List of epics to implement
        next_phase: List of epics to prepare (work packages)
        max_concurrent: Maximum parallel tracks (default 3)
    """
    
    # Identify API contract epic (enables next phase prep)
    contract_epic = find_contract_defining_epic(current_phase)
    
    # Split current phase into independent tracks
    tracks = group_into_tracks(current_phase, max_concurrent - 1)
    
    # Add preparation track (depends on contract_epic)
    prep_track = create_preparation_track(next_phase, contract_epic)
    tracks.append(prep_track)
    
    # Delegate with fallback for max_concurrent limit
    if len(tracks) > max_concurrent:
        # Run implementation tracks first
        delegate(tasks=tracks[:max_concurrent])
        # Then run preparation
        delegate(tasks=tracks[max_concurrent:])
    else:
        delegate(tasks=tracks)
    
    # Update PMOrg statuses
    mark_phase_complete(current_phase)
    mark_phase_ready(next_phase)
```

## Integration with PMOrg Architecture

This skill extends the base `pmorg-architecture` skill:

```
pmorg-architecture (base)
    └── pmorg-parallel-phase-execution (extension)
        └── Adds: Concurrent execution pattern
        └── Adds: Dependency-aware preparation
        └── Adds: max_concurrent_children handling
```

## Checklist

Before using this pattern:
- [ ] Next phase dependencies are well-defined (API contracts, interfaces)
- [ ] Current phase has at least one "contract-defining" epic
- [ ] Risk of interface changes is low (or acceptable)
- [ ] max_concurrent_children limit is known (default: 3)

After execution:
- [ ] Update PMOrg database with completion status
- [ ] Verify next phase work packages reference correct contracts
- [ ] Document any interface changes in work package CHANGELOG

## Related Skills

- `pmorg-architecture` - Base PMOrg multi-agent system
- `pmorg-process-enforcement` - Database-first workflow enforcement
- `parallel-wave-deployment` - Similar pattern for infrastructure
