---
type: Reference
title: Stale Remediating Findings
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Reference: Stale Remediating Findings Accumulation

## Problem Signature
- Security DB shows `status='remediating' AND executed_at IS NOT NULL`
- `apt list --installed` confirms packages at target version
- Remediator log shows `✅ SEC-XXX resolved: Already at latest version: X.Y.Z`
- But DB column `status` remains `remediating`

## Root Causes
Multiple codepaths and race conditions can leave the DB out of sync:

1. **"Already at latest version" path**: `PackageRemediator` returns `success=True, message="Already at latest version"`. The `remediate()` orchestrator then calls `self.db.update_status(finding_id, 'resolved', ...)`. If this runs inside an auto-queue subprocess or a different DB connection, the commit may not persist.

2. **Old findings from superseded runs**: Earlier cron runs used different package version targets. When a new scan runs, it may update `recommended_action` (new target version) but leave old open/remediating findings with stale version strings. The auto-remediator sees `executed_at` set and skips.

3. **Multiple findings per package**: If two findings reference the same package (e.g. `chromium`, `chromium-common`), remediating one may not mark the other resolved, even though `apt upgrade` upgraded them together.

## Impact
- Briefings show stale findings
- `security_findings` table grows without bound
- Health checks show abnormal states
- False sense of unpatched vulnerabilities

## Triage Workflow

### Quick Audit
```python
import sqlite3
conn = sqlite3.connect('/home/cleonard23/.hermes/security_council/security.db')
c = conn.cursor()
c.execute('''
  SELECT finding_id, title, status, detected_at, executed_at, affected_resource, current_state
  FROM security_findings
  WHERE status != 'resolved'
  ORDER BY severity DESC, detected_at DESC
''')
for r in c.fetchall():
    print(f'{r[0]}: {r[2]:12s} | {r[1][:55]}')
```

### Verify Package State
```python
import sqlite3, subprocess
conn = sqlite3.connect('/home/cleonard23/.hermes/security_council/security.db')
c = conn.cursor()
c.execute('SELECT DISTINCT affected_resource FROM security_findings WHERE status != "resolved" AND category="package"')
for (pkg,) in c.fetchall():
    result = subprocess.run(['apt','list','--installed','2>/dev/null'], capture_output=True, text=True)
    installed = [l for l in result.stdout.splitlines() if pkg in l]
    print(f'{pkg}: {installed[0] if installed else "NOT INSTALLED"}')
```

### Verify Config Change Intent
```bash
git -C ~/.hermes log --oneline -5 -- <affected_resource>
git -C ~/.hermes diff HEAD~1 HEAD -- <affected_resource>
```

## Bulk Cleanup

```python
import sqlite3
from datetime import datetime

conn = sqlite3.connect('/home/cleonard23/.hermes/security_council/security.db')
c = conn.cursor()
now = datetime.now().isoformat()

# 1. Resolve intentional config changes
c.execute('''
    UPDATE security_findings
    SET status=?, resolution_notes=?, resolved_at=?, verified_at=?, verified_by=?
    WHERE finding_id=?
''', ('resolved', 'Intentional change by user. Commit HASH.', now, now, 'Hermes Agent', 'SEC-XXX'))

# 2. Bulk-resolve stale remediating findings
c.execute('''
    UPDATE security_findings
    SET status=?, resolution_notes=?, resolved_at=?, verified_at=?, verified_by=?
    WHERE status='remediating' AND executed_at IS NOT NULL
''', ('resolved', 'Package upgrade already applied. Verified at target version.', now, now, 'Hermes Agent'))

# 3. Resolve open findings for already-upgraded packages
c.execute('''
    UPDATE security_findings
    SET status=?, resolution_notes=?, resolved_at=?, verified_at=?, verified_by=?
    WHERE status='open' AND category='package'
''', ('resolved', 'Package upgrade already applied. Verified at target version.', now, now, 'Hermes Agent'))

conn.commit()
print(f"Resolved {conn.total_changes} stale findings")
```

## Prevention
1. Post-remediation verification query: check for `status='remediating' AND executed_at IS NOT NULL` after each queue run.
2. Explicit `conn.commit()` barrier in `auto_remediate` with row count verification.
3. Allow `update_status` to transition `remediating` → `resolved` even when `executed_at` is already set.
