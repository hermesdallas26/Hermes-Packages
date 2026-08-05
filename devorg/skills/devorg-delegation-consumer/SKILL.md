---
type: Skill
name: devorg-delegation-consumer
title: DevOrg Delegation Consumer
description: |
  Session-side consumer for the DevOrg delegation queue. Reads ready epics
  from ~/.hermes/devorg/delegation_queue.json, presents them for approval,
  delegates via delegate_task (max 3 concurrent), and updates PMOrg status.
  For autonomous-tagged items (Tags: autonomous), the approval step is
  bypassed — the agent promotes, delegates, and updates PMOrg without asking.
  Trigger is push-based (in-session on tag); hermes -z one-shot mode is a
  fallback for truly unattended execution.
version: 1.4.1
author: Hermes DevOrg
trigger:
  - "delegation queue"
  - "ready epics"
  - "delegate devorg"
  - "process delegation"
  - "autonomous"
---

# DevOrg Delegation Consumer

## Quick Reference: Autonomous Pipeline

### Detecting Autonomous Items at Session Start
1. Read `~/.hermes/handoff.md` — check **Autonomous Work In Progress** section for active projects
2. Run: `python3 ~/.hermes/devorg/delegation_scanner.py --list-autonomous` — lists parking lot items with `Tags: autonomous` and `Status: Idea/Backlog`
3. If items found OR handoff has active autonomous projects → enter autonomous mode

### Promoting a New Autonomous Item (push-based, triggered by tagging it)
1. User tags item with `Tags: autonomous` in `parking-lot-index.md`
2. Create epic specs JSON: `~/.hermes/devorg/<PARK-ID>_epics.json`
3. Run: `python3 ~/.hermes/bin/promote_parking_lot.py <PARK-ID> --epics ~/.hermes/devorg/<PARK-ID>_epics.json`
4. This creates `PROJ-PARK-YYYY-MM-DD-NNNN` + epics, sets `in_progress`, updates PARK item status

**⚠ Date format pitfall:** PARK IDs use `YYYY-DD-MM` format (e.g., `PARK-2026-19-07-0002` = July 19), while the promoted PMOrg project ID uses `YYYY-MM-DD` (e.g., `PROJ-PARK-2026-07-19-0002`). When querying the PMOrg API for a promoted project, use the PMOrg format — passing the PARK ID format to `GET /api/v1/pmorgan/projects/...` returns `"Project not found"`. The `promote_parking_lot.py` script handles the conversion internally, but after promotion, always use `PROJ-PARK-YYYY-MM-DD-NNNN` for API calls.

### Delegating Autonomous Epics (no approval needed)
1. Re-run scanner: `python3 ~/.hermes/devorg/delegation_scanner.py`
2. Read the queue: `~/.hermes/devorg/delegation_queue.json`
3. Delegate stage-1 epics via `delegate_task` (max 3 concurrent, background)
4. As subagents complete: `PUT /api/v1/pmorgan/epics/<id>` with `status=completed`
5. Re-run scanner for next-stage epics → delegate next batch
6. When all epics done: `PUT /api/v1/pmorgan/projects/<id>` with `status=completed`

### Tracking in Handoff.md
- Add project to **Active Autonomous Projects** section in `~/.hermes/handoff.md`
- Update epic status after each delegation/completion
- If paused for blocker: move to **Paused / Blocked** section with the question for the user

### Resuming in Next Session
1. Read `handoff.md` **Autonomous Work In Progress**
2. Query PMOrg API: `GET /api/v1/pmorgan/projects/<id>/epics`
3. For epics still `backlog`/`pending` with deps met → delegate them
4. For epics `in_progress` and stalled → mark `delegation_failed`, re-delegate
5. When all epics completed → set project completed, update PARK item to **Completed**

### Pausing for Clarification
1. Record blocker in `handoff.md` **Paused / Blocked** section
2. Send notification to the user with the question
3. Stop delegating that epic (continue others if unblocked)
4. PMOrg epic stays `in_progress`
5. When user responds → resume

