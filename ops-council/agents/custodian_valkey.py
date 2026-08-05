#!/usr/bin/env python3
"""
Hermes Operations Council - Custodian Agent (Valkey-enabled v1.1)
=================================================================

Continuous monitoring of system health, resource usage, and network latency.
Implements dynamic baseline calculation (5-day rolling) and anomaly detection.

NEW: Publishes anomaly and service health events to Valkey event bus
for real-time consumption by p3p4_engine.

Version: 1.1.0
"""

import os
import sys
import sqlite3
import subprocess
import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import statistics

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))
# Add playbooks/shared for event bus
sys.path.insert(0, str(Path.home() / ".hermes" / "playbooks" / "shared"))
from logging_config import get_logger
import hermes_events

DB_PATH = Path.home() / ".hermes/ops_council/ops.db"
LOG_DIR = Path.home() / ".hermes/ops_council/logs"

# Initialize logger
logger = get_logger("custodian")

# Configuration
SAMPLE_INTERVAL = 300  # 5 minutes
BASELINE_WINDOW_DAYS = 5
ANOMALY_THRESHOLD_STDDEV = 2
ANOMALY_ALERT_AFTER = 3  # Alert after 3 consecutive anomalies


# ---- Copied from original custodian.py (unchanged internals) ----
class SystemMonitor:
    """Collects system metrics."""

    def get_cpu_percent(self) -> float:
        try:
            result = subprocess.run(
                ['top', '-bn1'],
                capture_output=True, text=True, timeout=5
            )
            for line in result.stdout.split('\n'):
                if 'Cpu(s):' in line:
                    idle_str = line.split(',')[3].strip().split()[0]
                    idle = float(idle_str.replace('%', ''))
                    return round(100.0 - idle, 2)
            return 0.0
        except Exception:
            return -1.0

    def get_memory_percent(self) -> float:
        try:
            with open('/proc/meminfo', 'r') as f:
                meminfo = f.read()
            total = 0
            available = 0
            for line in meminfo.split('\n'):
                if line.startswith('MemTotal:'):
                    total = int(line.split()[1]) * 1024
                elif line.startswith('MemAvailable:'):
                    available = int(line.split()[1]) * 1024
            if total > 0:
                used = total - available
                return round((used / total) * 100, 2)
            return 0.0
        except Exception:
            return -1.0

    def get_disk_percent(self, mount: str = '/') -> float:
        try:
            result = subprocess.run(
                ['df', '-h', mount],
                capture_output=True, text=True, timeout=5
            )
            lines = result.stdout.strip().split('\n')
            if len(lines) >= 2:
                usage = lines[1].split()[4].replace('%', '')
                return float(usage)
            return 0.0
        except Exception:
            return -1.0

    def get_temperature(self) -> float:
        try:
            temp_file = Path('/sys/class/thermal/thermal_zone0/temp')
            if temp_file.exists():
                temp_millidegrees = int(temp_file.read_text().strip())
                return round(temp_millidegrees / 1000.0, 1)
            return -1.0
        except Exception:
            return -1.0

    def get_load_average(self) -> Tuple[float, float, float]:
        try:
            with open('/proc/loadavg', 'r') as f:
                loadavg = f.read().strip().split()
            return (float(loadavg[0]), float(loadavg[1]), float(loadavg[2]))
        except Exception:
            return (-1.0, -1.0, -1.0)

    def get_sd_card_health(self) -> Dict:
        try:
            stat_file = Path('/sys/block/mmcblk0/stat')
            if stat_file.exists():
                stats = stat_file.read_text().strip().split()
                sectors_written = int(stats[6]) if len(stats) > 6 else 0
                tb_written = (sectors_written * 512) / (1024**4)
                return {'tb_written': round(tb_written, 3), 'sectors_written': sectors_written}
            return {'tb_written': -1, 'sectors_written': 0}
        except Exception:
            return {'tb_written': -1, 'sectors_written': 0}

    def get_latency(self, host: str, timeout: int = 2) -> float:
        try:
            result = subprocess.run(
                ['ping', '-c', '1', '-W', str(timeout), host],
                capture_output=True, text=True, timeout=timeout + 1
            )
            if result.returncode == 0:
                for line in result.stdout.split('\n'):
                    if 'time=' in line:
                        time_str = line.split('time=')[1].split()[0]
                        return round(float(time_str), 2)
            return -1.0
        except Exception:
            return -1.0

    def get_dns_resolution_time(self, domain: str = 'google.com') -> float:
        try:
            import socket
            start = time.time()
            socket.gethostbyname(domain)
            elapsed = (time.time() - start) * 1000
            return round(elapsed, 2)
        except Exception:
            return -1.0

    def collect_all(self) -> Dict:
        cpu = self.get_cpu_percent()
        mem = self.get_memory_percent()
        disk = self.get_disk_percent()
        temp = self.get_temperature()
        load_1, load_5, load_15 = self.get_load_average()
        sd_health = self.get_sd_card_health()

        latencies = {
            'google_dns': self.get_latency('8.8.8.8'),
            'gateway': self.get_latency('HERMES_GW_IP', timeout=1),
            'cloudflare': self.get_latency('1.1.1.1'),
        }

        dns_time = self.get_dns_resolution_time()

        return {
            'cpu_percent': cpu,
            'memory_percent': mem,
            'disk_root_percent': disk,
            'temperature_c': temp,
            'load_1min': load_1,
            'load_5min': load_5,
            'load_15min': load_15,
            'sd_tb_written': sd_health['tb_written'],
            'latency_google_dns_ms': latencies['google_dns'],
            'latency_gateway_ms': latencies['gateway'],
            'latency_cloudflare_ms': latencies['cloudflare'],
            'dns_resolution_ms': dns_time,
        }


