---
type: Skill

name: devorg-architecture
title: DevOrg Multi-Agent Developer Organization
description: Multi-agent software development organization with strategic oversight, federated review, and domain specialization
version: 1.0.0
author: Hermes DevOrg
---

# DevOrg Architecture

Multi-agent software development organization for autonomous code development, testing, and deployment.

### Flexible Intake Network (FIN)
The homelab uses a non-linear intake network where items move between tiers (Interests, Omi Notes, Parking Lot, Projects) based on promotion triggers rather than a fixed pipeline.
- **Tiers**: `interest` (discovery), `omi_note` (observation), `parking_lot` (future work), `project` (active execution).
- **Promotion**: Any item can promote to any other tier (e.g., Interest -> Project).
- **Status Enum**: Items generally follow `new`, `in_progress`, `completed`, `blocked`, `archived`.
- **Infrastructure**: Managed via a Unified Pipeline DB (`~/.hermes/data/unified_pipeline.db`) and a FastAPI backend (port 8090). A sync runner (cron) mirrors state from filesystem/source DBs to the unified view.

### Unified Pipeline Operations
- **API**: `http://localhost:8090` (Stats, Items, Links, Timeline, Promotion).
- **Dashboard**: `http://localhost:8080/pipeline.html` (Pipeline, Kanban, and Agent views).
- **Sync**: `~/.hermes/data/sync_runner.py` runs every 5 minutes.
- **Reference**: See `references/unified-pipeline-technical-spec.md` for schema and adapter patterns.

## Governance Model

| Level | Role | Authority | Escalation |
|-------|------|-----------|------------|
| **Strategist (User)** | Business strategy, roadmap | Final approval | None |
| **Lead Technical Architect** | Cross-domain architecture | Proposes, tactical decisions | User approval |
| **Decision Facilitator** | Conflict detection | Routes conflicts | Lead Architect |
| **Domain Specialists** | Implementation | Domain decisions | Peer review → Facilitator |

## Agent Roster

### Strategic Layer
- **DEV-ARC-LEAD**: Lead Technical Architect

### Coordination Layer
- **DEV-COORD**: Implementation Coordinator
- **DEV-FACIL**: Decision Facilitator

### Domain Execution Layer
- **DEV-IMP-BE**: Backend Implementer (Python/Go/Rust)
- **DEV-IMP-DB**: Database Implementer (SQL/NoSQL/Graph/TSDB)
- **DEV-IMP-FE**: Frontend Implementer (React/Vue)
- **DEV-IMP-OPS**: DevOps Implementer (Docker/K8s/Terraform)
- **DEV-IMP-SEC**: Security Implementer (Auth/Secrets)
- **DEV-IMP-NET**: Network Implementer (OpenZiti/service mesh)
- **DEV-IMP-MOBILE**: Mobile Implementer (iOS/Android, Swift/Kotlin/Flutter/React Native per Lead Architect decision)

### Domain Review Layer
- **DEV-REV-BE**: Backend Reviewer
- **DEV-REV-DB**: Database Reviewer
- **DEV-REV-FE**: Frontend Reviewer
- **DEV-REV-SEC**: Security Reviewer
- **DEV-REV-OPS**: DevOps Reviewer
- **DEV-REV-NET**: Network Reviewer
- **DEV-REV-MOBILE**: Mobile Reviewer (platform guidelines, app store compliance, battery/memory optimization, offline/sync patterns)

### Support Layer
- **DEV-REQ**: Requirements Analyst
- **DEV-DOC**: Documentation Writer
- **DEV-QA**: QA Engineer
- **DEV-RCA**: Root Cause Analyst

## Workflow

1. Requirements Analyst creates spec
2. Lead Architect reviews → proposes to User
3. User approves/revises
4. Coordinator creates parallel tasks
5. Domain Implementers work
6. Domain Reviewers validate (post-commit)
7. Documentation Writer updates docs
8. QA Engineer validates
9. Merge/Deploy
10. Auto-rollback on failure

## Technical Standards

### Languages
- **Backend**: Python (default), Go (high throughput), Rust (security)
- **Frontend**: TypeScript/React/Vue (flexible)