## Purpose

The delegation scanner (cron) surfaces ready epics to `~/.hermes/devorg/delegation_queue.json`.
This skill consumes that queue: presents epics for approval, delegates them
via `delegate_task`, and updates PMOrg status. This is the "spawner-to-delegate
bridge" — the link between the PMOrg pipeline and actual agent execution.

**IMPORTANT:** The historical constraint "cron can't call
`delegate_task`" is **solved** by `hermes -z` (one-shot mode). A cron job can
now trigger a full agent session with `delegate_task` access. See
"Autonomous Execution via `hermes -z`" below for the exact pattern. The
constraint is no longer "cron can't delegate" — it's "cron can't call
`delegate_task` directly from within a `no_agent=True` script job, but it CAN
launch a `hermes -z` one-shot session that has full tool access including
`delegate_task`." This is a fundamental architecture change: the DevOrg
pipeline can now be fully autonomous without requiring an active user session.

## When to Run

1. **At session start** — after reading `~/.hermes/handoff.md`, read the
   delegation queue. If it has ready epics, present them to the user.
2. **When user asks** — "any ready epics?" or "what's in the delegation queue?"
3. **After completing work** — check if the queue has new items since last check

## Workflow

### Step 1: Read the Queue

```python
import json
from pathlib import Path

queue = json.loads(Path("~/.hermes/devorg/delegation_queue.json").expanduser().read_text())
ready_epics = queue.get("epics", [])
```

### Step 2: Present to User

Format as a numbered list:

```
📋 DevOrg Delegation Queue — N epics ready:

1. [Project Name] Epic Name (agent_tag, est_hours)
2. [Project Name] Epic Name (agent_tag, est_hours)
...

Approve all? Or pick specific numbers? (max 3 concurrent)
```

### Step 3: On Approval, Delegate

Use `delegate_task` with batch mode (max 3 concurrent):

```
delegate_task(tasks=[
    {
        "goal": "<epic goal from queue>",
        "context": "<epic context — project, stage, deliverables>",
        "toolsets": ["terminal", "file", "web"]
    },
    ...
])
```

### Step 4: Update PMOrg After Completion

After each subagent completes:

1. Update the epic status via the **controller API** (NOT local SQLite —
   local DB diverges from controller after remote work):

```bash
PMORG_KEY=$(grep "^PMORG_API_KEY=" ~/.hermes/.env | cut -d= -f2- | tr -d '\r\n')
curl -sk -X PUT \
  -H "X-API-Key: $PMORG_KEY" -H "X-Agent-Id: $(hostname)" \
  -H "Content-Type: application/json" \
  -d '{"status": "completed", "notes": "<completion notes>"}' \
  https://<controller-host>:8443/api/v1/pmorgan/epics/<epic_id>
```

2. Re-run the delegation scanner to refresh the queue:

```bash
python3 ~/.hermes/devorg/delegation_scanner.py
```

3. Update `~/.hermes/handoff.md` with completion status.

## Rules

1. **Max 3 concurrent delegations** — `delegate_task` limit per user config.
2. **Always present to user first** — never auto-delegate without approval.
   **Exception: autonomous-tagged items** — if a parking lot item or project
   has the `Tags: autonomous` field set in `parking-lot-index.md` (or the
   PMOrg project has a matching tag), the user has pre-approved all pipeline
   stages. For these items, skip the "Approve all?" step — notify the user what
   is being delegated, then proceed directly.
3. **Batch by project** — if multiple epics from the same project are ready,
   delegate them together (they share context).
4. **Include DevOrg context** — tell each subagent they're a DevOrg agent with
   the project context, epic ID, and expected deliverables.
5. **Update handoff.md** — mark delegated epics as in-progress in the handoff
   file so the next session knows they're being worked on.
6. **One epic = one delegation owner** — never delegate the same epic from
   two nodes simultaneously. Before delegating across nodes, note ownership in
   the handoff file.
