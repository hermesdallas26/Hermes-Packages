---
type: Reference
title: Stale Package Findings Reconciliation
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Stale Package-Outdated Findings — 2026-05-27 Incident

## Incident Summary

**Date:** 2026-05-27  
**Detected by:** User question after seeing the daily morning briefing  
**Node affected:** hermes-dallas (RPi5, Debian 13), hermes-si

**Scale:** 33 stale findings (12 critical, 21 high, 1 medium) on Dallas + 1 consolidated finding on SI, all falsely "open" while every package was already at or past the target version.

## Root Cause

The `PackageScanner` in the Security Council Auditor creates findings when it detects outdated packages via `apt-get --just-print upgrade`. However, `unattended-upgrades` runs independently on the system (configured during 2026-05-07 system overhaul) and resolves packages without the Auditor's knowledge. There was no reconciliation pass that cross-references open findings against the actual installed package state.

## Timeline

1. **May 7, 2026:** `unattended-upgrades` installed and configured for automatic security updates
2. **May 17-23, 2026:** Security Sentinel/Auditor detected outdated packages and created 33 findings
3. **Between May 23 and May 27, 2026:** `unattended-upgrades` (and/or manual `apt upgrade`) installed the newer versions — all packages resolved
4. **May 27, 2026 06:31:** Morning briefing reported 12 critical + 21 high open findings
5. **May 27, 2026 07:02:** User asked why the briefing showed critical/high findings, leading to discovery
6. **May 27, 2026 07:05:** `reconcile_stale_package_findings()` implemented in `auditor.py` and run — closed 33 findings on Dallas
7. **May 27, 2026 07:06:** Extended to also handle consolidated "Packages requiring update: ..." format — closed SI finding

## Resolution

**Code fix:** `reconcile_stale_package_findings()` method added to `SecurityDatabase` class in `auditor.py`. Called at the start of `main()` before any scanner runs, so stale findings are resolved before new ones are created.

**Handles two formats:**
1. `"Package X is outdated"` — single-package findings: parses `"from OLD to NEW"` from description, compares via `dpkg --compare-versions current ge target`
2. `"Packages requiring update: pkg1, pkg2, ..."` — consolidated findings: extracts package names, verifies each is no longer flagged by apt

**Future prevention:** Every Auditor run now auto-clears stale package findings before scanning. If `unattended-upgrades` resolves packages between audits, the next audit will close the findings.

## Verification

```bash
# Check all resolved by reconciliation
sqlite3 ~/.hermes/security_council/security.db \
  "SELECT COUNT(*) FROM security_findings WHERE verified_by='auditor-reconciliation';"
# → 34

# Check no open package findings remain
sqlite3 ~/.hermes/security_council/security.db \
  "SELECT COUNT(*) FROM security_findings WHERE status='open' AND title LIKE 'Package % outdated';"
# → 0
```

## Key Packages with Stale Findings

openssh-client, openssh-server, openssl, sudo, systemd, curl, chromium, firefox, python3.13, libsystemd*, libcurl*, libpython3.13*, nano, rpi-eeprom (SI)