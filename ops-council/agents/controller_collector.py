#!/usr/bin/env python3
"""
Remote node metrics collector for HERMES_CONTROLLER_NODE (DigitalOcean droplet)
Collects system metrics via SSH and stores in central ops.db
"""

import subprocess
import sqlite3
import os
import json
import sys
from datetime import datetime

# SSH connection details
SSH_KEY = os.path.expanduser("~/.ssh/HERMES_CONTROLLER_NODE")
SSH_HOST = "HERMES_NODE@HERMES_CONTROLLER_NODE"
NODE_NAME = "HERMES_CONTROLLER_NODE"

# Database path
DB_PATH = os.path.expanduser("~/.hermes/ops_council/ops.db")

def ssh_command(command, timeout=15):
    """Execute command via SSH and return stdout"""
    try:
        result = subprocess.run([
            'ssh', '-i', SSH_KEY,
            '-o', 'ConnectTimeout=10',
            '-o', 'StrictHostKeyChecking=no',
            SSH_HOST,
            command
        ], capture_output=True, text=True, timeout=timeout)
        
        if result.returncode == 0:
            return result.stdout.strip()
        else:
            print(f"SSH command failed: {result.stderr.strip()}", file=sys.stderr)
            return None
    except Exception as e:
        print(f"SSH error: {e}", file=sys.stderr)
        return None

def collect_metrics():
    """Collect system metrics from remote node"""
    metrics = {}
    
    # CPU usage (1-minute average from /proc/loadavg)
    loadavg = ssh_command("cat /proc/loadavg")
    if loadavg:
        load_1min = float(loadavg.split()[0])
        load_5min = float(loadavg.split()[1]) 
        load_15min = float(loadavg.split()[2])
        
        metrics['load_1min'] = (load_1min, 'count')
        metrics['load_5min'] = (load_5min, 'count')
        metrics['load_15min'] = (load_15min, 'count')
        
        # Convert load to CPU percentage (rough estimate)
        nproc_out = ssh_command("nproc")
        if nproc_out:
            cpu_cores = int(nproc_out.strip())
            cpu_percent = min(100.0, (load_1min / cpu_cores) * 100)
            metrics['cpu_percent'] = (round(cpu_percent, 1), 'percent')
    
    # Memory usage
    meminfo = ssh_command("cat /proc/meminfo")
    if meminfo:
        mem_data = {}
        for line in meminfo.split('\\n'):
            if ':' in line:
                key, value = line.split(':', 1)
                # Extract number (ignore 'kB' suffix)
                value_kb = int(value.strip().split()[0])
                mem_data[key.strip()] = value_kb
        
        if 'MemTotal' in mem_data and 'MemAvailable' in mem_data:
            total_mb = mem_data['MemTotal'] / 1024
            available_mb = mem_data['MemAvailable'] / 1024
            used_mb = total_mb - available_mb
            memory_percent = (used_mb / total_mb) * 100
            metrics['memory_percent'] = (round(memory_percent, 2), 'percent')
    
    # Disk usage for root filesystem
    df_output = ssh_command("df -h / | tail -1")
    if df_output:
        parts = df_output.split()
        if len(parts) >= 5:
            # Use column: /dev/vda1  25G  4.2G   20G  18% /
            used_percent_str = parts[4]  # "18%"
            if used_percent_str.endswith('%'):
                disk_percent = float(used_percent_str[:-1])
                metrics['disk_root_percent'] = (disk_percent, 'percent')
    
    # Temperature (may not be available on VPS)
    temp_output = ssh_command("cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null || echo 'N/A'")
    if temp_output and temp_output != 'N/A' and temp_output.isdigit():
        temp_celsius = int(temp_output) / 1000.0
        metrics['temperature_c'] = (round(temp_celsius, 1), 'celsius')
    
    # Network latency tests 
    for target, metric_name in [
        ('8.8.8.8', 'latency_google_dns_ms'),
        ('1.1.1.1', 'latency_cloudflare_ms'),
        ('10.116.0.1', 'latency_gateway_ms')  # DO VPC gateway
    ]:
        ping_output = ssh_command(f"ping -c 1 -W 2 {target}")
        if ping_output and 'time=' in ping_output:
            # Extract: 64 bytes from 8.8.8.8: icmp_seq=1 ttl=118 time=12.3 ms
            for line in ping_output.split('\\n'):
                if 'time=' in line:
                    try:
                        time_part = line.split('time=')[1].split()[0]  # "12.3"
                        latency_ms = float(time_part)
                        metrics[metric_name] = (round(latency_ms, 2), 'ms')
                        break
                    except (IndexError, ValueError):
                        pass
    
    # DNS resolution test
    dns_start = ssh_command("date +%s.%N")
    dns_result = ssh_command("nslookup google.com 8.8.8.8 >/dev/null")
    dns_end = ssh_command("date +%s.%N")
    
    if dns_start and dns_end and dns_result is not None:
        try:
            start_time = float(dns_start)
            end_time = float(dns_end)
            dns_ms = (end_time - start_time) * 1000
            metrics['dns_resolution_ms'] = (round(dns_ms, 2), 'ms')
        except ValueError:
            pass
    
    return metrics

def store_metrics(metrics):
    """Store metrics in ops.db"""
    if not metrics:
        print("No metrics to store")
        return
        
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        timestamp = datetime.now().isoformat()
        
        for metric_name, (value, unit) in metrics.items():
            # Determine metric type
            if any(x in metric_name for x in ['cpu', 'memory', 'load']):
                metric_type = 'performance'
            elif 'temp' in metric_name:
                metric_type = 'temperature'  
            elif any(x in metric_name for x in ['latency', 'dns']):
                metric_type = 'network'
            elif 'disk' in metric_name:
                metric_type = 'capacity'
            else:
                metric_type = 'system'
            
            cursor.execute("""
                INSERT INTO system_metrics 
                (metric_type, metric_name, value, unit, timestamp, node)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (metric_type, metric_name, value, unit, timestamp, NODE_NAME))
        
        conn.commit()
        conn.close()
        
        print(f"Stored {len(metrics)} metrics for {NODE_NAME}")
        
    except Exception as e:
        print(f"Database error: {e}", file=sys.stderr)

def main():
    """Main collection loop"""
    print(f"Collecting metrics from {NODE_NAME} ({SSH_HOST})...")
    
    # Test connectivity first
    uptime = ssh_command("uptime")
    if not uptime:
        print(f"❌ Cannot connect to {NODE_NAME}")
        return 1
    
    print(f"✅ Connected to {NODE_NAME}: {uptime}")
    
    # Collect and store metrics
    metrics = collect_metrics()
    store_metrics(metrics)
    
    return 0

if __name__ == '__main__':
    sys.exit(main())