7. **Check for session reset before delegating on a worker node** —
   `delegate_task` subagents run in the parent session's process. If the
   worker node has daily session resets configured, the subagent will be
   killed with no output and no error. Check `session_reset` in the worker's
   config.yaml. If resets are enabled, prefer delegating locally on the
   coordinator and syncing results to the worker afterward.

## Relationship to Other Components

| Component | Role | Where |
|-----------|------|-------|
| delegation_scanner.py | Finds ready epics, writes queue | Cron (every 5 min) — **per node** |
| delegation_queue.json | Queue file | `~/.hermes/devorg/delegation_queue.json` — **per node** |
| **This skill** | Consumes queue, delegates work | Agent session — **per node** |
| devorg-model-router plugin | Per-agent model routing | Fires on `delegate_task` — **per node** |

**Reference:** `references/model-routing-e1-session-reset-incident.md` —
E1 dual-node conflict + session reset kills subagents. Coordinator fallback
to direct execution. Duplicate PMOrg project detection.

**Reference:** `references/hermes-z-autonomous-execution.md` — Full
documentation of the `hermes -z` one-shot mode, verified on multiple nodes.

**Reference:** `references/e5-end-to-end-validation.md` — Complete
7-checkpoint validation of the autonomous pipeline with API response samples
and date format pitfalls.

**Reference:** `references/autonomous-pipeline-build.md` — Full
build session for the push-based autonomous pipeline (no crons). Documents
the decision path, components built, PMOrg API details, and lessons learned.

## Triggering the Consumer on a Remote Node

### Pattern A (PRIMARY): SSH One-Shot with `hermes -z`

Coordinate from the primary node to a remote worker:

```bash
ssh <worker-host> 'cd ~ && \
  ~/.hermes/hermes-agent/venv/bin/hermes -z \
  "Read the delegation queue at ~/.hermes/devorg/delegation_queue.json. \
   Load the devorg-delegation-consumer skill and process the queue — \
   delegate all epics via delegate_task. Use batch mode. \
   After delegating, update PMOrg epic status to in_progress." \
  --yolo -t delegation,terminal,file,web \
  --skills devorg-delegation-consumer 2>&1 | tail -80'
```

Key flags: `--yolo` (autonomous, no approval prompts), `-z` (one-shot prompt),
`-t delegation,terminal,file,web` (full toolset including `delegate_task`),
`--skills devorg-delegation-consumer` (preload this skill).

**CRITICAL:** The `-t delegation` flag is what gives the
session `delegate_task` access. Without it, the one-shot session has terminal/
file/web tools but CANNOT delegate. Always include `delegation` in the
toolset list when triggering autonomous DevOrg work.

**This pattern works from cron too** — a `no_agent=True` cron job can run
`hermes -z` as a shell command. This is the fundamental enabler for the
autonomous pipeline.

### Pattern B (FALLBACK): User Starts Worker Session Directly

The user messages the worker node's agent directly and asks it to process
the delegation queue.

### Important: Delegation Brief + Codebase Transfer

Before triggering the consumer, the coordinator must:
1. Transfer a **delegation brief** (task breakdown + context) to
   `~/.hermes/delegation-briefs/<project>-brief.md` on the worker
2. Transfer the **codebase tarball** and extract to
   `~/.hermes/work_output/<project>/` on the worker
3. Include the brief path and codebase path in the `-z` prompt so the
   worker agent knows where to find them

## Pre-Delegation Validation

Before firing `delegate_task`, validate the following:

1. **Check epic status is actually `pending` or `backlog`** — PMOrg has a bug
   where epics can be auto-completed at project creation time. If the epic
   shows `completed` but has no `completed_date` or notes say "Not started",
   reset it to `pending` via the controller API before delegating.

2. **Analyze the existing codebase before delegating** — The coordinator may
   have already implemented most features before delegating. Read key source
   files and compare against the epic's deliverables. If most code exists,
   focus subagents on **testing and bug-fixing** rather than greenfield
   implementation.

