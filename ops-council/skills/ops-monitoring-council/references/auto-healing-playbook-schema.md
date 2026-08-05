---
type: Reference
title: Auto Healing Playbook Schema
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Auto-Healing Playbook Schema v1.0

## File Format

Each playbook is a YAML file in `~/.hermes/playbooks/playbooks/`.

## Required Fields

```yaml
playbook_id: string           # Unique identifier (e.g., "service_restart")
name: string                  # Human-readable name
description: string           # What this playbook does
version: string               # Semver (e.g., "1.0.0")

# Trigger conditions — ANY matching condition fires the playbook
triggers:
  - type: service_health       # Trigger source type
    condition: consecutive_failures >= 3
    filters:
      node: ["HERMES_NODE", "HERMES_SI_NODE", "HERMES_CONTROLLER_NODE"]
  - type: anomaly_event
    condition: severity == 'critical' AND is_active == 1
  - type: aiops_incident
    condition: priority_score >= 70 AND status == 'NEW'

# Safety gates — ALL must pass before execution
gates:
  - type: system_load
    max_cpu_percent: 50
    max_memory_percent: 80
  - type: architect_review
    required: true
    auto_approve_categories: ["service_restart", "log_rotation", "baseline_recalibrate"]
  - type: council_conflict_check
    required: true

# Pre-remediation: capture state before changes
pre_remediation:
  - action: snapshot_processes
    target: "{{ trigger.service_name }}"
  - action: notify_user
    message: "Pre-remediation: about to {{ playbook.name }} on {{ trigger.node }}/{{ trigger.service_name }}"
    channel: ops_alerts
    delay_seconds: 60          # Give user time to cancel

# Remediation steps — executed sequentially
steps:
  - id: diagnose
    name: "Run diagnostics"
    action: shell
    command: "systemctl status {{ trigger.service_name }} --no-pager"
    timeout_seconds: 30
    on_failure: continue       # continue | abort | rollback

  - id: remediate
    name: "Execute fix"
    action: shell
    command: "sudo systemctl restart {{ trigger.service_name }}"
    timeout_seconds: 60
    on_failure: rollback

  - id: verify
    name: "Verify fix"
    action: shell
    command: "systemctl is-active {{ trigger.service_name }}"
    timeout_seconds: 30
    expected_exit_code: 0
    on_failure: rollback

# Rollback steps — executed if any step fails and on_failure == rollback
rollback:
  - action: shell
    command: "sudo systemctl stop {{ trigger.service_name }}"
    timeout_seconds: 30
  - action: shell
    command: "sudo systemctl start {{ trigger.service_name }}"
    timeout_seconds: 60

# Post-remediation
post_remediation:
  - action: log_result
    target: remediation_log
  - action: notify_user
    message: "Post-remediation: {{ playbook.name }} completed on {{ trigger.node }}/{{ trigger.service_name }}. Status: {{ result.status }}"
    channel: ops_alerts

# Metadata
metadata:
  author: string
  created_at: ISO8601
  last_updated: ISO8601
  review_required: boolean    # Forces architect review even if auto-approve eligible
  user_can_delay: boolean     # Allows user to postpone execution
  max_delay_hours: 24         # Maximum user delay before auto-execute
```

## Action Types

| Action | Description | Parameters |
|--------|-------------|------------|
| `shell` | Execute shell command | `command`, `timeout_seconds`, `expected_exit_code` |
| `systemd` | systemd-specific operations | `operation` (start/stop/restart/status), `service_name` |
| `snapshot_processes` | Capture process list | `target` (service name or 'all') |
| `snapshot_config` | Backup config files | `target`, `backup_path` |
| `notify_user` | Send notification | `message`, `channel`, `delay_seconds` |
| `log_result` | Write to remediation_log | `target` |
| `wait_for_approval` | Pause for user approval | `timeout_hours`, `auto_approve_on_timeout` |
| `check_council_conflict` | Verify no cross-council conflict | `councils` |

## Variable Substitution

All strings support Jinja2-style variable substitution:
- `{{ trigger.service_name }}` — the service that triggered the playbook
- `{{ trigger.node }}` — the node where the trigger occurred
- `{{ playbook.name }}` — this playbook's name
- `{{ result.status }}` — execution result (success/failure/rolled_back)
- `{{ timestamp }}` — current ISO8601 timestamp

## Example Playbooks

### service_restart.yaml

