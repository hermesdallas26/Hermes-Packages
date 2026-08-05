---
type: Reference
title: E15 Security Review Validation
description: Reference document for pmorg-architecture skill
tags: [reference]
timestamp: 2026-07-12T13:04:31Z
node: hermes-dallas
okf_version: "0.1"
---

# E1.5 Security Council Review — Validation Case Study

**Project:** proj_omi_ingestion_001 (OMI AI Transcript Ingestion via Ziti Webhook)
**Date:** 2026-07-06
**Status:** First validation of the E1.5 security_review stage

## Context

The E1.5 Security Council Review stage was added to the PMOrg canonical epic sequence on 2026-07-06. The OMI project was the first to use it.

## How E1.5 Was Used

E1 (infrastructure verification) and E1.5 (security review) ran in parallel as subagents. E1 verified Ziti overlay, FastAPI patterns, port availability. E1.5 reviewed the webhook authentication design — specifically the constraint that OMI sends no HMAC/Bearer on outbound webhooks (only a `uid` query param).

## Security Findings (4)

| Finding ID | Severity | Category | Issue |
|-----------|----------|----------|-------|
| SEC-65020 | High | auth | No HMAC/Bearer — token-in-path only (Ziti is primary control) |
| SEC-65021 | High | network | FastAPI must bind 127.0.0.1, not 0.0.0.0 |
| SEC-65022 | Medium | auth | Token leakage via logs + replay risk |
| SEC-65023 | High | auth | Path traversal via crafted conversation `id` |

## Requirements Produced (40+ [REQ-*] items)

The E1.5 subagent produced a security requirements document with sections for:
- Auth & Access Control (token-in-path, uid allowlist, Ziti dial policy)
- Network Exposure (127.0.0.1 bind, fail-closed on Ziti down)
- Audit Logging (13 required fields, JSONL format, 90-day retention)
- Rate Limiting (20/min per uid, 60/min global)
- Input Validation (conversation ID regex, server-side filename, path traversal assertion)
- Risk Register (threat, likelihood, impact, mitigation)

## How E1.5 Shaped E2 Design

The E2 design docs (api_spec.md, ziti_service_config.md) reference specific [REQ-*] items, creating a traceable chain:

- [REQ-NET-001] → FastAPI binds 127.0.0.1 only (never 0.0.0.0)
- [REQ-NET-004] → Source IP validation middleware rejects non-127.0.0.1
- [REQ-AUTH-003] → Token stored in env var, validated with `secrets.compare_digest`
- [REQ-AUTH-007] → Idempotency via .processed manifest (replay attack mitigation)
- [REQ-VAL-001] → Pydantic model enforces `id` regex `^[a-zA-Z0-9_-]{1,128}$`
- [REQ-VAL-003] → `is_relative_to()` path traversal assertion on filename
- [REQ-LOG-001] → Audit log with 13 fields including timestamp, uid, conversation ID, source IP, payload size, response code

## Key Insight

Without E1.5, these security constraints would have been discovered during E3 implementation or worse, in production. The E1.5 → E2 flow meant the security requirements were baked into the design BEFORE any code was written.

## Ziti Overlay as Primary Security Control

A notable finding: Ziti overlay as transport eliminates entire classes of security concerns:
- No TLS cert management (Ziti handles mTLS)
- No public port exposure (service only reachable via Ziti dial)
- No WAF needed (no public attack surface)
- No DDoS protection needed (Ziti controller handles access)
- The Ziti dial policy IS the access control

App-level security (token, uid, audit logging) becomes defense-in-depth rather than the primary control. This is a fundamentally different security posture than public-internet webhooks.
