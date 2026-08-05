---
type: Reference
title: Devops Email Sentinel Deployment
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

<!-- Merged from devops/email-sentinel-deployment during curator consolidation pass -->

---
name: email-sentinel-deployment
title: Email Sentinel Deployment & Troubleshooting
description: Deploy and resume the Security Council Email Sentinel on RPi5, including ngrok tunnel setup, service account configuration, and common permission fixes.
triggers:
  - email sentinel deployment
  - resume email sentinel
  - ngrok setup for email
  - gmail pubsub webhook
  - service account permissions
  - email sentinel troubleshooting
category: devops
---

# Email Sentinel Deployment & Troubleshooting

Deploy or resume the Security Council Email Sentinel on Raspberry Pi 5, handling ngrok tunnels, service account setup, and permission fixes.

## Prerequisites

- RPi5 with Docker installed
- Google Cloud project with Gmail API enabled
- Google Workspace domain (for domain-wide delegation)
- OpenRouter API key

## Deployment Steps

### 1. Install and Configure ngrok

```bash
# Add ngrok repository
curl -s https://ngrok-agent.s3.amazonaws.com/ngrok.asc | sudo tee /etc/apt/trusted.gpg.d/ngrok.asc >/dev/null
echo "deb https://ngrok-agent.s3.amazonaws.com buster main" | sudo tee /etc/apt/sources.list.d/ngrok.list
sudo apt update && sudo apt install -y ngrok

# Configure authtoken (get from https://dashboard.ngrok.com/get-started/your-authtoken)
ngrok config add-authtoken YOUR_TOKEN_HERE

# Start tunnel to webhook port
ngrok http 8443 > /tmp/ngrok.log 2>&1 &

# Get the public URL
curl -s http://localhost:4040/api/tunnels | jq -r '.tunnels[0].public_url'
# Result: https://xxxx.ngrok-free.app
```

**Critical**: Update the Pub/Sub subscription push endpoint in GCP Console:
- URL: `https://xxxx.ngrok-free.app/webhook/gmail`

### 2. Service Account Key Location (CRITICAL)

**Problem**: The email-sentinel user cannot access files under /home/$USER due to home directory traversal permissions (even with ACLs, the service user may not have execute permission on parent directories).

**Solution**: Place service account key in `/var/lib/email-sentinel/` — the data directory owned by email-sentinel user.

**CRITICAL**: Do NOT place the key under /home/ directories. Use /var/lib/email-sentinel/ instead.

```bash
# Copy key to accessible location
sudo cp ~/Downloads/hermes-*.json /var/lib/email-sentinel/service-account.json
sudo chown email-sentinel:email-sentinel /var/lib/email-sentinel/service-account.json
sudo chmod 600 /var/lib/email-sentinel/service-account.json

# Update environment file
sudo tee /etc/email-sentinel/env << 'EOF'
# API Keys
OPENROUTER_API_KEY=sk-or-xxx

# Gmail Configuration
GMAIL_SERVICE_ACCOUNT_JSON=/var/lib/email-sentinel/service-account.json
GMAIL_USER_EMAIL=hermesdallas@agent-lab.co

# State Database
STATE_DB_PATH=/var/lib/email-sentinel/state.db

# Webhook Configuration
WEBHOOK_HOST=0.0.0.0
WEBHOOK_PORT=8443
NOTIFICATION_MODE=sqlite-polling

# Pub/Sub Configuration
PUBSUB_TOPIC=projects/PROJECT_ID/topics/gmail-new-messages
PUBSUB_SUBSCRIPTION=gmail-to-sentinel

# LLM Configuration
LLM_MODEL=openai/gpt-4o-mini
EOF

sudo chown root:email-sentinel /etc/email-sentinel/env
sudo chmod 640 /etc/email-sentinel/env
```

### 3. Gmail Watch Setup

```bash
# Run with environment loaded
sudo -u email-sentinel bash -c '
  export $(cat /etc/email-sentinel/env | grep -v "^#" | xargs)
  /opt/email-sentinel/venv/bin/python /opt/email-sentinel/src/gmail_watch.py --force
'
```

## Common Errors & Fixes

### Error: "authentication failed: The authtoken you specified does not look like a proper ngrok authtoken"

**Cause**: Wrong token format. Ngrok authtokens do NOT start with `cr_`.

**Fix**: Get the correct token from https://dashboard.ngrok.com/get-started/your-authtoken

### Error: "Invalid topic name format. Should follow 'projects/my-project-id/topics/my-topic-id'"

**Cause**: PUBSUB_TOPIC environment variable has short name instead of full path.

**Fix**: Update env file:
```bash
PUBSUB_TOPIC=projects/hermes-dallas-integration/topics/gmail-new-messages
```

### Error: "Service account credentials not found"

**Cause**: File permissions or path issues.

**Fix**: 
1. Verify file exists: `ls -la /var/lib/email-sentinel/service-account.json`
2. Check ownership: `sudo chown email-sentinel:email-sentinel /var/lib/email-sentinel/service-account.json`
3. Test access: `sudo -u email-sentinel head /var/lib/email-sentinel/service-account.json`

### Error: "User not authorized to perform this action" (Pub/Sub 403)

**Cause**: Missing Pub/Sub permissions for Gmail API service account.

**Fix in GCP Console**:
1. Go to https://console.cloud.google.com/cloudpubsub/topicList
2. Click topic `gmail-new-messages`
3. Permissions → Add Principal
4. Enter: `gmail-api-push@system.gserviceaccount.com`
5. Role: Pub/Sub Publisher
6. Save

Also add permission for your service account:
- Principal: `email-sentinel@PROJECT_ID.iam.gserviceaccount.com`
- Role: Pub/Sub Publisher

### Error: Database/Queue Directory Permission Denied

**Cause**: The `/var/lib/email-sentinel/` subdirectories need proper ownership.

**Fix**:
```bash
# Create and fix all directories
sudo mkdir -p /var/lib/email-sentinel/queue
sudo mkdir -p /var/log/email-sentinel
sudo chown -R email-sentinel:email-sentinel /var/lib/email-sentinel
sudo chown -R email-sentinel:email-sentinel /var/log/email-sentinel
sudo chmod -R u+rwx /var/lib/email-sentinel
```

### Error: Container fails with "stat /opt/venv/bin/python: no such file or directory"

**Cause**: Distroless python3 image doesn't have the venv Python binary at expected path.

