#!/usr/bin/env python3
"""
Gateway Liveness Probe (MON-2)
===============================

External watchdog that detects asyncio event-loop deadlocks by checking
whether the gateway is actually *processing* messages — not just whether
the process exists or the API is reachable.

The June 25 incident (INCIDENT-2026-06-25) had:
  - Process alive (systemctl is-active = active)
  - API reachable (getMe = ok)
  - But asyncio loop wedged — no updates being consumed

This probe detects that condition using two non-conflicting signals:
  1. getWebhookInfo.pending_update_count — queued updates the gateway
     hasn't consumed. Safe to call alongside long-polling (unlike getUpdates).
  2. agent.log file freshness — if the gateway is processing messages,
     it writes to agent.log. A stale log means the loop is hung.

If both signals are negative (pending updates climbing AND stale log),
the probe kills the gateway PID so systemd restarts it.

Does NOT modify Hermes core source — upgrade-safe, runs as standalone cron.

Alert delivery: Main DM only on kill action (silent on success).

Usage:
    python3 gateway_liveness_probe.py --check       # Run once (cron mode)
    python3 gateway_liveness_probe.py --status      # Show current status

Cron: */5 * * * * (every 5 minutes)

Origin: PARK-2026-25-06-0001 — Gateway Freeze Remediation
Incident: 2026-06-25 asyncio deadlock, PID 747830 never exited
"""

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, Optional

# Add shared event bus
sys.path.insert(0, str(Path.home() / ".hermes" / "playbooks" / "shared"))
try:
    import hermes_events
except ImportError:
    hermes_events = None

# ── Config ──────────────────────────────────────────────────────────────────

DB_PATH = Path.home() / ".hermes" / "ops_council" / "ops.db"
LOG_DIR = Path.home() / ".hermes" / "ops_council" / "logs"
ENV_PATH = Path.home() / ".hermes" / ".env"

# Gateway process identification
GATEWAY_PROC_PATTERN = r"hermes_cli\.main\s+gateway\s+run"

# Files to check for freshness
AGENT_LOG = Path.home() / ".hermes" / "logs" / "agent.log"
GATEWAY_LOG = Path.home() / ".hermes" / "logs" / "gateway.log"

# Thresholds
LOG_STALE_SECONDS = 300        # If log not modified in 5 min, gateway may be hung
                                 # (matches cron interval — if no writes since last
                                 # check AND pending updates climbing, it's a real hang)
PENDING_UPDATE_THRESHOLD = 1  # pending_update_count > 0 means queue is backing up
CONSECUTIVE_BREACHES_TO_KILL = 2  # Need 2 consecutive breaches (10 min) before killing
API_TIMEOUT = 10               # Seconds for API calls

# Telegram API
TELEGRAM_API = "https://api.telegram.org/bot{token}/{method}"

# Service health table constants
SERVICE_NAME = "gateway_liveness_probe"
NODE = "HERMES_NODE"

# ── Logging ─────────────────────────────────────────────────────────────────

LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = LOG_DIR / "gateway_liveness_probe.log"


def log(msg: str, level: str = "INFO") -> None:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    line = f"[{ts}] [{level}] {msg}"
    print(line)
    try:
        with open(LOG_FILE, "a") as f:
            f.write(line + "\n")
    except Exception:
        pass


# ── Credential loading ──────────────────────────────────────────────────────


def _load_env() -> Dict[str, str]:
    """Load key=value pairs from ~/.hermes/.env."""
    env = {}
    if not ENV_PATH.exists():
        return env
    with open(ENV_PATH, "r") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:]
            if "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def _get_bot_token() -> Optional[str]:
    """Read bot token from env file. Never log or expose it."""
    env = _load_env()
    token = env.get("TELEGRAM_BOT_TOKEN", os.environ.get("TELEGRAM_BOT_TOKEN", ""))
    return token if token else None


def _get_chat_id() -> Optional[str]:
    """Determine alert chat ID from env."""
    env = _load_env()
    for key in ("TELEGRAM_OPS_CHANNEL", "HEALTHCHECK_CHAT_ID", "TELEGRAM_CHAT_ID_CLEONARD23", "TELEGRAM_HOME_CHANNEL"):
        val = env.get(key, os.environ.get(key, ""))
        if val:
            return val
    return None


# ── Telegram API ────────────────────────────────────────────────────────────