### Databases
- SQL: PostgreSQL
- NoSQL: MongoDB/Couchbase
- Graph: Neo4j/Dgraph
- Time-series: InfluxDB/TimescaleDB
- Ledger: Hyperledger/Ethereum (when needed)

### Repository Structure
```
hermes-devorg/
├── domains/
│   ├── backend-api/
│   ├── database/
│   ├── frontend/
│   ├── devops/
│   ├── security/
│   └── networking/
├── shared/
├── docs/
└── scripts/
```

### Testing Thresholds (Post-Commit)

**Stage 1:**
- Pre: Linting, unit tests (>80%), security scan
- Post: Integration tests, container build
- Rollback: Test fail, CVSS >7, build fail

**Stage 2:**
- Add: Contract tests, load tests, migration dry-run
- Rollback: Health fail (>2min), error rate >1% (>5min), latency breach

**Stage 3:**
- Add: Chaos tests, soak tests, multi-region failover

### Documentation Requirements
- Per change: README, API docs (OpenAPI), inline comments
- Per feature: User docs, runbooks, observability guide
- Continuous: Data flow diagrams, ADRs, troubleshooting guides

## Design Principles

1. Modular compartmentalization
2. Technology layering by domain
3. Scalability by design (quick pivots)
4. Contract-first APIs
5. Feature flags for gradual enablement
6. Backward-compatible migrations
7. Observability by default

## LIVE Execution Patterns

### The Core Problem
`delegate_task` is a **runtime-injected tool**, not a Python module. When code runs:
- **Inside Hermes agent loop**: `delegate_task` exists in globals, injected by tool orchestration
- **In subprocess/standalone**: Tool not available, must use `--mode mock`

### Solution: Context Detection Bridge

Create helpers that detect runtime context and route appropriately:

```python
def _in_hermes_context() -> bool:
    """Detect if running inside Hermes agent environment."""
    # Check 1: Tool injected in globals (agent loop)
    if 'delegate_task' in globals():
        return True
    # Check 2: Environment marker
    if os.environ.get('HERMES_CONTEXT') == '1':
        return True
    # Check 3: hermes_tools module available (execute_code sandbox)
    try:
        __import__('hermes_tools')
        return True
    except ImportError:
        pass
    return False

def _get_delegate_task():
    """Get delegate_task function based on context."""
    if 'delegate_task' in globals():
        return globals()['delegate_task']
    try:
        from hermes_tools import delegate_task
        return delegate_task
    except ImportError:
        return None
```

### Method 1: Direct Tool Call (✅ Works)
When responding to user, call `delegate_task` directly:

```python
# In Hermes agent response context, delegate_task is available
delegate_task(
    goal="You are DEV-IMP-BE. Create Python CLI tool...",
    context={"project_path": "/path/to/project"},
    toolsets=["file", "terminal"]
)
```

### Method 2: Module with LIVE Mode (✅ Fixed)
For reusable modules (bootstrapper, workflows), use context detection:

```python
class ProjectBootstrapper:
    def __init__(self, mode="mock"):
        self.mode = mode
    
    def run(self):
        if self.mode == "live":
            if not _in_hermes_context():
                raise RuntimeError(
                    "LIVE mode requires Hermes context. "
                    "Use --mode mock for standalone testing."
                )
            delegate_task = _get_delegate_task()
            # Now call delegate_task with DevOrg context
            result = delegate_task(goal=..., context=...)
```

**Key Insight**: Standalone execution (python bootstrapper.py) cannot access Hermes tools. Must be run via `execute_code` or from Hermes agent loop.

### Registry Multi-Council Extension

To support other councils (Security, Research, Operations, PMOrg) sharing the DevOrg registry:

**1. Schema Update** (`registry-schema.sql`):
```sql
ALTER TABLE agents ADD COLUMN council TEXT NOT NULL DEFAULT 'devorg';
CREATE INDEX idx_agents_council ON agents(council);
CREATE INDEX idx_agents_council_status ON agents(council, status);
```

**2. Model Update** (`models.py`):
```python
class AgentRegistration(BaseModel):
    agent_id: str = Field(...)
    name: str = Field(...)
    council: str = Field(default="devorg")  # devorg, security, research, operations, pmorg
    # ... other fields
```

