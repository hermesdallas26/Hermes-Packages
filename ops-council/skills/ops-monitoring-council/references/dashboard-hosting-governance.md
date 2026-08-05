---
type: Reference
title: Dashboard Hosting Governance
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Remote Dashboard Hosting with HTTPS + Google OAuth

Session-derived recipe for deploying a FastAPI-based unified monitoring dashboard on a publicly reachable remote node (e.g., DigitalOcean droplet, cloud VM) when the primary hub lacks a public IP.

## When to Use This Pattern

- Primary hub (e.g., RPi5) has no public IP or NAT
- A remote managed node (e.g., Ziti controller droplet) already has a stable public IP
- You want a unified topology dashboard accessible from anywhere
- You refuse static passwords and want free auth

## Prerequisites

| Requirement | How to Verify |
|-------------|---------------|
| Remote node has public IP | `curl ifconfig.me` on the node |
| Python 3 + venv support | `python3 --version` + `python3 -m venv --help` |
| `python3-pip` installed | `python3 -m pip --version` |
| `python3.X-venv` package | On Ubuntu/Debian, `apt list --installed | grep python3-venv` |
| Port 8443 (or chosen port) is open | `sudo ss -tlnp | grep 8443` |
| No cloud firewall blocking the port | Check provider console (DO Firewall, AWS SG, etc.) |

**Common pitfall:** Ubuntu 22.04 ships with PEP 668 restriction — `pip install` outside a venv is blocked. Always use `python3 -m venv` + `venv/bin/pip install`.

## Step 1: Self-Signed SSL Certificate

Generate a 365-day self-signed certificate on the remote node:

```bash
# Create cert + key (no passphrase, no interactive prompts)
sudo openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout /etc/ssl/private/dashboard.key \
  -out /etc/ssl/certs/dashboard.crt \
  -subj "/CN=<node-public-ip>"

# Copy to user-writable path (systemd user services can't read /etc/ssl/private)
sudo cp /etc/ssl/private/dashboard.key ~/.hermes/dashboard/ssl.key
sudo cp /etc/ssl/certs/dashboard.crt ~/.hermes/dashboard/ssl.crt
sudo chown $(whoami):$(whoami) ~/.hermes/dashboard/ssl.*
chmod 600 ~/.hermes/dashboard/ssl.*
```

**Warning:** Browsers will show "Your connection is not private" for self-signed certs. Click **Advanced** → **Proceed to...** This is expected and acceptable for personal dashboards.

## Step 2: Python Environment

```bash
# Ubuntu/Debian: ensure venv support exists
sudo apt update
sudo apt install -y python3-pip python3.12-venv  # adjust version for your Python

# Create isolated venv
mkdir -p ~/.hermes/dashboard
python3 -m venv ~/.hermes/dashboard/venv

# Install packages
~/.hermes/dashboard/venv/bin/pip install fastapi uvicorn authlib jinja2 python-dotenv
```

**Verify:**
```bash
~/.hermes/dashboard/venv/bin/python -c "import fastapi, uvicorn, authlib; print('ok')"
```

## Step 3: FastAPI Skeleton App

Write `~/.hermes/dashboard/main.py`:

```python
#!/usr/bin/env python3
"""Hermes Unified Dashboard — FastAPI + self-signed HTTPS + Google OAuth placeholder."""
import os
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
import uvicorn

BASE_DIR = Path(__file__).parent
app = FastAPI(title="Hermes Unified Dashboard")

@app.get("/health")
def health():
    return {"status": "ok", "node": "HERMES_CONTROLLER_NODE"}

@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    # Placeholder until OAuth + live data are wired
    return """<!DOCTYPE html>
<html><head><meta charset="utf-8">
<title>Hermes Dashboard</title>
<style>
body{background:#0d1117;color:#c9d1d9;font-family:-apple-system,sans-serif;margin:0;padding:2rem}
h1{color:#58a6ff}
.card{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:1.5rem;margin:1rem 0}
.green{color:#3fb950}.red{color:#f85149}
.topology{display:flex;justify-content:space-around;align-items:center;padding:2rem}
.node{text-align:center;padding:1rem 2rem;border:2px solid #30363d;border-radius:12px;background:#161b22}
.link{font-size:2rem}
</style></head><body>
<h1>🌐 Hermes Unified Dashboard</h1>
<div class="card"><h2>Topology</h2>
<div class="topology">
<div class="node"><div>📡 Dallas</div><div class="green">● Healthy</div></div>
<div class="link">↔</div>
<div class="node"><div>☁️ Controller</div><div class="green">● Healthy</div></div>
<div class="link">↔</div>
<div class="node"><div>🏗️ SI</div><div class="green">● Healthy</div></div>
</div></div>
<div class="card"><h2>Status</h2>
<p>Dashboard placeholder. OAuth + live data integration coming in Phase 1.</p>
<p><span class="green">HTTPS active</span> — Self-signed certificate.</p>
</div></body></html>"""

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8443,
        ssl_keyfile=str(BASE_DIR / "ssl.key"),
        ssl_certfile=str(BASE_DIR / "ssl.crt"),
        reload=False,
    )
```