class BaselineCalculator:
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path

    def calculate_baselines(self):
        with sqlite3.connect(self.db_path, timeout=10.0) as conn:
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
                    hour = int(row[0])
                    dow = int(row[1])
                    value = row[2]
                    key = (hour, dow)
                    if key not in grouped:
                        grouped[key] = []
                    grouped[key].append(value)
                for (hour, dow), values in grouped.items():
                    if len(values) >= 3:
                        avg = statistics.mean(values)
                        stddev = statistics.stdev(values) if len(values) > 1 else 0
                        conn.execute("""
                            INSERT OR REPLACE INTO metric_baselines
                            (metric_name, hour_of_day, day_of_week, avg_value, stddev_value, sample_count, calculated_at)
                            VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
                        """, (metric_name, hour, dow, avg, stddev, len(values)))

    def get_baseline(self, metric_name: str, hour: int, dow: int) -> Optional[Tuple[float, float]]:
        with sqlite3.connect(self.db_path, timeout=10.0) as conn:
            conn.execute("PRAGMA busy_timeout=5000;")
            cursor = conn.execute("""
                SELECT avg_value, stddev_value FROM metric_baselines
                WHERE metric_name = ? AND hour_of_day = ? AND day_of_week = ?
            """, (metric_name, hour, dow))
            row = cursor.fetchone()
            return (row[0], row[1]) if row else None


