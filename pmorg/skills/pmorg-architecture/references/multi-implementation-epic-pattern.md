---
type: Reference
title: Multi Implementation Epic Pattern
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Multi-Implementation-Epic PMOrg Pattern — Reference

## When to use

Use this pattern when a user hands you a roadmap with **multiple priority tiers** (e.g., P0, P1, P2) and says "put it into PMOrg and delegate/parallelize." Don't collapse everything into one `implement` epic.

## Epic split by priority

```text
E1: assess / discovery
E2: plan / architecture
E3: implement — P0 core parity
E4: implement — P1 hardening
E5: operational_monitoring
E6: documentation
E7: retro
```

The canonical pattern (E3 until completion before E4) is optional — you can run E3 and E4 in parallel once architecture (E2) is done, **provided** dependencies between them are few and tests are run after each wave.

## SQL template

```sql
INSERT INTO pm_projects (project_id, project_name, pattern_type, status, epic_count, start_date, target_date, notes)
VALUES ('proj_<slug>_001', '<Name>', 'technical', 'in_progress', 7, date('now'), '<target>', '<scope>');

INSERT INTO pm_epics (epic_id, project_id, epic_name, pattern_stage, status, assigned_council, notes)
VALUES
  ('epic_<slug>_01', 'proj_<slug>_001', 'E1: Requirements & Gap Refinement', 'assess', 'in_progress', 'DEV-REQ', '...'),
  ('epic_<slug>_02', 'proj_<slug>_001', 'E2: Architecture & Interface Design', 'plan', 'pending', 'DEV-ARC-LEAD', '...'),
  ('epic_<slug>_03', 'proj_<slug>_001', 'E3: <P0 Core Implementation>', 'implement', 'pending', 'DEV-IMP-LEAD', '...'),
  ('epic_<slug>_04', 'proj_<slug>_001', 'E4: <P1 Hardening Implementation>', 'implement', 'pending', 'DEV-IMP-LEAD', '...'),
  ('epic_<slug>_05', 'proj_<slug>_001', 'E5: Operational Monitoring & Regression Testing', 'operational_monitoring', 'pending', 'OPS-COUNCIL', '...'),
  ('epic_<slug>_06', 'proj_<slug>_001', 'E6: Documentation & Runbooks', 'documentation', 'pending', 'DEV-DOC', '...'),
  ('epic_<slug>_07', 'proj_<slug>_001', 'E7: Retrospective', 'retro', 'pending', 'PM-PROCESSENGINEER', '...');
```

## Parallel execution waves after architecture

### Wave 1 — Shared infrastructure (one subagent)
- `app/policy.py` multi-profile + phase support
- `app/scanners/base.py` `ScanContext` extension
- `app/main.py` output-scanning path

### Wave 2 — Independent P0 scanners (parallel)
- Subagent A: `app/scanners/indirect_injection.py` + tests
- Subagent B: `app/scanners/groundedness.py` + tests
- Subagent C: `app/scanners/output_*.py` wrappers + tests (only if not already covered by Wave 1 output path)

### Wave 3 — P1 features (parallel)
- Subagent D: `BlocklistScanner` + tests
- Subagent E: red-team CLI
- Subagent F: ML plugin interface or SDKs

## Dependency rule for parallel scanner implementation

Only **one** subagent per wave modifies shared infrastructure. Scanner subagents create **new files only** plus their own tests.

## Verification after each wave

```bash
cd <PROJECT_DIR>
.venv/bin/python -m pytest tests/ -q
```

Install into project venv if needed:

```bash
.venv/bin/pip install -r requirements.txt
```

## Status-file cadence

After each wave, update `PROJECT_STATUS.md`:
- complete/in_progress/pending epics
- latest pass count
- next milestone
