---
type: Reference
title: Source Evaluation Example Locus V1
description: 
node: hermes-dallas
okf_version: "0.1"
tags: [skill, reference]
timestamp: 2026-07-01T18:52:59Z
---

# Source Evaluation Example: LOCUS-v1

Worked example of the Source Evaluation Workflow (2026-06-23).
Evaluating a dataset discovered via social media for Research Council Legal Specialist use.

## Trigger

User shared an X/Twitter post (Rohan Paul, @rohanpaul_ai) linking to a HuggingFace dataset:
`LocalLaws/LOCUS-v1` — claimed to be "every law in America, 2.2M laws."

## Step 1: Source Metadata Gathered

- **Dataset:** LOCUS v1.0 (Local Ordinance Corpus for the United States)
- **URL:** https://huggingface.co/datasets/LocalLaws/LOCUS-v1
- **Paper:** arXiv:2606.19334 (Peskoff, Barrow, Vu, Davenport — UC Berkeley, June 2026)
- **Scale:** 2,211,516 text chunks from ~9,239 municipal/county jurisdictions
- **Methodology:** LightOnOCR-2-1B (PDF→Markdown) → GPT-5.4-nano annotation → ModernBERT-base classifiers
- **License:** CC-BY-NC-4.0
- **Coverage:** Local/municipal ordinances only — NOT state/federal statutes
- **Known limitations (self-disclosed):** Not exhaustive, model-assigned labels, coarse topic taxonomy, snapshot in time, geographic skew, English-only

## Step 2: Dual-Agent Delegation

### Legal Specialist Agent Output

- **Credibility: Medium** — academic origin, transparent methodology, but preprint (not peer-reviewed), OCR-derived, model-labeled
- **Coverage assessment:** Fills a genuine gap (no other machine-readable U.S. local law corpus at this scale), but is supplementary not primary — covers municipal/county only
- **Accuracy risks:** OCR errors can change legal meaning; labels are model-assigned with no human validation; snapshot with no update cadence
- **License:** CC-BY-NC-4.0 restricts to non-commercial use
- **Recommendation:** Conditional approval with 6 caveats

### Fact Checker Agent Output

- **"Every law in America" claim:** Overstatement. 2.2M is text chunks, not individual laws. Coverage is 2,309 of 3,144 counties. Dataset card explicitly disclaims being "a complete census."
- **Academic provenance:** Confirmed. UC Berkeley School of Information, credible authors with prior publications.
- **Dataset availability:** Confirmed. 8 parquet files, ~1.77 GB, downloadable, HF-scanned as safe.
- **Community reception:** Minimal. ~1 week old, no independent reviews or critiques. One derivative GitHub project.

## Step 3: Synthesized Evaluation

Presented to user:
- Source overview with all metadata
- Legal Specialist verdict: conditional approval, Medium credibility
- Fact Checker verdict: tweet overstates coverage, but source is legitimate and accessible
- Recommendation: add as supplementary source for local ordinance queries with caveats

## Step 4: Wiki Integration

On user approval ("yes, please proceed"):

- Updated `~/.hermes/memory/research/entities/researchers/legal.md`:
  - Added `## Reference Sources` section with full LOCUS-v1 entry
  - Added 7 usage guidelines/caveats
  - Added related links (arXiv, HF Papers, derivative project, original tweet)
  - Updated frontmatter: `updated: '2026-06-23'`, added `legal` and `reference-sources` tags
- Updated `~/.hermes/memory/research/index.md`:
  - Added `## Researcher Agents` section listing all 12 researcher pages
  - Updated `updated: '2026-06-23'`

## Key Lessons

1. **Always include Fact Checker** — the tweet's "every law" framing was an overstatement that the dataset's own documentation disclaimed. The domain specialist evaluated the dataset on its merits; the fact checker caught the gap between the social media claim and reality.

2. **Gather metadata before delegating** — fetching the dataset README and page content first meant the agents could focus on evaluation rather than discovery. The pre-gathered metadata was included in the delegation context.

3. **Caveats are mandatory, not optional** — the wiki entry must carry usage guidelines so future agent invocations know the source's limitations without re-evaluating. Each caveat (OCR, labels, recency, coverage, license, scope) addresses a specific failure mode.

4. **Wiki structure:** Reference sources go under the researcher agent page (`research/entities/researchers/<agent>.md`), not as standalone pages. The researcher page becomes the canonical reference for what that agent can use.
