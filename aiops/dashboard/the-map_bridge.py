#!/usr/bin/env python3
"""
The Map Bridge Script
=====================
Fetches data from the PMOrg controller API (/api/v1/pmorgan/the-map) and
writes it to data/the-map.json for the dashboard. Also syncs the JSON
to the controller via SSH pipe.

Cron: every 2 minutes on Dallas
  */2 * * * * cd ~/.hermes/aiops/dashboard && python3 the-map_bridge.py >> ~/.hermes/logs/the-map-bridge.log 2>&1

Author: Hermes-Dallas (proj_the_map_001 E2)
Date: 2026-07-14
"""

import json
import os
import ssl
import sys
import subprocess
from pathlib import Path
from datetime import datetime
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

HERMES_HOME = Path.home() / ".hermes"
DATA_DIR = HERMES_HOME / "dashboard" / "data"
OUTPUT_FILE = DATA_DIR / "the-map.json"
LOG_FILE = HERMES_HOME / "logs" / "the-map-bridge.log"

# PMOrg controller
CONTROLLER_URL = os.environ.get(
    "PMORG_CONTROLLER_URL",
    "https://localhost:8443",
)
API_KEY = os.environ.get("PMORG_API_KEY", "")

# SSL context (self-signed cert)
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def log(msg: str):
    ts = datetime.now().isoformat()
    print(f"[{ts}] {msg}", flush=True)


def fetch_the_map_data(api_key: str = "") -> dict:
    """Fetch aggregated data from the PMOrg controller /the-map endpoint."""
    url = f"{CONTROLLER_URL}/api/v1/pmorgan/the-map"
    req = Request(url, headers={
        "X-API-Key": api_key or API_KEY,
        "X-Agent-Id": "hermes-node",
    })
    with urlopen(req, timeout=30, context=CTX) as resp:
        return json.loads(resp.read().decode())


def fetch_delegation_queue() -> list:
    """Fetch delegation queue items from the local queue file."""
    queue_file = HERMES_HOME / "devorg" / "delegation_queue.json"
    if not queue_file.exists():
        return []
    try:
        data = json.loads(queue_file.read_text())
        return data.get("epics", [])
    except (json.JSONDecodeError, KeyError):
        return []


def fetch_parking_lot_items() -> list:
    """Parse parking lot items from the parking-lot-index.md markdown file."""
    import re
    index_file = HERMES_HOME / "memory" / "meta" / "wiki" / "parking-lot-index.md"
    if not index_file.exists():
        return []

    items = []
    current_id = None
    current_title = None
    current_status = None
    current_notes = None
    current_tags = None

    for line in index_file.read_text().splitlines():
        # Match: - **PARK-YYYY-DD-MM-NNNN** — Title
        m = re.match(r'^- \*\*(PARK-[0-9-]+)\*\* — (.+)', line)
        if m:
            # Save previous item
            if current_id:
                items.append({
                    "id": current_id,
                    "title": current_title,
                    "status": current_status or "unknown",
                    "notes": current_notes or "",
                    "tags": current_tags or "",
                    "promoted_to_project_id": _extract_project_id(current_status or current_notes or ""),
                })
            current_id = m.group(1)
            current_title = m.group(2).strip()
            current_status = None
            current_notes = None
            current_tags = None
        elif current_id and line.strip().startswith("- Status:"):
            current_status = line.split("Status:", 1)[1].strip()
        elif current_id and line.strip().startswith("- Notes:"):
            current_notes = line.split("Notes:", 1)[1].strip()
        elif current_id and line.strip().startswith("- Tags:"):
            current_tags = line.split("Tags:", 1)[1].strip()

    # Don't forget the last item
    if current_id:
        items.append({
            "id": current_id,
            "title": current_title,
            "status": current_status or "unknown",
            "notes": current_notes or "",
            "tags": current_tags or "",
            "promoted_to_project_id": _extract_project_id(current_status or current_notes or ""),
        })

    return items


def _extract_project_id(status_text: str) -> str | None:
    """Extract project ID from status text. Matches both legacy proj_XXX and new PROJ-YYYY-MM-DD-XXXX formats."""
    import re
    # Try new format first: PROJ-2026-07-14-0001
    m = re.search(r'(PROJ-\d{4}-\d{2}-\d{2}-\d{4})', status_text)
    if m:
        return m.group(1)
    # Fall back to legacy format: proj_the_map_001
    m = re.search(r'(proj_[a-z0-9_]+)', status_text)
    return m.group(1) if m else None


