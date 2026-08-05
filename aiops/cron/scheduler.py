#!/usr/bin/env python3
"""
AIOps Cron Scheduler - Automated Task Runner

Centralized scheduler for all AIOps automated tasks:
- Auto-approval timeout checks (every 15 min)
- Problem detection (daily 6 AM)
- Dashboard refresh (every 5 min)
- Weekly reporting (Sundays/Wednesdays 8 AM)
- Log cleanup (Sundays 2 AM)
"""

import sys
import os
import sqlite3
import json
from datetime import datetime, timedelta
from pathlib import Path

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent.parent / "handlers"))
sys.path.insert(0, str(Path(__file__).parent.parent / "dashboard"))

from type_m_logger import TypeMIncidentLogger
from escalation_engine import EscalationEngine
from problem_manager import ProblemManager
from generator import generate_dashboard

# Constants
DB_PATH = Path.home() / ".hermes" / "aiops" / "database" / "aiops.db"
LOG_DIR = Path.home() / ".hermes" / "aiops" / "cron" / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)


def log_message(task: str, message: str, level: str = "INFO"):
    """Log message to cron log file."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_file = LOG_DIR / f"{datetime.now().strftime('%Y-%m-%d')}.log"
    
    with open(log_file, "a") as f:
        f.write(f"[{timestamp}] [{level}] [{task}] {message}\n")
    
    # Also print for cron visibility
    print(f"[{timestamp}] [{task}] {message}")


def check_auto_approvals():
    """Check and process auto-approval timeouts."""
    task_name = "AUTO_APPROVAL"
    log_message(task_name, "Starting auto-approval check")
    
    try:
        engine = EscalationEngine()
        results = engine.check_auto_approval_timeouts()
        
        problems = len(results.get('problems_auto_approved', []))
        incidents = len(results.get('incidents_escalated', []))
        
        log_message(task_name, f"Auto-approved {problems} problems, escalated {incidents} incidents")
        
        if results.get('error'):
            log_message(task_name, f"Error: {results['error']}", "ERROR")
        
        return True
        
    except Exception as e:
        log_message(task_name, f"Failed: {str(e)}", "ERROR")
        return False


def run_problem_detection():
    """Run problem detection cycle."""
    task_name = "PROBLEM_DETECT"
    log_message(task_name, "Starting problem detection cycle")
    
    try:
        manager = ProblemManager()
        results = manager.run_detection_cycle()
        
        patterns = results.get('patterns_detected', 0)
        candidates = results.get('candidates_found', 0)
        problems = results.get('problems_created', [])
        
        log_message(task_name, 
                   f"Detected {patterns} patterns, {candidates} candidates, created {len(problems)} problems")
        
        for pid in problems:
            log_message(task_name, f"  Created problem: {pid}")
        
        return True
        
    except Exception as e:
        log_message(task_name, f"Failed: {str(e)}", "ERROR")
        return False


def refresh_dashboard():
    """Regenerate dashboard HTML."""
    task_name = "DASHBOARD"
    
    try:
        dashboard_path = generate_dashboard()
        # Don't log every refresh to avoid noise, just on error
        return True
        
    except Exception as e:
        log_message(task_name, f"Failed: {str(e)}", "ERROR")
        return False


def cleanup_old_logs(retention_days: int = 30):
    """Clean up logs older than retention period."""
    task_name = "LOG_CLEANUP"
    log_message(task_name, f"Cleaning up logs older than {retention_days} days")
    
    try:
        cutoff = datetime.now() - timedelta(days=retention_days)
        deleted_count = 0
        
        # Clean cron logs
        for log_file in LOG_DIR.glob("*.log"):
            try:
                # Parse date from filename
                file_date = datetime.strptime(log_file.stem, "%Y-%m-%d")
                if file_date < cutoff:
                    log_file.unlink()
                    deleted_count += 1
            except ValueError:
                continue
        
        # Clean old tracked logs from database
        with sqlite3.connect(DB_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                DELETE FROM tracked_logs
                WHERE expires_at < datetime('now')
                AND cleaned_up = TRUE
                """
            )
            conn.commit()
        
        log_message(task_name, f"Deleted {deleted_count} old log files")
        return True
        
    except Exception as e:
        log_message(task_name, f"Failed: {str(e)}", "ERROR")
        return False


