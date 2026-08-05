#!/usr/bin/env python3
"""
Roadmap Bridge — Populate roadmap.json from PMOrg API + the-map.json

Fetches completed projects from the PMOrg API and completed parking lot items
from the-map.json, then writes the combined data to roadmap.json while
preserving existing priority assignments and discontinued items.

Usage:
    python3 roadmap_bridge.py [--scp]
"""

import json
import os
import sys
import subprocess
from pathlib import Path
from datetime import datetime, timezone

# ── Paths ──────────────────────────────────────────────────────────
DASHBOARD_DATA = Path.home() / ".hermes" / "dashboard" / "data"
ROADMAP_PATH = DASHBOARD_DATA / "roadmap.json"
THE_MAP_PATH = DASHBOARD_DATA / "the-map.json"
CONTOLLER_ROADMAP = "hermes-node@controller-key:~/.hermes/dashboard/data/roadmap.json"

# ── API Config ─────────────────────────────────────────────────────
PMORG_API_URL = "https://localhost:8443/api/v1/pmorgan/projects"
PMORG_API_KEY = os.environ.get("PMORG_API_KEY", "")

# Fallback: read from .env
if not PMORG_API_KEY:
    env_path = Path.home() / ".hermes" / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            if line.startswith("PMORG_API_KEY="):
                PMORG_API_KEY = line.split("=", 1)[1].strip()
                break

SSH_KEY = Path.home() / ".ssh" / "controller-key"
SSH_DEST = "hermes-node@controller-key"


def fetch_pmorg_projects() -> list[dict]:
    """Fetch all projects from PMOrg API, return completed ones."""
    import urllib.request
    import ssl

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    req = urllib.request.Request(
        PMORG_API_URL,
        headers={"X-API-Key": PMORG_API_KEY},
        method="GET",
    )

    try:
        with urllib.request.urlopen(req, context=ctx, timeout=15) as resp:
            data = json.loads(resp.read().decode())
    except Exception as e:
        print(f"[ERROR] Failed to fetch PMOrg projects: {e}", file=sys.stderr)
        return []

    # Normalize: API returns list or dict with projects key
    projects = data if isinstance(data, list) else data.get("projects", data.get("data", []))
    completed = [p for p in projects if p.get("status") == "completed"]
    print(f"[OK] Fetched {len(projects)} projects ({len(completed)} completed)")
    return completed


def fetch_parking_lot_completed(the_map_path: Path) -> list[dict]:
    """Fetch completed/promoted parking lot items from the-map.json."""
    if not the_map_path.exists():
        print(f"[WARN] the-map.json not found at {the_map_path}")
        return []

    try:
        data = json.loads(the_map_path.read_text())
    except Exception as e:
        print(f"[ERROR] Failed to read the-map.json: {e}", file=sys.stderr)
        return []

    parking = data.get("parking_lot", [])
    if isinstance(parking, dict):
        parking = parking.get("items", [])

    completed = []
    for item in parking:
        # Consider promoted or completed status
        if item.get("promoted_to_project_id") or item.get("status", "").lower() in ("completed", "done", "graduated"):
            completed.append({
                "project_id": item.get("promoted_to_project_id") or item.get("id", "park_" + item.get("id", "unknown")),
                "project_name": item.get("title", "Unknown"),
                "description": item.get("notes", "") or item.get("title", ""),
                "pattern_type": "parking_lot",
                "completed_date": item.get("completed_at", "") or "",
                "epic_count": 0,
                "source": "parking_lot",
                "original_id": item.get("id", ""),
            })

    print(f"[OK] Found {len(completed)} completed parking lot items")
    return completed


def format_project_entry(project: dict) -> dict:
    """Format a PMOrg project into roadmap completed_projects entry."""
    return {
        "project_id": project.get("project_id", ""),
        "project_name": project.get("project_name", "Unknown"),
        "description": (project.get("description") or "").split("\n")[0][:200],
        "pattern_type": project.get("pattern_type", "unknown"),
        "completed_date": project.get("actual_end_date") or project.get("completed_at", ""),
        "epic_count": project.get("epic_count", 0),
        "source": "pmorg",
    }


