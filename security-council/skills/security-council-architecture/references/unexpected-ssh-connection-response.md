---
type: Reference
title: Unexpected Ssh Connection Response
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Unexpected SSH Connection Response

Pattern for detecting and blocking unknown SSH connections across multi-node environments.

## Detection

Use `ss` to check current SSH connections on any node:

```bash
# All established SSH connections
ss -tnp state established '( dport = :ssh or sport = :ssh )'

# Filter by specific IP
ss -tnp state established | grep <suspicious-ip>
```

**Current sessions** via `who -u` or `w -h` show login/users. The `who` command also shows originating IP for SSH sessions.

**Historical sessions** via `last -n 20` (if installed — Debian containers may not have `last` / `wtmp`).

## Response Steps

### 1. Identify the suspicious IP

Check reverse DNS and geolocation:
```bash
host <ip> 2>&1  # Often returns NXDOMAIN for suspicious IPs
```

### 2. Find the PID

Use `lsof` or `ss -tnp`:
```bash
sudo lsof -i :22 -P -n | grep <suspicious-ip>
# Returns:
# sshd    PID   root    4u  IPv4  ... TCP server:22->suspicious-ip:port (ESTABLISHED)
```

### 3. Kill the session

```bash
sudo kill <PID>
```

**Persistence:** If the IP reconnects on a different port within seconds, it's likely a persistent scanner or brute-force tool. Move to Step 4 immediately.

### 4. Block the IP via firewall

**On Ubuntu/Debian with UFW (agent-lab-controller, DigitalOcean droplets):**
```bash
sudo ufw deny from <suspicious-ip> to any
sudo ufw reload  # UFW auto-reloads on rule add
```

**On RPi5 with nftables (Hermes-Dallas):** UFW is not available because RPi5 uses nftables, not iptables kernel modules. Use nftables directly:
```bash
# Create filter table + input chain (one-time setup)
sudo nft add table inet filter
sudo nft add chain inet filter input { type filter hook input priority 0\; policy accept\; }

# Add block rules
sudo nft add rule inet filter input ip saddr <suspicious-ip> drop

# Persist across reboot
sudo sh -c 'nft list ruleset > /etc/nftables.conf'
sudo systemctl enable nftables
```

### 5. Verify the block

```bash
ss -tnp state established | grep <suspicious-ip>
# Should return nothing — existing session dropped by firewall rule
```

### 6. Block on all nodes (defense-in-depth)

Block the IP on every node that has internet-facing SSH, not just the targeted one:
- Controllers / cloud droplets with public IPs
- Dallas hub (in case traffic routes through Ziti)

## Case Study: 2026-05-26

Two unknown IPs were found connected to agent-lab-controller's SSH port:

| IP | Reverse DNS | Behavior | Action |
|---|---|---|---|
| `203.2.164.205` | NXDOMAIN | Reconnecting on different ports after kill | Blocked on controller UFW + Dallas nftables |
| `192.109.200.220` | NXDOMAIN | Reconnecting on different ports after kill | Blocked on controller UFW + Dallas nftables |

Both IPs exhibited persistent scanner behavior — killing the SSH session (PID 814943, then 815075) resulted in immediate reconnection from the same IP on a new ephemeral port. This confirms the IP was running an automated connection tool, not a legitimate SSH client.

## Limitations

- **`last` command not available** on minimal Debian/container installs. Use `cat /var/log/auth.log` for SSH auth history, or `journalctl -u sshd` on systemd systems.
- **nftables rules are NOT persistent by default** on RPi5 Debian. The `nft list ruleset > /etc/nftables.conf` + `systemctl enable nftables` pattern is required to survive reboots.
- **Multiple reconnections** from the same IP suggest a distributed scanner or bot. Blocking by IP alone may not be sufficient if the attacker has many source IPs — consider rate-limiting SSH (`ufw limit ssh` or nftables rate limit).