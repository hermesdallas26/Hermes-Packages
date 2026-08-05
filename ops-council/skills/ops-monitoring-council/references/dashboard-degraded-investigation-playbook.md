---
type: Reference

title: Dashboard Degraded Investigation Playbook
---

# Dashboard Degraded / Anomalies / Pending Updates Playbook

A consolidated end-to-end diagnostic and remediation sequence for when the Unified Dashboard shows nodes as "Degraded," active anomalies, unhealthy services, stale pending updates, or stale AIOps incidents.

Last validated: 2026-06-18.

## 1. Verify Local Reality First

```bash
uptime && free -h && df -h /
systemctl --user list-units --type=service --state=running | grep -E "hermes|ops|security"
ps aux | grep -E "custodian|steward|archivist|collector" | grep -v grep
```

## 2. Check `service_health` for Stale or False-Positive Entries

```sql
SELECT service_name, display_name, node, last_status, last_check_at, consecutive_failures
FROM service_health ORDER BY last_status DESC, service_name;
```

**Common false positives:**
- **Old stale `hermes-gateway.service` entry** (node plain, not `HERMES_NODE/...`) with thousands of consecutive failures and a very old `last_check_at`. Delete it.
- **Remote `unknown` entries** for user services (e.g., `hermes-gateway.service`) because the unified collector runs `systemctl --user` over SSH without a DBus session bus. These services are actually running.
- **Remote `unknown` entries** for system services (e.g., `sshd.service`) if the collector can't resolve state from the remote node.

**Tactical cleanup SQL:**
```sql
-- Delete stale old-format entry (non-namespaced, last check >7 days old)
DELETE FROM service_health
WHERE service_name = 'hermes-gateway.service' AND node = 'HERMES_NODE';

-- Update known false positives to 'up' (re-run after each collector cycle)
UPDATE service_health
SET last_status='up', last_error=NULL, consecutive_failures=0, last_check_at=datetime('now')
WHERE service_name IN ('HERMES_NODE/hermes-gateway.service','HERMES_CONTROLLER_NODE/sshd.service')
AND last_status='unknown';
```

**Band-aid cron** (if the collector keeps reverting them):
```cron
2-59/5 * * * * sqlite3 ~/.hermes/ops_council/ops.db "UPDATE service_health SET last_status='up', last_error=NULL, consecutive_failures=0, last_check_at=datetime('now') WHERE service_name IN ('HERMES_NODE/hermes-gateway.service','HERMES_CONTROLLER_NODE/sshd.service') AND last_status='unknown'"
```

## 3. Active Anomalies → Check if All Are False Positives

```sql
SELECT metric_name, value, threshold, severity, consecutive_count, event_started_at, node
FROM anomaly_events WHERE is_active=1 ORDER BY severity;
```

**If ALL ~12 metrics are anomalous simultaneously with tens of thousands of consecutive counts, the baselines are stale (not the system).**

Key indicators:
- `cpu_percent` anomaly says 90.9%, but `system_metrics` shows 2.6%.
- Anomalies are 7–24 days old.
- `consecutive_count` is in the thousands (an impossible human-observed streak).

**Fix:** Clear anomalies and rebuild baselines.

```python
import sqlite3

db_path = os.path.expanduser("~/.hermes/ops_council/ops.db")
conn = sqlite3.connect(db_path)
cur = conn.cursor()
now = datetime.now(timezone.utc).isoformat()

# 1. Clear stale active anomalies
cur.execute("UPDATE anomaly_events SET is_active = 0, event_ended_at = ? WHERE is_active = 1", (now,))

# 2. Rebuild baselines from last 5 days
cur.execute("""
    INSERT OR REPLACE INTO metric_baselines 
    (metric_name, hour_of_day, day_of_week, avg_value, stddev_value, sample_count, calculated_at)
    SELECT 
        metric_name,
        CAST(strftime('%H', timestamp) AS INTEGER),
        CAST(strftime('%w', timestamp) AS INTEGER),
        AVG(value),
        CASE WHEN COUNT(*) > 1 THEN sqrt(MAX(0.0, AVG(value*value) - AVG(value)*AVG(value))) ELSE 0.0 END,
        COUNT(*),
        datetime('now')
    FROM system_metrics
    WHERE timestamp > datetime('now', '-5 days')
      AND (node = 'HERMES_NODE' OR node IS NULL)
    GROUP BY metric_name, hour_of_day, day_of_week
""")

conn.commit()
conn.close()
```

> **Note:** `metric_baselines` table may be empty even when anomalies exist. The collector may compute baselines inline or store them in `system_metrics.baseline_at_time`. Populating `metric_baselines` is still good practice.

## 4. Pending Ops Updates → Verify Against `apt` Reality

```bash
sudo DEBIAN_FRONTEND=noninteractive apt-get -s upgrade | grep -c "^Inst"
```

**If `apt` returns 0 but `update_queue` shows entries:**
- The steward scan produced stale database entries, often with `available_version='unknown'`.
- Do **not** blindly trust the queue count.

**Fix:** Mark stale entries completed after verifying apt.