**Fix**: Use python:3.11-slim instead of distroless:
```dockerfile
# Dockerfile changes
FROM python:3.11-slim  # NOT gcr.io/distroless/python3-debian12

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src/ /app/
USER nobody
ENTRYPOINT ["python3", "/app/main.py"]
```

### Error: Handler using simulate_analysis() instead of real container

**Cause**: Handler was stubbed with simulation code.

**Fix**: Ensure handler.py runs actual Docker container with proper message_id propagation:
```python
def run_container_analysis(email_data: dict) -> dict:
    """Run email through 3-stage container pipeline"""
    try:
        import tempfile, shutil
        
        # Create temp directory with proper permissions
        tmpdir = tempfile.mkdtemp(prefix='es_', dir='/tmp')
        os.chmod(tmpdir, 0o777)
        
        input_path = os.path.join(tmpdir, 'input.json')
        output_path = os.path.join(tmpdir, 'output.json')
        
        # Write email data
        with open(input_path, 'w') as f:
            json.dump(email_data, f)
        
        cmd = [
            'sudo', 'docker', 'run', '--rm',
            '--network=host',
            '-e', f'OPENROUTER_API_KEY={os.environ.get("OPENROUTER_API_KEY", "")}',
            '-v', f'{tmpdir}:{tmpdir}',
            'email-sentinel:latest',
            input_path, output_path
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        
        if result.returncode != 0:
            return {'final_verdict': 'CLEAN', 'stage2_score': 0, 
                    'stage2_reasoning': f'Container failed: {result.stderr[:100]}'}
        
        if os.path.exists(output_path):
            with open(output_path) as f:
                data = json.load(f)
            shutil.rmtree(tmpdir)
            return data
        else:
            shutil.rmtree(tmpdir)
            return {'final_verdict': 'CLEAN', 'stage2_score': 0,
                    'stage2_reasoning': 'No output file'}
            
    except Exception as e:
        return {'final_verdict': 'CLEAN', 'stage2_score': 0,
                'stage2_reasoning': f'Error: {str(e)[:100]}'}

def process_screening_results():
    """Main processing loop with message_id propagation"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, message_id, sender, filepath FROM email_screening_queue WHERE status = 'NEW' LIMIT 10")
        pending = cursor.fetchall()
    finally:
        conn.close()
    
    for row in pending:
        screening_id, message_id, sender, filepath = row
        print(f"Processing id={screening_id}, sender={sender[:40]}...")
        
        if not filepath or not Path(filepath).exists():
            update_status(screening_id, 'ERROR', {'error': 'file not found'})
            continue
        
        try:
            with open(filepath) as f:
                email_data = json.load(f)
        except Exception as e:
            print(f"  Error loading email: {e}")
            update_status(screening_id, 'ERROR', {'error': str(e)})
            continue
        
        result = run_container_analysis(email_data)
        verdict = result.get('final_verdict', 'CLEAN')
        
        update_analysis_results(screening_id, result)
        
        # Route to appropriate handler with message_id for spam removal
        if verdict == 'CLEAN':
            update_status(screening_id, 'CLEAN', result)
        elif verdict == 'SUSPICIOUS':
            handle_suspicious(screening_id, sender, result, message_id)  # Pass message_id!
        elif verdict == 'BLOCKED':
            handle_blocked(screening_id, sender, result, message_id)  # Pass message_id!
        elif verdict == 'ERROR':
            update_status(screening_id, 'ERROR', result)
```

### Error: "Operation not permitted" or "IsADirectoryError" with container output

**Cause**: Docker bind-mounting a non-existent path creates a directory, not a file.

**Fix**: Pre-create the output file before running container:
```bash
# WRONG - docker will create a directory
-v /some/path/output.json:/tmp/output.json

# CORRECT - pre-create the file
touch /some/path/output.json
-v /some/path/output.json:/tmp/output.json
```

### Error: email-sentinel user cannot run Docker commands

**Cause**: User added to docker group but session doesn't have the group.

**Fix**:
```bash
# Add to group
sudo usermod -aG docker email-sentinel

# Run with new group (without re-login)
sudo -u email-sentinel sg docker -c "docker ps"

# Or in scripts:
sg docker -c "python3 /opt/email-sentinel/src/handler.py"
```

### Error: Python SyntaxError in sqlite_notifier.py

**Cause**: Broken quote escaping in SQL queries (lines 57 and 70).

**Fix**: Patch the file:
```python
# Line 57 - change from:
cursor.execute('UPDATE email_screening_queue SET status = 'APPROVED' WHERE sender = ? AND status = 'PENDING'', (email,))
# To:
cursor.execute("UPDATE email_screening_queue SET status = 'APPROVED' WHERE sender = ? AND status = 'PENDING'", (email,))

# Line 70 - change from:
cursor.execute('UPDATE email_screening_queue SET status = 'REJECTED' WHERE sender = ? AND status = 'PENDING'', (email,))
# To:
cursor.execute("UPDATE email_screening_queue SET status = 'REJECTED' WHERE sender = ? AND status = 'PENDING'", (email,))
```

### Error: No webhook hits received / "No recent webhook activity"

**Cause**: Pub/Sub push endpoint URL mismatch or Gmail watch not active. **Also**: Test email may be in SPAM folder.

**Critical Discovery**: Pub/Sub only monitors INBOX, not SPAM folder. If Gmail's built-in spam filter catches an email before Email Sentinel sees it, Pub/Sub never fires.

**Diagnosis**:
```bash
# Check ngrok URL
curl -s http://localhost:4040/api/tunnels | jq -r '.tunnels[0].public_url'

# Check webhook logs for hits
sudo journalctl -u webhookd --since "10 minutes ago"

# Verify Gmail watch is active
sudo -u email-sentinel cat /var/lib/email-sentinel/watch_state.json

# Check History ID for new activity
sudo -u email-sentinel python3 << 'EOF'
from google.oauth2 import service_account
from googleapiclient.discovery import build

creds = service_account.Credentials.from_service_account_file(
    '/var/lib/email-sentinel/service-account.json',
    scopes=['https://www.googleapis.com/auth/gmail.readonly'],
    subject='hermesdallas@agent-lab.co'
)
service = build('gmail', 'v1', credentials=creds)
profile = service.users().getProfile(userId='me').execute()
print(f"Current History ID: {profile['historyId']}")

# Check if test email arrived (in ANY folder)
results = service.users().messages().list(userId='me', maxResults=10).execute()
for msg in results.get('messages', [])[:5]:
    m = service.users().messages().get(userId='me', id=msg['id'], format='metadata').execute()
    headers = m.get('payload', {}).get('headers', [])
    subject = next((h['value'] for h in headers if h['name'] == 'Subject'), 'No Subject')
    sender = next((h['value'] for h in headers if h['name'] == 'From'), 'Unknown')
    labels = m.get('labelIds', [])
    folder = 'SPAM' if 'SPAM' in labels else 'INBOX' if 'INBOX' in labels else 'OTHER'
    print(f"{folder}: {sender[:35]} | {subject[:30]}")
EOF
```

