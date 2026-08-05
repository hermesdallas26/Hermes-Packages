---
type: Reference
title: Remote Node Monitoring
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Remote Node Monitoring — Centralized Multi-Node Council Dashboards

Context: extending Operations and Security Council coverage to a second Raspberry Pi (Hermes-SI, HERMES_SI_IP) connected via OpenZiti overlay. Uses a **coordinator model** — Dallas remains the single pane of glass; a collector script SSHes into SI periodically and writes findings into Dallas's `ops.db` and `security.db` with a `node` discriminator.

## SSH Key Distribution Pitfalls

### Pitfall 1: Missing authorized_keys
Before any automated collector can run, the monitoring host's collector user key must be pre-authorized on the remote node.

**Symptom:** SSH attempts fail with `Permission denied (publickey,password)`.

**Fix options:**
1. **One-shot password auth** (requires knowing remote user password):
   ```bash
   ssh-copy-id -i ~/.ssh/HERMES_NODE.pub HERMES_NODE@HERMES_SI_IP
   ```
2. **Manual key copy** (no password sharing):
   - On Dallas: `cat ~/.ssh/HERMES_NODE.pub`
   - On SI: append to `/home/HERMES_NODE/.ssh/authorized_keys`

### Pitfall 2: Truncated public key with literal `...`
**Symptom:** SSH still fails with `Permission denied` even though `authorized_keys` appears to contain the key. The public key file on the remote node contains a literal ellipsis (`...`) in the base64 body — e.g. `AAAAC3NzaC1lZDI1NTE5AAAAIEJx...dpCY2fZWma5vjUJ1oDR3wYWUPmgqPliUlTSY`.

**Root cause:** A previous copy-paste or terminal output capture truncated the key and replaced the middle with `...`. The key looks valid at a glance but the base64 string is broken.

**Fix:** Overwrite `authorized_keys` with the **complete** public key — verify the fingerprint matches on both ends:
```bash
# On coordinator: show fingerprint of key you expect to use
ssh-keygen -lf ~/.ssh/HERMES_NODE.pub
# SHA256:AvUfJhDopCY2fZWma5vjUJ1oDR3wYWUPmgqPliUlTSY

# On remote: show fingerprint of key actually installed
ssh-keygen -lf /home/HERMES_NODE/.ssh/authorized_keys
# If fingerprints differ → key is truncated or wrong
```

After correcting the key, verify:
```bash
ssh -i ~/.ssh/HERMES_NODE HERMES_NODE@HERMES_SI_IP "hostname"
```

## Schema Migration: Adding a `node` Discriminator

### Pattern: DEFAULT backfill for existing data
When extending a single-node council DB to multi-node, add the column with a `DEFAULT` value so existing rows automatically tag themselves.

```sql
-- Ops Council
ALTER TABLE system_metrics ADD COLUMN node TEXT DEFAULT 'HERMES_NODE';
ALTER TABLE ops_findings ADD COLUMN node TEXT DEFAULT 'HERMES_NODE';
ALTER TABLE update_queue ADD COLUMN node TEXT DEFAULT 'HERMES_NODE';
ALTER TABLE service_health ADD COLUMN node TEXT DEFAULT 'HERMES_NODE';
ALTER TABLE backup_history ADD COLUMN node TEXT DEFAULT 'HERMES_NODE';

-- Security Council
ALTER TABLE security_findings ADD COLUMN node TEXT DEFAULT 'HERMES_NODE';
ALTER TABLE config_baseline ADD COLUMN node TEXT DEFAULT 'HERMES_NODE';
ALTER TABLE config_drift ADD COLUMN node TEXT DEFAULT 'HERMES_NODE';
```

**Why this works:** Existing data automatically becomes `HERMES_NODE`. New inserts from the remote collector explicitly supply `node = 'HERMES_SI_NODE'`. No data migration script needed.

**Verification:**
```sql
SELECT node, COUNT(*) FROM system_metrics GROUP BY node;
-- HERMES_NODE | 15000
-- HERMES_SI_NODE     |   300
```

## Collector Design: Shell-Based Metric Collection Over SSH

