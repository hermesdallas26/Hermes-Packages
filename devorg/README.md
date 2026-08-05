# DevOrg — Multi-Agent Software Development Organization

Portable package for deploying the DevOrg multi-agent development system on any Hermes node.

## What It Is

The DevOrg is a multi-agent software development organization with:
- **Lead Architect** — cross-domain architecture decisions
- **Domain Implementers** — backend, database, frontend, devops, security, networking, mobile
- **Domain Reviewers** — post-commit review per domain
- **Support agents** — requirements analyst, documentation writer, QA engineer, root cause analyst
- **Per-agent model routing** — each agent gets its optimal model

## Prerequisites

- Hermes Agent installed
- OpenRouter API key (for model access)
- PMOrg controller running (for project/epic tracking)

## Install

```bash
bash install.sh
```

## Contents

| Directory | Purpose |
|-----------|---------|
| `skills/` | devorg-architecture + devorg-delegation-consumer skills |
| `plugins/` | devorg-model-router plugin (per-agent model selection) |
| `agents/` | delegation_scanner.py (scans PMOrg for ready epics) |
| `dashboard/` | DevOrg work tracking dashboard |
| `cron/` | Cron job installer |

## Post-Install

1. Enable the plugin in `~/.hermes/config.yaml`:
   ```yaml
   plugins:
     enabled:
       - devorg-model-router
   ```

2. Install cron jobs:
   ```bash
   bash cron/install.sh
   ```

3. The delegation scanner reads PMOrg epics and writes to `delegation_queue.json`.
   At session start, the `devorg-delegation-consumer` skill reads this queue and
   dispatches work via `delegate_task` with per-agent model routing.
