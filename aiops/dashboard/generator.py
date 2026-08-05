#!/usr/bin/env python3
"""
AIOps Unified Dashboard Generator

Generates a static HTML dashboard for AIOps monitoring.
Dark theme, mobile-responsive, auto-refresh every 60 seconds.
"""

import sqlite3
import json
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Any


class AIOpsDashboard:
    """Generates static HTML dashboard for AIOps."""
    
    def __init__(self, db_path: str = None, output_path: str = None):
        """Initialize dashboard generator."""
        if db_path is None:
            db_path = Path.home() / ".hermes" / "aiops" / "database" / "aiops.db"
        self.db_path = Path(db_path)
        
        if output_path is None:
            output_path = Path.home() / ".hermes" / "aiops" / "dashboard" / "index.html"
        self.output_path = Path(output_path)
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
    
    def _get_connection(self):
        """Get database connection."""
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn
    
    def _get_stats(self) -> Dict[str, Any]:
        """Get dashboard statistics."""
        stats = {}
        
        with self._get_connection() as conn:
            cursor = conn.cursor()
            
            # Active incidents
            cursor.execute(
                "SELECT COUNT(*) FROM incidents WHERE status IN ('NEW', 'IN_PROGRESS')"
            )
            stats['active_incidents'] = cursor.fetchone()[0]
            
            # Critical/High incidents
            cursor.execute(
                "SELECT COUNT(*) FROM incidents WHERE priority_score >= 70 AND status IN ('NEW', 'IN_PROGRESS')"
            )
            stats['critical_high_incidents'] = cursor.fetchone()[0]
            
            # Open problems
            cursor.execute(
                "SELECT COUNT(*) FROM problems WHERE status IN ('PROPOSED', 'ACTIVE')"
            )
            stats['open_problems'] = cursor.fetchone()[0]
            
            # Problems awaiting approval
            cursor.execute(
                "SELECT COUNT(*) FROM problems WHERE status = 'PROPOSED' AND user_approved = FALSE"
            )
            stats['pending_approvals'] = cursor.fetchone()[0]
            
            # Recent patterns
            cursor.execute(
                "SELECT COUNT(*) FROM incident_patterns WHERE detected_at >= datetime('now', '-7 days')"
            )
            stats['recent_patterns'] = cursor.fetchone()[0]
            
            # KEDB entries
            cursor.execute("SELECT COUNT(*) FROM known_errors WHERE is_active = TRUE")
            stats['active_kedb_entries'] = cursor.fetchone()[0]
            
            # Incidents today
            cursor.execute(
                "SELECT COUNT(*) FROM incidents WHERE date(created_at) = date('now')"
            )
            stats['incidents_today'] = cursor.fetchone()[0]
            
            # Incidents this week
            cursor.execute(
                "SELECT COUNT(*) FROM incidents WHERE created_at >= datetime('now', '-7 days')"
            )
            stats['incidents_this_week'] = cursor.fetchone()[0]
        
        return stats
    
    def _get_active_incidents(self) -> List[Dict]:
        """Get active incidents for display."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, summary, priority_score, status, 
                       escalated_to, created_at, incident_type
                FROM incidents
                WHERE status IN ('NEW', 'IN_PROGRESS')
                ORDER BY priority_score DESC, created_at ASC
                LIMIT 10
                """
            )
            return [dict(row) for row in cursor.fetchall()]
    
    def _get_open_problems(self) -> List[Dict]:
        """Get open problems for display."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, title, status, incident_count, 
                       root_cause_category, created_at
                FROM problems
                WHERE status IN ('PROPOSED', 'ACTIVE')
                ORDER BY 
                    CASE status
                        WHEN 'ACTIVE' THEN 1
                        WHEN 'PROPOSED' THEN 2
                    END,
                    created_at DESC
                LIMIT 10
                """
            )
            return [dict(row) for row in cursor.fetchall()]
    
    def _get_recent_patterns(self) -> List[Dict]:
        """Get recent patterns for display."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT pattern_type, pattern_description, incident_count,
                       common_component, first_seen, last_seen, problem_created
                FROM incident_patterns
                WHERE detected_at >= datetime('now', '-7 days')
                ORDER BY incident_count DESC
                LIMIT 5
                """
            )
            return [dict(row) for row in cursor.fetchall()]
    
    def _get_kedb_entries(self) -> List[Dict]:
        """Get top KEDB entries for display."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT error_signature, component, symptoms, lookup_count
                FROM known_errors
                WHERE is_active = TRUE
                ORDER BY lookup_count DESC
                LIMIT 5
                """
            )
            return [dict(row) for row in cursor.fetchall()]
    
    def _get_service_status(self) -> List[Dict]:
        """Check status of key services."""
        services = [
            {"name": "Hermes Gateway", "type": "systemd", "unit": "hermes-gateway.service", "user": True},
            {"name": "P3/P4 Engine", "type": "systemd", "unit": "hermes-p3p4-engine.service", "user": True},
            # {"name": "Custodian Agent", "type": "systemd", "unit": "ops-custodian.service", "user": True},  # Retired
            {"name": "System Cron", "type": "systemd", "unit": "cron.service", "user": False},
            {"name": "AIOps Scheduler", "type": "process", "cmd": "scheduler.py"},
            {"name": "Email Sentinel", "type": "process", "cmd": "hermes_watcher.py"},
            {"name": "LLM Server", "type": "process", "cmd": "llama-server"},
        ]
        
        results = []
        for svc in services:
            status = "down"
            try:
                if svc["type"] == "systemd":
                    cmd = ["systemctl", "is-active", svc["unit"]]
                    if svc.get("user", True):
                        cmd.insert(1, "--user")
                    result = subprocess.run(
                        cmd, capture_output=True, text=True, timeout=5
                    )
                    if result.stdout.strip() == "active":
                        status = "up"
                else:
                    result = subprocess.run(
                        ["pgrep", "-f", svc["cmd"]],
                        capture_output=True, text=True, timeout=5
                    )
                    if result.returncode == 0:
                        status = "up"
            except Exception:
                pass
            
            results.append({
                "name": svc["name"],
                "status": status
            })
        
        return results
    
    def _get_priority_color(self, score: int) -> str:
        """Get color for priority score."""
        if score >= 90:
            return "#ff4444"  # Critical - Red
        elif score >= 70:
            return "#ff8800"  # High - Orange
        elif score >= 40:
            return "#ffcc00"  # Medium - Yellow
        else:
            return "#44ff44"  # Low - Green
    
    def _get_status_badge(self, status: str) -> str:
        """Get HTML badge for status."""
        colors = {
            'NEW': '#ff4444',
            'IN_PROGRESS': '#ff8800',
            'RESOLVED': '#44ff44',
            'CLOSED': '#888888',
            'PROPOSED': '#ffcc00',
            'ACTIVE': '#ff8800',
            'CRITICAL': '#ff4444',
            'HIGH': '#ff8800',
            'MEDIUM': '#ffcc00',
            'LOW': '#44ff44'
        }
        color = colors.get(status, '#888888')
        return f'<span class="badge" style="background: {color}">{status}</span>'
    
    def generate(self) -> str:
        """Generate the HTML dashboard."""
        stats = self._get_stats()
        incidents = self._get_active_incidents()
        problems = self._get_open_problems()
        patterns = self._get_recent_patterns()
        kedb = self._get_kedb_entries()
        services = self._get_service_status()
        
        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>AIOps Dashboard</title>
    <script>
    // Live polling for dashboard data
    const POLL_INTERVAL = 30000; // 30 seconds
    let pollTimer = null;
    let lastData = null;
    
    async function fetchSnapshot() {{
        try {{
            const [snapshotResponse, servicesResponse] = await Promise.all([
                fetch('/api/snapshot'),
                fetch('/api/services')
            ]);
            
            let data = {{}};
            if (snapshotResponse.ok) {{
                const snapshotData = await snapshotResponse.json();
                data = {{ ...data, ...snapshotData }};
            }}
            
            if (servicesResponse.ok) {{
                const servicesData = await servicesResponse.json();
                data.services = servicesData;
            }}
            
            updateDashboard(data);
            updateConnectionStatus(true);
            lastData = data;
        }} catch (err) {{
            console.error('Data fetch failed:', err);
            updateConnectionStatus(false);
        }}
    }}
    
    function updateDashboard(data) {{
        if (!data) return;
        // Update timestamp
        const tsEl = document.querySelector('.timestamp');
        if (tsEl && data.generated_at) {{
            const d = new Date(data.generated_at);
            tsEl.textContent = 'Last updated: ' + d.toLocaleString();
        }}
        // Update stats from snapshot
        if (data.aiops) {{
            const cards = document.querySelectorAll('.stats-grid .stat-card h3');
            if (cards.length >= 9) {{
                cards[0].textContent = data.aiops.incidents?.total ?? '0';
                cards[1].textContent = (data.aiops.incidents?.critical ?? 0) + (data.aiops.incidents?.high ?? 0);
                cards[2].textContent = data.aiops.problems?.total ?? '0';
                cards[3].textContent = data.aiops.pending_approvals ?? '0';
                cards[4].textContent = data.aiops.patterns?.total ?? '0';
                cards[5].textContent = data.aiops.kedb?.total ?? '0';
                cards[6].textContent = data.aiops.incidents_today ?? '0';
                cards[7].textContent = data.aiops.incidents_this_week ?? '0';
            }}
        }}
        // Update services count from services API
        if (data.services) {{
            const servicesCard = document.querySelector('.stats-grid .stat-card.services h3');
            if (servicesCard) {{
                servicesCard.textContent = data.services.metadata?.total_services ?? '1';
            }}
        }}

        // Update pipeline + parking lot counts from pipeline API
        fetch('/api/pipeline')
            .then(r => r.ok ? r.json() : null)
            .then(d => {{
                if (d) {{
                    const total = (d.projects?.summary?.total_projects ?? 0) + (d.parking_lot?.summary?.total_active ?? 0);
                    const el = document.getElementById('pipeline-count');
                    if (el) el.textContent = total;
                    // Parking lot = active items + archived/graduated items
                    const plItems = Array.isArray(d.parking_lot?.items) ? d.parking_lot.items.length
                                  : Array.isArray(d.parking_lot) ? d.parking_lot.length : 0;
                    const plArchive = Array.isArray(d.parking_lot?.archive) ? d.parking_lot.archive.length : 0;
                    const plEl = document.getElementById('parking-lot-count');
                    if (plEl) plEl.textContent = plItems + plArchive;
                }}
            }})
            .catch(() => {{}});
        // Update omi notes count from API
        fetch('/api/omi_notes')
            .then(r => r.ok ? r.json() : null)
            .then(d => {{
                if (d) {{
                    const total = d.stats?.total ?? 0;
                    const el = document.getElementById('omi-notes-count');
                    if (el) el.textContent = total;
                }}
            }})
            .catch(() => {{}});
        // Update service health
        if (data.ops && data.ops.services_by_node) {{
            const container = document.querySelector('.services-list');
            if (container) {{
                let html = '';
                data.ops.services_by_node.forEach(node => {{
                    const status = node.unhealthy === 0 ? 'up' : 'down';
                    const statusText = node.unhealthy === 0 ? 'UP' : `${{node.unhealthy}} DOWN`;
                    html += `<div class="service-item"><span class="service-indicator ${{status}}"></span><span class="service-name">${{node.node}} (${{node.healthy}}/${{node.total}})</span><span class="service-status ${{status}}">${{statusText}}</span></div>`;
                }});
                const total = data.ops.services_total;
                const overallStatus = total.unhealthy === 0 ? 'up' : 'down';
                html += `<div class="service-item"><span class="service-indicator ${{overallStatus}}"></span><span class="service-name">Total Services</span><span class="service-status ${{overallStatus}}">${{total.healthy}}/${{total.total}} UP</span></div>`;
                container.innerHTML = html;
            }}
        }}
    }}
    
    function updateConnectionStatus(connected) {{
        let indicator = document.getElementById('connection-indicator');
        if (!indicator) {{
            indicator = document.createElement('span');
            indicator.id = 'connection-indicator';
            indicator.style.cssText = 'display:inline-block;width:10px;height:10px;border-radius:50%;margin-left:10px;';
            const header = document.querySelector('.header h1');
            if (header) header.appendChild(indicator);
        }}
        indicator.style.background = connected ? '#44ff44' : '#ff4444';
        indicator.style.boxShadow = connected ? '0 0 6px #44ff44' : '0 0 6px #ff4444';
        indicator.title = connected ? 'Live polling active' : 'Connection lost';
    }}
    
    function startPolling() {{
        fetchSnapshot();
        pollTimer = setInterval(fetchSnapshot, POLL_INTERVAL);
    }}
    
    function stopPolling() {{
        if (pollTimer) clearInterval(pollTimer);
    }}
    
    document.addEventListener('DOMContentLoaded', startPolling);
    document.addEventListener('visibilitychange', () => {{
        if (document.hidden) stopPolling();
        else startPolling();
    }});

    // ── Cost Analysis Data Fetching ──
    const COST_API = 'http://localhost:3939/api/v1';
    let costChart = null;

    async function fetchCostData() {{
        try {{
            const [totalRes, historyRes, modelsRes, providersRes] = await Promise.all([
                fetch(`${{COST_API}}/costs/total`),
                fetch(`${{COST_API}}/costs/history?days=7`),
                fetch(`${{COST_API}}/costs/by-model`),
                fetch(`${{COST_API}}/costs/by-provider`)
            ]);

            if (totalRes.ok) {{
                const d = await totalRes.json();
                const data = d.data || d;
                document.getElementById('cost-total').textContent = '$' + (data.total_cost || 0).toFixed(2);
                document.getElementById('cost-tokens').textContent = (data.total_tokens || 0).toLocaleString();
                document.getElementById('cost-per-1k').textContent = '$' + (data.cost_per_1k_tokens || 0).toFixed(4);
                document.getElementById('cost-requests').textContent = (data.total_requests || 0).toLocaleString();
            }}

            if (historyRes.ok) {{
                const d = await historyRes.json();
                const data = d.data || d;
                renderCostHistoryChart(data);
            }}

            if (modelsRes.ok) {{
                const d = await modelsRes.json();
                const data = d.data || d;
                renderCostByModel(data);
            }}

            if (providersRes.ok) {{
                const d = await providersRes.json();
                const data = d.data || d;
                renderCostByProvider(data);
            }}
        }} catch (err) {{
            console.error('Cost data fetch failed:', err);
        }}
    }}

    function renderCostHistoryChart(data) {{
        const labels = data.labels || [];
        const datasets = data.datasets || [];
        const rawData = data.raw_data || [];

        let chartLabels = labels;
        let chartData = [];

        if (rawData.length > 0) {{
            chartLabels = rawData.map(r => r.date ? r.date.slice(5) : '');
            chartData = rawData.map(r => r.cost || 0);
        }} else if (datasets.length > 0) {{
            chartData = datasets[0].data || [];
        }}

        const ctx = document.getElementById('cost-history-chart').getContext('2d');

        if (costChart) {{
            costChart.destroy();
        }}

        const barColors = chartData.map(v => {{
            const max = Math.max(...chartData, 0.001);
            const ratio = v / max;
            if (ratio > 0.7) return '#ff4444';
            if (ratio > 0.4) return '#ff8800';
            return '#58a6ff';
        }});

        costChart = new Chart(ctx, {{
            type: 'bar',
            data: {{
                labels: chartLabels,
                datasets: [{{
                    label: 'Daily Cost ($)',
                    data: chartData,
                    backgroundColor: barColors,
                    borderColor: barColors.map(() => 'transparent'),
                    borderWidth: 0,
                    borderRadius: 4
                }}]
            }},
            options: {{
                responsive: true,
                maintainAspectRatio: false,
                plugins: {{
                    legend: {{ display: false }},
                    tooltip: {{
                        callbacks: {{
                            label: (ctx) => '$' + ctx.parsed.y.toFixed(2)
                        }}
                    }}
                }},
                scales: {{
                    x: {{
                        grid: {{ color: '#21262d' }},
                        ticks: {{ color: '#8b949e' }}
                    }},
                    y: {{
                        grid: {{ color: '#21262d' }},
                        ticks: {{
                            color: '#8b949e',
                            callback: (v) => '$' + v.toFixed(2)
                        }}
                    }}
                }}
            }}
        }});
    }}

    function renderCostByModel(data) {{
        const models = data.models || [];
        const tbody = document.getElementById('cost-by-model-body');
        if (!tbody) return;

        const totalCost = models.reduce((s, m) => s + (m.cost || 0), 0);

        tbody.innerHTML = models.map(m => {{
            const pct = m.percentage != null ? m.percentage : (totalCost > 0 ? ((m.cost || 0) / totalCost * 100) : 0);
            const barWidth = Math.max(pct * 0.8, 2);
            const barColor = pct > 30 ? '#ff4444' : pct > 15 ? '#ff8800' : '#58a6ff';
            return `<tr>
                <td>${{m.model_id || m.model || 'Unknown'}}</td>
                <td>$${{(m.cost || 0).toFixed(2)}}</td>
                <td>${{(m.tokens || 0).toLocaleString()}}</td>
                <td>
                    <div class="cost-bar-container">
                        <div class="cost-bar-bg"><div class="cost-bar" style="width:${{barWidth}}%;background:${{barColor}}"></div></div>
                        <span class="cost-bar-label">${{pct.toFixed(1)}}%</span>
                    </div>
                </td>
                <td>$${{(m.cost_per_1k_tokens || 0).toFixed(4)}}</td>
            </tr>`;
        }}).join('');
    }}

    function renderCostByProvider(data) {{
        const providers = data.providers || [];
        const tbody = document.getElementById('cost-by-provider-body');
        if (!tbody) return;

        const totalCost = providers.reduce((s, p) => s + (p.cost || 0), 0);

        tbody.innerHTML = providers.map(p => {{
            const pct = p.percentage != null ? p.percentage : (totalCost > 0 ? ((p.cost || 0) / totalCost * 100) : 0);
            const barWidth = Math.max(pct * 0.8, 2);
            const barColor = pct > 30 ? '#ff4444' : pct > 15 ? '#ff8800' : '#58a6ff';
            return `<tr>
                <td>${{p.provider || 'Unknown'}}</td>
                <td>$${{(p.cost || 0).toFixed(2)}}</td>
                <td>${{(p.tokens || 0).toLocaleString()}}</td>
                <td>
                    <div class="cost-bar-container">
                        <div class="cost-bar-bg"><div class="cost-bar" style="width:${{barWidth}}%;background:${{barColor}}"></div></div>
                        <span class="cost-bar-label">${{pct.toFixed(1)}}%</span>
                    </div>
                </td>
            </tr>`;
        }}).join('');
    }}

    document.addEventListener('DOMContentLoaded', () => {{
        startPolling();
        fetchCostData();
    }});
    document.addEventListener('visibilitychange', () => {{
        if (document.hidden) stopPolling();
        else startPolling();
    }});
    </script>
    <style>
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}
        
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: #0d1117;
            color: #c9d1d9;
            line-height: 1.6;
            padding: 20px;
        }}
        
        .header {{
            text-align: center;
            margin-bottom: 30px;
            padding: 20px;
            background: #161b22;
            border-radius: 8px;
            border: 1px solid #30363d;
        }}
        
        .header h1 {{
            color: #58a6ff;
            font-size: 2rem;
            margin-bottom: 10px;
        }}
        
        .header .timestamp {{
            color: #8b949e;
            font-size: 0.9rem;
        }}
        
        .stats-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 15px;
            margin-bottom: 30px;
        }}
        
        .stat-card {{
            background: #161b22;
            padding: 20px;
            border-radius: 8px;
            border: 1px solid #30363d;
            text-align: center;
        }}
        
        .stat-card h3 {{
            font-size: 2rem;
            color: #58a6ff;
            margin-bottom: 5px;
        }}
        
        .stat-card p {{
            color: #8b949e;
            font-size: 0.9rem;
        }}
        
        .stat-card.critical h3 {{
            color: #ff4444;
        }}
        
        .stat-card.warning h3 {{
            color: #ff8800;
        }}
        
        .stat-card.success h3 {{
            color: #44ff44;
        }}
        
        .section {{
            background: #161b22;
            border-radius: 8px;
            border: 1px solid #30363d;
            margin-bottom: 20px;
            overflow: hidden;
        }}
        
        .section-header {{
            background: #21262d;
            padding: 15px 20px;
            border-bottom: 1px solid #30363d;
        }}
        
        .section-header h2 {{
            color: #58a6ff;
            font-size: 1.2rem;
        }}
        
        .section-content {{
            padding: 20px;
        }}
        
        table {{
            width: 100%;
            border-collapse: collapse;
        }}
        
        th, td {{
            text-align: left;
            padding: 12px;
            border-bottom: 1px solid #30363d;
        }}
        
        th {{
            color: #8b949e;
            font-weight: 600;
            font-size: 0.85rem;
            text-transform: uppercase;
        }}
        
        tr:hover {{
            background: #21262d;
        }}
        
        .badge {{
            display: inline-block;
            padding: 4px 8px;
            border-radius: 4px;
            font-size: 0.75rem;
            font-weight: 600;
            color: white;
        }}
        
        .priority-indicator {{
            display: inline-block;
            width: 12px;
            height: 12px;
            border-radius: 50%;
            margin-right: 8px;
        }}
        
        .empty-state {{
            text-align: center;
            padding: 40px;
            color: #8b949e;
        }}
        
        .empty-state svg {{
            width: 48px;
            height: 48px;
            margin-bottom: 15px;
            opacity: 0.5;
        }}
        
        .two-column {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(400px, 1fr));
            gap: 20px;
        }}
        
        .service-indicator {{
            display: inline-block;
            width: 12px;
            height: 12px;
            border-radius: 50%;
            margin-right: 12px;
            flex-shrink: 0;
        }}
        
        .service-indicator.up {{
            background: #44ff44;
            box-shadow: 0 0 6px #44ff44;
        }}
        
        .service-indicator.down {{
            background: #ff4444;
            box-shadow: 0 0 6px #ff4444;
        }}
        
        .services-list {{
            display: flex;
            flex-direction: column;
            gap: 0;
        }}
        
        .service-item {{
            display: flex;
            align-items: center;
            padding: 14px 20px;
            border-bottom: 1px solid #30363d;
            font-size: 0.95rem;
        }}
        
        .service-item:last-child {{
            border-bottom: none;
        }}
        
        .service-item:hover {{
            background: #21262d;
        }}
        
        .service-name {{
            flex: 1;
            color: #c9d1d9;
        }}
        
        .service-status {{
            font-size: 0.8rem;
            font-weight: 600;
            text-transform: uppercase;
            color: #8b949e;
        }}
        
        .service-status.up {{
            color: #44ff44;
        }}
        
        .service-status.down {{
            color: #ff4444;
        }}
        
        @media (max-width: 768px) {{
            .two-column {{
                grid-template-columns: 1fr;
            }}
            
            .stats-grid {{
                grid-template-columns: repeat(2, 1fr);
            }}
            
            table {{
                font-size: 0.85rem;
            }}
            
            th, td {{
                padding: 8px;
            }}
        }}
        /* Cost Section Styles */
        .cost-summary-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
            gap: 12px;
            margin-bottom: 20px;
        }}
        .cost-card {{
            background: #0d1117;
            padding: 16px;
            border-radius: 8px;
            border: 1px solid #30363d;
            text-align: center;
        }}
        .cost-card .cost-value {{
            font-size: 1.6rem;
            font-weight: 700;
            color: #58a6ff;
        }}
        .cost-card .cost-label {{
            font-size: 0.8rem;
            color: #8b949e;
            margin-top: 4px;
        }}
        .cost-card.highlight .cost-value {{
            color: #44ff44;
        }}
        .cost-chart-container {{
            margin-bottom: 20px;
        }}
        .cost-chart-container canvas {{
            max-height: 250px;
        }}
        .cost-model-table th,
        .cost-model-table td {{
            font-size: 0.85rem;
        }}
        .cost-bar {{
            height: 18px;
            border-radius: 3px;
            min-width: 2px;
            transition: width 0.5s ease;
        }}
        .cost-bar-container {{
            display: flex;
            align-items: center;
            gap: 8px;
        }}
        .cost-bar-bg {{
            flex: 1;
            background: #21262d;
            border-radius: 3px;
            height: 18px;
            overflow: hidden;
        }}
        .cost-bar-label {{
            min-width: 70px;
            text-align: right;
            font-size: 0.8rem;
            color: #8b949e;
            font-weight: 600;
        }}
        .cost-subsection {{
            margin-top: 16px;
        }}
        .cost-subsection h3 {{
            color: #58a6ff;
            font-size: 1rem;
            margin-bottom: 12px;
        }}
    </style>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
