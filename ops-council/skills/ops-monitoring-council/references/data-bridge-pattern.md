---
type: Reference
title: Data Bridge Pattern
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Cross-Node Data Bridge Pattern

## Problem

The primary hub (`HERMES_NODE`) has no public IP and hosts all monitoring databases (`ops.db`, `aiops.db`, `security.db`). The dashboard must run on a public-facing node (`HERMES_CONTROLLER_NODE`) but cannot directly query Dallas databases over the internet.

## Solution: JSON Snapshot + SCP Sync

```
Dallas (private)                          Controller (public)
├─ ops.db                                  ├─ dashboard/main.py
├─ aiops.db                                ├─ data/snapshot.json
├─ security.db                             └─ systemd service
│
└─ data_bridge.py ──JSON──> scp ──> ~/.hermes/dashboard/data/
       ↑                                    ↓
    cron every 5m                      FastAPI reads JSON
```

## Why This Pattern

1. **No database exposure** — Controller never connects to Dallas DBs
2. **Minimal bandwidth** — JSON snapshot is ~20KB vs continuous DB queries
3. **Decoupled** — Dallas can be offline; dashboard shows last-known state
4. **Simple** — No VPN, no Ziti tunnel for DB traffic, no replication

## Implementation

### 1. Data Bridge Script (runs on Dallas)

```python
#!/usr/bin/env python3
"""Queries local DBs and writes consolidated JSON snapshot."""
import sqlite3
import json
from pathlib import Path
from datetime import datetime

DB_PATHS = {
    "ops": Path.home() / ".hermes/ops_council/ops.db",
    "aiops": Path.home() / ".hermes/aiops/database/aiops.db",
    "security": Path.home() / ".hermes/security_council/security.db",
}
SNAPSHOT_PATH = Path.home() / ".hermes/dashboard/data/snapshot.json"

def query_ops():
    conn = sqlite3.connect(str(DB_PATHS["ops"]))
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    # Service health
    cursor.execute("SELECT service_name, node, last_status, consecutive_failures FROM service_health")
    services = [dict(r) for r in cursor.fetchall()]
    
    # Anomalies
    cursor.execute("SELECT severity, COUNT(*) as count FROM anomaly_events WHERE is_active = 1 GROUP BY severity")
    anomalies = [dict(r) for r in cursor.fetchall()]
    
    # Pending updates
    cursor.execute("SELECT COUNT(*) as total FROM update_queue WHERE status = 'pending'")
    updates = dict(cursor.fetchone() or {})
    
    conn.close()
    return {"services": services, "anomalies": anomalies, "pending_updates": updates}

def query_aiops():
    conn = sqlite3.connect(str(DB_PATHS["aiops"]))
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    cursor.execute("SELECT COUNT(*) as total FROM incidents WHERE status IN ('NEW', 'IN_PROGRESS')")
    incidents = dict(cursor.fetchone() or {})
    
    conn.close()
    return {"incidents": incidents}

def query_security():
    conn = sqlite3.connect(str(DB_PATHS["security"]))
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    cursor.execute("SELECT severity, COUNT(*) as count FROM security_findings WHERE status = 'open' GROUP BY severity")
    findings = [dict(r) for r in cursor.fetchall()]
    
    conn.close()
    return {"findings": findings}

def main():
    snapshot = {
        "generated_at": datetime.now().isoformat(),
        "ops": query_ops(),
        "aiops": query_aiops(),
        "security": query_security(),
    }
    SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT_PATH.write_text(json.dumps(snapshot, indent=2))
    print(f"Snapshot written: {SNAPSHOT_PATH}")

if __name__ == "__main__":
    main()
```

### 2. Cron Entry (on Dallas)

```cron
# Generate snapshot and sync to controller every 5 minutes
*/5 * * * * cd ~/.hermes/dashboard/data && python3 data_bridge.py >/dev/null 2>&1 && scp -i ~/.ssh/HERMES_CONTROLLER_NODE -o StrictHostKeyChecking=no snapshot.json HERMES_NODE@<controller-ip>:~/.hermes/dashboard/data/snapshot.json
```

### 3. FastAPI Dashboard Loader (on Controller)

```python
from pathlib import Path
import json

SNAPSHOT_PATH = Path.home() / ".hermes/dashboard/data/snapshot.json"

def load_snapshot():
    """Load data snapshot with graceful degradation."""
    if not SNAPSHOT_PATH.exists():
        return {"error": "No snapshot available", "generated_at": None}
    try:
        data = json.loads(SNAPSHOT_PATH.read_text())
        # Check freshness
        from datetime import datetime
        generated = datetime.fromisoformat(data.get("generated_at", "1970-01-01"))
        age_minutes = (datetime.now() - generated).total_seconds() / 60
        data["snapshot_age_minutes"] = round(age_minutes, 1)
        return data
    except Exception as e:
        return {"error": str(e), "generated_at": None}
```

## Dashboard Integration

The snapshot data feeds into the dashboard template:

```html
<!-- Service Health -->
<div class="metric">{{ snapshot.ops.services|length }} services monitored</div>
<div class="metric">{{ snapshot.ops.services|selectattr('last_status', 'equalto', 'up')|list|length }} healthy</div>

<!-- Anomalies -->
<div class="metric">{{ snapshot.ops.anomalies|sum(attribute='count') }} active anomalies</div>

<!-- Security -->
<div class="metric">{{ snapshot.security.findings|sum(attribute='count') }} open findings</div>
```

## Variations

### SSH Tunnel Instead of SCP

If SCP is not available, use SSH with remote command:

```bash
ssh -i ~/.ssh/HERMES_CONTROLLER_NODE HERMES_NODE@<controller-ip> \
  'cat > ~/.hermes/dashboard/data/snapshot.json' < snapshot.json
```

### Ziti Overlay Transport

If both nodes are on Ziti, use `ziti-edge-tunnel` to create a private HTTP endpoint on Dallas and have the controller poll it:

```python
# On Dallas: lightweight HTTP server serving snapshot
python3 -m http.server 8080 --directory ~/.hermes/dashboard/data/

# On Controller: fetch via Ziti overlay
requests.get("http://dallas.ziti.internal:8080/snapshot.json")
```

### Multi-Node Aggregation

For N nodes, run `data_bridge.py` on each node with a `node` field in the snapshot, then aggregate on the controller:

```python
# Controller aggregates snapshots from multiple nodes
all_snapshots = []
for node in ["dallas", "si", "controller"]:
    path = Path.home() / f".hermes/dashboard/data/snapshot_{node}.json"
    if path.exists():
        all_snapshots.append(json.loads(path.read_text()))
```

## Pitfalls

1. **Stale data** — If Dallas is offline, snapshot stops updating. Dashboard should show `snapshot_age_minutes` and warn if > 15 minutes.
2. **SCP key permissions** — Ensure SSH key has correct permissions (`chmod 600`) and is authorized on the controller.
3. **Path mismatches** — Controller and Dallas may have different home directories. Use `~/.hermes/` expansion, not absolute paths.
4. **Database locks** — SQLite WAL mode (`PRAGMA journal_mode=WAL`) prevents read locks during writes.

## Verification

```bash
# On Dallas: test snapshot generation
python3 ~/.hermes/dashboard/data/data_bridge.py
ls -la ~/.hermes/dashboard/data/snapshot.json

# On Controller: verify snapshot arrived
ls -la ~/.hermes/dashboard/data/snapshot.json
python3 -c "import json; d=json.load(open('~/.hermes/dashboard/data/snapshot.json')); print(d['generated_at'])"
```