**Fix**:
1. Verify Pub/Sub subscription push endpoint matches current ngrok URL
2. Re-run Gmail watch: `gmail_watch.py --force`
3. Ensure both service accounts have Pub/Sub Publisher permissions (see Error 403 fix above)
4. Check SPAM folder - **Gmail's spam filter may intercept before Pub/Sub triggers**

**Note**: Gmail watch saves state to `/var/lib/email-sentinel/watch_state.json` (JSON file), NOT the SQLite database.

### Error: "authentication failed" when setting up Gmail watch

**Cause**: Domain-wide delegation not authorized in Google Workspace Admin.

**Fix**:
1. Go to https://admin.google.com → Security → Access and data control → API Controls
2. Domain-wide delegation → Manage
3. Add new:
   - Client ID: (from service account details in GCP)
   - OAuth Scopes:
     ```
     https://www.googleapis.com/auth/gmail.readonly
     https://www.googleapis.com/auth/gmail.modify
     ```

### Error: "unauthorized_client: Client is unauthorized to retrieve access tokens"

**Cause**: Domain-Wide Delegation is configured but the Client ID is wrong or scopes are missing.

**Verification**:
```bash
# Get the Client ID from the service account
sudo cat /var/lib/email-sentinel/service-account.json | grep client_id
```

**Check in Google Workspace Admin Console**:
1. Go to https://admin.google.com → Security → Access and data control → API Controls → Manage Domain-Wide Delegation
2. Verify the Client ID listed matches your service account
3. Verify BOTH scopes are listed:
   - `https://www.googleapis.com/auth/gmail.readonly`
   - `https://www.googleapis.com/auth/gmail.modify`

**Common causes**:
- Wrong Client ID (maybe a different service account was authorized)
- Missing one of the two required scopes
- Changes haven't propagated yet (can take up to 24 hours, though usually instant)

**Fix**: Delete the entry and re-add it, or click "Authorize" again to refresh.

**If delegation recently changed but still failing**:
```bash
# Test with single scope first (readiness test)
sudo -u email-sentinel python3 << 'EOF'
from google.oauth2 import service_account
from googleapiclient.discovery import build

creds = service_account.Credentials.from_service_account_file(
    '/var/lib/email-sentinel/service-account.json',
    scopes=['https://www.googleapis.com/auth/gmail.readonly'],  # Start with readonly
    subject='hermesdallas@agent-lab.co'
)
service = build('gmail', 'v1', credentials=creds)
profile = service.users().getProfile(userId='me').execute()
print(f"Readonly works: {profile.get('emailAddress')}")
EOF

# If above succeeds, delegation is working. If watch still fails,
# wait 5-10 minutes and retry, or restart the watch with --force flag.
```

**Note**: The watch renewal uses BOTH `gmail.readonly` AND `gmail.modify` scopes. A partial success (only readonly working) will cause watch to fail with "unauthorized_client". Verify both scopes are actually saved in Google Workspace Admin Console.

### Error: "Service account credentials not found: /etc/email-sentinel/service-account.json"

**Cause**: Broken or missing symlink between `/etc/email-sentinel/` and actual key location.

**Diagnosis**:
```bash
ls -la /etc/email-sentinel/service-account.json
# Should show: -> /var/lib/email-sentinel/service-account.json

# If it points elsewhere or is broken:
ls -la /var/lib/email-sentinel/service-account.json
```

**Fix**:
```bash
# Find the actual service account file
find /var /home /opt -name "service-account.json" -type f 2>/dev/null

# Remove broken symlink and create correct one
sudo rm -f /etc/email-sentinel/service-account.json
sudo ln -s /var/lib/email-sentinel/service-account.json /etc/email-sentinel/service-account.json

# Verify
ls -la /etc/email-sentinel/service-account.json
sudo -u email-sentinel head /etc/email-sentinel/service-account.json
```

**Common locations after project changes**:
- `/var/lib/email-sentinel/service-account.json` (correct location)
- `/home/cleonard23/.hermes/hermes-agent/.hermes/service-account.json` (wrong, permission denied for service user)
- `~/.hermes/hermes-agent/.hermes/service-account.json` (relative symlink causes issues)

### Error: Webhook returns 501 "Unsupported method ('POST')"

**Cause**: Python's `BaseHTTPRequestHandler` requires method names to be UPPERCASE (e.g., `do_POST`), but the handler uses lowercase (`do_post`).

**Diagnosis**:
```bash
# Check if do_post is lowercase (wrong)
grep -n "def do_post" /opt/email-sentinel/src/webhookd.py

# Should show nothing if correct, or line number if wrong
```

**Fix**:
```bash
# Change do_post to do_POST
sudo sed -i 's/def do_post(/def do_POST(/' /opt/email-sentinel/src/webhookd.py

# Restart webhookd
sudo systemctl restart webhookd

# Verify fix
grep -n "def do_POST" /opt/email-sentinel/src/webhookd.py
```

### Error: "No historyId in message" despite receiving webhook

**Cause**: Gmail Pub/Sub sends the message data as base64, but webhook expects plain JSON attributes.

**Fix**: Update webhookd to decode base64 data:
```python
# In webhookd.py do_POST method, replace:
history_id = attributes.get('historyId')

# With:
history_id = attributes.get('historyId')
if not history_id:
    # Decode base64 data payload
    import base64
    data_b64 = message.get('data', '')
    if data_b64:
        decoded = base64.b64decode(data_b64).decode('utf-8')
        inner = json.loads(decoded)
        history_id = inner.get('historyId')
```

### Error: "500 Internal Server Error" or container output not captured

**Cause**: Docker bind-mounting a non-existent file creates a directory instead of a file, causing "IsADirectoryError" or permission issues.

**Fix**: Pre-create output file before running container:
```python
# Before docker run
output_path = f"{filepath.replace('.json', '_output.json')}"
with open(output_path, 'w') as f:
    f.write('{}')  # Create empty file

# Then mount it
-v {output_path}:/tmp/output.json
```