## Step 4: Systemd User Service

Create `~/.config/systemd/user/hermes-dashboard.service`:

```ini
[Unit]
Description=Hermes Unified Dashboard
After=network.target

[Service]
Type=simple
ExecStart=%h/.hermes/dashboard/venv/bin/python %h/.hermes/dashboard/main.py
WorkingDirectory=%h/.hermes/dashboard
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
```

**Enable and start:**
```bash
systemctl --user daemon-reload
systemctl --user enable hermes-dashboard.service
systemctl --user start hermes-dashboard.service
systemctl --user status hermes-dashboard.service --no-pager
```

**Verify from another host:**
```bash
curl -sk https://<node-public-ip>:8443/health
# Expected: {"status":"ok","node":"HERMES_CONTROLLER_NODE"}
```

## Step 5: Google OAuth 2.0 Setup

### Why Google OAuth

| Approach | Cost | Complexity | Notes |
|----------|------|------------|-------|
| Google OAuth | Free | Low | Your existing account; only whitelisted emails |
| Cloudflare Access | Free tier | Medium | Requires DNS proxying |
| Basic Auth (htpasswd) | Free | Low | Static passwords — rejected by user |
| Ziti-native auth | Free | High | Complex to implement |

### OAuth Consent Screen Mode

| Mode | HTTP Allowed | HTTPS Required | Use For |
|------|-------------|----------------|---------|
| **Testing** | Yes | No | Quick prototyping; "unverified app" warning |
| **In production** | **No** | **Yes** | Cleaner UX; no "unverified" banner |

**User preference:** This user chose **In production** with self-signed HTTPS over the simpler Testing mode. Always present both options and let the user decide.

### Google Cloud Console Steps

1. Go to https://console.cloud.google.com/apis/credentials
2. Create or select a project
3. **OAuth consent screen** → select **External** → fill app name + support email
4. **Publishing status:** set to **In production** (if you want no "unverified" banner)
5. **Credentials** → **Create OAuth 2.0 Client ID** → **Web application**
6. **Authorized redirect URIs:** Add **BOTH**:
   - `https://<public-ip>.nip.io:8443/auth/callback`
   - `https://<public-ip>:8443/auth/callback`
7. Download JSON → extract `client_id` and `client_secret`

### nip.io Workaround

If Google rejects raw IP redirect URIs (common), use `nip.io`:

```
https://161-35-120-171.nip.io:8443/auth/callback
```

`nip.io` resolves `161-35-120-171.nip.io` → `161.35.120.171`. It looks like a domain to Google but costs nothing and requires no DNS setup.

### FastAPI OAuth Integration (Known-Good Pattern)

After receiving `client_id` + `client_secret`, use this verified `main.py` structure:

```python
from authlib.integrations.starlette_client import OAuth, OAuthError
from starlette.middleware.sessions import SessionMiddleware  # ← correct import
from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.responses import RedirectResponse
import os

app = FastAPI()
app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("DASHBOARD_SECRET_KEY"),  # strong random string
    session_cookie="hermes_session",
    max_age=3600 * 8,
    same_site="lax",
    https_only=True,  # required for OAuth security
)

oauth = OAuth()
oauth.register(
    name="google",
    client_id=os.getenv("GOOGLE_CLIENT_ID"),
    client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"},
    redirect_uri=os.getenv("OAUTH_REDIRECT_URI"),
)

# Store secrets in ~/.hermes/dashboard/.env (mode 600), never in code
```

