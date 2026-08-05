#!/usr/bin/env python3
"""
Hermes Security Council - Sentinel (Continuous Monitor)
Integrated with AgentContextBridge for security wiki context enrichment

EXECUTION BOUNDARY RULE:
- One action at a time. If it fails, STOP. Diagnose. Try ONE alternative.
- Never call unrelated tools (shopping list, honey-do, clarifying questions) 
  when the goal is ops/security monitoring.
"""

import os
import re
import json
import sqlite3
import time
import sys
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from collections import deque
from dataclasses import dataclass
from typing import Optional, Dict, Any

# Add memory system to path for Context Bridge integration
HERMES_HOME = Path.home() / ".hermes"
MEMORY_HOME = HERMES_HOME / "memory"
sys.path.insert(0, str(MEMORY_HOME))

try:
    from agent_integration import AgentContextBridge, WikiContext, get_context_for_task
    CONTEXT_BRIDGE_AVAILABLE = True
except ImportError:
    CONTEXT_BRIDGE_AVAILABLE = False
    AgentContextBridge = None
    WikiContext = None
    get_context_for_task = None

# Configuration
DB_PATH = Path.home() / ".hermes/security_council/security.db"
STATE_DIR = Path.home() / ".hermes/security_council/state"
LOG_FILE = Path.home() / ".hermes/security_council/logs/sentinel.log"

STATE_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

THRESHOLDS = {
    'failed_ssh_per_5min': 10,
    'failed_sudo_per_10min': 3,
    'cpu_percent_sustained': 90,
}

# Security wiki context queries for enrichment
SECURITY_CONTEXT_QUERIES = {
    'brute_force': 'SSH brute force attack patterns mitigation',
    'sudo_abuse': 'sudo authentication failure privilege escalation',
    'file_change': 'critical file modification detection response',
    'baseline_monitoring': 'security baseline monitoring best practices',
    'threat_detection': 'real-time threat detection patterns',
}


class SecurityDB:
    """Lightweight wrapper for security database."""
    
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
    
    def insert_finding(self, severity: str, category: str, title: str,
                      description: str, resource: str, current_state: str, 
                      action: str) -> str:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                """SELECT finding_id FROM security_findings 
                   WHERE affected_resource = ? AND category = ? 
                   AND status = 'open' LIMIT 1""",
                (resource, category)
            )
            existing = cursor.fetchone()
            if existing:
                return existing[0]
            
            cursor = conn.execute("SELECT COUNT(*) FROM security_findings")
            count = cursor.fetchone()[0] + 1
            new_id = f"SEC-{count:03d}"
            
            conn.execute("""
                INSERT INTO security_findings 
                (finding_id, severity, category, title, description,
                 affected_resource, current_state, recommended_action,
                 agent_source, detection_method, status, auto_approvable, time_box_hours)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'sentinel', 'monitor', 'open', ?, ?)
            """, (new_id, severity, category, title, description, resource,
                  current_state, action,
                  severity == 'low',
                  8 if severity == 'low' else 0))
            
            return new_id


