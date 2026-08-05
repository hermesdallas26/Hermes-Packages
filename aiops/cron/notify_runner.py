#!/usr/bin/env python3
"""
AIOps Security Council Integration Add-on
Adds notification bridge check to cron scheduler
"""

import sys
from pathlib import Path

# Add paths
sys.path.insert(0, str(Path(__file__).parent.parent / "security"))
sys.path.insert(0, str(Path(__file__).parent.parent / "handlers"))

from bridge import SecurityCouncilBridge, check_and_notify

def run_notification_check():
    """Run notification check and return status."""
    try:
        sent = check_and_notify()
        count = len(sent)
        if count > 0:
            print(f"Sent {count} notifications")
            for n in sent:
                print(f"  - {n.title} ({n.entity_id})")
        return True
    except Exception as e:
        print(f"Notification check failed: {e}")
        return False

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Check and send notifications")
    parser.add_argument("--test", action="store_true", help="Send test notification")
    args = parser.parse_args()
    
    if args.test:
        from bridge import send_test_notification
        print(send_test_notification())
    elif args.check:
        success = run_notification_check()
        sys.exit(0 if success else 1)
    else:
        parser.print_help()