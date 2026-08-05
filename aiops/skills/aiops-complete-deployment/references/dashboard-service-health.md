---
type: Reference
title: Dashboard Service Health
description: 
node: hermes-node
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Dashboard Service Health Section — 2026-05-24

Adding a "Key Services" status list to the AIOps dashboard, with live systemd/process health checks and green/red indicators.

## UI Design

- Full-width section titled `🔑 Key Services`
- Each service as a row: colored dot indicator + human-readable name + `UP`/`DOWN` status text
- Green dot with glow for UP, red dot with glow for DOWN
- Hover effect (`background: #21262d`) on each row
- Divider lines between rows

## Health Check Implementation

### Service Registry

```python
services = [
    {"name": "Hermes Gateway", "type": "systemd", "unit": "hermes-gateway.service", "user": True},
    {"name": "P3/P4 Engine", "type": "systemd", "unit": "hermes-p3p4-engine.service", "user": True},
    {"name": "Custodian Agent", "type": "systemd", "unit": "ops-custodian.service", "user": True},
    {"name": "System Cron", "type": "systemd", "unit": "cron.service", "user": False},
    {"name": "AIOps Scheduler", "type": "process", "cmd": "scheduler.py"},
    {"name": "Email Sentinel", "type": "process", "cmd": "hermes_watcher.py"},
    {"name": "LLM Server", "type": "process", "cmd": "llama-server"},
]
```

### Key Fix: System vs User systemd

User services (`hermes-gateway.service`) require `systemctl --user is-active`.
System services (`cron.service`) require `systemctl is-active` without `--user`.

```python
cmd = ["systemctl", "is-active", svc["unit"]]
if svc.get("user", True):
    cmd.insert(1, "--user")
```

Without this distinction, system cron shows `down` even when it is `active`.

### CSS Classes for Indicators

```css
.service-indicator {
    display: inline-block;
    width: 12px;
    height: 12px;
    border-radius: 50%;
    margin-right: 12px;
    flex-shrink: 0;
}
.service-indicator.up {
    background: #44ff44;
    box-shadow: 0 0 6px #44ff44;
}
.service-indicator.down {
    background: #ff4444;
    box-shadow: 0 0 6px #ff4444;
}
```

## Regenerating After Changes

```bash
cd ~/.hermes/aiops && python3 -c "from dashboard.generator import generate_dashboard; print(generate_dashboard())"
```

## Troubleshooting

**Symptom**: All systemd services show `DOWN` even though they are running.
- Check unit names: `ops-custodian.service` ≠ `hermes-custodian.service`
- Check `--user` flag: system services must not use `--user`

**Symptom**: Process services show `DOWN` inaccurately.
- The `pgrep -f` command matches the full command line, not just process name
- Ensure the `cmd` string is unique enough (e.g., `"scheduler.py"` vs `"python"`)

## Flow

```
dashboard/generator.py → _get_service_status() → systemctl / pgrep
                                          ↓
                       _get_service_status() returns [{"name": "...", "status": "up/down"}, ...]
                                          ↓
                       generate() embeds into HTML services-list with CSS indicators
                                          ↓
                       save() writes index.html → browser auto-refreshes every 60s
```

## Files Modified

- `~/.hermes/aiops/dashboard/generator.py` — added `_get_service_status()`, CSS, HTML section
- `~/.hermes/aiops/dashboard/index.html` — regenerated output
