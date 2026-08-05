---
type: Reference
title: Security Security Council Email Sentinel
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

<!-- Merged from security/security-council-email-sentinel during curator consolidation pass -->

---
name: security-council-email-sentinel
title: Security Council Email Sentinel
description: Design and deploy ephemeral container-based email security screening with human-in-the-loop verification for prompt injection detection.
triggers:
  - email security screening
  - prompt injection detection
  - ephemeral container processing
  - human approval workflow
  - sender reputation management
category: security
---

# Security Council Email Sentinel

Design and deploy an email security screening pipeline using ephemeral containers and human-in-the-loop verification for prompt injection detection.

## Trigger Conditions

Use when implementing secure email screening that:
- Must isolate email processing from the main agent
- Requires multi-layer security analysis (regex + LLM)
- Needs human approval for unknown senders
- Should auto-approve/block based on sender reputation
- Must not expose email content to the agent until cleared

## Architecture Overview

```
Gmail ──Push Notification──▶ Webhook Listener ──▶ Spawn Container
                                                        │
                              ┌─────────────────────────┼─────────────────────────┐
                              ▼                         ▼                         ▼
                       ┌───────────┐            ┌─────────────┐           ┌─────────────┐
                       │ Stage 1:  │──CLEAN ───▤│ Stage 2:    │──CLEAN ──▶│ Result      │
                       │ Regex     │  skip      │ LLM         │  skip     │ Processor   │
                       │ Scanner   │            │ Analysis    │           │ (outside    │
                       └───────────┘            │ (OpenRouter)│           │ container)  │
                              │                 └─────────────┘           └─────────────┘
                        SUSPICIOUS                    │                           │
                              └───────────────────────┘                           │
                                                        │                         │
                              ┌─────────────────────────┼─────────────────────────┤
                              ▼                         ▼                         ▼
                      ┌──────────────┐         ┌──────────────┐          ┌──────────────┐
                      │    CLEAN     │         │   PENDING    │          │   BLOCKED    │
                      │ (make avail) │         │(Telegram DM) │          │ (spam, drop) │
                      └──────────────┘         └──────────────┘          └──────────────┘
```

## Design Decisions

### Notification Method: Gmail Pub/Sub Webhook (not cron)
- **Why**: Event-driven, no IMAP credentials in watcher, instant notification
- **Alternative**: IMAP IDLE (simpler, but connection management overhead)
- **Avoid**: Cron polling (wastes resources, 60s delay minimum)

### Container Architecture: 3-Stage Ephemeral
- **Stage 1**: Local regex (fast, no network, drops obvious attacks)
- **Stage 2**: LLM analysis via OpenRouter (semantic detection)
- **Stage 3**: Sender reputation check against local DB
- **Per-email isolation**: Each email gets fresh container, 60s TTL hard limit

### Container Hardening
```dockerfile
FROM gcr.io/distroless/python3
# Read-only rootfs
RUN adduser -D -u 65534 appuser
USER 65534
# Network: egress-only to OpenRouter API (iptables DROP all else)
# Cap drop: ALL
# No secrets mounted except API key via env
```

### Human Verification Flow
1. Email flagged as SUSPICIOUS
2. Container writes PENDING result to state
3. Telegram DM: `🚨 Email quarantined from: sender@domain.com`
4. User responds: `/trust sender@domain.com` or `/deny sender@domain.com`
5. System updates sender_lists table
6. Future emails from trusted senders bypass screening

### Sender Reputation States
| State | Behavior | Database Record |
|-------|----------|-----------------|
| UNKNOWN | Full screening pipeline | No entry or last_verified=NULL |
| TRUSTED | Auto-approve, bypass screening | `auto_approve=true`, `trust_verified_at` |
| BLOCKED | Drop silently, mark Gmail spam | `blocked=true`, `blocked_reason` |

### State Schema
```sql
CREATE TABLE sender_lists (
    email_address TEXT PRIMARY KEY,
    list_type TEXT CHECK(list_type IN ('TRUSTED', 'BLOCKED', 'UNKNOWN')),
    auto_approve BOOLEAN DEFAULT FALSE,
    trust_verified_at TIMESTAMP,
    blocked BOOLEAN DEFAULT FALSE,
    blocked_reason TEXT,
    first_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE email_screening_log (
    id TEXT PRIMARY KEY,
    message_id TEXT,
    sender TEXT,
    subject_hash TEXT,  -- hashed for privacy
    status TEXT CHECK(status IN ('CLEAN', 'SUSPICIOUS', 'APPROVED', 'REJECTED')),
    stage_1_result JSON,
    stage_2_result JSON,
    approved_by TEXT,  -- NULL if auto-approved
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE pending_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    screening_id INTEGER REFERENCES email_screening_queue(id) ON DELETE CASCADE,
    sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    user_response TEXT CHECK(user_response IN ('TRUST', 'DENY', NULL)),  -- CRITICAL: only TRUST/DENY allowed
    responded_at TIMESTAMP,
    response_source TEXT,
    hermes_notified INTEGER DEFAULT 0
);
```

