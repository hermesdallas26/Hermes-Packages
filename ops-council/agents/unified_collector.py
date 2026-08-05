#!/usr/bin/env python3
"""
Hermes Unified Collector
========================

Replaces custodian, si_collector, controller_collector, and service_health_collector
with a single script that:

1. Auto-starts the continuous CPU sampler daemon if not running
2. Reads 15-min averaged CPU from /tmp/hermes_cpu_avg (no burst artifacts)
3. Collects local (PRIMARY_LOCATION) metrics via psutil (fast, no subprocess overhead)
4. Collects SI + controller metrics in parallel via ThreadPoolExecutor
5. Collects service health for all nodes
6. Collects pending updates + security findings
7. Stores everything in a single DB transaction
8. Publishes Valkey events on service failures

Usage:
    python3 unified_collector.py [--once] [--check]

Cron (staggered, no overlap with other collectors):
    */5 * * * * cd ~/.hermes/ops_council && python3 agents/unified_collector.py --once
"""

from __future__ import annotations

import os, sys, subprocess, sqlite3, json, time, threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Tuple, Optional

# -- Paths & DBs ------------------------------------------------------------- 
HERMES_HOME = Path.home() / ".hermes"
OPS_DB = HERMES_HOME / "ops_council" / "ops.db"
SEC_DB = HERMES_HOME / "security_council" / "security.db"
RESEARCH_DB = HERMES_HOME / "research_council" / "research.db"
CPU_STATE = Path("/tmp/hermes_cpu_avg")
SAMPLER_SCRIPT = HERMES_HOME / "ops_council" / "agents" / "cpu_sampler.py"
VENV_PYTHON = HERMES_HOME / "hermes-agent" / "venv" / "bin" / "python"

# -- Valkey event bus (best-effort) ------------------------------------------
try:
    sys.path.insert(0, str(HERMES_HOME / "playbooks" / "shared"))
    import hermes_events  # type: ignore[attr-defined]
except Exception:
    hermes_events = None

# -- Node definitions ---------------------------------------------------------
NODES: Dict[str, Dict] = {
    "HERMES_NODE": {
        "local": True,
        "name": "HERMES_NODE",
    },
    "HERMES_SI_NODE": {
        "local": False,
        "ssh_key": str(Path.home() / ".ssh" / "HERMES_NODE"),
        "ssh_host": "HERMES_USER@HERMES_SI_IP",
        "name": "HERMES_SI_NODE",
    },
    "HERMES_CONTROLLER_NODE": {
        "local": False,
        "ssh_key": str(Path.home() / ".ssh" / "HERMES_CONTROLLER_NODE"),
        "ssh_host": "HERMES_NODE@HERMES_CONTROLLER_NODE",
        "name": "HERMES_CONTROLLER_NODE",
    },
}

# Service health definitions per node
NODE_SERVICES: Dict[str, List[Tuple[str, str, str, bool]]] = {
    "HERMES_NODE": [
        ("hermes-gateway.service", "Hermes Gateway", "user", True),
        ("hermes-watcher.service", "Hermes Watcher", "system", True),
        ("valkey-server.service", "Valkey Server", "system", True),
        ("ziti-edge-tunnel.service", "Ziti Edge Tunnel", "system", True),
    ],
    "HERMES_SI_NODE": [
        ("hermes-gateway.service", "Hermes Gateway SI", "user", True),
        ("sshd.service", "SSH Daemon SI", "system", False),
        ("ziti-edge-tunnel.service", "Ziti Edge Tunnel SI", "system", True),
    ],
    "HERMES_CONTROLLER_NODE": [
        ("openziti-controller.service", "OpenZiti Controller", "system", True),
        ("openziti-do-transit.service", "OpenZiti DO Transit Router", "system", True),
        ("sshd.service", "SSH Daemon", "system", True),
        ("unattended-upgrades.service", "Unattended Upgrades", "system", False),
    ],
}


# -- Helpers ------------------------------------------------------------------
def log(msg: str):
    ts = datetime.now().isoformat(timespec='seconds')
    print(f"[{ts}] {msg}", flush=True)