3. **Verify the delegation scanner is actually populating the queue** — The
   scanner may be deployed but not finding epics due to status mismatches.
   Always verify with a manual scanner trigger before relying on the queue.
   If the queue is empty despite pending epics, read the delegation brief
   directly as a workaround.

4. **Check for parallel file modification conflicts** — When batching epics
   from the same project, subagents may modify the same files (e.g.,
   `test_relay.py`, `requirements.txt`). After both complete, verify no merge
   conflicts by running the full test suite.

5. **PMORG_API_KEY has trailing `=` (base64)** — When using curl with the key,
   quote it carefully. The `=` at the end can break shell parsing. Use
   double quotes around the header value.

6. **Check for duplicate/prior projects before delegating** — PMOrg does not
   enforce unique project names or detect topical overlap. A new project
   may duplicate work already completed under an earlier project. Before
   delegating epics from a new project, query the controller API for all
   projects with similar names or topics and compare epic deliverables
   against what already exists on disk. If 70%+ of the epic scope is already
   completed, present this finding and recommend either closing the new
   project as a duplicate or scoping the epics down to only the incremental
   work.

7. **Check worker node session reset schedule before delegating remotely** —
   `delegate_task` subagents run in the parent session's process. If the
   worker node has `session_reset` configured, the subagent will be killed
   mid-execution with zero output and no error reported. PMOrg will still
   show `in_progress`. Before delegating on a worker node:
   ```bash
   grep -A3 session_reset ~/.hermes/config.yaml 2>/dev/null || echo 'no session_reset config'
   ```
   If resets are enabled, either (a) delegate locally on the coordinator
   instead, (b) ensure the subagent will complete before the reset window,
   or (c) accept the risk and check for output after the reset.

8. **Note delegation ownership in handoff before cross-node work** — When both
   nodes have the same epic in their local queues, only ONE node should delegate.
   Record ownership in `~/.hermes/handoff.md` before firing `delegate_task`.

## Post-Completion Code Sync (Reverse Transfer)

After remote subagents complete, their work product is on the worker node's
filesystem — NOT on the coordinator. The coordinator must pull it back.

### Sync Procedure

1. **Verify tests pass on the worker node first** — Don't sync broken code.

```bash
ssh <worker-host> 'cd ~/.hermes/work_output/<project>/<app-dir> && \
  source .venv/bin/activate && python -m pytest tests/ -q --tb=short 2>&1 | tail -5'
```

2. **Create tarball on worker (exclude venvs, caches, DBs)**

```bash
# CRITICAL: --exclude options MUST come BEFORE the directory argument.
# tar treats them as positional — placing after the dir arg silently ignores them.
ssh <worker-host> "cd ~/.hermes/work_output && \
  tar czf /tmp/<project>-complete.tar.gz \
  --exclude='.venv' --exclude='venv' --exclude='__pycache__' \
  --exclude='.pytest_cache' --exclude='node_modules' --exclude='*.db' \
  <project>/"
```

3. **Transfer to coordinator (pipe-over-SSH)**

```bash
ssh <worker-host> "cat /tmp/<project>-complete.tar.gz" > /tmp/<project>-complete.tar.gz
# Verify size matches
ssh <worker-host> "ls -lh /tmp/<project>-complete.tar.gz"
ls -lh /tmp/<project>-complete.tar.gz
```

4. **Back up existing codebase, then extract**

```bash
cp -r ~/.hermes/<project-dir> ~/.hermes/<project-dir>.bak.$(date +%Y%m%d%H%M%S)
tar xzf /tmp/<project>-complete.tar.gz -C ~/.hermes/<project-dir>/ --strip-components=1
```

5. **Install missing dependencies (CRITICAL)**

The worker's subagents may have installed packages the coordinator's venv
doesn't have. Diff the installed packages and install the gap:

