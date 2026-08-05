---
type: Reference
title: Devops Pmorg Multi Agent Project Management
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

<!-- Merged from devops/pmorg-multi-agent-project-management during curator consolidation pass -->

---
name: pmorg-multi-agent-project-management
title: PMOrg Multi-Agent Project Management Organization
description: Build a 5-agent project management organization with pattern-based workflows, DevOrg integration, and automated process optimization
version: 1.0.0
author: Hermes Dallas
---

# PMOrg Multi-Agent Project Management

Build a project management organization with 5 specialized agents that coordinate projects across councils, integrate with DevOrg, and automatically optimize processes based on patterns.

## When to Use

- Managing multiple complex projects across councils (Security, Ops, Research, Dev)
- Need pattern-based project workflows (technical, documentation, research, etc.)
- Want automatic DevOrg execution tracking
- Require cross-council dependency management
- Need process optimization based on historical data

## Architecture Overview

### 5-Agent Structure (Hub-and-Spoke)

```
        PM-COORDINATOR (Hub)
       /      |       \
PLANNER  TRACKER  REPORTER
       \      |       /
     PM-PROCESSENGINEER
```

### Agent Responsibilities

| Agent | Role | Key Tasks |
|-------|------|-----------|
| **PM-PLANNER** | Project Planner | Create projects, generate epics from patterns, timelines |
| **PM-TRACKER** | Task Tracker | Sync with DevOrg registry, update statuses, flag blockers |
| **PM-REPORTER** | Reporting | Burndown charts, velocity tracking, weekly reports |
| **PM-COORDINATOR** | Coordinator | Dependency mapping, blocker routing, handoffs |
| **PM-PROCESSENGINEER** | Process Engineer | Pattern design, optimization, RCA analysis |

## Database Schema

Extends existing SQLite database with 6 tables:

```sql
pm_projects          -- Project definitions with pattern_type
pm_epics            -- Epic breakdown by pattern stages
pm_tasks            -- Task tracking with DevOrg execution_ids
pm_metrics          -- Performance metrics
pm_patterns         -- Pattern definitions (5 default)
pm_pattern_improvements -- Optimization log
```

### Default Patterns

| Pattern | Complexity | Stages | Est. Hours |
|---------|-----------|--------|-----------|
| technical | complex | 7 stages | 40h |
| documentation | simple | 3 stages | 8h |
| brainstorming | simple | 4 stages | 4h |
| research | medium | 4 stages | 20h |
| security | strategic | 5 stages | 80h |

## DevOrg Integration

### Execution Sync

PM-TRACKER polls DevOrg `registry.db`:

```python
def sync_with_devorg(self):
    # Connect to both databases
    pm_conn = sqlite3.connect(RESEARCH_DB)
    devorg_conn = sqlite3.connect(DEVORG_DB)
    
    # Check pending tasks with execution_ids
    for task in pending_tasks:
        execution = devorg_conn.execute(
            "SELECT status FROM executions WHERE execution_id = ?",
            (task.execution_id,)
        ).fetchone()
        
        if execution.status == "completed":
            pm_conn.execute(
                "UPDATE pm_tasks SET status = 'completed' WHERE task_id = ?",
                (task.task_id,)
            )
```

### Pattern → DevOrg Agent Mapping

| Pattern Stage | DevOrg Agent |
|--------------|--------------|
| requirements | DEV-REQ |
| architecture | DEV-ARC-LEAD |
| implementation | DEV-IMP-* |
| review | DEV-REV-* |
| testing | DEV-QA |
| documentation | DEV-DOC |
| deployment | DEV-IMP-OPS |

## Implementation Steps

### Step 1: Create Database Schema

```python
# init_database.py
def init_pmorg_database():
    conn = sqlite3.connect(RESEARCH_DB)
    
    # Create pm_projects, pm_epics, pm_tasks, pm_metrics
    # Create pm_patterns with 5 default patterns
    # Create pm_pattern_improvements
    
    conn.commit()
```

### Step 2: Build PM-PLANNER

```python
class PMPlannerAgent:
    def create_project(self, name, description, pattern_type):
        project_id = f"proj_{uuid.uuid4().hex[:8]}"
        # Insert into pm_projects
        return project_id
    
    def create_epics_from_pattern(self, project_id):
        # Get pattern stages from pm_patterns
        # Create epic per stage
        # Assign councils based on stage type
        return epic_ids
```

### Step 3: Build PM-TRACKER

```python
class PMTrackerAgent:
    def sync_with_devorg(self):
        # Poll registry.db executions
        # Update pm_tasks status
        # Return update counts
        
    def get_active_projects(self):
        # Return projects with status summary
```

### Step 4: Build PM-REPORTER

```python
class PMReporterAgent:
    def generate_velocity_report(self, council, weeks):
        # Calculate completed epics per council
        # Return velocity metrics
        
    def generate_burndown(self, project_id):
        # Count completed vs total epics
        # Return progress data
```

### Step 5: Build PM-COORDINATOR

```python
class PMCoordinatorAgent:
    def identify_dependencies(self, project_id):
        # Analyze epic sequence
        # Return blocking relationships
        
    def route_blocker(self, epic_id, blocker_type):
        # Determine routing based on type
        # Create coordination task
```

### Step 6: Build PM-PROCESSENGINEER

