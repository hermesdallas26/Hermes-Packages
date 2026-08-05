---
type: Reference
title: Codex Monthly Audit Pattern
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Codex Monthly System & Documentation Audit Pattern

**Purpose:** Periodically discover the ground-truth state of all managed nodes (software, services, network, configs), compare against documentation/wikis, classify discrepancies, and drive remediation.

**Scope:** Local node + remote nodes over SSH (Hermes-SI, HERMES_CONTROLLER_NODE, or equivalents).

---

## Audit Pipeline

```
Discovery (per node) → Diff against Docs → Classify → Persist → Report → Remediate
```

### Discovery Modules

| Module | What It Collects | Output Format |
|--------|-----------------|---------------|
| Software Inventory | apt packages, pip packages, pipx packages, Docker images/containers | JSONL |
| Service Inventory | systemd units, enabled/disabled state, active/inactive, Hermes cron jobs | JSONL |
| Network Inventory | Interfaces, IP addrs, routes, iptables/nftables rules, OpenZiti services | JSONL |
| Config Inventory | File paths, mtimes, hashes (content not stored) | JSONL |

### Discrepancy Classification

| Severity | Rule | Auto-Action |
|----------|------|-------------|
| **critical** | Security-affected: firewall change, new privileged service, secret permission drift | Flag for immediate manual review |
| **high** | Major version bump, new critical service, network topology change | Flag for manual review within 24h |
| **medium** | Minor version bump, config file mtime change, new non-critical package | Include in monthly report |
| **low** | Patch-level version bump, documentation formatting gap | Auto-update if safe per matrix |

### Auto-Update Safety Matrix

| Change Type | Auto-Approve | Condition |
|-------------|-------------|-----------|
| apt patch version | YES | non-critical package, no reboot required |
| pip patch version | YES | non-critical package |
| pipx patch version | YES | non-critical package |
| Docker image tag patch | YES | non-critical image |
| firewall rule change | **NO** | always manual |
| new systemd service | **NO** | always manual |
| new cron job | **NO** | always manual |
| sudoers change | **NO** | always manual |
| secret permission change | **NO** | always manual |
| network topology change | **NO** | always manual |

### Report Output

- `YYYY-MM-DD_discrepancies.md` — human-readable discrepancy report with severity grouping
- `YYYY-MM-DD_audit_state.jsonl` — raw discovery data for archival/comparison
- Health status published to `ops.db.service_health` and Valkey `hermes:ops:health`

---

## Implementation Structure

```
~/.hermes/projects/codex-monthly-audit/
├── discovery/           # Raw JSONL outputs
├── design/              # Architecture docs, output format specs
├── implementation/
│   ├── codex_audit.py       # Main orchestrator
│   ├── health_check.py      # Ops monitoring hook
│   └── report_gen.py        # Markdown report generator
├── runbooks/
│   ├── CODEX_SKILL.md       # Human operator runbook
│   └── codex_cron.sh        # Cron setup script
├── snapshots/           # Git-tracked baseline snapshots
└── reports/             # Generated discrepancy reports
```

### Key Files

**`codex_audit.py`** — Core engine (~600–700 lines)
- `run_discovery()` — SSH to each node, collect inventories
- `load_wiki_state()` — Parse wiki pages for expected state
- `diff_and_classify()` — Compare discovery vs documentation
- `auto_update_safe_changes()` — Apply patch-level updates per safety matrix
- `generate_report()` — Write discrepancy markdown

**`health_check.py`** — Operational monitoring
- Reports `overall_status` (up/down/degraded) to `ops.db`
- Publishes to Valkey `hermes:ops:health`
- Writes `monitoring_state.json` for dashboard scraping

---

## Cron Scheduling

```bash
# Monthly audit — 1st of every month at 03:00 UTC
hermes cron create --name codex-monthly-audit "0 3 1 * *" \
  --script codex_audit_wrapper.py --no-agent --deliver local

# Health check — every 5 minutes (no-agent for reliability)
hermes cron create --name codex-health-check "*/5 * * * *" \
  --script codex_health_wrapper.py --no-agent --deliver local
```

**Wrapper scripts** live in `~/.hermes/scripts/` and simply `chdir` into the project directory before invoking the implementation module.

**Why `--no-agent`:** The audit must run deterministically as Python; LLM variability in a monthly cron is unacceptable and introduces non-deterministic behavior.

---

## Multi-Node Discovery via SSH

The audit engine connects to remote nodes using pre-authorized SSH keys:

```python
NODES = {
    "HERMES_NODE": {"host": "localhost", "key": None},
    "HERMES_SI_NODE": {"host": "HERMES_SI_IP", "key": "~/.ssh/HERMES_NODE"},
    "HERMES_CONTROLLER_NODE": {"host": "HERMES_CONTROLLER_NODE", "key": "~/.ssh/HERMES_CONTROLLER_NODE"},
}
```

Each node runs shell commands for discovery; output is streamed back and parsed into JSONL. Discovery must be idempotent and read-only — it never mutates system state.

**SSH key requirement:** Keys must be pre-authorized on remote nodes before automated collection begins. See `references/remote-node-monitoring.md` for the SSH key setup procedure.

---

## Integration with PMOrg

Track the audit capability itself as a PMOrg `technical` project with mandatory epics:

| Epic | Stage | Deliverable |
|------|-------|-------------|
| E1 | assess | Discovery scripts + baseline JSONL |
| E2 | plan | Pipeline architecture + output format spec |
| E3 | implement | `codex_audit.py` + health checks |
| E4 | operational_monitoring | Cron jobs + ops.db registration |
| E5 | documentation | `CODEX_SKILL.md` + runbooks |
| E6 | retro | Calibration after first live run |

---

## Lessons Learned

1. **Subagent delegation for discovery works, but timeouts happen.** Discovery across 3 nodes via `delegate_task` produces useful output but can exceed 600s. Fallback: direct shell execution with `ssh -o BatchMode=yes`.
2. **Use `--no-agent` for cron reliability.** The audit must run deterministically as Python; LLM variability in a monthly cron is unacceptable.
3. **Health check circularity avoided.** The audit's own health check writes to `ops.db` (monitored by host-level watchdogs), not to itself.
4. **Schema quirks matter.** `apt list --installed` output format varies by locale; force `C` locale (`LANG=C apt list --installed`).
5. **Git commit before doc mutation.** Always snapshot docs before auto-updating so rollback is possible via `git reset --hard`.
6. **Discovery must be read-only.** Never install packages or change service states during the discovery phase. Mutation happens only in the remediate phase after classification.