class AuthMonitor:
    """Monitors /var/log/auth.log and falls back to systemd journal."""

    def __init__(self, db: SecurityDB, sentinel=None):
        self.db = db
        self._sentinel = sentinel
        self.failed_ssh = deque(maxlen=100)
        self.failed_sudo = deque(maxlen=50)
        self.last_position = self._get_last_position()
        self.last_journal_time = self._get_last_journal_time()
        self._journal_fallback = not Path("/var/log/auth.log").exists()

    def _get_last_position(self) -> int:
        state_file = STATE_DIR / "auth_monitor.position"
        if state_file.exists():
            return int(state_file.read_text())
        return 0

    def _save_position(self, position: int):
        state_file = STATE_DIR / "auth_monitor.position"
        state_file.write_text(str(position))

    def _get_last_journal_time(self) -> datetime:
        state_file = STATE_DIR / "auth_monitor.journal"
        if state_file.exists():
            try:
                return datetime.fromisoformat(state_file.read_text().strip())
            except Exception:
                pass
        return datetime.now() - timedelta(minutes=5)

    def _save_journal_time(self, dt: datetime):
        state_file = STATE_DIR / "auth_monitor.journal"
        state_file.write_text(dt.isoformat())

    def _count_recent(self, events: deque, window_seconds: int) -> int:
        cutoff = datetime.now() - timedelta(seconds=window_seconds)
        return sum(1 for ts, _ in events if ts > cutoff)

    def check(self):
        auth_log = Path("/var/log/auth.log")
        if auth_log.exists():
            self._check_file(auth_log)
        else:
            self._check_journal()

    def _check_file(self, auth_log: Path):
        current_size = auth_log.stat().st_size
        if current_size < self.last_position:
            self.last_position = 0
        if current_size == self.last_position:
            return
        with open(auth_log, 'r') as f:
            f.seek(self.last_position)
            new_lines = f.readlines()
            self.last_position = f.tell()
        self._save_position(self.last_position)
        for line in new_lines:
            self._process_line(line.strip())

    def _check_journal(self):
        since = self.last_journal_time
        now = datetime.now()
        # Avoid giant catch-up scans after long downtime
        if (now - since).total_seconds() > 3600:
            since = now - timedelta(minutes=5)
        since_str = since.strftime("%Y-%m-%d %H:%M:%S")
        cmd = [
            "journalctl",
            "--identifier", "sshd",
            "--identifier", "sudo",
            "--since", since_str,
            "--no-pager",
            "-q",
        ]
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            if result.returncode != 0:
                print(f"⚠️  journalctl failed: {result.stderr.strip()}")
                return
            lines = result.stdout.strip().splitlines()
            for line in lines:
                self._process_line(line.strip())
        except Exception as e:
            print(f"⚠️  journalctl error: {e}")
        finally:
            self.last_journal_time = now
            self._save_journal_time(now)

    def _process_line(self, line: str):
        timestamp = datetime.now()

        match = re.search(r'Failed password for .* from (\d+\.\d+\.\d+\.\d+)', line)
        if match:
            ip = match.group(1)
            self.failed_ssh.append((timestamp, ip))
            if len(self.failed_ssh) >= THRESHOLDS['failed_ssh_per_5min']:
                recent = self._count_recent(self.failed_ssh, 300)
                if recent >= THRESHOLDS['failed_ssh_per_5min']:
                    self._alert_brute_force(ip, recent)

        if ('sudo:' in line or 'sudo[' in line) and 'authentication failure' in line:
            self.failed_sudo.append((timestamp, 'local'))
            if len(self.failed_sudo) >= THRESHOLDS['failed_sudo_per_10min']:
                recent = self._count_recent(self.failed_sudo, 600)
                if recent >= THRESHOLDS['failed_sudo_per_10min']:
                    self._alert_sudo_abuse(recent)

    def _alert_brute_force(self, ip: str, count: int):
        title = f"Possible SSH brute force from {ip}"
        desc = f"{count} failed SSH attempts from {ip} in 5 minutes"
        resource = "journalctl:sshd" if self._journal_fallback else f"/var/log/auth.log:{ip}"
        finding_id = self.db.insert_finding(
            "high", "auth", title, desc,
            resource,
            f"{count} failed attempts",
            f"Consider: sudo ufw deny from {ip}"
        )
        base_alert = f"🚨 {finding_id}: SSH brute force from {ip}"
        sentinel = getattr(self, '_sentinel', None)
        if sentinel and hasattr(sentinel, 'enrich_alert'):
            enriched = sentinel.enrich_alert('brute_force', base_alert)
            print(enriched)
        else:
            print(base_alert)

    def _alert_sudo_abuse(self, count: int):
        resource = "journalctl:sudo" if self._journal_fallback else "/var/log/auth.log"
        finding_id = self.db.insert_finding(
            "critical", "auth",
            "Multiple sudo authentication failures",
            f"{count} failed sudo attempts in 10 minutes",
            resource,
            f"{count} failed attempts",
            "Review user activity immediately"
        )
        base_alert = f"🚨 CRITICAL {finding_id}: Sudo abuse detected"
        sentinel = getattr(self, '_sentinel', None)
        if sentinel and hasattr(sentinel, 'enrich_alert'):
            enriched = sentinel.enrich_alert('sudo_abuse', base_alert)
            print(enriched)
        else:
            print(base_alert)


