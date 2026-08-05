#!/usr/bin/env python3
"""DevOrg Delegation Queue Scanner

Scans local PMOrg database for epics that are ready for delegation:
- Status is 'backlog' or 'pending' (not 'planned' — that status doesn't exist)
- Project status is 'active', 'planning', or 'in_progress' (not 'proposed' or 'completed')
- Previous-stage epics in the same project are 'done' or 'in_progress'

Writes results to ~/.hermes/devorg/delegation_queue.json
This file is consumed by the agent at session start (via handoff protocol).

Cron: */5 * * * * python3 ~/.hermes/devorg/delegation_scanner.py >> ~/.hermes/logs/delegation_scanner.log 2>&1

IMPORTANT: Change NODE_ID below to match this node's identifier (e.g., "hermes-node1").
"""

import json
import sqlite3
import sys
import logging
from pathlib import Path
from datetime import datetime

HERMES_HOME = Path.home() / ".hermes"
RESEARCH_DB = HERMES_HOME / "research_council" / "research.db"
QUEUE_FILE = HERMES_HOME / "devorg" / "delegation_queue.json"
LOG_FILE = HERMES_HOME / "logs" / "delegation_scanner.log"

# Setup logging
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(str(LOG_FILE)),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger('delegation_scanner')

# Epics with these statuses are candidates for delegation
READY_STATUSES = {"backlog", "pending"}

# Projects must be in one of these statuses for their epics to be considered
ACTIVE_PROJECT_STATUSES = {"active", "planning", "in_progress"}

# Previous-stage epics must be in one of these statuses
DEPENDENCY_OK_STATUSES = {"done", "completed", "in_progress"}

# ── CONFIGURE THIS ─────────────────────────────────────────────────────
# Set this to this node's identifier (e.g., "hermes-node1", "hermes-node2").
# The route_to_node() function uses this to decide which epics belong here.
NODE_ID = "hermes-node1"
# ────────────────────────────────────────────────────────────────────────


def route_to_node(epic: dict, node_id: str) -> bool:
    """
    Determine if an epic should be routed to the given node.

    Phase 1: Simple agent_id match.
    Phase 2 (future): Check node_capabilities table for council-type routing.
    Phase 3 (future): Also check queue depth for load balancing.

    Args:
        epic: Epic dict (may have 'agent_id' field from PMOrg assignment)
        node_id: The node identifier (e.g., 'hermes-node1', 'hermes-node2')

    Returns:
        True if the epic should be routed to this node.
    """
    # Phase 1: Direct assignment match
    assigned_agent = epic.get("agent_id", "")
    if assigned_agent == node_id:
        return True
    return False


def get_autonomous_parking_lot_items() -> list[dict]:
    """Parse parking-lot-index.md for items tagged 'autonomous' with Status: Idea or Backlog.

    Returns candidates that are eligible for autonomous promotion via promote_parking_lot.py.
    The scanner itself does NOT promote — that is the agent's job in-session.

    Returns:
        list[dict]: Each item has {id, title, status, tags, notes}
    """
    PARKING_LOT_INDEX = HERMES_HOME / "memory" / "meta" / "wiki" / "parking-lot-index.md"
    if not PARKING_LOT_INDEX.exists():
        logger.warning("Parking lot index not found: %s", PARKING_LOT_INDEX)
        return []

    lines = PARKING_LOT_INDEX.read_text().splitlines()
    items = []
    current = None

    for line in lines:
        # Detect a new parking lot item: starts with "- **PARK-" or "- **PARK-SUB-"
        stripped = line.strip()
        if stripped.startswith("- **PARK-"):
            # Save previous item if it was autonomous
            if current:
                items.append(current)
            # Extract item ID and title
            # Format: "- **PARK-2026-19-07-0002** — Title"
            end_bold = stripped.find("** — ")
            if end_bold > 3:
                item_id = stripped[4:end_bold].strip()
                title = stripped[end_bold + 5:].strip()
            else:
                # Fallback: just get the ID
                end_bold = stripped.find("**", 4)
                item_id = stripped[4:end_bold].strip() if end_bold > 3 else stripped
                title = stripped[end_bold + 2:].strip() if end_bold > 3 else stripped
            current = {"id": item_id, "title": title, "status": "", "tags": [], "notes": ""}
        elif current is not None:
            # Parse metadata lines
            if stripped.startswith("- Status:"):
                current["status"] = stripped[len("- Status:"):].strip()
            elif stripped.startswith("- Tags:"):
                tags_raw = stripped[len("- Tags:"):].strip()
                current["tags"] = [t.strip().lower() for t in tags_raw.split(",") if t.strip()]
            elif stripped.startswith("- Notes:"):
                current["notes"] = stripped[len("- Notes:"):].strip()

    # Don't forget the last item
    if current:
        items.append(current)

    # Filter for autonomous-tagged items with eligible status
    ELIGIBLE_STATUSES = {"idea", "backlog"}
    autonomous = [
        item for item in items
        if "autonomous" in item["tags"]
        and item["status"].strip().lower() in ELIGIBLE_STATUSES
    ]

    logger.info("Parking lot scan: %d total items, %d autonomous candidates waiting",
                len(items), len(autonomous))
    return autonomous


