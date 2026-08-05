---
type: Reference
title: Multi Node Deployment Procedure
description: Reference document for devorg-architecture skill — deploying DevOrg model routing to a new Hermes node
tags: [reference]
okf_version: "0.1"
---

# Multi-Node DevOrg Routing Deployment Procedure

Procedure for deploying DevOrg model routing to a new Hermes node.

## Prerequisites

- Target node has Hermes Agent installed with a venv (or system Python 3 with PyYAML)
- Target node has `OPENROUTER_API_KEY` in `~/.hermes/.env`
- Target node's Hermes repo is on `main` or a release tag (not on the fork branch yet)
- Deployment package at `~/.hermes/packages/devorg/` on the coordinator node

## Step 1: Set Up Git Branch on Target Node

The `feat/resolve-delegation-model-hook` branch only exists on the
`hermesdallas26/hermes-agent` fork. The target node's repo has only
`origin` (NousResearch upstream). You need to:

1. Add the fork as a remote:
```bash
ssh <node> "cd ~/.hermes/hermes-agent && \
  git remote add fork https://github.com/hermesdallas26/hermes-agent.git"
```

2. Fetch the branch:
```bash
ssh <node> "cd ~/.hermes/hermes-agent && \
  git fetch fork feat/resolve-delegation-model-hook"
```

3. Create a working branch from current HEAD and cherry-pick the hook commit:
```bash
ssh <node> "cd ~/.hermes/hermes-agent && \
  git checkout -b feat/resolve-delegation-model-hook && \
  git cherry-pick fork/feat/resolve-delegation-model-hook"
```

The cherry-pick should be clean — the commit is small (4 files, 131 lines)
and only touches `hermes_cli/plugins.py`, `tools/delegate_tool.py`, and
two test files.

4. Verify the hook is present:
```bash
ssh <node> "grep resolve_delegation_model ~/.hermes/hermes-agent/hermes_cli/plugins.py && \
  grep resolve_delegation_model ~/.hermes/hermes-agent/tools/delegate_tool.py"
```

## Step 2: Install pytest (if not present)

Some nodes use system Python with PEP 668 (externally-managed).
Use `--break-system-packages`:

```bash
ssh <node> "pip3 install --break-system-packages pytest && \
  python3 -m pytest --version"
```

If the node has a venv, install into the venv instead:
```bash
ssh <node> "~/.hermes/hermes-agent/venv/bin/pip install pytest"
```

## Step 3: Transfer Deployment Package

```bash
# Create target directory
ssh <node> "mkdir -p ~/devorg-routing-pkg"

# Transfer package
scp -r ~/.hermes/packages/devorg/* <node>:~/devorg-routing-pkg/
```

Verify: skills/, plugins/, agents/, dashboard/, install.sh, cron/

## Step 4: Run Dry-Run Check

```bash
ssh <node> "cd ~/devorg-routing-pkg && chmod +x install.sh && ./install.sh --check"
```

All prerequisites should pass. If venv is missing, install checks for
system Python 3 fallback.

## Step 5: Run Full Install

```bash
ssh <node> "cd ~/devorg-routing-pkg && ./install.sh"
```

Installs:
- DevOrg architecture skill → `~/.hermes/skills/devops/devorg-architecture/`
- Delegation consumer skill → `~/.hermes/skills/devops/devorg-delegation-consumer/`
- Model router plugin → `~/.hermes/plugins/devorg-model-router/`
- Delegation scanner → `~/.hermes/devorg/delegation_scanner.py`
- Dashboard → `~/.hermes/devorg/dashboard/index.html`
- Config patched (plugins.enabled includes devorg-model-router)

## Step 6: Run Verification

```bash
ssh <node> "cd ~/devorg-routing-pkg && ./install.sh --verify"
```

Expected:
- Plugin tests passing
- Model router tests passing
- Live integration: plugin loads, agents mapped, hook fires

## Step 7: Restart Gateway

**IMPORTANT:** Check whether the gateway is a system or user service first!

```bash
# Check if system service
ssh <node> "systemctl is-active hermes-gateway 2>/dev/null"

# Check if user service
ssh <node> "systemctl --user is-active hermes-gateway 2>/dev/null"
```

Restart the correct one:
```bash
# If system service:
ssh <node> "sudo systemctl restart hermes-gateway"

# If user service (common on RPi nodes):
ssh <node> "systemctl --user restart hermes-gateway"
```

Verify plugin loaded:
```bash
ssh <node> "grep 'devorg.model.router.*registered' ~/.hermes/logs/agent.log | tail -1"
```

## Pitfalls

1. **Gateway service scope varies per node.** Some nodes use system scope
   (`/etc/systemd/system/`), others use user scope (`~/.config/systemd/user/`
   with Linger=yes). Always check before restarting. Using `sudo systemctl
   restart` on a user service gives "Unit not found."

2. **PEP 668 on system Python.** Newer Debian/RPi nodes have externally-managed
   Python. `pip install` fails without `--break-system-packages`. If the node
   has a venv, use that instead.

3. **SSH config aliases.** Ensure the coordinator has SSH access to the target
   node with proper `~/.ssh/config` entries. Use config aliases, not raw IPs.

4. **Venv path varies.** Some nodes have `~/.hermes/hermes-agent/.venv/`,
   others have `~/.hermes/hermes-agent/venv/`. Check both.

5. **Target node's git repo may be on detached HEAD.** If the target is on a
   release tag (detached HEAD), `git checkout -b <branch>` creates the branch
   from whatever HEAD points to. The cherry-pick still works because the
   commit only adds new code (no conflicts with older base).