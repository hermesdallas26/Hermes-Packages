---
type: Reference
title: Telegram Bot Config Discovery
description: 
node: HERMES_NODE
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Telegram Bot Token Discovery for Custom Scripts

## Problem

Custom scripts that need to send Telegram notifications (e.g. the auto-healing playbook
notification router) must discover the bot token configured for the Hermes gateway.
The token exists in `~/.hermes/config.yaml` but its location within the YAML structure
has moved between Hermes versions.

## Known Locations (in priority order)

| Hermes Version | Token Location | Example Path |
|---|---|---|
| v0.10.x (current) | `messaging.telegram.bot_token` | `cfg["messaging"]["telegram"]["bot_token"]` |
| v0.9.x | `telegram.bot_token` | `cfg["telegram"]["bot_token"]` |
| v0.8.x | `telegram.bot_token` | same as above |
| older | `gateway.telegram.token` | `cfg["gateway"]["telegram"]["token"]` |

## Discovery Pattern

```python
import yaml
from pathlib import Path

def get_telegram_bot_token():
    """Discover Hermes Telegram bot token from config."""
    config_path = Path.home() / ".hermes" / "config.yaml"
    try:
        cfg = yaml.safe_load(config_path.read_text())
        # Check in priority order (newest first)
        locations = [
            ["messaging", "telegram", "bot_token"],
            ["telegram", "bot_token"],
            ["gateway", "telegram", "token"],
        ]
        for keys in locations:
            val = cfg
            for k in keys:
                if isinstance(val, dict):
                    val = val.get(k)
                else:
                    val = None
                    break
            if val and isinstance(val, str) and ":" in val:
                return val
    except Exception:
        pass
    return None
```

## Sending Messages to a Channel

```python
import urllib.request
import urllib.parse

def send_telegram_message(token: str, chat_id: str, message: str, parse_mode: str = "HTML"):
    """Send a message via Telegram Bot API."""
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": message,
        "parse_mode": parse_mode,
    }).encode()
    req = urllib.request.Request(url, data=data, method="POST")
    try:
        resp = urllib.request.urlopen(req, timeout=10)
        return resp.status == 200
    except Exception as e:
        print(f"Failed to send: {e}")
        return False
```

## Channel ID Discovery

When a channel is created, the bot needs the numeric channel ID (looks like `-100XXXXXXXXXX`).
The invite link (`t.me/+<hash>`) cannot be used as a chat ID.

**Discovery methods:**

1. **Forward a channel message to `@userinfobot`** — it replies with the chat ID
2. **Use the bot's `getUpdates` API** after adding the bot to the channel:
   ```bash
   curl -s "https://api.telegram.org/bot<BOT_TOKEN>/getUpdates" | python -m json.tool | grep "-\|chat\|id"
   ```
3. **Check the `TELEGRAM_CHAT_ID_CLEONARD23` env var** — gateway sets this for DM routing:
   ```bash
   env | grep TELEGRAM_CHAT
   ```

## Verification

```python
# Quick test
from pathlib import Path
import yaml, urllib.request, urllib.parse

cfg = yaml.safe_load((Path.home() / ".hermes/config.yaml").read_text())
token = cfg.get("messaging", {}).get("telegram", {}).get("bot_token", "")
print(f"Token prefix: {token[:20]}...")

msg = "🔧 <b>Test</b> from notification router"
url = f"https://api.telegram.org/bot{token}/sendMessage"
data = urllib.parse.urlencode({"chat_id": "-1003822248519", "text": msg, "parse_mode": "HTML"}).encode()
req = urllib.request.Request(url, data=data, method="POST")
resp = urllib.request.urlopen(req, timeout=10)
print(f"Status: {resp.status}")
```

## Pitfall: Agent-Created Temp Scripts Strip PYTHONPATH

When a cron job prompt passes `PYTHONPATH=/path` as an env var, the executing LLM agent
may create a temp script that omits this variable. This breaks imports that depend on it.

**Fix**: Hardcode `sys.path.insert(0, ...)` in the wrapper script itself rather than
relying on the cron environment or the agent's terminal invocation.

## Related

- `hermes-agent-operations` — Cron job agent drift patterns (temp script creation, stale log misreporting)
- `references/cronjob-agent-drift-case-study.md` — Full session transcript
