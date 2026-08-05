---
type: Reference
title: Devops Pmorg Documentation Requirements
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

<!-- Merged from devops/pmorg-documentation-requirements during curator consolidation pass -->

---
name: pmorg-documentation-requirements
description: Mandatory documentation standards for PMOrg-tracked projects
---

# PMOrg Documentation Requirements

## Overview
Mandatory documentation standards for all PMOrg-tracked projects.

## Requirements

### 1. Excalidraw Diagrams (Living Documentation)
- **When:** Any agent architecture changes
- **What:** Update Excalidraw diagrams to reflect current state
- **Why:** Visual docs are source of truth

### 2. HTML Conversion
- **When:** Creating/modifying .md, .json, .yaml files
- **What:** Generate .html versions via Python converter
- **Why:** Mobile-friendly consumption

### 3. Project RETRO.md (Mandatory Final Stage)
- **When:** Project completion
- **What:** Document wins, gaps, lessons learned, automation opportunities
- **Why:** Continuous improvement, knowledge retention

## Enforcement
- Pre-commit hook checks for documentation updates
- PMOrg gate blocks completion without RETRO.md
