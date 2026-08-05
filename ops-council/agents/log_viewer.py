#!/usr/bin/env python3
"""
Hermes Operations Council - Unified Log Viewer
===============================================

Query and view logs from all agents in one place.

Usage:
    # View recent logs from all agents
    python3 log_viewer.py --recent 50
    
    # Search for errors
    python3 log_viewer.py --level ERROR --since "1 hour ago"
    
    # Show log statistics
    python3 log_viewer.py --stats
    
    # Export to file
    python3 log_viewer.py --recent 100 --format json --output report.json
"""

import json
import sqlite3
import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Any, Optional

DB_PATH = Path.home() / ".hermes/ops_council/ops.db"
LOG_DIR = Path.home() / ".hermes/ops_council/logs"


def parse_time_ago(time_str: str) -> datetime:
    """Parse '1 hour ago', '30 minutes ago', etc."""
    parts = time_str.split()
    if len(parts) >= 3 and parts[2] == 'ago':
        num = int(parts[0])
        unit = parts[1].lower().rstrip('s')
        
        if unit == 'minute':
            return datetime.now() - timedelta(minutes=num)
        elif unit == 'hour':
            return datetime.now() - timedelta(hours=num)
        elif unit == 'day':
            return datetime.now() - timedelta(days=num)
        elif unit == 'week':
            return datetime.now() - timedelta(weeks=num)
    
    raise ValueError(f"Cannot parse time: {time_str}")


def read_jsonl_logs(agent: Optional[str] = None, 
                   level: Optional[str] = None,
                   since: Optional[datetime] = None,
                   limit: int = 100) -> List[Dict[str, Any]]:
    """Read structured JSONL logs."""
    logs = []
    
    pattern = f"{agent}.jsonl" if agent else "*.jsonl"
    for log_file in LOG_DIR.glob(pattern):
        try:
            with open(log_file, 'r') as f:
                for line in f:
                    try:
                        entry = json.loads(line.strip())
                        
                        # Filter by level
                        if level and entry.get('level') != level:
                            continue
                        
                        # Filter by time
                        if since:
                            entry_time = datetime.fromisoformat(entry['timestamp'].replace('Z', '+00:00'))
                            if entry_time < since:
                                continue
                        
                        logs.append(entry)
                    except json.JSONDecodeError:
                        continue
        except FileNotFoundError:
            pass
    
    # Sort by timestamp
    logs.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
    return logs[:limit]


def read_legacy_logs(agent: str) -> List[str]:
    """Read old-style text logs for migration purposes."""
    log_file = LOG_DIR / f"{agent}.log"
    if not log_file.exists():
        return []
    
    try:
        with open(log_file, 'r') as f:
            return f.readlines()
    except:
        return []


def get_db_activity(since: Optional[datetime] = None, limit: int = 50) -> List[Dict[str, Any]]:
    """Get recent database activity (findings, backups, anomalies)."""
    activity = []
    
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        
        # Recent findings
        since_clause = f"AND detected_at >= '{since.isoformat()}'" if since else ""
        cursor = conn.execute(f"""
            SELECT 'finding' as type, finding_id as id, severity, status, 
                   detected_at as timestamp, title
            FROM ops_findings 
            WHERE 1=1 {since_clause}
            ORDER BY detected_at DESC 
            LIMIT ?
        """, (limit,))
        activity.extend([dict(row) for row in cursor.fetchall()])
        
        # Recent backups
        since_clause = f"AND started_at >= '{since.isoformat()}'" if since else ""
        cursor = conn.execute(f"""
            SELECT 'backup' as type, id, status as severity, validation_status as status,
                   started_at as timestamp, 
                   file_count || ' files' as title
            FROM backup_history 
            WHERE 1=1 {since_clause}
            ORDER BY started_at DESC 
            LIMIT ?
        """, (limit,))
        activity.extend([dict(row) for row in cursor.fetchall()])
        
        # Recent anomalies
        since_clause = f"AND event_started_at >= '{since.isoformat()}'" if since else ""
        cursor = conn.execute(f"""
            SELECT 'anomaly' as type, id, severity, 
                   CASE is_active WHEN 1 THEN 'active' ELSE 'resolved' END as status,
                   event_started_at as timestamp,
                   metric_name || ': ' || value as title
            FROM anomaly_events 
            WHERE 1=1 {since_clause}
            ORDER BY event_started_at DESC 
            LIMIT ?
        """, (limit,))
        activity.extend([dict(row) for row in cursor.fetchall()])
    
    # Sort and limit
    activity.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
    return activity[:limit]


