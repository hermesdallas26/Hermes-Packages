#!/usr/bin/env python3
"""
Hermes Security Council - Daily Auditor
=====================================

Daily security scanner that detects vulnerabilities, configuration drift,
and policy violations. Designed for portable deployment.

Integrated with AgentContextBridge for security wiki context enrichment.

Governance: Monarch model with 8-hour time-box for low-risk auto-approval.
Output: SEC-XXX tagged findings with SQLite persistence and Markdown reporting.

Version: 1.2.0
"""

# EXECUTION BOUNDARY RULE:
# - One action at a time. If it fails, STOP. Diagnose. Try ONE alternative.
# - Never call unrelated tools (shopping list, honey-do, clarifying questions)
#   when the goal is ops/security monitoring.


import os
import sys
import json
import hashlib
import subprocess
import sqlite3
import re
from datetime import datetime, timedelta
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Optional, List, Dict, Any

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
DB_PATH = Path.home() / ".hermes" / "security_council" / "security.db"
BASELINES_DIR = Path.home() / ".hermes" / "security_council" / "baselines"
LOGS_DIR = Path.home() / ".hermes" / "security_council" / "logs"
FINDINGS_DIR = Path.home() / ".hermes" / "security_council" / "findings"

# Security wiki context queries for enrichment
SECURITY_CONTEXT_QUERIES = {
    'package_scan': 'vulnerable package security updates best practices',
    'config_scan': 'configuration drift security hardening',
    'permission_scan': 'file permission security violations',
    'vulnerability_assessment': 'security vulnerability assessment methodology',
    'baseline_monitoring': 'security baseline monitoring configuration',
}

# Ensure directories exist
for dir_path in [BASELINES_DIR, LOGS_DIR, FINDINGS_DIR]:
    dir_path.mkdir(parents=True, exist_ok=True)


@dataclass
class SecurityFinding:
    """Represents a single security finding."""
    finding_id: str
    severity: str  # critical, high, medium, low, info
    category: str  # package, config, permission, network, auth, system
    title: str
    description: str
    affected_resource: str
    current_state: str
    recommended_action: str
    cve_id: Optional[str] = None
    cvss_score: Optional[float] = None
    auto_approvable: bool = False
    time_box_hours: int = 0
    agent_source: str = "auditor"
    detection_method: str = "scan"
    tags: Optional[List[str]] = None
    
    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data['tags'] = json.dumps(self.tags) if self.tags else '[]'
        return data