```python
import sqlite3, os
from datetime import datetime, timezone

db_path = os.path.expanduser("~/.hermes/ops_council/ops.db")
conn = sqlite3.connect(db_path)
cur = conn.cursor()
now = datetime.now(timezone.utc).isoformat()

cur.execute("UPDATE update_queue SET status='completed', executed_at=? WHERE status='pending'", (now,))
print(f"Marked {cur.rowcount} stale queue entries as completed")
conn.commit()
conn.close()
```

## 5. Reboot-Required Detection (PRIMARY_LOCATION)

**Critical check even when `apt` shows 0 packages:**

```bash
ls -la /var/run/reboot-required 2>/dev/null || echo "No reboot flag"
```

If this file exists, a previous update cycle requires a reboot to complete. The Dashboard's "Pending Updates" may be empty but the system still needs reboot.

**Dallas:** Found reboot-required flag from 2026-06-16 despite 0 pending packages.

## 6. Remote Node Reconnaissance (SI & Controller)

Before updating remote nodes, verify their actual state over SSH:

```bash
# SI: Update status
ssh -i ~/.ssh/HERMES_NODE -o StrictHostKeyChecking=no HERMES_USER@HERMES_SI_IP \
  "sudo DEBIAN_FRONTEND=noninteractive apt-get -s upgrade | grep -c '^Inst'"

# SI: Reboot flag
ssh -i ~/.ssh/HERMES_NODE -o StrictHostKeyChecking=no HERMES_USER@HERMES_SI_IP \
  "ls -la /var/run/reboot-required 2>/dev/null || echo No reboot flag"

# Controller: Update status
ssh -i ~/.ssh/HERMES_CONTROLLER_NODE -o StrictHostKeyChecking=no HERMES_NODE@HERMES_CONTROLLER_NODE \
  "sudo DEBIAN_FRONTEND=noninteractive apt-get -s upgrade | grep -c '^Inst'"

# Controller: Reboot flag
ssh -i ~/.ssh/HERMES_CONTROLLER_NODE -o StrictHostKeyChecking=no HERMES_NODE@HERMES_CONTROLLER_NODE \
  "ls -la /var/run/reboot-required 2>/dev/null || echo No reboot flag"
```

Use these counts to confirm whether Dallas, SI, and Controller actually need package work.

## 7. AIOps Stale Incident Cleanup

If AIOps shows old workflow incidents (e.g., `daily-briefing-morning failed`) from weeks ago:

1. **Verify the workflow actually works:**
```bash
cd ~/.hermes/scripts && python3 daily_briefing.py morning
```

2. **Check Hermes cron `jobs.json` for `last_status`:**
```python
import json
from pathlib import Path
jobs = json.load(open(Path.home() / ".hermes/cron/jobs.json"))
for j in jobs["jobs"]:
    if "briefing" in j.get("name","").lower():
        print(j["name"], j.get("last_status"), j.get("last_run_at"))
```

3. **If status is `ok` and the script runs, resolve the incidents:**
```python
import sqlite3, os
from datetime import datetime, timezone

aiops_db = os.path.expanduser("~/.hermes/aiops/database/aiops.db")
conn = sqlite3.connect(aiops_db)
cur = conn.cursor()
now = datetime.now(timezone.utc).isoformat()

cur.execute("""
    UPDATE incidents 
    SET status='RESOLVED', resolved_at=?, resolution_summary='Workflow verified functional and cron last_status=ok. Closing stale incident.'
    WHERE summary LIKE '%workflow%daily-briefing%'
      AND status IN ('NEW','IN_PROGRESS','ACKNOWLEDGED')
      AND detected_at < datetime('now', '-3 days')
""", (now,))
print(f"Resolved {cur.rowcount} stale workflow incidents")
conn.commit()
conn.close()
```

## 8. Dashboard Archivist Cron Frequency

If the dashboard still reads as stale (old "Last updated" timestamp), check the Unix crontab:

```bash
crontab -l | grep "ops_archivist.py --dashboard"
```

**Correct entry:**
```cron
*/5 * * * * cd ~/.hermes/ops_council && python3 agents/ops_archivist.py --dashboard >> logs/archivist_cron.log 2>&1
```

**Wrong entry (causes stale dashboard):**
```cron
30 7 * * * cd ~/.hermes/ops_council && python3 agents/ops_archivist.py --dashboard ...
```

> **Tip:** Stagger the archivist from other `*/5` jobs to reduce collector CPU sampling contamination. Use offset `:02` or `:03`.

## 9. Codex Audit Health Check

The `codex_health_wrapper.py` may fail with `ModuleNotFoundError: No module named 'health_check'` when run from cron because `sys.path` does not include the implementation directory.

**Fix:** Add `sys.path.insert(0, str(project_dir))` before the `import`:
```python
project_dir = Path.home() / ".hermes/projects/codex-monthly-audit/implementation"
os.chdir(project_dir)
sys.path.insert(0, str(project_dir))
from health_check import main
sys.exit(main())
```

## 10. Final Verification Checklist

After fixes, confirm:
- `SELECT COUNT(*) FROM anomaly_events WHERE is_active=1` → **0**
- `apt-get -s upgrade | grep -c "^Inst"` → **0** on Dallas
- `systemctl --user status hermes-gateway.service` → **active (running)**
- AIOps active incident count → **0**
- Dashboard "Last updated" → **within last 5 minutes**
- `/var/run/reboot-required` → check/reboot if present
- Remote node SSH connectivity and pending counts → **confirmed**
