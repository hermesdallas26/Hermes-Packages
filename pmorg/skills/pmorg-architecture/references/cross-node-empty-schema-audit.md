---
type: Reference
title: Cross Node Empty Schema Audit
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-12T13:04:31Z
node: hermes-dallas
okf_version: "0.1"
---

# Cross-Node Empty-Schema Audit Pattern

Reference for auditing PMOrg database state across distributed Hermes nodes.

## Context

During multi-node PMOrg / agent-orchestration projects, a central controller may
receive schema migrations (e.g., `pm_agents`, `pm_audit_log`, `pm_assignments`) as
part of an Epic 2 (Design) deliverable. It is easy to assume the controller DB is
"ready for API build" because `.tables` shows the expected schema. However, the
 tables may contain zero rows while the legacy local node holds all live data.

## Audit Pattern

Run these checks **in order** against every relevant node:

### 1. Does the DB file exist?
```bash
ls -lh ~/.hermes/research_council/research.db   # Dallas / Controller
ls -lh ~/.hermes/pmorg.db                       # Legacy PMOrg path
```

### 2. Does the schema include the expected tables?
```sql
SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'pm_%';
```

### 3. Are the tables populated?
```sql
SELECT COUNT(*) FROM pm_projects;
SELECT COUNT(*) FROM pm_epics;
SELECT COUNT(*) FROM pm_tasks;
SELECT COUNT(*) FROM pm_agents;        -- orchestration tables
SELECT COUNT(*) FROM pm_audit_log;
SELECT COUNT(*) FROM pm_assignments;
```

### 4. Compare across nodes
Build a quick report from SSH queries on each node, then diff the population
counts. A controller with schema but 0 rows means **migration is still required**.

## Decision Matrix

| Controller Schema | Controller Rows | Dallas Rows | Interpretation | Next Action |
|---|---|---|---|---|
| Missing | — | Yes | Schema not yet deployed | Deploy E2 DDL |
| Present | 0 | Yes | Schema deployed, data lives locally | Plan E4 migration |
| Present | >0 | Yes | Partial migration or dual-write | Audit for conflicts |
| Present | >0 | 0 | Controller is source of truth | Normal state |

## Historical Precedent

**Session:** 2026-07-01, `proj_agent_orchestration_001`
- **Dallas:** 34 projects, 218 epics in local `research.db`. Active PMOrg cron.
- **Controller:** `research.db` existed with `pm_agents`, `pm_audit_log`,
  `pm_assignments` tables from E2 design spec — **all at 0 rows**.
- **Hermes-SI:** No PMOrg files or DB found. Standard hermes-agent only.
- **Implication:** E3 (Build API on controller) can start, but E4 (Migrate data
  from Dallas → controller) is still a hard dependency for SI onboarding.

## Pitfall: Trusting Context Summary Claims

When resuming a project from a compacted context summary, the summary may claim that
schema is "deployed on controller" or "DB ready". Always re-verify row counts via
SSH before planning next epics.