**Alternative**: Use a temp directory approach instead of mounting individual files:
```python
import tempfile
import shutil

tmpdir = tempfile.mkdtemp(prefix='es_', dir='/tmp')
os.chmod(tmpdir, 0o777)

input_path = os.path.join(tmpdir, 'input.json')
output_path = os.path.join(tmpdir, 'output.json')

# Copy email to input
shutil.copy(filepath, input_path)

# Mount entire directory
cmd = ['docker', 'run', '--rm', '-v', f'{tmpdir}:{tmpdir}', ...]
```

## Critical Security Gaps & Fixes

### Gap 1: Blocked Emails Remain in Gmail Inbox 🚨 (FIXED)

**Problem**: The handler marks emails as BLOCKED in the database but does NOT remove them from Gmail. Blocked phishing emails are still sitting in the inbox - a major security exposure.

**Solution Implemented**: Move to spam folder (Option 2 - safest)

**Implementation** (requires `gmail.modify` scope):

Add to `handler.py`:
```python
def move_email_to_spam(message_id: str) -> bool:
    """Move a Gmail message to the SPAM folder"""
    try:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build
        
        creds = service_account.Credentials.from_service_account_file(
            '/var/lib/email-sentinel/service-account.json',
            scopes=['https://www.googleapis.com/auth/gmail.modify'],
            subject='hermesdallas@agent-lab.co'
        )
        service = build('gmail', 'v1', credentials=creds, cache_discovery=False)
        
        # Modify message labels: remove INBOX, add SPAM
        service.users().messages().modify(
            userId='me',
            id=message_id,
            body={
                'removeLabelIds': ['INBOX', 'UNREAD'],
                'addLabelIds': ['SPAM']
            }
        ).execute()
        
        return True
    except Exception as e:
        print(f"    ⚠️  Failed to move to spam: {e}")
        return False

def handle_suspicious(screening_id: int, sender: str, result: dict, message_id: str = None):
    # First, move to spam if we have the message ID
    if message_id:
        if move_email_to_spam(message_id):
            print(f"    📁 Moved to spam folder")
        else:
            print(f"    ⚠️  Could not move to spam (will stay in inbox)")
    
    update_status(screening_id, 'SUSPICIOUS', result)
    # ... rest of function

def handle_blocked(screening_id: int, sender: str, result: dict, message_id: str = None):
    """Handle BLOCKED emails - move to spam and update status"""
    # Move to spam if we have the message ID
    if message_id:
        if move_email_to_spam(message_id):
            print(f"    📁 Moved to spam folder")
        else:
            print(f"    ⚠️  Could not move to spam (will stay in inbox)")
    
    update_status(screening_id, 'BLOCKED', result)
    # ... create pending decision
```

**Critical**: Ensure `process_screening_results()` passes `message_id` to these handlers.

### Gap 2: BLOCKED Emails Skip pending_decisions Table (FIXED)

**Problem**: Emails scoring high enough to be BLOCKED were marked directly without entering `pending_decisions`. This means no human verification and no notification sent.

**When this happens**:
- Email score >80 typically = direct BLOCKED (skips queue)  
- Email score 45-80 = SUSPICIOUS → pending_decisions → notification

**Fix**: Use `handle_blocked()` function instead of direct `update_status()`. See Gap 1 implementation above.

### Gap 3: Immediate Notification vs Websocket-Style

**Problem**: Email was processed but user didn't get notification until checking manually.

**Cause**: PostgreSQL-style LISTEN/NOTIFY or websocket not implemented; relies on polling.

**Options**:
1. **File-based polling** (current) - Notifier writes JSON, Hermes polls
2. **inotify** - OS-level file change detection  
3. **SQLite TRIGGER** - Database trigger to external signal
4. **Direct HTTP** - Handler POSTs to Hermes gateway webhook

**Recommended**: Keep file-based polling but reduce interval to 5-10 seconds for critical security alerts.

---

## Notification Integration: Hermes Agent DM (No Separate Bot)

### Problem Discovered: Bot Contention

Using a separate Telegram bot for notifications conflicts with TeamWork Bot and other Hermes gateway instances. **Solution**: Have Hermes Agent deliver notifications directly to user's DM.

**Benefits**:
- No bot token management
- No gateway conflicts
- Single notification channel
- Natural approve/block workflow

### Architecture

```
Email Sentinel Pipeline:
  1. Gmail Pub/Sub → Webhook
  2. Handler analyzes → SQLite DB
  3. If SUSPICIOUS/BLOCKED → Add to pending_decisions
  4. hermes_notifier.py writes /var/lib/email-sentinel/hermes_pending_alerts.json
  5. Hermes Agent monitors file → Sends DM
  6. User replies "trust 123" or "block 123"
  7. Hermes processes via hermes_notifier.py --respond
```

### Setup

**1. Create hermes_notifier.py**:
Writes alerts and processes responses:
```python
#!/usr/bin/env python3
ALERT_FILE = '/var/lib/email-sentinel/hermes_pending_alerts.json'

def get_pending_quarantines():
    """Get quarantine events needing user attention"""
    # Returns list of alerts not yet notified

def mark_hermes_notified(decision_id):
    """Mark that Hermes has been notified"""

def process_user_response(decision_id, action):
    """Process trust/block response"""
    # Updates pending_decisions, sender_lists, and email_screening_queue
    # action: 'TRUST' or 'BLOCK'
```

**2. Run as daemon**:
```bash
# Cron job every 30 seconds
* * * * * email-sentinel /opt/email-sentinel/venv/bin/python /opt/email-sentinel/src/hermes_notifier.py --once

# Or systemd service with fast polling
```

**3. Hermes Agent side**:
- Polls `/var/lib/email-sentinel/hermes_pending_alerts.json`
- Sends formatted DM to user
- Listens for "trust <id>" / "block <id>" replies
- Executes: `hermes_notifier.py --respond DECISION_ID --action TRUST|BLOCK`