def populate_completion_dates(data: dict) -> dict:
    """Inject completed_at timestamps into completed projects and parking lot items.

    For projects: find the latest epic completed_at timestamp when the project
    is marked completed but has no completed_at field.

    For parking lot items: with the clean status vocabulary, the status is just
    'Completed'. Dates are parsed from (a) a completed_at field if present,
    (b) the notes field if it contains a date pattern like 'Completed 2026-07-12'.
    For backward compatibility, also parses legacy 'COMPLETED (date)' from the
    status field. Items without a parseable date are left as-is (frontend hides
    them immediately).
    """
    import re

    # --- Projects: inherit latest epic completed_at ---
    for project in data.get("projects", []):
        if project.get("status") == "completed" and not project.get("completed_at"):
            epic_dates = []
            for epic in project.get("epics", []):
                ca = epic.get("completed_at")
                if ca and epic.get("status") in ("done", "completed"):
                    epic_dates.append(ca)
            if epic_dates:
                # ISO-ish dates sort lexicographically
                epic_dates.sort()
                latest = epic_dates[-1]
                # Normalize to ISO format if it's a plain date
                if re.match(r"^\d{4}-\d{2}-\d{2}$", latest):
                    latest = f"{latest}T00:00:00Z"
                elif "T" not in latest:
                    latest = latest.replace(" ", "T")
                    if not latest.endswith("Z") and not re.search(r"[+-]\d{2}:\d{2}$", latest):
                        latest += "Z"
                elif not latest.endswith("Z") and not re.search(r"[+-]\d{2}:\d{2}$", latest):
                    latest += "Z"
                project["completed_at"] = latest
                log(f"  -> Populated completed_at for project {project['project_id']}: {latest}")

    # --- Parking lot: extract dates for completed items ---
    # New vocabulary: status == "Completed" (exact match)
    # Legacy: status starts with "COMPLETED" or contains "Complete —"
    # Date sources (in priority order):
    #   1. item["completed_at"] (already set)
    #   2. Notes field: "Completed YYYY-MM-DD ..."
    #   3. Legacy status: "COMPLETED (YYYY-MM-DD) → ..."
    date_re_legacy = re.compile(r"COMPLETED\s*\((\d{4}-\d{2}-\d{2})\)", re.IGNORECASE)
    date_re_notes = re.compile(r"Completed\s+(\d{4}-\d{2}-\d{2})", re.IGNORECASE)

    for item in data.get("parking_lot", []):
        status = (item.get("status") or "").strip()
        is_completed = (
            status == "Completed"
            or status == "Discontinued"
            or status.upper().startswith("COMPLETED")
            or status.lower().startswith("complete —")
        )
        if not is_completed:
            continue
        if item.get("completed_at"):
            continue  # already has a date

        # Try notes field first (new vocabulary stores date in notes)
        notes = item.get("notes") or ""
        m = date_re_notes.search(notes)
        if m:
            item["completed_at"] = f"{m.group(1)}T00:00:00Z"
            log(f"  -> Populated completed_at for parking lot {item['id']}: {item['completed_at']}")
            continue

        # Fallback: legacy status text with embedded date
        m = date_re_legacy.search(status)
        if m:
            item["completed_at"] = f"{m.group(1)}T00:00:00Z"
            log(f"  -> Populated completed_at for parking lot {item['id']}: {item['completed_at']}")
            continue

        # No date found — leave as-is (frontend hides items without completed_at)

    return data


def merge_queue_data(map_data: dict) -> dict:
    """Merge local delegation queue and parking lot items into the-map data."""
    # Inject parking lot items parsed from the markdown index
    map_data["parking_lot"] = fetch_parking_lot_items()

    # Merge delegation queue as waiting room items
    queue_epics = fetch_delegation_queue()
    waiting_room = []
    for epic in queue_epics:
        waiting_room.append({
            "item_id": epic.get("epic_id", ""),
            "title": epic.get("epic_name", ""),
            "priority": "medium",
            "assigned_agent_id": epic.get("agent_id"),
            "queued_at": epic.get("scanned_at", ""),
        })
    map_data["queue"] = {"waiting_room": waiting_room}
    return map_data


def write_output(data: dict):
    """Write the-map.json to the local dashboard data directory."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    data["bridge_generated_at"] = datetime.utcnow().isoformat() + "Z"
    OUTPUT_FILE.write_text(json.dumps(data, indent=2))
    log(f"Written: {OUTPUT_FILE} ({len(json.dumps(data))} bytes)")


def sync_to_controller():
    """Sync the-map.json to the controller via SSH pipe."""
    try:
        cmd = [
            "ssh", "-i", str(Path.home() / ".ssh" / "controller-key"),
            "-o", "ConnectTimeout=10", "-o", "StrictHostKeyChecking=no",
            "hermes-node@localhost",
            "cat > ~/.hermes/dashboard/data/the-map.json",
        ]
        proc = subprocess.run(
            cmd, input=OUTPUT_FILE.read_bytes(),
            capture_output=True, timeout=30,
        )
        if proc.returncode == 0:
            log("Synced to controller")
        else:
            log(f"Controller sync failed: {proc.stderr.decode()[:200]}")
    except Exception as e:
        log(f"Controller sync error: {e}")


def main():
    if not API_KEY:
        # Try to load from .env
        env_file = HERMES_HOME / ".env"
        if env_file.exists():
            for line in env_file.read_text().splitlines():
                if line.startswith("PMORG_API_KEY="):
                    os.environ["PMORG_API_KEY"] = line.split("=", 1)[1].strip()
                    break

    api_key = os.environ.get("PMORG_API_KEY", "")
    if not api_key:
        log("ERROR: PMORG_API_KEY not set")
        sys.exit(1)

    try:
        data = fetch_the_map_data(api_key)
        data = merge_queue_data(data)
        data = populate_completion_dates(data)
        write_output(data)
        sync_to_controller()
    except (URLError, HTTPError) as e:
        log(f"ERROR: Failed to fetch from PMOrg API: {e}")
        sys.exit(1)
    except Exception as e:
        log(f"ERROR: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