def _telegram_api_call(token: str, method: str, timeout: int = API_TIMEOUT) -> Dict[str, Any]:
    """Make a Telegram Bot API GET call. Returns parsed JSON."""
    url = TELEGRAM_API.format(token=token, method=method)
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8") if e.fp else ""
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = {"ok": False, "description": body or str(e)}
        parsed["_http_status"] = e.code
        return parsed
    except Exception as e:
        return {"ok": False, "description": str(e)}


def _telegram_send_alert(token: str, chat_id: str, message: str) -> bool:
    """Send an alert message to the specified chat. Returns True on success."""
    url = TELEGRAM_API.format(token=token, method="sendMessage")
    payload = json.dumps({"chat_id": chat_id, "text": message, "parse_mode": "Markdown"}).encode()
    req = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=API_TIMEOUT) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            return result.get("ok", False)
    except Exception as e:
        log(f"Failed to send Telegram alert: {e}", "ERROR")
        return False


# ── Gateway PID detection ───────────────────────────────────────────────────


def find_gateway_pid() -> Optional[int]:
    """Find the Hermes gateway process PID."""
    try:
        result = subprocess.run(["ps", "aux"], capture_output=True, text=True, timeout=10)
        if result.returncode != 0:
            return None
        import re
        for line in result.stdout.splitlines():
            if re.search(GATEWAY_PROC_PATTERN, line) and "grep" not in line:
                parts = line.split()
                if len(parts) >= 2:
                    try:
                        return int(parts[1])
                    except ValueError:
                        continue
    except Exception:
        pass
    return None


# ── Signal 1: pending_update_count ─────────────────────────────────────────


def check_pending_updates(token: str) -> Dict[str, Any]:
    """
    Call getWebhookInfo to check pending_update_count.
    Safe to call alongside the gateway's long-polling — does NOT consume updates
    or conflict with getUpdates (unlike INCIDENT-2026-06-03 pattern).

    pending_update_count > 0 means Telegram has queued updates that the gateway
    hasn't fetched. If this persists, the gateway's event loop is wedged.
    """
    result = _telegram_api_call(token, "getWebhookInfo")

    if not result.get("ok"):
        return {
            "status": "unknown",
            "pending_count": -1,
            "error": f"getWebhookInfo failed: {result.get('description', 'unknown')}",
        }

    info = result.get("result", {})
    pending = info.get("pending_update_count", 0)

    return {
        "status": "up" if pending == 0 else "degraded",
        "pending_count": pending,
        "error": "" if pending == 0 else f"pending_update_count={pending}",
    }


# ── Signal 2: log file freshness ───────────────────────────────────────────


def check_log_freshness() -> Dict[str, Any]:
    """
    Check if the gateway is writing to its log files.
    If agent.log hasn't been modified in LOG_STALE_SECONDS, the gateway
    is likely hung — it's not processing any messages or writing any output.
    """
    now = time.time()
    results = {}

    for name, path in [("agent_log", AGENT_LOG), ("gateway_log", GATEWAY_LOG)]:
        if not path.exists():
            results[name] = {"exists": False, "age_seconds": -1, "stale": True}
            continue
        try:
            mtime = path.stat().st_mtime
            age = int(now - mtime)
            results[name] = {
                "exists": True,
                "age_seconds": age,
                "stale": age > LOG_STALE_SECONDS,
            }
        except Exception as e:
            results[name] = {"exists": True, "age_seconds": -1, "stale": True, "error": str(e)}

    # Consider it stale only if BOTH logs are stale
    # (gateway_log may stop writing during idle periods, but agent.log should
    # have periodic entries from cron-triggered agent loops)
    agent_stale = results["agent_log"]["stale"]
    gateway_stale = results["gateway_log"]["stale"]
    both_stale = agent_stale and gateway_stale

    return {
        "status": "up" if not both_stale else "down",
        "agent_log": results["agent_log"],
        "gateway_log": results["gateway_log"],
        "both_stale": both_stale,
        "error": "" if not both_stale else (
            f"agent.log stale ({results['agent_log']['age_seconds']}s), "
            f"gateway.log stale ({results['gateway_log']['age_seconds']}s)"
        ),
    }


# ── Database ────────────────────────────────────────────────────────────────


