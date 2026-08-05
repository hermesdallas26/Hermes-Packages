#!/usr/bin/env python3
"""
Hermes Unified Dashboard
FastAPI + Google OAuth 2.0 + Live Data from snapshot.json
Authorized user: chadillac23@gmail.com

SECURITY: All routes MUST use Depends(require_auth). The only exception is /health.
The controller is internet-facing — any route without auth exposes data publicly.
"""
import os
import json
import uuid
from pathlib import Path
from datetime import datetime

from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.responses import HTMLResponse, RedirectResponse, FileResponse
from starlette.middleware.sessions import SessionMiddleware
from authlib.integrations.starlette_client import OAuth
import uvicorn
import sqlite3

BASE_DIR = Path(__file__).parent
SNAPSHOT_PATH = BASE_DIR / "data" / "snapshot.json"
PIPELINE_PATH = BASE_DIR / "data" / "pipeline.json"
ROADMAP_PATH = BASE_DIR / "data" / "roadmap.json"

# ── Config ──────────────────────────────────────────────────────────
GOOGLE_CLIENT_ID = os.environ.get(
    "GOOGLE_CLIENT_ID",
    "YOUR_GOOGLE_CLIENT_ID"
)
GOOGLE_CLIENT_SECRET = os.environ.get(
    "GOOGLE_CLIENT_SECRET",
    "YOUR_GOOGLE_CLIENT_SECRET"
)
OAUTH_REDIRECT_URI = os.environ.get(
    "OAUTH_REDIRECT_URI",
    "https://localhost:8443/auth/callback"
)
ALLOWED_EMAIL = "chadillac23@gmail.com"

# ── PMOrg API Config ────────────────────────────────────────────────
PMORG_API_KEY = os.environ.get("PMORG_API_KEY", "")
if not PMORG_API_KEY:
    _env_path = Path.home() / ".hermes" / ".env"
    if _env_path.exists():
        for _line in _env_path.read_text().splitlines():
            if _line.startswith("PMORG_API_KEY="):
                PMORG_API_KEY = _line.split("=", 1)[1].strip()
                break
DB_PATH = BASE_DIR.parent / "research_council" / "research.db"

SECRET_KEY = os.environ.get("DASHBOARD_SECRET_KEY", uuid.uuid4().hex)

# ── OAuth Setup ──────────────────────────────────────────────────────
oauth = OAuth()
oauth.register(
    name="google",
    client_id=GOOGLE_CLIENT_ID,
    client_secret=GOOGLE_CLIENT_SECRET,
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"},
    redirect_uri=OAUTH_REDIRECT_URI,
)

# ── App & Middleware ─────────────────────────────────────────────────
app = FastAPI(title="Hermes Unified Dashboard")
app.add_middleware(
    SessionMiddleware,
    secret_key=SECRET_KEY,
    session_cookie="hermes_session",
    max_age=3600 * 8,
    same_site="lax",
    https_only=True,
)


# ── Data Loader ─────────────────────────────────────────────────────
def load_snapshot():
    """Load data snapshot from Dallas. Returns dict or empty fallback."""
    try:
        if SNAPSHOT_PATH.exists():
            return json.loads(SNAPSHOT_PATH.read_text())
    except Exception:
        pass
    return {
        "generated_at": "never",
        "ops": {"services_total": {"total": 0, "healthy": 0, "unhealthy": 0}, "anomalies": [], "pending_updates": {"total": 0, "critical": 0}},
        "aiops": {"incidents": {"total": 0, "critical": 0, "high": 0}, "problems": {"total": 0}, "patterns": {"total": 0}},
        "security": {"findings": {"total": 0, "critical": 0, "high": 0, "open": 0}, "remediations": {"total": 0}},
    }


def load_pipeline():
    """Load pipeline data (projects + parking lot) from Dallas sync."""
    try:
        if PIPELINE_PATH.exists():
            return json.loads(PIPELINE_PATH.read_text())
    except Exception:
        pass
    return {
        "generated_at": "never",
        "parking_lot": {"items": [], "archive": [], "summary": {"total_active": 0, "total_archived": 0, "by_status": {}}},
        "projects": {"projects": [], "summary": {"total_projects": 0, "by_status": {}, "total_epics": 0, "total_tasks": 0}},
    }

# ── Auth Dependency ──────────────────────────────────────────────────
async def require_auth(request: Request):
    user = request.session.get("user")
    if user is None:
        raise HTTPException(status_code=307, headers={"Location": "/login"})
    return user


async def require_api_key(request: Request):
    key = request.headers.get("X-API-Key", "")
    if not key or key != PMORG_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
    return {"agent_id": request.headers.get("X-Agent-Id", "unknown")}


# ── Routes ───────────────────────────────────────────────────────────
@app.get("/health")
def health():
    return {"status": "ok", "node": "controller-key"}


@app.get("/api/data")
def api_data(user: dict = Depends(require_auth)):
    """Raw JSON data for external consumers or AJAX polling."""
    return load_snapshot()


@app.get("/api/pipeline")
def api_pipeline(user: dict = Depends(require_auth)):
    """Pipeline data for AJAX polling."""
    return load_pipeline()


@app.get("/pipeline", response_class=HTMLResponse)
async def pipeline_page(request: Request, user: dict = Depends(require_auth)):
    """Project Pipeline Dashboard sub-page."""
    pipeline_html = BASE_DIR / "projects.html"
    if not pipeline_html.exists():
        raise HTTPException(status_code=404, detail="Pipeline page not found")
    return HTMLResponse(content=pipeline_html.read_text())


@app.get("/api/roadmap")
def api_roadmap(user: dict = Depends(require_auth)):
    """Roadmap data — completed projects, priorities, discontinued."""
    try:
        if ROADMAP_PATH.exists():
            return json.loads(ROADMAP_PATH.read_text())
    except Exception:
        pass
    return {
        "generated_at": "never",
        "priorities": [
            {"id": "p1", "name": "Priority 1 (Now)", "description": "Immediate focus", "project_ids": []},
            {"id": "p2", "name": "Priority 2 (Next)", "description": "Upcoming work", "project_ids": []},
            {"id": "p3", "name": "Priority 3 (Later)", "description": "Future planning", "project_ids": []},
        ],
        "discontinued": [],
        "completed_projects": [],
    }


