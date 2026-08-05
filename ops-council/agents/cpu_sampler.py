#!/usr/bin/env python3
"""
CPU Interval Sampler Daemon
===========================

Continuously samples CPU usage at 5-second intervals, maintains a rolling
15-minute window (180 samples) average, and writes the running average to
/tmp/hermes_cpu_avg for consumption by the unified collector.

Usage (background):
    python3 cpu_sampler.py &
    # or managed by unified_collector which auto-starts it

Exit code 0 on SIGTERM/SIGINT.
"""

import os
import sys
import signal
import time
import psutil
from pathlib import Path
from collections import deque

STATE_FILE = Path("/tmp/hermes_cpu_avg")
SAMPLE_INTERVAL = 5       # seconds between readings
WINDOW_MIN = 3            # min samples before trusting average
WINDOW_MAX = 180          # 15 minutes worth of 5-second samples


def main():
    # Ignore further SIGHUP so parent shell exit doesn't kill us
    signal.signal(signal.SIGHUP, signal.SIG_IGN)

    samples = deque(maxlen=WINDOW_MAX)
    running = True

    def _shutdown(signum, frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    while running:
        try:
            # interval=1 gives us a 1-second averaged CPU reading
            pct = psutil.cpu_percent(interval=1)
            samples.append(pct)
            recent_avg = sum(samples) / len(samples) if samples else 0.0
            samples_count = len(samples)
            STATE_FILE.write_text(f"{recent_avg:.1f}\n")
            # Sleep remainder of 5-second cycle
            time.sleep(SAMPLE_INTERVAL - 1)
        except Exception:
            time.sleep(SAMPLE_INTERVAL)

    sys.exit(0)


if __name__ == "__main__":
    main()