def ensure_schema() -> None:
    """Ensure service_health row exists for this monitor."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO service_health
                (service_name, display_name, check_type, check_target,
                 expected_result, last_check_at, last_status,
                 consecutive_failures, is_critical, alert_after_failures,
                 node, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                SERVICE_NAME,
                "Gateway Liveness Probe (MON-2)",
                "process",
                "getWebhookInfo.pending_update_count + log freshness",
                "pending=0 AND logs fresh",
                datetime.now(timezone.utc).isoformat(),
                "unknown",
                0,
                1,
                1,
                NODE,
                "unknown",
            ),
        )
        conn.commit()


def update_service_health(
    status: str,
    consecutive_failures: int,
    error_msg: str = "",
    details: str = "",
) -> None:
    """Update the service_health row."""
    now = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            UPDATE service_health SET
                last_check_at = ?,
                last_status = ?,
                last_error = ?,
                consecutive_failures = ?,
                status = ?
            WHERE service_name = ?
            """,
            (now, status, error_msg, consecutive_failures, status, SERVICE_NAME),
        )
        conn.commit()


def get_consecutive_failures() -> int:
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT consecutive_failures FROM service_health WHERE service_name = ?",
            (SERVICE_NAME,),
        ).fetchone()
        return row[0] if row else 0


# ── Kill + alert ────────────────────────────────────────────────────────────


def kill_gateway(gateway_pid: int, reason: str) -> bool:
    """
    Kill the gateway process so systemd restarts it.
    SIGTERM first, SIGKILL fallback after 5s.
    """
    log(f"KILLING gateway PID {gateway_pid}. Reason: {reason}", "CRITICAL")

    try:
        subprocess.run(["kill", "-TERM", str(gateway_pid)], timeout=10, capture_output=True)
        log(f"SIGTERM sent to PID {gateway_pid}", "CRITICAL")

        # Wait up to 5s for graceful shutdown
        time.sleep(5)

        # Check if process still exists
        try:
            os.kill(gateway_pid, 0)
            # Still alive — SIGKILL
            log(f"PID {gateway_pid} still alive after SIGTERM, sending SIGKILL", "CRITICAL")
            subprocess.run(["kill", "-KILL", str(gateway_pid)], timeout=10, capture_output=True)
        except ProcessLookupError:
            # Process already exited — good
            pass

        return True
    except Exception as e:
        log(f"Failed to kill gateway PID {gateway_pid}: {e}", "ERROR")
        return False


def send_alert_to_dm(token: str, chat_id: str, message: str) -> None:
    """Send alert to Chad's DM (only on kill action)."""
    success = _telegram_send_alert(token, chat_id, message)
    if success:
        log("Alert sent to DM", "INFO")
    else:
        log("Failed to send alert to DM", "ERROR")


# ── Main check ──────────────────────────────────────────────────────────────