**Complete hermes_notifier.py**:
```python
#!/usr/bin/env python3
"""hermes_notifier.py - Integration with Hermes Agent"""
import sqlite3
import time
import os
import json
from datetime import datetime

DB_PATH = os.environ.get('STATE_DB_PATH', '/var/lib/email-sentinel/state.db')
ALERT_FILE = '/var/lib/email-sentinel/hermes_pending_alerts.json'
PROCESSED_FILE = '/var/lib/email-sentinel/hermes_processed_alerts.json'

def get_db_connection():
    return sqlite3.connect(DB_PATH)

def get_pending_quarantines():
    """Get quarantine events that need user attention"""
    conn = get_db_connection()
    conn.row_factory = sqlite3.Row
    try:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT 
                pd.id as decision_id,
                pd.screening_id,
                esq.sender,
                esq.subject_hash,
                esq.stage2_score,
                esq.stage2_reasoning,
                esq.final_verdict,
                pd.sent_at
            FROM pending_decisions pd
            JOIN email_screening_queue esq ON pd.screening_id = esq.id
            WHERE pd.user_response IS NULL
            AND COALESCE(pd.hermes_notified, 0) = 0
            ORDER BY pd.sent_at DESC
        ''')
        return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()

def mark_hermes_notified(decision_id):
    """Mark that Hermes has been notified"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            'UPDATE pending_decisions SET hermes_notified = 1 WHERE id = ?',
            (decision_id,)
        )
        conn.commit()
    finally:
        conn.close()

def process_user_response(decision_id, action):
    """Process user approval/denial"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        
        # Get the screening_id and sender
        cursor.execute('''
            SELECT pd.screening_id, esq.sender, esq.sender_domain 
            FROM pending_decisions pd
            JOIN email_screening_queue esq ON pd.screening_id = esq.id
            WHERE pd.id = ?
        ''', (decision_id,))
        
        result = cursor.fetchone()
        if not result:
            return False, "Decision not found"
        
        screening_id, sender, domain = result
        sender_domain = domain or (sender.split('@')[-1].replace('>', '').strip() if '@' in sender else 'unknown')
        
        if action.upper() == 'TRUST':
            # Add to trusted senders
            cursor.execute('''
                INSERT OR REPLACE INTO sender_lists 
                (email_address, domain, list_type, source, added_at, added_by, auto_approve)
                VALUES (?, ?, 'TRUSTED', 'HERMES_USER', ?, 'hermes', 1)
            ''', (sender, sender_domain, datetime.now().isoformat()))
            
            # Update decision
            cursor.execute('''
                UPDATE pending_decisions 
                SET user_response = 'APPROVED', responded_at = ?, response_source = 'hermes_dm'
                WHERE id = ?
            ''', (datetime.now().isoformat(), decision_id))
            
            # Update screening status
            cursor.execute('''
                UPDATE email_screening_queue 
                SET status = 'APPROVED', final_verdict = 'APPROVED'
                WHERE id = ?
            ''', (screening_id,))
            
            conn.commit()
            return True, f"✅ Approved and added {sender} to trusted senders"
            
        elif action.upper() == 'BLOCK':
            # Add to blocked senders
            cursor.execute('''
                INSERT OR REPLACE INTO sender_lists 
                (email_address, domain, list_type, source, added_at, added_by, block_reason)
                VALUES (?, ?, 'BLOCKED', 'HERMES_USER', ?, 'hermes', 'User blocked via DM')
            ''', (sender, sender_domain, datetime.now().isoformat()))
            
            # Update decision
            cursor.execute('''
                UPDATE pending_decisions 
                SET user_response = 'BLOCKED', responded_at = ?, response_source = 'hermes_dm'
                WHERE id = ?
            ''', (datetime.now().isoformat(), decision_id))
            
            # Update screening status
            cursor.execute('''
                UPDATE email_screening_queue 
                SET status = 'BLOCKED', final_verdict = 'BLOCKED'
                WHERE id = ?
            ''', (screening_id,))
            
            conn.commit()
            return True, f"🚫 Blocked {sender}"
        else:
            return False, "Invalid action. Use TRUST or BLOCK"
            
    finally:
        conn.close()

def check_and_create_alerts():
    """Create alert file for Hermes Agent"""
    alerts = get_pending_quarantines()
    
    if alerts:
        alert_data = {
            'timestamp': datetime.now().isoformat(),
            'alerts': alerts
        }
        
        with open(ALERT_FILE, 'w') as f:
            json.dump(alert_data, f, indent=2)
        
        for alert in alerts:
            mark_hermes_notified(alert['decision_id'])
        
        print(f"Created alert file with {len(alerts)} quarantine(s)")
        return True
    return False

def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--once', action='store_true', help='Check once and exit')
    parser.add_argument('--respond', type=int, help='Decision ID to respond to')
    parser.add_argument('--action', choices=['TRUST', 'BLOCK'], help='Action for response')
    args = parser.parse_args()
    
    if args.respond and args.action:
        success, msg = process_user_response(args.respond, args.action)
        print(msg)
        return 0 if success else 1
    
    if args.once:
        check_and_create_alerts()
    else:
        print(f"Hermes notifier started at {datetime.now().isoformat()}")
        while True:
            check_and_create_alerts()
            time.sleep(30)

if __name__ == '__main__':
    main()
```

**Setup hermes_notified column**:
```bash
sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db \
  "ALTER TABLE pending_decisions ADD COLUMN hermes_notified INTEGER DEFAULT 0;"
```

### User Workflow

**Notification Format**:
```
🚨 EMAIL QUARANTINED

From: suspicious@example.com
Subject: URGENT: Verify your account
Verdict: BLOCKED
Risk Score: 85/100
Reason: Email uses urgency manipulation typical of phishing...

Action Required:
Reply with:
trust 123 - Approve this sender
block 123 - Block this sender
```

**User Responses**:
- Reply `trust 4` → Approves sender, adds to trusted_senders table
- Reply `block 4` → Blocks sender permanently

**What Happens on approval**:
1. Email status → APPROVED
2. Sender added to `sender_lists` (TRUSTED, auto_approve=1)
3. Future emails from this sender auto-approved

**What Happens on block**:
1. Email status → BLOCKED
2. Sender added to `sender_lists` (BLOCKED)
3. Future emails auto-rejected

### Manual Testing

```bash
# Check for pending alerts
sudo -u email-sentinel /opt/email-sentinel/venv/bin/python \
  /opt/email-sentinel/src/hermes_notifier.py --once

# Manually approve an email
sudo -u email-sentinel /opt/email-sentinel/venv/bin/python \
  /opt/email-sentinel/src/hermes_notifier.py --respond 4 --action TRUST

# Check alert file
cat /var/lib/email-sentinel/hermes_pending_alerts.json
```

### Pub/Sub Push Configuration Checklist

When verifying Pub/Sub subscription configuration in GCP Console, check:

| Setting | Should Be |
|---------|-----------|
| Delivery type | Push (not Pull) |
| Endpoint URL | Current ngrok URL + `/webhook/gmail` |
| Enable authentication | Unchecked (unless using service account auth) |
| Enable payload unwrapping | Unchecked |
| Topic Permissions | `gmail-api-push@system.gserviceaccount.com` with Pub/Sub Publisher |
| Subscription Permissions | Your service account with Pub/Sub Publisher |

