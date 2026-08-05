---
type: Reference

title: Cross-Council Status Queries
---

# Cross-Council Status Queries

## Unified Status Script

**Location:** `~/.hermes/scripts/council_status.py`

Queries both `security.db` and `ops.db` in a single invocation and emits a structured summary.

### Usage

```bash
# Human-readable report (default)
python3 ~/.hermes/scripts/council_status.py --days 7

# Machine-readable JSON
python3 ~/.hermes/scripts/council_status.py --days 7 --json

# Only open findings
python3 ~/.hermes/scripts/council_status.py --days 3 --open-only
```

### What It Returns

**Security Council:**
- Status summary counts by status
- Recent findings with severity, category, title
- Recent remediation log entries

**Operations Council:**
- Latest metrics from `latest_metrics` view
- Active anomalies from `anomaly_events`
- Service health snapshot
- Pending updates from `update_queue`

## Why Use the Script Instead of Ad-Hoc Queries

In past sessions, probing both councils required 10+ tool calls:
1. `PRAGMA table_info(...)` to discover column names
2. Multiple `sqlite3` terminal calls for each table
3. Manual cross-referencing

The script collapses this to a single command and avoids common pitfalls:
- `resolved_at` vs non-existent `remediated_at`
- `auto_approvable` vs non-existent `auto_approved`
- `detected_at` (ops) vs `created_at` (security)
- `event_started_at` (anomalies) vs `timestamp` (metrics)

## Extending the Script

Add new blocks to `query_sec()` or `query_ops()` for additional tables. Keep column names aligned with the actual schemas documented in:
- `~/.hermes/security_council/SCHEMA_NOTES.md`
- `~/.hermes/ops_council/SCHEMA_NOTES.md`

## Schema Notes Companion Files

Both councils now maintain `SCHEMA_NOTES.md` in their top-level directories (also ingested to the memory wiki). Use these before writing new queries.
