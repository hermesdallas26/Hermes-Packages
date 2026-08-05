---
type: Reference
title: Unified Pipeline Technical Spec
description: Reference document for devorg-architecture skill
tags: [reference]
timestamp: 2026-07-30T13:00:35Z
okf_version: "0.1"
---

# Unified Pipeline Technical Specification

## Data Architecture
The system uses a "Sync Table" pattern where source of truth remains in existing systems (Interests Markdown, Omi Notes SQLite, Parking Lot Markdown, Project SQLite) and is mirrored to a central SQLite database for cross-referencing and dashboarding.

### Database: `~/.hermes/data/unified_pipeline.db`
- **items**: Central registry with `external_id`, `tier`, `status`, `title`, `content_ref`, and `metadata` (JSON).
- **links**: Many-to-many relationship between items (e.g., Omi Note links to Project).
- **events**: Audit trail for status changes and promotions.
- **agents**: Registry of active subagents and their assignments.

## Sync Adapters
Located in `~/.hermes/data/sync_adapters/`.
- Base class `SyncAdapter` defines `fetch_source_items()` and `transform_to_unified()`.
- Implementation required for each source (Interest, Omi, Parking, Project).
- Pitfall: When reading from SQLite sources, convert `sqlite3.Row` to `dict` before returning to avoid missing `.get()` method.

## API Endpoints (Port 8090)
- `GET /api/pipeline/stats`: Summary counts.
- `GET /api/pipeline/items`: Filtered list view.
- `POST /api/pipeline/promote`: Handles cross-tier movement and lineage tracking.
- `GET /api/pipeline/timeline`: System-wide audit log.