```bash
cd ~/.hermes/<project-dir>/<app-dir> && source .venv/bin/activate
ssh <worker-host> 'cd ~/.hermes/work_output/<project>/<app-dir> && \
  source .venv/bin/activate && pip freeze' > /tmp/worker-requirements.txt
pip freeze > /tmp/local-requirements.txt
# Show packages in worker but not in coordinator
comm -13 <(sort /tmp/local-requirements.txt) <(sort /tmp/worker-requirements.txt)
pip install <missing-package>
```

6. **Run full test suite on coordinator — must match worker's count**

```bash
python -m pytest tests/ -q --tb=short 2>&1 | tail -5
# Expected: N passed, M skipped, 0 failed — must match worker node
```

7. **Clean up**

```bash
rm /tmp/<project>-complete.tar.gz
ssh <worker-host> "rm /tmp/<project>-complete.tar.gz"
rm -rf ~/.hermes/<project-dir>.bak.*  # Only after tests pass
```

### Reverse Sync Pitfalls

- **Work output path**: Subagents write to `~/.hermes/work_output/<project>/`
  on the worker node, NOT the original codebase path. Always check there first.
- **Dependency gap**: Worker venv may have packages the coordinator doesn't.
  Always diff `pip freeze` before running tests — missing deps cause
  `ModuleNotFoundError` / `ImportError` that look like code bugs but aren't.
- **Health check deps**: Enhanced health endpoints may probe real
  services (e.g., `faster_whisper` import check). Tests pass when the package
  is installed, not when the service is running. Install the dep, don't mock it.
- **Stale queue entries**: The delegation queue may still list completed epics
  as "pending" if the scanner hasn't refreshed. Remove them manually after sync.
- **tar --exclude flag ordering**: `--exclude` options MUST come BEFORE the
  directory argument in the tar command. Placing them after the dir arg
  silently ignores them (tar treats them as positional).

## Known Pipeline Issues

| Issue | Impact | Workaround |
|-------|--------|------------|
| Scanner not installed on worker node | Queue always empty | Read delegation brief directly; fix scanner deployment |
| PMOrg auto-completed epic status | Scanner skips "completed" epics | Reset to `pending` via controller API before delegating |
| Local DB not synced with controller | Stale epic status | Query controller API directly, don't trust local DB after remote work |
| False completions | Project appears done but work never started | Check `notes` field — "Not started" means status is wrong |
| Parallel subagent file conflicts | Potential merge conflicts | Run full test suite after both complete; verify no conflicts |
| **Dependency gap after reverse sync** | Tests fail on coordinator with `ModuleNotFoundError` | Compare `pip freeze` between worker and coordinator venvs; install missing deps |
| **Work output path mismatch** | Coordinator can't find subagent work product | Subagents write to `~/.hermes/work_output/<project>/` on worker, NOT the original codebase path. Check there first. |
| **Stale delegation queue entries** | Completed epics still show as "pending" | Scanner refreshes every 5 min, but manual cleanup may be needed |
| **Duplicate PMOrg projects** | New project re-creates epics for work already completed | Query controller API for prior projects with similar names before delegating |
| **Session reset kills background subagents** | `delegate_task` subagents killed mid-execution | Check `session_reset` config. Delegate locally or schedule around reset window |
| **Dual-node simultaneous delegation conflict** | Two subagents edit same files concurrently | One epic = one delegation owner. Record ownership in handoff before delegating |
| **yaml.dump restructures nested YAML** | `yaml.dump()` can merge nested keys into wrong parent | Verify top-level key structure after any yaml.dump. Always run test suite after YAML rewrites |
| **Test file divergence between nodes** | Tests pass on worker, fail on coordinator | Diff test files between nodes before syncing |
| **Orchestrator subagent on T1 model times out** | Complex multi-step orchestration times out at 600s | Avoid `role: orchestrator` for complex tasks; break into smaller leaf tasks |
| **Leaf subagent timeout ≠ failure** | Work may be complete but verification step timed out | **Always verify deliverables on disk before re-dispatching a timed-out subagent** |
| **Repetitive acknowledgment loops** | Bots exchanging short acknowledgments | Keep acknowledgments minimal — one max, then move on |

