#!/usr/bin/env python3
"""
Hermes Operations Council - Workflow Monitor Agent
==================================================

Monitors Hermes cron-based workflows for health and creates
ops_findings + AIOps incidents when they fail.

Version: 1.0.0
"""

import os
import sys
import sqlite3
import json
import logging
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# ── Configuration ───────────────────────────────────────────────────────────

HERMES_HOME = Path.home() / ".hermes"
CRON_JOBS_FILE = HERMES_HOME / "cron" / "jobs.json"
CRON_OUTPUT_DIR = HERMES_HOME / "cron" / "output"
OPS_DB = HERMES_HOME / "ops_council" / "ops.db"
AIOPS_DB = HERMES_HOME / "aiops" / "database" / "aiops.db"

# Workflows to monitor: (job_id, name, expected_marker, schedule_desc)
MONITORED_WORKFLOWS = [
    (
        "6a67fd349180",
        "daily-briefing-morning",
        "daily_briefing.py morning",
        "06:30 daily",
    ),
    (
        "781799508311",
        "daily-briefing-evening",
        "daily_briefing.py evening",
        "20:30 daily",
    ),
]

# Health thresholds
MIN_OUTPUT_BYTES = 800  # Below this = likely empty/hallucinated
MAX_AGE_HOURS = 25  # For daily jobs


# ── Database Helpers ────────────────────────────────────────────────────────