def load_existing_roadmap() -> dict:
    """Load existing roadmap.json to preserve priorities and discontinued."""
    if ROADMAP_PATH.exists():
        try:
            return json.loads(ROADMAP_PATH.read_text())
        except Exception:
            pass

    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "priorities": [
            {"id": "p1", "name": "Priority 1 (Now)", "description": "Immediate focus — active development", "project_ids": []},
            {"id": "p2", "name": "Priority 2 (Next)", "description": "Upcoming work — next in queue", "project_ids": []},
            {"id": "p3", "name": "Priority 3 (Later)", "description": "Future planning — on the horizon", "project_ids": []},
        ],
        "discontinued": [],
        "completed_projects": [],
    }


def scp_to_controller(local_path: Path, remote_path: str):
    """SCP a file to the controller node."""
    cmd = [
        "scp", "-i", str(SSH_KEY),
        str(local_path),
        f"{SSH_DEST}:{remote_path}",
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=30)
        print(f"[OK] SCP'd to controller: {remote_path}")
    except subprocess.CalledProcessError as e:
        print(f"[ERROR] SCP failed: {e.stderr.decode()}", file=sys.stderr)
        sys.exit(1)


def main():
    scp_mode = "--scp" in sys.argv

    # 1. Load existing roadmap (preserves priority assignments & discontinued)
    roadmap = load_existing_roadmap()
    existing_completed_ids = {p["project_id"] for p in roadmap.get("completed_projects", [])}
    existing_discontinued = roadmap.get("discontinued", [])
    existing_priorities = roadmap.get("priorities", [])

    print(f"[INFO] Existing roadmap: {len(roadmap.get('completed_projects', []))} completed, "
          f"{len(existing_discontinued)} discontinued, "
          f"{sum(len(p.get('project_ids', [])) for p in existing_priorities)} assigned to priorities")

    # 2. Fetch completed PMOrg projects
    completed_projects = fetch_pmorg_projects()
    formatted_projects = [format_project_entry(p) for p in completed_projects]

    # 3. Fetch completed parking lot items
    completed_parking = fetch_parking_lot_completed(THE_MAP_PATH)

    # 4. Merge: new items from API + existing items that still match (preserve user's data)
    all_completed = formatted_projects + completed_parking

    # Deduplicate by project_id
    seen = {}
    for item in all_completed:
        pid = item["project_id"]
        if pid not in seen:
            seen[pid] = item
        # Keep the one with more info
        elif item.get("epic_count", 0) > seen[pid].get("epic_count", 0):
            seen[pid] = item

    # Merge existing items that are no longer in API (manual entries)
    for existing in roadmap.get("completed_projects", []):
        pid = existing["project_id"]
        if pid not in seen:
            seen[pid] = existing

    roadmap["completed_projects"] = list(seen.values())
    roadmap["priorities"] = existing_priorities
    roadmap["discontinued"] = existing_discontinued
    roadmap["generated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # 5. Write locally
    ROADMAP_PATH.parent.mkdir(parents=True, exist_ok=True)
    ROADMAP_PATH.write_text(json.dumps(roadmap, indent=2))
    print(f"[OK] Written to {ROADMAP_PATH}")
    print(f"[INFO] Completed projects: {len(roadmap['completed_projects'])}")

    # 6. SCP to controller
    if scp_mode:
        scp_to_controller(ROADMAP_PATH, "~/.hermes/dashboard/data/roadmap.json")
    else:
        print("[INFO] Use --scp to copy to controller. For now, run SCP manually or add --scp")

    # 7. Verify priorities count
    for p in existing_priorities:
        print(f"[INFO]  {p['name']}: {len(p.get('project_ids', []))} projects assigned")


if __name__ == "__main__":
    main()
