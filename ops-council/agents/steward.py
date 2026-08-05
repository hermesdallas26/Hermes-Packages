#!/usr/bin/env python3
"""
Hermes Operations Council - Steward Agent
=========================================

Executes maintenance tasks: package updates, cleanup, service restarts.
Implements pre-flight safety checks before performing actions.

Version: 1.0.0
"""

# EXECUTION BOUNDARY RULE:
# - One action at a time. If it fails, STOP. Diagnose. Try ONE alternative.
# - Never call unrelated tools (shopping list, honey-do, clarifying questions)
#   when the goal is ops/security monitoring.


import os
import sys
import sqlite3
import subprocess
import time
import psutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Callable

DB_PATH = Path.home() / ".hermes/ops_council/ops.db"
LOG_DIR = Path.home() / ".hermes/ops_council/logs"
ROLLBACK_DIR = Path.home() / ".hermes/ops_council/rollback"

CONFIG = {
    # Travel/conservative mode (placeholder for calendar integration)
    # LOCATION_MODE = "calendar"  # Options: "manual", "calendar", "ip_geolocation"
    # 
    # For now, manual override:
    'current_location': 'HOME_LOCATION',  # 'HOME_LOCATION', 'TRAVEL_LOCATION', 'traveling'
    'conservative_mode': False,  # True when traveling
    
    # Time-boxes (hours)
    'low_timebox': 4,
    'medium_timebox': 4,
    'high_timebox': 1,  # User approval required
    
    # Critical process detection
    'critical_user': 'HERMES_USER',
    'cpu_threshold': 50.0,  # Don't update if CPU > 50%
    'memory_threshold': 80.0,  # Don't update if memory > 80%
    'min_uptime_minutes': 5,
}

# Update these when calendar integration is added:
# def update_location_from_calendar():
#     '''
#     TODO: Integrate with Google Calendar API
#     - Check calendar for events with "Arlington TX" or "Carbondale IL"
#     - Update CONFIG['current_location']
#     - Set CONFIG['conservative_mode'] = (location != 'HOME_LOCATION')
#     '''
#     pass


def update_location_config():
    """Update conservative mode based on location."""
    # Placeholder - will be replaced with calendar integration
    CONFIG['conservative_mode'] = (CONFIG['current_location'] != 'HOME_LOCATION')


