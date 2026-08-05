#!/usr/bin/env python3
"""
AIOps Dashboard HTTP Server

Serves the AIOps dashboard with live data polling.
- Serves static dashboard HTML
- Provides /api/snapshot endpoint for live data
- Provides /api/health endpoint for watchdog checks

Usage:
    python3 dashboard_server.py [--port 8080] [--data-dir ~/.hermes/dashboard/data]
"""

import argparse
import json
import logging
import os
import sys
from datetime import datetime
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

HERMES_ROOT = Path.home() / ".hermes"
DEFAULT_DATA_DIR = HERMES_ROOT / "dashboard" / "data"
DEFAULT_PORT = 8080

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s'
)
logger = logging.getLogger(__name__)


class DashboardHandler(SimpleHTTPRequestHandler):
    """Custom HTTP handler for dashboard API endpoints."""
    
    data_dir = DEFAULT_DATA_DIR
    
    def log_message(self, format, *args):
        """Suppress default access logs; use logger instead."""
        logger.debug(format % args)
    
    def do_GET(self):
        """Handle GET requests."""
        if self.path == '/api/snapshot':
            self._serve_snapshot()
        elif self.path == '/api/health':
            self._serve_health()
        elif self.path == '/api/services':
            self._serve_services()
        elif self.path == '/api/projects':
            self._serve_api_projects()
        elif self.path == '/api/parking-lot':
            self._serve_api_parking_lot()
        elif self.path == '/api/pipeline':
            self._serve_api_pipeline()
        elif self.path == '/api/omi_notes':
            self._serve_api_omi_notes()
        elif self.path == '/api/fanin':
            self._serve_api_fanin()
        elif self.path == '/services':
            self._serve_services_page()
        elif self.path == '/pipeline':
            self._serve_pipeline_page()
        elif self.path == '/omi_notes':
            self._serve_omi_notes_page()
        elif self.path == '/parking_lot':
            self._serve_parking_lot_page()
        elif self.path == '/fanin':
            self._serve_fanin_page()
        elif self.path.startswith('/reports/'):
            self._serve_report(self.path)
        elif self.path == '/':
            self._serve_dashboard()
        else:
            super().do_GET()
    
    def _serve_snapshot(self):
        """Serve the latest snapshot.json."""
        snapshot_path = self.data_dir / "snapshot.json"
        
        try:
            if not snapshot_path.exists():
                self._send_json({"error": "snapshot not found"}, 404)
                return
            
            with open(snapshot_path) as f:
                data = json.load(f)
            
            # Add server timestamp
            data["server_time"] = datetime.now().isoformat()
            self._send_json(data)
            
        except json.JSONDecodeError:
            self._send_json({"error": "invalid snapshot JSON"}, 500)
        except Exception as e:
            logger.error(f"Error serving snapshot: {e}")
            self._send_json({"error": str(e)}, 500)
    
    def _serve_health(self):
        """Serve health check endpoint for watchdog."""
        snapshot_path = self.data_dir / "snapshot.json"
        
        healthy = True
        errors = []
        snapshot_age_minutes = None
        
        if snapshot_path.exists():
            mtime = datetime.fromtimestamp(snapshot_path.stat().st_mtime)
            age = (datetime.now() - mtime).total_seconds() / 60
            snapshot_age_minutes = round(age, 1)
            if age > 600:  # 10 minutes
                healthy = False
                errors.append(f"snapshot stale: {snapshot_age_minutes}m")
        else:
            healthy = False
            errors.append("snapshot missing")
        
        self._send_json({
            "healthy": healthy,
            "snapshot_age_minutes": snapshot_age_minutes,
            "errors": errors,
            "timestamp": datetime.now().isoformat()
        }, 200 if healthy else 503)
    
    def _serve_dashboard(self):
        """Serve the dashboard HTML."""
        dashboard_path = Path(__file__).parent / "index.html"
        
        if not dashboard_path.exists():
            self._send_json({"error": "dashboard not found"}, 404)
            return
        
        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        
        with open(dashboard_path, 'rb') as f:
            self.wfile.write(f.read())
    
    def _serve_services(self):
        """Serve the services.json API endpoint."""
        services_path = self.data_dir / "services.json"
        
        try:
            if not services_path.exists():
                self._send_json({"error": "services registry not found"}, 404)
                return
            
            with open(services_path) as f:
                data = json.load(f)
            
            # Add server timestamp
            data["server_time"] = datetime.now().isoformat()
            self._send_json(data)
            
        except json.JSONDecodeError:
            self._send_json({"error": "invalid services JSON"}, 500)
        except Exception as e:
            logger.error(f"Error serving services: {e}")
            self._send_json({"error": str(e)}, 500)
    
    def _serve_services_page(self):
        """Serve the services page HTML."""
        services_path = Path(__file__).parent / "services.html"
        
        if not services_path.exists():
            self._send_json({"error": "services page not found"}, 404)
            return
        
        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        
        with open(services_path, 'rb') as f:
            self.wfile.write(f.read())
    
    def _serve_pipeline_page(self):
        """Serve the project pipeline dashboard HTML."""
        pipeline_path = Path(__file__).parent / "projects.html"

        if not pipeline_path.exists():
            self._send_json({"error": "pipeline page not found"}, 404)
            return

        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()

        with open(pipeline_path, 'rb') as f:
            self.wfile.write(f.read())
    
    def _serve_omi_notes_page(self):
        """Serve the Omi Notes dashboard HTML."""
        notes_path = Path(__file__).parent / "omi_notes.html"

        if not notes_path.exists():
            self._send_json({"error": "omi_notes page not found"}, 404)
            return

        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()

        with open(notes_path, 'rb') as f:
            self.wfile.write(f.read())

    def _serve_parking_lot_page(self):
        """Serve the Parking Lot dashboard HTML."""
        pl_path = Path(__file__).parent / "parking_lot.html"

        if not pl_path.exists():
            self._send_json({"error": "parking_lot page not found"}, 404)
            return

        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()

        with open(pl_path, 'rb') as f:
            self.wfile.write(f.read())

    def _serve_api_omi_notes(self):
        """Serve Omi Notes data from JSON file."""
        data_path = self.data_dir / "omi_notes.json"
        try:
            if not data_path.exists():
                self._send_json({"error": "omi_notes data not found"}, 404)
                return
            with open(data_path) as f:
                data = json.load(f)
            data["server_time"] = datetime.now().isoformat()
            self._send_json(data)
        except json.JSONDecodeError:
            self._send_json({"error": "invalid JSON"}, 500)
        except Exception as e:
            self._send_json({"error": str(e)}, 500)
    
    def _serve_report(self, path):
        """Serve a research report HTML or audio file from the reports/ directory."""
        # Sanitize path — only allow filenames, no directory traversal
        report_name = path.replace('/reports/', '').replace('..', '').strip('/')
        report_path = Path(__file__).parent / "reports" / report_name
        
        if not report_path.exists():
            self._send_json({"error": "report not found"}, 404)
            return

        # Set content type based on extension
        ext = report_path.suffix.lower()
        content_types = {
            '.html': 'text/html',
            '.mp3': 'audio/mpeg',
        }
        content_type = content_types.get(ext, 'application/octet-stream')

        self.send_response(200)
        self.send_header('Content-Type', content_type)
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()

        with open(report_path, 'rb') as f:
            self.wfile.write(f.read())

    def _serve_api_projects(self):
        """Query PMOrg SQLite database and return projects with epics/tasks."""
        import sqlite3

        db_path = HERMES_ROOT / "research_council" / "research.db"

        try:
            if not db_path.exists():
                self._send_json({"error": "PMOrg database not found"}, 404)
                return

            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()

            # Query all projects
            cur.execute("""
                SELECT project_id, project_name, pattern_type, status,
                       description, created_by, epic_count, start_date,
                       target_date, actual_end_date
                FROM pm_projects
                ORDER BY created_at DESC
            """)
            project_rows = cur.fetchall()

            projects = []
            status_counts = {}
            total_epics = 0
            total_tasks = 0

            for prow in project_rows:
                project = dict(prow)

                # Normalize status
                raw_status = project.get('status', 'proposed')

                # Query epics for this project
                cur.execute("""
                    SELECT epic_id, epic_name, pattern_stage, status,
                           assigned_council, estimated_hours, actual_hours,
                           start_date, completed_date, notes
                    FROM pm_epics
                    WHERE project_id = ?
                    ORDER BY created_at ASC
                """, (project['project_id'],))
                epic_rows = cur.fetchall()

                epics = []
                epic_status_counts = {'completed': 0, 'in_progress': 0, 'pending': 0}

                for erow in epic_rows:
                    epic = dict(erow)
                    # Normalize epic status
                    raw_epic_status = epic.get('status', 'backlog')
                    if raw_epic_status in ('done',):
                        epic['status_normalized'] = 'completed'
                    elif raw_epic_status in ('started',):
                        epic['status_normalized'] = 'in_progress'
                    else:
                        epic['status_normalized'] = raw_epic_status

                    # Query tasks for this epic
                    cur.execute("""
                        SELECT task_id, task_name, status, agent_tag, notes
                        FROM pm_tasks
                        WHERE epic_id = ?
                        ORDER BY created_at ASC
                    """, (epic['epic_id'],))
                    task_rows = cur.fetchall()
                    epic['tasks'] = [dict(t) for t in task_rows]

                    # Count
                    if epic['status_normalized'] == 'completed':
                        epic_status_counts['completed'] += 1
                    elif epic['status_normalized'] == 'in_progress':
                        epic_status_counts['in_progress'] += 1
                    else:
                        epic_status_counts['pending'] += 1

                    total_tasks += len(epic['tasks'])
                    epics.append(epic)

                total_epics += len(epics)

                project['epics'] = epics
                project['progress'] = {
                    'epics_total': len(epics),
                    'epics_completed': epic_status_counts['completed'],
                    'epics_in_progress': epic_status_counts['in_progress'],
                    'epics_pending': epic_status_counts['pending'],
                    'tasks_total': sum(len(e['tasks']) for e in epics),
                    'tasks_completed': sum(1 for e in epics for t in e['tasks'] if t.get('status') == 'completed')
                }

                # Track status counts
                status_counts[raw_status] = status_counts.get(raw_status, 0) + 1

                projects.append(project)

            conn.close()

            response = {
                "projects": projects,
                "summary": {
                    "total_projects": len(projects),
                    "by_status": status_counts,
                    "total_epics": total_epics,
                    "total_tasks": total_tasks
                },
                "server_time": datetime.now().isoformat()
            }

            self._send_json(response)

        except Exception as e:
            logger.error(f"Error serving projects API: {e}")
            self._send_json({"error": str(e)}, 500)

    def _serve_api_parking_lot(self):
        """Serve parking lot data from pipeline.json (generated by pipeline_bridge.py)."""
        pipeline_path = self.data_dir / "pipeline.json"

        try:
            if not pipeline_path.exists():
                self._send_json({
                    "items": [],
                    "archive": [],
                    "summary": {"total_active": 0, "total_archived": 0, "by_status": {}},
                    "error": "pipeline data not found — bridge may not have run yet"
                }, 200)
                return

            with open(pipeline_path) as f:
                data = json.load(f)

            # Extract parking_lot section
            parking_lot = data.get("parking_lot", data)
            parking_lot["server_time"] = datetime.now().isoformat()

            self._send_json(parking_lot)

        except json.JSONDecodeError:
            self._send_json({"error": "invalid pipeline JSON"}, 500)
        except Exception as e:
            logger.error(f"Error serving parking lot API: {e}")
            self._send_json({"error": str(e)}, 500)

    def _serve_api_pipeline(self):
        """Combined endpoint: returns both projects and parking lot data in one call."""
        import sqlite3

        db_path = HERMES_ROOT / "research_council" / "research.db"
        pipeline_path = self.data_dir / "pipeline.json"

        response = {
            "projects": {"projects": [], "summary": {}},
            "parking_lot": {"items": [], "archive": [], "summary": {}},
            "server_time": datetime.now().isoformat()
        }

        # --- Projects (live SQLite query) ---
        try:
            if db_path.exists():
                conn = sqlite3.connect(str(db_path))
                conn.row_factory = sqlite3.Row
                cur = conn.cursor()

                cur.execute("""
                    SELECT project_id, project_name, pattern_type, status,
                           description, created_by, epic_count, start_date,
                           target_date, actual_end_date
                    FROM pm_projects
                    ORDER BY created_at DESC
                """)
                project_rows = cur.fetchall()

                projects = []
                status_counts = {}
                total_epics = 0
                total_tasks = 0

                for prow in project_rows:
                    project = dict(prow)
                    raw_status = project.get('status', 'proposed')

                    cur.execute("""
                        SELECT epic_id, epic_name, pattern_stage, status,
                               assigned_council, estimated_hours, actual_hours,
                               start_date, completed_date, notes
                        FROM pm_epics
                        WHERE project_id = ?
                        ORDER BY created_at ASC
                    """, (project['project_id'],))
                    epic_rows = cur.fetchall()

                    epics = []
                    for erow in epic_rows:
                        epic = dict(erow)
                        raw_epic_status = epic.get('status', 'backlog')
                        if raw_epic_status in ('done',):
                            epic['status_normalized'] = 'completed'
                        elif raw_epic_status in ('started',):
                            epic['status_normalized'] = 'in_progress'
                        else:
                            epic['status_normalized'] = raw_epic_status

                        cur.execute("""
                            SELECT task_id, task_name, status, agent_tag, notes
                            FROM pm_tasks
                            WHERE epic_id = ?
                            ORDER BY created_at ASC
                        """, (epic['epic_id'],))
                        task_rows = cur.fetchall()
                        epic['tasks'] = [dict(t) for t in task_rows]
                        total_tasks += len(epic['tasks'])
                        epics.append(epic)

                    total_epics += len(epics)
                    project['epics'] = epics
                    project['progress'] = {
                        'epics_total': len(epics),
                        'epics_completed': sum(1 for e in epics if e.get('status_normalized') == 'completed'),
                        'epics_in_progress': sum(1 for e in epics if e.get('status_normalized') == 'in_progress'),
                        'tasks_total': sum(len(e['tasks']) for e in epics),
                        'tasks_completed': sum(1 for e in epics for t in e['tasks'] if t.get('status') == 'completed')
                    }
                    status_counts[raw_status] = status_counts.get(raw_status, 0) + 1
                    projects.append(project)

                conn.close()

                response["projects"] = {
                    "projects": projects,
                    "summary": {
                        "total_projects": len(projects),
                        "by_status": status_counts,
                        "total_epics": total_epics,
                        "total_tasks": total_tasks
                    }
                }
        except Exception as e:
            logger.error(f"Error querying projects for pipeline API: {e}")
            response["projects"] = {"error": str(e)}

        # --- Parking Lot (from pipeline.json) ---
        try:
            if pipeline_path.exists():
                with open(pipeline_path) as f:
                    pdata = json.load(f)
                response["parking_lot"] = pdata.get("parking_lot", pdata)
            else:
                response["parking_lot"] = {
                    "items": [],
                    "archive": [],
                    "summary": {"total_active": 0, "total_archived": 0, "by_status": {}},
                    "note": "pipeline.json not found — run pipeline_bridge.py"
                }
        except Exception as e:
            logger.error(f"Error reading pipeline.json: {e}")
            response["parking_lot"] = {"error": str(e)}

        self._send_json(response)

    def _serve_fanin_page(self):
        """Serve the Dependency Analysis dashboard HTML."""
        fanin_path = Path(__file__).parent / "fanin.html"

        if not fanin_path.exists():
            self._send_json({"error": "fanin page not found"}, 404)
            return

        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()

        with open(fanin_path, 'rb') as f:
            self.wfile.write(f.read())

    def _serve_api_fanin(self):
        """Serve Fan-in dependency analysis data from JSON file."""
        data_path = self.data_dir / "fanin-dependency.json"
        try:
            if not data_path.exists():
                self._send_json({"error": "fanin dependency data not found — run fanin_dependency_bridge.py"}, 404)
                return
            with open(data_path) as f:
                data = json.load(f)
            data["server_time"] = datetime.now().isoformat()
            self._send_json(data)
        except json.JSONDecodeError:
            self._send_json({"error": "invalid JSON"}, 500)
        except Exception as e:
            self._send_json({"error": str(e)}, 500)

    def _send_json(self, data, status=200):
        """Send JSON response."""
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())


def main():
    parser = argparse.ArgumentParser(description='AIOps Dashboard Server')
    parser.add_argument('--port', type=int, default=DEFAULT_PORT, help='Port to listen on')
    parser.add_argument('--data-dir', type=str, default=str(DEFAULT_DATA_DIR), help='Data directory')
    parser.add_argument('--dashboard-dir', type=str, default=str(HERMES_ROOT / "aiops" / "dashboard"), help='Dashboard HTML directory')
    args = parser.parse_args()
    
    DashboardHandler.data_dir = Path(args.data_dir)
    
    # Change to dashboard directory so static files are served correctly
    os.chdir(args.dashboard_dir)
    
    server = HTTPServer(('0.0.0.0', args.port), DashboardHandler)
    logger.info(f"Dashboard server running on http://0.0.0.0:{args.port}")
    logger.info(f"Data directory: {DashboardHandler.data_dir}")
    logger.info(f"Dashboard directory: {args.dashboard_dir}")
    
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Shutting down...")
        server.shutdown()


if __name__ == '__main__':
    main()
