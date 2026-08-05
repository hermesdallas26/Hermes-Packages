#!/usr/bin/env python3
"""
Hermes Security Council - Archivist (Metrics & Reporting)
==========================================================

Generates periodic reports, tracks metrics for optimization,
and maintains compliance documentation.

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
import argparse
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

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
REPORTS_DIR = Path.home() / ".hermes/security_council/reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

# Security wiki context queries for enrichment
SECURITY_CONTEXT_QUERIES = {
    'metrics_analysis': 'security metrics analysis reporting best practices',
    'compliance_reporting': 'security compliance reporting frameworks',
    'trend_analysis': 'security incident trend analysis',
}


class SecurityDB:
    """Database operations for reporting."""
    
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
    
    def get_metrics(self, days: int = 7) -> Dict:
        """Get security metrics for period."""
        with sqlite3.connect(self.db_path) as conn:
            # Total findings
            cursor = conn.execute(
                "SELECT COUNT(*) FROM security_findings WHERE detected_at >= datetime('now', '-{} days')".format(days)
            )
            total = cursor.fetchone()[0]
            
            # By severity
            cursor = conn.execute(
                """SELECT severity, COUNT(*) FROM security_findings 
                   WHERE detected_at >= datetime('now', '-{} days')
                   GROUP BY severity""".format(days)
            )
            by_severity = {row[0]: row[1] for row in cursor.fetchall()}
            
            # By category
            cursor = conn.execute(
                """SELECT category, COUNT(*) FROM security_findings 
                   WHERE detected_at >= datetime('now', '-{} days')
                   GROUP BY category""".format(days)
            )
            by_category = {row[0]: row[1] for row in cursor.fetchall()}
            
            # Resolution stats
            cursor = conn.execute(
                """SELECT status, COUNT(*) FROM security_findings 
                   WHERE detected_at >= datetime('now', '-{} days')
                   GROUP BY status""".format(days)
            )
            by_status = {row[0]: row[1] for row in cursor.fetchall()}
            
            # Avg resolution time
            cursor = conn.execute(
                """SELECT AVG(julianday(resolved_at) - julianday(detected_at)) * 24
                   FROM security_findings 
                   WHERE status = 'resolved' 
                   AND detected_at >= datetime('now', '-{} days')""".format(days)
            )
            avg_resolution = cursor.fetchone()[0] or 0
            
            # Auto-resolved count
            cursor = conn.execute(
                """SELECT COUNT(*) FROM security_findings 
                   WHERE approved_by = 'auto-timebox'
                   AND detected_at >= datetime('now', '-{} days')""".format(days)
            )
            auto_resolved = cursor.fetchone()[0]
            
            return {
                'period_days': days,
                'total_findings': total,
                'by_severity': by_severity,
                'by_category': by_category,
                'by_status': by_status,
                'avg_resolution_hours': round(avg_resolution, 2),
                'auto_resolved': auto_resolved,
                'user_resolved': by_status.get('resolved', 0) - auto_resolved,
            }
    
    def get_open_findings(self) -> List[Dict]:
        """Get all open findings."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(
                """SELECT * FROM security_findings 
                   WHERE status = 'open'
                   ORDER BY 
                       CASE severity 
                           WHEN 'critical' THEN 1
                           WHEN 'high' THEN 2
                           WHEN 'medium' THEN 3
                           ELSE 4
                       END,
                       detected_at ASC"""
            )
            return [dict(row) for row in cursor.fetchall()]
    
    def get_recent_remediations(self, limit: int = 10) -> List[Dict]:
        """Get recent remediation actions."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(
                """SELECT l.*, f.severity, f.title 
                   FROM remediation_log l
                   JOIN security_findings f ON l.finding_id = f.finding_id
                   ORDER BY l.action_timestamp DESC
                   LIMIT ?""",
                (limit,)
            )
            return [dict(row) for row in cursor.fetchall()]
    
    def update_daily_metrics(self):
        """Update daily metrics table."""
        today = datetime.now().date().isoformat()
        
        metrics = self.get_metrics(days=1)
        
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT OR REPLACE INTO security_metrics (
                    metric_date, total_findings, critical_count, high_count,
                    medium_count, low_count, auto_resolved, user_resolved,
                    avg_time_to_resolution, findings_by_category
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                today,
                metrics['total_findings'],
                metrics['by_severity'].get('critical', 0),
                metrics['by_severity'].get('high', 0),
                metrics['by_severity'].get('medium', 0),
                metrics['by_severity'].get('low', 0),
                metrics['auto_resolved'],
                metrics['user_resolved'],
                metrics['avg_resolution_hours'],
                json.dumps(metrics['by_category'])
            ))


class ReportGenerator:
    """Generates various report formats."""
    
    def __init__(self, db: SecurityDB, reports_dir: Path = REPORTS_DIR):
        self.db = db
        self.reports_dir = reports_dir
    
    def generate_daily_digest(self) -> str:
        """Generate daily digest for Telegram."""
        metrics = self.db.get_metrics(days=1)
        open_findings = self.db.get_open_findings()
        recent = self.db.get_recent_remediations(5)
        
        lines = [
            "📊 **Security Council - Daily Digest**",
            f"📅 {datetime.now().strftime('%Y-%m-%d')}",
            "",
            f"**New Findings:** {metrics['total_findings']}",
            f"  🔴 Critical: {metrics['by_severity'].get('critical', 0)}",
            f"  🟠 High: {metrics['by_severity'].get('high', 0)}",
            f"  🟡 Medium: {metrics['by_severity'].get('medium', 0)}",
            f"  🟢 Low: {metrics['by_severity'].get('low', 0)}",
            "",
            f"**Open Findings:** {len(open_findings)}",
        ]
        
        if open_findings:
            lines.append("")
            for f in open_findings[:5]:
                auto_msg = f" (auto in {f['time_box_hours']}h)" if f.get('auto_approvable') else ""
                lines.append(f"⚠️ **{f['finding_id']}** - {f['severity'].upper()}{auto_msg}")
                lines.append(f"  {f['title'][:60]}...")
        
        if recent:
            lines.append("")
            lines.append("**Recent Activity:**")
            for r in recent[:3]:
                action_emoji = "✅" if r['action_type'] == 'executed' else "👤"
                lines.append(f"{action_emoji} {r['finding_id']}: {r['action_type']}")
        
        return "\n".join(lines)
    
    def generate_weekly_report(self) -> Path:
        """Generate comprehensive weekly report."""
        metrics = self.db.get_metrics(days=7)
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"weekly_report_{timestamp}.md"
        filepath = self.reports_dir / filename
        
        lines = [
            f"# Security Council Weekly Report",
            f"",
            f"**Period:** Last 7 days",
            f"**Generated:** {datetime.now().isoformat()}",
            f"",
            f"## Executive Summary",
            f"",
            f"| Metric | Value |",
            f"|--------|-------|",
            f"| Total Findings | {metrics['total_findings']} |",
            f"| Critical | {metrics['by_severity'].get('critical', 0)} |",
            f"| High | {metrics['by_severity'].get('high', 0)} |",
            f"| Medium | {metrics['by_severity'].get('medium', 0)} |",
            f"| Low | {metrics['by_severity'].get('low', 0)} |",
            f"| Auto-Resolved | {metrics['auto_resolved']} |",
            f"| User-Resolved | {metrics['user_resolved']} |",
            f"| Avg Resolution Time | {metrics['avg_resolution_hours']} hours |",
            f"",
            f"## Findings by Category",
            f"",
        ]
        
        for cat, count in sorted(metrics['by_category'].items(), key=lambda x: -x[1]):
            lines.append(f"- **{cat}:** {count}")
        
        lines.extend([
            "",
            "## Status Breakdown",
            "",
        ])
        
        for status, count in sorted(metrics['by_status'].items(), key=lambda x: -x[1]):
            lines.append(f"- **{status}:** {count}")
        
        lines.extend([
            "",
            "## Recommendations",
            "",
            "Based on this week's data:",
            "",
        ])
        
        # Generate recommendations
        if metrics['by_severity'].get('critical', 0) > 0:
            lines.append("- **Action Required:** Critical findings detected. Review immediately.")
        
        avg_time = metrics['avg_resolution_hours']
        if avg_time > 48:
            lines.append(f"- **Optimization:** Average resolution time ({avg_time}h) exceeds 48 hours. Consider lowering time-box thresholds.")
        
        auto_rate = metrics['auto_resolved'] / max(metrics['total_findings'], 1)
        if auto_rate > 0.5:
            lines.append(f"- **Efficiency:** {auto_rate:.0%} auto-resolution rate is healthy.")
        
        lines.append("")
        lines.append("---")
        lines.append(f"*Report generated by Security Council Archivist*")
        
        filepath.write_text("\n".join(lines))
        return filepath
    
    def generate_compliance_report(self) -> Path:
        """Generate compliance-focused report."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"compliance_report_{timestamp}.md"
        filepath = self.reports_dir / filename
        
        all_findings = self.db.get_open_findings()
        
        lines = [
            f"# Security Compliance Report",
            f"",
            f"**Generated:** {datetime.now().isoformat()}",
            f"**Scope:** Hermes Security Council Findings",
            f"",
            f"## Current Open Findings",
            f"",
            f"**Total Open:** {len(all_findings)}",
            f"",
        ]
        
        for severity in ['critical', 'high', 'medium', 'low']:
            sev_findings = [f for f in all_findings if f['severity'] == severity]
            if sev_findings:
                lines.append(f"### {severity.upper()} Severity ({len(sev_findings)})")
                lines.append("")
                for f in sev_findings:
                    days_open = (datetime.now() - datetime.fromisoformat(f['detected_at'].replace('Z', '+00:00').replace('+00:00', ''))).days
                    lines.append(f"- **{f['finding_id']}** - {f['title']}")
                    lines.append(f"  - Detected: {f['detected_at'][:10]} ({days_open} days ago)")
                    lines.append(f"  - Status: {f['status']}")
                    lines.append(f"  - Action: {f['recommended_action']}")
                    lines.append("")
        
        lines.extend([
            "",
            "## Remediation SLA Compliance",
            "",
            "| Severity | Target SLA | Current Performance |",
            "|----------|-----------|---------------------|",
        ])
        
        # SLA metrics
        for sev, target in [('critical', '24h'), ('high', '72h'), ('medium', '7d'), ('low', '30d')]:
            lines.append(f"| {sev.upper()} | {target} | Monitoring in progress |")
        
        lines.append("")
        lines.append("---")
        lines.append("*This report is for compliance documentation purposes.*")
        
        filepath.write_text("\n".join(lines))
        return filepath