### Why shell commands beat remote Python /proc parsing
Attempting to run Python code over SSH that reads `/proc/stat`, `/proc/meminfo`, or `/proc/loadavg` encounters quoting/escaping hell across the SSH command boundary. Python string literals with backslashes, newlines, and dictionary syntax break when passed through `ssh host "python3 -c '...'"`.

**Preferred approach:** Run standard POSIX shell commands (`top`, `free`, `uptime`, `df`, `ss`, `systemctl`) and parse the text output locally.

### Collector script structure (`si_collector.py`)
```python
import subprocess
import sqlite3
import re
from datetime import datetime

SI_HOST = "HERMES_SI_IP"
SI_USER = "HERMES_USER"  # or dedicated collector user
SSH_KEY = "~/.ssh/HERMES_NODE"
OPS_DB = "~/.hermes/ops_council/ops.db"
SEC_DB = "~/.hermes/security_council/security.db"

def ssh_cmd(cmd: str) -> str:
    return subprocess.check_output(
        ["ssh", "-i", SSH_KEY, "-o", "StrictHostKeyChecking=no",
         f"{SI_USER}@{SI_HOST}", cmd],
        text=True
    )

def collect_metrics():
    # CPU from top
    top = ssh_cmd("top -bn1 | head -n 3")
    cpu_match = re.search(r'%Cpu\(s\):\s+([0-9.]+)\s+us', top)
    cpu = float(cpu_match.group(1)) if cpu_match else None

    # Memory from free
    free = ssh_cmd("free | grep Mem")
    parts = free.split()
    mem_total = int(parts[1])
    mem_used = int(parts[2])
    mem_pct = (mem_used / mem_total) * 100

    # Load from uptime
    uptime = ssh_cmd("uptime")
    load_match = re.search(r'load average:\s+([0-9.]+)', uptime)
    load = float(load_match.group(1)) if load_match else None

    # Disk from df
    df = ssh_cmd("df -h / | tail -1")
    disk_match = re.search(r'([0-9]+)%', df)
    disk = float(disk_match.group(1)) if disk_match else None

    # Temp from vcgencmd (RPi-specific)
    try:
        temp_str = ssh_cmd("vcgencmd measure_temp")
        temp = float(re.search(r'temp=([0-9.]+)', temp_str).group(1))
    except Exception:
        temp = None

    # Latency
    lat_gw = ssh_cmd("ping -c 1 -W 2 192.168.1.1 | tail -1")
    lat_gw_ms = parse_ping_time(lat_gw)

    return {
        'cpu_percent': cpu,
        'memory_percent': mem_pct,
        'disk_root_percent': disk,
        'temperature_c': temp,
        'load_1m': load,
        'latency_gateway_ms': lat_gw_ms,
    }

def collect_updates():
    upgradable = ssh_cmd("apt list --upgradable 2>/dev/null | tail -n +2")
    updates = []
    for line in upgradable.strip().split('\n'):
        if '/' in line:
            pkg = line.split('/')[0]
            updates.append(pkg)
    return updates

def collect_services():
    services = ['ziti-edge-tunnel', 'ssh', 'hermes-gateway']
    health = []
    for svc in services:
        try:
            out = ssh_cmd(f"systemctl is-active {svc}")
            health.append((svc, out.strip() == 'active'))
        except subprocess.CalledProcessError:
            health.append((svc, False))
    return health

def insert_into_dallas(metrics, updates, services):
    conn = sqlite3.connect(OPS_DB)
    c = conn.cursor()
    now = datetime.now().isoformat()

    for name, value in metrics.items():
        if value is None:
            continue
        unit = {'cpu_percent': 'percent', 'memory_percent': 'percent',
                'disk_root_percent': 'percent', 'temperature_c': 'celsius',
                'load_1m': 'count', 'latency_gateway_ms': 'ms'}[name]
        c.execute('''
            INSERT INTO system_metrics (node, metric_type, metric_name, value, unit, timestamp)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', ('HERMES_SI_NODE', 'performance', name, value, unit, now))

    for pkg in updates:
        c.execute('''
            INSERT INTO update_queue (node, package_name, status, discovered_at)
            VALUES (?, ?, 'pending', ?)
        ''', ('HERMES_SI_NODE', pkg, now))

    for svc, active in services:
        c.execute('''
            INSERT INTO service_health (node, service_name, status, checked_at)
            VALUES (?, ?, ?, ?)
        ''', ('HERMES_SI_NODE', svc, 'active' if active else 'inactive', now))

    conn.commit()
    conn.close()
```