def run_check() -> int:
    """
    Run a single liveness check.
    Returns 0 on healthy, 1 on alert/kill.
    """
    token = _get_bot_token()
    if not token:
        log("No TELEGRAM_BOT_TOKEN found — cannot run liveness probe", "ERROR")
        update_service_health("unknown", 0, "No bot token found")
        return 0

    # Find gateway PID
    gateway_pid = find_gateway_pid()
    if gateway_pid is None:
        log("Gateway process not found — marking as unknown", "WARN")
        update_service_health("unknown", 0, "Gateway process not found")
        return 0

    # Signal 1: pending_update_count
    pending_result = check_pending_updates(token)
    pending_count = pending_result["pending_count"]

    # Signal 2: log freshness
    log_result = check_log_freshness()

    # Evaluate
    pending_bad = pending_count > PENDING_UPDATE_THRESHOLD
    logs_stale = log_result["both_stale"]

    if not pending_bad and not logs_stale:
        # Healthy
        log(
            f"OK: pending_updates={pending_count}, "
            f"agent_log_age={log_result['agent_log']['age_seconds']}s, "
            f"gateway_log_age={log_result['gateway_log']['age_seconds']}s, "
            f"PID={gateway_pid}"
        )
        update_service_health("up", 0, "")
        return 0

    # One or both signals are bad
    # Only kill if BOTH are bad — single signal could be transient
    if pending_bad and logs_stale:
        # Gateway is hung — not processing updates AND not writing logs
        prev_failures = get_consecutive_failures()
        consecutive = prev_failures + 1

        reason = (
            f"Gateway hang detected: pending_updates={pending_count} (threshold={PENDING_UPDATE_THRESHOLD}), "
            f"agent_log stale ({log_result['agent_log']['age_seconds']}s), "
            f"gateway_log stale ({log_result['gateway_log']['age_seconds']}s). "
            f"Consecutive breaches: {consecutive}/{CONSECUTIVE_BREACHES_TO_KILL}"
        )
        log(f"ALERT: {reason}", "WARN")

        # Publish Valkey event
        if hermes_events:
            try:
                hermes_events.publish_service_failure(
                    service_name=SERVICE_NAME,
                    node=NODE,
                    consecutive_failures=consecutive,
                    last_status=f"pending={pending_count}, logs_stale",
                )
            except Exception as e:
                log(f"Valkey publish failed: {e}", "ERROR")

        if consecutive >= CONSECUTIVE_BREACHES_TO_KILL:
            # Kill the gateway
            killed = kill_gateway(gateway_pid, reason)

            # Alert to DM (only on kill)
            chat_id = _get_chat_id()
            if chat_id and killed:
                alert_msg = (
                    f"🚨 *MON-2: Gateway Liveness Probe*\n\n"
                    f"Gateway PID `{gateway_pid}` was killed and will be restarted by systemd.\n\n"
                    f"*Reason:* asyncio event loop hang detected\n"
                    f"• `pending_update_count` = {pending_count}\n"
                    f"• `agent.log` stale: {log_result['agent_log']['age_seconds']}s\n"
                    f"• `gateway.log` stale: {log_result['gateway_log']['age_seconds']}s\n"
                    f"• Consecutive breaches: {consecutive}\n\n"
                    f"_This is an automated recovery from PARK-2026-25-06-0001 (INCIDENT-2026-06-25)._"
                )
                send_alert_to_dm(token, chat_id, alert_msg)

            # Reset counter after kill
            update_service_health(
                "down", 0,
                f"{reason} | Gateway killed for restart",
            )
        else:
            update_service_health("down", consecutive, reason)

        return 1

    # Only one signal is bad — degraded but not killing
    if pending_bad:
        msg = f"Degraded: pending_updates={pending_count} but logs are fresh (age={log_result['agent_log']['age_seconds']}s)"
    else:
        msg = f"Degraded: logs stale ({log_result['agent_log']['age_seconds']}s) but pending_updates=0"

    log(msg, "WARN")
    update_service_health("degraded", 0, msg)
    return 0


def show_status() -> None:
    """Show current monitor status."""
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            """
            SELECT service_name, last_status, last_check_at,
                   consecutive_failures, last_error, is_critical
            FROM service_health WHERE service_name = ?
            """,
            (SERVICE_NAME,),
        ).fetchone()

    if not row:
        print("No liveness probe data found (run --check first)")
        return

    print("Gateway Liveness Probe (MON-2) Status")
    print(f"  Service:     {row[0]}")
    print(f"  Status:      {row[1]}")
    print(f"  Last Check:  {row[2]}")
    print(f"  Failures:    {row[3]}")
    print(f"  Last Error:  {row[4] or 'none'}")
    print(f"  Critical:    {'yes' if row[5] else 'no'}")

    # Live signals
    token = _get_bot_token()
    gateway_pid = find_gateway_pid()
    if gateway_pid:
        print(f"  Gateway PID: {gateway_pid}")
    else:
        print("  Gateway PID: not found")

    if token:
        pending = check_pending_updates(token)
        print(f"  Pending updates: {pending['pending_count']}")

    log_result = check_log_freshness()
    print(f"  agent.log age: {log_result['agent_log']['age_seconds']}s (stale={log_result['agent_log']['stale']})")
    print(f"  gateway.log age: {log_result['gateway_log']['age_seconds']}s (stale={log_result['gateway_log']['stale']})")
    print(f"  Kill threshold: {CONSECUTIVE_BREACHES_TO_KILL} consecutive breaches (10 min at */5 cron)")
    print(f"  Log stale threshold: {LOG_STALE_SECONDS}s")


# ── CLI ─────────────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(
        description="Gateway Liveness Probe (MON-2) — asyncio deadlock detection + auto-recovery"
    )
    parser.add_argument("--check", action="store_true", help="Run a single check (cron mode)")
    parser.add_argument("--status", action="store_true", help="Show current monitor status")
    args = parser.parse_args()

    if args.status:
        show_status()
        return

    if args.check or len(sys.argv) == 1:
        ensure_schema()
        exit_code = run_check()
        sys.exit(exit_code)

    parser.print_help()


if __name__ == "__main__":
    main()