def scan_ready_epics() -> list[dict]:
    """Scan PMOrg DB for epics ready for delegation."""
    conn = sqlite3.connect(str(RESEARCH_DB))
    conn.row_factory = sqlite3.Row

    # Get all candidate epics with their project info
    cursor = conn.execute("""
        SELECT 
            e.epic_id, e.project_id, e.epic_name, e.status,
            e.pattern_stage, e.assigned_council, e.estimated_hours,
            e.dependencies, p.project_name, p.status as project_status,
            p.pattern_type, p.description as project_desc
        FROM pm_epics e
        JOIN pm_projects p ON e.project_id = p.project_id
        WHERE e.status IN ({})
          AND p.status IN ({})
        ORDER BY e.project_id, e.pattern_stage
    """.format(
        ",".join(f"'{s}'" for s in READY_STATUSES),
        ",".join(f"'{s}'" for s in ACTIVE_PROJECT_STATUSES)
    ))

    candidates = [dict(row) for row in cursor.fetchall()]
    conn.close()

    ready = []
    for epic in candidates:
        epic_id = epic["epic_id"]
        project_id = epic["project_id"]
        stage = epic["pattern_stage"]

        # Check stage-based dependencies
        if not _check_stage_dependencies(project_id, stage, conn):
            continue

        # Parse dependencies field if present
        deps = epic.get("dependencies")
        if deps:
            try:
                dep_list = json.loads(deps) if isinstance(deps, str) else deps
            except (json.JSONDecodeError, TypeError):
                dep_list = [d.strip() for d in deps.split(",") if d.strip()]

            if dep_list and not _check_explicit_dependencies(dep_list):
                continue

        # Determine agent tag from stage
        agent_tag = _map_stage_to_agent(epic.get("pattern_stage", ""), epic.get("epic_name", ""))

        # Apply routing predicate — Phase 1: agent_id match
        # Dallas scanner reads local DB which has no agent_id column;
        # default to this node so all local epics are candidates
        epic["agent_id"] = epic.get("agent_id", NODE_ID)
        if not route_to_node(epic, NODE_ID):
            continue

        ready.append({
            "epic_id": epic_id,
            "project_id": project_id,
            "project_name": epic.get("project_name", ""),
            "epic_name": epic.get("epic_name", ""),
            "status": epic["status"],
            "pattern_stage": stage,
            "assigned_council": epic.get("assigned_council", "dev"),
            "estimated_hours": epic.get("estimated_hours", 8),
            "agent_tag": agent_tag,
            "project_status": epic.get("project_status", ""),
            "project_type": epic.get("pattern_type", "technical"),
            "scanned_at": datetime.now().isoformat()
        })

    return ready


