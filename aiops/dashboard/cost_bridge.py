#!/usr/bin/env python3
"""
Cost Bridge Script
==================
Fetches cost data from the Cost Analysis Dashboard API (port 3939 on Dallas)
and writes it to data/cost-snapshot.json for the unified dashboard.
Also syncs the JSON to the controller via SSH.

Dependencies:
  - CAD API must be running on localhost:3939 (systemd: cost-dashboard.service)
  - SSH key to controller at ~/.ssh/controller-key

Cron: every 15 minutes via Hermes cron (cost-bridge-sync)
"""

import json
import os
import ssl
import sys
import subprocess
from pathlib import Path
from datetime import datetime
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

HERMES_HOME = Path.home() / ".hermes"
DATA_DIR = HERMES_HOME / "dashboard" / "data"
OUTPUT_FILE = DATA_DIR / "cost-snapshot.json"
LOG_FILE = HERMES_HOME / "logs" / "cost-bridge.log"
LOG_DIR = HERMES_HOME / "logs"

CAD_API = "http://localhost:3939/api/v1"
OR_API = "https://openrouter.ai/api/v1"
CAD_HEALTH = "http://localhost:3939/api/v1/status"

def log(msg):
    """Log to file and stdout."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().isoformat()
    line = f"[{ts}] {msg}"
    print(line)
    with open(LOG_FILE, "a") as f:
        f.write(line + "\n")

def fetch_json(url, headers=None, timeout=10):
    """Fetch JSON from a URL."""
    req = Request(url, headers=headers or {})
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with urlopen(req, timeout=timeout, context=ctx) as resp:
        return json.loads(resp.read().decode())

def check_cad_health():
    """Check if the CAD API is running. If not, try to restart it."""
    try:
        resp = fetch_json(CAD_HEALTH, timeout=5)
        return True
    except Exception:
        log("  CAD API not responding — attempting restart...")
        try:
            result = subprocess.run(
                ["systemctl", "--user", "restart", "cost-dashboard.service"],
                capture_output=True, text=True, timeout=15
            )
            if result.returncode == 0:
                # Wait for it to come up
                import time
                time.sleep(3)
                try:
                    resp = fetch_json(CAD_HEALTH, timeout=5)
                    log("  CAD API restarted successfully")
                    return True
                except Exception:
                    log("  ERROR: CAD API still not responding after restart")
                    return False
            else:
                log(f"  ERROR: systemctl restart failed: {result.stderr.strip()}")
                return False
        except Exception as e:
            log(f"  ERROR: Could not restart CAD: {e}")
            return False

def main():
    log("Cost bridge started")

    # Check if CAD is up, try to restart if not
    if not check_cad_health():
        log("  FATAL: CAD API is down and could not be restarted. Aborting.")
        return

    try:
        # Fetch all cost data from CAD API
        total = fetch_json(f"{CAD_API}/costs/total")
        by_model = fetch_json(f"{CAD_API}/costs/by-model")
        by_provider = fetch_json(f"{CAD_API}/costs/by-provider")
        history = fetch_json(f"{CAD_API}/costs/history?days=7")

        # Fetch OpenRouter credits
        or_key = os.environ.get("OPENROUTER_API_KEY", "")
        if not or_key:
            env_path = HERMES_HOME / ".env"
            if env_path.exists():
                for line in env_path.read_text().splitlines():
                    if line.startswith("OPENROUTER_API_KEY="):
                        or_key = line.split("=", 1)[1].strip().strip('"').strip("'")
                        break

        credits = {}
        if or_key:
            try:
                credits = fetch_json(f"{OR_API}/credits", {"Authorization": f"Bearer {or_key}"})
            except Exception as e:
                log(f"  WARNING: Could not fetch OpenRouter credits: {e}")

        # Build the snapshot
        snapshot = {
            "generated_at": datetime.now().isoformat(),
            "total": total.get("data", {}),
            "by_model": by_model.get("data", {}),
            "by_provider": by_provider.get("data", {}),
            "history": history.get("data", {}),
            "credits": credits.get("data", {}),
        }

        # Write to local file
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        OUTPUT_FILE.write_text(json.dumps(snapshot, indent=2))
        log(f"  Written: {OUTPUT_FILE} ({OUTPUT_FILE.stat().st_size} bytes)")

        # Sync to controller
        try:
            ssh_key = os.path.expanduser("~/.ssh/controller-key")
            if not os.path.exists(ssh_key):
                ssh_key = os.path.expanduser("~/.ssh/hermes-node")
            
            result = subprocess.run(
                [
                    "scp", "-i", ssh_key,
                    "-o", "StrictHostKeyChecking=no",
                    "-o", "ConnectTimeout=10",
                    str(OUTPUT_FILE),
                    "hermes-node@controller-key:~/.hermes/dashboard/data/"
                ],
                capture_output=True, text=True, timeout=30
            )
            if result.returncode == 0:
                log("  Synced to controller: OK")
            else:
                log(f"  WARNING: Controller sync failed: {result.stderr.strip()}")
        except Exception as e:
            log(f"  WARNING: Controller sync error: {e}")

    except Exception as e:
        log(f"  ERROR: {e}")

if __name__ == "__main__":
    main()
