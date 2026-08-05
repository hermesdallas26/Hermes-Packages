---
type: Reference
title: Devops Pmorg Autonomous Build Execution
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

<!-- Merged from devops/pmorg-autonomous-build-execution during curator consolidation pass -->

---
name: pmorg-autonomous-build-execution
description: Execute autonomous builds for PMOrg-tracked projects when user expects work that hasn't started. Discovers project context, verifies state, delegates to subagent, reports completion.
version: 1.0.0
author: Hermes Agent
metadata:
  hermes:
    tags: [pmorg, autonomous, build, delegation, multi-epic]
    related_skills: [pmorg-architecture, subagent-driven-development, parallel-wave-deployment]
---

# PMOrg Autonomous Build Execution

## Overview

Execute autonomous builds for PMOrg-tracked multi-epic projects. Use when the user asks about expected autonomous work that hasn't started or needs to kick off a full project build through all epics.

**Core principle:** Comprehensive context gathering → Single subagent delegation → Structured milestone reporting

## When to Use

Use this skill when:
- User asks "how did the autonomous build go?" or "update on X project?" for work that hasn't started
- User says "kick off the build" for a PMOrg-tracked project
- Project has multiple epics that can be executed in parallel or sequence
- The work is substantial (400+ hours, 6+ epics) requiring dedicated subagent

**vs. subagent-driven-development:**
- This skill: Single subagent handles ALL epics with comprehensive context
- Subagent-driven-development: Task-by-task with per-task reviews
- Use this for large cohesive builds; use subagent-driven for discrete independent tasks

## The Process

### 1. Discovery — Find the Project

User asks about expected work. Search for context:

```python
# Search past sessions for project references
session_search(query="project_name OR epic_ids OR key_terms")

# Check PMOrg database for project state
execute_code("""
import sqlite3
conn = sqlite3.connect('~/.hermes/research_council/research.db')
# Query pm_projects and pm_epics tables
""")

# Verify if work artifacts exist
terminal("ls -la ~/.hermes/expected_output_dir/")
```

**Key questions to answer:**
- Does the project exist in PMOrg?
- What epics are defined and their current status?
- Is there a detailed plan file?
- Has any work been done already?

### 2. State Verification

Check current state vs. expected state:

```python
# If user expected work to be done but it's not:
if not work_exists:
    # Check for cron job that should have triggered
    cronjob(action="list")
    
    # Check if epics are in 'backlog' vs 'in_progress'
    # If backlog, pipeline won't trigger — need manual activation
```

**Common disconnects:**
- Epics in 'backlog' status (pipeline only activates 'in_progress')
- No cron job scheduled for autonomous execution
- Plan file exists but no PMOrg entries
- User expected message from different context/agent

### 3. Context Gathering

Before delegating, collect ALL context:

```python
# Read plan file if it exists
read_file("~/.hermes/project_plans/{project_id}_plan.md")

# Get full epic breakdown from PMOrg
execute_code("""
SELECT e.epic_id, e.epic_name, e.status, e.pattern_stage, 
       e.assigned_council, e.estimated_hours
FROM pm_epics e
WHERE e.project_id = 'proj_id'
ORDER BY e.epic_id
""")

# Check DevOrg registry state
terminal("ls -la ~/.hermes/devorg/")
```

### 4. Subagent Delegation

Delegate to a single subagent with comprehensive context:

```python
delegate_task(
    goal="Execute autonomous build of {PROJECT_NAME} through all {N} epics",
    context="""
    PROJECT: {project_name} ({project_id})
    PLAN: ~/.hermes/project_plans/{plan_file}
    TARGET: {output_directory}
    
    EPIC BREAKDOWN:
    {formatted_epic_list}
    
    DELIVERABLES TO PRODUCE:
    {specific_deliverables_from_plan}
    
    EXECUTION APPROACH:
    {which_epics_parallel_vs_sequence}
    
    TRACKING REQUIREMENTS:
    - Update epic status in PMOrg as work completes
    - Create progress log at {build_log_path}
    - Report completion of each milestone
    
    NOTIFICATION POLICY: {silent_vs_verbose}
    """,
    max_iterations=100,  # Large builds need high limit
    toolsets=["terminal", "file"]
)
```