**3. Migration Handling** (`registry.py`):
```python
def _apply_migrations(self):
    with self._connection() as conn:
        try:
            conn.execute("SELECT council FROM agents LIMIT 1")
        except sqlite3.OperationalError:
            conn.execute("ALTER TABLE agents ADD COLUMN council TEXT NOT NULL DEFAULT 'devorg'")
            conn.commit()
```

**4. Council-Aware Queries**:
```python
def list_agents(self, council: Optional[str] = None) -> list[dict]:
    query = "SELECT * FROM agents WHERE 1=1"
    params = []
    if council:
        query += " AND council = ?"
        params.append(council)
    # ... execute

def list_councils(self) -> list[str]:
    rows = conn.execute("SELECT DISTINCT council FROM agents ORDER BY council")
    return [row["council"] for row in rows]
```

### Registry Management
Before LIVE runs, clear stale agents:
```bash
cd ~/.hermes/devorg && sqlite3 registry.db "DELETE FROM agents"
```

The `agents.tag` column has UNIQUE constraint - new runs fail if old agents exist.

### Agent Result Timing (LIVE Mode)
| Agent | Typical Duration | Notes |
|-------|-----------------|-------|
| DEV-IMP-BE | 8-12 min | Code gen, file creation, python -c validation |
| DEV-QA | 3-5 min | Test writing, pytest execution |
| DEV-REQ | 2-3 min | Requirements analysis, markdown generation |

### Troubleshooting LIVE Mode
| Symptom | Cause | Fix |
|---------|-------|-----|
| `delegate_task not available` | Running standalone, not in Hermes loop | Use `_in_hermes_context()` check, or run via `execute_code` |
| UNIQUE constraint failed: `agents.tag` | Stale agents in registry | `DELETE FROM agents` in SQLite |
| `NotImplementedError` from spawner | spawner.py has placeholder | Use context detection bridge instead of spawner import |
| Empty terminal output | Subprocess PATH differs | Use absolute paths, pre-create directories |
| Slow/no progress | Model generating too much | Constrain goals, add max_iterations |
| Subagent times out at 600s with incomplete build | Normal for complex builds | **First**: check filesystem for files produced before timeout. **Then**: dispatch fix subagent for missing files, or complete manually if only 1-2 files remain |
| Frontend subagent times out with missing JS/CSS | Excessive styling detail work | Complete missing files manually; they are usually simpler than the produced files

### Wave Execution Pattern (Complex Builds)
For multi-file backend builds (FastAPI + DB + tests + Docker):

1. **Wave 1 — Spawn (3 concurrent max)**: Kick `delegate_task` subagents for backend A, backend B, ops simultaneously
2. **Wave 2 — Integrate**: Orchestrator verifies builds, installs missing deps, fixes tests, patches naming mismatches, runs pytest
3. **Wave 3 — Frontend**: Only after backends pass all tests

**Timeout reality**: 600s `delegate_task` limit produces ~80% of code for complex builds. Budget for post-subagent integration work.

**Frontend builds timeout too**: HTML/CSS/JS subagents often spend excessive time on styling details and hit 600s before completing all files. This is not just a backend problem. Always check the filesystem after timeout to see which files were produced.

**Claude Code parallel limits**: Running multiple `claude -p` concurrently hits account rate limits (`"You've hit your limit"`). **Do not use Claude Code for parallel builds.** Route all implementation work to DevOrg subagents via `delegate_task`.

**User preference**: When a DevOrg plan exists, route implementation to DevOrg subagents. User will correct if Claude Code shortcuts are proposed instead.

### Common Errors and Solutions

**Error:** `RuntimeError: delegate_task not available in standalone mode`
**Fix:** Call bootstrapper from Hermes agent loop via `execute_code`, or use `--mode mock`

**Error:** `sqlite3.IntegrityError: UNIQUE constraint failed: agents.tag`
**Fix:** Registry has stale agents from previous runs. Clear with:
```bash
sqlite3 ~/.hermes/devorg/registry.db "DELETE FROM agents"
```

**Error:** Subagent creates empty files or hangs on terminal
**Cause:** delegate_task subagents sometimes have different working directory/env
**Fix:** Pass absolute paths in context, validate file operations succeeded

**Error:** Subagent times out at 600s with incomplete build
**Fix:** Normal for complex builds. Proceed to Wave 2 — orchestrator completes integration, tests, and fixes

