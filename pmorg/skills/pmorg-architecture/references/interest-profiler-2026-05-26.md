---
type: Reference
title: Interest Profiler 2026 05 26
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Interest Profiler — Session Reference (2026-05-26)

## Integration Testing Pattern (E2E Mock Pipeline)

For testing multi-stage pipelines without heavy NLP dependencies:

1. **MockContentFetcher** — returns fixture text per domain (no HTTP)
2. **MockNLPProcessor** — regex-based entity/keyword extraction (no spaCy)
3. **MockEntityExtractor** — maps between `ExtractedEntity` (nlp.py) and `ExtractedEntityResult` (entity_extractor.py)
4. **Real Database** — uses tempfile-based SQLite with schema init
5. **Real InterestScorer** + **Real Visualizer** — no mocking needed, they work on DB data

**Pitfall:** `ExtractionSummary` expects `List[ExtractedEntityResult]` (from `entity_extractor.py`), but `NLPProcessor.extract_entities()` returns `List[ExtractedEntity]` (from `nlp.py`). These differ:
- `ExtractedEntity`: `text`, `label`, `start`, `end`, `confidence`, `normalized`
- `ExtractedEntityResult`: `entity_text`, `entity_type`, `confidence`, `start_pos`, `end_pos`, `normalized_form`, `occurrences`, `sources`

Convert between them in the mock.

**Pitfall:** `SentimentResult` is NOT a dataclass — requires 6 positional args: `score`, `label`, `compound`, `pos`, `neu`, `neg`.

## Bundle Watcher Pattern (File-Based Workflow Integration)

For polling a markdown file for exported items and triggering a pipeline:

1. Parse the file's exported/archive section with regex
2. Detect new items by status field (e.g. "Ready for NotebookLM")
3. Track processed state in a separate SQLite DB (`watcher_state.db`)
4. Process via `--once` flag in cron (safe for overlapping runs)
5. Handle file-not-found gracefully (skip, don't crash)

## PMOrg DB Pitfalls (Updated 2026-05-26)

- `pm_epics` has `completed_date` NOT `actual_end_date`
- `pm_projects` has NO `notes` column — use `description` instead
- `PMOrgOrchestrator` has NO `update_epic_status()` method — use raw SQL against `research.db`
- Always run `PRAGMA table_info(<table>)` before writing UPDATE/INSERT

## Operational Monitoring Delivery Requirements

From user approval (2026-05-26): Every technical PMOrg project must include an
`operational_monitoring` stage before `documentation`. Minimum deliverables:

1. Health check script (up/degraded/down for each component)
2. Valkey event publishing (`hermes:ops:*` channels)
3. Graceful fallback when Redis is unavailable
4. State file for dashboard scraping
5. Alert thresholds documented in code

## User Preferences (Confirmed in Session)

- Confirms multi-step plans before execution ("Let me know if you have any questions")
- Wants TTS voice summary at project phase completions
- Clean closure: PMOrg status + project status doc + retro = all three before "done"