**Pitfall — Import name:** `starlette.middleware.sessions` is correct. Do NOT use `starlette_session` or `SessionMiddleware` from `starlette_session` package — those are third-party packages that may not be installed. The built-in `starlette.middleware.sessions` is available in any FastAPI/Uvicorn install.

**Pitfall — OAuth registration args:** Use `redirect_uri=` (not `redirect_uris=`) in `oauth.register()`. Authlib's `OAuth.register()` accepts `redirect_uri` as a string for the single callback URL.

## Troubleshooting

### Connection Timeout from Browser

**Symptom:** `https://<ip>:8443` never loads.

**Check cloud firewall:** DigitalOcean / AWS / GCP / OCI all have cloud-level firewalls *in addition to* host UFW/iptables.
- DO: Networking → Firewalls → add inbound TCP 8443
- AWS: Security Group → add inbound TCP 8443
- Check host-level too: `sudo ufw status`, `sudo iptables -L -n | grep 8443`

### "Unable to authenticate you" from DigitalOcean API

**Symptom:** `curl -H "Authorization: Bearer $DIGITALOCEAN_TOKEN" ...` returns 401.

**Root cause:** `DIGITALOCEAN_TOKEN` env var is unset or the token lacks firewall scope.

**Fix:** Set the token explicitly or ask the user to check DO console.

### `python3 -m venv` fails with "ensurepip is not available"

**Root cause:** Debian/Ubuntu ships Python without the `venv` module by default.

**Fix:**
```bash
sudo apt install -y python3.12-venv  # match your Python version
```

### `pip install` blocked by PEP 668

**Root cause:** System Python on Debian 12+/Ubuntu 22.04+ is externally managed.

**Fix:** Always use a virtual environment. Never use `--break-system-packages`.
```bash
python3 -m venv ~/.hermes/dashboard/venv
~/.hermes/dashboard/venv/bin/pip install fastapi uvicorn authlib
```

### Self-Signed Cert Permission Denied in systemd user service

**Root cause:** systemd user services cannot read `/etc/ssl/private/` (root-owned, 700).

**Fix:** Copy cert + key to the user's home directory and set ownership:
```bash
sudo cp /etc/ssl/private/dashboard.key ~/.hermes/dashboard/ssl.key
sudo cp /etc/ssl/certs/dashboard.crt ~/.hermes/dashboard/ssl.crt
sudo chown $(whoami):$(whoami) ~/.hermes/dashboard/ssl.*
chmod 600 ~/.hermes/dashboard/ssl.*
```

## Operational Commands

### Manual Restart (When Process Dies)

The dashboard is a single Python process. If `curl -sk https://<ip>:8443/health` returns `Connection refused` but the host shows no listener on 8443, the process has exited. Restart it manually:

```bash
ssh <node-alias> "bash -c 'cd ~/.hermes/dashboard && nohup ~/.hermes/dashboard/venv/bin/uvicorn main:app --host 0.0.0.0 --port 8443 --ssl-keyfile ssl.key --ssl-certfile ssl.crt > /tmp/dashboard.log 2>&1 &'"
```

**Verify:**
```bash
ssh <node-alias> "ss -tlnp | grep 8443"
# Should show: LISTEN 0 2048 0.0.0.0:8443 users:(("python",pid=...,fd=6))
```

**Note:** This manual restart is a temporary fix. For persistent operation, ensure the systemd user service (`hermes-dashboard.service`) is enabled and running. If the service is enabled but the process still dies, check `journalctl --user -u hermes-dashboard.service` for crash logs.

## Verified Environment

This recipe was validated end-to-end on:
- **Node:** `HERMES_CONTROLLER_NODE` (DigitalOcean droplet)
- **OS:** Ubuntu 22.04 LTS
- **Python:** 3.12.3
- **Public IP:** 161.35.120.171
- **Port:** 8443
- **Service:** `hermes-dashboard.service` (systemd user service)
- **SSL:** Self-signed, 365-day validity

## References

- `remote-node-onboarding` skill — for onboarding the controller into monitoring before hosting the dashboard
- `ops-monitoring-council` skill — for the unified topology data model and generator
- `security-council-architecture` skill — for cross-council status queries