def print_jsonl_entry(entry: Dict[str, Any], verbose: bool = False):
    """Pretty print a JSONL log entry."""
    timestamp = entry.get('timestamp', 'N/A')
    level = entry.get('level', 'UNKNOWN')
    agent = entry.get('agent', 'unknown')
    message = entry.get('message', '')
    
    level_color = {
        'DEBUG': '\033[36m',    # Cyan
        'INFO': '\033[32m',     # Green
        'WARNING': '\033[33m',  # Yellow
        'ERROR': '\033[31m',    # Red
        'CRITICAL': '\033[35m', # Magenta
    }
    reset = '\033[0m'
    color = level_color.get(level, '')
    
    print(f"{timestamp} {color}[{level:8}]{reset} [{agent:12}] {message}")
    
    if verbose:
        # Print extra fields
        extra = {k: v for k, v in entry.items() 
                if k not in ['timestamp', 'level', 'logger', 'message', 'agent']}
        if extra:
            for key, value in extra.items():
                print(f"                    {key}={value}")


def print_stats():
    """Show log statistics."""
    print("=== Log Statistics ===\n")
    
    # File stats
    total_size = 0
    file_counts = {}
    
    for log_file in LOG_DIR.glob("*"):
        if log_file.is_file():
            size = log_file.stat().st_size
            total_size += size
            agent = log_file.stem.split('.')[0]
            file_counts[agent] = file_counts.get(agent, 0) + 1
    
    print(f"Total log size: {total_size / 1024 / 1024:.2f} MB")
    print(f"Files by agent:")
    for agent, count in sorted(file_counts.items()):
        print(f"  {agent}: {count} files")
    
    # Database stats
    print("\n=== Database Activity ===\n")
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.execute("SELECT COUNT(*) FROM ops_findings")
        print(f"Total findings: {cursor.fetchone()[0]}")
        
        cursor = conn.execute("SELECT COUNT(*) FROM backup_history")
        print(f"Total backups: {cursor.fetchone()[0]}")
        
        cursor = conn.execute("SELECT COUNT(*) FROM system_metrics")
        print(f"Total metrics: {cursor.fetchone()[0]}")
        
        cursor = conn.execute("SELECT COUNT(*) FROM anomaly_events")
        print(f"Total anomalies: {cursor.fetchone()[0]}")
        
        cursor = conn.execute("SELECT COUNT(*) FROM update_queue")
        print(f"Pending updates: {cursor.fetchone()[0]}")


def main():
    parser = argparse.ArgumentParser(description='Unified Log Viewer')
    parser.add_argument('--recent', '-n', type=int, default=50, 
                       help='Show N most recent entries')
    parser.add_argument('--agent', '-a', choices=['custodian', 'steward', 'verifier', 'archivist'],
                       help='Filter by agent')
    parser.add_argument('--level', '-l', choices=['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'],
                       help='Filter by log level')
    parser.add_argument('--since', '-s', type=str,
                       help='Show entries since time (e.g., "1 hour ago", "30 minutes ago")')
    parser.add_argument('--verbose', '-v', action='store_true',
                       help='Show extra fields')
    parser.add_argument('--stats', action='store_true',
                       help='Show statistics only')
    parser.add_argument('--output', '-o', type=str,
                       help='Export to file (JSON format)')
    parser.add_argument('--format', choices=['json', 'text'], default='text',
                       help='Output format')
    
    args = parser.parse_args()
    
    if args.stats:
        print_stats()
        return
    
    # Parse time filter
    since = None
    if args.since:
        try:
            since = parse_time_ago(args.since)
        except ValueError as e:
            print(f"Error: {e}", file=sys.stderr)
            sys.exit(1)
    
    # Read logs
    logs = read_jsonl_logs(
        agent=args.agent,
        level=args.level,
        since=since,
        limit=args.recent
    )
    
    # Also get DB activity
    db_activity = get_db_activity(since=since, limit=args.recent)
    
    # Output
    if args.output:
        with open(args.output, 'w') as f:
            json.dump({'logs': logs, 'db_activity': db_activity}, f, indent=2)
        print(f"Exported {len(logs)} log entries and {len(db_activity)} DB events to {args.output}")
    elif args.format == 'json':
        print(json.dumps({'logs': logs, 'db_activity': db_activity}, indent=2))
    else:
        print(f"=== Recent Log Entries ({len(logs)} found) ===\n")
        for entry in logs:
            print_jsonl_entry(entry, args.verbose)
        
        if db_activity:
            print(f"\n=== Database Activity ({len(db_activity)} events) ===\n")
            for event in db_activity:
                print(f"{event['timestamp']} [{event['type']:10}] {event.get('status', 'N/A'):12} {event.get('title', '')[:50]}")


if __name__ == "__main__":
    main()