class AnomalyDetector:
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self.baseline = BaselineCalculator(db_path)

    def check_metric(self, metric_name: str, value: float) -> Tuple[bool, float, float]:
        now = datetime.now()
        hour = now.hour
        dow = now.weekday() + 1
        baseline_data = self.baseline.get_baseline(metric_name, hour, dow)
        if not baseline_data:
            return (False, 0, 0)
        avg, stddev = baseline_data
        threshold = avg + (ANOMALY_THRESHOLD_STDDEV * stddev)
        is_anomaly = value > threshold
        return (is_anomaly, avg, threshold)

    def record_anomaly(self, metric_name: str, value: float, threshold: float, severity: str = 'medium'):
        with sqlite3.connect(self.db_path, timeout=10.0) as conn:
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
                    SET consecutive_count = consecutive_count + 1,
                        value = ?
                    WHERE id = ?
                """, (value, existing[0]))
                new_count = existing[1] + 1
                # Publish to Valkey bus
                hermes_events.publish_anomaly(metric_name, value, threshold, severity)
                return new_count
            else:
                conn.execute("""
                    INSERT INTO anomaly_events
                    (metric_name, threshold_name, value, threshold, severity)
                    VALUES (?, ?, ?, ?, ?)
                """, (metric_name, f"{metric_name}_5day_baseline_plus_{ANOMALY_THRESHOLD_STDDEV}std", value, threshold, severity))
                # Publish to Valkey bus
                hermes_events.publish_anomaly(metric_name, value, threshold, severity)
                return 1

    def check_alert_threshold(self, metric_name: str) -> Optional[Dict]:
        with sqlite3.connect(self.db_path, timeout=10.0) as conn:
            conn.execute("PRAGMA busy_timeout=5000;")
            cursor = conn.execute("""
                SELECT id, consecutive_count, value, threshold, event_started_at
                FROM anomaly_events
                WHERE metric_name = ? AND is_active = 1
            """, (metric_name,))
            row = cursor.fetchone()
            if row and row[1] >= ANOMALY_ALERT_AFTER:
                return {
                    'event_id': row[0],
                    'count': row[1],
                    'value': row[2],
                    'threshold': row[3],
                    'started_at': row[4]
                }
        return None


class Custodian:
    def __init__(self):
        self.db_path = DB_PATH
        self.monitor = SystemMonitor()
        self.baseline = BaselineCalculator(db_path=DB_PATH)
        self.anomaly = AnomalyDetector(db_path=DB_PATH)
        self.init_db()
        self._cron_health_failures = 0

    def init_db(self):
        schema_path = Path(__file__).parent.parent / 'schema.sql'
        if schema_path.exists():
            with sqlite3.connect(self.db_path, timeout=10.0) as conn:
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute("PRAGMA busy_timeout=5000;")
                conn.executescript(schema_path.read_text())

    def check_hermes_cron_health(self) -> Optional[Dict]:
        HERMES_HOME = Path.home() / ".hermes"
        JOBS_FILE = HERMES_HOME / "cron" / "jobs.json"
        LOCK_FILE = HERMES_HOME / "cron" / ".tick.lock"
        LOG_FILE = HERMES_HOME / "logs" / "agent.log"

        issues = []

        if not JOBS_FILE.exists():
            issues.append("jobs.json missing")
        else:
            try:
                data = json.loads(JOBS_FILE.read_text())
                jobs = data.get("jobs", [])
                if len(jobs) < 5:
                    issues.append(f"Only {len(jobs)} cron jobs (expected 5+)")
            except Exception as e:
                issues.append(f"jobs.json corrupt: {e}")

        if LOCK_FILE.exists():
            try:
                result = subprocess.run(
                    ["lsof", str(LOCK_FILE)],
                    capture_output=True, text=True, timeout=5
                )
                if result.returncode != 0 or not result.stdout.strip():
                    issues.append("Stale lock file blocking cron")
            except Exception:
                pass

        if LOG_FILE.exists():
            try:
                result = subprocess.run(
                    ["grep", "Cron ticker", str(LOG_FILE)],
                    capture_output=True, text=True, timeout=5
                )
                if result.returncode == 0 and result.stdout.strip():
                    lines = result.stdout.strip().split("\n")
                    last_line = lines[-1]
                    timestamp_str = last_line[:19]
                    last_tick = datetime.strptime(timestamp_str, "%Y-%m-%d %H:%M:%S")
                    hours_ago = (datetime.now() - last_tick).total_seconds() / 3600
                    if hours_ago > 24:
                        issues.append(f"Cron ticker stale ({hours_ago:.1f}h ago)")
                else:
                    issues.append("No cron ticker activity in logs")
            except Exception:
                pass

        if issues:
            health = {
                "status": "unhealthy",
                "issues": issues,
                "timestamp": datetime.now().isoformat()
            }
            # Publish cron failure to Valkey
            hermes_events.publish_cron_failure(
                cron_name="hermes-cron",
                last_run_at=health["timestamp"],
                last_status="unhealthy",
                error_hint="; ".join(issues)
            )
            return health
        return None

    def collect_and_store(self):
        metrics = self.monitor.collect_all()
        timestamp = datetime.now().isoformat()

        self.baseline.calculate_baselines()

        anomalies_detected = []

        with sqlite3.connect(self.db_path, timeout=10.0) as conn:
            conn.execute("PRAGMA busy_timeout=5000;")
            for metric_name, value in metrics.items():
                if value < 0:
                    continue

                is_anomaly, baseline, threshold = self.anomaly.check_metric(metric_name, value)

                unit = ('percent' if 'percent' in metric_name else
                       'celsius' if 'temp' in metric_name else
                       'ms' if 'latency' in metric_name or 'resolution' in metric_name else
                       'tb' if 'tb' in metric_name else 'count')

                metric_type = ('performance' if 'cpu' in metric_name or 'memory' in metric_name or 'disk' in metric_name
                              else 'temperature' if 'temp' in metric_name
                              else 'network' if 'latency' in metric_name
                              else 'capacity' if 'tb' in metric_name
                              else 'system')

                conn.execute("""
                    INSERT INTO system_metrics (metric_type, metric_name, value, unit, timestamp, is_anomaly, baseline_at_time, threshold_at_time)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    metric_type,
                    metric_name,
                    value,
                    unit,
                    timestamp,
                    1 if is_anomaly else 0,
                    baseline,
                    threshold
                ))

        # Handle anomaly outside of main transaction
        for metric_name, value in metrics.items():
            if value < 0:
                continue
            is_anomaly, baseline, threshold = self.anomaly.check_metric(metric_name, value)

            if is_anomaly:
                severity = self._get_severity(metric_name, value)
                consecutive = self.anomaly.record_anomaly(metric_name, value, threshold, severity)

                if consecutive >= ANOMALY_ALERT_AFTER:
                    alert_data = self.anomaly.check_alert_threshold(metric_name)
                    if alert_data:
                        anomalies_detected.append({
                            'metric': metric_name,
                            'value': value,
                            'threshold': threshold,
                            'count': consecutive,
                            'severity': severity
                        })

        return anomalies_detected

    def _get_severity(self, metric_name: str, value: float) -> str:
        if 'cpu' in metric_name and value > 90:
            return 'critical'
        elif 'memory' in metric_name and value > 90:
            return 'critical'
        elif 'temp' in metric_name and value > 80:
            return 'critical'
        elif 'disk' in metric_name and value > 90:
            return 'critical'
        elif 'latency' in metric_name and value > 1000:
            return 'high'
        elif 'cpu' in metric_name and value > 80:
            return 'high'
        elif 'memory' in metric_name and value > 80:
            return 'high'
        return 'medium'

    def run(self, continuous: bool = True):
        logger.info("Custodian starting up")
        while True:
            try:
                anomalies = self.collect_and_store()
                cron_health = self.check_hermes_cron_health()

                if anomalies:
                    logger.warning(f"Anomalies detected: {len(anomalies)}")
                    for a in anomalies:
                        logger.warning(f"  {a['metric']}: {a['value']:.2f} (threshold {a['threshold']:.2f}, {a['count']} consecutive)")

                if cron_health:
                    logger.error(f"Cron health check failed: {cron_health['issues']}")

            except Exception as e:
                logger.error(f"Error in custodian cycle: {e}", exc_info=True)

            if not continuous:
                break

            time.sleep(SAMPLE_INTERVAL)


def main():
    custodian = Custodian()
    custodian.run()


if __name__ == "__main__":
    main()