class Archivist:
    """Main archivist orchestrator with Context Bridge integration."""
    
    def __init__(self):
        self.db = SecurityDB()
        self.reports = ReportGenerator(self.db)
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
    
    def _enrich_report_with_wiki_context(self, report_type: str) -> Optional[str]:
        """Fetch security wiki context for report enrichment."""
        if not self.context_bridge:
            return None
        
        query_map = {
            'daily': SECURITY_CONTEXT_QUERIES['metrics_analysis'],
            'weekly': SECURITY_CONTEXT_QUERIES['trend_analysis'],
            'compliance': SECURITY_CONTEXT_QUERIES['compliance_reporting'],
        }
        
        query = query_map.get(report_type, SECURITY_CONTEXT_QUERIES['metrics_analysis'])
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
    
    def daily_digest(self) -> str:
        """Generate and return daily digest with wiki enrichment."""
        self.db.update_daily_metrics()
        digest = self.reports.generate_daily_digest()
        
        # Enrich with wiki context
        wiki_context = self._enrich_report_with_wiki_context('daily')
        if wiki_context:
            digest = f"{digest}\n{wiki_context}"
        
        return digest
    
    def weekly_report(self) -> Path:
        """Generate weekly report file with wiki enrichment."""
        self.db.update_daily_metrics()
        path = self.reports.generate_weekly_report()
        
        # Enrich with wiki context
        wiki_context = self._enrich_report_with_wiki_context('weekly')
        if wiki_context:
            # Append to the generated report
            with open(path, 'a') as f:
                f.write(f"\n\n## Security Wiki Context\n{wiki_context}\n")
        
        return path
    
    def compliance_report(self) -> Path:
        """Generate compliance report with wiki enrichment."""
        path = self.reports.generate_compliance_report()
        
        # Enrich with wiki context
        wiki_context = self._enrich_report_with_wiki_context('compliance')
        if wiki_context:
            # Append to the generated report
            with open(path, 'a') as f:
                f.write(f"\n\n## Compliance Framework Context\n{wiki_context}\n")
        
        return path
    
    def get_metrics_summary(self) -> Dict:
        """Get quick metrics summary."""
        return self.db.get_metrics(days=7)


def main():
    parser = argparse.ArgumentParser(description='Security Council Archivist')
    parser.add_argument('--daily', action='store_true', help='Generate daily digest')
    parser.add_argument('--weekly', action='store_true', help='Generate weekly report')
    parser.add_argument('--compliance', action='store_true', help='Generate compliance report')
    parser.add_argument('--metrics', action='store_true', help='Show metrics summary')
    
    args = parser.parse_args()
    
    archivist = Archivist()
    
    if args.daily:
        digest = archivist.daily_digest()
        print(digest)
    
    elif args.weekly:
        path = archivist.weekly_report()
        print(f"✅ Weekly report saved: {path}")
    
    elif args.compliance:
        path = archivist.compliance_report()
        print(f"✅ Compliance report saved: {path}")
    
    elif args.metrics:
        metrics = archivist.get_metrics_summary()
        print(json.dumps(metrics, indent=2))
    
    else:
        # Default: daily digest
        digest = archivist.daily_digest()
        print(digest)


if __name__ == "__main__":
    main()