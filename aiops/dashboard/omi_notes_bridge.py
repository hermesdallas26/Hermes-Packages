#!/usr/bin/env python3
"""omi_notes_bridge.py — Query rosie.db and write JSON for dashboard."""
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

HOME = os.path.expanduser("~")
OUTPUT_DIR = os.path.join(HOME, ".hermes", "dashboard", "data")
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "omi_notes.json")
ROSIE_DB = os.path.join(HOME, ".hermes", "projects", "rosie", "implementation", "rosie.db")


def main():
    if not os.path.exists(ROSIE_DB):
        print(f"✗ rosie.db not found at {ROSIE_DB}")
        return

    conn = sqlite3.connect(ROSIE_DB)
    conn.row_factory = sqlite3.Row

    # Fetch all Omi Notes
    notes = []
    try:
        rows = conn.execute(
            "SELECT * FROM omi_notes ORDER BY created_at DESC"
        ).fetchall()
        for row in rows:
            note = dict(row)
            note["extracted_fields"] = json.loads(note.get("extracted_fields") or "{}")
            note["action_taken"] = json.loads(note.get("action_taken") or "[]")
            notes.append(note)
    except sqlite3.OperationalError:
        pass

    # Fetch processing stats
    stats = {"total": len(notes), "by_classification": {}, "by_status": {}, "by_sub_classification": {}}
    for note in notes:
        cls = note.get("classification", "unknown")
        stats["by_classification"][cls] = stats["by_classification"].get(cls, 0) + 1
        status = note.get("status", "unknown")
        stats["by_status"][status] = stats["by_status"].get(status, 0) + 1
        sub = note.get("sub_classification")
        if sub:
            stats["by_sub_classification"][sub] = stats["by_sub_classification"].get(sub, 0) + 1

    # Fetch processing log stats
    processing_stats = {"total": 0, "processed": 0, "skipped": 0, "errors": 0}
    try:
        log_rows = conn.execute(
            "SELECT pre_filter_decision, COUNT(*) as count FROM rosie_processing_log GROUP BY pre_filter_decision"
        ).fetchall()
        for row in log_rows:
            decision = row["pre_filter_decision"]
            count = row["count"]
            processing_stats["total"] += count
            if decision == "skip":
                processing_stats["skipped"] += count
            else:
                processing_stats["processed"] += count

        error_count = conn.execute(
            "SELECT COUNT(*) as count FROM rosie_processing_log WHERE error IS NOT NULL"
        ).fetchone()["count"]
        processing_stats["errors"] = error_count
    except sqlite3.OperationalError:
        pass

    # Fetch shopping list items (if table exists)
    shopping_items = []
    try:
        shop_rows = conn.execute(
            "SELECT * FROM shopping_list ORDER BY created_at DESC"
        ).fetchall()
        for row in shop_rows:
            shopping_items.append(dict(row))
    except sqlite3.OperationalError:
        pass

    # Fetch recent audit log entries (last 10)
    recent_audits = []
    try:
        audit_rows = conn.execute(
            "SELECT transcript_id, llm_model, tokens_in, tokens_out, latency_ms, timestamp, error "
            "FROM rosie_audit_log ORDER BY id DESC LIMIT 10"
        ).fetchall()
        for row in audit_rows:
            recent_audits.append(dict(row))
    except sqlite3.OperationalError:
        pass

    conn.close()

    output = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "notes": notes,
        "stats": stats,
        "processing_stats": processing_stats,
        "shopping_items": shopping_items,
        "recent_audits": recent_audits,
    }

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    with open(OUTPUT_FILE, "w") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)
    print(f"✓ omi_notes.json written to {OUTPUT_FILE} ({len(notes)} notes)")


if __name__ == "__main__":
    main()