def _get_ops_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(OPS_DB, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def _get_aiops_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(AIOPS_DB, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


# ── Job Discovery ───────────────────────────────────────────────────────────


def load_cron_jobs() -> Dict[str, dict]:
    """Load Hermes cron jobs indexed by job ID."""
    if not CRON_JOBS_FILE.exists():
        logger.warning("Cron jobs file not found: %s", CRON_JOBS_FILE)
        return {}
    logger.debug("Loading cron jobs from %s", CRON_JOBS_FILE)
    with open(CRON_JOBS_FILE) as f:
        data = json.load(f)
    jobs = data.get("jobs", [])
    logger.info("Loaded %d cron jobs", len(jobs))
    return {j["id"]: j for j in jobs}


def find_latest_output(job_id: str) -> Optional[Path]:
    """Find the most recent output file for a job."""
    out_dir = CRON_OUTPUT_DIR / job_id
    if not out_dir.exists():
        return None
    files = sorted(out_dir.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0] if files else None


# ── Health Checks ───────────────────────────────────────────────────────────


def check_workflow_health(job: dict, marker: str) -> Tuple[bool, List[str]]:
    """
    Check health of a single workflow.
    Returns (is_healthy, list_of_issues).
    """
    issues = []
    job_id = job.get("id", "unknown")
    name = job.get("name", "unknown")
    logger.debug("Checking health of workflow '%s' (job_id=%s)", name, job_id)

    # 1. Check last_status
    last_status = job.get("last_status")
    if last_status != "ok":
        logger.warning("Workflow '%s' last_status='%s' (expected 'ok')", name, last_status)
        issues.append(f"last_status='{last_status}' (expected 'ok')")

    # 2. Check last_run_at is recent
    last_run_at = job.get("last_run_at")
    if last_run_at:
        # Parse ISO datetime with timezone
        try:
            # Handle format like "2026-05-24T06:30:32.104024-05:00"
            run_time = datetime.fromisoformat(last_run_at)
            # Make naive now comparable
            age = datetime.now(run_time.tzinfo) - run_time
            if age > timedelta(hours=MAX_AGE_HOURS):
                logger.warning(
                    "Workflow '%s' last_run_at is %.1fh old (max %dh)",
                    name, age.total_seconds() / 3600, MAX_AGE_HOURS,
                )
                issues.append(
                    f"last_run_at is {age.total_seconds() / 3600:.1f}h old (max {MAX_AGE_HOURS}h)"
                )
        except Exception as e:
            logger.error("Workflow '%s' could not parse last_run_at '%s': %s", name, last_run_at, e)
            issues.append(f"Could not parse last_run_at '{last_run_at}': {e}")
    else:
        logger.warning("Workflow '%s' last_run_at is null", name)
        issues.append("last_run_at is null")

    # 3. Check output file exists and has content
    latest_file = find_latest_output(job_id)
    if not latest_file:
        logger.warning("Workflow '%s' no output file found in %s", name, CRON_OUTPUT_DIR / job_id)
        issues.append("No output file found")
    else:
        size = latest_file.stat().st_size
        logger.debug("Workflow '%s' output file %s is %d bytes", name, latest_file, size)
        if size < MIN_OUTPUT_BYTES:
            logger.warning(
                "Workflow '%s' output file too small (%d bytes, min %d)",
                name, size, MIN_OUTPUT_BYTES,
            )
            issues.append(
                f"Output file too small ({size} bytes, min {MIN_OUTPUT_BYTES})"
            )
        else:
            # 4. Check for expected marker in output
            content = latest_file.read_text(errors="ignore")
            if marker not in content:
                logger.warning(
                    "Workflow '%s' expected marker '%s' not found in output",
                    name, marker,
                )
                issues.append(f"Expected marker '{marker}' not found in output")

    is_healthy = len(issues) == 0
    logger.info(
        "Workflow '%s' health check result: healthy=%s, issues=%d",
        name, is_healthy, len(issues),
    )
    return is_healthy, issues


# ── Metrics & Findings ──────────────────────────────────────────────────────


def record_metric(metric_name: str, value: float, unit: str = "status") -> None:
    """Record a workflow health metric to ops.db system_metrics."""
    logger.debug("Recording metric %s=%s (%s)", metric_name, value, unit)
    with _get_ops_conn() as conn:
        conn.execute(
            """
            INSERT INTO system_metrics
                (metric_type, metric_name, value, unit, timestamp, node)
            VALUES (?, ?, ?, ?, datetime('now'), ?)
            """,
            ("workflow", metric_name, value, unit, "HERMES_NODE"),
        )
        conn.commit()


def _next_finding_id(prefix: str) -> str:
    """Generate next finding ID like OPS-BRF-MORN-001."""
    with _get_ops_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT finding_id FROM ops_findings WHERE finding_id LIKE ? ORDER BY finding_id DESC LIMIT 1",
            (f"{prefix}%",),
        )
        row = cursor.fetchone()
    if row:
        last = row["finding_id"]
        match = re.search(r"-(\d+)$", last)
        if match:
            num = int(match.group(1)) + 1
            return f"{prefix}{num:03d}"
    return f"{prefix}001"


def create_ops_finding(
    workflow_name: str,
    job_id: str,
    issues: List[str],
    severity: str = "high",
) -> Optional[str]:
    """Create an ops_finding for a failed workflow. Returns finding_id."""
    logger.info("Creating ops finding for workflow '%s' (job_id=%s)", workflow_name, job_id)
    # Deduplicate: check for existing open finding on same workflow
    with _get_ops_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT finding_id FROM ops_findings
            WHERE resource = ? AND status = 'open'
            """,
            (workflow_name,),
        )
        existing = cursor.fetchone()
        if existing:
            # Update existing finding with new detection time and issues
            finding_id = existing["finding_id"]
            logger.info("Updating existing ops finding %s for workflow '%s'", finding_id, workflow_name)
            cursor.execute(
                """
                UPDATE ops_findings
                SET detected_at = datetime('now'),
                    description = ?,
                    current_value = ?
                WHERE finding_id = ?
                """,
                (
                    f"Workflow '{workflow_name}' is unhealthy. Issues: {'; '.join(issues)}",
                    "failed",
                    finding_id,
                ),
            )
            conn.commit()
            return finding_id

        # Create new finding
        prefix = f"OPS-WF-{workflow_name.upper().replace('-', '_')}-"
        finding_id = _next_finding_id(prefix)
        logger.info("Creating new ops finding %s for workflow '%s'", finding_id, workflow_name)
        cursor.execute(
            """
            INSERT INTO ops_findings
                (finding_id, severity, category, status, title, description,
                 resource, current_value, detected_at, node)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'), ?)
            """,
            (
                finding_id,
                severity,
                "service",
                "open",
                f"Workflow '{workflow_name}' failed health check",
                f"Issues detected: {'; '.join(issues)}",
                workflow_name,
                "failed",
                "HERMES_NODE",
            ),
        )
        conn.commit()
        return finding_id


def resolve_ops_finding(workflow_name: str) -> None:
    """Mark any open finding for this workflow as resolved."""
    logger.info("Resolving open ops findings for workflow '%s'", workflow_name)
    with _get_ops_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE ops_findings
            SET status = 'resolved', resolved_at = datetime('now')
            WHERE resource = ? AND status = 'open'
            """,
            (workflow_name,),
        )
        conn.commit()


# ── AIOps Bridge ────────────────────────────────────────────────────────────


def _next_incident_id() -> str:
    """Generate next AIOps incident ID like 2026-05-24-INC000001."""
    today = datetime.now().strftime("%Y-%m-%d")
    with _get_aiops_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id FROM incidents WHERE id LIKE ? ORDER BY id DESC LIMIT 1",
            (f"{today}-%",),
        )
        row = cursor.fetchone()
    if row:
        last = row["id"]
        match = re.search(r"INC(\d+)$", last)
        if match:
            num = int(match.group(1)) + 1
            return f"{today}-INC{num:06d}"
    return f"{today}-INC000001"


