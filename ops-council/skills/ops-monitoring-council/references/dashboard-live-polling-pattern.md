---
type: Reference
title: Dashboard Live Polling Pattern
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Dashboard Live Polling + Watchdog Pattern

Session: 2026-05-28, Unified Monitoring Dashboard hardening (P2.6 + P5.1–P5.3)

## Problem

Static HTML dashboard with `<meta http-equiv="refresh" content="60">` reloads the entire page every 60s. This is janky, loses scroll position, and doesn't give any feedback when the data source is stale.

## Solution

Three components: JavaScript polling client, lightweight HTTP server with API endpoints, and a watchdog script for self-monitoring.

---

## 1. Dashboard Server (`dashboard_server.py`)

A zero-dependency Python HTTP server using `http.server` (stdlib only). Serves static HTML and provides two JSON endpoints.

```python
class DashboardHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/api/snapshot':
            self._serve_snapshot()
        elif self.path == '/api/health':
            self._serve_health()
        elif self.path == '/':
            self._serve_dashboard()
        else:
            super().do_get()
```

**Endpoints:**

| Endpoint | Returns | HTTP 503? |
|----------|---------|-----------|
| `GET /api/snapshot` | Full `snapshot.json` + `server_time` | No |
| `GET /api/health` | `{healthy, snapshot_age_minutes, errors}` | Yes if stale >10m |
| `GET /` | Dashboard HTML | No |

**Key design choices:**
- `Access-Control-Allow-Origin: *` so the dashboard can be opened via `file://` or served from a different origin during development
- No dependencies — runs on stock Python on RPi5 without pip installs
- Serves on `0.0.0.0:8080` so accessible from LAN or Ziti tunnel

**Run:**
```bash
python3 ~/.hermes/aiops/dashboard/dashboard_server.py --port 8080
```

---

## 2. JavaScript Polling Client

Replace `<meta http-equiv="refresh" content="60">` with a `<script>` block that fetches `/api/snapshot` every 30s and updates the DOM in-place.

```javascript
const POLL_INTERVAL = 30000;

async function fetchSnapshot() {
    const response = await fetch('/api/snapshot');
    const data = await response.json();
    updateDashboard(data);
    updateConnectionStatus(true);
}

function updateDashboard(data) {
    // Update timestamp
    document.querySelector('.timestamp').textContent = 
        'Last updated: ' + new Date(data.generated_at).toLocaleString();
    
    // Update stat cards — use nth-child selectors matching the grid layout
    const cards = document.querySelectorAll('.stats-grid .stat-card h3');
    cards[0].textContent = data.aiops.incidents?.total ?? '0';
    // ... etc
}

function updateConnectionStatus(connected) {
    // Add/remove a green/red dot next to the page title
}

document.addEventListener('DOMContentLoaded', () => {
    fetchSnapshot();
    setInterval(fetchSnapshot, POLL_INTERVAL);
});

document.addEventListener('visibilitychange', () => {
    // Pause polling when tab hidden to save battery/CPU
});
```

**Key features:**
- Connection status indicator (green/red dot in header)
- Pauses when tab is hidden (`document.hidden`)
- Updates only changed elements, no full page reload
- Works whether served from the HTTP server or opened as `file://` (falls back to static content if fetch fails)

---

## 3. Watchdog Script (`watchdog.py`)

Checks multiple data sources and alerts if any are stale or missing. Alerts cascade: Telegram DM first, then security.db fallback.

**Checks:**

| Check | Data Source | Threshold | Alert Severity |
|-------|------------|-----------|----------------|
| ops-custodian | `service_health.last_check_at` | >15 min stale | High |
| SI collector | `system_metrics` for `node='HERMES_SI_NODE'` | >30 min stale | High |
| snapshot.json | File mtime | >10 min stale | Medium |
| Dashboard server | `GET /api/health` | Non-200 or unhealthy | Medium |

**Alert routing:**

```python
def alert(message):
    # Primary: Telegram (silent — disable_notification=True)
    ok = send_telegram_alert(message)
    
    # Fallback: security.db (always works, no external deps)
    if not ok:
        log_security_finding(message)
```

**Why silent Telegram?** The user's notification hygiene rule: operational alerts go to DB/logs ONLY. The watchdog is the exception — it alerts about the alerting system itself, so a silent Telegram message is appropriate. The user can see it when they check Telegram but it won't buzz their phone.

**Cron:**
```cron
*/10 * * * * cd ~/.hermes/aiops/dashboard && python3 watchdog.py --check-once
```

---

## Integration with Generator Pipeline

The `generator.py` that builds `index.html` must also include the polling script. If the polling JS is only in the static file, it gets overwritten every time `generator.py` runs.

**Fix:** Patch `generator.py`'s HTML template to emit the same `<script>` block. Then regenerate the dashboard:

```bash
cd ~/.hermes/aiops/dashboard && python3 generator.py
```

---

## Files Created

| File | Purpose |
|------|---------|
| `~/.hermes/aiops/dashboard/dashboard_server.py` | HTTP server with `/api/snapshot` and `/api/health` |
| `~/.hermes/aiops/dashboard/watchdog.py` | Multi-check watchdog with Telegram + DB fallback |
| `~/.hermes/aiops/dashboard/index.html` | Dashboard with embedded polling JS (regenerated) |

## Pitfalls

1. **Column name mismatch:** `service_health` uses `last_check_at`, not `last_check` (discovered during watchdog test run)
2. **security.db schema mismatch:** `security_findings` has no `source` column; use `agent_source` and `title` instead
3. **Generator overwrite:** Always patch `generator.py` template AND regenerate, or the polling JS gets lost on next dashboard refresh
4. **Stale process after patch:** If you patch a module used by a long-running daemon, kill existing processes (see pmorg_architecture stale process pitfall)