```python
class PMProcessEngineerAgent:
    def recommend_pattern(self, description):
        # Keyword matching
        # Return pattern_type + reasoning
        
    def analyze_historical_performance(self):
        # Compare actual vs expected duration
        # Return optimization opportunities
```

### Step 7: Create Orchestrator

```python
class PMOrgOrchestrator:
    def __init__(self):
        self.planner = PMPlannerAgent()
        self.tracker = PMTrackerAgent()
        self.reporter = PMReporterAgent()
        self.coordinator = PMCoordinatorAgent()
        self.process_engineer = PMProcessEngineerAgent()
    
    def create_project(self, name, description, pattern_type=None):
        # 1. Process Engineer recommends pattern
        # 2. Planner creates project
        # 3. Planner creates epics
        # 4. Coordinator maps dependencies
        return result
```

## Usage Examples

### Create Project (Auto-Detect Pattern)

```python
from pmorg_orchestrator import PMOrgOrchestrator

orch = PMOrgOrchestrator()
result = orch.create_project(
    "New API Feature",
    "Build REST API for user management"
)
# → Pattern: technical (auto-detected from "API")
# → 7 epics created
```

### Create Project (Specify Pattern)

```python
result = orch.create_project(
    "Q3 Brainstorm Session",
    "Collect feature ideas for Q3",
    pattern_type="brainstorming"
)
# → 4 epics: capture, categorize, prioritize, archive
```

### Sync with DevOrg

```python
updates = orch.sync_devorg()
# → {'completed': 3, 'started': 2, 'failed': 0}
```

### Generate Reports

```python
# Weekly status
report = orch.reporter.generate_weekly_report()

# Process optimization
analysis = orch.process_engineer.generate_pattern_optimization_report()
```

## Pattern Intelligence

### Auto-Pattern Selection Keywords

| Keywords | Pattern |
|----------|---------|
| code, develop, implement, api, feature | technical |
| doc, write, content, guide | documentation |
| idea, brainstorm, collect, gather | brainstorming |
| research, experiment, analyze, study | research |
| security, audit, compliance, assessment | security |

### Pattern Optimization

PM-PROCESSENGINEER analyzes completed projects:

```python
def analyze_historical_performance(self):
    for pattern in patterns:
        actual_duration = calculate_actual(pattern)
        expected_duration = pattern.expected_hours
        variance = (actual - expected) / expected
        
        if variance > 0.2:
            suggest_optimizations(pattern)
```

## Common Pitfalls

### DevOrg Registry Not Found

**Error:** `DevOrg registry not found`  
**Fix:** Ensure `~/.hermes/devorg/registry.db` exists

### Pattern Not Found

**Error:** `Pattern not found for type: xxxxx`  
**Fix:** Check `pm_patterns` table has default patterns initialized

### Circular Dependencies

**Issue:** Epics A and B both depend on each other  
**Fix:** PM-COORDINATOR validates DAG before creating dependencies

### Missing Agent Methods

**Error:** `AttributeError: 'PMPlannerAgent' object has no attribute 'get_project_status'`  
**Fix:** Ensure all agent methods are implemented (common when adding new features)

## Integration with Other Systems

### Daily Briefings

Add PMOrg status to morning briefings:

```python
def get_briefing_summary():
    active = tracker.get_active_projects()
    blocked = tracker.flag_blocked_tasks()
    return {
        "active_projects": len(active),
        "blocked_items": len(blocked),
        "velocity": reporter.generate_velocity_report()
    }
```

### Linear/GitHub Issues (Phase 2)

Two-way sync:
- PMOrg creates epics → Linear/GitHub tickets
- Ticket status updates → PMOrg task status

### Drive Reports

Auto-save weekly reports:

```python
report = reporter.generate_weekly_report()
drive.upload(report, "PMOrg/Reports/weekly_{date}.md")
```

## Testing

### Quick Verification

```python
# Create test project
result = orch.create_project("Test", "Test project", "documentation")
assert len(result['epic_ids']) == 3  # Documentation pattern

# Check status
status = orch.planner.get_project_status(result['project_id'])
assert status['pattern_type'] == 'documentation'
```

### Pattern Recommendation Test

```python
# Should recommend brainstorming
test = orch.process_engineer.recommend_pattern(
    "Collect ideas for new features"
)
assert test['recommended_pattern'] == 'brainstorming'
```

## File Structure

```
~/.hermes/pmorg/
├── agents/
│   ├── pm_planner.py          # Project creation, epics
│   ├── pm_tracker.py          # DevOrg sync, status
│   ├── pm_reporter.py         # Reports, metrics
│   ├── pm_coordinator.py      # Dependencies, routing
│   └── pm_processengineer.py  # Patterns, optimization
├── init_database.py           # Schema + default patterns
├── pmorg_orchestrator.py      # Central coordination
└── pmorg_architecture.md      # Design documentation
```

## Next Steps

1. **Linear/GitHub Integration** - Two-way ticket sync
2. **Web UI Dashboard** - Visual project boards
3. **Automated Workflows** - Start epic → Spawn DevOrg agents
4. **Predictive Analytics** - Estimate completion dates
5. **Advanced Patterns** - ML-based pattern recommendation

---

**Total Implementation:** ~1,400 lines of Python
**Pattern Types:** 5 (technical, documentation, brainstorming, research, security)
**Integration Points:** DevOrg, Research Council, future Linear/GitHub
