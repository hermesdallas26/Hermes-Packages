---
type: Reference
title: Legal Framework Research Pattern
description: Reference document for references skill
tags: [reference]
timestamp: 2026-07-25T13:00:14Z
node: hermes-dallas
okf_version: "0.1"
---

# Legal Framework Research Pattern (RES-002 Supplement)

This document captures the specialized research pattern used for [RES-002] and [PROJ-2026-07-24-0001] (Crowd-Sourced News Platform) when investigating complex legal frameworks across multiple jurisdictions.

## 1. Jurisdictional Anchors
When researching "Legal Foundations" for a new platform, anchor the search in these four pillars:
- **US Federal:** Section 230(c)(1) and (c)(2), DMCA, FOSTA-SESTA.
- **US State:** CCPA/CPRA (California), BIPA (Illinois), VCDPA (Virginia).
- **European Union:** Digital Services Act (DSA), GDPR (Articles 6, 13, 15, 17, 28, 35).
- **United Kingdom:** Online Safety Act 2023, Defamation Act 2013 (Section 5).

## 2. Decision Tree for Legal Entity Selection
| Fact | Recommendation | Why? |
|------|----------------|------|
| Needs VC funding | Delaware C-Corp | VC standard for preferred shares and board seats. |
| Mission-driven / Social Good | PBC Election | Provides legal protection for board to prioritize mission over profit. |
| Solo / Low revenue (<$1M) | Delaware LLC | Pass-through taxation, lower complexity. |

## 3. Section 230 Risk Mitigation Pattern
Research must focus on the "Editorial vs. Evaluative" boundary.
- **Good:** "Probabilistic credibility scoring" based on external corroboration.
- **Bad:** "Fact-checking" labels that imply the platform is the author/speaker of the truth.
- **Critical Case Law:** *Roommates.com (9th Cir. 2008)* — lost immunity because the platform "required" discriminatory input.

## 4. B2B Data Licensing Safe Harbors
When research involves data resale/licensing:
- **Rule:** Never license identifiable PII without consent.
- **Anonymization Strategy:** Aggregate GPS to general area, strip user IDs, rotate tokens.
- **Compliance:** Anonymized data is exempt from GDPR (Recital 26) and CCPA (§1798.140(v)(2)).

## 5. Verification Tiers Matrix (Research Model)
Use this matrix when researching identity verification providers (ID.me, Jumio, etc.):
- **Tier 0:** Anonymous (Device ID only).
- **Tier 1:** Pseudonymous (Phone/Email).
- **Tier 2:** Verified Human (ID scan → ZK Credential).
- **Tier 3:** Credentialed (Professional license check).