</head>
<body>
    <div class="header">
        <h1>🔧 AIOps Dashboard</h1>
        <div class="timestamp">Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</div>
    </div>
    
    <div class="stats-grid">
        <div class="stat-card {'critical' if stats['critical_high_incidents'] > 0 else ''}">
            <h3>{stats['active_incidents']}</h3>
            <p>Active Incidents</p>
        </div>
        <div class="stat-card {'warning' if stats['critical_high_incidents'] > 0 else ''}">
            <h3>{stats['critical_high_incidents']}</h3>
            <p>Critical/High</p>
        </div>
        <div class="stat-card">
            <h3>{stats['open_problems']}</h3>
            <p>Open Problems</p>
        </div>
        <div class="stat-card {'warning' if stats['pending_approvals'] > 0 else ''}">
            <h3>{stats['pending_approvals']}</h3>
            <p>Pending Approvals</p>
        </div>
        <div class="stat-card">
            <h3>{stats['recent_patterns']}</h3>
            <p>Recent Patterns</p>
        </div>
        <div class="stat-card success">
            <h3>{stats['active_kedb_entries']}</h3>
            <p>KEDB Entries</p>
        </div>
        <div class="stat-card">
            <h3>{stats['incidents_today']}</h3>
            <p>Incidents Today</p>
        </div>
        <div class="stat-card">
            <h3>{stats['incidents_this_week']}</h3>
            <p>This Week</p>
        </div>
        <div class="stat-card services" onclick="window.location.href='/services';" style="cursor: pointer;">
            <h3>1</h3>
            <p>Services</p>
        </div>
        <div class="stat-card" onclick="window.location.href='/omi_notes';" style="cursor: pointer;">
            <h3 id="omi-notes-count">—</h3>
            <p>Omi Notes</p>
        </div>
        <div class="stat-card" onclick="window.location.href='/parking_lot';" style="cursor: pointer;">
            <h3 id="parking-lot-count">—</h3>
            <p>Parking Lot</p>
        </div>
        <div class="stat-card" onclick="window.location.href='/pipeline';" style="cursor: pointer;">
            <h3 id="pipeline-count">—</h3>
            <p>Pipeline</p>
        </div>
    </div>
    
    <div class="section">
        <div class="section-header">
            <h2>🔑 Key Services</h2>
        </div>
        <div class="section-content">
            <div class="services-list">
                {''.join([
                    f'<div class="service-item">'
                    f'<span class="service-indicator {"up" if svc["status"] == "up" else "down"}"></span>'
                    f'<span class="service-name">{svc["name"]}</span>'
                    f'<span class="service-status {"up" if svc["status"] == "up" else "down"}">{svc["status"].upper()}</span>'
                    f'</div>'
                    for svc in services
                ])}
            </div>
        </div>
    </div>
    
    <!-- Cost Section -->
    <div class="section">
        <div class="section-header">
            <h2>💰 Cost Analysis</h2>
        </div>
        <div class="section-content">
            <div class="cost-summary-grid" id="cost-summary">
                <div class="cost-card highlight"><div class="cost-value" id="cost-total">—</div><div class="cost-label">Total Cost (30 days)</div></div>
                <div class="cost-card"><div class="cost-value" id="cost-tokens">—</div><div class="cost-label">Total Tokens</div></div>
                <div class="cost-card"><div class="cost-value" id="cost-per-1k">—</div><div class="cost-label">Cost / 1K Tokens</div></div>
                <div class="cost-card"><div class="cost-value" id="cost-requests">—</div><div class="cost-label">Total Requests</div></div>
            </div>

            <div class="cost-chart-container">
                <canvas id="cost-history-chart"></canvas>
            </div>

            <div class="cost-subsection">
                <h3>Cost by Model</h3>
                <table class="cost-model-table" id="cost-by-model-table">
                    <thead><tr><th>Model</th><th>Cost</th><th>Tokens</th><th>% of Total</th><th>Cost / 1K</th></tr></thead>
                    <tbody id="cost-by-model-body"></tbody>
                </table>
            </div>

            <div class="cost-subsection">
                <h3>Cost by Provider</h3>
                <table class="cost-model-table" id="cost-by-provider-table">
                    <thead><tr><th>Provider</th><th>Cost</th><th>Tokens</th><th>% of Total</th></tr></thead>
                    <tbody id="cost-by-provider-body"></tbody>
                </table>
            </div>
        </div>
    </div>
    
    <div class="two-column">
        <div class="section">
            <div class="section-header">
                <h2>🚨 Active Incidents</h2>
            </div>
            <div class="section-content">
                {self._render_incidents_table(incidents)}
            </div>
        </div>
        
        <div class="section">
            <div class="section-header">
                <h2>⚠️ Open Problems</h2>
            </div>
            <div class="section-content">
                {self._render_problems_table(problems)}
            </div>
        </div>
    </div>
    
    <div class="two-column">
        <div class="section">
            <div class="section-header">
                <h2>📊 Recent Patterns</h2>
            </div>
            <div class="section-content">
                {self._render_patterns_table(patterns)}
            </div>
        </div>
        
        <div class="section">
            <div class="section-header">
                <h2>📚 Top KEDB Entries</h2>
            </div>
            <div class="section-content">
                {self._render_kedb_table(kedb)}
            </div>
        </div>
    </div>
    
    <div style="text-align: center; padding: 20px; color: #8b949e; font-size: 0.85rem;">
        <p>AIOps System v1.0 | Hermes Agent on Raspberry Pi 5</p>
        <p>Live polling active — updates every 30 seconds</p>
    </div>