def _check_stage_dependencies(project_id: str, stage, conn) -> bool:
    """Check if all previous-stage epics in the project are done/in_progress."""
    conn = sqlite3.connect(str(RESEARCH_DB))
    
    # Try numeric stage comparison first
    try:
        stage_val = int(stage)
        if stage_val <= 1:
            conn.close()
            return True  # First stage, no deps
    except (ValueError, TypeError):
        conn.close()
        return True  # Non-numeric stage (e.g., 'implementation'), assume no deps

    cursor = conn.execute("""
        SELECT status, pattern_stage FROM pm_epics
        WHERE project_id = ? AND pattern_stage IS NOT NULL
    """, (project_id,))

    for row in cursor.fetchall():
        other_status = row[0]
        other_stage = row[1]
        try:
            other_val = int(other_stage)
        except (ValueError, TypeError):
            continue

        if other_val < stage_val:
            if other_status not in DEPENDENCY_OK_STATUSES:
                conn.close()
                return False

    conn.close()
    return True


def _check_explicit_dependencies(dep_ids: list) -> bool:
    """Check if explicit dependency epic IDs are all done."""
    conn = sqlite3.connect(str(RESEARCH_DB))
    placeholders = ",".join("?" * len(dep_ids))
    cursor = conn.execute(
        f"SELECT status FROM pm_epics WHERE epic_id IN ({placeholders})",
        dep_ids
    )
    for row in cursor.fetchall():
        if row[0] not in DEPENDENCY_OK_STATUSES:
            conn.close()
            return False
    conn.close()
    return True


def _map_stage_to_agent(stage: str, epic_name: str = "") -> str:
    """Map PMOrg stage to DevOrg agent tag."""
    stage_map = {
        "requirements": "DEV-REQ",
        "architecture": "DEV-ARC-LEAD",
        "implementation": "DEV-IMP",
        "implement": "DEV-IMP",
        "review": "DEV-REV",
        "testing": "DEV-QA",
        "documentation": "DEV-DOC",
        "deployment": "DEV-IMP-OPS",
        "operational_monitoring": "DEV-IMP-OPS",
        "retro": "DEV-DOC",
        "cleanup": "DEV-IMP-OPS",
    }

    base = stage_map.get(str(stage).lower(), "DEV-IMP")

    # Detect specializations from epic name
    name_lower = epic_name.lower()
    for keyword, spec in [
        ("backend", "BE"), ("frontend", "FE"), ("database", "DB"),
        ("api", "API"), ("ui", "UI"), ("mobile", "MOBILE"),
        ("devops", "OPS"), ("security", "SEC"), ("test", "TEST"),
    ]:
        if keyword in name_lower:
            return f"{base}-{spec}"

    return base


def write_queue(ready_epics: list[dict]):
    """Write delegation queue file."""
    QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)

    queue_data = {
        "last_scan": datetime.now().isoformat(),
        "total_ready": len(ready_epics),
        "epics": ready_epics
    }

    QUEUE_FILE.write_text(json.dumps(queue_data, indent=2))
    logger.info("Queue written: %d ready epics → %s", len(ready_epics), QUEUE_FILE)


def main():
    import argparse

    parser = argparse.ArgumentParser(description="DevOrg Delegation Queue Scanner")
    parser.add_argument(
        "--list-autonomous",
        action="store_true",
        help="List autonomous parking lot items eligible for promotion and exit"
    )
    args = parser.parse_args()

    if args.list_autonomous:
        items = get_autonomous_parking_lot_items()
        if items:
            print(f"Autonomous parking lot candidates ({len(items)} found):")
            print("=" * 60)
            for item in items:
                tags_str = ", ".join(item["tags"])
                print(f"  ID:     {item['id']}")
                print(f"  Title:  {item['title']}")
                print(f"  Status: {item['status']}")
                print(f"  Tags:   {tags_str}")
                if item["notes"]:
                    print(f"  Notes:  {item['notes']}")
                print("-" * 40)
        else:
            print("No autonomous parking lot candidates found (check tags/status)")
        return

    logger.info("Scanning for ready epics...")
    ready = scan_ready_epics()

    if ready:
        logger.info("Found %d ready epics:", len(ready))
        for e in ready:
            logger.info("  - %s [%s] (%s)", e["epic_name"], e["epic_id"], e["project_name"])
    else:
        logger.info("No epics ready for delegation")

    write_queue(ready)


if __name__ == "__main__":
    main()