**⚠️ IMPORTANT**: `user_response` CHECK constraint only allows 'TRUST' or 'DENY'. Attempting to INSERT 'APPROVED' or 'BLOCKED' will fail silently. Always use TRUST/DENY in your handler/response code.

### Content Visibility
- **Agent never sees**: Quarantined email content, flagged sender emails under review
- **Agent sees**: ORIGINAL unmodified email once sender is trusted and email passes screening
- **User sees**: Sender address only in Telegram (decides trust/deny)

### Gmail Spam Integration (Security Critical)

**MUST implement** — Blocked emails remaining in INBOX is a security vulnerability!

**Implementation in Handler:**
```python
def move_email_to_spam(message_id: str) -> bool:
    """Move blocked email to Gmail SPAM folder"""
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    
    creds = service_account.Credentials.from_service_account_file(
        '/var/lib/email-sentinel/service-account.json',
        scopes=['https://www.googleapis.com/auth/gmail.modify'],
        subject='hermesdallas@agent-lab.co'
    )
    service = build('gmail', 'v1', credentials=creds)
    
    service.users().messages().modify(
        userId='me',
        id=message_id,
        body={
            'removeLabelIds': ['INBOX', 'UNREAD'],
            'addLabelIds': ['SPAM']
        }
    ).execute()
    return True

def handle_blocked(screening_id, sender, result, message_id):
    """Handle blocked emails: move to spam + quarantine"""
    if message_id:
        move_email_to_spam(message_id)  # CRITICAL SECURITY STEP
    
    update_status(screening_id, 'BLOCKED', result)
    # Add to pending_decisions for user review
    create_pending_decision(screening_id)
```

**Why this matters:** Without this step, phishing emails marked BLOCKED by your analysis remain visible in Gmail inbox, defeating the purpose of security screening.

**Alternative Options:**

**Option A: IMAP MOVE** (Simple but less reliable)
```python
# Requires IMAP credentials
imap.uid('MOVE', uid, '[Gmail]/Spam')
```

**Option B: Gmail API** (Recommended — shown above)
- Requires `gmail.modify` scope in service account
- Properly trains Gmail's spam filter
- Works with domain-wide delegation

Use Gmail API with service account + domain-wide delegation for production.

## Implementation Sequence

1. **Setup Gmail Pub/Sub** (requires Google Cloud project)
   - Create Pub/Sub topic
   - Configure Gmail "Watch" request to push to topic
   - Set up webhook listener (local HTTPS or Cloudflare tunnel)

2. **Build Container Image**
   - Distroless base
   - Include regex patterns for prompt injection
   - OpenRouter API client
   - JSON output for results

3. **Deploy Webhook Listener**
   - Stateless HTTP server (FastAPI/Flask)
   - On notification: spawn container with email content
   - No IMAP credentials, no Gmail access

4. **Create Result Processor**
   - Reads container output
   - Routes CLEAN → make available to agent
   - Routes SUSPICIOUS → Telegram notification
   - Routes BLOCKED → Gmail spam + drop

5. **Telegram Bot Commands**
   ```
   /trust <email>    → Add to auto-approve list
   /deny <email>     → Block, mark spam, drop future emails
   /pending          → Show emails awaiting decision
   ```

## Security Threat Model

| Threat | Mitigation |
|--------|------------|
| Container escape | Distroless + no root + seccomp + AppArmor |
| Prompt injection in email | Multi-layer detection, container isolation |
| API key exfiltration | Container only knows OpenRouter key, no IMAP creds |
| Email credential theft | Webhook listener has no credentials; processor has only Telegram bot token |
| Side-channel data leak | Container egress limited to OpenRouter API only; no other network access |

## Cost Estimation

| Component | Cost |
|-----------|------|
| Gmail Pub/Sub | Free tier: 10GB/month |
| OpenRouter API | ~$0.001-0.005 per email (using budget models like Claude Haiku or GPT-4o-mini) |
| Container runtime | Negligible on RPi5 |
| Telegram Bot | Free |

For 100 emails/day: ~$0.30-1.50/month in API costs.

## Pitfalls