class SafetyChecker:
    """Pre-flight safety checks before executing operations."""
    
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self.checks: List[Callable[[], Tuple[bool, str]]] = [
            self.check_user_sessions,
            self.check_cpu_load,
            self.check_memory,
            self.check_hermes_active,
            self.check_backup_running,
            self.check_system_uptime,
            self.check_conservative_mode,
        ]
    
    def run_all_checks(self, action_description: str) -> Tuple[bool, List[str]]:
        """
        Run all safety checks.
        Returns (can_proceed, [failed_check_descriptions])
        """
        failed = []
        
        for check in self.checks:
            passed, message = check()
            if not passed:
                failed.append(message)
        
        # Log results
        with sqlite3.connect(self.db_path) as conn:
            for check in self.checks:
                passed, message = check()
                conn.execute("""
                    INSERT INTO preflight_checks (check_name, check_passed, details, blocked_action)
                    VALUES (?, ?, ?, ?)
                """, (check.__name__, int(passed), message, action_description if not passed else None))
        
        can_proceed = len(failed) == 0
        return (can_proceed, failed)
    
    def check_user_sessions(self) -> Tuple[bool, str]:
        """Check if critical user has active SSH sessions."""
        try:
            result = subprocess.run(
                ['who'],
                capture_output=True, text=True, timeout=5
            )
            active_users = result.stdout.strip().split('\n') if result.stdout.strip() else []
            
            user_sessions = [line for line in active_users if CONFIG['critical_user'] in line]
            
            if len(user_sessions) > 1:  # >1 because we count our own session
                return (False, f"User {CONFIG['critical_user']} has {len(user_sessions)} active session(s)")
            return (True, "No conflicting user sessions")
        except Exception as e:
            return (False, f"Could not check sessions: {e}")
    
    def check_cpu_load(self) -> Tuple[bool, str]:
        """Check if system is under CPU stress."""
        try:
            cpu_percent = psutil.cpu_percent(interval=1)
            if cpu_percent > CONFIG['cpu_threshold']:
                return (False, f"CPU load too high: {cpu_percent}% (threshold: {CONFIG['cpu_threshold']}%)")
            return (True, f"CPU load acceptable: {cpu_percent}%")
        except Exception as e:
            return (False, f"Could not check CPU: {e}")
    
    def check_memory(self) -> Tuple[bool, str]:
        """Check if memory is under pressure."""
        try:
            mem = psutil.virtual_memory()
            if mem.percent > CONFIG['memory_threshold']:
                return (False, f"Memory pressure too high: {mem.percent}% (threshold: {CONFIG['memory_threshold']}%)")
            return (True, f"Memory OK: {mem.percent}% used")
        except Exception as e:
            return (False, f"Could not check memory: {e}")
    
    def check_hermes_active(self) -> Tuple[bool, str]:
        """Check if Hermes has active conversations."""
        try:
            # Check for active hermes process with recent activity
            # This is a heuristic - look for recent file modifications in state
            state_db = Path.home() / ".hermes/state.db"
            if state_db.exists():
                mtime = datetime.fromtimestamp(state_db.stat().st_mtime)
                if (datetime.now() - mtime) < timedelta(minutes=2):
                    return (False, "Hermes active (state.db modified recently)")
            return (True, "Hermes idle")
        except Exception as e:
            return (False, f"Could not check Hermes status: {e}")
    
    def check_backup_running(self) -> Tuple[bool, str]:
        """Check if backup is currently running."""
        try:
            # Check for backup processes
            for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
                try:
                    cmdline = ' '.join(proc.info['cmdline'] or [])
                    if 'backup' in cmdline.lower() and 'ops_council' not in cmdline.lower():
                        return (False, f"Backup process detected: {proc.info['name']}")
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
            return (True, "No backup processes running")
        except Exception as e:
            return (False, f"Could not check backup status: {e}")
    
    def check_system_uptime(self) -> Tuple[bool, str]:
        """Check if system has been up long enough."""
        try:
            uptime_seconds = time.time() - psutil.boot_time()
            uptime_minutes = uptime_seconds / 60
            
            if uptime_minutes < CONFIG['min_uptime_minutes']:
                return (False, f"System just booted ({uptime_minutes:.1f}min < {CONFIG['min_uptime_minutes']}min)")
            return (True, f"System uptime: {uptime_minutes:.1f} minutes")
        except Exception as e:
            return (False, f"Could not check uptime: {e}")
    
    def check_conservative_mode(self) -> Tuple[bool, str]:
        """Check if in conservative/travel mode."""
        update_location_config()
        
        if CONFIG['conservative_mode']:
            return (False, f"Conservative mode active ({CONFIG['current_location']}). Manual approval required.")
        return (True, f"Normal mode ({CONFIG['current_location']}). Auto-approval allowed.")