def generate_weekly_report():
    """Generate weekly AIOps report."""
    task_name = "WEEKLY_REPORT"
    log_message(task_name, "Generating weekly report")
    
    try:
        with sqlite3.connect(DB_PATH) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            # Get week stats
            cursor.execute(
                """
                SELECT 
                    COUNT(*) as total_incidents,
                    SUM(CASE WHEN priority_score >= 70 THEN 1 ELSE 0 END) as critical_high,
                    SUM(CASE WHEN status = 'RESOLVED' THEN 1 ELSE 0 END) as resolved
                FROM incidents
                WHERE created_at >= datetime('now', '-7 days')
                """
            )
            incident_stats = cursor.fetchone()
            
            cursor.execute(
                """
                SELECT COUNT(*) as open_problems
                FROM problems
                WHERE status IN ('PROPOSED', 'ACTIVE')
                """
            )
            problem_stats = cursor.fetchone()
            
            cursor.execute(
                """
                SELECT COUNT(*) as new_patterns
                FROM incident_patterns
                WHERE detected_at >= datetime('now', '-7 days')
                """
            )
            pattern_stats = cursor.fetchone()
        
        # Generate report
        report = f"""# AIOps Weekly Report
Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

## Incident Summary (Last 7 Days)
- Total Incidents: {incident_stats['total_incidents']}
- Critical/High: {incident_stats['critical_high']}
- Resolved: {incident_stats['resolved']}

## Problem Management
- Open Problems: {problem_stats['open_problems']}
- New Patterns Detected: {pattern_stats['new_patterns']}

## Open Problems
"""
        
        # Add open problems
        manager = ProblemManager()
        open_problems = manager.get_open_problems()
        
        for prob in open_problems[:10]:  # Top 10
            report += f"- **{prob['id']}** ({prob['status']}): {prob['title']}\n"
        
        # Save report
        report_dir = Path.home() / ".hermes" / "aiops" / "reports"
        report_dir.mkdir(parents=True, exist_ok=True)
        
        report_file = report_dir / f"weekly_{datetime.now().strftime('%Y-%m-%d')}.md"
        report_file.write_text(report)
        
        log_message(task_name, f"Report saved: {report_file}")
        
        # Update problems to mark as reported
        with sqlite3.connect(DB_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE problems
                SET reported_in_weekly_report = ?
                WHERE status IN ('PROPOSED', 'ACTIVE')
                AND (reported_in_weekly_report IS NULL OR reported_in_weekly_report = '')
                """,
                (str(report_file),)
            )
            conn.commit()
        
        return True
        
    except Exception as e:
        log_message(task_name, f"Failed: {str(e)}", "ERROR")
        return False


def heartbeat():
    """Record scheduler heartbeat for health monitoring."""
    task_name = "HEARTBEAT"
    log_message(task_name, "Recording heartbeat")
    
    try:
        with sqlite3.connect(DB_PATH) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO aiops_config (key, value, updated_at, updated_by)
                VALUES ('scheduler_last_heartbeat', ?, ?, 'SCHEDULER')
                """,
                (datetime.now().isoformat(), datetime.now().isoformat())
            )
            conn.commit()
        
        log_message(task_name, "Heartbeat recorded successfully")
        return True
        
    except Exception as e:
        log_message(task_name, f"Failed: {str(e)}", "ERROR")
        return False


def main():
    """Main entry point - route to appropriate task."""
    import argparse
    
    parser = argparse.ArgumentParser(description="AIOps Scheduler Tasks")
    parser.add_argument(
        "task",
        choices=[
            "auto-approval",
            "problem-detect",
            "dashboard",
            "log-cleanup",
            "weekly-report",
            "heartbeat",
            "all"
        ],
        help="Task to execute"
    )
    
    args = parser.parse_args()
    
    task_map = {
        "auto-approval": check_auto_approvals,
        "problem-detect": run_problem_detection,
        "dashboard": refresh_dashboard,
        "log-cleanup": cleanup_old_logs,
        "weekly-report": generate_weekly_report,
        "heartbeat": heartbeat
    }
    
    if args.task == "all":
        results = {}
        for name, func in task_map.items():
            results[name] = func()
        
        # Summary
        print("\n" + "="*50)
        print("SCHEDULER RUN COMPLETE")
        print("="*50)
        for name, success in results.items():
            status = "✓" if success else "✗"
            print(f"{status} {name}")
        
        sys.exit(0 if all(results.values()) else 1)
    else:
        success = task_map[args.task]()
        sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()