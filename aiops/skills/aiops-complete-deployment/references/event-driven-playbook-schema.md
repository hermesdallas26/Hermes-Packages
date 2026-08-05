---
type: Reference
title: Event Driven Playbook Schema
description: 
node: hermes-node
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Event-Driven Playbook Execution — Valkey Schema

Reference: session 2026-05-22, Hermes-Dallas ops dashboard rework.

## Event Channels

| Channel | Direction | Producer | Consumer |
|---------|-----------|----------|----------|
| `hermes:ops:anomaly` | pub/sub | custodian, monitors | p3p4_engine |
| `hermes:ops:service_failure` | pub/sub | service_health tables | p3p4_engine |
| `hermes:ops:cron_failure` | pub/sub | custodian cron checks | p3p4_engine |
| `hermes:ops:playbook_result` | pub/sub | p3p4_engine executor | dashboards, loggers |
| `hermes:ops:approval_decision` | pub/sub | p3p4_engine callback handler | audit log, dashboards |
| `hermes:security:finding` | pub/sub | security_council | p3p4_engine (cross-council) |
| `hermes:sync:*` | pub/sub | future (multi-node) | future |

## Payload Contracts

### Anomaly Event
```json
{
  "type": "anomaly",
  "timestamp": "2026-05-22T15:21:00Z",
  "payload": {
    "metric_name": "cpu_percent",
    "value": 95.5,
    "threshold": 75.0,
    "severity": "high",
    "consecutive_count": 3,
    "baseline_value": 45.0
  }
}
```

### Service Failure Event
```json
{
  "type": "service_failure",
  "timestamp": "2026-05-22T15:21:00Z",
  "payload": {
    "service_name": "hermes-agent",
    "last_run_at": "2026-05-22T14:00:00Z",
    "last_status": "unavailable",
    "error_hint": "Connection refused on port 9002"
  }
}
```

### Cron Failure Event
```json
{
  "type": "cron_failure",
  "timestamp": "2026-05-22T15:21:00Z",
  "payload": {
    "cron_name": "hermes-cron",
    "last_run_at": "2026-05-22T15:21:00Z",
    "last_status": "unhealthy",
    "error_hint": "Stale lock file blocking cron"
  }
}
```

### Security Finding Event
```json
{
  "type": "security_finding",
  "timestamp": "2026-05-22T15:21:00Z",
  "payload": {
    "severity": "high",
    "resource": "192.168.4.50",
    "summary": "Unexpected open port 3389 on node",
    "source_db": "security_council/security.db",
    "source_id": 42
  }
}
```

### Playbook Result Event
```json
{
  "type": "playbook_result",
  "timestamp": "2026-05-22T15:22:00Z",
  "payload": {
    "playbook_id": "service_restart",
    "execution_id": "exec-20260522152200",
    "status": "completed",
    "node": "hermes-agent",
    "error": ""
  }
}
```

## Shared EventBus Module

Producer code (e.g., in `custodian.py`):
```python
import sys
sys.path.insert(0, str(Path.home() / ".hermes" / "playbooks" / "shared"))
import hermes_events

# After SQLite INSERT:
hermes_events.publish_anomaly(
    metric_name="cpu_percent",
    value=95.5,
    threshold=75.0,
    severity="high"
)
```

Consumer code (in asyncio daemon):
```python
from hermes_events import EventBus

bus = EventBus()
pubsub = bus.subscribe("hermes:ops:anomaly", "hermes:ops:service_failure")

while True:
    message = pubsub.get_message(timeout=1.0)
    if message and message["type"] == "message":
        envelope = json.loads(message["data"])
        # route to handler
```

## Key Decisions from Session

1. **Use `redis-py`, not `valkey-py`** — User explicitly prefers `redis-py` for ecosystem breadth and future portability.
2. **Direct publish from collectors** — Don't build a bridge daemon. Have each collector call `publish_*()` right after its DB write. One extra TCP write per incident = negligible overhead.
3. **Unified asyncio daemon** — One process with `asyncio.gather()` replaces cron trigger scanner + notification router + approval processor + callback handler systemd service.
4. **Foundation-wide schema** — Design channels for P3/P4 *and* P5 from day one. Schema changes are cheap (just strings on a bus), but getting channel names right early avoids migration headaches.
5. **Approval UX: inline keyboards via persistent asyncio polling** — No webhooks needed. The daemon runs `getUpdates` continuously; callbacks answered in <100ms, message edited in-place.