```yaml
playbook_id: service_restart
name: Service Restart
version: "1.0.0"
description: Restart a failed service after 3 consecutive health check failures.

triggers:
  - type: service_health
    condition: consecutive_failures >= 3
    filters:
      last_status: "down"

gates:
  - type: system_load
    max_cpu_percent: 50
    max_memory_percent: 80
  - type: architect_review
    required: true
    auto_approve_categories: ["service_restart"]

pre_remediation:
  - action: snapshot_processes
    target: "{{ trigger.service_name }}"
  - action: notify_user
    message: "🔧 Pre-remediation: About to restart {{ trigger.service_name }} on {{ trigger.node }} (3 consecutive failures). Reply /pause_{{ execution_id }} to delay up to 24h."
    channel: ops_alerts
    delay_seconds: 60

steps:
  - id: diagnose
    name: Check service status
    action: systemd
    operation: status
    service_name: "{{ trigger.service_name }}"
    timeout_seconds: 30
    on_failure: continue

  - id: restart
    name: Restart service
    action: systemd
    operation: restart
    service_name: "{{ trigger.service_name }}"
    timeout_seconds: 60
    on_failure: rollback

  - id: verify
    name: Verify service is active
    action: systemd
    operation: status
    service_name: "{{ trigger.service_name }}"
    timeout_seconds: 30
    expected_exit_code: 0
    on_failure: rollback

rollback:
  - action: notify_user
    message: "⚠️ Rollback: Restart failed for {{ trigger.service_name }} on {{ trigger.node }}. Attempting recovery..."
    channel: ops_alerts
  - action: systemd
    operation: stop
    service_name: "{{ trigger.service_name }}"
    timeout_seconds: 30
  - action: systemd
    operation: start
    service_name: "{{ trigger.service_name }}"
    timeout_seconds: 60

post_remediation:
  - action: log_result
    target: remediation_log
  - action: notify_user
    message: "✅ Post-remediation: {{ trigger.service_name }} on {{ trigger.node }} — Status: {{ result.status }}. Consecutive failures reset."
    channel: ops_alerts

metadata:
  author: Hermes
  created_at: "2026-05-21T00:00:00Z"
  review_required: false
  user_can_delay: true
  max_delay_hours: 24
```

### package_reboot_required.yaml

```yaml
playbook_id: package_reboot_required
name: Package Update Requiring Reboot
version: "1.0.0"
description: Apply package updates that require a reboot. Requires explicit user approval.

triggers:
  - type: update_queue
    condition: priority == 'normal' AND risk_level == 'LOW' AND reboot_required == true
    filters:
      status: "pending"

gates:
  - type: system_load
    max_cpu_percent: 50
    max_memory_percent: 80
  - type: architect_review
    required: true
    auto_approve_categories: []  # Never auto-approve reboots

pre_remediation:
  - action: snapshot_config
    target: "apt"
  - action: notify_user
    message: "🔄 Pre-remediation: {{ trigger.package_count }} updates on {{ trigger.node }} REQUIRE REBOOT. Reply /approve_{{ execution_id }} to proceed, /delay_{{ execution_id }} to postpone up to 24h, or /reject_{{ execution_id }} to skip."
    channel: ops_alerts
    delay_seconds: 0

steps:
  - id: wait_approval
    name: Wait for user approval
    action: wait_for_approval
    timeout_hours: 24
    auto_approve_on_timeout: false
    on_failure: abort

  - id: update
    name: Apply updates
    action: shell
    command: "sudo apt-get update && sudo apt-get upgrade -y"
    timeout_seconds: 300
    on_failure: abort

  - id: schedule_reboot
    name: Schedule reboot
    action: shell
    command: "sudo shutdown -r +5 'Rebooting for system updates in 5 minutes'"
    timeout_seconds: 30
    on_failure: rollback

  - id: notify_reboot
    name: Notify reboot scheduled
    action: notify_user
    message: "🔄 Reboot scheduled in 5 minutes on {{ trigger.node }} for package updates."
    channel: ops_alerts

rollback:
  - action: shell
    command: "sudo shutdown -c"
    timeout_seconds: 10
  - action: notify_user
    message: "⚠️ Rollback: Reboot cancelled for {{ trigger.node }}. Updates may be partially applied."
    channel: ops_alerts

post_remediation:
  - action: log_result
    target: remediation_log

metadata:
  author: Hermes
  created_at: "2026-05-21T00:00:00Z"
  review_required: true
  user_can_delay: true
  max_delay_hours: 24
```