## Future Considerations

- OpenZiti multi-region agent networking
- Async task delegation protocol
- Distributed state synchronization
- Data residency compliance
- Bootstrapper v3 with proper Hermes tool integration

## Delegation Pipeline (Two-Node Architecture, LIVE)

The async delegation protocol is deployed across **two or more nodes**.
Each node runs its own scanner, maintains its own queue, and delegates locally
via `delegate_task` with per-agent model routing.

```
PMOrg Controller API
        │
        ├── Node A scanner (cron /5min, local SQLite)
        │   └── route_to_node(epic, "node-a")
        │       └── delegation_queue.json (Node A)
        │           └── devorg-delegation-consumer skill
        │               └── delegate_task → devorg-model-router plugin
        │
        └── Node B scanner (cron /5min, PMOrg API over HTTP)
            └── route_to_node(epic, "node-b")
                └── delegation_queue.json (Node B)
                    └── devorg-delegation-consumer skill
                        └── delegate_task → devorg-model-router plugin
```

**Components per node:**
- `delegation_scanner.py` — scans for ready epics, writes queue
- `delegation_queue.json` — queue file consumed at session start
- `devorg-delegation-consumer` skill — session-side consumer, calls `delegate_task`
- `devorg-model-router` plugin — per-agent model selection at delegation time

**Routing predicate:** `route_to_node(epic, node_id)` — single evolution point
- Phase 1 (current): `agent_id` match
- Phase 2: capability-based routing via `node_capabilities` table
- Phase 3: queue-depth-aware load balancing

### Multi-Node Delegation Architecture (Phase 1 COMPLETE)

Phase 1 is deployed and validated. Each node runs its own delegation scanner that
queries the PMOrg controller and writes to its local queue.

See `references/delegation-scanner-deployment.md` for the full deployment
procedure including scanner script structure, wrapper script, cron setup,
and validation steps.

**Node-to-node routing:**
```
Node A Scanner:  route_to_node = lambda epic: epic.agent_id == "node-a"
Node B Scanner:  route_to_node = lambda epic: epic.agent_id == "node-b"
```

**Worker node scanner differences:**
- Queries PMOrg controller API over HTTP (no local PMOrg DB)
- Filters assignments by the node's `agent_id`
- Writes to its own `~/.hermes/devorg/delegation_queue.json`
- Node's agent session reads queue → `delegate_task` → devorg-model-router plugin fires

### Phased Evolution Path

The `route_to_node()` predicate is the single evolution point:

- **Phase 1 (current):** `agent_id` match — manual assignment in PMOrg
- **Phase 2:** Add `node_capabilities` table to PMOrg DB. Route by `assigned_council` → node capability lookup. Scales to N nodes without manual assignment.
- **Phase 3:** Add queue-depth awareness. Route to least-loaded capable node. Includes failover for offline nodes.

**What never changes between phases:** queue format (`delegation_queue.json`),
consumer skill (`devorg-delegation-consumer`), plugin (`devorg-model-router`),
and `delegate_task` path. Only the scanner's predicate function evolves.

## Per-Agent Model Routing During Delegation

Per-agent model routing is **LIVE**. The `resolve_delegation_model` hook
and `devorg-model-router` plugin are installed and verified.

**What's live:**
- `resolve_delegation_model` hook in `VALID_HOOKS` + `delegate_tool.py`
- `devorg-model-router` plugin at `~/.hermes/plugins/devorg-model-router/`
- 63 agent keyword mappings → ModelRouter selects per-agent models from `models.yaml`
- Per-task routing: tasks can include `agent_id` field to bypass keyword matching
- Fallback chain injection: plugin returns fallback models in Hermes `AIAgent.fallback_model` format
- Config: `plugins.enabled: [devorg-model-router]` in config.yaml

**Test results:**
- 70/70 plugin tests passing
- 59/59 model router tests passing
- Live integration verified: "Security review" → security_auditor → model selection with fallback chain

**Deployment package:** `~/.hermes/packages/devorg/` — install.sh, README. See
`references/multi-node-deployment-procedure.md` for the full deployment procedure.

**No cron jobs for routing** — routing fires during task delegation (per-agent
model selection at spawn time), NOT via scheduled jobs.