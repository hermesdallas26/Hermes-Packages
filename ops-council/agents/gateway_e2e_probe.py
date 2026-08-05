#!/usr/bin/env python3
"""
Hermes Gateway E2E Probe
========================

End-to-end health check for the Telegram gateway bot:
  1) API reachability (getMe)
  2) Outbound API path (sendChatAction — silent, no notification)
  3) Token validity (getMe) + passive gateway conflict detection from logs

Records results to ops.db e2e_health table.
Supports cron execution via --check (exits non-zero on failure).
Supports Valkey event publication via --publish.

Version: 1.1.0
"""

import argparse
import concurrent.futures
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, Optional

import urllib.request
import urllib.error

# Add shared event bus
sys.path.insert(0, str(Path.home() / ".hermes" / "playbooks" / "shared"))
import hermes_events

DB_PATH = Path.home() / ".hermes" / "ops_council" / "ops.db"
ENV_PATH = Path.home() / ".hermes" / ".env"

TELEGRAM_API = "https://api.telegram.org/bot{token}/{method}"

# Configurable via environment
HEALTHCHECK_CHAT_ID = os.environ.get("HEALTHCHECK_CHAT_ID", "")


def _load_env() -> Dict[str, str]:
    """Load key=value pairs from ~/.hermes/.env if they are exported or plain."""
    env = {}
    if not ENV_PATH.exists():
        return env
    with open(ENV_PATH, "r") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            # Handle "export KEY=VALUE" and "KEY=VALUE"
            if line.startswith("export "):
                line = line[7:]
            if "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def _get_bot_token() -> Optional[str]:
    """Read bot token from env file. Never log or return in output."""
    env = _load_env()
    token = env.get("TELEGRAM_BOT_TOKEN", os.environ.get("TELEGRAM_BOT_TOKEN", ""))
    return token if token else None


def _get_chat_id() -> Optional[str]:
    """Determine healthcheck chat ID from env."""
    global HEALTHCHECK_CHAT_ID
    if HEALTHCHECK_CHAT_ID:
        return HEALTHCHECK_CHAT_ID
    env = _load_env()
    for key in ("HEALTHCHECK_CHAT_ID", "TELEGRAM_CHAT_ID_CLEONARD23", "TELEGRAM_HOME_CHANNEL"):
        val = env.get(key, os.environ.get(key, ""))
        if val:
            return val
    return None


def _telegram_api_call(token: str, method: str, payload: Optional[Dict[str, Any]] = None, timeout: int = 15) -> Dict[str, Any]:
    """Make a Telegram Bot API call. Returns parsed JSON or raises on failure."""
    url = TELEGRAM_API.format(token=token, method=method)
    data = None
    if payload:
        data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST" if data else "GET",
    )

    start = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            latency_ms = int((time.time() - start) * 1000)
            result = json.loads(body)
            result["_latency_ms"] = latency_ms
            return result
    except urllib.error.HTTPError as e:
        latency_ms = int((time.time() - start) * 1000)
        body = e.read().decode("utf-8") if e.fp else ""
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = {"ok": False, "description": body or str(e)}
        parsed["_latency_ms"] = latency_ms
        parsed["_http_status"] = e.code
        return parsed
    except Exception as e:
        latency_ms = int((time.time() - start) * 1000)
        return {"ok": False, "description": str(e), "_latency_ms": latency_ms}