class PackageManager:
    """Handles package updates safely."""
    
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self.safety = SafetyChecker(db_path)
    
    def scan_updates(self) -> List[Dict]:
        """Scan for available updates."""
        try:
            result = subprocess.run(
                ['apt', 'list', '--upgradable'],
                capture_output=True, text=True, timeout=60
            )
            
            updates = []
            for line in result.stdout.split('\n'):
                if '/' in line and 'upgradable' in line:
                    # Parse: python3-libcamera/stable 0.7.0+rpt20260205-1 arm64 [upgradable from: 0.6.0+rpt20251202-1]
                    parts = line.split()
                    if len(parts) >= 2:
                        package = parts[0].split('/')[0]
                        new_version = parts[1]
                        
                        # Get current version
                        ver_result = subprocess.run(
                            ['dpkg-query', '-W', '-f=${Version}', package],
                            capture_output=True, text=True
                        )
                        current = ver_result.stdout.strip() if ver_result.returncode == 0 else "unknown"
                        
                        # Determine priority
                        priority = self._infer_priority(package)
                        
                        updates.append({
                            'package': package,
                            'current_version': current,
                            'available_version': new_version,
                            'priority': priority,
                            'size_mb': 0,  # Would need apt-cache for this
                        })
            
            return updates
        except Exception as e:
            print(f"Error scanning updates: {e}")
            return []
    
    def _infer_priority(self, package: str) -> str:
        """Infer update priority based on package name."""
        critical_packages = ['ssh', 'openssl', 'systemd', 'sudo', 'kernel']
        
        pkg_lower = package.lower()
        for critical in critical_packages:
            if critical in pkg_lower:
                return 'critical'
        
        # Check if Security Council flagged it
        security_db = Path.home() / ".hermes/security_council/security.db"
        if security_db.exists():
            try:
                with sqlite3.connect(security_db) as conn:
                    cursor = conn.execute(
                        "SELECT severity FROM security_findings WHERE affected_resource = ? AND status = 'open'",
                        (package,)
                    )
                    row = cursor.fetchone()
                    if row and row[0] in ['critical', 'high']:
                        return 'security'
            except:
                pass
        
        return 'normal'
    
    def queue_updates(self, dry_run: bool = False) -> int:
        """Scan and queue available updates."""
        updates = self.scan_updates()
        
        if dry_run:
            print(f"Found {len(updates)} updates (dry-run)")
            return len(updates)
        
        with sqlite3.connect(self.db_path) as conn:
            for update in updates:
                conn.execute("""
                    INSERT OR REPLACE INTO update_queue
                    (package_name, current_version, available_version, priority, discovered_at, status)
                    VALUES (?, ?, ?, ?, datetime('now'), 'pending')
                """, (update['package'], update['current_version'], 
                      update['available_version'], update['priority']))
        
        return len(updates)
    
    def can_update(self, package: str) -> Tuple[bool, str]:
        """Check if it's safe to update this package."""
        can_proceed, failures = self.safety.run_all_checks(f"update {package}")
        
        if not can_proceed:
            return False, f"Safety checks failed: {'; '.join(failures)}"
        
        return True, "All safety checks passed"
    
    def execute_update(self, package: str, dry_run: bool = False) -> Tuple[bool, str]:
        """Execute a package update."""
        # Safety check
        can_proceed, reason = self.can_update(package)
        if not can_proceed:
            return False, reason
        
        # Dry run first
        if not dry_run:
            dry_result = subprocess.run(
                ['apt-get', '--dry-run', 'upgrade', package],
                capture_output=True, text=True, timeout=120
            )
            if dry_result.returncode != 0:
                return False, f"Dry-run failed: {dry_result.stderr}"
        
        # Get current version for rollback
        result = subprocess.run(
            ['dpkg-query', '-W', '-f=${Version}', package],
            capture_output=True, text=True
        )
        old_version = result.stdout.strip() if result.returncode == 0 else "unknown"
        
        # Create rollback script
        rollback_script = ROLLBACK_DIR / f"ops_{package}.sh"
        rollback_content = f"""#!/bin/bash
# Rollback for {package}
# Created: {datetime.now().isoformat()}
sudo apt install -y {package}={old_version}
"""
        rollback_script.write_text(rollback_content)
        rollback_script.chmod(0o755)
        
        if dry_run:
            return True, f"Dry-run successful. Rollback script created."
        
        # Execute
        result = subprocess.run(
            ['sudo', 'apt', 'upgrade', '-y', package],
            capture_output=True, text=True, timeout=600
        )
        
        if result.returncode == 0:
            return True, f"Updated successfully.\n{result.stdout[:500]}"
        else:
            return False, f"Update failed: {result.stderr}"