def ensure_sampler() -> None:
    """Start cpu_sampler.py if not running."""
    try:
        for line in subprocess.run(
            ["pgrep", "-f", "cpu_sampler.py"],
            capture_output=True, text=True
        ).stdout.strip().split("\n"):
            if line.strip():
                return
    except Exception:
        pass
    python = VENV_PYTHON if VENV_PYTHON.exists() else sys.executable
    log("Starting cpu_sampler daemon...")
    subprocess.Popen(
        [python, str(SAMPLER_SCRIPT)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    time.sleep(1.5)  # allow first sample


def ssh_cmd(node_key: str, cmd: str) -> Tuple[str, int]:
    cfg = NODES[node_key]
    result = subprocess.run(
        [
            "ssh", "-i", cfg["ssh_key"],
            "-o", "StrictHostKeyChecking=no",
            "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=10",
            cfg["ssh_host"], cmd,
        ],
        capture_output=True, text=True,
        timeout=15,
    )
    return result.stdout, result.returncode


# -- Local metric collection (psutil, fast) -----------------------------------
def collect_local_metrics(now_iso: str) -> List[Dict]:
    import psutil
    m: List[Dict] = []

    # CPU: read running 15-min avg from sampler
    cpu = 0.0
    try:
        cpu = float(CPU_STATE.read_text().strip())
    except Exception:
        cpu = psutil.cpu_percent(interval=1)
    m.append({"metric_type": "performance", "metric_name": "cpu_percent", "value": cpu, "unit": "percent", "timestamp": now_iso, "node": "HERMES_NODE"})

    # Memory
    mem = psutil.virtual_memory()
    m.append({"metric_type": "performance", "metric_name": "memory_percent", "value": mem.percent, "unit": "percent", "timestamp": now_iso, "node": "HERMES_NODE"})

    # Disk
    disk = psutil.disk_usage("/")
    m.append({"metric_type": "capacity", "metric_name": "disk_root_percent", "value": round(disk.percent, 1), "unit": "percent", "timestamp": now_iso, "node": "HERMES_NODE"})

    # Load
    l1, l5, l15 = os.getloadavg()
    m.extend([
        {"metric_type": "system", "metric_name": "load_1min", "value": round(l1, 2), "unit": "count", "timestamp": now_iso, "node": "HERMES_NODE"},
        {"metric_type": "system", "metric_name": "load_5min", "value": round(l5, 2), "unit": "count", "timestamp": now_iso, "node": "HERMES_NODE"},
        {"metric_type": "system", "metric_name": "load_15min", "value": round(l15, 2), "unit": "count", "timestamp": now_iso, "node": "HERMES_NODE"},
    ])

    # Temperature
    temp_val = _read_temp_local()
    if temp_val >= 0:
        m.append({"metric_type": "temperature", "metric_name": "temperature_c", "value": temp_val, "unit": "celsius", "timestamp": now_iso, "node": "HERMES_NODE"})

    # SD card health
    sd = _read_sd_health_local()
    if sd.get("tb_written", -1) >= 0:
        m.append({"metric_type": "system", "metric_name": "sd_tb_written", "value": sd["tb_written"], "unit": "tb", "timestamp": now_iso, "node": "HERMES_NODE"})

    # Latency
    for host, name, timeout in [
        ("8.8.8.8", "latency_google_dns_ms", 2),
        ("HERMES_GW_IP", "latency_gateway_ms", 1),
        ("1.1.1.1", "latency_cloudflare_ms", 2),
    ]:
        lat = _ping_once(host, timeout)
        if lat >= 0:
            m.append({"metric_type": "network", "metric_name": name, "value": lat, "unit": "ms", "timestamp": now_iso, "node": "HERMES_NODE"})

    # DNS resolution time
    dns = _dns_time()
    if dns >= 0:
        m.append({"metric_type": "network", "metric_name": "dns_resolution_ms", "value": dns, "unit": "ms", "timestamp": now_iso, "node": "HERMES_NODE"})

    return m


def _read_temp_local() -> float:
    try:
        return round(int(Path("/sys/class/thermal/thermal_zone0/temp").read_text().strip()) / 1000.0, 1)
    except Exception:
        return -1.0


def _read_sd_health_local() -> Dict:
    try:
        stats = Path("/sys/block/mmcblk0/stat").read_text().strip().split()
        sectors = int(stats[6]) if len(stats) > 6 else 0
        return {"tb_written": round((sectors * 512) / (1024 ** 4), 3)}
    except Exception:
        return {"tb_written": -1}


def _ping_once(host: str, timeout: int = 2) -> float:
    try:
        r = subprocess.run(["ping", "-c", "1", "-W", str(timeout), host], capture_output=True, text=True, timeout=timeout + 1)
        for line in r.stdout.split("\n"):
            if "time=" in line:
                return round(float(line.split("time=")[1].split()[0]), 2)
    except Exception:
        pass
    return -1.0


def _dns_time(domain: str = "google.com") -> float:
    import socket
    try:
        t0 = time.time()
        socket.gethostbyname(domain)
        return round((time.time() - t0) * 1000, 2)
    except Exception:
        return -1.0


# -- Remote metric collection (SSH, parallel) ---------------------------------
def collect_remote_metrics(node_key: str, now_iso: str) -> List[Dict]:
    cfg = NODES[node_key]
    node = cfg["name"]
    m: List[Dict] = []

    cmds = {
        "cpu": "top -bn1 | grep '%Cpu' | awk '{print $2}' | tr -d '%us,'",
        "mem": "free | grep Mem | awk '{printf \"%.1f\", ($3/$2)*100}'",
        "load": "uptime | awk -F'load average:' '{print $2}' | awk '{print $1}' | tr -d ','",
        "disk": "df -h / | tail -1 | awk '{print $5}' | tr -d '%'",
        "temp": "cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null || echo ''",
        "lat_google": "ping -c 1 -W 2 8.8.8.8 2>/dev/null | grep 'time=' | sed 's/.*time=//;s/ ms.*//'",
        "lat_gw": None,  # node-specific
    }

    # Node-specific gateway latency target
    if node == "HERMES_SI_NODE":
        cmds["lat_gw"] = "ping -c 1 -W 2 192.168.1.1 2>/dev/null | grep 'time=' | sed 's/.*time=//;s/ ms.*//'"
    else:
        cmds["lat_gw"] = "ping -c 1 -W 2 1.1.1.1 2>/dev/null | grep 'time=' | sed 's/.*time=//;s/ ms.*//'"

    results = {}
    for key, cmd in cmds.items():
        if cmd is None:
            continue
        out, rc = ssh_cmd(node_key, cmd)
        results[key] = (out.strip(), rc)

    def _f(val: str) -> Optional[float]:
        try:
            return float(val)
        except Exception:
            return None

    cpu = _f(results.get("cpu", ("", 1))[0])
    if cpu is not None:
        m.append({"metric_type": "performance", "metric_name": "cpu_percent", "value": cpu, "unit": "percent", "timestamp": now_iso, "node": node})

    mem = _f(results.get("mem", ("", 1))[0])
    if mem is not None:
        m.append({"metric_type": "performance", "metric_name": "memory_percent", "value": mem, "unit": "percent", "timestamp": now_iso, "node": node})

    load = _f(results.get("load", ("", 1))[0])
    if load is not None:
        m.append({"metric_type": "system", "metric_name": "load_1min", "value": load, "unit": "count", "timestamp": now_iso, "node": node})

    disk = _f(results.get("disk", ("", 1))[0])
    if disk is not None:
        m.append({"metric_type": "capacity", "metric_name": "disk_root_percent", "value": disk, "unit": "percent", "timestamp": now_iso, "node": node})

    temp_raw = results.get("temp", ("", 1))[0]
    if temp_raw:
        temp = _f(temp_raw)
        if temp is not None:
            temp = round(temp / 1000.0, 1) if temp > 1000 else temp
            m.append({"metric_type": "temperature", "metric_name": "temperature_c", "value": temp, "unit": "celsius", "timestamp": now_iso, "node": node})

    for key, mname in [("lat_google", "latency_google_dns_ms"), ("lat_gw", "latency_gateway_ms")]:
        lat = _f(results.get(key, ("", 1))[0])
        if lat is not None:
            m.append({"metric_type": "network", "metric_name": mname, "value": lat, "unit": "ms", "timestamp": now_iso, "node": node})

    return m


# -- Remote update collection -------------------------------------------------
def collect_remote_updates(node_key: str, now_iso: str) -> List[Dict]:
    node = NODES[node_key]["name"]
    updates: List[Dict] = []
    out, rc = ssh_cmd(node_key, "apt list --upgradable 2>/dev/null | grep -v 'Listing' | head -20")
    if rc != 0:
        return updates

    for line in out.strip().split("\n"):
        if not line.strip() or "/" not in line:
            continue
        parts = line.split()
        pkg_name = parts[0].split("/")[0]
        avail = "unknown"
        if len(parts) >= 2 and "=" in parts[1]:
            avail = parts[1].replace("[upgradable from: ", "").replace("]", "")
        priority = "security" if any(k in pkg_name.lower() for k in ("kernel", "openssl", "openssh", "systemd")) else "normal"
        updates.append({
            "package_name": pkg_name, "current_version": "unknown", "available_version": avail,
            "priority": priority, "discovered_at": now_iso, "status": "pending", "node": node,
        })
    return updates


# -- Service health collection (local + remote) -------------------------------
def collect_services_for_node(node_key: str, now_iso: str) -> List[Dict]:
    cfg = NODES[node_key]
    node = cfg["name"]
    services = NODE_SERVICES.get(node, [])
    result: List[Dict] = []

    for svc_name, display, scope, critical in services:
        scope_flag = "--user" if scope == "user" else ""
        if cfg.get("local"):
            try:
                r = subprocess.run(
                    f"systemctl {scope_flag} is-active {svc_name}".strip().split(),
                    capture_output=True, text=True, timeout=10,
                )
                status = "up" if r.returncode == 0 else "down" if "inactive" in r.stdout.strip() else "unknown"
            except Exception:
                status = "unknown"
        else:
            cmd = f"systemctl {scope_flag} is-active {svc_name} 2>/dev/null || echo 'unknown'"
            out, rc = ssh_cmd(node_key, cmd)
            raw = out.strip().lower()
            status = "up" if raw == "active" else "down" if raw == "failed" or raw == "inactive" else "unknown"

        result.append({
            "service_name": f"{node}/{svc_name}", "display_name": display,
            "check_type": "systemd", "check_target": svc_name,
            "last_check_at": now_iso, "last_status": status,
            "is_critical": 1 if critical else 0, "node": node,
        })
    return result


# -- Security findings collection----------------------------------------------
def collect_remote_security(node_key: str, now_iso: str) -> List[Dict]:
    node = NODES[node_key]["name"]
    findings: List[Dict] = []

    # Package security updates
    out, rc = ssh_cmd(node_key, "apt list --upgradable 2>/dev/null | grep -E 'openssl|openssh|kernel|systemd' | head -5")
    if rc == 0 and out.strip():
        pkg_list = ", ".join([l.split("/")[0] for l in out.strip().split("\n") if "/" in l])
        prefix = {"HERMES_SI_NODE": "SEC-SI", "HERMES_CONTROLLER_NODE": "SEC-CTRL"}[node]
        findings.append({
            "finding_id": f"{prefix}-{now_iso[:10]}-PKG",
            "severity": "high", "category": "package", "status": "open",
            "title": f"{node.split('-')[0].title()}: Security-related packages need updates",
            "description": f"Packages: {pkg_list}",
            "affected_resource": pkg_list, "current_state": "outdated",
            "recommended_action": f"Run sudo apt upgrade on {node}",
            "auto_approvable": 0, "time_box_hours": 0,
            "detected_at": now_iso, "agent_source": "unified_collector",
            "detection_method": "scan", "node": node,
        })

    # SSH password auth check
    out, rc = ssh_cmd(node_key, r"grep -E '^PasswordAuthentication\s+yes' /etc/ssh/sshd_config 2>/dev/null || echo 'notfound'")
    if rc == 0 and "notfound" not in out.strip().lower():
        prefix = {"HERMES_SI_NODE": "SEC-SI", "HERMES_CONTROLLER_NODE": "SEC-CTRL"}[node]
        findings.append({
            "finding_id": f"{prefix}-{now_iso[:10]}-SSH",
            "severity": "medium", "category": "config", "status": "open",
            "title": f"{node.split('-')[0].title()}: PasswordAuthentication enabled",
            "description": "Password auth enabled in sshd_config.",
            "affected_resource": "/etc/ssh/sshd_config",
            "current_state": "PasswordAuthentication yes",
            "recommended_action": "Set PasswordAuthentication no",
            "auto_approvable": 1, "time_box_hours": 8,
            "detected_at": now_iso, "agent_source": "unified_collector",
            "detection_method": "scan", "node": node,
        })

    # Controller-specific: UFW check
    if node == "HERMES_CONTROLLER_NODE":
        out, rc = ssh_cmd(node_key, "ufw status 2>/dev/null | head -1 || echo 'unknown'")
        if rc == 0 and "inactive" in out.strip().lower():
            findings.append({
                "finding_id": f"SEC-CTRL-{now_iso[:10]}-UFW",
                "severity": "high", "category": "firewall", "status": "open",
                "title": "Controller: UFW firewall is inactive",
                "description": "Internet-facing droplet with no host firewall.",
                "affected_resource": "ufw", "current_state": "inactive",
                "recommended_action": "Enable UFW: sudo ufw enable",
                "auto_approvable": 0, "time_box_hours": 0,
                "detected_at": now_iso, "agent_source": "unified_collector",
                "detection_method": "scan", "node": node,
            })

        # Recent failed SSH attempts
        out, rc = ssh_cmd(node_key, "grep 'Failed password' /var/log/auth.log 2>/dev/null | tail -5 || echo ''")
        if rc == 0 and out.strip():
            count = len(out.strip().split("\n"))
            if count >= 3:
                findings.append({
                    "finding_id": f"SEC-CTRL-{now_iso[:10]}-AUTH",
                    "severity": "medium", "category": "auth", "status": "open",
                    "title": f"Controller: {count} recent failed SSH attempts",
                    "description": "Multiple failed password attempts in auth.log.",
                    "affected_resource": "ssh/auth.log",
                    "current_state": f"{count} failed attempts",
                    "recommended_action": "Review auth.log; consider fail2ban",
                    "auto_approvable": 0, "time_box_hours": 0,
                    "detected_at": now_iso, "agent_source": "unified_collector",
                    "detection_method": "scan", "node": node,
                })

    return findings


# -- DB Storage (single connection, single transaction) -----------------------
def store(metrics: List[Dict], updates: List[Dict], services: List[Dict], findings: List[Dict],
          anomaly_map: Optional[Dict[str, Tuple[bool, float, float]]] = None):
    with sqlite3.connect(str(OPS_DB), timeout=10.0) as ops_conn, sqlite3.connect(str(SEC_DB), timeout=10.0) as sec_conn:
        ops_conn.execute("PRAGMA busy_timeout=5000;")
        sec_conn.execute("PRAGMA busy_timeout=5000;")
        ops_cur, sec_cur = ops_conn.cursor(), sec_conn.cursor()

        # Metrics
        for m in metrics:
            is_anom = 0
            baseline = None
            threshold = None
            key = m["metric_name"]
            if anomaly_map and key in anomaly_map:
                is_anom, baseline, threshold = anomaly_map[key]

            ops_cur.execute(
                """INSERT INTO system_metrics
                   (metric_type, metric_name, value, unit, timestamp, is_anomaly, baseline_at_time, threshold_at_time, node)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (m["metric_type"], m["metric_name"], m["value"], m["unit"], m["timestamp"],
                 1 if is_anom else 0, baseline, threshold, m["node"]),
            )

        # Updates
        for u in updates:
            ops_cur.execute(
                "INSERT OR REPLACE INTO update_queue (package_name, current_version, available_version, priority, discovered_at, status, node) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (u["package_name"], u["current_version"], u["available_version"], u["priority"], u["discovered_at"], u["status"], u["node"]),
            )

        # Services with consecutive-failure tracking
        for s in services:
            ops_cur.execute(
                "SELECT last_status, consecutive_failures FROM service_health WHERE service_name = ?",
                (s["service_name"],),
            )
            row = ops_cur.fetchone()
            prev_failures = row[1] if row else 0
            consec = prev_failures + 1 if s["last_status"] == "down" else 0 if s["last_status"] == "up" else prev_failures
            s["consecutive_failures"] = consec

            ops_cur.execute(
                "INSERT OR REPLACE INTO service_health (service_name, display_name, check_type, check_target, last_check_at, last_status, consecutive_failures, is_critical, node) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (s["service_name"], s["display_name"], s["check_type"], s["check_target"],
                 s["last_check_at"], s["last_status"], consec, s["is_critical"], s["node"]),
            )

            # Valkey event on failure
            if s["last_status"] == "down" and hermes_events is not None:
                try:
                    hermes_events.publish_service_failure(
                        service_name=s["service_name"], node=s["node"],
                        consecutive_failures=consec, last_status=s["last_status"],
                    )
                except Exception:
                    pass

        # Security findings
        for f in findings:
            sec_cur.execute(
                "INSERT OR REPLACE INTO security_findings (finding_id, severity, category, status, title, description, affected_resource, current_state, recommended_action, auto_approvable, time_box_hours, detected_at, agent_source, detection_method, node) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (f["finding_id"], f["severity"], f["category"], f["status"], f["title"],
                 f["description"], f["affected_resource"], f["current_state"],
                 f["recommended_action"], f["auto_approvable"], f["time_box_hours"],
                 f["detected_at"], f["agent_source"], f["detection_method"], f["node"]),
            )

        ops_conn.commit()
        sec_conn.commit()


def update_pmorg_tasks(services: List[Dict]):
    if not RESEARCH_DB.exists():
        return
    try:
        conn = sqlite3.connect(str(RESEARCH_DB))
        cur = conn.cursor()
        for s in services:
            cur.execute(
                "SELECT task_id FROM pm_tasks WHERE task_name LIKE ? OR notes LIKE ?",
                (f"%{s['service_name']}%", f"%{s['service_name']}%"),
            )
            for (task_id,) in cur.fetchall():
                new_status = "blocked" if s["last_status"] == "down" else "in_progress"
                cur.execute(
                    "UPDATE pm_tasks SET status = ?, notes = ? WHERE task_id = ?",
                    (new_status, f"[{s['last_check_at']}] Service {s['service_name']} is {s['last_status']}", task_id),
                )
        conn.commit()
        conn.close()
    except Exception:
        pass


# ---- Baseline + Anomaly (ported from custodian.py) -------------------------
BASELINE_WINDOW_DAYS = 5
ANOMALY_THRESHOLD_STDDEV = 2.0
ANOMALY_ALERT_AFTER = 3
import statistics


def calculate_baselines():
    with sqlite3.connect(str(OPS_DB), timeout=10.0) as conn:
        conn.execute("PRAGMA busy_timeout=5000;")
        cursor = conn.execute("SELECT DISTINCT metric_name FROM system_metrics")
        metric_names = [row[0] for row in cursor.fetchall()]
        for metric_name in metric_names:
            cursor = conn.execute("""
                SELECT strftime('%H', timestamp) as hour,
                       strftime('%w', timestamp) as day_of_week,
                       value
                FROM system_metrics
                WHERE metric_name = ?
                AND timestamp >= datetime('now', '-5 days')
                AND timestamp < datetime('now')
            """, (metric_name,))
            grouped = {}
            for row in cursor.fetchall():
                key = (int(row[0]), int(row[1]))
                grouped.setdefault(key, []).append(row[2])
            for (hour, dow), values in grouped.items():
                if len(values) >= 3:
                    avg = statistics.mean(values)
                    stddev = statistics.stdev(values) if len(values) > 1 else 0
                    conn.execute("""
                        INSERT OR REPLACE INTO metric_baselines
                        (metric_name, hour_of_day, day_of_week, avg_value, stddev_value, sample_count, calculated_at)
                        VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
                    """, (metric_name, hour, dow, avg, stddev, len(values)))
        conn.commit()


def get_baseline(metric_name: str, hour: int, dow: int) -> Optional[Tuple[float, float]]:
    with sqlite3.connect(str(OPS_DB), timeout=10.0) as conn:
        conn.execute("PRAGMA busy_timeout=5000;")
        cursor = conn.execute("""
            SELECT avg_value, stddev_value FROM metric_baselines
            WHERE metric_name = ? AND hour_of_day = ? AND day_of_week = ?
        """, (metric_name, hour, dow))
        row = cursor.fetchone()
        return (row[0], row[1]) if row else None


def check_metric_anomaly(metric_name: str, value: float) -> Tuple[bool, float, float]:
    now = datetime.now()
    baseline_data = get_baseline(metric_name, now.hour, now.weekday() + 1)
    if not baseline_data:
        return (False, 0, 0)
    avg, stddev = baseline_data
    threshold = avg + (ANOMALY_THRESHOLD_STDDEV * stddev)
    return (value > threshold, avg, threshold)


def get_severity(metric_name: str, value: float) -> str:
    if 'cpu' in metric_name and value > 90:
        return 'critical'
    if 'memory' in metric_name and value > 90:
        return 'critical'
    if 'temp' in metric_name and value > 80:
        return 'critical'
    if 'disk' in metric_name and value > 90:
        return 'critical'
    if 'latency' in metric_name or 'resolution' in metric_name:
        return 'info'
    if 'cpu' in metric_name and value > 80:
        return 'high'
    if 'memory' in metric_name and value > 80:
        return 'high'
    return 'medium'


def record_anomaly(metric_name: str, value: float, threshold: float, severity: str = 'medium'):
    with sqlite3.connect(str(OPS_DB), timeout=10.0) as conn:
        conn.execute("PRAGMA busy_timeout=5000;")
        cursor = conn.execute("""
            SELECT id, consecutive_count FROM anomaly_events
            WHERE metric_name = ? AND is_active = 1
            ORDER BY event_started_at DESC
            LIMIT 1
        """, (metric_name,))
        existing = cursor.fetchone()

        if existing:
            conn.execute("""
                UPDATE anomaly_events
                SET consecutive_count = consecutive_count + 1, value = ?
                WHERE id = ?
            """, (value, existing[0]))
            new_count = existing[1] + 1
        else:
            conn.execute("""
                INSERT INTO anomaly_events
                (metric_name, threshold_name, value, threshold, severity)
                VALUES (?, ?, ?, ?, ?)
            """, (metric_name, f"{metric_name}_5day_baseline_plus_{ANOMALY_THRESHOLD_STDDEV}std", value, threshold, severity))
            new_count = 1
        conn.commit()

        # Valkey event for non-info anomalies
        if severity != 'info' and hermes_events is not None:
            try:
                hermes_events.publish_anomaly(metric_name, value, threshold, severity)
            except Exception:
                pass
        return new_count


def check_alert_threshold(metric_name: str) -> Optional[Dict]:
    with sqlite3.connect(str(OPS_DB), timeout=10.0) as conn:
        conn.execute("PRAGMA busy_timeout=5000;")
        cursor = conn.execute("""
            SELECT id, consecutive_count, value, threshold, event_started_at
            FROM anomaly_events
            WHERE metric_name = ? AND is_active = 1
        """, (metric_name,))
        row = cursor.fetchone()
        if row and row[1] >= ANOMALY_ALERT_AFTER:
            return {
                'event_id': row[0], 'count': row[1],
                'value': row[2], 'threshold': row[3], 'started_at': row[4]
            }
    return None


# ---- Cron health checks (ported from custodian.py) ----------------------------
def check_hermes_cron_health() -> Optional[Dict]:
    HERMES_HOME = Path.home() / ".hermes"
    JOBS_FILE = HERMES_HOME / "cron" / "jobs.json"
    issues = []

    if not JOBS_FILE.exists():
        issues.append("jobs.json missing")
    else:
        try:
            data = json.loads(JOBS_FILE.read_text())
            jobs = data.get("jobs", [])
            if len(jobs) < 1:
                issues.append("No cron jobs configured")
        except Exception as e:
            issues.append(f"jobs.json corrupt: {e}")

    now_utc = datetime.now(timezone.utc)
    has_recent = False
    most_recent = None
    if JOBS_FILE.exists():
        try:
            for job in json.loads(JOBS_FILE.read_text()).get("jobs", []):
                lr = job.get("last_run_at")
                if lr:
                    try:
                        lrd = datetime.fromisoformat(lr.replace("Z", "+00:00"))
                        if most_recent is None or lrd > most_recent:
                            most_recent = lrd
                        if (now_utc - lrd).total_seconds() < 93600:  # 26h
                            has_recent = True
                            break
                    except (ValueError, TypeError):
                        continue
        except Exception:
            pass

    if not has_recent:
        if most_recent:
            issues.append(f"No job ran in last 26h (most recent: {(now_utc-most_recent).total_seconds()/3600:.1f}h ago)")
        else:
            issues.append("No cron jobs have ever run")

    if issues:
        health = {"status": "unhealthy", "issues": issues, "timestamp": datetime.now().isoformat()}
        if hermes_events is not None:
            try:
                hermes_events.publish_cron_failure(
                    cron_name="hermes-cron", last_run_at=health["timestamp"],
                    last_status="unhealthy", error_hint="; ".join(issues))
            except Exception:
                pass
        return health
    return None


def check_system_cron_health() -> Optional[Dict]:
    issues = []
    # cron.service active?
    try:
        r = subprocess.run(["systemctl", "is-active", "cron.service"],
                           capture_output=True, text=True, timeout=5)
        if r.stdout.strip() != "active":
            issues.append("system cron.service not active")
    except Exception:
        pass

    # crontab has entries
    try:
        r = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and "Hermes-AIOps" not in r.stdout:
            issues.append("AIOps cron entries missing from crontab")
    except Exception:
        pass

    # AIOps scheduler activity
    aiops_log_dir = HERMES_HOME / "aiops" / "cron" / "logs"
    last_aiops = None
    if aiops_log_dir.exists():
        for logf in sorted(aiops_log_dir.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)[:3]:
            try:
                r = subprocess.run(["tail", "-20", str(logf)], capture_output=True, text=True, timeout=5)
                for line in reversed(r.stdout.strip().split("\n")):
                    if line.startswith("[") and len(line) >= 21:
                        try:
                            ts = datetime.strptime(line[1:20], "%Y-%m-%d %H:%M:%S")
                            if last_aiops is None or ts > last_aiops:
                                last_aiops = ts
                            break
                        except ValueError:
                            continue
            except Exception:
                continue

    if last_aiops is not None:
        mins_ago = (datetime.now() - last_aiops).total_seconds() / 60
        if mins_ago > 20:
            issues.append(f"AIOps scheduler stale ({mins_ago:.0f}m ago)")
    else:
        issues.append("No AIOps scheduler activity found")

    if issues:
        health = {"status": "unhealthy", "issues": issues, "timestamp": datetime.now().isoformat()}
        if hermes_events is not None:
            try:
                hermes_events.publish_cron_failure(
                    cron_name="system-cron", last_run_at=health["timestamp"],
                    last_status="unhealthy", error_hint="; ".join(issues))
            except Exception:
                pass
        return health
    return None


 # -- Main ---------------------------------------------------------------------
def main():
     ensure_sampler()
     now_iso = datetime.now().isoformat()
     log("Unified collector starting...")

     all_metrics: List[Dict] = []
     all_updates: List[Dict] = []
     all_services: List[Dict] = []
     all_findings: List[Dict] = []

     # 1. Local node metrics
     all_metrics.extend(collect_local_metrics(now_iso))
     log("Local node metrics collected")

     # 2. Parallel remote work
     remote_nodes = [k for k, v in NODES.items() if not v.get("local")]
     with ThreadPoolExecutor(max_workers=len(remote_nodes)) as pool:
         futures = {
             pool.submit(collect_remote_metrics, nk, now_iso): (nk, "metrics")
             for nk in remote_nodes
         }
         futures.update({
             pool.submit(collect_remote_updates, nk, now_iso): (nk, "updates")
             for nk in remote_nodes
         })
         futures.update({
             pool.submit(collect_services_for_node, nk, now_iso): (nk, "services")
             for nk in NODES.keys()  # all nodes, including local
         })
         futures.update({
             pool.submit(collect_remote_security, nk, now_iso): (nk, "security")
             for nk in remote_nodes
         })

         for fut in as_completed(futures):
             nk, kind = futures[fut]
             try:
                 data = fut.result()
                 if kind == "metrics":
                     all_metrics.extend(data)
                     log(f"  {nk} metrics: {len(data)}")
                 elif kind == "updates":
                     all_updates.extend(data)
                     log(f"  {nk} updates: {len(data)}")
                 elif kind == "services":
                     all_services.extend(data)
                     log(f"  {nk} services: {len(data)}")
                 elif kind == "security":
                     all_findings.extend(data)
                     log(f"  {nk} findings: {len(data)}")
             except Exception as e:
                 log(f"  {nk} {kind} FAILED: {e}")

     # 3. Baseline recalculation (daily-ish; lightweight enough to run each tick)
     log("Recalculating baselines...")
     calculate_baselines()

     # 4. Anomaly detection
     anomaly_map: Dict[str, Tuple[bool, float, float]] = {}
     anomalies_detected = []
     for m in all_metrics:
         if m["value"] < 0:
             continue
         is_anom, baseline, threshold = check_metric_anomaly(m["metric_name"], m["value"])
         anomaly_map[m["metric_name"]] = (is_anom, baseline, threshold)
         if is_anom:
             severity = get_severity(m["metric_name"], m["value"])
             consecutive = record_anomaly(m["metric_name"], m["value"], threshold, severity)
             alert = check_alert_threshold(m["metric_name"])
             if alert:
                 anomalies_detected.append({
                     "metric": m["metric_name"], "value": m["value"],
                     "threshold": threshold, "count": consecutive, "severity": severity,
                 })

     if anomalies_detected:
         log(f"Anomalies detected: {len(anomalies_detected)}")
         for a in anomalies_detected:
             log(f"  {a['metric']}: {a['value']:.2f} (threshold {a['threshold']:.2f}, {a['count']} consecutive)")

     # 5. Cron health checks
     cron_health = check_hermes_cron_health()
     system_cron_health = check_system_cron_health()
     if cron_health:
         log(f"Cron health check failed: {cron_health['issues']}")
     if system_cron_health:
         log(f"System cron health check failed: {system_cron_health['issues']}")

     # 6. Store everything in a single DB transaction
     store(all_metrics, all_updates, all_services, all_findings, anomaly_map)
     update_pmorg_tasks(all_services)

     log(f"Stored {len(all_metrics)} metrics, {len(all_updates)} updates, {len(all_services)} services, {len(all_findings)} findings. Done.")


if __name__ == "__main__":
     main()
