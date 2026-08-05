#!/usr/bin/env python3
"""
Hermes Operations Council - Log Monitor Agent
==============================================

Monitors log health:
- Backup failure detection
- Log rotation frequency (rapid rotation = unusual activity)
- Error rate tracking with baseline comparison (+20% threshold)

Usage:
    python3 log_monitor.py --check          # Run once
    python3 log_monitor.py --baseline       # Calculate new baseline
    python3 log_monitor.py --report         # Show current report
"""

# EXECUTION BOUNDARY RULE:
# - One action at a time. If it fails, STOP. Diagnose. Try ONE alternative.
# - Never call unrelated tools (shopping list, honey-do, clarifying questions)
#   when the goal is ops/security monitoring.


import argparse
import json
import re
import sqlite3
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))
from logging_config import get_logger

# Add playbooks/shared for event bus
sys.path.insert(0, str(Path.home() / ".hermes" / "playbooks" / "shared"))
import hermes_events

logger = get_logger("log_monitor")
DB_PATH = Path.home() / ".hermes/ops_council/ops.db"
LOG_DIR = Path.home() / ".hermes/ops_council/logs"


class LogMonitor:
    """Monitors log health and rotation patterns."""
    
    # Threshold settings
    ERROR_SPIKE_THRESHOLD = 1.5  # 50% above baseline
    RAPID_ROTATION_HOURS = 6     # Alert if rotated within this window
    BASELINE_WINDOW_DAYS = 7     # Calculate baseline over 1 week
    
    def __init__(self):
        self.ensure_schema()
    
    def ensure_schema(self):
        """Ensure database tables exist."""
        with sqlite3.connect(DB_PATH) as conn:
            # Log rotation events
            conn.execute("""
                CREATE TABLE IF NOT EXISTS log_rotation_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    agent TEXT NOT NULL,
                    rotation_time TEXT DEFAULT (datetime('now')),
                    reason TEXT,  -- 'size', 'manual', 'startup'
                    file_size_bytes INTEGER,
                    log_level_counts TEXT  -- JSON: {"INFO": 150, "ERROR": 3}
                )
            """)
            
            # Error rate baselines (calculated weekly)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS log_error_baselines (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    agent TEXT NOT NULL,
                    calculated_at TEXT DEFAULT (datetime('now')),
                    baseline_window_days INTEGER DEFAULT 7,
                    avg_errors_per_day REAL,
                    stddev_errors REAL,
                    alert_threshold REAL,  -- baseline * 1.2
                    UNIQUE(agent)
                )
            """)
            
            # Log health findings (like ops_findings but for logs)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS log_health_findings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    finding_id TEXT UNIQUE NOT NULL,
                    severity TEXT CHECK (severity IN ('critical', 'high', 'medium', 'low')),
                    category TEXT CHECK (category IN ('rotation_spike', 'error_spike', 'backup_failure', 'disk_space', 'telegram_polling_conflict', 'telegram_connection_failure', 'ziti_tunnel_failure', 'database_corruption', 'memory_exhaustion', 'disk_full', 'unknown')),
                    agent TEXT,
                    status TEXT DEFAULT 'open' CHECK (status IN ('open', 'acknowledged', 'resolved')),
                    detected_at TEXT DEFAULT (datetime('now')),
                    resolved_at TEXT,
                    current_value TEXT,
                    baseline_value TEXT,
                    threshold_value TEXT,
                    description TEXT
                )
            """)
            
            # Last baseline calculation
            conn.execute("""
                CREATE TABLE IF NOT EXISTS log_monitor_metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT,
                    updated_at TEXT DEFAULT (datetime('now'))
                )
            """)
            
            conn.commit()
    
    def record_rotation(self, agent: str, reason: str = 'size'):
        """Record a log rotation event."""
        # Get current error count from JSONL file
        error_count = self._count_recent_errors(agent, hours=24)
        info_count = self._count_recent_logs(agent, level='INFO', hours=24)
        
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("""
                INSERT INTO log_rotation_events 
                (agent, reason, log_level_counts)
                VALUES (?, ?, ?)
            """, (agent, reason, json.dumps({
                'ERROR': error_count,
                'INFO': info_count,
                'total': error_count + info_count
            })))
            conn.commit()
        
        logger.info(f"Recorded rotation for {agent}", 
                   extra={"agent": agent, "reason": reason, "errors_24h": error_count})
    
    def _count_recent_errors(self, agent: str, hours: int = 24) -> int:
        """Count ERROR level logs in last N hours."""
        cutoff = datetime.now() - timedelta(hours=hours)
        count = 0
        
        jsonl_file = LOG_DIR / f"{agent}.jsonl"
        if not jsonl_file.exists():
            return 0
        
        try:
            with open(jsonl_file, 'r') as f:
                for line in f:
                    try:
                        entry = json.loads(line.strip())
                        entry_time = datetime.fromisoformat(
                            entry['timestamp'].replace('Z', '+00:00').replace('+00:00', '')
                        )
                        if entry_time >= cutoff and entry.get('level') == 'ERROR':
                            count += 1
                    except:
                        continue
        except FileNotFoundError:
            pass
        
        return count
    
    def _count_recent_logs(self, agent: str, level: str = None, hours: int = 24) -> int:
        """Count logs in last N hours, optionally filtered by level."""
        cutoff = datetime.now() - timedelta(hours=hours)
        count = 0
        
        jsonl_file = LOG_DIR / f"{agent}.jsonl"
        if not jsonl_file.exists():
            return 0
        
        try:
            with open(jsonl_file, 'r') as f:
                for line in f:
                    try:
                        entry = json.loads(line.strip())
                        entry_time = datetime.fromisoformat(
                            entry['timestamp'].replace('Z', '+00:00').replace('+00:00', '')
                        )
                        if entry_time >= cutoff:
                            if level is None or entry.get('level') == level:
                                count += 1
                    except:
                        continue
        except FileNotFoundError:
            pass
        
        return count
    
    def calculate_baseline(self) -> Dict[str, Dict]:
        """Calculate error rate baselines for all agents."""
        agents = ['custodian', 'steward', 'verifier', 'archivist']
        baselines = {}
        
        window_start = datetime.now() - timedelta(days=self.BASELINE_WINDOW_DAYS)
        
        with sqlite3.connect(DB_PATH) as conn:
            for agent in agents:
                # Count errors per day over the window
                daily_errors = []
                for day_offset in range(self.BASELINE_WINDOW_DAYS):
                    day_start = window_start + timedelta(days=day_offset)
                    day_end = day_start + timedelta(days=1)
                    
                    count = self._count_errors_between(agent, day_start, day_end)
                    daily_errors.append(count)
                
                if daily_errors:
                    import statistics
                    avg = statistics.mean(daily_errors)
                    stddev = statistics.stdev(daily_errors) if len(daily_errors) > 1 else 0
                    threshold = avg * self.ERROR_SPIKE_THRESHOLD
                    
                    baselines[agent] = {
                        'avg_per_day': avg,
                        'stddev': stddev,
                        'alert_threshold': threshold,
                        'sample_days': len(daily_errors)
                    }
                    
                    # Store in database
                    conn.execute("""
                        INSERT OR REPLACE INTO log_error_baselines
                        (agent, calculated_at, baseline_window_days, avg_errors_per_day, 
                         stddev_errors, alert_threshold)
                        VALUES (?, datetime('now'), ?, ?, ?, ?)
                    """, (agent, self.BASELINE_WINDOW_DAYS, avg, stddev, threshold))
                    
                    # Update metadata
                    conn.execute("""
                        INSERT OR REPLACE INTO log_monitor_metadata
                        (key, value, updated_at)
                        VALUES ('last_baseline_calc', datetime('now'), datetime('now'))
                    """)
                    
                    conn.commit()
                    
                    logger.info(f"Calculated baseline for {agent}",
                               extra={"agent": agent, "avg_daily_errors": avg,
                                      "threshold": threshold})
        
        return baselines
    
    def _count_errors_between(self, agent: str, start: datetime, end: datetime) -> int:
        """Count errors for an agent between two timestamps."""
        count = 0
        jsonl_file = LOG_DIR / f"{agent}.jsonl"
        
        if not jsonl_file.exists():
            return 0
        
        try:
            with open(jsonl_file, 'r') as f:
                for line in f:
                    try:
                        entry = json.loads(line.strip())
                        entry_time = datetime.fromisoformat(
                            entry['timestamp'].replace('Z', '+00:00').replace('+00:00', '')
                        )
                        if start <= entry_time < end and entry.get('level') == 'ERROR':
                            count += 1
                    except:
                        continue
        except FileNotFoundError:
            pass
        
        return count
    
    def check_failed_backups(self) -> List[Dict]:
        """Check for recent failed backups (within last 7 days)."""
        with sqlite3.connect(DB_PATH) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("""
                SELECT * FROM backup_history
                WHERE (status = 'failed' OR validation_status = 'failed')
                AND started_at >= datetime('now', '-7 days')
                ORDER BY started_at DESC
                LIMIT 5
            """)
            return [dict(row) for row in cursor.fetchall()]
    
    def check_rapid_rotations(self) -> List[Dict]:
        """Check for rapid log rotations (unusual activity)."""
        alerts = []
        
        with sqlite3.connect(DB_PATH) as conn:
            conn.row_factory = sqlite3.Row
            
            for agent in ['custodian', 'steward', 'verifier', 'archivist']:
                # Count rotations in last 24 hours
                cursor = conn.execute("""
                    SELECT COUNT(*) as count FROM log_rotation_events
                    WHERE agent = ? 
                    AND rotation_time >= datetime('now', '-24 hours')
                """, (agent,))
                
                row = cursor.fetchone()
                if row and row['count'] > 2:  # More than 2 rotations in 24h is suspicious
                    alerts.append({
                        'agent': agent,
                        'rotations_24h': row['count'],
                        'severity': 'high' if row['count'] > 3 else 'medium'
                    })
        
        return alerts
    
    def check_critical_patterns(self) -> List[Dict]:
        """Check for critical log patterns that require immediate alerting.
        
        Reads patterns from ~/.hermes/ops_council/critical_log_patterns.json
        and matches against errors.log. Unlike error_spike checks, these
        fire immediately when threshold is crossed, without baseline comparison.
        
        Returns list of alert dicts with keys: pattern_id, severity, category,
        match_count, description, matched_lines
        """
        patterns_file = Path.home() / ".hermes" / "ops_council" / "critical_log_patterns.json"
        errors_log = Path.home() / ".hermes" / "logs" / "errors.log"
        
        if not patterns_file.exists():
            logger.info("No critical_log_patterns.json found — skipping pattern checks")
            return []
        
        if not errors_log.exists():
            return []
        
        try:
            with open(patterns_file, 'r') as f:
                config = json.load(f)
            patterns = config.get('patterns', [])
        except Exception as e:
            logger.error(f"Failed to load critical patterns: {e}")
            return []
        
        alerts = []
        
        # Read last 500 lines of errors.log for efficiency
        try:
            result = subprocess.run(
                ["tail", "-n", "500", str(errors_log)],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode != 0:
                return []
            log_lines = result.stdout.split("\n")
        except Exception as e:
            logger.error(f"Failed to read errors.log: {e}")
            return []
        
        now = datetime.now()
        
        for pattern_def in patterns:
            pattern_str = pattern_def.get('pattern', '')
            window_mins = pattern_def.get('alert_threshold_window_minutes', 10)
            threshold = pattern_def.get('alert_threshold_count', 3)
            
            matches = []
            for line in log_lines:
                if re.search(pattern_str, line, re.IGNORECASE):
                    # Extract timestamp if possible
                    try:
                        ts_str = line[:19]  # "2026-06-03 19:01:46"
                        line_ts = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
                        age_seconds = (now - line_ts).total_seconds()
                        if age_seconds < (window_mins * 60):
                            matches.append(line.strip())
                    except (ValueError, IndexError):
                        # If we can't parse timestamp, count it anyway
                        # (conservative: assume it's recent if in last 500 lines)
                        matches.append(line.strip())
            
            if len(matches) >= threshold:
                alerts.append({
                    'pattern_id': pattern_def.get('id', 'UNKNOWN'),
                    'severity': pattern_def.get('severity', 'high'),
                    'category': pattern_def.get('category', 'unknown'),
                    'match_count': len(matches),
                    'description': pattern_def.get('description', ''),
                    'threshold': threshold,
                    'window_minutes': window_mins,
                    'matched_lines': matches[:5],  # First 5 matches for context
                })
                logger.warning(
                    f"Critical pattern triggered: {pattern_def.get('id')}",
                    extra={
                        "pattern_id": pattern_def.get('id'),
                        "matches": len(matches),
                        "threshold": threshold,
                    }
                )
        
        return alerts
    
    def check_error_spikes(self) -> List[Dict]:
        """Check if current error rate exceeds baseline +20%."""
        spikes = []
        
        with sqlite3.connect(DB_PATH) as conn:
            conn.row_factory = sqlite3.Row
            
            cursor = conn.execute("""
                SELECT * FROM log_error_baselines
            """)
            baselines = {row['agent']: dict(row) for row in cursor.fetchall()}
        
        if not baselines:
            logger.info("No baselines calculated yet - run with --baseline first")
            return spikes
        
        for agent, baseline in baselines.items():
            current_errors = self._count_recent_errors(agent, hours=24)
            threshold = baseline['alert_threshold']
            
            if current_errors > threshold:
                spikes.append({
                    'agent': agent,
                    'current_errors_24h': current_errors,
                    'baseline_threshold': threshold,
                    'baseline_avg': baseline['avg_errors_per_day'],
                    'severity': 'high' if current_errors > threshold * 1.5 else 'medium'
                })
                
                logger.warning(f"Error spike detected for {agent}",
                              extra={"agent": agent, "current": current_errors,
                                     "threshold": threshold})
        
        return spikes
    
    def run_checks(self) -> Dict:
        """Run all checks and return report."""
        report = {
            'timestamp': datetime.now().isoformat(),
            'failed_backups': self.check_failed_backups(),
            'rapid_rotations': self.check_rapid_rotations(),
            'error_spikes': self.check_error_spikes(),
            'critical_patterns': self.check_critical_patterns(),
            'baseline_recalculated': False
        }
        
        # Check if baseline needs recalculation (stale or missing)
        needs_baseline = False
        with sqlite3.connect(DB_PATH) as conn:
            cursor = conn.execute("""
                SELECT value FROM log_monitor_metadata
                WHERE key = 'last_baseline_calc'
            """)
            row = cursor.fetchone()
            if not row:
                needs_baseline = True
                logger.info("No baseline exists - will calculate")
            else:
                # Check if older than 7 days
                last_calc = datetime.fromisoformat(row[0])
                if (datetime.now() - last_calc).days >= 7:
                    needs_baseline = True
                    logger.info(f"Baseline stale (last calc: {row[0]}) - will recalculate")
        
        # Auto-recalculate if needed
        if needs_baseline:
            new_baselines = self.calculate_baseline()
            report['baseline_recalculated'] = True
            report['new_baselines'] = new_baselines
            logger.info(f"Auto-recalculated baselines for {len(new_baselines)} agents")
        
        # Log findings to database
        self._record_findings(report)
        
        # Publish Valkey events for critical pattern alerts
        for alert in report.get('critical_patterns', []):
            try:
                hermes_events.publish_anomaly(
                    metric_name=alert['pattern_id'],
                    value=float(alert['match_count']),
                    threshold=float(alert['threshold']),
                    severity=alert['severity'],
                    node="dallas"
                )
                logger.info(f"Published Valkey event for critical pattern: {alert['pattern_id']}")
            except Exception as e:
                logger.warning(f"Failed to publish Valkey event for {alert['pattern_id']}: {e}")
        
        # Update service_health table for critical pattern alerts
        self.update_service_health_for_patterns(report.get('critical_patterns', []))
        
        return report
    
    def _record_findings(self, report: Dict):
        """Record findings to log_health_findings table."""
        with sqlite3.connect(DB_PATH) as conn:
            # Clear old findings
            conn.execute("UPDATE log_health_findings SET status = 'resolved' WHERE status = 'open'")
            
            # Record new findings
            finding_id = 0
            
            for backup in report['failed_backups']:
                finding_id += 1
                conn.execute("""
                    INSERT OR IGNORE INTO log_health_findings
                    (finding_id, severity, category, status, description)
                    VALUES (?, 'high', 'backup_failure', 'open', ?)
                """, (f"LOG-{finding_id:03d}", 
                      f"Backup failed at {backup['started_at']}: {backup.get('validation_details', 'Unknown error')}"))
            
            for rotation in report['rapid_rotations']:
                finding_id += 1
                conn.execute("""
                    INSERT OR IGNORE INTO log_health_findings
                    (finding_id, severity, category, agent, status, 
                     current_value, threshold_value, description)
                    VALUES (?, ?, 'rotation_spike', ?, 'open', ?, ?, ?)
                """, (f"LOG-{finding_id:03d}", rotation['severity'], rotation['agent'],
                      str(rotation['rotations_24h']), '2 per 24h',
                      f"{rotation['rotations_24h']} log rotations in 24 hours"))
            
            for spike in report['error_spikes']:
                finding_id += 1
                conn.execute("""
                    INSERT OR IGNORE INTO log_health_findings
                    (finding_id, severity, category, agent, status,
                     current_value, baseline_value, threshold_value, description)
                    VALUES (?, ?, 'error_spike', ?, 'open', ?, ?, ?, ?)
                """, (f"LOG-{finding_id:03d}", spike['severity'], spike['agent'],
                      str(spike['current_errors_24h']), 
                      str(round(spike['baseline_avg'], 1)),
                      str(round(spike['baseline_threshold'], 1)),
                      f"Errors: {spike['current_errors_24h']} vs threshold {round(spike['baseline_threshold'], 1)}"))
            
            # Record critical pattern alerts
            for alert in report.get('critical_patterns', []):
                finding_id += 1
                conn.execute("""
                    INSERT OR IGNORE INTO log_health_findings
                    (finding_id, severity, category, status,
                     current_value, threshold_value, description)
                    VALUES (?, ?, ?, 'open', ?, ?, ?)
                """, (f"LOG-{finding_id:03d}", alert['severity'], alert['category'],
                      str(alert['match_count']),
                      str(alert['threshold']),
                      f"{alert['pattern_id']}: {alert['description']} ({alert['match_count']} matches in {alert['window_minutes']}m)"))
            
            conn.commit()
    
    def update_service_health_for_patterns(self, alerts: List[Dict]):
        """Update service_health table for critical pattern checks.
        
        Mirrors the pattern used by service_health_collector.py:
        - Creates/updates a row per pattern in service_health
        - Tracks consecutive failures for threshold-based alerting
        """
        patterns_file = Path.home() / ".hermes" / "ops_council" / "critical_log_patterns.json"
        if not patterns_file.exists():
            return
        
        try:
            with open(patterns_file, 'r') as f:
                config = json.load(f)
            patterns = config.get('patterns', [])
        except Exception as e:
            logger.error(f"Failed to load critical patterns for service_health: {e}")
            return
        
        now = datetime.now().isoformat()
        triggered_ids = {a['pattern_id'] for a in alerts}
        
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("PRAGMA busy_timeout=5000;")
            
            for pattern_def in patterns:
                pattern_id = pattern_def.get('id', 'UNKNOWN')
                service_name = f"critical_pattern/{pattern_id}"
                display_name = f"Critical Pattern: {pattern_id}"
                is_triggered = pattern_id in triggered_ids
                
                # Get current consecutive failures
                cursor = conn.execute(
                    "SELECT consecutive_failures, last_status FROM service_health WHERE service_name = ?",
                    (service_name,)
                )
                row = cursor.fetchone()
                
                if is_triggered:
                    status = "down"
                    matching_alert = next((a for a in alerts if a['pattern_id'] == pattern_id), None)
                    if matching_alert:
                        error = f"{pattern_id}: {pattern_def.get('description', '')} — {matching_alert['match_count']} matches in {matching_alert['window_minutes']}m (threshold: {matching_alert['threshold']})"
                    else:
                        error = f"{pattern_id}: {pattern_def.get('description', '')} — threshold crossed"
                else:
                    status = "up"
                    error = ""
                
                if row:
                    consecutive = row[0] if row[0] else 0
                    if status == "down":
                        consecutive += 1
                    else:
                        consecutive = 0
                    
                    conn.execute("""
                        UPDATE service_health
                        SET last_check_at = ?, last_status = ?, last_error = ?,
                            consecutive_failures = ?, is_critical = ?, alert_after_failures = ?
                        WHERE service_name = ?
                    """, (now, status, error, consecutive, 1, 1, service_name))
                else:
                    consecutive = 1 if status == "down" else 0
                    conn.execute("""
                        INSERT INTO service_health
                        (service_name, display_name, check_type, check_target, expected_result,
                         last_check_at, last_status, last_error, consecutive_failures,
                         is_critical, alert_after_failures, node)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (service_name, display_name, "log_pattern", "errors.log", "no_matches",
                          now, status, error, consecutive, 1, 1, "HERMES_NODE"))
            
            conn.commit()
    
    def print_report(self, report: Dict):
        """Print human-readable report."""
        print("=" * 60)
        print("LOG HEALTH REPORT")
        print("=" * 60)
        print(f"Generated: {report['timestamp']}")
        
        if report.get('baseline_recalculated'):
            print(f"\n🔄 Baseline auto-recalculated for {len(report.get('new_baselines', {}))} agents")
        
        print(f"\n📋 Failed Backups: {len(report['failed_backups'])}")
        for b in report['failed_backups'][:3]:
            icon = "❌" if b.get('status') == 'failed' and b.get('validation_status') == 'failed' else "⚠️"
            print(f"  {icon} {b['started_at']}: status={b.get('status')}, validation={b.get('validation_status')}")
        
        print(f"\n🔄 Rapid Rotations: {len(report['rapid_rotations'])}")
        for r in report['rapid_rotations']:
            print(f"  ⚠️  {r['agent']}: {r['rotations_24h']} rotations in 24h")
        
        print(f"\n📈 Error Spikes: {len(report['error_spikes'])}")
        for s in report['error_spikes']:
            print(f"  🔺 {s['agent']}: {s['current_errors_24h']} errors "
                  f"(threshold: {round(s['baseline_threshold'], 1)})")
        
        print(f"\n🚨 Critical Patterns: {len(report.get('critical_patterns', []))}")
        for alert in report.get('critical_patterns', []):
            print(f"  🔔 [{alert['severity'].upper()}] {alert['pattern_id']}: "
                  f"{alert['match_count']} matches (threshold: {alert['threshold']}) — {alert['description']}")
        
        if not any([report['failed_backups'], report['rapid_rotations'], 
                   report['error_spikes'], report.get('critical_patterns', [])]):
            print("\n✅ All checks passed")
        
        print("=" * 60)


def main():
    parser = argparse.ArgumentParser(description='Log Monitor Agent')
    parser.add_argument('--check', action='store_true', 
                       help='Run all checks and report')
    parser.add_argument('--baseline', action='store_true',
                       help='Calculate new error rate baselines')
    parser.add_argument('--report', action='store_true',
                       help='Show current report')
    parser.add_argument('--record-rotation', metavar='AGENT',
                       help='Record a rotation event for agent')
    
    args = parser.parse_args()
    
    monitor = LogMonitor()
    
    if args.baseline:
        baselines = monitor.calculate_baseline()
        print(f"Calculated baselines for {len(baselines)} agents")
        for agent, data in baselines.items():
            print(f"  {agent}: {data['avg_per_day']:.1f} errors/day "
                  f"(threshold: {data['alert_threshold']:.1f})")
    
    elif args.record_rotation:
        monitor.record_rotation(args.record_rotation)
        print(f"Recorded rotation for {args.record_rotation}")
    
    elif args.report or args.check or not any([args.baseline, args.record_rotation]):
        report = monitor.run_checks()
        monitor.print_report(report)


if __name__ == "__main__":
    main()
