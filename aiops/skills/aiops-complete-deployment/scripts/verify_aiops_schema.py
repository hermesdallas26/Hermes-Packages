#!/usr/bin/env python3
"""
AIOps Schema Verification Script
Checks that all tables referenced by the production handlers exist in aiops.db.
Run after any schema change or deployment to catch drift early.
"""

import sqlite3
import sys
from pathlib import Path

DB_PATH = Path.home() / ".hermes" / "aiops" / "database" / "aiops.db"

REQUIRED_TABLES = [
    "incidents",
    "incident_interviews",
    "implementation_lessons",
    "problems",
    "problem_history",
    "incident_patterns",
    "known_errors",
    "aiops_config",
    "tracked_logs",
    "notifications",
    # Tables that test_aiops.py creates but production schema may miss
    "incident_escalation_log",
    "security_notifications",
    "problem_approval_log",
]


def verify():
    if not DB_PATH.exists():
        print(f"FAIL: Database not found at {DB_PATH}")
        sys.exit(1)

    conn = sqlite3.connect(str(DB_PATH))
    existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.close()

    missing = [t for t in REQUIRED_TABLES if t not in existing]

    print(f"Checking {len(REQUIRED_TABLES)} required tables in {DB_PATH}")
    print(f"  Present: {len(existing)}/{len(REQUIRED_TABLES)}")

    if missing:
        print(f"\nMISSING ({len(missing)}):")
        for t in missing:
            print(f"  - {t}")
        print("\nFix: See references/schema-drift-troubleshooting.md")
        sys.exit(1)
    else:
        print("All required tables present.")
        sys.exit(0)


if __name__ == "__main__":
    verify()
