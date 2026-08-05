---
type: Reference
title: Project Resumption Workflow
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Project Resumption Workflow Checklist

Use this checklist when the user re-enters a session with phrases like *"back to the project"*, *"check where we left off"*, or *"do number 4"*.

## 1. Read available handoff context

- [ ] If a session compaction summary is present, read the **Active Task** section.
- [ ] Note declared blockers, in-progress items, and claimed completions.
- [ ] Remember: the summary is a *hint*, not the source of truth.

## 2. Query PMOrg for ground truth

Run against the correct database (usually `~/.hermes/research_council/research.db`):

```sql
SELECT project_id, project_name, status FROM pm_projects WHERE project_id = ?;
SELECT epic_id, epic_name, pattern_stage, status, notes FROM pm_epics WHERE project_id = ? ORDER BY pattern_stage;
SELECT task_id, task_name, status, agent_tag, notes FROM pm_tasks WHERE epic_id IN (SELECT epic_id FROM pm_epics WHERE project_id = ?);
```

- [ ] `pm_projects.status` is accurate.
- [ ] Exactly one epic (or the expected next epic) is `in_progress`.
- [ ] Open tasks match the work the user expects.

## 3. Inspect filesystem artifacts

- [ ] `pwd` / working directory matches expected project path.
- [ ] Key implementation files exist and have recent modification times.
- [ ] Tests pass if a test suite is referenced.
- [ ] Logs, state files, or cron jobs mentioned in the summary are actually configured.

## 4. Reconcile and fix drift

| If summary says | But PMOrg/files say | Then |
|-----------------|---------------------|------|
| Complete | `in_progress` | Continue implementation; create/update tasks for the real remaining work. |
| In progress | Complete | Verify tests/docs pass, then advance the epic in PMOrg. |
| Blocked | No blocker | Resume from active task. |

## 5. Rebuild the local todo list

- [ ] Clear stale todos.
- [ ] Add todos for each open task/epic in priority order.
- [ ] Use numbering so the user can say *"do number 4"* later.

## 6. Continue or ask for the next action

- [ ] If the user gave a number, start that todo immediately.
- [ ] If the user asked for status, give a concise state report (active epic, blockers, next step) and ask what to do next.
- [ ] Do not rehash completed work unless asked.

## Chad-specific notes

- Often resumes by referencing a todo item number.
- Expects continuity from preserved handoff context.
- Prefers concise state reports and direct continuation over lengthy summaries.
