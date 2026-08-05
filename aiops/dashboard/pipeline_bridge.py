#!/usr/bin/env python3
"""
pipeline_bridge.py — Parse parking lot markdown files into structured JSON
for the AIOps dashboard.

Data sources:
  1. ~/.hermes/memory/meta/wiki/parking-lot-index.md       (bullet-list index)
  2. ~/.hermes/memory/meta/wiki/parking-lot-intake-log.md  (pipe table)
  3. ~/.hermes/memory/meta/wiki/parking-lot/PARK-*.md      (individual files)

Output: ~/.hermes/dashboard/data/pipeline.json

Usage:
    python3 pipeline_bridge.py

Uses only Python stdlib (no yaml module — frontmatter parsed manually).
"""

import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
HOME = os.path.expanduser("~")

WIKI_DIR = os.path.join(HOME, ".hermes", "memory", "meta", "wiki")
INDEX_FILE = os.path.join(WIKI_DIR, "parking-lot-index.md")
INTAKE_LOG_FILE = os.path.join(WIKI_DIR, "parking-lot-intake-log.md")
PARK_DIR = os.path.join(WIKI_DIR, "parking-lot")

OUTPUT_DIR = os.path.join(HOME, ".hermes", "dashboard", "data")
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "pipeline.json")

PMORG_DB = os.path.join(HOME, ".hermes", "research_council", "research.db")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def read_file(path):
    """Read a file, return text or empty string."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def clean(s):
    """Strip and collapse whitespace; return None for empty strings."""
    if s is None:
        return None
    s = s.strip()
    # Strip markdown bold markers
    s = re.sub(r'\*\*(.+?)\*\*', r'\1', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s if s else None


def strip_md_inline(s):
    """Remove bold/italic markers from inline text."""
    if not s:
        return s
    s = re.sub(r'\*\*(.+?)\*\*', r'\1', s)
    s = re.sub(r'__(.+?)__', r'\1', s)
    s = re.sub(r'\*(.+?)\*', r'\1', s)
    return s.strip()


# ---------------------------------------------------------------------------
# 1. Parse the parking lot index (bullet list)
# ---------------------------------------------------------------------------

def parse_index(text):
    """
    Parse parking-lot-index.md into active items and archive items.

    The file has ## Active Items and ## Archive sections.
    Each item starts with:  - **PARK-ID** — Title
    Sub-bullets:  - Sparked by:, - Status:, - Category:, - Notes:
    """
    items = {"active": [], "archive": []}

    # Split into sections by ## headers
    current_section = None
    lines = text.splitlines()

    # State for building the current item
    current_item = None

    item_re = re.compile(
        r'^-\s+\*\*(.+?)\*\*\s*[—–-]\s*(.+)$'
    )

    def finalize():
        nonlocal current_item
        if current_item:
            if current_section == "active":
                items["active"].append(current_item)
            elif current_section == "archive":
                items["archive"].append(current_item)
        current_item = None

    for line in lines:
        header_match = re.match(r'^##\s+(.+)$', line)
        if header_match:
            finalize()
            heading = header_match.group(1).strip().lower()
            if "archive" in heading:
                current_section = "archive"
            else:
                current_section = "active"
            continue

        # Top-level bullet: new item
        m = item_re.match(line)
        if m and not line.startswith("  "):
            finalize()
            park_id = clean(m.group(1))
            title = clean(m.group(2))
            current_item = {
                "id": park_id,
                "title": strip_md_inline(title),
                "sparked_by": None,
                "status": None,
                "category": None,
                "notes": None,
            }
            continue

        # Sub-bullet under current item
        if current_item and line.strip().startswith("-"):
            sub = line.strip()[1:].strip()
            if sub.lower().startswith("sparked by:"):
                current_item["sparked_by"] = clean(sub.split(":", 1)[1])
            elif sub.lower().startswith("status:"):
                status_val = clean(sub.split(":", 1)[1])
                current_item["status"] = status_val
                # Extract report_url if present in the status line
                report_match = re.search(r'/reports/\S+\.html', sub)
                if report_match:
                    current_item["report_url"] = report_match.group(0)
            elif sub.lower().startswith("audio:"):
                audio_val = clean(sub.split(":", 1)[1])
                # Extract all /reports/*.mp3 URLs
                audio_matches = re.findall(r'/reports/\S+\.mp3', sub)
                if audio_matches:
                    current_item["audio_urls"] = audio_matches
            elif sub.lower().startswith("category:"):
                current_item["category"] = clean(sub.split(":", 1)[1])
            elif sub.lower().startswith("notes:"):
                current_item["notes"] = clean(sub.split(":", 1)[1])

    finalize()
    return items


# ---------------------------------------------------------------------------
# 2. Parse the intake log (pipe table)
# ---------------------------------------------------------------------------

def parse_intake_log(text):
    """
    Parse the pipe table in parking-lot-intake-log.md.

    Columns: PARK ID | Intake Date | Category | Priority | Reasoning |
             Triggered System | Rev Type

    Returns: dict keyed by PARK ID -> intake dict
    """
    intake = {}
    lines = text.splitlines()

    # Find the table: lines starting with |
    table_lines = [l for l in lines if l.strip().startswith("|")]

    if len(table_lines) < 2:
        return intake

    # First row = header, second row = separator (---), rest = data
    header = table_lines[0]
    # Skip separator row
    data_rows = table_lines[2:] if len(table_lines) > 2 else []

    headers = [clean(h) for h in header.split("|")]
    # Remove empty strings from leading/trailing pipes
    headers = [h for h in headers if h]

    for row in data_rows:
        cells = [clean(c) for c in row.split("|")]
        # Remove empty from leading/trailing pipes
        cells = [c for c in cells if c is not None or True]
        # Re-split more carefully: split on | and strip
        raw_cells = [c.strip() for c in row.split("|")]
        # Remove first and last empty (from leading/trailing |)
        if raw_cells and raw_cells[0] == "":
            raw_cells = raw_cells[1:]
        if raw_cells and raw_cells[-1] == "":
            raw_cells = raw_cells[:-1]

        if not raw_cells or len(raw_cells) < 1:
            continue

        park_id = strip_md_inline(raw_cells[0])
        if not park_id or park_id.lower() == headers[0].lower():
            continue

        def cell(idx):
            if idx < len(raw_cells):
                v = strip_md_inline(raw_cells[idx])
                return v if v and v != "-" else None
            return None

        intake[park_id] = {
            "intake_date": cell(1),
            "category": cell(2),
            "priority": cell(3),
            "reasoning": cell(4),
            "triggered_system": cell(5),
            "rev_type": cell(6),
        }

    return intake


# ---------------------------------------------------------------------------
# 3. Parse individual PARK-*.md files
# ---------------------------------------------------------------------------

def parse_frontmatter(text):
    """
    Manually parse YAML frontmatter (no yaml module).

    Expects text to start with --- on the first line.
    Returns (frontmatter_dict, body_text).
    """
    fm = {}
    body = text

    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            fm_block = parts[1]
            body = parts[2].lstrip("\n")
            for line in fm_block.strip().splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if ":" in line:
                    key, _, val = line.partition(":")
                    key = key.strip()
                    val = val.strip()
                    # Strip inline YAML comments (# ...) outside of quotes
                    if val and val[0] in '"\'':
                        # Value is quoted — find closing quote, strip comment after it
                        quote_char = val[0]
                        end_q = val.find(quote_char, 1)
                        if end_q != -1:
                            val = val[1:end_q]
                        # else: unterminated quote, leave as-is
                    elif "#" in val:
                        # Unquoted value — strip everything from # onward
                        val = val.split("#", 1)[0].strip()
                    # Strip surrounding quotes (for simple cases already handled above)
                    if len(val) >= 2 and val[0] in '"\'' and val[-1] == val[0]:
                        val = val[1:-1]
                    fm[key] = val

    return fm, body


def parse_body_sections(body):
    """
    Extract ## sections from markdown body into a dict.
    Returns {section_title_lower: section_text}.
    """
    sections = {}
    current_title = None
    current_lines = []

    for line in body.splitlines():
        m = re.match(r'^##\s+(.+)$', line)
        if m:
            if current_title:
                sections[current_title] = "\n".join(current_lines).strip()
            current_title = m.group(1).strip().lower()
            current_lines = []
        else:
            if current_title:
                current_lines.append(line)

    if current_title:
        sections[current_title] = "\n".join(current_lines).strip()

    return sections


def parse_park_file(file_path):
    """
    Parse a single PARK-*.md file.

    Handles:
      - YAML frontmatter (parse manually)
      - Plain markdown (# PARK-ID: Title + **Status:** ...)

    Returns a dict with parsed fields, or None on failure.
    """
    text = read_file(file_path)
    if not text:
        return None

    fm, body = parse_frontmatter(text)
    sections = parse_body_sections(body)

    result = {
        "id": None,
        "title": None,
        "status": None,
        "category": None,
        "priority": None,
        "date_created": None,
        "submitted_by": None,
        "sparked_by": None,
        "sections": sections,
    }

    # --- From frontmatter ---
    if fm:
        result["id"] = fm.get("id")
        result["title"] = fm.get("title")
        result["status"] = fm.get("status")
        result["category"] = fm.get("category")
        result["priority"] = fm.get("priority")
        result["date_created"] = fm.get("date_created") or fm.get("date_submitted")
        result["submitted_by"] = fm.get("submitted_by")
        result["sparked_by"] = fm.get("sparked_by")

    # --- From plain markdown (fallback / supplement) ---
    # PARK IDs look like: PARK-2026-18-06-0001 or PARK-SUB-2026-24-06-0002
    park_id_pattern = r'PARK(?:-SUB)?-\d{4}-\d{2}-\d{2}-\d{4}'

    if not result["id"]:
        first_line = body.splitlines()[0] if body.splitlines() else ""
        id_match = re.search(park_id_pattern, first_line)
        if id_match:
            result["id"] = id_match.group(0)
            # Title is everything after the ID + separator (colon, em-dash, etc.)
            after = first_line[id_match.end():]
            title = re.sub(r'^[\s:—–-]+', '', after).strip()
            if title:
                result["title"] = strip_md_inline(title)

    if not result["title"] and not result["id"]:
        # Last resort: try generic header parse
        first_line = body.splitlines()[0] if body.splitlines() else ""
        title_match = re.match(r'^#\s+(.+)$', first_line)
        if title_match:
            result["title"] = clean(title_match.group(1))

    if not result["status"]:
        # Look for **Status:** in body
        m = re.search(r'\*\*Status:?\*\*\s*(.+)', body)
        if m:
            result["status"] = clean(m.group(1))

    if not result["date_created"]:
        m = re.search(r'\*\*Date\s+(?:Added|Created|Submitted):?\*\*\s*(.+)', body, re.IGNORECASE)
        if m:
            result["date_created"] = clean(m.group(1))

    if not result["submitted_by"]:
        # Look in Source section
        source = sections.get("source", "")
        m = re.search(r'(?:Origin|Originator|Submitted by|Author):?\s*\*?\*?(.+)', source)
        if m:
            result["submitted_by"] = clean(m.group(1))

    return result


# ---------------------------------------------------------------------------
# 4. Merge all sources into final item dicts
# ---------------------------------------------------------------------------

def merge_item(index_item, intake_data, file_data):
    """
    Merge data from the index, intake log, and individual PARK file
    into a single item dict.
    """
    park_id = index_item.get("id") or (file_data.get("id") if file_data else None)
    if not park_id:
        return None

    intake = intake_data.get(park_id)

    # Determine status_category
    # (assigned by caller based on which section it came from)
    status_category = index_item.get("_status_category", "active")

    item = {
        "id": park_id,
        "title": (file_data.get("title") if file_data else None)
                 or index_item.get("title"),
        "status": (file_data.get("status") if file_data else None)
                  or index_item.get("status"),
        "status_category": status_category,
        "category": (intake.get("category") if intake else None)
                    or (file_data.get("category") if file_data else None)
                    or index_item.get("category"),
        "priority": (intake.get("priority") if intake else None)
                    or (file_data.get("priority") if file_data else None),
        "date_created": (file_data.get("date_created") if file_data else None)
                        or (intake.get("intake_date") if intake else None),
        "submitted_by": (file_data.get("submitted_by") if file_data else None),
        "sparked_by": index_item.get("sparked_by")
                      or (file_data.get("sparked_by") if file_data else None),
        "notes": index_item.get("notes"),
        "intake": intake,
        "file_path": file_data.get("_file_path") if file_data else None,
    }

    # Carry over report_url from index (set by parse_index for completed research items)
    if index_item.get("report_url"):
        item["report_url"] = index_item["report_url"]

    # Carry over audio_urls from index (set by parse_index for items with audio)
    if index_item.get("audio_urls"):
        item["audio_urls"] = index_item["audio_urls"]

    # Extract body sections if available
    if file_data and file_data.get("sections"):
        sections = file_data["sections"]
        item["details"] = {
            "what_sparked": sections.get("what sparked this idea")
                            or sections.get("what sparked this")
                            or sections.get("idea summary"),
            "key_details": sections.get("key details"),
            "relevance": sections.get("relevance to active work")
                         or sections.get("relevance to soundlink")
                         or sections.get("relevance"),
            "possible_actions": sections.get("possible actions"),
            "source": sections.get("source"),
        }
    else:
        item["details"] = None

    return item


# ---------------------------------------------------------------------------
# 5. Query PMOrg projects from SQLite
# ---------------------------------------------------------------------------

def query_projects():
    """Query research.db for PMOrg projects with epics and tasks.

    Returns a dict with 'projects' list and 'summary' dict, or empty
    fallback if the database is not found.
    """
    if not os.path.exists(PMORG_DB):
        return {"projects": [], "summary": {"total_projects": 0, "by_status": {}, "total_epics": 0, "total_tasks": 0}}

    conn = sqlite3.connect(PMORG_DB)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("""
        SELECT project_id, project_name, pattern_type, status,
               description, created_by, epic_count, start_date,
               target_date, actual_end_date
        FROM pm_projects
        ORDER BY created_at DESC
    """)
    project_rows = cur.fetchall()

    projects = []
    status_counts = {}
    total_epics = 0
    total_tasks = 0

    for prow in project_rows:
        project = dict(prow)
        raw_status = project.get("status", "proposed")

        cur.execute("""
            SELECT epic_id, epic_name, pattern_stage, status,
                   assigned_council, estimated_hours, actual_hours,
                   start_date, completed_date, notes
            FROM pm_epics
            WHERE project_id = ?
            ORDER BY created_at ASC
        """, (project["project_id"],))
        epic_rows = cur.fetchall()

        epics = []
        epic_status_counts = {"completed": 0, "in_progress": 0, "pending": 0}

        for erow in epic_rows:
            epic = dict(erow)
            raw_epic_status = epic.get("status", "backlog")
            if raw_epic_status in ("done",):
                epic["status_normalized"] = "completed"
            elif raw_epic_status in ("started",):
                epic["status_normalized"] = "in_progress"
            else:
                epic["status_normalized"] = raw_epic_status

            cur.execute("""
                SELECT task_id, task_name, status, agent_tag, notes
                FROM pm_tasks
                WHERE epic_id = ?
                ORDER BY created_at ASC
            """, (epic["epic_id"],))
            task_rows = cur.fetchall()
            epic["tasks"] = [dict(t) for t in task_rows]

            if epic["status_normalized"] == "completed":
                epic_status_counts["completed"] += 1
            elif epic["status_normalized"] == "in_progress":
                epic_status_counts["in_progress"] += 1
            else:
                epic_status_counts["pending"] += 1

            total_tasks += len(epic["tasks"])
            epics.append(epic)

        total_epics += len(epics)

        project["epics"] = epics
        project["progress"] = {
            "epics_total": len(epics),
            "epics_completed": epic_status_counts["completed"],
            "epics_in_progress": epic_status_counts["in_progress"],
            "epics_pending": epic_status_counts["pending"],
            "tasks_total": sum(len(e["tasks"]) for e in epics),
            "tasks_completed": sum(1 for e in epics for t in e["tasks"] if t.get("status") == "completed"),
        }

        status_counts[raw_status] = status_counts.get(raw_status, 0) + 1
        projects.append(project)

    conn.close()

    return {
        "projects": projects,
        "summary": {
            "total_projects": len(projects),
            "by_status": status_counts,
            "total_epics": total_epics,
            "total_tasks": total_tasks,
        },
    }


# ---------------------------------------------------------------------------
# 6. Main pipeline
# ---------------------------------------------------------------------------

def main():
    # Read source files
    index_text = read_file(INDEX_FILE)
    intake_text = read_file(INTAKE_LOG_FILE)

    if not index_text:
        print(f"ERROR: Index file not found: {INDEX_FILE}", file=sys.stderr)
        sys.exit(1)

    # Parse sources
    index_data = parse_index(index_text)
    intake_data = parse_intake_log(intake_text)

    # Parse all individual PARK files
    park_files = {}
    if os.path.isdir(PARK_DIR):
        for fname in sorted(os.listdir(PARK_DIR)):
            if fname.startswith("PARK-") and fname.endswith(".md"):
                fpath = os.path.join(PARK_DIR, fname)
                parsed = parse_park_file(fpath)
                if parsed:
                    parsed["_file_path"] = fpath
                    park_id = parsed.get("id") or fname[:-3]
                    park_files[park_id] = parsed

    # Merge active items
    active_items = []
    for idx_item in index_data["active"]:
        idx_item["_status_category"] = "active"
        file_data = park_files.get(idx_item["id"])
        merged = merge_item(idx_item, intake_data, file_data)
        if merged:
            active_items.append(merged)

    # Merge archive items
    archive_items = []
    for idx_item in index_data["archive"]:
        idx_item["_status_category"] = "archive"
        file_data = park_files.get(idx_item["id"])
        merged = merge_item(idx_item, intake_data, file_data)
        if merged:
            archive_items.append(merged)

    # Build summary
    by_status = {}
    for item in active_items + archive_items:
        status = item.get("status") or "Unknown"
        # Normalize: strip markdown bold that might have survived
        status = strip_md_inline(status)
        by_status[status] = by_status.get(status, 0) + 1

    summary = {
        "total_active": len(active_items),
        "total_archived": len(archive_items),
        "by_status": by_status,
    }

    # Build final output
    projects_data = query_projects()

    output = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "parking_lot": {
            "items": active_items,
            "archive": archive_items,
            "summary": summary,
        },
        "projects": projects_data,
    }

    # Ensure output directory exists
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # Write JSON
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    # Print summary
    print(f"✓ pipeline.json written to {OUTPUT_FILE}")
    print(f"  Active items:  {summary['total_active']}")
    print(f"  Archived items: {summary['total_archived']}")
    print(f"  Intake records: {len(intake_data)}")
    print(f"  PARK files parsed: {len(park_files)}")
    print(f"  Projects: {projects_data['summary']['total_projects']}")
    print(f"  Epics: {projects_data['summary']['total_epics']}")
    print(f"  Tasks: {projects_data['summary']['total_tasks']}")
    print(f"  By status:")
    for status, count in sorted(by_status.items(), key=lambda x: -x[1]):
        print(f"    {status}: {count}")


if __name__ == "__main__":
    main()
