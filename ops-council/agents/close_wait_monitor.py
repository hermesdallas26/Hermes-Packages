#!/usr/bin/env python3
"""
CLOSE_WAIT Socket Monitor (MON-1)
==================================

External watchdog that detects socket leaks on the Hermes gateway process.
Counts CLOSE_WAIT TCP sockets on the gateway PID via `ss -tnp` and alerts
when the count exceeds a threshold. This is the early-warning signal for the
asyncio event-loop deadlock that caused INCIDENT-2026-06-25 (7.5h outage).

Does NOT modify Hermes core source — upgrade-safe, runs as standalone cron.

Alert delivery: Ops DB + logs only (NOT main DM). Valkey event published on
threshold breach so p3p4_engine and downstream consumers can react.

Usage:
    python3 close_wait_monitor.py --check       # Run once (cron mode)
    python3 close_wait_monitor.py --status      # Show current status
    python3 close_wait_monitor.py --threshold 3  Override alert threshold

Cron: */2 * * * * (every 2 minutes)

Origin: PARK-2026-25-06-0001 — Gateway Freeze Remediation
Incident: 2026-06-25 asyncio deadlock, PID 747830 never exited
"""

import argparse
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

# Add shared event bus
sys.path.insert(0, str(Path.home() / ".hermes" / "playbooks" / "shared"))
try:
    import hermes_events
except ImportError:
    hermes_events = None

# ── Config ──────────────────────────────────────────────────────────────────

DB_PATH = Path.home() / ".hermes" / "ops_council" / "ops.db"
LOG_DIR = Path.home() / ".hermes" / "ops_council" / "logs"

# Gateway process identification pattern
GATEWAY_PROC_PATTERN = r"hermes_cli\.main\s+gateway\s+run"

# Alert thresholds
DEFAULT_ALERT_THRESHOLD = 5       # CLOSE_WAIT count to trigger alert
CRITICAL_THRESHOLD = 10           # CLOSE_WAIT count to trigger critical alert
CONSECUTIVE_ALERTS_TO_ESCALATE = 3  # Consecutive breaches before kill+restart

# Service health table constants
SERVICE_NAME = "close_wait_monitor"
CHECK_TYPE = "socket"
NODE = "HERMES_NODE"

# ── Logging ─────────────────────────────────────────────────────────────────

LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = LOG_DIR / "close_wait_monitor.log"


def log(msg: str, level: str = "INFO") -> None:
    """Log to file with timestamp."""
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    line = f"[{ts}] [{level}] {msg}"
    print(line)  # stdout for cron capture
    try:
        with open(LOG_FILE, "a") as f:
            f.write(line + "\n")
    except Exception:
        pass  # Never fail the monitor due to logging


# ── Gateway PID detection ───────────────────────────────────────────────────


