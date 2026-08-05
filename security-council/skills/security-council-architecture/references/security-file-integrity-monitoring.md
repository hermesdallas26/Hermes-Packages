---
type: Reference
title: Security File Integrity Monitoring
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

<!-- Merged from security/file-integrity-monitoring during curator consolidation pass -->

---
name: file-integrity-monitoring
description: |
  Implement file integrity monitoring with git-based audit trails. Monitors critical
  configuration files for changes, creates security findings when modifications are
  detected, and uses git for change tracking and baseline management.

trigger: file integrity, FIM, config monitoring, baseline, hash monitoring
category: security
tags: [security, file-integrity, monitoring, audit, baseline, config-management]
version: 1.0.0
---

# File Integrity Monitoring with Git Audit Trail

## Purpose

File integrity monitoring (FIM) detects unauthorized changes to critical configuration files. While Security Council Sentinel can monitor file hashes and create findings, the lack of historical context makes it difficult to determine if a change was legitimate or malicious.

This approach adds **git tracking** to provide:
- **Audit history** - See exactly what changed via `git diff`
- **Change attribution** - Who/what made the change (when combined with git commits)
- **Easy baseline updates** - Update sentinel baselines after approved changes

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  File Integrity Monitoring with Git Audit Trail             │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  Sentinel Monitor              Git Repository               │
│  ────────────────              ─────────────                │
│  1. Calculate MD5 hash         • Tracks config.yaml         │
│  2. Compare to baseline        • Tracks schema files        │
│  3. Detect change              • .gitignore excludes        │
│        ↓                          logs, secrets, cache      │
│  4. Create SEC-XXX finding                                  │
│        ↓                         Baseline Update Script     │
│  5. Alert user                   ─────────────────────      │
│        ↓                         • Recalculates MD5         │
│  6. User reviews via               for monitored files      │
│     git diff                     • Updates fs_baselines.json│
│        ↓                                                    │
│  7. Mark finding resolved                                   │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

## Implementation

### Step 1: Initialize Git Repository

```bash
cd ~/.hermes
git init
git config user.email "your@email.com"
git config user.name "Your Name"
```

### Step 2: Create .gitignore

Exclude files that shouldn't be tracked (secrets, logs, caches, large binaries):

```bash
cat > .gitignore << 'EOF'
# Skip large/generated files
models_dev_cache.json
state.db*
*.log
logs/
sessions/
cache/
venv/
__pycache__/

# Skip secrets
google_token.json
service-account.json
*.key
*.pem

# Skip virtual environments
gw-venv/
EOF

git add .gitignore
git commit -m "Add gitignore"
```

### Step 3: Add Critical Files to Tracking

```bash
# Add critical config files
git add config.yaml
git add security_council/schema.sql
git add ops_council/schema.sql

git commit -m "Add critical config files for FIM tracking

Files monitored by Security Council Sentinel:
- config.yaml (main Hermes configuration)
- security_council/schema.sql (Security Council DB schema)
- ops_council/schema.sql (Ops Council DB schema)"
```

### Step 4: Create Baseline Update Script

```bash
cat > ~/.hermes/security_council/update_baseline.sh << 'EOF'
#!/bin/bash
# Update file integrity baselines after approved changes

HERMES_HOME="/home/cleonard23/.hermes"
STATE_DIR="$HERMES_HOME/security_council/state"
BASELINE_FILE="$STATE_DIR/fs_baselines.json"

echo "Updating file integrity baselines..."

# Function to hash a file
hash_file() {
    md5sum "$1" | cut -d' ' -f1
}

# Update config.yaml baseline
CONFIG_HASH=$(hash_file "$HERMES_HOME/config.yaml")
SSH_HASH=$(hash_file "/etc/ssh/sshd_config")

# Create new baseline
python3 << PYEOF
import json

baselines = {
    "$HERMES_HOME/config.yaml": {"hash": "$CONFIG_HASH"},
    "/etc/ssh/sshd_config": {"hash": "$SSH_HASH"}
}

with open("$BASELINE_FILE", "w") as f:
    json.dump(baselines, f, indent=2)

print(f"Updated config.yaml baseline: $CONFIG_HASH")
print(f"Baseline file: $BASELINE_FILE")
PYEOF

echo "Baseline update complete."
EOF

chmod +x ~/.hermes/security_council/update_baseline.sh
```

## Workflow

### 1. Change Detection

When the Sentinel detects a hash mismatch:
```
🚨 SEC-024: File modified /home/cleonard23/.hermes/config.yaml
```

A finding is created with:
- Severity: HIGH
- Category: config
- Recommended Action: "Review changes with git diff or diff"

### 2. Review Changes

```bash
cd ~/.hermes
git diff config.yaml
```

Example output:
```diff
-    "model": "anthropic/claude-opus-4.5",
+    "model": "anthropic/claude-opus-4.6",
```

### 3. Commit Approved Change

```bash
git add config.yaml
git commit -m "Update config: switch to Claude 4.6"
```

### 4. Update Sentinel Baseline

```bash
~/.hermes/security_council/update_baseline.sh
```

### 5. Resolve Finding

```sql
UPDATE security_findings 
SET status = 'resolved', 
    resolved_at = datetime('now'), 
    approved_by = 'chadillac23',
    resolution_notes = 'Acknowledged as benign change. Git updated, baseline refreshed.'
WHERE finding_id = 'SEC-024';
```

## Why Git vs Simple Baseline Files?

| Approach | Audit History | Change Attribution | Rollback | Complexity |
|----------|---------------|-------------------|----------|------------|
| Simple Baseline | ❌ | ❌ | ❌ | Low |
| Git Tracking | ✅ | ✅ (with commits) | ✅ | Low |
| Dedicated FIM Tool | ✅ | ✅ | ✅ | High |

Git provides the audit trail of enterprise FIM tools without the operational overhead.

## Files to Monitor

Recommended files for Hermes FIM:

```python
MONITORED = [
    Path.home() / ".hermes/config.yaml",      # Main config
    Path("/etc/ssh/sshd_config"),              # SSH config
    Path.home() / ".hermes/security_council/schema.sql",  # DB schemas
    Path.home() / ".hermes/ops_council/schema.sql",
]
```

## Integration with Daily Briefings

FIM findings automatically appear in daily briefings under the Security Council Dashboard section:

```
🔒 **Security Council Dashboard**

**Open Findings:** 1 total
  🔴 Critical: 0
  🟠 High: 1  ← SEC-024 appears here
  🟡 Medium: 0
  🟢 Low: 0

**Recent Findings:**
  🟠 [SEC-024] Configuration modified: config.yaml
```

## Troubleshooting

**Finding persists after commit:**
- Run `update_baseline.sh` to refresh the MD5 hash stored in `fs_baselines.json`

**Git shows "nothing to commit":**
- The file may have been changed back to baseline
- Check `git status` and `git diff HEAD`

**Large files causing issues:**
- Add them to `.gitignore` - hash monitoring still works, just no git history

## Exit Codes

| Code | Meaning |
|------|---------|
| 0 | Baseline updated successfully |
| 1 | File not found or permission error |

## Related Skills

- `security-council-sentinel` — Continuous monitoring agent that uses these baselines
- `daily-briefing-generator` — Displays FIM findings in morning briefings
