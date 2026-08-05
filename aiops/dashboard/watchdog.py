#!/usr/bin/env python3
"""
Unified Monitoring Watchdog

Checks:
- P5.1: ops-custodian process health (via service_health table or process check)
- P5.2: SI collector data freshness (>30 min stale)
- P5.3: Dashboard snapshot freshness (>10 min stale)
- P5.3: Dashboard server health endpoint

Alerts via Telegram DM (silent) or logs to security.db on failure.

Usage:
    python3 watchdog.py [--check-once]
    # Cron: */10 * * * *
"""

import argparse
import json
import logging
import os
import sqlite3
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

HERMES_ROOT = Path.home() / ".hermes"
OPS_DB = HERMES_ROOT / "ops_council" / "ops.db"
SEC_DB = HERMES_ROOT / "security_council" / "security.db"
SNAPSHOT_PATH = HERMES_ROOT / "dashboard" / "data" / "snapshot.json"
PIPELINE_PATH = HERMES_ROOT / "dashboard" / "data" / "pipeline.json"
DASHBOARD_HEALTH_URL = "http://localhost:8080/api/health"
LOG_DIR = HERMES_ROOT / "aiops" / "logs"

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(LOG_DIR / "watchdog.log"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
DEFAULT_CHAT_ID = os.getenv("TELEGRAM_OPS_CHANNEL", "-5484202803")


def send_telegram_alert(message: str) -> bool:
    """Send silent alert to main DM."""
    if not TELEGRAM_BOT_TOKEN:
        logger.warning("No TELEGRAM_BOT_TOKEN, skipping Telegram alert")
        return False
    
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": DEFAULT_CHAT_ID,
        "text": message,
        "parse_mode": "HTML",
        "disable_notification": True  # Silent — doesn't trigger sound
    }
    
    try:
        data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(
            url, data=data,
            headers={'Content-Type': 'application/json'},
            method='POST'
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            result = json.loads(resp.read().decode())
            return result.get('ok', False)
    except Exception as e:
        logger.error(f"Telegram alert failed: {e}")
        return False


def log_security_finding(component: str, severity: str, message: str):
    """Log finding to security.db as backup alert channel."""
    try:
        sec_db = sqlite3.connect(str(SEC_DB))
        cursor = sec_db.cursor()
        cursor.execute("""
            INSERT INTO security_findings 
            (finding_id, severity, category, title, description, agent_source, node, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            f"WATCHDOG-{datetime.now().strftime('%Y%m%d%H%M%S')}",
            severity,
            "watchdog",
            f"Watchdog: {component} failure",
            message,
            "watchdog",
            "hermes-node",
            "open"
        ))
        sec_db.commit()
        sec_db.close()
    except Exception as e:
        logger.error(f"Failed to log security finding: {e}")


def check_ops_custodian() -> tuple[bool, str]:
    """P5.1: Check if ops-custodian process is running."""
    try:
        result = subprocess.run(
            ["pgrep", "-f", "custodian.py"],
            capture_output=True, text=True
        )
        if result.returncode != 0:
            return False, "ops-custodian process not found"
        
        # Also check DB timestamp
        conn = sqlite3.connect(str(OPS_DB))
        cursor = conn.cursor()
        cursor.execute(
            "SELECT MAX(last_check_at) FROM service_health WHERE service_name = 'ops-custodian'"
        )
        row = cursor.fetchone()
        conn.close()
        
        if row and row[0]:
            last_check = datetime.fromisoformat(row[0])
            age_minutes = (datetime.now() - last_check).total_seconds() / 60
            if age_minutes > 15:
                return False, f"ops-custodian stale: {age_minutes:.0f}m since last check"
        
        return True, "ops-custodian healthy"
    except Exception as e:
        return False, f"ops-custodian check error: {e}"


def check_si_collector() -> tuple[bool, str]:
    """P5.2: Check if SI collector data in ops.db is fresh."""
    try:
        conn = sqlite3.connect(str(OPS_DB))
        cursor = conn.cursor()
        cursor.execute(
            "SELECT MAX(timestamp) FROM system_metrics WHERE node = 'hermes-si'"
        )
        row = cursor.fetchone()
        conn.close()
        
        if not row or not row[0]:
            return False, "No SI metrics found in ops.db"
        
        last_ts = datetime.fromisoformat(row[0])
        age_minutes = (datetime.now() - last_ts).total_seconds() / 60
        
        if age_minutes > 30:
            return False, f"SI collector stale: {age_minutes:.0f}m since last metric"
        
        return True, f"SI collector fresh ({age_minutes:.0f}m)"
    except Exception as e:
        return False, f"SI collector check error: {e}"


def check_dashboard_snapshot() -> tuple[bool, str]:
    """P5.3: Check if snapshot.json is fresh."""
    try:
        if not SNAPSHOT_PATH.exists():
            return False, "snapshot.json not found"
        
        mtime = datetime.fromtimestamp(SNAPSHOT_PATH.stat().st_mtime)
        age_minutes = (datetime.now() - mtime).total_seconds() / 60
        
        if age_minutes > 10:
            return False, f"snapshot.json stale: {age_minutes:.0f}m"
        
        return True, f"snapshot.json fresh ({age_minutes:.0f}m)"
    except Exception as e:
        return False, f"snapshot check error: {e}"


def check_dashboard_server() -> tuple[bool, str]:
    """P5.3: Check if dashboard server responds with healthy status."""
    try:
        req = urllib.request.Request(DASHBOARD_HEALTH_URL, method='GET')
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode())
            if data.get('healthy'):
                return True, f"Dashboard server healthy (snapshot {data.get('snapshot_age_minutes', '?')}m)"
            else:
                errors = ', '.join(data.get('errors', ['unknown']))
                return False, f"Dashboard server unhealthy: {errors}"
    except urllib.error.URLError:
        return False, "Dashboard server not responding (may not be running)"
    except Exception as e:
        return False, f"Dashboard server check error: {e}"


def check_pipeline_freshness() -> tuple[bool, str]:
    """Check if pipeline.json is fresh (< 10 min old)."""
    try:
        if not PIPELINE_PATH.exists():
            return False, "pipeline.json not found"

        mtime = datetime.fromtimestamp(PIPELINE_PATH.stat().st_mtime)
        age_minutes = (datetime.now() - mtime).total_seconds() / 60

        if age_minutes > 10:
            return False, f"pipeline.json stale: {age_minutes:.0f}m"

        return True, f"pipeline.json fresh ({age_minutes:.0f}m)"
    except Exception as e:
        return False, f"pipeline check error: {e}"


def check_the_map_freshness() -> tuple[bool, str]:
    """Check if the-map.json is fresh (< 5 min old)."""
    try:
        map_path = Path.home() / ".hermes" / "dashboard" / "data" / "the-map.json"
        if not map_path.exists():
            return False, "the-map.json not found"

        mtime = datetime.fromtimestamp(map_path.stat().st_mtime)
        age_minutes = (datetime.now() - mtime).total_seconds() / 60

        if age_minutes > 5:
            return False, f"the-map.json stale: {age_minutes:.0f}m"

        return True, f"the-map.json fresh ({age_minutes:.0f}m)"
    except Exception as e:
        return False, f"the-map check error: {e}"


def main():
    parser = argparse.ArgumentParser(description='Unified Monitoring Watchdog')
    parser.add_argument('--check-once', action='store_true', help='Run once and exit')
    args = parser.parse_args()
    
    checks = [
        # ("P5.1 ops-custodian", check_ops_custodian),  # Retired — absorbed by unified_collector + archivist
        ("P5.2 SI collector", check_si_collector),
        ("P5.3 snapshot", check_dashboard_snapshot),
        ("P5.3 dashboard server", check_dashboard_server),
        ("P5.4 pipeline data", check_pipeline_freshness),
        ("P5.5 the-map data", check_the_map_freshness),
    ]
    
    failures = []
    for name, check_fn in checks:
        ok, msg = check_fn()
        status = "✅" if ok else "❌"
        logger.info(f"{status} {name}: {msg}")
        if not ok:
            failures.append(f"{name}: {msg}")
    
    if failures:
        alert_msg = "🚨 <b>Watchdog Alert</b>\n\n" + "\n".join(f"• {f}" for f in failures)
        logger.warning(f"Watchdog detected {len(failures)} failures")
        
        # Try Telegram first
        telegram_ok = send_telegram_alert(alert_msg)
        
        # Fallback to security.db
        if not telegram_ok:
            log_security_finding(
                "watchdog", "high",
                "; ".join(failures)
            )
    else:
        logger.info("All watchdog checks passed")
    
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
