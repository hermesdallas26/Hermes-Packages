---
type: Reference
title: Cross Node Dashboard Data Bridge
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Cross-Node Dashboard Data Bridge

Pattern for serving live ops/AIOps/security data on a public-facing remote node (e.g., cloud droplet) when the primary databases live on a private LAN node (e.g., Raspberry Pi).

## Problem

- Primary databases (`ops.db`, `aiops.db`, `security.db`) are on `HERMES_NODE` (private LAN, no public IP)
- Dashboard must run on `HERMES_CONTROLLER_NODE` (public IP, reachable from anywhere)
- Direct SQLite access across Ziti/OpenZiti overlay is possible but fragile; keeping DBs off the public node is safer

## Solution: JSON Snapshot + SCP Sync

### Architecture

```
HERMES_NODE (private)                     HERMES_CONTROLLER_NODE (public)
┌───────────────────────────────┐                    ┌───────────────────────────────┐
│  data_bridge.py                          │                    │  main.py (FastAPI)              │
│  ─┐ query ops.db                          │                    │  ─┐ read snapshot.json            │
│    ─┐ query aiops.db                      │                    │    ─┐ render HTML                   │
│      └─┐ query security.db                 │                    │      └─┐ /api/data JSON endpoint     │
│        └─ write snapshot.json              │                    │         └─ serve to user               │
│           ↓ scp to controller              │                    └───────────────────────────────┘
└───────────────────────────────┘                    └───────────────────────────────┘
```

### Step 1: Data Bridge Script (on source node)

```python
#!/usr/bin/env python3
"""Query local SQLite DBs, write consolidated JSON snapshot."""
import sqlite3, json
from pathlib import Path
from datetime import datetime

SNAPSHOT = Path.home() / ".hermes/dashboard/data/snapshot.json"
SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)

def query_ops():
    conn = sqlite3.connect(str(Path.home() / ".hermes/ops_council/ops.db"))
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    # ... queries for service_health, anomalies, updates ...
    conn.close()
    return {...}

def build_snapshot():
    snapshot = {
        "generated_at": datetime.now().isoformat(),
        "node": "HERMES_NODE",
        "ops": query_ops(),
        "aiops": query_aiops(),
        "security": query_security(),
    }
    SNAPSHOT.write_text(json.dumps(snapshot, indent=2))

if __name__ == "__main__":
    build_snapshot()
```

**Key design decisions:**
- One JSON file, not multiple. Simplifies sync and atomicity.
- `row_factory = sqlite3.Row` for dict-like access.
- Always `PRAGMA table_info()` the target tables first — schemas drift.

### Step 2: Cron Sync (on source node)

```cron
# Every 5 minutes: regenerate snapshot and push to controller
*/5 * * * * cd ~/.hermes/dashboard/data && python3 data_bridge.py >/dev/null 2>&1 && scp -i ~/.ssh/HERMES_CONTROLLER_NODE -o StrictHostKeyChecking=no snapshot.json HERMES_NODE@<controller_ip>:~/.hermes/dashboard/data/snapshot.json >/dev/null 2>&1
```

**Notes:**
- Use the SSH key already authorized for controller access
- `-o StrictHostKeyChecking=no` avoids interactive prompts in cron
- Redirect stdout/stderr to `/dev/null` to keep cron quiet unless debugging

### Step 3: FastAPI Dashboard (on remote node)

```python
from fastapi import FastAPI
from pathlib import Path
import json

SNAPSHOT = Path.home() / ".hermes/dashboard/data/snapshot.json"

def load_snapshot():
    try:
        return json.loads(SNAPSHOT.read_text()) if SNAPSHOT.exists() else {}
    except Exception:
        return {}

@app.get("/api/data")
def api_data():
    return load_snapshot()

@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, user=Depends(require_auth)):
    snap = load_snapshot()
    ops = snap.get("ops", {})
    # ... render template with live values ...
```

**Graceful degradation:** If snapshot is missing or stale, dashboard shows zeros/placeholders and continues working. No hard dependency on Dallas being online.

## Variants

### SSH tunnel instead of SCP
If you need lower latency or bidirectional flow:
```bash
autossh -M 0 -N -R 9000:localhost:9000 HERMES_NODE@controller
```
Then the dashboard queries a local proxy that tunnels back to Dallas. More complex; use only if 5-minute staleness is unacceptable.

### SQLite ATTACH over SSHFS
Mount Dallas's `.hermes/` via SSHFS on the controller, then use `ATTACH DATABASE`. Risky — network filesystem + SQLite WAL mode = corruption potential. Not recommended for production.

### REST API on Dallas
Expose a small read-only Flask/FastAPI on Dallas (LAN only) and have the controller proxy requests through Ziti. Clean but requires another persistent service on the Pi.

## Verified Pitfalls

1. **Missing columns in target schema** — `ops.db.anomaly_events` uses `is_active` (INTEGER 0/1), not `status`. `security.db.remediation_log` has no `status` column at all. Always inspect schema before writing queries.

2. **Snapshot directory missing on controller** — `scp` will fail if `~/.hermes/dashboard/data/` doesn't exist. Create it during dashboard setup or in the cron wrapper.

3. **Self-signed cert + OAuth** — Google rejects raw IP redirect URIs. Use `nip.io` (e.g., `161-35-120-171.nip.io`) or a real domain. Self-signed cert triggers a browser warning; user clicks through.

4. **Systemd user service for persistence** — Use `Restart=always` + `loginctl enable-linger <user>` so the dashboard survives logout and reboot. Avoid `nohup` (leaves orphaned PIDs holding ports).