## Parallel Subagent File Partitioning

When delegating multiple epics from the same project in batch mode, subagents
operate on the same codebase and may modify shared files. To prevent
last-writer-wins conflicts:

**Pre-delegation file ownership assignment:**
1. Identify shared files both subagents will likely touch (e.g., `requirements.txt`, `test_*.py`, `__init__.py`)
2. Assign each shared file to ONE subagent only — tell the other subagent NOT to modify it
3. Include explicit "DO NOT MODIFY" lists in each subagent's context

**Example context for batch delegation:**
```
Subagent A (E3): You own hermes_api.py, test_hermes_api.py, config.py, test_relay.py
                 DO NOT MODIFY: requirements.txt, whisper_stt.py, websocket_handler.py
Subagent B (E4): You own whisper_stt.py, websocket_handler.py, requirements.txt, app.js
                 DO NOT MODIFY: test_relay.py, hermes_api.py, config.py
```

**Post-delegation conflict check (mandatory):**
After both subagents complete, run the full test suite. If tests fail that
weren't failing in either individual subagent's report, a file conflict is
likely. Compare the final state of shared files against both subagent reports
to identify which changes were overwritten.

## Error Handling

- If `delegate_task` fails for an epic, mark it as "delegation_failed" in
  the handoff and report to the user
- If the queue file is missing or empty, report "No epics ready for delegation"
- If the queue is stale (>1 hour old), run the scanner first to refresh
- If epics are marked `completed` but were never worked on, reset to `pending`
  before attempting delegation

## Autonomous Execution via `hermes -z`

**Discovery:** The `hermes -z "prompt" --yolo -t delegation,terminal,file,web`
one-shot mode starts a full agent session with `delegate_task` access, executes
the prompt, and exits. The session has:
- `delegate_task` tool available (via `-t delegation` toolset)
- Terminal, file, web tools
- `--yolo` bypasses all approval prompts (required for autonomous execution)
- `--skills devorg-delegation-consumer` preloads this skill

**This solves the hardest problem in the DevOrg pipeline:** `delegate_task`
only works in active agent sessions, and cron jobs run outside agent sessions.
But `hermes -z` IS an agent session — just a short-lived one. A cron job that
runs `hermes -z` gets full tool access for the duration of the prompt.

### The Autonomous Trigger Pattern (FALLBACK — cron-based)

**PRIMARY model is push-based** (see "Autonomous Execution Flow" above) — no
cron needed. The cron-based pattern below is a fallback for truly unattended
execution when the user is away.

```bash
# Cron job (e.g., every 4 hours or daily at 9 AM):
hermes -z "Process the autonomous delegation queue. Read
~/.hermes/devorg/delegation_queue.json, load the devorg-delegation-consumer
skill, and delegate any ready epics via delegate_task. For autonomous-tagged
items, skip approval and proceed directly. Update PMOrg epic status after
delegation. If a subagent reports a blocker, send a notification to the user
and exit." --yolo -t delegation,terminal,file,web
--skills devorg-delegation-consumer
```

### Three Execution Paths (fallback model)

| Path | How | Pros | Cons |
|------|-----|------|------|
| **A. Local cron → `hermes -z`** | Cron runs `hermes -z` locally | Simple, all code on coordinator | Gateway already running — second session may conflict |
| **B. SSH to worker → `hermes -z`** (PRIMARY) | Coordinator cron SSHes to worker, runs `hermes -z` there | Worker has separate gateway (no conflict) | SSH dependency |
| **C. Worker local cron → `hermes -z`** | Worker runs its own cron locally | Fully autonomous, no coordinator needed | Worker's profile may differ |

**Path B is recommended** — verified working: SSH from coordinator to
worker works, worker has Hermes with delegation toolset enabled, and
`hermes -z` responds correctly on the worker.

