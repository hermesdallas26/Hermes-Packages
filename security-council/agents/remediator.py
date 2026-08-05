#!/usr/bin/env python3
"""
Hermes Security Council - Remediator (Execution Agent)
======================================================

Executes approved SEC-XXX findings with rollback capability.
Triggered manually or by time-box auto-approval.

Integrated with AgentContextBridge for security wiki context enrichment.

Version: 1.2.0
"""

# EXECUTION BOUNDARY RULE:
# - One action at a time. If it fails, STOP. Diagnose. Try ONE alternative.
# - Never call unrelated tools (shopping list, honey-do, clarifying questions)
#   when the goal is ops/security monitoring.


import os
import sys
import json
import sqlite3
import subprocess
import argparse
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple, List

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

DB_PATH = Path.home() / ".hermes/security_council/security.db"
ROLLBACK_DIR = Path.home() / ".hermes/security_council/rollback"
LOCK_TIMEOUT = 3600  # 1 hour

# Security wiki context queries for enrichment
SECURITY_CONTEXT_QUERIES = {
    'package_remediation': 'package security update rollback procedures',
    'permission_remediation': 'file permission security remediation',
    'firewall_remediation': 'firewall rule configuration best practices',
    'rollback_procedures': 'security remediation rollback procedures',
}

ROLLBACK_DIR.mkdir(parents=True, exist_ok=True)


class SecurityDB:
    """Database operations for remediation."""
    
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
    
    def get_finding(self, finding_id: str) -> Optional[dict]:
        """Retrieve finding by ID."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(
                "SELECT * FROM security_findings WHERE finding_id = ?",
                (finding_id,)
            )
            row = cursor.fetchone()
            return dict(row) if row else None
    
    def update_status(self, finding_id: str, status: str, 
                     executed_by: Optional[str] = None,
                     result: Optional[str] = None) -> bool:
        """Update finding status."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("""
                    UPDATE security_findings 
                    SET status = ?, executed_at = ?, executed_by = ?, execution_result = ?
                    WHERE finding_id = ?
                """, (status, datetime.now().isoformat(), executed_by, 
                      result, finding_id))
            return True
        except Exception as e:
            print(f"Database error: {e}")
            return False
    
    def log_remediation(self, finding_id: str, action_type: str,
                       performed_by: str, details: str,
                       stdout: str = "", stderr: str = "", exit_code: int = 0):
        """Log remediation action."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT INTO remediation_log 
                (finding_id, action_type, performed_by, action_details, stdout, stderr, exit_code)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (finding_id, action_type, performed_by, details, stdout, stderr, exit_code))
    
    def get_auto_approval_queue(self) -> List[dict]:
        """Get findings eligible for auto-approval."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("""
                SELECT * FROM auto_approval_queue WHERE is_eligible_now = 1
            """)
            return [dict(row) for row in cursor.fetchall()]
    
    def acquire_lock(self, finding_id: str, purpose: str) -> bool:
        """Acquire execution lock."""
        lock_id = f"remediation:{finding_id}"
        expires = datetime.now().isoformat()
        
        try:
            with sqlite3.connect(self.db_path) as conn:
                # Check if lock exists and not expired
                cursor = conn.execute(
                    "SELECT expires_at FROM council_locks WHERE lock_id = ?",
                    (lock_id,)
                )
                existing = cursor.fetchone()
                
                if existing:
                    return False  # Lock held
                
                # Create lock
                conn.execute("""
                    INSERT INTO council_locks (lock_id, expires_at, acquired_by, purpose)
                    VALUES (?, datetime('now', '+1 hour'), 'remediator', ?)
                """, (lock_id, purpose))
            return True
        except Exception as e:
            print(f"Lock error: {e}")
            return False
    
    def release_lock(self, finding_id: str):
        """Release execution lock."""
        lock_id = f"remediation:{finding_id}"
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM council_locks WHERE lock_id = ?", (lock_id,))


class RollbackManager:
    """Manages rollback command creation and storage."""
    
    def __init__(self):
        self.rollback_dir = ROLLBACK_DIR
    
    def store_rollback(self, finding_id: str, command: str, 
                      package: Optional[str] = None,
                      old_version: Optional[str] = None) -> Path:
        """Store rollback command to file."""
        rollback_file = self.rollback_dir / f"{finding_id}.sh"
        
        script = f"""#!/bin/bash