**Key design decisions:**
- **No remote Python /proc parsing** — `top -bn1`, `free`, `uptime`, `df` are universally available and produce predictable text.
- **Explicit `node = 'HERMES_SI_NODE'`** on every INSERT so queries can group/filter by node.
- **No remote SQLite** — All data lands in Dallas's local `ops.db`/`security.db`. Single pane of glass.

## Cron Scheduling

```bash
# Run every 15 minutes — more frequent than daily council agents because
# remote node changes are not observed locally.
*/15 * * * * cd ~/.hermes/scripts && python3 si_collector.py >> logs/si_collector.log 2>&1
```

## Dashboard / Briefing Integration

### `council_status.py` — unified cross-council query
Update `query_ops()` and `query_sec()` to include the `node` field and group results:

```python
cursor.execute('''
    SELECT node, COUNT(*) FROM ops_findings WHERE status = 'open' GROUP BY node
''')
```

### `daily_briefing.py` — per-node sections
Refactor `get_ops_dashboard_full()` and `get_security_dashboard_full()` to return data grouped by `node`:

```python
dashboard['nodes'] = {
    'HERMES_NODE': { ...dallas metrics... },
    'HERMES_SI_NODE': { ...si metrics... },
}
```

Then `format_ops_dashboard_section()` emits separate sections:
```
⚙️ Operations Council Dashboard

🖥️ Dallas (HERMES_NODE)
  CPU: 9% | Mem: 42% | Disk: 14% | Temp: 54°C
  ...

🏠 SI (HERMES_SI_NODE)
  CPU: 19% | Mem: 12% | Disk: 10% | Temp: 58°C
  ...
```

**Pitfall: Unicode surrogate sequences in node emoji**
When adding node emoji (e.g. `\ud83d\udcbb` for laptop, `\ud83c\udfe0` for house), Python may decode these as surrogate pairs that cause `UnicodeEncodeError: 'utf-8' codec can't encode characters in position 0-1: surrogates not allowed` when the string is later encoded for output.

**Fix:** Use actual Unicode characters in source code, not escaped surrogate sequences:
```python
# WRONG (causes surrogate error):
emoji = "\ud83d\udcbb"  # decoded as surrogates

# RIGHT:
emoji = "🖥️"  # actual Unicode character
```

Or ensure the string is properly encoded before formatting:
```python
emoji = "\ud83d\udcbb".encode('utf-16', 'surrogatepass').decode('utf-16')
```

## Verification Checklist

After initial deployment, confirm all layers:

| Check | Command / Query | Expected |
|-------|----------------|----------|
| SSH works | `ssh -i ~/.ssh/HERMES_NODE HERMES_USER@HERMES_SI_IP hostname` | `OC-P` |
| Schema has node column | `PRAGMA table_info(system_metrics);` | `node` column present |
| Existing data backfilled | `SELECT DISTINCT node FROM system_metrics;` | `HERMES_NODE` |
| Collector runs manually | `python3 si_collector.py` | exit 0, log shows inserted rows |
| Cron scheduled | `hermes cron list` | `si-collector` job visible |
| SI data in DB | `SELECT node,COUNT(*) FROM system_metrics GROUP BY node;` | both nodes present |
| Briefing shows both | `python3 daily_briefing.py morning` | PRIMARY_LOCATION + SI sections |
| Status script shows both | `python3 council_status.py --open-only` | per-node counts |

## Node Comparison (Typical RPi5 Snapshot)

| Metric | PRIMARY_LOCATION | SI |
|--------|--------|-----|
| CPU | ~9% | ~19% |
| Memory | ~42% | ~12% |
| Disk | ~14% | ~10% |
| Temp | ~54°C | ~58°C |
| Load | ~0.5 | ~1.1 |
| Updates pending | ~76 | ~20 |
| Security findings | ~30 | ~1 |

---
Updated from session 2026-05-18 — implementation completed and validated end-to-end.