def find_gateway_pid() -> int | None:
    """
    Find the Hermes gateway process PID.
    Looks for 'hermes_cli.main gateway run' in the process list.
    """
    try:
        result = subprocess.run(
            ["ps", "aux"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            log(f"ps aux failed: {result.stderr.strip()}", "ERROR")
            return None

        for line in result.stdout.splitlines():
            if re.search(GATEWAY_PROC_PATTERN, line) and "grep" not in line:
                # PID is the second column in ps aux output
                parts = line.split()
                if len(parts) >= 2:
                    try:
                        return int(parts[1])
                    except ValueError:
                        continue
    except subprocess.TimeoutExpired:
        log("ps aux timed out", "ERROR")
    except Exception as e:
        log(f"find_gateway_pid error: {e}", "ERROR")

    return None


# ── CLOSE_WAIT counting ─────────────────────────────────────────────────────


def count_close_wait_sockets(pid: int) -> tuple[int, list[str]]:
    """
    Count CLOSE_WAIT TCP sockets on the given PID using ss -tnp.
    Returns (count, list_of_socket_lines_for_logging).
    """
    sockets: list[str] = []
    try:
        result = subprocess.run(
            ["ss", "-tnp"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            log(f"ss -tnp failed: {result.stderr.strip()}", "ERROR")
            return 0, sockets

        pid_str = f"pid={pid},"
        for line in result.stdout.splitlines():
            if "CLOSE-WAIT" in line and pid_str in line:
                sockets.append(line.strip())

    except subprocess.TimeoutExpired:
        log("ss -tnp timed out", "ERROR")
    except Exception as e:
        log(f"count_close_wait error: {e}", "ERROR")

    return len(sockets), sockets


# ── Database ────────────────────────────────────────────────────────────────


def ensure_schema() -> None:
    """Ensure the service_health table has the socket check_type."""
    with sqlite3.connect(DB_PATH) as conn:
        # The service_health table already exists, but we need to make sure
        # our check_type is allowed. The CHECK constraint was already expanded
        # to include 'log_pattern' and 'process' in the INCIDENT-2026-06-03
        # remediation. We add 'socket' if the constraint allows it, or we
        # just insert and let SQLite tell us if it fails.
        try:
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
                    "CLOSE_WAIT Socket Monitor",
                    CHECK_TYPE,
                    "ss -tnp CLOSE-WAIT on gateway PID",
                    "count <= 5",
                    datetime.now(timezone.utc).isoformat(),
                    "unknown",
                    0,
                    1,  # is_critical = 1
                    1,  # alert_after_failures = 1 (immediate)
                    NODE,
                    "unknown",
                ),
            )
            conn.commit()
        except sqlite3.IntegrityError as e:
            # CHECK constraint might not allow 'socket' — try 'process' as fallback
            log(f"Schema doesn't allow check_type='socket': {e}. Trying 'process'.", "WARN")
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
                    "CLOSE_WAIT Socket Monitor",
                    "process",  # fallback to existing allowed type
                    "ss -tnp CLOSE-WAIT on gateway PID",
                    "count <= 5",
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
    close_wait_count: int,
    consecutive_failures: int,
    error_msg: str | None = None,
) -> None:
    """Update the service_health row with current check results."""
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
            (
                now,
                status,
                error_msg,
                consecutive_failures,
                status,
                SERVICE_NAME,
            ),
        )
        conn.commit()


def get_consecutive_failures() -> int:
    """Read current consecutive failure count from DB."""
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT consecutive_failures FROM service_health WHERE service_name = ?",
            (SERVICE_NAME,),
        ).fetchone()
        return row[0] if row else 0


# ── Alerting ────────────────────────────────────────────────────────────────


def publish_alert(
    close_wait_count: int,
    threshold: int,
    gateway_pid: int,
    consecutive_breaches: int,
) -> None:
    """
    Publish a Valkey event for the threshold breach.
    Does NOT send to Telegram DM — ops DB + logs only per PARK-2026-25-06-0001.
    """
    severity = "critical" if close_wait_count >= CRITICAL_THRESHOLD else "high"

    log(
        f"ALERT: CLOSE_WAIT={close_wait_count} (threshold={threshold}) "
        f"on gateway PID {gateway_pid}. "
        f"Consecutive breaches: {consecutive_breaches}. "
        f"Severity: {severity}",
        "WARN",
    )

    # Publish to Valkey event bus
    if hermes_events:
        try:
            hermes_events.publish_service_failure(
                service_name=SERVICE_NAME,
                node=NODE,
                consecutive_failures=consecutive_breaches,
                last_status=f"CLOSE_WAIT={close_wait_count}",
            )
            log("Valkey event published (service_failure)", "INFO")
        except Exception as e:
            log(f"Failed to publish Valkey event: {e}", "ERROR")
    else:
        log("hermes_events not available — skipping Valkey publish", "WARN")


def maybe_kill_gateway(gateway_pid: int, consecutive_breaches: int) -> bool:
    """
    If consecutive breaches exceed CONSECUTIVE_ALERTS_TO_ESCALATE,
    kill the gateway process so systemd can restart it.
    This is the last-resort recovery for a wedged event loop.

    Returns True if kill was attempted.
    """
    if consecutive_breaches < CONSECUTIVE_ALERTS_TO_ESCALATE:
        return False

    log(
        f"ESCALATION: {consecutive_breaches} consecutive breaches. "
        f"Killing gateway PID {gateway_pid} to trigger systemd restart.",
        "CRITICAL",
    )

    try:
        # SIGTERM first — gives the gateway a chance to clean up
        subprocess.run(
            ["kill", "-TERM", str(gateway_pid)],
            timeout=10,
            capture_output=True,
        )
        log(f"SIGTERM sent to PID {gateway_pid}", "CRITICAL")
        return True
    except Exception as e:
        log(f"Failed to kill gateway PID {gateway_pid}: {e}", "ERROR")
        # Try SIGKILL as fallback
        try:
            subprocess.run(
                ["kill", "-KILL", str(gateway_pid)],
                timeout=10,
                capture_output=True,
            )
            log(f"SIGKILL sent to PID {gateway_pid}", "CRITICAL")
            return True
        except Exception as e2:
            log(f"SIGKILL also failed: {e2}", "ERROR")
            return False