@app.put("/api/roadmap")
async def update_roadmap(request: Request):
    """Save roadmap data from drag-and-drop persistence.
    
    Accepts either session cookie auth OR X-Roadmap-Token header auth.
    The token is embedded in the HTML page so the JS can send it.
    """
    # Check for header-based token auth first
    token = request.headers.get("X-Roadmap-Token", "")
    expected_token = os.environ.get("ROADMAP_SAVE_TOKEN", "")
    if not expected_token:
        # Generate a stable token from the PMORG_API_KEY
        import hashlib
        expected_token = hashlib.sha256(PMORG_API_KEY.encode()).hexdigest()[:32]
    
    if token and token == expected_token:
        # Header auth succeeded
        pass
    else:
        # Fall back to session auth
        user = request.session.get("user")
        if user is None:
            raise HTTPException(status_code=401, detail="Not authenticated")
    
    try:
        body = await request.json()
        ROADMAP_PATH.write_text(json.dumps(body, indent=2))
        return {"status": "saved", "generated_at": body.get("generated_at", "")}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/roadmap_cards.js")
async def serve_roadmap_cards_js():
    path = BASE_DIR / "roadmap_cards.js"
    if path.exists():
        return FileResponse(path=str(path), media_type="application/javascript")
    raise HTTPException(status_code=404)

@app.get("/roadmap_dragdrop.js")
async def serve_roadmap_dragdrop_js():
    path = BASE_DIR / "roadmap_dragdrop.js"
    if path.exists():
        return FileResponse(path=str(path), media_type="application/javascript")
    raise HTTPException(status_code=404)

@app.get("/roadmap_lanes.js")
async def serve_roadmap_lanes_js():
    path = BASE_DIR / "roadmap_lanes.js"
    if path.exists():
        return FileResponse(path=str(path), media_type="application/javascript")
    raise HTTPException(status_code=404)

@app.get("/pages_dropdown.js")
async def serve_pages_dropdown_js():
    path = BASE_DIR / "pages_dropdown.js"
    if path.exists():
        return FileResponse(path=str(path), media_type="application/javascript")
    raise HTTPException(status_code=404)

@app.get("/roadmap", response_class=HTMLResponse)
async def roadmap_page(request: Request, user: dict = Depends(require_auth)):
    """Roadmap — project priorities sub-page."""
    roadmap_html = BASE_DIR / "roadmap.html"
    if not roadmap_html.exists():
        raise HTTPException(status_code=404, detail="Roadmap page not found")
    import hashlib
    save_token = hashlib.sha256(PMORG_API_KEY.encode()).hexdigest()[:32]
    html = roadmap_html.read_text()
    # Inject the token as a meta tag the JS can read
    html = html.replace("</head>", '<meta name="roadmap-token" content="' + save_token + '"></head>', 1)
    return HTMLResponse(content=html)


@app.get("/login")
async def login(request: Request):
    state = str(uuid.uuid4())
    request.session["oauth_state"] = state
    return await oauth.google.authorize_redirect(request, OAUTH_REDIRECT_URI, state=state)


@app.get("/auth/callback")
async def auth_callback(request: Request):
    try:
        token = await oauth.google.authorize_access_token(request)
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"OAuth authentication failed: {e}")

    user_info = token.get("userinfo")
    if not user_info:
        raise HTTPException(status_code=401, detail="No user info in OAuth token")

    email = user_info.get("email", "").lower()
    if email != ALLOWED_EMAIL:
        raise HTTPException(status_code=403, detail=f"Access denied. {email} is not authorized.")

    request.session["user"] = {
        "email": email,
        "name": user_info.get("name", ""),
        "picture": user_info.get("picture", ""),
        "auth_time": datetime.utcnow().isoformat(),
    }
    return RedirectResponse(url="/")


@app.get("/logout")
async def logout(request: Request):
    request.session.pop("user", None)
    return RedirectResponse(url="/login")