# Rollback script for {finding_id}
# Created: {datetime.now().isoformat()}
# Package: {package or 'N/A'}
# Old Version: {old_version or 'N/A'}

echo "Rolling back {finding_id}..."
{command}
echo "Rollback complete"
"""
        rollback_file.write_text(script)
        rollback_file.chmod(0o755)
        return rollback_file
    
    def execute_rollback(self, finding_id: str) -> Tuple[bool, str]:
        """Execute rollback script."""
        rollback_file = self.rollback_dir / f"{finding_id}.sh"
        if not rollback_file.exists():
            return False, f"No rollback script found for {finding_id}"
        
        result = subprocess.run(
            ['bash', str(rollback_file)],
            capture_output=True, text=True, timeout=300
        )
        
        return result.returncode == 0, result.stdout + result.stderr


class PackageRemediator:
    """Handles package upgrades."""
    
    def __init__(self, db: SecurityDB, rollback: RollbackManager):
        self.db = db
        self.rollback = rollback
    
    def remediate(self, finding: dict, dry_run: bool = False) -> Tuple[bool, str]:
        """Execute package upgrade."""
        package = finding['affected_resource']
        finding_id = finding['finding_id']
        
        # Get current version
        result = subprocess.run(
            ['dpkg-query', '-W', '-f=${Version}', package],
            capture_output=True, text=True
        )
        old_version = result.stdout.strip() if result.returncode == 0 else "unknown"
        
        # Dry run check
        if dry_run:
            result = subprocess.run(
                ['apt-get', '--dry-run', 'upgrade', package],
                capture_output=True, text=True
            )
            return True, f"Dry run:\n{result.stdout}"
        
        # Create rollback command
        rollback_cmd = f"sudo apt install -y {package}={old_version}"
        rollback_file = self.rollback.store_rollback(
            finding_id, rollback_cmd, package, old_version
        )
        
        # Execute upgrade
        result = subprocess.run(
            ['sudo', 'apt', 'upgrade', '-y', package],
            capture_output=True, text=True, timeout=600
        )
        
        # Log execution
        self.db.log_remediation(
            finding_id, 'executed', 'remediator:package',
            f"apt upgrade {package}",
            result.stdout, result.stderr, result.returncode
        )
        
        if result.returncode != 0:
            return False, f"Upgrade failed:\n{result.stderr}"
        
        # Check if already up to date (apt reports 0 packages upgraded)
        if "0 upgraded, 0 newly installed" in result.stdout:
            return True, f"Already at latest version: {old_version}"
        
        # Verify version changed
        verify_result = subprocess.run(
            ['dpkg-query', '-W', '-f=${Version}', package],
            capture_output=True, text=True
        )
        new_version = verify_result.stdout.strip()
        
        if new_version == old_version:
            # Double-check with apt list
            check_result = subprocess.run(
                ['apt', 'list', '--upgradable', package],
                capture_output=True, text=True
            )
            if package not in check_result.stdout:
                return True, f"Already at latest version: {old_version}"
            return False, "Version unchanged after upgrade"
        
        return True, f"Upgraded: {old_version} → {new_version}"


class PermissionRemediator:
    """Handles permission fixes."""
    
    def __init__(self, db: SecurityDB, rollback: RollbackManager):
        self.db = db
        self.rollback = rollback
    
    def remediate(self, finding: dict, dry_run: bool = False) -> Tuple[bool, str]:
        """Execute permission fix."""
        path = finding['affected_resource']
        finding_id = finding['finding_id']
        
        # Get current permissions
        result = subprocess.run(
            ['stat', '-c', '%a', path],
            capture_output=True, text=True
        )
        old_perms = result.stdout.strip() if result.returncode == 0 else "unknown"
        
        # Parse recommended action
        action = finding['recommended_action']  # e.g., "chmod 700 /path"
        
        # Dry run
        if dry_run:
            return True, f"Would execute: {action}"
        
        # Store rollback
        rollback_cmd = f"chmod {old_perms} {path}"
        self.rollback.store_rollback(finding_id, rollback_cmd)
        
        # Execute
        args = action.split()
        result = subprocess.run(args, capture_output=True, text=True)
        
        self.db.log_remediation(
            finding_id, 'executed', 'remediator:permission',
            action, result.stdout, result.stderr, result.returncode
        )
        
        if result.returncode != 0:
            return False, f"chmod failed:\n{result.stderr}"
        
        # Verify
        verify = subprocess.run(
            ['stat', '-c', '%a', path],
            capture_output=True, text=True
        )
        new_perms = verify.stdout.strip()
        
        return True, f"Permissions: {old_perms} → {new_perms}"


class FirewallRemediator:
    """Handles UFW firewall rules."""
    
    def __init__(self, db: SecurityDB, rollback: RollbackManager):
        self.db = db
        self.rollback = rollback
    
    def remediate(self, finding: dict, dry_run: bool = False) -> Tuple[bool, str]:
        """Execute firewall block."""
        # Parse IP from resource or action
        action = finding['recommended_action']
        finding_id = finding['finding_id']
        
        # Extract IP: "sudo ufw deny from 192.168.1.100"
        match = subprocess.run(
            ['grep', '-oE', '[0-9]+\\.[0-9]+\\.[0-9]+\\.[0-9]+'],
            input=action, capture_output=True, text=True
        )
        ip = match.stdout.strip() if match.returncode == 0 else "unknown"
        
        if dry_run:
            return True, f"Would block IP: {ip}"
        
        # Store rollback
        rollback_cmd = f"sudo ufw delete deny from {ip}"
        self.rollback.store_rollback(finding_id, rollback_cmd, None, None)
        
        # Execute
        result = subprocess.run(
            action.split(),
            capture_output=True, text=True
        )
        
        self.db.log_remediation(
            finding_id, 'executed', 'remediator:firewall',
            action, result.stdout, result.stderr, result.returncode
        )
        
        return result.returncode == 0, result.stdout or result.stderr


class Remediator:
    """Main remediator orchestrator with Context Bridge integration."""
    
    def __init__(self):
        self.db = SecurityDB()
        self.rollback = RollbackManager()
        self.remediators = {
            'package': PackageRemediator(self.db, self.rollback),
            'permission': PermissionRemediator(self.db, self.rollback),
            'config': None,  # Manual only
            'network': FirewallRemediator(self.db, self.rollback),
            'auth': FirewallRemediator(self.db, self.rollback),
            'system': None,  # Manual only
        }
        self.context_bridge: Optional[AgentContextBridge] = None
        self._init_context_bridge()
    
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
    
    def _get_remediation_context(self, category: str) -> Optional[str]:
        """Fetch security wiki context for remediation guidance."""
        if not self.context_bridge:
            return None
        
        query_map = {
            'package': SECURITY_CONTEXT_QUERIES['package_remediation'],
            'permission': SECURITY_CONTEXT_QUERIES['permission_remediation'],
            'network': SECURITY_CONTEXT_QUERIES['firewall_remediation'],
            'auth': SECURITY_CONTEXT_QUERIES['firewall_remediation'],
        }
        
        query = query_map.get(category, SECURITY_CONTEXT_QUERIES['rollback_procedures'])
        try:
            wiki_context = self.context_bridge.get_context_for_task(
                agent_type='security',
                task=query,
                use_cache=True
            )
            if wiki_context:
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
        except Exception:
            pass
        return None
    
    def remediate(self, finding_id: str, dry_run: bool = False) -> bool:
        """Execute remediation for a finding with wiki context enrichment."""
        finding = self.db.get_finding(finding_id)
        if not finding:
            print(f"❌ Finding {finding_id} not found")
            return False
        
        if finding['status'] not in ['open', 'acknowledged']:
            print(f"⚠️  Finding {finding_id} status is '{finding['status']}', cannot remediate")
            return False
        
        category = finding['category']
        remediator = self.remediators.get(category)
        
        if remediator is None:
            print(f"⚠️  Category '{category}' requires manual remediation")
            return False
        
        # Enrich with wiki context before remediation
        wiki_context = self._get_remediation_context(category)
        if wiki_context:
            print(wiki_context)
        
        # Acquire lock
        if not self.db.acquire_lock(finding_id, f"{category} remediation"):
            print(f"⚠️  Cannot acquire lock for {finding_id} - already being processed?")
            return False
        
        try:
            print(f"🔧 Remediating {finding_id} ({category})...")
            
            # Update status
            self.db.update_status(finding_id, 'remediating', 'remediator')
            
            # Execute
            success, message = remediator.remediate(finding, dry_run)
            
            if dry_run:
                print(f"📋 Dry run result:\n{message}")
                self.db.update_status(finding_id, 'open')  # Revert status
                return True
            
            if success:
                self.db.update_status(finding_id, 'resolved', 'remediator', message)
                self.db.log_remediation(
                    finding_id, 'verified', 'remediator',
                    f"Remediation verified: {message}"
                )
                print(f"✅ {finding_id} resolved:\n{message}")
                return True
            else:
                # Attempt rollback
                print(f"❌ Remediation failed: {message}")
                print("🔄 Attempting rollback...")
                
                rollback_ok, rollback_msg = self.rollback.execute_rollback(finding_id)
                self.db.update_status(
                    finding_id, 
                    'rollback_executed' if rollback_ok else 'failed',
                    'remediator',
                    f"Failed: {message}. Rollback: {rollback_msg}"
                )
                
                if rollback_ok:
                    print(f"✅ Rollback successful")
                else:
                    print(f"❌ Rollback failed: {rollback_msg}")
                
                return False
        
        finally:
            self.db.release_lock(finding_id)
    
    def process_auto_queue(self, dry_run: bool = False) -> int:
        """Process auto-approval queue."""
        findings = self.db.get_auto_approval_queue()
        
        if not findings:
            print("No findings eligible for auto-approval")
            return 0
        
        count = 0
        for finding in findings:
            finding_id = finding['finding_id']
            print(f"🤖 Auto-approving {finding_id}...")
            
            if not dry_run:
                # Log approval (time_box_hours not in view, use generic message)
                self.db.log_remediation(
                    finding_id, 'approved', 'system:auto-timebox',
                    f"Auto-approved after time-box expired"
                )
            
            if self.remediate(finding_id, dry_run):
                count += 1
        
        return count


def main():
    parser = argparse.ArgumentParser(description='Security Council Remediator')
    parser.add_argument('--finding', '-f', help='Specific finding to remediate (e.g., SEC-001)')
    parser.add_argument('--auto-queue', action='store_true', help='Process auto-approval queue')
    parser.add_argument('--dry-run', '-n', action='store_true', help='Show what would be done')
    
    args = parser.parse_args()
    
    remediator = Remediator()
    
    if args.finding:
        success = remediator.remediate(args.finding, args.dry_run)
        sys.exit(0 if success else 1)
    
    elif args.auto_queue:
        count = remediator.process_auto_queue(args.dry_run)
        print(f"\nProcessed {count} auto-approved findings")
        sys.exit(0)
    
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()