**Delegation strategy:**
- Single subagent for cohesive multi-epic builds
- Provide full plan content in context (don't make subagent read files)
- Include epic dependencies and parallelization hints
- Set high iteration limit (50-100) for large builds

### 5. Completion Reporting

After subagent completes, provide structured summary:

```markdown
## ✅ Build Summary: {PROJECT_NAME}

### What Was Built
{directory_tree_or_key_files}

### Deliverables by Epic
| Epic | Status | Key Outputs |
|------|--------|-------------|
| EPIC-001 | ✅ | requirements.md, architecture.md |
| EPIC-002 | ✅ | core infrastructure files |
...

### Key Features Implemented
- ✅ Feature 1
- ✅ Feature 2
...

### Next Steps
- Run tests: `pytest ...`
- Deploy: `...`
- Migrate data: `...`
```

## Red Flags — Never Do These

- Start build without verifying PMOrg project exists
- Delegate without reading plan file first (subagent needs full context)
- Use multiple subagents for epics that should be cohesive
- Skip PMOrg state verification (may build wrong thing)
- Forget to update epic statuses in PMOrg database
- Report "no work done" without checking if user expected it from different agent

## Handling Common Scenarios

### "Where's my autonomous build?"

1. Search sessions for project references
2. Check PMOrg database for project/epic state
3. Check if cron job exists
4. **If no work done:** Explain disconnect, offer to kick off now
5. **If partial work:** Report current state, ask how to proceed

### Multiple projects with similar names

- Ask user for clarification
- Show PMOrg project list
- Reference plan files to disambiguate

### Epics stuck in 'backlog'

PMOrg pipeline only activates 'in_progress' epics. If epics are backlog:
```python
# Update epic statuses to in_progress
execute_code("UPDATE pm_epics SET status='in_progress' WHERE project_id='...'")
```

### DevOrg registry doesn't exist

The subagent should initialize DevOrg if needed. Include in context:
"If DevOrg registry doesn't exist, initialize it at ~/.hermes/devorg/registry.db"

## Integration with PMOrg Pipeline

This skill is for **manual/autonomous kickoff**. The PMOrg pipeline also has:

- `pmorg_devorg_pipeline.py` — Auto-activates epics when dependencies met
- `trigger_devorg_workflow.py` — Validates and spawns work
- Cron jobs for periodic checks

**Use this skill when:**
- Pipeline hasn't triggered (epics not in right state)
- User wants immediate execution
- Project needs cohesive build across all epics

**Let pipeline handle:**
- Routine epic transitions
- Dependency-based activation
- Daily sync operations

## Example Workflow

```
User: "How did the autonomous build go?"

[Search sessions for project context]
→ Found: Hermes Persistent Memory System (proj_hermes_memory_001)

[Check PMOrg database]
→ 8 epics defined, all 'in_progress'
→ Target: ~/.hermes/memory/ — directory DOES NOT EXIST

[Check for cron job]
→ No autonomous build job scheduled

[Read plan file]
→ ~/.hermes/project_plans/hermes_memory_system_plan.md
→ 400 hours, 8 epics, detailed specifications

[Report to user]
→ "No autonomous build occurred. Project staged but not executed."
→ "Want me to kick it off?"

User: "yes"

[Delegate to subagent with full context]
→ Subagent executes all 8 epics in 32 minutes

[Report completion]
→ Structured summary of all deliverables
→ Epic status updates
→ Next steps
```

## Remember

```
Verify before building
Context is everything
Single subagent for cohesive builds
Report structured completion
Update PMOrg as you go
```

**Autonomous execution requires explicit authorization.**