# ── Dashboard (Protected) ────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, user: dict = Depends(require_auth)):
    display_name = user.get("name", user.get("email", "???"))
    snap = load_snapshot()

    ops = snap.get("ops", {})
    aiops = snap.get("aiops", {})
    sec = snap.get("security", {})

    svc = ops.get("services_total", {})
    svc_total = svc.get("total", 0)
    svc_healthy = svc.get("healthy", 0)
    svc_unhealthy = svc.get("unhealthy", 0)

    anomalies = ops.get("anomalies", [])
    anomaly_count = sum(a.get("count", 0) for a in anomalies)
    anomaly_severities = ", ".join(f"{a['severity']}: {a['count']}" for a in anomalies) if anomalies else "none"

    updates = ops.get("pending_updates", {})
    upd_total = updates.get("total") or 0
    upd_critical = updates.get("critical") or 0

    inc = aiops.get("incidents", {})
    inc_total = inc.get("total", 0) or 0
    inc_critical = inc.get("critical") or 0
    inc_high = inc.get("high") or 0

    prob = aiops.get("problems", {})
    prob_total = prob.get("total", 0)

    findings = sec.get("findings", {})
    find_total = findings.get("total", 0)
    find_critical = findings.get("critical") or 0
    find_high = findings.get("high") or 0
    find_open = findings.get("open") or 0

    # Topology health per node
    node_health = {}
    for node_svc in ops.get("services_by_node", []):
        node = node_svc.get("node", "unknown")
        total = node_svc.get("total", 0)
        healthy = node_svc.get("healthy", 0)
        if healthy == total and total > 0:
            node_health[node] = "active"
        elif healthy > 0:
            node_health[node] = "warning"
        else:
            node_health[node] = "down"

    dallas_health = node_health.get("hermes-node", "active")
    ctrl_health = node_health.get("controller-key", "active")
    si_health = node_health.get("hermes-si", "active")

    generated = snap.get("generated_at", "unknown")

    return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>Hermes Dashboard</title>
    <style>
        body {{
            background: #0d1117; color: #c9d1d9;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
            margin: 0; padding: 2rem; min-height: 100vh;
        }}
        h1 {{ color: #58a6ff; margin-bottom: 0.5rem; }}
        .header {{
            display: flex; justify-content: space-between; align-items: center;
            border-bottom: 1px solid #30363d; padding-bottom: 1rem; margin-bottom: 2rem;
        }}
        .user-info {{ display: flex; align-items: center; gap: 1rem; font-size: 0.9rem; color: #8b949e; }}
        .user-info img {{ width: 36px; height: 36px; border-radius: 50%; border: 2px solid #58a6ff; }}
        .logout-btn {{
            background: transparent; border: 1px solid #30363d; color: #8b949e;
            padding: 0.4rem 1rem; border-radius: 6px; cursor: pointer;
            text-decoration: none; font-size: 0.85rem;
        }}
        .logout-btn:hover {{ border-color: #f85149; color: #f85149; }}
        .card {{
            background: #161b22; border: 1px solid #30363d;
            border-radius: 8px; padding: 1.5rem; margin: 1rem 0;
        }}
        .card h2 {{ margin-top: 0; color: #e6edf3; font-size: 1.1rem; }}
        .grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
            gap: 1.5rem;
        }}
        .metric {{ font-size: 2rem; font-weight: bold; color: #58a6ff; }}
        .positive {{ color: #3fb950; }}
        .negative {{ color: #f85149; }}
        .warning {{ color: #d29922; }}
        .topology {{
            display: flex; justify-content: center; align-items: center;
            gap: 0; padding: 2rem;
        }}
        .node {{
            text-align: center; padding: 1.5rem 2rem;
            border: 2px solid #30363d; border-radius: 12px;
            background: #0d1117; min-width: 120px; margin: 0 0.25rem;
        }}
        .node.active {{ border-color: #3fb950; }}
        .node.warning {{ border-color: #d29922; }}
        .node.down {{ border-color: #f85149; }}
        .link {{ font-size: 2.5rem; color: #ffffff; padding: 0 0.5rem; }}
        .status-dot {{
            display: inline-block; width: 10px; height: 10px;
            border-radius: 50%; margin-right: 6px;
        }}

        .pipeline-btn-big {{
            display: inline-block;
            background: #238636;
            color: #ffffff;
            padding: 0.8rem 2rem;
            border-radius: 8px;
            text-decoration: none;
            font-size: 1.05rem;
            font-weight: 600;
            border: 2px solid #2ea043;
            transition: background 0.2s, transform 0.1s;
            white-space: nowrap;
        }}
        .pipeline-btn-big:hover {{
            background: #2ea043;
            text-decoration: none;
        }}
        .pipeline-btn-big:active {{
            transform: scale(0.98);
        }}
        .pipeline-btn-big.yellow {{
            background: #d29922;
            border-color: #e3b341;
        }}
        .pipeline-btn-big.yellow:hover {{
            background: #e3b341;
        }}
        .footer {{
            margin-top: 3rem; padding-top: 1rem;
            border-top: 1px solid #30363d;
            font-size: 0.8rem; color: #484f58;
        }}
        .section-title {{
            color: #e6edf3; font-size: 1rem; font-weight: 600;
            margin: 1.5rem 0 0.75rem 0;
            border-left: 3px solid #58a6ff;
            padding-left: 0.75rem;
        }}
        .data-stale {{ color: #d29922; font-size: 0.8rem; }}
        .subtext {{ color: #8b949e; font-size: 0.85rem; }}
        .pages-dropdown {{ position: relative; display: inline-block; }}
        .pages-btn {{
            background: transparent; border: 1px solid #30363d; color: #8b949e;
            padding: 0.4rem 1rem; border-radius: 6px; cursor: pointer;
            text-decoration: none; font-size: 0.85rem; display: inline-flex; align-items: center; gap: 0.4rem;
        }}
        .pages-btn:hover {{ border-color: #58a6ff; color: #58a6ff; }}
        .pages-dropdown-content {{
            display: none; position: absolute; right: 0; top: 100%; margin-top: 0.3rem;
            background: #161b22; border: 1px solid #30363d; border-radius: 8px;
            min-width: 220px; box-shadow: 0 8px 24px rgba(0,0,0,0.4); z-index: 100; overflow: hidden;
        }}
        .pages-dropdown.open .pages-dropdown-content {{ display: block; }}
        .pages-dropdown-content a {{
            display: flex; align-items: center; gap: 0.6rem;
            padding: 0.7rem 1rem; color: #c9d1d9; text-decoration: none; font-size: 0.85rem;
            border-bottom: 1px solid #21262d; transition: background 0.15s;
        }}
        .pages-dropdown-content a:last-child {{ border-bottom: none; }}
        .pages-dropdown-content a:hover {{ background: #1f6feb; color: #fff; }}
        .pages-dropdown-content .pages-icon {{ font-size: 1.1rem; }}
        .pages-dropdown-content .pages-label {{ font-weight: 600; }}
        .pages-dropdown-content .pages-desc {{ font-size: 0.75rem; color: #8b949e; }}
        .pages-dropdown-content a:hover .pages-desc {{ color: rgba(255,255,255,0.7); }}
    </style>
</head>
<body>
    <div class="header">
        <div>
            <h1>🌐 Hermes Unified Dashboard</h1>
            <div class="subtext">Comprehensive monitoring, AIOps, and cross-council coordination</div>
        </div>
        <div class="user-info">
            <img src="{user.get('picture', '')}" alt="avatar" onerror="this.style.display='none'">
            <span>{display_name}</span>
            <div class="pages-dropdown" id="pagesDropdown" style="margin-right:0.5rem;">
                <a href="#" class="pages-btn" id="pagesBtn">Pages &#9662;</a>
                <div class="pages-dropdown-content">
                    <a href="/"><span class="pages-icon">&#127760;</span><span><span class="pages-label">Dashboard</span><br><span class="pages-desc">Main overview page</span></span></a>
                    <a href="/the-map"><span class="pages-icon">&#128506;&#65039;</span><span><span class="pages-label">The Map</span><br><span class="pages-desc">Radial project visualization</span></span></a>
                    <a href="/pipeline"><span class="pages-icon">&#128203;</span><span><span class="pages-label">Pipeline</span><br><span class="pages-desc">PMOrg projects &amp; epics</span></span></a>
                    <a href="/parking_lot"><span class="pages-icon">&#129518;</span><span><span class="pages-label">Parking Lot</span><br><span class="pages-desc">Ideas &amp; submissions</span></span></a>
                    <a href="/roadmap"><span class="pages-icon">&#128506;&#65039;</span><span><span class="pages-label">Roadmap</span><br><span class="pages-desc">Project priorities &amp; planning</span></span></a>
                    <a href="/avatar"><span class="pages-icon">&#129302;</span><span><span class="pages-label">Avatar</span><br><span class="pages-desc">Digital human with TTS</span></span></a>
                    <a href="/omi_notes"><span class="pages-icon">&#128221;</span><span><span class="pages-label">Omi Notes</span><br><span class="pages-desc">Rosie transcript processing</span></span></a>
                <a href="/model-metrics"><span class="pages-icon">&#129302;</span><span><span class="pages-label">Model Metrics</span><br><span class="pages-desc">Per-model usage &amp; recommendations</span></span></a>
                <a href="/project_actions"><span class="pages-icon">&#128204;</span><span><span class="pages-label">Project Actions</span><br><span class="pages-desc">Pending approvals &amp; decisions</span></span></a></div>
            </div>
            <a href="/logout" class="logout-btn">Logout</a>
        </div>
    </div>

    <!-- Topology: full width, top of page -->
    <div class="card">
        <h2>🏗️ Topology</h2>
        <div class="topology">
            <div class="node {dallas_health}">
                <div style="font-size:1.5rem;">🤠</div>
                <div style="font-weight:bold; margin:0.5rem 0;">Dallas</div>
                <div>
                    <span class="status-dot {'positive' if dallas_health == 'active' else 'warning' if dallas_health == 'warning' else 'negative'}"></span>
                    {'Healthy' if dallas_health == 'active' else 'Degraded' if dallas_health == 'warning' else 'Down'}
                </div>
            </div>
            <div class="link">↔</div>
            <div class="node {ctrl_health}">
                <div style="font-size:1.5rem;">☁️</div>
                <div style="font-weight:bold; margin:0.5rem 0;">Controller</div>
                <div>
                    <span class="status-dot {'positive' if ctrl_health == 'active' else 'warning' if ctrl_health == 'warning' else 'negative'}"></span>
                    {'Healthy' if ctrl_health == 'active' else 'Degraded' if ctrl_health == 'warning' else 'Down'}
                </div>
            </div>
            <div class="link">↔</div>
            <div class="node {si_health}">
                <div style="font-size:1.5rem;">👨‍🌾</div>
                <div style="font-weight:bold; margin:0.5rem 0;">SI</div>
                <div>
                    <span class="status-dot {'positive' if si_health == 'active' else 'warning' if si_health == 'warning' else 'negative'}"></span>
                    {'Healthy' if si_health == 'active' else 'Degraded' if si_health == 'warning' else 'Down'}
                </div>
            </div>
        </div>
    </div>

    <!-- Projects Section -->
    <div class="section-title">Projects</div>

    <div class="card" style="display:flex; align-items:center; justify-content:space-between; gap:1rem; flex-wrap:wrap;">
        <div>
            <div style="font-size:1.1rem; color:#e6edf3; font-weight:600;">The Map</div>
            <div class="subtext">Radial visualization of all projects, parking lot items &amp; epics</div>
        </div>
        <a href="/the-map" class="pipeline-btn-big yellow">Open The Map &#8594;</a>
    </div>

    <div class="card" style="display:flex; align-items:center; justify-content:space-between; gap:1rem; flex-wrap:wrap;">
        <div>
            <div style="font-size:1.1rem; color:#e6edf3; font-weight:600;">Project Actions</div>
            <div class="subtext">Pending approvals, acknowledgments &amp; workflow decisions</div>
        </div>
        <a href="/project_actions" class="pipeline-btn-big yellow">Open Project Actions &#8594;</a>
    </div>

    <div class="card" style="display:flex; align-items:center; justify-content:space-between; gap:1rem; flex-wrap:wrap;">
        <div>
            <div style="font-size:1.1rem; color:#e6edf3; font-weight:600;">Roadmap</div>
            <div class="subtext">Project priorities, planning &amp; long-term alignment</div>
        </div>
        <a href="/roadmap" class="pipeline-btn-big yellow">Open Roadmap &#8594;</a>
    </div>

    <div class="card" style="display:flex; align-items:center; justify-content:space-between; gap:1rem; flex-wrap:wrap;">
        <div>
            <div style="font-size:1.1rem; color:#e6edf3; font-weight:600;">Avatar</div>
            <div class="subtext">Digital human with text-to-speech status updates</div>
        </div>
        <a href="/avatar" class="pipeline-btn-big yellow">Open Avatar &#8594;</a>
    </div>

    <div class="card" style="display:flex; align-items:center; justify-content:space-between; gap:1rem; flex-wrap:wrap;">
        <div>
            <div style="font-size:1.1rem; color:#e6edf3; font-weight:600;">Omi Notes</div>
            <div class="subtext">Rosie transcript processing &amp; parking lot auto-detection</div>
        </div>
        <a href="/omi_notes" class="pipeline-btn-big">Open Omi Notes &#8594;</a>
    </div>

    <div class="card" style="display:flex; align-items:center; justify-content:space-between; gap:1rem; flex-wrap:wrap;">
        <div>
            <div style="font-size:1.1rem; color:#e6edf3; font-weight:600;">Parking Lot</div>
            <div class="subtext">Ideas, submissions &amp; graduated projects</div>
        </div>
        <a href="/parking_lot" class="pipeline-btn-big">Open Parking Lot &#8594;</a>
    </div>

    <div class="card" style="display:flex; align-items:center; justify-content:space-between; gap:1rem; flex-wrap:wrap;">
        <div>
            <div style="font-size:1.1rem; color:#e6edf3; font-weight:600;">Pipeline Dashboard</div>
            <div class="subtext">PMOrg projects, epics &amp; task tracking</div>
        </div>
        <a href="/pipeline" class="pipeline-btn-big">Open Pipeline Dashboard &#8594;</a>
    </div>

    <!-- Cost Section -->
    <div class="section-title">Cost</div>
    <div class="card">
        <h2>💰 Cost Analysis (30 days)</h2>
        <div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 1rem; margin-bottom: 1.5rem;">
            <div>
                <div class="metric" id="cost-total" style="color:#3fb950;">$—</div>
                <div class="subtext">Total Spend</div>
            </div>
            <div>
                <div class="metric" id="cost-tokens">—</div>
                <div class="subtext">Total Tokens</div>
            </div>
            <div>
                <div class="metric" id="cost-per-1k">$—</div>
                <div class="subtext">Cost per 1K tokens</div>
            </div>
            <div>
                <div class="metric" id="cost-remaining" style="color:#d29922;">$—</div>
                <div class="subtext">Credits Remaining</div>
            </div>
            <div>
                <div class="metric" id="cost-models">—</div>
                <div class="subtext">Models Used</div>
            </div>
        </div>

        <div style="margin-bottom: 1.5rem;">
            <h2 style="font-size:0.95rem; color:#8b949e; margin-bottom:0.5rem;">7-Day Cost History</h2>
            <canvas id="cost-history-chart" height="80"></canvas>
        </div>

        <div style="display:grid; grid-template-columns: 1fr 1fr; gap: 1.5rem;">
            <div>
                <h2 style="font-size:0.95rem; color:#8b949e; margin-bottom:0.5rem;">Cost by Model</h2>
                <div id="cost-by-model" style="font-size:0.85rem;"></div>
            </div>
            <div>
                <h2 style="font-size:0.95rem; color:#8b949e; margin-bottom:0.5rem;">Cost by Provider (Top 8)</h2>
                <div id="cost-by-provider" style="font-size:0.85rem;"></div>
            </div>
        </div>
    </div>

    <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
    <script>
    (async function() {{
        const API = "/api/cost";

        // Fetch all cost data from the single controller endpoint
        let costData = null;
        try {{
            const r = await fetch(API);
            if (r.ok) costData = await r.json();
        }} catch(e) {{ }}

        const totalRes = costData ? {{data: costData.total}} : null;
        const byModelRes = costData ? {{data: costData.by_model}} : null;
        const byProviderRes = costData ? {{data: costData.by_provider}} : null;
        const historyRes = costData ? {{data: costData.history}} : null;

        // Summary cards
        if (totalRes && totalRes.data) {{
            const d = totalRes.data;
            document.getElementById("cost-total").textContent = "$" + d.total_cost.toFixed(2);
            document.getElementById("cost-tokens").textContent = d.total_tokens > 1e6
                ? (d.total_tokens / 1e6).toFixed(1) + "M"
                : d.total_tokens > 1e3
                    ? (d.total_tokens / 1e3).toFixed(1) + "K"
                    : d.total_tokens;
            document.getElementById("cost-per-1k").textContent = "$" + d.cost_per_1k_tokens.toFixed(4);
        }}

        // Credits from synced snapshot
        if (costData && costData.credits) {{
            const remaining = costData.credits.total_credits - costData.credits.total_usage;
            document.getElementById("cost-remaining").textContent = "$" + remaining.toFixed(2);
        }}

        // Model count
        if (byModelRes && byModelRes.data) {{
            document.getElementById("cost-models").textContent = byModelRes.data.summary.total_models;
        }}

        // 7-day history bar chart
        if (historyRes && historyRes.data && historyRes.data.raw_data) {{
            const labels = historyRes.data.raw_data.map(d => d.date.substring(5));
            const costs = historyRes.data.raw_data.map(d => d.cost);

            new Chart(document.getElementById("cost-history-chart"), {{
                type: "bar",
                data: {{
                    labels: labels,
                    datasets: [{{
                        label: "Daily Cost ($)",
                        data: costs,
                        backgroundColor: "rgba(63, 185, 80, 0.3)",
                        borderColor: "rgba(63, 185, 80, 0.8)",
                        borderWidth: 1,
                        borderRadius: 4
                    }}]
                }},
                options: {{
                    responsive: true,
                    plugins: {{ legend: {{ display: false }} }},
                    scales: {{
                        y: {{
                            beginAtZero: true,
                            ticks: {{ color: "#8b949e", callback: v => "$" + v }},
                            grid: {{ color: "#21262d" }}
                        }},
                        x: {{
                            ticks: {{ color: "#8b949e" }},
                            grid: {{ display: false }}
                        }}
                    }}
                }}
            }});
        }}

        // Cost by model — horizontal bars
        if (byModelRes && byModelRes.data && byModelRes.data.models) {{
            const models = byModelRes.data.models;
            const maxCost = Math.max(...models.map(m => m.cost), 0.01);
            const html = models.map(m => {{
                const pct = (m.cost / maxCost * 100).toFixed(0);
                const share = m.percentage.toFixed(1);
                const shortName = m.model_id.length > 35 ? m.model_id.substring(0, 33) + "..." : m.model_id;
                return `
                    <div style="margin-bottom:0.6rem;">
                        <div style="display:flex; justify-content:space-between; margin-bottom:0.2rem;">
                            <span style="color:#c9d1d9;">${{shortName}}</span>
                            <span style="color:#3fb950; font-weight:600;">$${{m.cost.toFixed(2)}} (${{share}}%)</span>
                        </div>
                        <div style="background:#21262d; border-radius:4px; height:8px; overflow:hidden;">
                            <div style="background:#3fb950; height:100%; width:${{pct}}%; border-radius:4px;"></div>
                        </div>
                        <div style="color:#484f58; font-size:0.75rem; margin-top:0.2rem;">
                            ${{(m.tokens/1e6).toFixed(1)}}M tokens &middot; $${{m.cost_per_1k_tokens.toFixed(4)}}/1K &middot;
                            ${{m.providers ? m.providers.length : 0}} providers
                        </div>
                    </div>`;
            }}).join("");
            document.getElementById("cost-by-model").innerHTML = html;
        }}

        // Cost by provider — top 8
        if (byProviderRes && byProviderRes.data && byProviderRes.data.providers) {{
            const providers = byProviderRes.data.providers.slice(0, 8);
            const maxCost = Math.max(...providers.map(p => p.cost), 0.01);
            const html = providers.map(p => {{
                const pct = (p.cost / maxCost * 100).toFixed(0);
                const share = p.percentage.toFixed(1);
                const shortName = p.provider.length > 25 ? p.provider.substring(0, 23) + "..." : p.provider;
                return `
                    <div style="margin-bottom:0.6rem;">
                        <div style="display:flex; justify-content:space-between; margin-bottom:0.2rem;">
                            <span style="color:#c9d1d9;">${{shortName}}</span>
                            <span style="color:#d29922; font-weight:600;">$${{p.cost.toFixed(2)}} (${{share}}%)</span>
                        </div>
                        <div style="background:#21262d; border-radius:4px; height:8px; overflow:hidden;">
                            <div style="background:#d29922; height:100%; width:${{pct}}%; border-radius:4px;"></div>
                        </div>
                        <div style="color:#484f58; font-size:0.75rem; margin-top:0.2rem;">
                            ${{(p.tokens/1e6).toFixed(1)}}M tokens &middot; ${{p.models.length}} model(s)
                        </div>
                    </div>`;
            }}).join("");
            document.getElementById("cost-by-provider").innerHTML = html;
        }}
    }})();
    </script>


    <!-- Metrics Grid below topology -->
    <div class="section-title">Metrics</div>
    <div class="grid">
        <div class="card">
            <h2>📊 Service Health</h2>
            <div style="display:grid; grid-template-columns: 1fr 1fr 1fr; gap: 1rem;">
                <div>
                    <div class="metric">{svc_total}</div>
                    <div class="subtext">Monitored</div>
                </div>
                <div>
                    <div class="metric positive">{svc_healthy}</div>
                    <div class="subtext">Healthy</div>
                </div>
                <div>
                    <div class="metric {'negative' if svc_unhealthy > 0 else 'positive'}">{svc_unhealthy}</div>
                    <div class="subtext">Unhealthy</div>
                </div>
            </div>
            <div class="subtext" style="margin-top:0.75rem;">
                Active anomalies: {anomaly_count} ({anomaly_severities})
            </div>
        </div>

        <div class="card">
            <h2>🔔 AIOps</h2>
            <div style="display:grid; grid-template-columns: 1fr 1fr 1fr; gap: 1rem;">
                <div>
                    <div class="metric {'negative' if inc_total > 0 else 'positive'}">{inc_total}</div>
                    <div class="subtext">Active Incidents</div>
                </div>
                <div>
                    <div class="metric {'warning' if inc_critical > 0 else 'positive'}">{inc_critical}</div>
                    <div class="subtext">Critical</div>
                </div>
                <div>
                    <div class="metric {'warning' if prob_total > 0 else 'positive'}">{prob_total}</div>
                    <div class="subtext">Open Problems</div>
                </div>
            </div>
            <div class="subtext" style="margin-top:0.75rem;">
                Recent patterns (7d): {aiops.get('patterns', {}).get('total', 0)}
            </div>
        </div>

        <div class="card">
            <h2>🛡️ Security</h2>
            <div style="display:grid; grid-template-columns: 1fr 1fr 1fr; gap: 1rem;">
                <div>
                    <div class="metric">{find_total}</div>
                    <div class="subtext">Total Findings</div>
                </div>
                <div>
                    <div class="metric {'negative' if find_critical > 0 else 'positive'}">{find_critical}</div>
                    <div class="subtext">Critical</div>
                </div>
                <div>
                    <div class="metric">{find_open}</div>
                    <div class="subtext">Open</div>
                </div>
            </div>
            <div class="subtext" style="margin-top:0.75rem;">
                Remediations logged: {sec.get('remediations', {}).get('total', 0)}
            </div>
        </div>

        <div class="card">
            <h2>📦 Ops Updates</h2>
            <div style="display:grid; grid-template-columns: 1fr 1fr; gap: 1rem;">
                <div>
                    <div class="metric">{upd_total}</div>
                    <div class="subtext">Pending</div>
                </div>
                <div>
                    <div class="metric {'negative' if upd_critical > 0 else 'positive'}">{upd_critical}</div>
                    <div class="subtext">Critical Priority</div>
                </div>
            </div>
            <div class="subtext" style="margin-top:0.75rem;">
                Data synced from Dallas: {generated}
            </div>
        </div>
    </div>

    <div class="footer">
        Hermes Dashboard v1.1 | Phase 2 — Live data integration active |
        Node: controller-key | Session: {user.get('auth_time', '')}
    </div>
    <script src="/pages_dropdown.js"></script>

</body>
</html>"""



# ── PMOrg Routers ─────────────────────────────────────────────────
from pmorg_api import pmorg_router, agents_router, audit_log
# E0: The Map dashboard endpoints
from e0_api_endpoints import router as e0_router
app.include_router(pmorg_router, dependencies=[Depends(require_api_key)])
app.include_router(agents_router, dependencies=[Depends(require_api_key)])
app.include_router(e0_router, prefix="/api/v1/pmorgan", dependencies=[Depends(require_api_key)])

# ── Audit Logging Middleware ──────────────────────────────────────
@app.middleware("http")
async def audit_middleware(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/v1/") and request.method in {"POST", "PUT", "DELETE"}:
        agent_id = request.headers.get("X-Agent-Id", "unknown")
        audit_log(agent_id, request.method.lower(), "api", request.url.path)
    return response


# ── Project Actions API ─────────────────────────────────────────────────

@app.get("/api/project_actions")
def api_project_actions(user: dict = Depends(require_auth)):
    """Return all pending parking lot submissions and project epics needing attention."""
    import sqlite3 as _sqlite3
    from pathlib import Path as _Path
    import re as _re

    items = {"submissions": [], "epics": []}

    # Parse parking lot submissions
    sub_file = _Path.home() / ".hermes" / "dashboard" / "data" / "parking-lot-submissions.md"
    if sub_file.exists():
        content = sub_file.read_text()
        for line in content.splitlines():
            if "SUBMITTED" in line and "PARK-SUB" in line:
                # Format: "    NN||| [PARK-SUB-ID](link) | date | submitter | title | SUBMITTED | notes |"
                # Use regex to extract fields reliably
                m = _re.search(
                    r"\[(PARK-SUB-[^\]]+)\].*?\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*SUBMITTED\s*\|\s*(.*)",
                    line
                )
                if m:
                    items["submissions"].append({
                        "id": m.group(1),
                        "title": m.group(4).strip(),
                        "date": m.group(2),
                        "submitter": m.group(3).strip(),
                        "status": "SUBMITTED",
                        "notes": m.group(5).strip().rstrip(" |"),
                        "actions": ["promote", "defer", "reject"]
                    })

    # Query PMOrg DB for pending/in-progress epics
    db_path = BASE_DIR.parent / "research_council" / "research.db"
    if db_path.exists():
        try:
            conn = _sqlite3.connect(str(db_path))
            conn.row_factory = _sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT p.project_id, p.project_name, p.status as proj_status,
                       p.epic_count, p.priority,
                       e.epic_id, e.epic_name, e.status as epic_status,
                       e.pattern_stage, e.blocked_by, e.notes
                FROM pm_projects p
                LEFT JOIN pm_epics e ON p.project_id = e.project_id
                WHERE p.status IN ('active', 'in_progress', 'planning')
                AND e.status IN ('pending', 'in_progress')
                ORDER BY p.project_name, e.pattern_stage
            """)
            for row in cursor.fetchall():
                items["epics"].append({
                    "epic_id": row["epic_id"],
                    "project_id": row["project_id"],
                    "project_name": row["project_name"],
                    "project_status": row["proj_status"],
                    "epic_name": row["epic_name"] or "",
                    "epic_status": row["epic_status"] or "",
                    "pattern_stage": row["pattern_stage"] or "",
                    "blocked_by": row["blocked_by"] or "",
                    "notes": row["notes"] or "",
                    "actions": ["acknowledge", "hold"]
                })
            conn.close()
        except Exception as e:
            items["epics_error"] = str(e)

    return items


from fastapi import Request as _Request

@app.post("/api/project_actions/decision")
async def api_project_actions_decision(request: _Request, user: dict = Depends(require_auth)):
    """Handle a decision action on a pending item."""
    import sqlite3 as _sqlite3
    from pathlib import Path as _Path
    import re as _re
    from datetime import datetime as _dt

    body = await request.json()
    item_id = body.get("item_id", "")
    action = body.get("action", "")
    notes = body.get("notes", "")
    now = _dt.now().strftime("%Y-%m-%d %H:%M")

    # Handle parking lot submission actions
    if item_id.startswith("PARK-SUB"):
        sub_file = _Path.home() / ".hermes" / "dashboard" / "data" / "parking-lot-submissions.md"
        if not sub_file.exists():
            return {"success": False, "message": "Submissions file not found"}

        content = sub_file.read_text()
        new_status = {"promote": "PROMOTED", "defer": "DEFERRED", "reject": "REJECTED"}.get(action, "UNKNOWN")
        if new_status == "UNKNOWN":
            return {"success": False, "message": f"Unknown action: {action}"}

        lines = content.splitlines()
        updated = False
        for i, line in enumerate(lines):
            if item_id in line and "SUBMITTED" in line:
                lines[i] = line.replace("SUBMITTED", new_status)
                if notes:
                    lines[i] = lines[i].rstrip(" |") + f" | {notes} ({now}) |"
                else:
                    lines[i] = lines[i].rstrip(" |") + f" | Action: {action} ({now}) |"
                updated = True
                break

        if updated:
            sub_file.write_text("\n".join(lines))
            return {"success": True, "message": f"{item_id} marked as {new_status}"}
        return {"success": False, "message": f"{item_id} not found in submissions"}

    # Handle project epic actions
    elif item_id.startswith("E") or item_id.startswith("epic"):
        db_path = BASE_DIR.parent / "research_council" / "research.db"
        if not db_path.exists():
            return {"success": False, "message": "PMOrg DB not found"}

        try:
            conn = _sqlite3.connect(str(db_path))
            cursor = conn.cursor()

            if action == "acknowledge":
                cursor.execute(
                    "UPDATE pm_epics SET notes = COALESCE(notes, '') || ? WHERE epic_id = ?",
                    (f"\n[Acknowledged {now}]", item_id)
                )
                conn.commit()
                conn.close()
                return {"success": True, "message": f"{item_id} acknowledged"}
            elif action == "hold":
                cursor.execute(
                    "UPDATE pm_epics SET notes = COALESCE(notes, '') || ? WHERE epic_id = ?",
                    (f"\n[Hold requested {now}{' - ' + notes if notes else ''}]", item_id)
                )
                conn.commit()
                conn.close()
                return {"success": True, "message": f"{item_id} put on hold"}
            else:
                conn.close()
                return {"success": False, "message": f"Unknown action for epic: {action}"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    return {"success": False, "message": f"Unknown item_id format: {item_id}"}


@app.get("/project_actions", response_class=HTMLResponse)
def project_actions_page(user: dict = Depends(require_auth)):
    """Serve the Project Actions page."""
    html_path = BASE_DIR / "project_actions.html"
    if html_path.exists():
        return html_path.read_text()
    return "<h1>project_actions.html not found</h1>", 404


# ── Fay Avatar ──────────────────────────────────────────────────────
import subprocess as _subprocess
import tempfile as _tempfile
from fastapi.responses import FileResponse as _FileResponse

AVATAR_HTML = BASE_DIR / "avatar.html"

@app.get("/avatar", response_class=HTMLResponse)
async def avatar_page(request: Request, user: dict = Depends(require_auth)):
    """Fay Avatar — digital human with TTS speech."""
    if not AVATAR_HTML.exists():
        raise HTTPException(status_code=404, detail="Avatar page not found")
    return HTMLResponse(content=AVATAR_HTML.read_text())

@app.get("/api/avatar/health")
async def avatar_health(user: dict = Depends(require_auth)):
    """Check if TTS engine is available."""
    try:
        result = _subprocess.run(
            ["edge-tts", "--list-voices"],
            capture_output=True, text=True, timeout=10
        )
        available = result.returncode == 0
    except Exception:
        available = False
    return {"status": "online" if available else "offline", "tts_available": available}

@app.post("/api/avatar/speak")
async def avatar_speak(request: Request, user: dict = Depends(require_auth)):
    """Generate TTS audio from text and return as audio/wav file."""
    try:
        body = await request.json()
        text = body.get("text", "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="text is required")
        if len(text) > 1000:
            text = text[:1000]

        # Generate TTS audio using edge-tts
        tmp = _tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
        tmp_path = tmp.name
        tmp.close()

        result = _subprocess.run(
            ["edge-tts", "--voice", "en-US-AriaNeural", "--text", text, "--write-media", tmp_path],
            capture_output=True, text=True, timeout=30
        )

        if result.returncode != 0:
            raise HTTPException(status_code=500, detail=f"TTS failed: {result.stderr[:200]}")

        return _FileResponse(
            path=tmp_path,
            media_type="audio/mpeg",
            filename="avatar-speech.mp3",
            headers={
                "Content-Disposition": 'inline; filename="avatar-speech.mp3"',
                "Cache-Control": "no-cache"
            }
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    ssl_key = BASE_DIR / "ssl.key"
    ssl_cert = BASE_DIR / "ssl.crt"
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8443,
        ssl_keyfile=str(ssl_key),
        ssl_certfile=str(ssl_cert),
        reload=False,
    )

# ── Research Reports ─────────────────────────────────────────────────
@app.get("/reports/{filename}")
@app.get("/api/omi_notes")
def api_omi_notes(user: dict = Depends(require_auth)):
    """Omi Notes data for AJAX polling."""
    path = BASE_DIR / "data" / "omi_notes.json"
    try:
        if path.exists():
            return json.loads(path.read_text())
    except Exception:
        pass
    return {"notes": [], "stats": {"total": 0}, "processing_stats": {}, "shopping_items": [], "recent_audits": []}

@app.get("/omi_notes", response_class=HTMLResponse)
async def omi_notes_page(request: Request, user: dict = Depends(require_auth)):
    """Omi Notes sub-page."""
    html_path = BASE_DIR / "omi_notes.html"
    if not html_path.exists():
        raise HTTPException(status_code=404, detail="Page not found")
    return HTMLResponse(content=html_path.read_text())


async def serve_report(filename: str, user: dict = Depends(require_auth)):
    """Serve a research report HTML or audio file from reports/ directory."""
    from fastapi.responses import FileResponse
    # Sanitize — no directory traversal
    safe_name = filename.replace("..", "").replace("/", "")
    report_path = BASE_DIR / "reports" / safe_name
    if not report_path.exists():
        raise HTTPException(status_code=404, detail="Report not found")
    ext = report_path.suffix.lower()
    content_types = {".html": "text/html", ".mp3": "audio/mpeg"}
    content_type = content_types.get(ext, "application/octet-stream")
    return FileResponse(path=str(report_path), media_type=content_type)

@app.get("/api/parking_lot")
def api_parking_lot(user: dict = Depends(require_auth)):
    """Parking lot data from pipeline.json."""
    path = BASE_DIR / "data" / "pipeline.json"
    try:
        if path.exists():
            data = json.loads(path.read_text())
            return data.get("parking_lot", {"items": [], "archive": [], "summary": {}})
    except Exception:
        pass
    return {"items": [], "archive": [], "summary": {}}

@app.get("/parking_lot", response_class=HTMLResponse)
async def parking_lot_page(request: Request, user: dict = Depends(require_auth)):
    """Parking Lot sub-page."""
    html_path = BASE_DIR / "parking_lot.html"
    if not html_path.exists():
        raise HTTPException(status_code=404, detail="Page not found")
    return HTMLResponse(content=html_path.read_text())

# ── The Map Dashboard ──────────────────────────────────────────────

@app.get("/the-map", response_class=HTMLResponse)
async def the_map_page(request: Request, user: dict = Depends(require_auth)):
    """The Map — Visual Multi-Agent Work Tracking Dashboard."""
    html_path = BASE_DIR / "the-map.html"
    if not html_path.exists():
        raise HTTPException(status_code=404, detail="Page not found")
    return HTMLResponse(content=html_path.read_text())

@app.get("/api/the-map")
async def the_map_data(user: dict = Depends(require_auth)):
    """Serve the-map.json data."""
    import json
    data_path = BASE_DIR / "data" / "the-map.json"
    if not data_path.exists():
        return {"error": "data not found", "hub": {"total_projects": 0, "total_epics": 0, "total_agents": 0}, "projects": [], "agents": [], "queue": {"waiting_room": []}}
    return json.loads(data_path.read_text())

@app.get("/api/the-map/stream")
async def the_map_stream(request: Request, user: dict = Depends(require_auth)):
    """SSE endpoint — pushes updates when the-map.json changes."""
    import asyncio, json
    from fastapi.responses import StreamingResponse
    data_path = BASE_DIR / "data" / "the-map.json"
    last_data = None
    async def event_generator():
        nonlocal last_data
        while True:
            try:
                if data_path.exists():
                    raw = data_path.read_text()
                    if raw != last_data:
                        data = json.loads(raw)
                        yield f"data: {json.dumps(data)}\n\n"
                        last_data = raw
            except Exception:
                pass
            await asyncio.sleep(5)
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"}
    )


@app.get("/api/cost")
def api_cost(user: dict = Depends(require_auth)):
    """Cost analysis data from CAD API synced from Dallas."""
    path = BASE_DIR / "data" / "cost-snapshot.json"
    try:
        if path.exists():
            return json.loads(path.read_text())
    except Exception:
        pass
    return {"total": {}, "by_model": {}, "by_provider": {}, "history": {}, "credits": {}}


@app.get("/api/model-metrics")
def api_model_metrics(user: dict = Depends(require_auth)):
    """Per-model usage metrics from benchmark and cost data."""
    path = BASE_DIR / "data" / "model_metrics.json"
    try:
        if path.exists():
            return json.loads(path.read_text())
    except Exception:
        pass
    return {"models": [], "summary": {}, "generated_at": "never", "total_models": 0}


@app.get("/model-metrics", response_class=HTMLResponse)
def model_metrics_page(user: dict = Depends(require_auth)):
    """Per-model usage metrics page."""
    html_path = BASE_DIR / "model-metrics.html"
    if not html_path.exists():
        raise HTTPException(status_code=404, detail="Model metrics page not found")
    return HTMLResponse(content=html_path.read_text())