class CleanupManager:
    """Handles system cleanup tasks."""
    
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
    
    def get_cleanup_targets(self) -> List[Dict]:
        """Get cleanup targets."""
        targets = []
        
        # APT cache
        try:
            result = subprocess.run(
                ['du', '-sh', '/var/cache/apt/archives/'],
                capture_output=True, text=True, timeout=10
            )
            size = result.stdout.split()[0]
            targets.append({
                'name': 'apt-cache',
                'path': '/var/cache/apt/archives/',
                'current_size': size,
                'description': 'APT package cache'
            })
        except:
            pass
        
        # Logs
        try:
            result = subprocess.run(
                ['du', '-sh', '/var/log/'],
                capture_output=True, text=True, timeout=10
            )
            size = result.stdout.split()[0]
            targets.append({
                'name': 'system-logs',
                'path': '/var/log/',
                'current_size': size,
                'description': 'System logs'
            })
        except:
            pass
        
        # Hermes logs
        hermes_logs = Path.home() / ".hermes/logs"
        if hermes_logs.exists():
            try:
                import shutil
                size_bytes = sum(f.stat().st_size for f in hermes_logs.rglob('*') if f.is_file())
                size_mb = size_bytes / (1024 * 1024)
                targets.append({
                    'name': 'hermes-logs',
                    'path': str(hermes_logs),
                    'current_size': f"{size_mb:.1f}M",
                    'description': 'Hermes agent logs'
                })
            except:
                pass
        
        # Old kernels
        try:
            result = subprocess.run(
                ['dpkg', '--list', 'linux-image-*'],
                capture_output=True, text=True, timeout=10
            )
            kernel_count = len([l for l in result.stdout.split('\n') if l.startswith('ii')])
            if kernel_count > 2:
                targets.append({
                    'name': 'old-kernels',
                    'path': '/boot/',
                    'current_size': f"{kernel_count} kernels",
                    'description': f'Remove {kernel_count - 2} old kernel(s)'
                })
        except:
            pass
        
        return targets
    
    def execute_cleanup(self, target_name: str, dry_run: bool = False) -> Tuple[bool, str]:
        """Execute a cleanup task."""
        targets = {t['name']: t for t in self.get_cleanup_targets()}
        
        if target_name not in targets:
            return False, f"Unknown cleanup target: {target_name}"
        
        target = targets[target_name]
        
        commands = {
            'apt-cache': ['apt-get', 'clean'],
            'system-logs': ['journalctl', '--vacuum-time=7d'],
            'hermes-logs': None,  # Manual handling
            'old-kernels': ['apt', 'autoremove', '--purge', '-y'],
        }
        
        if dry_run:
            return True, f"Would clean {target_name} ({target['current_size']})"
        
        try:
            if target_name == 'hermes-logs':
                # Delete logs older than 30 days
                cutoff = datetime.now() - timedelta(days=30)
                deleted = 0
                for log_file in Path(target['path']).glob('*.log*'):
                    if datetime.fromtimestamp(log_file.stat().st_mtime) < cutoff:
                        log_file.unlink()
                        deleted += 1
                return True, f"Deleted {deleted} old log files"
            
            else:
                cmd = commands.get(target_name)
                if cmd:
                    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
                    if result.returncode == 0:
                        return True, f"Cleaned {target_name}.\n{result.stdout[:200]}"
                    else:
                        return False, result.stderr
                
        except Exception as e:
            return False, f"Error: {e}"
        
        return False, "Unknown error"