# ── Main check ──────────────────────────────────────────────────────────────


def run_check(threshold: int = DEFAULT_ALERT_THRESHOLD) -> int:
    """
    Run a single CLOSE_WAIT check.
    Returns 0 on success (count below threshold), 1 on alert.
    """
    # Find gateway PID
    gateway_pid = find_gateway_pid()
    if gateway_pid is None:
        log("Gateway process not found — marking as unknown", "WARN")
        # Don't count this as a failure — gateway may be intentionally stopped
        update_service_health("unknown", 0, 0, "Gateway process not found")
        return 0

    # Count CLOSE_WAIT sockets
    count, sockets = count_close_wait_sockets(gateway_pid)

    if count <= threshold:
        # Healthy
        log(f"OK: CLOSE_WAIT={count} (threshold={threshold}) on PID {gateway_pid}")
        update_service_health("up", count, 0, None)
        return 0

    # Threshold breached
    prev_failures = get_consecutive_failures()
    consecutive_breaches = prev_failures + 1

    # Log the socket details for diagnostics
    for sock_line in sockets:
        log(f"  SOCKET: {sock_line}", "WARN")

    # Publish alert (ops DB + logs, NOT main DM)
    publish_alert(count, threshold, gateway_pid, consecutive_breaches)

    # Update DB
    error_msg = f"CLOSE_WAIT={count} on PID {gateway_pid} (threshold={threshold})"
    update_service_health("down", count, consecutive_breaches, error_msg)

    # Escalate to kill+restart if consecutive breaches exceed limit
    killed = maybe_kill_gateway(gateway_pid, consecutive_breaches)
    if killed:
        # Reset counter after kill — systemd will restart the gateway
        update_service_health("down", count, 0, f"{error_msg} | Gateway killed for restart")

    return 1


def show_status() -> None:
    """Show current monitor status from DB."""
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            """
            SELECT service_name, last_status, last_check_at,
                   consecutive_failures, last_error, is_critical,
                   alert_after_failures
            FROM service_health WHERE service_name = ?
            """,
            (SERVICE_NAME,),
        ).fetchone()

    if not row:
        print("No CLOSE_WAIT monitor data found (run --check first)")
        return

    print(f"CLOSE_WAIT Socket Monitor Status")
    print(f"  Service:     {row[0]}")
    print(f"  Status:      {row[1]}")
    print(f"  Last Check:  {row[2]}")
    print(f"  Failures:    {row[3]} (alert after {row[6]})")
    print(f"  Last Error:  {row[4] or 'none'}")
    print(f"  Critical:    {'yes' if row[5] else 'no'}")

    # Also show live count
    gateway_pid = find_gateway_pid()
    if gateway_pid:
        count, _ = count_close_wait_sockets(gateway_pid)
        print(f"  Gateway PID: {gateway_pid}")
        print(f"  Live CLOSE_WAIT count: {count}")
        print(f"  Threshold: {DEFAULT_ALERT_THRESHOLD} (alert), {CRITICAL_THRESHOLD} (critical)")
    else:
        print("  Gateway PID: not found")


# ── CLI ─────────────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(
        description="CLOSE_WAIT Socket Monitor (MON-1) — gateway deadlock early warning"
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Run a single check (cron mode)",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Show current monitor status",
    )
    parser.add_argument(
        "--threshold",
        type=int,
        default=DEFAULT_ALERT_THRESHOLD,
        help=f"Alert threshold for CLOSE_WAIT count (default: {DEFAULT_ALERT_THRESHOLD})",
    )

    args = parser.parse_args()

    if args.status:
        show_status()
        return

    if args.check or len(sys.argv) == 1:
        ensure_schema()
        exit_code = run_check(threshold=args.threshold)
        sys.exit(exit_code)

    parser.print_help()


if __name__ == "__main__":
    main()