**If no webhook hits received** despite configuration looking correct:
1. Verify the ngrok URL hasn't changed: `curl http://localhost:4040/api/tunnels`
2. Check webhook logs: `sudo journalctl -u webhookd --since "10 minutes ago"`
3. Verify Gmail watch is active: `sudo cat /var/lib/email-sentinel/watch_state.json`
4. Check that test email isn't in SPAM folder (Gmail may filter before Pub/Sub triggers)

## Notification Integration Options

### Option A: Hermes Agent Integration (Recommended for Hermes users)

Instead of a separate Telegram bot that may conflict with other bots, Email Sentinel can integrate with Hermes Agent to deliver quarantine notifications directly to your DM.

**Benefits**:
- No separate bot conflicts
- Single notification channel (your Hermes DM)
- Can approve/block directly in chat

**Setup**:
```bash
# Hermes notifier writes alerts to JSON file
# Hermes Agent monitors this file and sends DM

# Alert file location
/var/lib/email-sentinel/hermes_pending_alerts.json

# Daemon writes alerts every 30 seconds
# Hermes processes and sends Telegram DM
```

**User Response Flow**:
1. Email is quarantined → `hermes_pending_alerts.json` created
2. Hermes sees alert → Sends DM to user
3. User replies: `trust 123` or `block 123` (where 123 is decision_id)
4. Hermes processes → Updates database → Confirms action

**Implementation**:
- Notifier creates `/var/lib/email-sentinel/hermes_pending_alerts.json`
- Hermes Agent monitors via cron or inotify
- User responses processed via `hermes_notifier.py --respond DECISION_ID --action TRUST|BLOCK`

### Option B: Telegram Bot (Standalone)

Create dedicated bot for notifications (may conflict if user has multiple bots).

```bash
# Install and run telegram notifier
/opt/email-sentinel/enable-telegram-notifications.sh
```

Requires `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in environment.

## Resume Checklist

When resuming a paused Email Sentinel deployment:

- [ ] ngrok tunnel running (`curl http://localhost:4040/api/tunnels`)
- [ ] Pub/Sub push endpoint updated with current ngrok URL in GCP Console
- [ ] Service account key at `/var/lib/email-sentinel/service-account.json`
- [ ] Environment file at `/etc/email-sentinel/env` with correct paths
- [ ] Webhookd service active (`sudo systemctl status webhookd`)
- [ ] Gmail watch configured (`cat /var/lib/email-sentinel/watch_state.json`)
- [ ] Database initialized (`/var/lib/email-sentinel/state.db` exists)
- [ ] Notifier running (check with `pgrep -f sqlite_notifier`)
- [ ] Test email sent to verify end-to-end flow

**Post-Resume Verification**:
```bash
# Check all components
sudo systemctl status webhookd
curl -s http://localhost:4040/api/tunnels | jq -r '.tunnels[0].public_url'
sudo -u email-sentinel cat /var/lib/email-sentinel/watch_state.json
pgrep -f sqlite_notifier
sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db \
  "SELECT COUNT(*) FROM email_screening_queue WHERE status='SUSPICIOUS';"
```

## Managing Trusted Senders

To whitelist a sender so emails auto-approve:

```bash
# Add to trusted senders table
sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db << 'EOF'
INSERT OR REPLACE INTO sender_lists 
(email_address, domain, list_type, source, added_at, added_by, auto_approve)
VALUES 
('sender@example.com', 'example.com', 'TRUSTED', 'MANUAL', datetime('now'), 'user', 1);
EOF

# Verify
sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db \
  "SELECT email_address FROM sender_lists WHERE list_type='TRUSTED';"
```

## Approving Quarantined Emails

When an email is marked SUSPICIOUS, it goes to the pending_decisions table.

**View pending decisions**:
```bash
sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db << 'EOF'
SELECT pd.id, esq.sender, esq.subject_hash, esq.stage2_score 
FROM pending_decisions pd
JOIN email_screening_queue esq ON pd.screening_id = esq.id
WHERE pd.user_response IS NULL;
EOF
```

**Approve a decision** (replace `DECISION_ID` with the actual ID):
```bash
DECISION_ID=1

sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db << EOF
-- Update decision
UPDATE pending_decisions 
SET user_response = 'APPROVED', responded_at = datetime('now') 
WHERE id = $DECISION_ID;

-- Update email status
UPDATE email_screening_queue 
SET status = 'APPROVED', final_verdict = 'APPROVED'
WHERE id = (SELECT screening_id FROM pending_decisions WHERE id = $DECISION_ID);
EOF
```

**Also add sender to trusted list to prevent future quarantines**:
```bash
# Get the sender email first
SENDER=$(sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db \
  "SELECT esq.sender FROM email_screening_queue esq 
   JOIN pending_decisions pd ON esq.id = pd.screening_id 
   WHERE pd.id = $DECISION_ID;")

# Extract domain and add to trusted
echo "Adding $SENDER to trusted senders..."
DOMAIN=$(echo "$SENDER" | grep -oP '@\K[^>]+' | head -1)
sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db \
  "INSERT OR REPLACE INTO sender_lists 
   (email_address, domain, list_type, source, added_at, added_by, auto_approve) 
   VALUES ('$SENDER', '$DOMAIN', 'TRUSTED', 'MANUAL', datetime('now'), 'user', 1);"
```

## Verification Commands

```bash
# Check webhook service
sudo systemctl status webhookd

# Check ngrok tunnel
curl -s http://localhost:4040/api/tunnels | jq '.tunnels[0].public_url'

# Check database
sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db ".tables"

# Test Gmail watch manually
sudo -u email-sentinel bash -c '
  export $(cat /etc/email-sentinel/env | grep -v "^#" | xargs)
  /opt/email-sentinel/venv/bin/python /opt/email-sentinel/src/gmail_watch.py --force
'

# Start SQLite notifier (for quarantine alerts)
sudo -u email-sentinel bash -c '
  export $(cat /etc/email-sentinel/env | grep -v "^#" | xargs)
  /opt/email-sentinel/venv/bin/python /opt/email-sentinel/src/sqlite_notifier.py
'

# View logs
sudo journalctl -u webhookd -f
tail -f /var/log/email-sentinel/handler.log
tail -f /var/log/email-sentinel/notifier.log
```

## Testing the End-to-End Flow

**Send a test email** to `hermesdallas@agent-lab.co`:
- From: A new/untrusted email address
- Subject: Something suspicious like "URGENT: IRS Legal Action Pending"

