---
type: Reference
title: Remote Node Backup Orchestration
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Remote Node Backup Orchestration

Two-layer backup coverage for managed remote nodes (e.g., Hermes-SI, HERMES_CONTROLLER_NODE).

## Architecture

```
┌─────────────────┐     SSH      ┌─────────────────┐
│  Hermes-Dallas  │ ◄──────────► │  Remote Node    │
│  (central)      │              │  (e.g. SI)      │
│                 │              │                 │
│  ops.db         │              │  Local tar.zst  │
│  (backup_history│              │  backups        │
│   with node=si) │              │  (7-day retention)
│                 │              │                 │
│  Git repo       │              │  Cron: 0 2 * * *│
│  (config snap-  │              │                 │
│   shots via SSH)│              │                 │
└─────────────────┘              └─────────────────┘
```

**Layer 1 — Local Full Backup (on remote node):**
- `backup_hermes_daily.sh` (tar.zst, exclusions for venvs/cache/models)
- Runs daily at 02:00 via user crontab
- Keeps 7 daily backups in `~/.hermes/backups/`
- Logs to `~/.hermes/logs/hermes_backup.log`

**Layer 2 — Remote Config Validation (from Dallas):**
- `si_backup_validator.py` (or `<node>_backup_validator.py`)
- SSH into remote, pull critical config files
- Store in local git repo (`ops_council/backups_<node>/`)
- Validate with `git fsck` + critical file presence checks
- Record result in `ops.db` `backup_history` with `node='<node-name>'`
- Runs daily at 07:30 (after Dallas local backup at 07:00)

## Discovery: Check ALL Cron Locations

Before declaring a node has no backups, check every location:

```bash
ssh <node-alias> '
  echo "=== user crontab ===" && crontab -l | grep -i backup || true
  echo "=== /etc/crontab ===" && sudo cat /etc/crontab 2>/dev/null | grep -i backup || true
  echo "=== /etc/cron.d ===" && ls /etc/cron.d/ 2>/dev/null | grep -i backup || true
  echo "=== /etc/cron.daily ===" && ls /etc/cron.daily/ 2>/dev/null | grep -i backup || true
  echo "=== /etc/cron.weekly ===" && ls /etc/cron.weekly/ 2>/dev/null | grep -i backup || true
  echo "=== systemd timers ===" && systemctl list-timers --all 2>/dev/null | grep -i backup || true
'
```

**Pitfall:** Only checking `crontab -l` misses system-level cron entries in `/etc/cron.d/` or systemd timers.

## Deploy Local Full Backup to Remote Node

### 1. Ensure directories exist
```bash
ssh <node-alias> 'mkdir -p ~/.hermes/scripts ~/.hermes/backups ~/.hermes/logs'
```

### 2. Copy script
```bash
scp -i ~/.ssh/<node-key> ~/.hermes/scripts/backup_hermes_daily.sh <node-alias>:~/.hermes/scripts/
ssh <node-alias> 'chmod +x ~/.hermes/scripts/backup_hermes_daily.sh'
```

### 3. Add cron entry
```bash
ssh <node-alias> '(crontab -l 2>/dev/null; echo "# Hermes-<Node> Daily Full Backup"; echo "0 2 * * * /home/<user>/.hermes/scripts/backup_hermes_daily.sh >> /home/<user>/.hermes/logs/hermes_backup.log 2>&1") | crontab -'
```

### 4. Verify
```bash
ssh <node-alias> 'crontab -l | grep -i backup'
ssh <node-alias> '~/.hermes/scripts/backup_hermes_daily.sh'
ssh <node-alias> 'ls -lh ~/.hermes/backups/ && tail ~/.hermes/logs/hermes_backup.log'
```

## Deploy Remote Config Validator on Dallas

### 1. Adapt `si_backup_validator.py` template

Copy `~/.hermes/scripts/si_backup_validator.py` and update:
```python
SSH_KEY = Path.home() / ".ssh" / "<node-key>"
SSH_USER = "<remote-user>"
SSH_HOST = "<ip-or-alias>"
NODE_NAME = "<canonical-node-name>"  # e.g., "HERMES_SI_NODE"
BACKUP_DIR = HERMES_HOME / "ops_council" / "backups_<node>"
RESTORE_TEST_DIR = HERMES_HOME / "ops_council" / "restore_tests_<node>"
```

### 2. Ensure executable
```bash
chmod +x ~/.hermes/scripts/<node>_backup_validator.py
```

### 3. Add Dallas cron entry
```bash
# Run after Dallas local backup (07:00) to avoid I/O contention
(crontab -l 2>/dev/null; echo ""; echo "# <Node> Remote Config Backup Validator"; echo "30 7 * * * /home/<user>/.hermes/scripts/<node>_backup_validator.py --full >> /home/<user>/.hermes/ops/logs/<node>_verifier_cron.log 2>&1") | crontab -
```

### 4. Verify
```bash
python3 ~/.hermes/scripts/<node>_backup_validator.py --full
sqlite3 ~/.hermes/ops_council/ops.db "SELECT node, status, completed_at, validation_status FROM backup_history WHERE node='<node-name>' ORDER BY completed_at DESC LIMIT 3;"
```

## Backup Targets for Config Validator

Standard critical files to pull from remote nodes:
```python
BACKUP_TARGETS = [
    ("/etc/ssh/sshd_config", "file"),
    ("/etc/fstab", "file"),
    ("/etc/hosts", "file"),
    ("/etc/crontab", "file"),
    ("/etc/apt/sources.list", "file"),
    ("/etc/apt/sources.list.d/", "dir"),
    ("/home/<user>/.bashrc", "file"),
    ("/home/<user>/.profile", "file"),
    ("/home/<user>/.gitconfig", "file"),
    ("/home/<user>/.hermes/config.yaml", "file"),
    ("/home/<user>/.hermes/skills", "dir"),
]
```

## Database Schema Note

The `backup_history` table must have a `node` column (added in multi-node schema migration):
```sql
ALTER TABLE backup_history ADD COLUMN node TEXT DEFAULT 'HERMES_NODE';
```

Queries for daily briefing integration:
```sql
-- Latest backup per node
SELECT node, MAX(completed_at) as last_backup, validation_status
FROM backup_history
GROUP BY node;

-- SI-specific history
SELECT completed_at, status, validation_status, size_bytes
FROM backup_history
WHERE node = 'HERMES_SI_NODE'
ORDER BY completed_at DESC
LIMIT 5;
```

## Troubleshooting

### Validator shows "No changes" every day
This is normal if remote config hasn't changed. The git repo only commits when files differ. Validation still runs and records success.

### Validator fails with "Permission denied"
Check SSH key permissions (`chmod 600 ~/.ssh/<node-key>`) and that the key is authorized on the remote node.

### ops.db shows old backup date
If `backup_history` for a node hasn't been updated in days, the validator cron may be missing or failing. Check:
1. `crontab -l | grep <node>` on Dallas
2. `tail ~/.hermes/ops/logs/<node>_verifier_cron.log`
3. Run validator manually: `python3 ~/.hermes/scripts/<node>_backup_validator.py --full`

### Local backup on remote node not running
Check remote node:
1. `ssh <node> 'crontab -l | grep backup'`
2. `ssh <node> 'cat ~/.hermes/logs/hermes_backup.log'`
3. `ssh <node> 'ls -la ~/.hermes/backups/'`
4. Test manually: `ssh <node> '~/.hermes/scripts/backup_hermes_daily.sh'`
