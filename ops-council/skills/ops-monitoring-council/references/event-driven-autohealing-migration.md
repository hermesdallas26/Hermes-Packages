---
type: Reference
title: Event Driven Autohealing Migration
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Event-Driven Auto-Healing Migration (2026-05-22)

The cron-polling auto-healing playbook system (playbook_trigger.py, notification_router.py, approval_processor.py, callback_handler.py) has been replaced by a unified Valkey pub/sub event-driven architecture. See the full `event-driven-autohealing` skill for:

- Event schema (`hermes:ops:anomaly`, `hermes:ops:service_failure`, etc.)
- Shared publisher module (`~/.hermes/playbooks/shared/hermes_events.py`)
- Unified asyncio daemon (`~/.hermes/playbooks/p3p4_engine.py`)
- Migration steps from v1.x cron polling to v2.0 event bus
- P5 extension points (security findings, cross-node sync)

**Key files deployed:**
- `~/.hermes/playbooks/p3p4_engine.py` — replaces all 4 old components
- `~/.hermes/ops_council/agents/service_health_collector.py` — publishes service failures to Valkey
- `~/.config/systemd/user/hermes-p3p4-engine.service` — single systemd unit
- `~/.hermes/playbooks/shared/hermes_events.py` — reusable event bus module

**Skill:** `event-driven-autohealing`
