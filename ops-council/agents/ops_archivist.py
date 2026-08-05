#!/usr/bin/env python3
"""
Hermes Operations Council - Archivist Agent
===========================================

Generates reports, metrics, and static HTML dashboards.
Tracks SLA compliance and capacity trends.

Version: 1.0.0
"""

# EXECUTION BOUNDARY RULE:
# - One action at a time. If it fails, STOP. Diagnose. Try ONE alternative.
# - Never call unrelated tools (shopping list, honey-do, clarifying questions)
#   when the goal is ops/security monitoring.


import os
import sys
import sqlite3
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

DB_PATH = Path.home() / ".hermes/ops_council/ops.db"
DASHBOARD_DIR = Path.home() / ".hermes/ops_council/dashboard"


def generate_css() -> str:
    """Generate dashboard CSS."""
    return """
:root {
    --bg-color: #1a1a2e;
    --card-bg: #16213e;
    --accent: #0f3460;
    --highlight: #e94560;
    --text: #eaeaea;
    --text-dim: #a0a0a0;
    --success: #4caf50;
    --warning: #ff9800;
    --error: #f44336;
}

* { box-sizing: border-box; margin: 0; padding: 0; }

body {
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    background: var(--bg-color);
    color: var(--text);
    line-height: 1.6;
    padding: 20px;
}

header {
    text-align: center;
    padding: 20px 0;
    border-bottom: 2px solid var(--accent);
    margin-bottom: 20px;
}

header h1 { color: var(--highlight); font-size: 1.8em; }
header .timestamp { color: var(--text-dim); font-size: 0.9em; }

.grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
    gap: 20px;
    margin-bottom: 20px;
}

.card {
    background: var(--card-bg);
    border-radius: 8px;
    padding: 20px;
    border-left: 4px solid var(--accent);
}

.card h2 {
    color: var(--text);
    font-size: 1.1em;
    margin-bottom: 15px;
    display: flex;
    justify-content: space-between;
    align-items: center;
}

.status-indicator {
    width: 12px;
    height: 12px;
    border-radius: 50%;
    display: inline-block;
}

.status-ok { background: var(--success); }
.status-warn { background: var(--warning); }
.status-error { background: var(--error); }

.metric {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 8px 0;
    border-bottom: 1px solid var(--accent);
}

.metric:last-child { border-bottom: none; }

.metric-label { color: var(--text-dim); }

.metric-value { font-weight: bold; font-size: 1.1em; }

.metric-value.warning { color: var(--warning); }
.metric-value.error { color: var(--error); }

.bar-container {
    width: 100%;
    height: 8px;
    background: var(--accent);
    border-radius: 4px;
    margin-top: 5px;
    overflow: hidden;
}

.bar-fill {
    height: 100%;
    background: linear-gradient(90deg, var(--success), var(--warning), var(--error));
    border-radius: 4px;
    transition: width 0.3s ease;
}

.baseline-line {
    border-top: 2px dashed var(--text-dim);
    margin: 2px 0;
    opacity: 0.5;
}

.alert-box {
    background: rgba(233, 69, 96, 0.1);
    border: 1px solid var(--highlight);
    border-radius: 6px;
    padding: 12px;
    margin-top: 10px;
}

.alert-box.warning {
    background: rgba(255, 152, 0, 0.1);
    border-color: var(--warning);
}

.alert-box.ok {
    background: rgba(76, 175, 80, 0.1);
    border-color: var(--success);
}

.finding-item {
    padding: 8px;
    margin: 5px 0;
    background: rgba(0,0,0,0.2);
    border-radius: 4px;
    font-size: 0.9em;
}

.finding-item.critical { border-left: 3px solid var(--error); }
.finding-item.high { border-left: 3px solid var(--warning); }
.finding-item.medium { border-left: 3px solid #ffeb3b; }
.finding-item.low { border-left: 3px solid var(--success); }

.section-title {
    font-size: 1.3em;
    color: var(--highlight);
    margin: 30px 0 15px 0;
    padding-bottom: 10px;
    border-bottom: 1px solid var(--accent);
}

.footer {
    text-align: center;
    padding: 20px;
    color: var(--text-dim);
    font-size: 0.85em;
    margin-top: 30px;
}

.refresh-hint {
    text-align: center;
    color: var(--text-dim);
    margin-bottom: 20px;
}

@media (max-width: 600px) {
    .grid { grid-template-columns: 1fr; }
    body { padding: 10px; }
}
"""