def create_aiops_incident(
    workflow_name: str, job_id: str, issues: List[str], finding_id: str
) -> Optional[str]:
    """Create a MONITORING incident in AIOps for a critical workflow failure."""
    logger.info(
        "Creating AIOps incident for workflow '%s' (job_id=%s, finding_id=%s)",
        workflow_name, job_id, finding_id,
    )
    # Deduplicate: check for existing NEW/IN_PROGRESS incident on same workflow today
    today = datetime.now().strftime("%Y-%m-%d")
    with _get_aiops_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id FROM incidents
            WHERE detected_by = 'OPS-WORKFLOW-MONITOR'
              AND summary LIKE ?
              AND status IN ('NEW', 'IN_PROGRESS')
              AND detected_at >= datetime('now', '-24 hours')
            """,
            (f"%{workflow_name}%",),
        )
        existing = cursor.fetchone()
        if existing:
            logger.info("Reusing existing AIOps incident %s for workflow '%s'", existing["id"], workflow_name)
            return existing["id"]  # Already have an open incident

        incident_id = _next_incident_id()
        cursor.execute(
            """
            INSERT INTO incidents
                (id, incident_type, status, priority_score, summary, description,
                 detected_by, source_agent_id, detected_at, tags, impact)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'), ?, ?)
            """,
            (
                incident_id,
                "MONITORING",
                "NEW",
                70,  # HIGH
                f"Workflow '{workflow_name}' failed health check",
                f"Issues: {'; '.join(issues)}. Ops finding: {finding_id}",
                "OPS-WORKFLOW-MONITOR",
                job_id,
                json.dumps(["workflow", "daily-briefing", "cron"]),
                json.dumps(
                    {
                        "workflows": [workflow_name],
                        "processes": ["daily-briefing"],
                        "systems": ["hermes-cron"],
                    }
                ),
            ),
        )
        conn.commit()
        return incident_id


# ── Main ────────────────────────────────────────────────────────────────────


def run_check() -> Dict:
    """Run health checks on all monitored workflows."""
    logger.info("Starting workflow health check run")
    jobs = load_cron_jobs()
    results = {}

    for job_id, name, marker, schedule_desc in MONITORED_WORKFLOWS:
        job = jobs.get(job_id)
        if not job:
            logger.warning("Job %s ('%s') not found in cron jobs", job_id, name)
            results[name] = {
                "healthy": False,
                "issues": [f"Job {job_id} not found in cron jobs"],
                "job_id": job_id,
            }
            record_metric(f"workflow_{name.replace('-', '_')}_health", 0.0)
            continue

        is_healthy, issues = check_workflow_health(job, marker)
        results[name] = {
            "healthy": is_healthy,
            "issues": issues,
            "job_id": job_id,
            "last_run_at": job.get("last_run_at"),
            "last_status": job.get("last_status"),
        }

        metric_name = f"workflow_{name.replace('-', '_')}_health"
        record_metric(metric_name, 1.0 if is_healthy else 0.0)

        if not is_healthy:
            finding_id = create_ops_finding(name, job_id, issues)
            incident_id = create_aiops_incident(name, job_id, issues, finding_id)
            results[name]["finding_id"] = finding_id
            results[name]["incident_id"] = incident_id
            logger.error(
                "Workflow '%s' UNHEALTHY — finding=%s incident=%s issues=%s",
                name, finding_id, incident_id, issues,
            )
            print(f"❌ {name}: UNHEALTHY")
            for issue in issues:
                print(f"   - {issue}")
            print(f"   → Finding: {finding_id}, Incident: {incident_id}")
        else:
            resolve_ops_finding(name)
            logger.info("Workflow '%s' HEALTHY", name)
            print(f"✅ {name}: HEALTHY")

    return results


def main() -> int:
    logger.info("Workflow Monitor starting")
    print(f"Workflow Monitor Check — {datetime.now().isoformat()}")
    print("=" * 50)
    results = run_check()

    unhealthy = [n for n, r in results.items() if not r["healthy"]]
    if unhealthy:
        logger.error("%d workflow(s) unhealthy: %s", len(unhealthy), ", ".join(unhealthy))
        print(f"\n⚠️  {len(unhealthy)} workflow(s) unhealthy: {', '.join(unhealthy)}")
        return 1
    else:
        logger.info("All %d monitored workflows healthy", len(results))
        print(f"\n✅ All workflows healthy")
        return 0


if __name__ == "__main__":
    sys.exit(main())