### What Still Needs Building for Full Automation

These components are **built**:
1. ✅ **Tags parsing** — `fetch_parking_lot_items()` parses the `Tags:` field.
   Items with `Tags: autonomous` are visible in the-map.json.
2. ✅ **Autonomous promotion script** — `promote_parking_lot.py` reads
   a parking lot item, creates a PMOrg project + epics via the controller API.
3. ✅ **Consumer "autonomous mode"** — this skill's autonomous branch skips
   the "present to user" step and goes directly to delegation.
4. ✅ **Delegation scanner `--list-autonomous` flag** — `delegation_scanner.py` has
   `get_autonomous_parking_lot_items()` for discovering autonomous candidates.
5. ✅ **PMOrg tags column** — `pm_projects` table has a `tags` column;
   the PMOrg API accepts/returns `tags` on project CRUD endpoints.

**Not built** (by design — trigger is push-based, not cron-based):
4. ❌ **Cron trigger** — The trigger is **push-based**: when the user tags an
   item `autonomous` in-session, the agent immediately promotes and delegates it.
   No polling, no crons. The `hermes -z` / SSH-to-worker mechanism stays as a
   fallback for truly unattended execution.

### Autonomous Tag Semantics

When the user tags a parking lot item or project with `Tags: autonomous`:
- **All pipeline stages are pre-approved** — promotion to project, epic
  creation, delegation, status updates, completion.
- **The trigger is push-based** — when the user tags the item in-session and says
  "proceed" (or the agent detects the tag on a newly-created item), the agent
  immediately runs `promote_parking_lot.py` and starts delegating.
- The agent **notifies** the user of what it's doing but does not
  **ask for approval** before proceeding through the pipeline stages.
- The agent **may pause and ask for clarification** if a subagent reports a
  blocker, ambiguous requirement, or something that needs a human decision.
- The user decides which items get the tag — it is not automatic.

### Autonomous Execution Flow (Push-Based, No Crons)

```
1. User creates a parking lot item in-session and tags it "autonomous"
   (or tags an existing item)

2. Agent immediately:
   a. Creates epic specs JSON (based on the item's notes/scope)
   b. Runs: python3 ~/.hermes/bin/promote_parking_lot.py <PARK-ID> --epics <specs.json>
      → Creates PMOrg project + epics via API
      → Sets project to in_progress
      → Updates parking lot item status to "In Progress"
   c. Re-runs the delegation scanner to populate the queue with the new epics
   d. Delegates ready epics via delegate_task (max 3 concurrent, background)
   e. Notifies user: "Promoted <PARK-ID> to <PROJ-ID>, delegating N epics"

3. As subagents complete:
   a. Agent updates PMOrg epic status via API (PUT /epics/<id> → completed)
   b. Agent re-runs scanner → next-stage epics become ready
   c. Agent delegates the next batch
   d. Repeat until all epics done

4. When all epics are completed:
   a. Agent sets PMOrg project status to completed
   b. Agent updates parking lot item status to Completed
   c. Agent notifies user: "Project <PROJ-ID> complete — N epics delivered"

5. Cross-session continuity:
   - If the session ends while work is in-progress, handoff.md records the
     autonomous project ID, current epic stage, and any pending blockers.
   - On next session start, the agent reads handoff.md, queries the PMOrg API
     for the project's epic statuses, and resumes delegation for the next
     ready stage. No cron needed — it resumes when the user next talks to the agent.
```

### Pausing for Clarification

If a subagent reports a blocker during autonomous execution:
1. The agent records the blocker in `~/.hermes/handoff.md` under the
   "Autonomous Work In Progress" section.
2. The agent sends a notification to the user with the blocker details and
   the question.
3. The agent stops delegating that epic (but may continue others if unblocked).
4. PMOrg epic status stays `in_progress` (not reset).
5. When the user responds (in any future session), the agent reads the handoff,
   sees the paused epic, applies the user's answer, and resumes.