class SecurityDatabase:
    """Manages the security findings database."""
    
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
    
    def _init_db(self):
        """Initialize database with schema."""
        schema_path = Path(__file__).parent / "schema.sql"
        if schema_path.exists():
            with open(schema_path) as f:
                schema = f.read()
            
        with sqlite3.connect(self.db_path) as conn:
            conn.executescript(schema)
    
    def get_next_finding_id(self) -> str:
        """Generate next SEC-XXX identifier."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                "SELECT COUNT(*) FROM security_findings"
            )
            count = cursor.fetchone()[0]
            return f"SEC-{count + 1:03d}"
    
    def insert_finding(self, finding: SecurityFinding) -> str:
        """Insert a finding and return its ID."""
        finding.finding_id = self.get_next_finding_id() if finding.finding_id == "AUTO" else finding.finding_id
        
        # Serialize tags to JSON
        tags_json = json.dumps(finding.tags) if finding.tags else '[]'
        
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT INTO security_findings (
                    finding_id, severity, category, title, description,
                    affected_resource, current_state, recommended_action,
                    cve_id, cvss_score, auto_approvable, time_box_hours,
                    agent_source, detection_method, tags, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open')
            """, (
                finding.finding_id, finding.severity, finding.category,
                finding.title, finding.description, finding.affected_resource,
                finding.current_state, finding.recommended_action,
                finding.cve_id, finding.cvss_score, finding.auto_approvable,
                finding.time_box_hours, finding.agent_source,
                finding.detection_method, tags_json
            ))
        
        return finding.finding_id
    
    def finding_exists(self, resource: str, category: str, title_pattern: str) -> bool:
        """Check if a similar finding already exists and is open."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("""
                SELECT COUNT(*) FROM security_findings
                WHERE affected_resource = ? AND category = ?
                AND title LIKE ? AND status = 'open'
            """, (resource, category, f"%{title_pattern}%"))
            return cursor.fetchone()[0] > 0

    def reconcile_stale_package_findings(self) -> int:
        """
        Auto-close Package-outdated findings where the installed version
        now meets or exceeds the target version.
        
        Handles two formats:
        1. "Package X is outdated" — single-package findings
        2. "X: Security-related packages need updates" / "Packages requiring update: ..."
           — consolidated findings listing multiple packages
        
        Resolves findings that were fixed by unattended-upgrades or other
        external processes without the Auditor's knowledge.
        Returns the number of findings resolved.
        """
        import re as _re
        import subprocess as _sp

        conn = sqlite3.connect(self.db_path)
        
        # --- Format 1: Individual "Package X is outdated" findings ---
        cur = conn.execute("""
            SELECT id, description, affected_resource
            FROM security_findings
            WHERE status = 'open'
              AND title LIKE 'Package % outdated'
        """)

        resolved = 0
        for fid, desc, resource in cur.fetchall():
            m = _re.search(r'from (\S+) to (\S+)', desc)
            if not m:
                continue
            pkg = resource
            target_ver = m.group(2)

            if self._package_at_or_above(pkg, target_ver):
                conn.execute("""
                    UPDATE security_findings
                    SET status = 'resolved',
                        resolved_at = CURRENT_TIMESTAMP,
                        resolution_notes = 'Package already at/exceeds target version — resolved by unattended-upgrades',
                        verified_by = 'auditor-reconciliation'
                    WHERE id = ?
                """, (fid,))
                resolved += 1

        # --- Format 2: Consolidated "Packages requiring update: pkg1, pkg2, ..." ---
        cur2 = conn.execute("""
            SELECT id, description
            FROM security_findings
            WHERE status = 'open'
              AND title LIKE '%Packages requiring update%'
        """)

        for fid, desc in cur2.fetchall():
            m = _re.search(r'Packages requiring update:\s*(.*)', desc)
            if not m:
                continue
            pkgs_str = m.group(1)
            # Extract package names (strip architecture suffixes like :arm64)
            pkgs = _re.findall(r'(\S[\w.+-]*?)(?::\w+)?(?:\s*,\s*|$)', pkgs_str)
            if not pkgs:
                continue

            all_current = True
            for pkg in pkgs:
                # Get installed version to check against
                result = _sp.run(
                    ["dpkg-query", "-W", "-f", "${Version}", pkg],
                    capture_output=True, text=True
                )
                if result.returncode != 0:
                    all_current = False
                    break

                # Check if apt still thinks this package is upgradable
                apt_result = _sp.run(
                    ["apt-get", "--just-print", "upgrade", pkg],
                    capture_output=True, text=True
                )
                # If "0 upgraded" or package not in upgrade list, it's current
                if pkg in apt_result.stdout and "upgraded" not in apt_result.stdout.split(pkg)[0]:
                    # Check more carefully: 0 upgraded, 0 newly installed means current
                    if "0 upgraded" in apt_result.stdout:
                        continue  # all good
                    all_current = False
                    break

            if all_current:
                conn.execute("""
                    UPDATE security_findings
                    SET status = 'resolved',
                        resolved_at = CURRENT_TIMESTAMP,
                        resolution_notes = 'All listed packages now current — verified by auditor-reconciliation',
                        verified_by = 'auditor-reconciliation'
                    WHERE id = ?
                """, (fid,))
                resolved += 1

        conn.commit()
        conn.close()
        return resolved

    @staticmethod
    def _package_at_or_above(pkg: str, target_ver: str) -> bool:
        """Check if installed package version >= target version."""
        import subprocess as _sp
        
        result = _sp.run(
            ["dpkg-query", "-W", "-f", "${Version}", pkg],
            capture_output=True, text=True
        )
        if result.returncode != 0:
            return False
        current = result.stdout.strip()
        
        compare = _sp.run(
            ["dpkg", "--compare-versions", current, "ge", target_ver],
            capture_output=True
        )
        return compare.returncode == 0


class PackageScanner:
    """Scans for outdated/vulnerable packages."""
    
    SEVERITY_MAP = {
        'critical': ['openssh', 'openssl', 'sudo', 'linux-image', 'systemd'],
        'high': ['chromium', 'firefox', 'curl', 'wget', 'python3'],
        'medium': ['vim', 'nano', 'git', 'nginx', 'apache2'],
        'low': []  # Everything else
    }
    
    def __init__(self, db: SecurityDatabase):
        self.db = db
        self.findings = []
    
    def get_severity(self, package_name: str) -> str:
        """Determine severity based on package criticality."""
        pkg_lower = package_name.lower()
        for sev, pkgs in self.SEVERITY_MAP.items():
            if any(p in pkg_lower for p in pkgs):
                return sev
        return 'low'
    
    def is_auto_approvable(self, package_name: str, severity: str) -> tuple[bool, int]:
        """Determine if package update can be auto-approved and time-box."""
        if severity in ['critical', 'high']:
            return False, 0
        elif severity == 'medium':
            return False, 4  # 4 hour window for approval
        else:
            return True, 8   # 8 hour time-box for low
    
    def scan(self) -> List[SecurityFinding]:
        """Scan for upgradable packages."""
        try:
            result = subprocess.run(
                ['apt', 'list', '--upgradable'],
                capture_output=True, text=True, timeout=60
            )
            
            findings = []
            for line in result.stdout.split('\n'):
                if 'upgradable from:' not in line:
                    continue
                
                # Parse package info
                match = re.match(r'^(\S+)/\S+ (\S+) \S+ \[upgradable from: ([^\]]+)\]', line)
                if not match:
                    continue
                
                pkg_name = match.group(1)
                new_version = match.group(2)
                old_version = match.group(3)
                
                # Check if already reported
                if self.db.finding_exists(pkg_name, 'package', 'outdated'):
                    continue
                
                severity = self.get_severity(pkg_name)
                auto_approve, time_box = self.is_auto_approvable(pkg_name, severity)
                
                finding = SecurityFinding(
                    finding_id="AUTO",
                    severity=severity,
                    category="package",
                    title=f"Package {pkg_name} is outdated",
                    description=f"{pkg_name} can be upgraded from {old_version} to {new_version}",
                    affected_resource=pkg_name,
                    current_state=f"version {old_version}",
                    recommended_action=f"sudo apt upgrade {pkg_name}",
                    auto_approvable=auto_approve,
                    time_box_hours=time_box,
                    tags=['package', 'update', severity]
                )
                
                finding_id = self.db.insert_finding(finding)
                finding.finding_id = finding_id
                findings.append(finding)
            
            return findings
            
        except subprocess.TimeoutExpired:
            print("⚠️ Package scan timed out")
            return []
        except Exception as e:
            print(f"⚠️ Package scan error: {e}")
            return []


class ConfigScanner:
    """Scans for configuration drift in critical files."""
    
    MONITORED_FILES = [
        ('/etc/ssh/sshd_config', 644, 'root:root'),
        ('/etc/sudoers', 440, 'root:root'),
        ('/etc/ufw/ufw.conf', 644, 'root:root'),
    ]
    
    GLOB_PATTERNS = [
        ('/etc/ssh/sshd_config.d/*.conf', 644, 'root:root'),
        ('/etc/sudoers.d/*', 440, 'root:root'),
        ('/etc/audit/rules.d/*.rules', 640, 'root:root'),
    ]
    
    def __init__(self, db: SecurityDatabase):
        self.db = db
    
    def get_file_hash(self, path: Path) -> str:
        """Calculate SHA256 hash of file contents."""
        try:
            return hashlib.sha256(path.read_bytes()).hexdigest()
        except Exception:
            return ""
    
    def get_permissions(self, path: Path) -> tuple[str, str]:
        """Get file permissions and owner."""
        try:
            stat = path.stat()
            perms = oct(stat.st_mode)[-3:]
            
            import pwd, grp
            owner = pwd.getpwuid(stat.st_uid).pw_name
            group = grp.getgrgid(stat.st_gid).gr_name
            
            return perms, f"{owner}:{group}"
        except Exception:
            return "", ""
    
    def scan(self) -> List[SecurityFinding]:
        """Scan for configuration drift."""
        findings = []
        
        # Check individual files
        for file_path, expected_perms, expected_owner in self.MONITORED_FILES:
            path = Path(file_path)
            if not path.exists():
                continue
            
            current_hash = self.get_file_hash(path)
            current_perms, current_owner = self.get_permissions(path)
            
            # Load baseline if exists
            baseline_path = BASELINES_DIR / f"{path.name}.baseline.json"
            if baseline_path.exists():
                with open(baseline_path) as f:
                    baseline = json.load(f)
                
                if baseline.get('hash') != current_hash:
                    # Config drift detected
                    if self.db.finding_exists(str(path), 'config', 'drift'):
                        continue
                    
                    finding = SecurityFinding(
                        finding_id="AUTO",
                        severity="high",
                        category="config",
                        title=f"Configuration drift in {path.name}",
                        description=f"File {path} has changed from baseline",
                        affected_resource=str(path),
                        current_state=f"hash: {current_hash[:16]}...",
                        recommended_action="Review changes and update baseline if authorized",
                        auto_approvable=False,
                        time_box_hours=0,
                        tags=['config', 'drift', 'unauthorized-change']
                    )
                    
                    finding_id = self.db.insert_finding(finding)
                    finding.finding_id = finding_id
                    findings.append(finding)
            else:
                # Create baseline
                baseline = {
                    'path': str(path),
                    'hash': current_hash,
                    'permissions': current_perms,
                    'owner': current_owner,
                    'created_at': datetime.now().isoformat()
                }
                with open(baseline_path, 'w') as f:
                    json.dump(baseline, f, indent=2)
        
        return findings


class PermissionScanner:
    """Scans for file permission violations."""
    
    PERMISSION_RULES = [
        (Path.home() / ".hermes", 0o700, None, "critical"),
        (Path.home() / ".hermes" / "state.db", 0o600, None, "critical"),
        (Path.home() / ".ssh", 0o700, None, "high"),
        (Path.home() / ".ssh" / "authorized_keys", 0o600, None, "high"),
        (Path("/etc/ssh"), 0o755, "root:root", "high"),
        (Path("/etc/sudoers.d"), 0o755, "root:root", "medium"),
    ]
    
    def __init__(self, db: SecurityDatabase):
        self.db = db
    
    def check_permissions(self, path: Path, expected_mode: int, expected_owner: Optional[str]) -> Optional[SecurityFinding]:
        """Check if file/directory has correct permissions."""
        if not path.exists():
            return None
        
        try:
            stat = path.stat()
            actual_mode = stat.st_mode & 0o777
            
            if actual_mode != expected_mode:
                expected_str = oct(expected_mode)[-3:]
                actual_str = oct(actual_mode)[-3:]
                
                return SecurityFinding(
                    finding_id="AUTO",
                    severity=self._get_severity_for_path(path),
                    category="permission",
                    title=f"Incorrect permissions on {path.name}",
                    description=f"{path} has permissions {actual_str}, expected {expected_str}",
                    affected_resource=str(path),
                    current_state=f"permissions {actual_str}",
                    recommended_action=f"chmod {expected_str} {path}",
                    auto_approvable=True,
                    time_box_hours=8,
                    tags=['permission', 'security']
                )
        except Exception:
            pass
        
        return None
    
    def _get_severity_for_path(self, path: Path) -> str:
        """Determine severity based on path sensitivity."""
        path_str = str(path)
        if 'hermes' in path_str and 'state.db' in path_str:
            return 'critical'
        elif '.ssh' in path_str or 'hermes' in path_str:
            return 'high'
        return 'medium'
    
    def scan(self) -> List[SecurityFinding]:
        """Scan for permission violations."""
        findings = []
        
        for path, expected_mode, expected_owner, severity in self.PERMISSION_RULES:
            finding = self.check_permissions(path, expected_mode, expected_owner)
            if finding:
                if self.db.finding_exists(str(path), 'permission', 'permissions'):
                    continue
                
                finding_id = self.db.insert_finding(finding)
                finding.finding_id = finding_id
                findings.append(finding)
        
        return findings


class AuditorReport:
    """Generates audit reports in standardized format."""
    
    def __init__(self, findings: List[SecurityFinding]):
        self.findings = findings
    
    def to_telegram(self) -> str:
        """Generate Telegram-formatted summary."""
        if not self.findings:
            return "✅ **Security Audit Complete**\n\nNo findings detected."
        
        lines = ["⚠️ **Security Audit Findings**\n"]
        
        for finding in self.findings:
            auto_msg = f" (Auto-approve in {finding.time_box_hours}h)" if finding.auto_approvable else ""
            lines.append(
                f"⚠️ **{finding.finding_id}** - {finding.severity.upper()}{auto_msg}\n"
                f"*Category:* {finding.category}\n"
                f"*Issue:* {finding.title}\n"
                f"*Resource:* `{finding.affected_resource}`\n"
                f"*Action:* {finding.recommended_action}\n"
            )
        
        lines.append(f"\nTotal findings: {len(self.findings)}")
        return "\n".join(lines)
    
    def to_markdown(self) -> str:
        """Generate detailed Markdown report."""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        lines = [
            f"# Security Audit Report - {timestamp}",
            "",
            "## Summary",
            "",
            f"- **Scan Date:** {timestamp}",
            f"- **Total Findings:** {len(self.findings)}",
            f"- **Critical:** {sum(1 for f in self.findings if f.severity == 'critical')}",
            f"- **High:** {sum(1 for f in self.findings if f.severity == 'high')}",
            f"- **Medium:** {sum(1 for f in self.findings if f.severity == 'medium')}",
            f"- **Low:** {sum(1 for f in self.findings if f.severity == 'low')}",
            "",
            "## Findings",
            "",
        ]
        
        for finding in self.findings:
            lines.extend([
                f"### {finding.finding_id} - {finding.title}",
                "",
                f"- **Severity:** {finding.severity.upper()}",
                f"- **Category:** {finding.category}",
                f"- **Detected:** {timestamp}",
                f"- **Status:** Open",
                "",
                f"**Description:** {finding.description}",
                "",
                f"**Current State:** {finding.current_state}",
                "",
                f"**Recommended Action:** {finding.recommended_action}",
                "",
            ])
            
            if finding.auto_approvable:
                lines.append(f"**Auto-Approval:** Eligible after {finding.time_box_hours} hours")
                lines.append("")
            
            lines.append("---")
            lines.append("")
        
        return "\n".join(lines)
    
    def save_markdown(self, filename: Optional[str] = None) -> Path:
        """Save Markdown report to file."""
        if filename is None:
            filename = f"audit_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
        
        filepath = FINDINGS_DIR / filename
        filepath.write_text(self.to_markdown())
        return filepath


def main():
    """Main entry point with Context Bridge integration."""
    print("=" * 60)
    print("Hermes Security Council - Daily Auditor")
    print("=" * 60)
    print(f"Started: {datetime.now().isoformat()}")
    
    # Initialize Context Bridge for security wiki enrichment
    context_bridge = None
    if CONTEXT_BRIDGE_AVAILABLE:
        try:
            context_bridge = AgentContextBridge(cache_ttl=300)
            print("🧠 Context Bridge initialized (security wiki integration active)")
        except Exception as e:
            print(f"⚠️ Context Bridge initialization failed: {e}")
    else:
        print("ℹ️ Context Bridge not available (running without wiki enrichment)")
    print()
    
    # Initialize database
    db = SecurityDatabase()
    
    # Reconcile stale package findings (resolved by unattended-upgrades)
    print("0. Reconciling stale package findings...")
    stale_resolved = db.reconcile_stale_package_findings()
    if stale_resolved > 0:
        print(f"   ✅ Closed {stale_resolved} stale package-outdated findings")
    else:
        print("   No stale package findings to reconcile")
    print()
    
    # Run scanners
    all_findings = []
    
    print("1. Scanning packages...")
    scanner = PackageScanner(db)
    findings = scanner.scan()
    all_findings.extend(findings)
    print(f"   Found {len(findings)} package issues")
    
    # Enrich with wiki context if available
    if context_bridge and findings:
        try:
            wiki_context = context_bridge.get_context_for_task(
                agent_type='security',
                task=SECURITY_CONTEXT_QUERIES['package_scan'],
                use_cache=True
            )
            if wiki_context and wiki_context.get('sources'):
                print(f"   📚 Wiki context: {len(wiki_context['sources'])} sources on package security")
        except Exception:
            pass
    
    print("2. Scanning configurations...")
    scanner = ConfigScanner(db)
    findings = scanner.scan()
    all_findings.extend(findings)
    print(f"   Found {len(findings)} config drift issues")
    
    # Enrich with wiki context if available
    if context_bridge and findings:
        try:
            wiki_context = context_bridge.get_context_for_task(
                agent_type='security',
                task=SECURITY_CONTEXT_QUERIES['config_scan'],
                use_cache=True
            )
            if wiki_context and wiki_context.get('sources'):
                print(f"   📚 Wiki context: {len(wiki_context['sources'])} sources on config hardening")
        except Exception:
            pass
    
    print("3. Scanning permissions...")
    scanner = PermissionScanner(db)
    findings = scanner.scan()
    all_findings.extend(findings)
    print(f"   Found {len(findings)} permission issues")
    
    # Enrich with wiki context if available
    if context_bridge and findings:
        try:
            wiki_context = context_bridge.get_context_for_task(
                agent_type='security',
                task=SECURITY_CONTEXT_QUERIES['permission_scan'],
                use_cache=True
            )
            if wiki_context and wiki_context.get('sources'):
                print(f"   📚 Wiki context: {len(wiki_context['sources'])} sources on permission security")
        except Exception:
            pass
    
    # Generate reports
    report = AuditorReport(all_findings)
    
    # Save markdown report
    md_path = report.save_markdown()
    print(f"\n✓ Markdown report saved: {md_path}")
    
    # Telegram notification
    telegram_msg = report.to_telegram()
    print(f"\n{telegram_msg}")
    
    # Exit code based on findings
    critical_count = sum(1 for f in all_findings if f.severity == 'critical')
    if critical_count > 0:
        print(f"\n⚠️  {critical_count} CRITICAL findings require immediate attention!")
        return 1
    elif all_findings:
        return 1
    else:
        print("\n✅ Audit completed with no findings")
        return 0


if __name__ == "__main__":
    sys.exit(main())