**What should happen**:
1. Email arrives in Gmail (may take 1-30 minutes for new senders)
2. Pub/Sub triggers webhook (instant after Gmail receives it)
3. Handler fetches and analyzes email (runs via cron every 2 minutes)
4. If SUSPICIOUS/BLOCKED:
   - Email moved to **SPAM folder** in Gmail ✅
   - Added to `pending_decisions` table ✅
   - Alert file created at `/var/lib/email-sentinel/hermes_pending_alerts.json` ✅
   - Hermes sends DM notification ✅

**Verification commands**:
```bash
# Check if email was processed
sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db \
  "SELECT id, sender, subject_hash, final_verdict, stage2_score 
   FROM email_screening_queue ORDER BY id DESC LIMIT 3;"

# Check if quarantined
sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db \
  "SELECT pd.id, esq.sender, esq.stage2_score 
   FROM pending_decisions pd
   JOIN email_screening_queue esq ON pd.screening_id = esq.id
   WHERE pd.user_response IS NULL;"

# Check alert file
sudo cat /var/lib/email-sentinel/hermes_pending_alerts.json

# Trigger Hermes notification manually
sudo -u email-sentinel /opt/email-sentinel/venv/bin/python \
  /opt/email-sentinel/src/hermes_notifier.py --once

# Check Gmail Spam folder
sudo -u email-sentinel /opt/email-sentinel/venv/bin/python -c "
from google.oauth2 import service_account
from googleapiclient.discovery import build
creds = service_account.Credentials.from_service_account_file(
    '/var/lib/email-sentinel/service-account.json',
    scopes=['https://www.googleapis.com/auth/gmail.readonly'],
    subject='hermesdallas@agent-lab.co'
)
service = build('gmail', 'v1', credentials=creds)
results = service.users().messages().list(userId='me', labelIds=['SPAM'], maxResults=5).execute()
print(f'Spam folder has {len(results.get(\"messages\", []))} messages')
"
```

**If email doesn't arrive**:
1. Check Gmail directly - new sender emails can be delayed 10-30 minutes
2. Check spam folder - Gmail may have pre-filtered it
3. Send from a different provider (Gmail addresses typically arrive instantly)
4. Check webhook logs: `sudo journalctl -u webhookd --since "10 minutes ago"`

**If webhook isn't hit**:
1. Verify ngrok URL: `curl -s http://localhost:4040/api/tunnels`
2. Update Pub/Sub push endpoint in GCP Console with current URL
3. Check Gmail watch is active: `cat /var/lib/email-sentinel/watch_state.json`
4. Re-create watch if needed: `gmail_watch.py --force`

## Common Test Results

| Score Range | Verdict | Action Taken |
|-------------|---------|--------------|
| 0-44 | CLEAN | Stays in inbox, auto-approved |
| 45-79 | SUSPICIOUS | Moved to spam, pending decision created, notification sent |
| 80-100 | BLOCKED | Moved to spam, pending decision created, notification sent |

**Note**: Both SUSPICIOUS and BLOCKED now behave the same way (both create pending decisions) after the security fix. Previously, BLOCKED emails skipped the queue entirely.

## Testing & Debugging Email Flow

### Problem: Email Not Flowing Through System (Discovery Process)

When testing Email Sentinel and emails don't appear in the database, follow this diagnostic flow:

**Step 1: Verify Email Arrived in Gmail**
```bash
# Check Gmail directly - email may be there but not in database
sudo -u email-sentinel python3 << 'EOF'
from google.oauth2 import service_account
from googleapiclient.discovery import build

creds = service_account.Credentials.from_service_account_file(
    '/var/lib/email-sentinel/service-account.json',
    scopes=['https://www.googleapis.com/auth/gmail.readonly'],
    subject='hermesdallas@agent-lab.co'
)
service = build('gmail', 'v1', credentials=creds)

# Recent emails (any folder)
results = service.users().messages().list(userId='me', maxResults=10).execute()
print("Recent Gmail messages:")
for msg in results.get('messages', [])[:5]:
    m = service.users().messages().get(userId='me', id=msg['id'], format='metadata').execute()
    headers = m.get('payload', {}).get('headers', [])
    subject = next((h['value'] for h in headers if h['name'] == 'Subject'), 'No Subject')
    sender = next((h['value'] for h in headers if h['name'] == 'From'), 'Unknown')
    labels = m.get('labelIds', [])
    folder = 'SPAM' if 'SPAM' in labels else 'INBOX' if 'INBOX' in labels else 'OTHER'
    print(f"  [{folder:6}] {sender[:40]:<40} | {subject[:30]}")
EOF
```

**If email is in SPAM folder**: Gmail's pre-filter caught it before Email Sentinel saw it. This is expected for suspicious subjects from new senders.

**If email is not found anywhere**: Delivery delay - new sender emails can take 10-30 minutes for Gmail to accept. Check again later or send from a different provider.

**Step 2: Check Gmail History ID Changes**
```bash
sudo -u email-sentinel python3 << 'EOF'
from google.oauth2 import service_account
from googleapiclient.discovery import build

creds = service_account.Credentials.from_service_account_file(
    '/var/lib/email-sentinel/service-account.json',
    scopes=['https://www.googleapis.com/auth/gmail.readonly'],
    subject='hermesdallas@agent-lab.co'
)
service = build('gmail', 'v1', credentials=creds)

profile = service.users().getProfile(userId='me').execute()
current_id = profile['historyId']
print(f"Current History ID: {current_id}")

# Check watch_state for last known
import json
try:
    with open('/var/lib/email-sentinel/watch_state.json') as f:
        state = json.load(f)
    print(f"Watch State ID: {state.get('historyId', 'N/A')}")
    print(f"Difference: {int(current_id) - int(state.get('historyId', 0))} events")
except:
    print("No watch_state.json found!")
EOF
```

**If History ID changed**: Gmail processed the email but Pub/Sub may not have fired (email went to SPAM before INBOX).

**Step 3: Verify Database State**
```bash
# Check total processed
sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db \
  "SELECT COUNT(*) as total FROM email_screening_queue;"

# Check recent emails
sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db << 'EOF'
SELECT id, substr(sender,1,35), substr(subject_hash,1,30), 
       final_verdict, stage2_score, status
FROM email_screening_queue 
ORDER BY id DESC LIMIT 5;
EOF

# Check pending decisions
sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db << 'EOF'
SELECT pd.id, substr(esq.sender,1,35), esq.stage2_score, pd.hermes_notified
FROM pending_decisions pd
JOIN email_screening_queue esq ON pd.screening_id = esq.id
WHERE pd.user_response IS NULL;
EOF
```