def _init_db() -> None:
    """Ensure e2e_health table exists."""
    with sqlite3.connect(str(DB_PATH), timeout=10.0) as conn:
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS e2e_health (
                check_name TEXT PRIMARY KEY,
                status TEXT CHECK (status IN ('up', 'down', 'degraded', 'unknown')),
                latency_ms INTEGER,
                last_check TEXT,
                error_message TEXT,
                details_json TEXT
            )
        """)
        conn.commit()


def _record_result(check_name: str, status: str, latency_ms: int, error: str, details: Dict[str, Any]) -> None:
    """Upsert a result row into e2e_health."""
    now = datetime.now(timezone.utc).isoformat()
    details_json = json.dumps(details, default=str)
    with sqlite3.connect(str(DB_PATH), timeout=10.0) as conn:
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.execute("""
            INSERT INTO e2e_health (check_name, status, latency_ms, last_check, error_message, details_json)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(check_name) DO UPDATE SET
                status = excluded.status,
                latency_ms = excluded.latency_ms,
                last_check = excluded.last_check,
                error_message = excluded.error_message,
                details_json = excluded.details_json
        """, (check_name, status, latency_ms, now, error, details_json))
        conn.commit()


def _publish_event(check_name: str, status: str, error: str, details: Dict[str, Any]) -> None:
    """Publish a Valkey event for down/degraded status."""
    if status not in ("down", "degraded"):
        return
    hermes_events.publish_ops_notification(
        message=f"Gateway E2E probe '{check_name}' is {status}: {error or 'No error details'}",
        level="warning" if status == "degraded" else "critical",
        channel="ops_alerts",
    )


def check_api_reachability(token: str) -> Dict[str, Any]:
    """Check 1: Telegram getMe — verifies API reachability and token validity."""
    result = _telegram_api_call(token, "getMe")
    latency_ms = result.get("_latency_ms", 0)

    if result.get("ok"):
        bot_info = result.get("result", {})
        details = {
            "bot_username": bot_info.get("username"),
            "bot_id": bot_info.get("id"),
            "is_bot": bot_info.get("is_bot"),
            "latency_ms": latency_ms,
        }
        return {
            "check_name": "telegram_api_reachability",
            "status": "up",
            "latency_ms": latency_ms,
            "error": "",
            "details": details,
        }
    else:
        desc = result.get("description", "Unknown API error")
        http_status = result.get("_http_status", "")
        error_msg = f"getMe failed: {desc}"
        if http_status:
            error_msg += f" (HTTP {http_status})"
        return {
            "check_name": "telegram_api_reachability",
            "status": "down",
            "latency_ms": latency_ms,
            "error": error_msg,
            "details": {"description": desc, "http_status": http_status, "latency_ms": latency_ms},
        }


def check_outbound_message(token: str, chat_id: Optional[str]) -> Dict[str, Any]:
    """Check 2: sendChatAction — verifies outbound API path without message notifications.

    Uses sendChatAction(action="typing") instead of sendMessage to avoid triggering
    user-visible Telegram notifications or ghost messages. Completely silent while
    still verifying API auth and chat-scope access.
    """
    if not chat_id:
        return {
            "check_name": "telegram_outbound_message",
            "status": "unknown",
            "latency_ms": 0,
            "error": "No HEALTHCHECK_CHAT_ID configured; skipping sendChatAction test",
            "details": {"configured": False},
        }

    payload = {
        "chat_id": chat_id,
        "action": "typing",
    }
    result = _telegram_api_call(token, "sendChatAction", payload)
    latency_ms = result.get("_latency_ms", 0)

    if result.get("ok"):
        return {
            "check_name": "telegram_outbound_message",
            "status": "up",
            "latency_ms": latency_ms,
            "error": "",
            "details": {"method": "sendChatAction", "latency_ms": latency_ms},
        }
    else:
        desc = result.get("description", "Unknown sendChatAction error")
        http_status = result.get("_http_status", "")
        error_msg = f"sendChatAction failed: {desc}"
        if http_status:
            error_msg += f" (HTTP {http_status})"
        # 403 = bot blocked, 400 = bad chat_id — these are config issues, not gateway down
        status = "degraded" if http_status in (400, 403, 404) else "down"
        return {
            "check_name": "telegram_outbound_message",
            "status": status,
            "latency_ms": latency_ms,
            "error": error_msg,
            "details": {"description": desc, "http_status": http_status, "latency_ms": latency_ms},
        }


def check_inbound_polling(token: str) -> Dict[str, Any]:
    """Check 3: Passive gateway polling conflict detection + getMe token validity.

    Uses getMe to verify token validity without disrupting the gateway's long-polling.
    Also checks gateway.log for "terminated by other getUpdates" errors to detect
    actual conflicts caused by a secondary poller.
    """
    result = _telegram_api_call(token, "getMe", timeout=10)
    latency_ms = result.get("_latency_ms", 0)

    # Step 1: Passive conflict detection from gateway logs
    conflict_error = ""
    conflict_status = "up"
    try:
        gateway_log = Path.home() / ".hermes" / "logs" / "gateway.log"
        if gateway_log.exists():
            # Check last ~50 lines for conflicts in last 10 minutes
            import subprocess
            tail = subprocess.run(
                ["tail", "-n", "50", str(gateway_log)],
                capture_output=True, text=True, timeout=10
            )
            if tail.returncode == 0:
                conflict_count = 0
                for line in tail.stdout.split("\n"):
                    if "terminated by other getUpdates request" in line:
                        try:
                            ts_str = line[:19]  # "2026-06-03 19:01:46"
                            line_ts = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
                            if (datetime.now() - line_ts).total_seconds() < 600:
                                conflict_count += 1
                        except (ValueError, IndexError):
                            conflict_count += 1
                if conflict_count >= 3:
                    conflict_status = "down"
                    conflict_error = f"Passive conflict detection: {conflict_count} getUpdates conflicts in last 10 min (gateway.log). Another bot instance is using the same token."
                elif conflict_count > 0:
                    conflict_status = "degraded"
                    conflict_error = f"Passive conflict detection: {conflict_count} getUpdates conflict(s) in last 10 min (gateway.log)."
    except Exception as e:
        # Log-read failures must not fail the check
        conflict_error = f"Could not read gateway log for conflict detection: {e}"

    # Step 2: Merge getMe result with conflict detection
    if result.get("ok"):
        bot_info = result.get("result", {})
        # If passive detection found issues, elevate status
        effective_status = conflict_status if conflict_status != "up" else "up"
        error_msg = conflict_error
        return {
            "check_name": "telegram_inbound_polling",
            "status": effective_status,
            "latency_ms": latency_ms,
            "error": error_msg,
            "details": {
                "bot_username": bot_info.get("username"),
                "latency_ms": latency_ms,
                "passive_conflict_check": conflict_status != "up" or conflict_error != "",
                "conflict_status": conflict_status,
            },
        }
    else:
        desc = result.get("description", "Unknown getMe error")
        http_status = result.get("_http_status", "")
        error_msg = f"getMe failed: {desc}"
        if http_status:
            error_msg += f" (HTTP {http_status})"

        if http_status in (401, 403):
            status = "down"
        elif http_status in (502, 503, 504):
            status = "degraded"
        else:
            status = "down"

        return {
            "check_name": "telegram_inbound_polling",
            "status": status,
            "latency_ms": latency_ms,
            "error": error_msg,
            "details": {"description": desc, "http_status": http_status, "latency_ms": latency_ms},
        }


def run_probe(publish_events: bool = False) -> Dict[str, Any]:
    """Run all E2E checks in parallel and return aggregated report."""
    token = _get_bot_token()
    chat_id = _get_chat_id()

    report = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "overall_status": "up",
        "checks": [],
    }

    if not token:
        error = "TELEGRAM_BOT_TOKEN not found in ~/.hermes/.env or environment"
        report["overall_status"] = "down"
        report["checks"].append({
            "check_name": "telegram_api_reachability",
            "status": "down",
            "latency_ms": 0,
            "error": error,
            "details": {},
        })
        _record_result("telegram_api_reachability", "down", 0, error, {})
        if publish_events:
            _publish_event("telegram_api_reachability", "down", error, {})
        return report

    # Initialize DB table
    _init_db()

    # Run checks concurrently using ThreadPoolExecutor
    # Each check's internal timeouts are preserved in the worker thread
    check_results = {}
    errors = {}

    with concurrent.futures.ThreadPoolExecutor(max_workers=3, thread_name_prefix="e2e_probe") as executor:
        futures = {
            executor.submit(check_api_reachability, token): "telegram_api_reachability",
            executor.submit(check_outbound_message, token, chat_id): "telegram_outbound_message",
            executor.submit(check_inbound_polling, token): "telegram_inbound_polling",
        }

        for future in concurrent.futures.as_completed(futures):
            check_name = futures[future]
            try:
                check_results[check_name] = future.result()
            except Exception as exc:
                errors[check_name] = str(exc)

    # Reassemble results in deterministic order for consistent output
    ordered_checks = [
        "telegram_api_reachability",
        "telegram_outbound_message",
        "telegram_inbound_polling",
    ]

    for check_name in ordered_checks:
        if check_name in errors:
            check = {
                "check_name": check_name,
                "status": "down",
                "latency_ms": 0,
                "error": f"Unhandled thread exception: {errors[check_name]}",
                "details": {"exception": errors[check_name]},
            }
        else:
            check = check_results[check_name]

        report["checks"].append(check)
        _record_result(
            check["check_name"],
            check["status"],
            check["latency_ms"],
            check["error"],
            check["details"],
        )
        if publish_events:
            _publish_event(check["check_name"], check["status"], check["error"], check["details"])

        # Aggregate overall status: down > degraded > unknown > up
        if check["status"] == "down":
            report["overall_status"] = "down"
        elif check["status"] == "degraded" and report["overall_status"] != "down":
            report["overall_status"] = "degraded"
        elif check["status"] == "unknown" and report["overall_status"] not in ("down", "degraded"):
            report["overall_status"] = "unknown"

    return report


def print_report(report: Dict[str, Any]) -> None:
    """Print human-readable report to stdout."""
    print(f"Hermes Gateway E2E Probe — {report['timestamp']}")
    print(f"Overall Status: {report['overall_status'].upper()}")
    print("-" * 50)
    for check in report["checks"]:
        status_icon = "✓" if check["status"] == "up" else "⚠" if check["status"] == "degraded" else "?" if check["status"] == "unknown" else "✗"
        print(f"{status_icon} {check['check_name']}: {check['status']} ({check['latency_ms']}ms)")
        if check["error"]:
            print(f"   → {check['error']}")
    print("-" * 50)


def main() -> int:
    parser = argparse.ArgumentParser(description="Hermes Gateway E2E Health Probe")
    parser.add_argument("--check", action="store_true", help="Run once, print report, exit non-zero on failure")
    parser.add_argument("--publish", action="store_true", help="Publish Valkey events if down or degraded")
    args = parser.parse_args()

    report = run_probe(publish_events=args.publish)

    if args.check:
        print_report(report)
        return 0 if report["overall_status"] == "up" else 1
    else:
        # Cron / silent mode: minimal output, just record to DB
        if report["overall_status"] != "up":
            print(f"[ALERT] Gateway E2E probe: {report['overall_status']}")
            for check in report["checks"]:
                if check["status"] != "up":
                    print(f"  → {check['check_name']}: {check['error']}")
        else:
            print("[OK] Gateway E2E probe: all checks passed")
        return 0 if report["overall_status"] in ("up", "unknown") else 1


if __name__ == "__main__":
    sys.exit(main())