class FilesystemMonitor:
    """Monitors critical files for changes."""
    
    MONITORED = [
        Path.home() / ".hermes/config.yaml",
        Path("/etc/ssh/sshd_config"),
    ]
    
    def __init__(self, db: SecurityDB, sentinel=None):
        self.db = db
        self._sentinel = sentinel
        self.baselines = self._load_baselines()
    
    def _load_baselines(self) -> dict:
        baseline_file = STATE_DIR / "fs_baselines.json"
        if baseline_file.exists():
            return json.loads(baseline_file.read_text())
        return {}
    
    def _save_baselines(self):
        baseline_file = STATE_DIR / "fs_baselines.json"
        baseline_file.write_text(json.dumps(self.baselines, indent=2))
    
    def _hash_file(self, path: Path) -> str:
        import hashlib
        try:
            return hashlib.md5(path.read_bytes()).hexdigest()
        except Exception:
            return ""
    
    def check(self):
        for path in self.MONITORED:
            if not path.exists():
                continue
            
            current_hash = self._hash_file(path)
            path_str = str(path)
            
            if path_str not in self.baselines:
                self.baselines[path_str] = {'hash': current_hash}
                self._save_baselines()
            elif self.baselines[path_str]['hash'] != current_hash:
                self._alert_file_change(path)
                self.baselines[path_str] = {'hash': current_hash}
                self._save_baselines()
    
    def _alert_file_change(self, path: Path):
        finding_id = self.db.insert_finding(
            "high", "config",
            f"Configuration modified: {path.name}",
            f"Monitored file {path} changed",
            str(path), "hash changed",
            "Review changes with git diff or diff"
        )
        
        # Get enriched alert with wiki context
        base_alert = f"🚨 SEC-{finding_id}: File modified {path}"
        
        # If sentinel has context bridge, enrich the alert
        sentinel = getattr(self, '_sentinel', None)
        if sentinel and hasattr(sentinel, 'enrich_alert'):
            enriched = sentinel.enrich_alert('file_change', base_alert)
            print(enriched)
        else:
            print(base_alert)


class Sentinel:
    """Main sentinel orchestrator with Context Bridge integration."""
    
    def __init__(self):
        self.db = SecurityDB()
        self.context_bridge: Optional[AgentContextBridge] = None
        self._init_context_bridge()
        self.monitors = [
            AuthMonitor(self.db, sentinel=self),
            FilesystemMonitor(self.db, sentinel=self),
        ]
        self.running = False
    
    def _init_context_bridge(self):
        """Initialize the Context Bridge for security wiki enrichment."""
        if CONTEXT_BRIDGE_AVAILABLE:
            try:
                self.context_bridge = AgentContextBridge(cache_ttl=300)
                print("🧠 Context Bridge initialized (security wiki integration active)")
            except Exception as e:
                print(f"⚠️ Context Bridge initialization failed: {e}")
                self.context_bridge = None
        else:
            print("ℹ️ Context Bridge not available (running without wiki enrichment)")
    
    def _get_security_context(self, context_type: str) -> Optional[str]:
        """Fetch security wiki context for a specific threat type."""
        if not self.context_bridge:
            return None
        
        query = SECURITY_CONTEXT_QUERIES.get(context_type, 'security monitoring')
        try:
            wiki_context = self.context_bridge.get_context_for_task(
                agent_type='security',
                task=query,
                use_cache=True
            )
            if wiki_context:
                # Format context for inclusion in alerts
                sources = wiki_context.get('sources', [])
                if sources:
                    context_lines = ["\n📚 Relevant Security Wiki Context:"]
                    for i, src in enumerate(sources[:3], 1):
                        title = src.get('title', 'Unknown')
                        summary = src.get('summary', '')[:100]
                        context_lines.append(f"  {i}. {title}")
                        if summary:
                            context_lines.append(f"     {summary}...")
                    return "\n".join(context_lines)
        except Exception as e:
            # Silently fail - context enrichment is non-critical
            pass
        return None
    
    def enrich_alert(self, alert_type: str, base_message: str) -> str:
        """Enrich alert with security wiki context."""
        context = self._get_security_context(alert_type)
        if context:
            return f"{base_message}\n{context}"
        return base_message
    
    def run(self):
        print("🛡️  Sentinel starting...")
        if self.context_bridge:
            print("   ✓ Wiki context enrichment enabled")
        self.running = True
        
        import signal
        def handle_signal(signum, frame):
            print(f"\nReceived signal {signum}, shutting down...")
            self.running = False
        
        signal.signal(signal.SIGTERM, handle_signal)
        signal.signal(signal.SIGINT, handle_signal)
        
        while self.running:
            try:
                for monitor in self.monitors:
                    monitor.check()
                time.sleep(5)
            except Exception as e:
                print(f"Error: {e}")
                time.sleep(5)
        
        print("Sentinel stopped")


if __name__ == "__main__":
    Sentinel().run()