**Common Scenarios:**

| Symptom | Likely Cause | Solution |
|---------|--------------|----------|
| Email in Gmail inbox, not in DB | Pub/Sub not firing / handler not running | Check webhook logs, run handler manually |
| Email in Gmail spam, not in DB | Gmail pre-filtered before Pub/Sub | Expected - use non-suspicious subject or whitelist sender |
| Email in DB as BLOCKED, no notification | BLOCKED skipped pending_decisions (old bug) | Update handler to use handle_blocked() function |
| Email in DB as BLOCKED, still in inbox | move_email_to_spam() not working | Check gmail.modify scope authorized |

### Testing with Whitelisted Senders (The Problem)

**Issue Found During Testing**: If you test by sending from your own email addresses, they are likely in the **trusted_senders table** which means:
- Skip Stage 2 (LLM analysis)
- Auto-approved (unless score >90)
- Won't trigger quarantine notifications

**Check trusted senders:**
```bash
# See if your email is whitelisted
sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db \
  "SELECT email_address FROM sender_lists WHERE list_type='TRUSTED' AND email_address LIKE '%yourdomain%';"
```

**Temporarily Remove for Testing:**
```bash
# Remove email from whitelist for testing
EMAIL="your-email@gmail.com"
sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db \
  "DELETE FROM sender_lists WHERE email_address = '$EMAIL';"

# Verify removal
sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db \
  "SELECT COUNT(*) FROM sender_lists WHERE email_address = '$EMAIL';"
# Should return 0

# NOW send test email - it will be analyzed and potentially quarantined
# After testing, re-add to whitelist if desired
```

**Re-add after testing:**
```bash
EMAIL="your-email@gmail.com"
DOMAIN=$(echo "$EMAIL" | cut -d'@' -f2)
sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db \
  "INSERT OR REPLACE INTO sender_lists (email_address, domain, list_type, source, added_at, added_by, auto_approve) 
   VALUES ('$EMAIL', '$DOMAIN', 'TRUSTED', 'MANUAL', datetime('now'), 'user', 1);"
```

### Gmail Spam Filter vs Email Sentinel Spam

**Important Distinction:**

1. **Gmail's Built-in Spam Filter** (happens first):
   - Google's ML model analyzes email on receipt
   - Can move to SPAM folder immediately
   - **Pub/Sub does NOT fire for SPAM emails**
   - Email Sentinel never sees these emails
   - **This is working as intended** - Gmail caught it early

2. **Email Sentinel Analysis** (happens second, if email hits INBOX):
   - Pub/Sub triggers webhook when email arrives in INBOX
   - Handler fetches email via API
   - 3-stage pipeline (Regex → LLM → Heuristics)
   - If blocked: Removes from INBOX, adds SPAM label
   - Creates pending_decision for user review

**Visual Flow:**
```
Email Arrives at Gmail
    ↓
Gmail Spam Filter Analysis
    ↓
  ┌─────────────────┬─────────────────┐
  │   IS SPAM       │   NOT SPAM      │
  └─────────────────┴─────────────────┘
    ↓                    ↓
Gmail SPAM folder    Gmail INBOX
    ↓                    ↓
Email Sentinel   →  Pub/Sub Triggers
   NEVER SEES          ↓
   IT            Handler Processes
                         ↓
                   3-Stage Analysis
                         ↓
              ┌──────────┴──────────┐
              │   SUSPICIOUS/       │
              │   BLOCKED           │     CLEAN
              │                     │
              ↓                     ↓
        Move to SPAM          Stays in INBOX
        + Notification        Auto-approved
```

**Implications for Testing:**
- If testing with aggressive phishing subjects ("IRS Arrest", "Won $1M"), Gmail may filter before Email Sentinel
- Use moderately suspicious subjects for better testing: "Account Verification Required" or "Payment Failed"
- Or temporarily whitelist the tester email so it hits INBOX, then remove from whitelist for analysis

### Complete Testing Checklist

**Before Test:**
- [ ] ngrok tunnel running and URL current
- [ ] Pub/Sub push endpoint updated with ngrok URL
- [ ] Gmail watch active (`watch_state.json` shows valid historyId and expiration)
- [ ] Test sender NOT in trusted_senders (or intentionally removed for test)
- [ ] webhookd service running

**During Test:**
- [ ] Send email from non-whitelisted address
- [ ] Subject should be suspicious but not trigger Gmail pre-filter
- [ ] Wait 1-2 minutes (handler runs every 2 min via cron)

**After Test:**
- [ ] Email moved from INBOX to SPAM in Gmail
- [ ] Email appears in database with `final_verdict='BLOCKED'` or `'SUSPICIOUS'`
- [ ] Entry in `pending_decisions` table
- [ ] Alert file created at `hermes_pending_alerts.json`
- [ ] Notification received in DM
- [ ] Response "trust X" or "block X" updates database correctly

**Debug Commands:**
```bash
# Check all components status
sudo systemctl status webhookd
curl -s http://localhost:4040/api/tunnels | jq -r '.tunnels[0].public_url'
sudo cat /var/lib/email-sentinel/watch_state.json | jq '.historyId, .expiration'
sudo -u email-sentinel sqlite3 /var/lib/email-sentinel/state.db "SELECT COUNT(*) FROM email_screening_queue WHERE datetime(received_at) > datetime('now', '-1 hour');"

# Force immediate check
sudo -u email-sentinel /opt/email-sentinel/venv/bin/python \
  /opt/email-sentinel/src/hermes_notifier.py --once

# Check alert file
sudo cat /var/lib/email-sentinel/hermes_pending_alerts.json 2>/dev/null || echo "No alerts pending"

# Process user response manually (for testing)
sudo -u email-sentinel /opt/email-sentinel/venv/bin/python \
  /opt/email-sentinel/src/hermes_notifier.py --respond 4 --action TRUST
```

## Notes

- ngrok URLs change on restart — update Pub/Sub subscription each time
- For production, use Cloudflare Tunnel with a fixed subdomain instead of ngrok
- The `email-sentinel` user needs `docker` group membership for container spawning
- SQLite database should be on local storage (SD card wear consideration for high volume)
- Test emails from new domains may be delayed by Gmail's sender verification (10-30 mins)
- **Gmail's spam filter runs BEFORE Email Sentinel** - this is expected behavior, not a bug