</body>
</html>"""
        
        return html
    
    def _render_incidents_table(self, incidents: List[Dict]) -> str:
        """Render incidents table HTML."""
        if not incidents:
            return self._render_empty_state("No active incidents")
        
        rows = []
        for inc in incidents:
            priority_color = self._get_priority_color(inc['priority_score'])
            badge = self._get_status_badge(inc['status'])
            
            rows.append(f"""
                <tr>
                    <td>
                        <span class="priority-indicator" style="background: {priority_color}"></span>
                        {inc['id']}
                    </td>
                    <td>{inc['summary'][:40]}...</td>
                    <td>{badge}</td>
                    <td>{inc['escalated_to'] or '-'}</td>
                    <td>{inc['created_at'][:16]}</td>
                </tr>
            """)
        
        return f"""
            <table>
                <thead>
                    <tr>
                        <th>ID</th>
                        <th>Summary</th>
                        <th>Status</th>
                        <th>Assigned</th>
                        <th>Created</th>
                    </tr>
                </thead>
                <tbody>
                    {''.join(rows)}
                </tbody>
            </table>
        """
    
    def _render_problems_table(self, problems: List[Dict]) -> str:
        """Render problems table HTML."""
        if not problems:
            return self._render_empty_state("No open problems")
        
        rows = []
        for prob in problems:
            badge = self._get_status_badge(prob['status'])
            
            rows.append(f"""
                <tr>
                    <td>{prob['id']}</td>
                    <td>{prob['title'][:35]}...</td>
                    <td>{badge}</td>
                    <td>{prob['incident_count']}</td>
                    <td>{prob['root_cause_category'] or 'Unknown'}</td>
                </tr>
            """)
        
        return f"""
            <table>
                <thead>
                    <tr>
                        <th>ID</th>
                        <th>Title</th>
                        <th>Status</th>
                        <th>Incidents</th>
                        <th>Category</th>
                    </tr>
                </thead>
                <tbody>
                    {''.join(rows)}
                </tbody>
            </table>
        """
    
    def _render_patterns_table(self, patterns: List[Dict]) -> str:
        """Render patterns table HTML."""
        if not patterns:
            return self._render_empty_state("No recent patterns detected")
        
        rows = []
        for pat in patterns:
            status = "✓ Problem" if pat['problem_created'] else "Pending"
            component = pat['common_component'] or 'N/A'
            
            rows.append(f"""
                <tr>
                    <td>{pat['pattern_type']}</td>
                    <td>{component}</td>
                    <td>{pat['incident_count']}</td>
                    <td>{pat['first_seen'][:10]}</td>
                    <td>{status}</td>
                </tr>
            """)
        
        return f"""
            <table>
                <thead>
                    <tr>
                        <th>Type</th>
                        <th>Component</th>
                        <th>Count</th>
                        <th>First Seen</th>
                        <th>Status</th>
                    </tr>
                </thead>
                <tbody>
                    {''.join(rows)}
                </tbody>
            </table>
        """
    
    def _render_kedb_table(self, kedb: List[Dict]) -> str:
        """Render KEDB table HTML."""
        if not kedb:
            return self._render_empty_state("No active KEDB entries")
        
        rows = []
        for entry in kedb:
            rows.append(f"""
                <tr>
                    <td>{entry['error_signature'][:30]}...</td>
                    <td>{entry['component']}</td>
                    <td>{entry['symptoms'][:30]}...</td>
                    <td>{entry['lookup_count']}</td>
                </tr>
            """)
        
        return f"""
            <table>
                <thead>
                    <tr>
                        <th>Signature</th>
                        <th>Component</th>
                        <th>Symptoms</th>
                        <th>Lookups</th>
                    </tr>
                </thead>
                <tbody>
                    {''.join(rows)}
                </tbody>
            </table>
        """
    
    def _render_empty_state(self, message: str) -> str:
        """Render empty state HTML."""
        return f"""
            <div class="empty-state">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <circle cx="12" cy="12" r="10"/>
                    <path d="M12 6v6l4 2"/>
                </svg>
                <p>{message}</p>
            </div>
        """
    
    def save(self) -> str:
        """Generate and save dashboard."""
        html = self.generate()
        self.output_path.write_text(html)
        return str(self.output_path)


def generate_dashboard() -> str:
    """Convenience function to generate dashboard."""
    dashboard = AIOpsDashboard()
    return dashboard.save()


if __name__ == "__main__":
    path = generate_dashboard()
    print(f"Dashboard generated: {path}")