def get_metric_color(value: float, warning: float = 70, critical: float = 90) -> str:
    """Get CSS class based on value."""
    if value >= critical:
        return 'error'
    elif value >= warning:
        return 'warning'
    return ''


def generate_bar_html(percent: float, baseline: Optional[float] = None) -> str:
    """Generate a progress bar with baseline marker."""
    bar_html = f'<div class="bar-container">'
    bar_html += f'<div class="bar-fill" style="width: {min(percent, 100)}%"></div>'
    
    if baseline:
        baseline_percent = min(baseline, 100)
        bar_html += f'<div class="baseline-line" style="width: {baseline_percent}%; position: relative; top: -6px;"></div>'
    
    bar_html += '</div>'
    return bar_html


class DashboardGenerator:
    """Generates static HTML dashboard."""
    
    def __init__(self, db_path: Path = DB_PATH, output_dir: Path = DASHBOARD_DIR):
        self.db_path = db_path
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
    
    def get_latest_metrics(self) -> Dict:
        """Get latest metrics from database."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("SELECT * FROM latest_metrics")
            
            metrics = {}
            for row in cursor.fetchall():
                metrics[row['metric_name']] = {
                    'value': row['value'],
                    'unit': row['unit'],
                    'is_anomaly': bool(row['is_anomaly']),
                    'baseline': row['baseline_at_time'],
                    'threshold': row['threshold_at_time']
                }
            
            return metrics
    
    def get_open_findings(self) -> List[Dict]:
        """Get open operational findings."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("""
                SELECT finding_id, severity, category, title, detected_at, current_value, baseline_value
                FROM ops_findings
                WHERE status = 'open'
                ORDER BY 
                    CASE severity WHEN 'critical' THEN 1 WHEN 'high' THEN 2 WHEN 'medium' THEN 3 ELSE 4 END,
                    detected_at DESC
                LIMIT 10
            """)
            return [dict(row) for row in cursor.fetchall()]
    
    def get_backup_status(self) -> Dict:
        """Get backup status."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("""
                SELECT * FROM backup_history
                ORDER BY started_at DESC
                LIMIT 1
            """)
            row = cursor.fetchone()
            
            if row:
                return {
                    'last_backup': row[3],  # completed_at
                    'status': row[4],
                    'size_bytes': row[5],
                    'validation': row[9]
                }
            return {'status': 'unknown'}
    
    def get_update_queue(self) -> Dict:
        """Get update queue status."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("""
                SELECT status, COUNT(*) FROM update_queue
                GROUP BY status
            """)
            counts = {row[0]: row[1] for row in cursor.fetchall()}
            
            cursor = conn.execute("SELECT COUNT(*) FROM update_queue WHERE priority = 'security'")
            security_count = cursor.fetchone()[0]
            
            return {
                'pending': counts.get('pending', 0),
                'security': security_count,
                'total': sum(counts.values())
            }
    
    def get_workflow_health(self) -> List[Dict]:
        """Get latest workflow health metrics from system_metrics."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("""
                SELECT metric_name, value, timestamp
                FROM system_metrics
                WHERE metric_type = 'workflow'
                  AND (metric_name, timestamp) IN (
                      SELECT metric_name, MAX(timestamp)
                      FROM system_metrics
                      WHERE metric_type = 'workflow'
                      GROUP BY metric_name
                  )
                ORDER BY metric_name
            """)
            return [dict(row) for row in cursor.fetchall()]
    
    def generate_html(self) -> str:
        """Generate full dashboard HTML."""
        metrics = self.get_latest_metrics()
        findings = self.get_open_findings()
        backup = self.get_backup_status()
        updates = self.get_update_queue()
        workflows = self.get_workflow_health()
        
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        
        # Build workflow health HTML section
        if workflows:
            wf_items = []
            for w in workflows:
                wf_name = w['metric_name'].replace('workflow_', '').replace('_', ' ').title()
                wf_ok = w.get('value', 1.0) == 1.0
                wf_status = 'Healthy' if wf_ok else 'Failed'
                wf_class = '' if wf_ok else 'error'
                wf_ts = str(w.get('timestamp', 'Unknown'))[:16]
                wf_items.append(
                    f'<div class="metric">'
                    f'<span class="metric-label">{wf_name}</span>'
                    f'<span class="metric-value {wf_class}">{wf_status}</span>'
                    f'</div>'
                    f'<div style="font-size: 0.8em; color: var(--text-dim); padding-left: 4px; margin-bottom: 8px;">'
                    f'Last check: {wf_ts}'
                    f'</div>'
                )
            wf_indicator = 'status-error' if any(w.get('value', 1.0) == 0.0 for w in workflows) else 'status-ok'
            workflow_html = '\n'.join(wf_items)
        else:
            wf_indicator = 'status-ok'
            workflow_html = '<div class="alert-box">No workflow metrics recorded yet.</div>'
        
        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Ops Council Dashboard</title>
    <style>{generate_css()}</style>
    <meta http-equiv="refresh" content="60">
</head>
<body>
    <header>
        <h1>🖥️ Operations Council Dashboard</h1>
        <p class="timestamp">Last updated: {timestamp}</p>
    </header>
    
    <p class="refresh-hint">Auto-refreshes every 60 seconds | 
       <a href="ops_status_report.md" style="color: var(--highlight);">View Report</a></p>
    
    <div class="grid">
        <!-- System Health Card -->
        <div class="card">
            <h2>
                System Health
                <span class="status-indicator {'status-error' if metrics.get('cpu_percent', {}).get('value', 0) > 90 else 'status-warn' if metrics.get('cpu_percent', {}).get('value', 0) > 70 else 'status-ok'}"></span>
            </h2>
            
            <div class="metric">
                <span class="metric-label">CPU Usage</span>
                <span class="metric-value {get_metric_color(metrics.get('cpu_percent', {}).get('value', 0))}">
                    {metrics.get('cpu_percent', {}).get('value', 0):.1f}%
                </span>
            </div>
            {generate_bar_html(metrics.get('cpu_percent', {}).get('value', 0), metrics.get('cpu_percent', {}).get('baseline', 0))}
            
            <div class="metric">
                <span class="metric-label">Memory Usage</span>
                <span class="metric-value {get_metric_color(metrics.get('memory_percent', {}).get('value', 0))}">
                    {metrics.get('memory_percent', {}).get('value', 0):.1f}%
                </span>
            </div>
            {generate_bar_html(metrics.get('memory_percent', {}).get('value', 0), metrics.get('memory_percent', {}).get('baseline', 0))}
            
            <div class="metric">
                <span class="metric-label">Disk Usage</span>
                <span class="metric-value {get_metric_color(metrics.get('disk_root_percent', {}).get('value', 0), 80, 90)}">
                    {metrics.get('disk_root_percent', {}).get('value', 0):.1f}%
                </span>
            </div>
            {generate_bar_html(metrics.get('disk_root_percent', {}).get('value', 0))}
            
            <div class="metric">
                <span class="metric-label">Temperature</span>
                <span class="metric-value {get_metric_color(metrics.get('temperature_c', {}).get('value', 0), 70, 80)}">
                    {metrics.get('temperature_c', {}).get('value', 0):.1f}°C
                </span>
            </div>
        </div>
        
        <!-- Network Status Card -->
        <div class="card">
            <h2>
                Network Health
                <span class="status-indicator {'status-error' if metrics.get('latency_google_dns_ms', {}).get('value', -1) == -1 else 'status-warn' if metrics.get('latency_google_dns_ms', {}).get('value', 0) > 100 else 'status-ok'}"></span>
            </h2>
            
            <div class="metric">
                <span class="metric-label">Google DNS</span>
                <span class="metric-value {'error' if metrics.get('latency_google_dns_ms', {}).get('value', -1) == -1 else 'warning' if metrics.get('latency_google_dns_ms', {}).get('value', 0) > 100 else ''}">
                    {metrics.get('latency_google_dns_ms', {}).get('value', -1):.1f} ms
                </span>
            </div>
            
            <div class="metric">
                <span class="metric-label">IP Gateway</span>
                <span class="metric-value {'error' if metrics.get('latency_gateway_ms', {}).get('value', -1) == -1 else ''}">
                    {metrics.get('latency_gateway_ms', {}).get('value', -1):.1f} ms
                </span>
            </div>
            
            <div class="metric">
                <span class="metric-label">Cloudflare</span>
                <span class="metric-value {'error' if metrics.get('latency_cloudflare_ms', {}).get('value', -1) == -1 else 'warning' if metrics.get('latency_cloudflare_ms', {}).get('value', 0) > 100 else ''}">
                    {metrics.get('latency_cloudflare_ms', {}).get('value', -1):.1f} ms
                </span>
            </div>
            
            <div class="metric">
                <span class="metric-label">DNS Resolution</span>
                <span class="metric-value">
                    {metrics.get('dns_resolution_ms', {}).get('value', -1):.1f} ms
                </span>
            </div>
        </div>
        
        <!-- Maintenance Status Card -->
        <div class="card">
            <h2>Maintenance Status</h2>
            
            <div class="metric">
                <span class="metric-label">Pending Updates</span>
                <span class="metric-value {'warning' if updates['security'] > 0 else ''}">
                    {updates['pending']} ({updates['security']} security)
                </span>
            </div>
            
            <div class="metric">
                <span class="metric-label">Last Backup</span>
                <span class="metric-value {'error' if backup['status'] != 'success' else ''}">
                    {backup.get('last_backup', 'Never')[:16] if backup.get('last_backup') else 'Never'}
                </span>
            </div>
            
            <div class="metric">
                <span class="metric-label">Backup Size</span>
                <span class="metric-value">
                    {self._human_size(backup.get('size_bytes', 0))}
                </span>
            </div>
            
            <div class="metric">
                <span class="metric-label">Open Findings</span>
                <span class="metric-value {'warning' if len(findings) > 5 else ''}">
                    {len(findings)}
                </span>
            </div>
        </div>
        
        <!-- Workflow Health Card -->
        <div class="card">
            <h2>
                Workflow Health
                <span class="status-indicator {wf_indicator}"></span>
            </h2>
            
            {workflow_html}
        </div>
    </div>
    
    <!-- Active Anomalies -->
    <h2 class="section-title">⚠️ Active Anomalies</h2>
    <div class="card">
"""
        
        # Add anomaly details
        anomalies = [m for m in metrics.values() if m.get('is_anomaly')]
        if anomalies:
            for metric_name, data in metrics.items():
                if data.get('is_anomaly'):
                    html += f"""
        <div class="alert-box warning">
            <strong>{metric_name.replace('_', ' ').title()}</strong>: 
            Current: {data['value']:.2f} | 
            Baseline: {data['baseline']:.2f} | 
            Threshold: {data['threshold']:.2f}
        </div>
"""
        else:
            html += '<div class="alert-box ok">✅ No anomalies detected</div>'
        
        html += """
    </div>
    
    <!-- Open Findings -->
    <h2 class="section-title">📋 Open Findings</h2>
    <div class="card">
"""
        
        if findings:
            for f in findings:
                html += f"""
        <div class="finding-item {f['severity']}">
            <strong>{f['finding_id']}</strong> ({f['severity'].upper()}) - {f['category']}
            <br><small>{f['title'][:80]}... ({f['detected_at'][:10]})</small>
        </div>
"""
        else:
            html += '<div class="alert-box ok">✅ No open findings</div>'
        
        html += f"""
    </div>
    
    <div class="footer">
        <p>Hermes Operations Council v1.0 | Raspberry Pi 5 | Arlington TX</p>
        <p>Open in browser: file://{self.output_dir}/index.html</p>
    </div>
</body>
</html>
"""
        
        return html
    
    def _human_size(self, size_bytes: int) -> str:
        """Convert bytes to human readable."""
        if size_bytes is None or size_bytes == 0:
            return "0 B"
        size_bytes = float(size_bytes)
        for unit in ['B', 'KB', 'MB', 'GB']:
            if size_bytes < 1024.0:
                return f"{size_bytes:.1f} {unit}"
            size_bytes /= 1024.0
        return f"{size_bytes:.1f} TB"
    
    def write_dashboard(self):
        """Write dashboard to file."""
        html = self.generate_html()
        output_file = self.output_dir / 'index.html'
        output_file.write_text(html)
        return output_file


