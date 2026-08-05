---
type: Technical Reference
title: Controller SystemD Service — .env Environment Variable Loading
node: hermes-dallas
okf_version: "0.1"
tags: [pmorg, controller, systemd, deployment]
timestamp: 2026-07-09T05:00:00Z
---

# Controller SystemD Service — .env Environment Variable Loading

## Problem

The `hermes-dashboard.service` on agent-lab-controller runs uvicorn serving `main.py`. `main.py` reads `PMORG_API_KEY` from `os.environ.get("PMORG_API_KEY", "")`. Systemd does NOT auto-source `~/.hermes/.env` files. Without the env var, every PMOrg API request returns 401.

## Symptoms

- `curl -sk -H "X-API-Key: <key>" https://localhost:8443/api/v1/pmorgan/projects` → 401
- Pipeline scripts (`pmorg_devorg_pipeline_api.py`, `execution_bridge_api.py`) get 401 on every cron run
- The key is correct in `~/.hermes/.env` on the controller — it's just not in the process environment

## Fix (Applied 2026-07-09)

1. Added `EnvironmentFile=%h/.hermes/.env` to `~/.config/systemd/user/hermes-dashboard.service`
2. Added `Environment=PMORG_API_KEY=<key>` directly as a fallback
3. Patched `main.py` to add a `.env` file reader fallback when `os.environ.get()` returns empty:
   ```python
   PMORG_API_KEY = os.environ.get("PMORG_API_KEY", "")
   if not PMORG_API_KEY:
       _env_path = Path.home() / ".hermes" / ".env"
       if _env_path.exists():
           for _line in _env_path.read_text().splitlines():
               if _line.startswith("PMORG_API_KEY="):
                   PMORG_API_KEY = _line.split("=", 1)[1].strip()
                   break
   ```
4. `systemctl --user daemon-reload && systemctl --user restart hermes-dashboard`

## Debugging Checklist

When the PMOrg API returns 401 from cron scripts:

1. Check the service is running: `systemctl --user status hermes-dashboard`
2. Check what env vars the process sees: `cat /proc/$(pgrep -f uvicorn)/environ | tr '\0' '\n' | grep PMORG`
3. Check the service unit has the var: `systemctl --user show hermes-dashboard | grep Environment`
4. Verify the key locally: `python3 -c "import os; print(os.environ.get('PMORG_API_KEY', 'NOT SET'))"`
5. Verify the key matches what the client sends: compare hexdump of the key in `.env` vs what's in `~/.hermes/.env` on Dallas
6. If the var is missing from the process environment, add `EnvironmentFile=%h/.hermes/.env` to the service unit and restart

## Gotcha: `cut -d= -f2` Truncates Keys Ending in `=`

The PMOrg API key ends with `=` (base64 padding). Using `cut -d= -f2` to extract it from `.env` drops the trailing `=`. Use `sed -n 's/^PMORG_API_KEY=//p'` instead.