class Steward:
    """Main steward orchestrator."""
    
    def __init__(self):
        self.db_path = DB_PATH
        self.packages = PackageManager(db_path=DB_PATH)
        self.cleanup = CleanupManager(db_path=DB_PATH)
        self.init_db()
    
    def init_db(self):
        """Initialize database."""
        schema_path = Path(__file__).parent.parent / 'schema.sql'
        if schema_path.exists():
            with sqlite3.connect(self.db_path) as conn:
                conn.executescript(schema_path.read_text())
    
    def process_auto_queue(self, dry_run: bool = False) -> int:
        """Process auto-approval queue for updates."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("""
                SELECT package_name, priority, discovered_at
                FROM update_queue
                WHERE status = 'pending'
                AND priority IN ('normal', 'low')
                AND datetime('now') >= datetime(discovered_at, '+4 hours')
                ORDER BY priority DESC, discovered_at ASC
            """)
            
            auto_updates = cursor.fetchall()
        
        if not auto_updates:
            return 0
        
        processed = 0
        for package, priority, discovered in auto_updates:
            print(f"Auto-approving: {package} ({priority}, available since {discovered[:10]})")
            
            can_update, reason = self.packages.can_update(package)
            if not can_update:
                print(f"  Skipped: {reason}")
                continue
            
            if not dry_run:
                success, message = self.packages.execute_update(package)
                status = 'completed' if success else 'blocked'
                
                with sqlite3.connect(self.db_path) as conn:
                    conn.execute("""
                        UPDATE update_queue
                        SET status = ?, executed_at = datetime('now'), execution_result = ?
                        WHERE package_name = ?
                    """, (status, message, package))
                
                if success:
                    processed += 1
            else:
                print(f"  (dry-run would update)")
        
        return processed
    
    def run_maintenance(self, dry_run: bool = False):
        """Run scheduled maintenance tasks."""
        print(f"[{datetime.now()}] Running maintenance...")
        
        # 1. Queue new updates
        update_count = self.packages.queue_updates(dry_run)
        print(f"  Queued {update_count} updates")
        
        # 2. Cleanup
        targets = self.cleanup.get_cleanup_targets()
        print(f"  Cleanup targets: {len(targets)}")
        
        for target in targets:
            if target['name'] in ['apt-cache', 'hermes-logs']:  # Safe to auto-clean
                if not dry_run:
                    success, msg = self.cleanup.execute_cleanup(target['name'])
                    print(f"    {target['name']}: {'✓' if success else '✗'} {msg[:50]}")
        
        # 3. Process auto-approval queue
        processed = self.process_auto_queue(dry_run)
        print(f"  Auto-updates processed: {processed}")
        
        print(f"[{datetime.now()}] Maintenance complete")


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Operations Council Steward')
    parser.add_argument('--scan', action='store_true', help='Scan for updates')
    parser.add_argument('--update', metavar='PACKAGE', help='Update specific package')
    parser.add_argument('--cleanup', metavar='TARGET', help='Run cleanup')
    parser.add_argument('--auto-queue', action='store_true', help='Process auto-approval queue')
    parser.add_argument('--maintenance', action='store_true', help='Run full maintenance')
    parser.add_argument('--dry-run', '-n', action='store_true', help='Show what would be done')
    
    args = parser.parse_args()
    
    steward = Steward()
    
    if args.scan:
        count = steward.packages.queue_updates(dry_run=args.dry_run)
        print(f"Found {count} updates")
    
    elif args.update:
        success, message = steward.packages.execute_update(args.update, dry_run=args.dry_run)
        print(f"{'✓' if success else '✗'} {message}")
    
    elif args.cleanup:
        success, message = steward.cleanup.execute_cleanup(args.cleanup, dry_run=args.dry_run)
        print(f"{'✓' if success else '✗'} {message}")
    
    elif args.auto_queue:
        count = steward.process_auto_queue(dry_run=args.dry_run)
        print(f"Processed {count} auto-approvals")
    
    elif args.maintenance:
        steward.run_maintenance(dry_run=args.dry_run)
    
    else:
        # Default: safety check test
        checker = SafetyChecker()
        can_proceed, failures = checker.run_all_checks("test")
        print(f"Safety check: {'PASSED' if can_proceed else 'FAILED'}")
        for f in failures:
            print(f"  - {f}")


if __name__ == "__main__":
    main()