class ReportGenerator:
    """Generates markdown reports."""
    
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
    
    def generate_daily_report(self) -> str:
        """Generate daily status report."""
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M')
        
        lines = [
            f"# Operations Council - Daily Report",
            f"",
            f"**Generated:** {timestamp}",
            f"**Location:** {CONFIG.get('current_location', 'unknown')}",
            f"",
            f"## System Health",
            f"",
        ]
        
        # Get metrics
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("SELECT * FROM latest_metrics")
            for row in cursor.fetchall():
                lines.append(f"- **{row[0]}:** {row[1]:.2f} {row[2] or ''}")
            
            # Get anomalies
            cursor = conn.execute("""
                SELECT metric_name, value, threshold, consecutive_count
                FROM anomaly_events WHERE is_active = 1
            """)
            anomalies = cursor.fetchall()
            
            if anomalies:
                lines.extend(["", "## ⚠️ Active Anomalies", ""])
                for a in anomalies:
                    lines.append(f"- **{a[0]}**: {a[1]:.2f} (threshold: {a[2]:.2f}, {a[3]} consecutive)")
            
            # Get open findings
            cursor = conn.execute("""
                SELECT severity, COUNT(*) FROM ops_findings WHERE status = 'open' GROUP BY severity
            """)
            findings_by_sev = dict(cursor.fetchall())
            
            lines.extend(["", "## Open Findings", ""])
            for sev in ['critical', 'high', 'medium', 'low']:
                count = findings_by_sev.get(sev, 0)
                lines.append(f"- **{sev.upper()}:** {count}")
        
        lines.extend(["", "---", f"*Report by Ops Council Archivist*"])
        
        return "\n".join(lines)
    
    def write_report(self) -> Path:
        """Write report to file."""
        report = self.generate_daily_report()
        output_file = DASHBOARD_DIR / 'ops_status_report.md'
        output_file.write_text(report)
        return output_file


# Placeholder config
CONFIG = {
    'current_location': 'HOME_LOCATION',
}


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Operations Council Archivist')
    parser.add_argument('--dashboard', action='store_true', help='Generate HTML dashboard')
    parser.add_argument('--report', action='store_true', help='Generate markdown report')
    
    args = parser.parse_args()
    
    dash = DashboardGenerator()
    report = ReportGenerator()
    
    if args.dashboard:
        path = dash.write_dashboard()
        print(f"Dashboard written: {path}")
        print(f"Open: file://{path}")
    elif args.report:
        path = report.write_report()
        print(f"Report written: {path}")
    else:
        # Generate both
        dash_path = dash.write_dashboard()
        report_path = report.write_report()
        print(f"Dashboard: {dash_path}")
        print(f"Report: {report_path}")


if __name__ == "__main__":
    main()