1. **Don't store email content in logs** — Use hashes for privacy
2. **Don't let the agent modify sender lists directly** — User Telegram commands only
3. **Don't use IMAP polling if you have webhook option** — Increases attack surface
4. **Don't skip regex layer** — Saves API costs on obvious spam
5. **Handle Gmail webhook duplicates** — Pub/Sub may deliver multiple times; idempotent processing required
6. **CRITICAL: Move blocked emails to Gmail SPAM** — Simply marking BLOCKED in database leaves phishing emails in user's inbox! Handler must call Gmail API to modify labels (remove INBOX, add SPAM)
7. **Database constraint on user_response** — SQLite CHECK constraint only allows 'TRUST' or 'DENY', not 'APPROVED' or 'BLOCKED'. INSERT/UPDATE will silently fail with invalid values.
8. **Testing requires removing sender from whitelist** — Trusted senders (auto_approve=1) skip LLM analysis and auto-approve. Temporarily DELETE from sender_lists to test quarantine flow, then restore after test.
9. **Pub/Sub only monitors INBOX** — Emails that Gmail auto-filters to SPAM bypass the system entirely. Handler needs fallback to check SPAM folder periodically, or whitelist all test senders to ensure they hit INBOX first.
10. **Gmail delivery delays for new senders** — Unfamiliar sending domains may be delayed 5-30 minutes by Gmail's reputation checks. Don't assume immediate delivery.
11. **Hermes DM notification flow** — Watcher service creates JSON alert file; Hermes polls file periodically and sends Telegram DM. Alert file must be world-readable or email-sentinel owned.

## Hermes Agent Integration

If using Hermes as the notification layer (instead of direct Telegram bot):

### Watcher Service
```python
# hermes_watcher.py - Runs continuously as systemd service
import sqlite3
import json
from pathlib import Path

ALERT_FILE = Path('/var/lib/email-sentinel/hermes_pending_alerts.json')

def check_quarantines():
    conn = sqlite3.connect('/var/lib/email-sentinel/state.db')
    c = conn.cursor()
    c.execute('''
        SELECT pd.id, esq.sender, esq.subject_hash, 
               esq.stage2_score, esq.stage2_reasoning, esq.final_verdict
        FROM pending_decisions pd
        JOIN email_screening_queue esq ON pd.screening_id = esq.id
        WHERE pd.user_response IS NULL 
        AND (pd.hermes_notified = 0 OR pd.hermes_notified IS NULL)
    ''')
    
    alerts = [dict(row) for row in c.fetchall()]
    
    if alerts:
        with open(ALERT_FILE, 'w') as f:
            json.dump({'alerts': alerts, 'timestamp': datetime.now().isoformat()}, f)
        
        # Mark as notified
        for alert in alerts:
            c.execute('UPDATE pending_decisions SET hermes_notified = 1 WHERE id = ?', 
                     (alert['decision_id'],))
        conn.commit()
    
    conn.close()
```

### Hermes Check Command
User asks "check quarantines" → Hermes reads alert file → sends DM notification:
```
🚨 EMAIL QUARANTINED
From: sender@example.com
Subject: URGENT: Account suspended!
Score: 85/100
Reason: Uses urgency manipulation...

Reply with:
trust 42 - Approve sender
block 42 - Block sender
```

### User Response Flow
```
User: trust 42
Hermes: UPDATE pending_decisions SET user_response = 'TRUST' WHERE id = 42
        INSERT OR REPLACE INTO sender_lists (email_address, ...) VALUES (sender, 'TRUSTED', ...)
Hermes: ✅ Sender approved and whitelisted
```

## Testing the Full Flow

1. **Temporarily remove test sender from whitelist**
   ```sql
   DELETE FROM sender_lists WHERE email_address = 'your_test@gmail.com';
   ```

2. **Send test email** from that address with suspicious subject

3. **Wait for processing** (may take 2-5 minutes due to Gmail/handler delays)

4. **Verify email in spam folder** — Handler should have moved it

5. **Check Hermes DMs** — Should receive quarantine notification

6. **Approve via trust command** → Sender re-added to whitelist

7. **Send second test email** → Should auto-approve and stay in INBOX

## Verification

Before going live:
- [ ] Test container spawns and terminates cleanly
- [ ] Test with known prompt injection attempt (should flag)
- [ ] Test with legitimate email (should pass or prompt user)
- [ ] Verify user TRUST command auto-approves future emails
- [ ] Verify user DENY command marks Gmail spam and drops future emails
- [ ] Confirm agent cannot see quarantined email content
- [ ] **CRITICAL**: Verify BLOCKED emails are moved to Gmail SPAM, not left in INBOX
- [ ] Verify whitelisted senders skip LLM analysis (faster processing)
- [ ] Test with temporarily removed whitelist entry (simulates unknown sender)
- [ ] Confirm database constraints allow only 'TRUST'/'DENY' (not 'APPROVED')

---

## References
- Gmail Push Notifications: https://developers.google.com/gmail/api/guides/push
- Distroless images: https://github.com/GoogleContainerTools/distroless
- OpenRouter API: https://openrouter.ai/docs
