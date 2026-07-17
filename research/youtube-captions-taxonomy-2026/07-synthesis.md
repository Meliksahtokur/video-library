---
title: "Synthesis: YouTube Caption Acquisition & Taxonomy Induction (2026)"
part: synthesis
tags: [synthesis, cross-cutting, recommendations]
date: 2026-07-17
---

# Synthesis: YouTube Caption Acquisition & Taxonomy Induction (2026)

## Cross-Cutting Findings

### Address scope is the leading hypothesis, not a settled mechanism

The single most important finding across Part A: **YouTube's rate limiting is most likely per-IP, but this is unproven; it appears reputation-weighted, and the exact parameters are unknown.** Every other question — provider order, cookies, browsers, proxies — is downstream of this likely mechanism. If the user is behind CGNAT, the entire "polite pacing from one IP" strategy is invalid because the shared IP aggregates strangers' traffic. The diagnostic method in A5 should be the user's first action.

### The 89% singleton rate is measured fragmentation and a review signal

The user's 394 distinct topic names from 30 videos, including 89% singletons, show
that the current per-document prompt fragmented the label space. [measured] The
reviewed cluster-then-name methods bound labels by cluster count, while this
project's controlled-ID and proposal policy bounds canonical nodes through core
validation. The measurement supports consolidation; it does not prove that every
singleton is noise or that one replacement architecture is uniquely correct.

### The user's instincts are mostly right, but for the wrong reasons

- **Extraction vs. chunking:** The user is right to prefer extraction over fixed-size chunking, but the real advantage is **noise removal** (dropping intros/sponsors/tangents), not avoiding "apple → food" false matches. Embedding models don't work that way.
- **Knowledge graphs:** The user is right that KGs can propose merge candidates but can't make the final decision. The 2026 evidence (Co-Refine, ACL Findings 2026) strongly supports this position.
- **Provider order:** Installed-source inspection rejects the earlier reversal.
  `youtube-transcript-api` uses three requests; yt-dlp's `tv` client requires the
  JavaScript player and no client has a required subtitle PO-token policy in the
  inspected version. Keep the current order until a controlled benchmark says otherwise.

### The honest answer to many questions is "unknown"

This research surfaced a striking number of unknowns:
- Block duration distribution (only one measurement exists)
- Sustainable request rate from a single IP
- Whether CGNAT causes YouTube blocking specifically
- How many documents before freezing a taxonomy
- Whether extraction outperforms fixed-size chunking on noisy transcripts (never benchmarked)
- PostgreSQL FTS vs pgvector at 1K–10K document scale (never benchmarked)

The user's prompt explicitly asked for "unknown" rather than invention. This synthesis honors that.

---

## Part A: Key Findings Summary

| Question | Finding | Confidence |
|----------|---------|------------|
| A1. Mechanism | Address-scoped and reputation-weighted behavior are hypotheses; exact mechanism unknown | Low-Medium (inferred, not confirmed) |
| A2. Single address vs subnet | Single-address blocking most likely | Medium-High (consistent with all evidence) |
| A3. Block duration | ~7 hours (user's measurement, only data point) | Low (single measurement, confounded) |
| A4. Sustainable rate | Unknown; no defensible numeric rate | Low (no controlled measurements) |
| A5. CGNAT | Real theoretical risk; diagnostic method provided | Medium (mechanism sound, unmeasured for YT) |
| A6. 2025→2026 changes | Gradual PO token expansion, no single event | High (source code evidence) |
| A7. Provider order | Keep youtube-transcript-api primary; tv efficiency unproven | Medium (installed-source correction) |
| A8. Proxies | Rotating residential proxies are upstream guidance; 10K cost unverified without byte measurements | Medium-Low |
| A9. Cookies | Not recommended for caption-only | High (maintainer warning) |
| A10. Browsers | Do not change public address; may still supply session-bound capabilities | Medium (no project benchmark) |
| A11. Hosted APIs | Current first-party snapshot: $47 Supadata Mega; $27.50 TranscriptAPI monthly; $18 usage-equivalent under annual billing; reliability unmeasured | Medium (pricing verified, behavior not benchmarked) |

---

## Part B: Key Findings Summary

| Question | Finding | Confidence |
|----------|---------|------------|
| B1. State of art | Cluster-then-name > per-document tagging; hybrid best | High (multiple peer-reviewed sources) |
| B2. Fragmentation prevention | Multi-stage: embedding → LLM verify → human validate | High (production consensus) |
| B3. Tooling | BERTopic best fit; KGs propose, can't decide | High (user's suspicion confirmed) |
| B4. Structure | Flat tags + faceted for <1K items; hierarchy later | Medium-High (2026 practitioner consensus) |
| B5. When to freeze | Review 42 recurring terms as v1 candidates; freeze threshold remains a project decision | Low-Medium (no published threshold) |
| B6. Chunking | Extraction supported for noisy transcripts; right reason is noise removal | Medium (extrapolated from clean-document benchmarks) |
| B7. Retrieval | FTS baseline; benchmark pgvector benefit and lifecycle cost | Medium (no direct benchmark at this scale) |
| B8. Embedding models | Compare model and merge method on this corpus | Medium-Low (no direct label-merge benchmark) |

---

## Contradictions and Tensions

### Tension 1: DIY vs. hosted APIs

The `youtube-transcript-api` maintainer recommends Webshare, while hosted APIs sell
caching and operational reliability. The earlier DIY-versus-hosted totals depended
on unmeasured request bytes and volatile prices, so there is no verified cost winner.
Measure adapter bytes and refresh provider pricing before a purchase decision.

### Tension 2: Cluster-then-name vs. the user's existing pipeline

The 2026 evidence strongly favors cluster-then-name over per-document tagging. But the user already has a working pipeline that extracts sections and generates topic candidates. Switching to BERTopic or HERCULES means re-architecting the pipeline. The pragmatic path: keep the extraction pipeline (it's good for noise removal), but replace the per-document topic generation with a cluster-then-name approach on the extracted sections.

### Tension 3: Freeze early vs. wait for more data

The user has 30 videos and 42 recurring labels. Reviewing those labels now is
bounded and useful, but no publication establishes a freeze threshold for this
task. Treat them as v1 candidates, document first-ingest bias, and freeze only
after human review; any fixed revision interval is an explicit project rule of
thumb, not a research result. [measured + unknown]

### Tension 4: Extraction coverage vs. search completeness

The user's extraction approach drops ~16% of content (intros, sponsors, tangents). This content is permanently unsearchable. The recommendation to keep raw transcripts as a fallback adds storage but solves the completeness problem. The trade-off is explicit: cleaner signal vs. 100% coverage.

---

## The Three Final Items

### 1. The single highest-value action for Part A

**Keep `youtube-transcript-api` primary and run a controlled adapter-cost and
block-scope experiment before changing provider policy.**

Rationale:
- Installed `youtube-transcript-api` uses a known three-request flow and avoids the
  yt-dlp `tv` JavaScript-player path.
- No yt-dlp client in the inspected version requires a subtitle PO token, so token
  policy does not favor `tv`.
- Request bytes, exact request count, and block resistance have not been measured
  under controlled, comparable conditions.
- The user's 21-video run was preceded by earlier traffic and cannot establish a
  cold-address ceiling.

### 2. The single highest-value action for Part B

**Replace per-document topic generation with a cluster-then-name approach (BERTopic or HERCULES).**

Rationale:
- The 89% singleton rate is the expected behavior of per-document tagging — it will not self-correct with scale.
- Cluster-then-name constrains the label space: N documents produce K cluster labels (K ≪ N), not N distinct labels.
- BERTopic is actively maintained, runs locally, and integrates with the user's Python stack.
- The user's extraction pipeline (dropping noise) is still valuable — use it to produce clean section text, then cluster the sections instead of tagging each one independently.

### 3. The most important unresolved retrieval assumption

**The "apple → food" concern needs a corpus-specific retrieval test.**

Embedding models encode semantic relationships, so an apple passage may score
against a food query depending on model, context, chunk boundaries, and ranking
threshold. The reviewed sources do not measure this example. It is therefore
neither a proven failure nor something that can be dismissed categorically.

Extraction does offer a clear product behavior: it intentionally excludes intros,
sponsors, and tangents from semantic sections while retaining the raw transcript
for lexical recall. Whether that improves retrieval over a fixed-size baseline is
unmeasured on noisy transcripts.

Keep the extraction approach as the current hypothesis, retain raw-transcript FTS,
and measure both false positives and false negatives against a fixed-size baseline
before adding vector infrastructure.

---

## Source Classification Legend

| Label | Meaning |
|-------|---------|
| `[official docs]` | Official documentation from the project or service |
| `[peer-reviewed]` | Published in a peer-reviewed venue (conference, journal) |
| `[preprint]` | Specific scholarly preprint; not peer reviewed |
| `[community report]` | GitHub issue, forum post, Reddit comment — not verified |
| `[blog]` | Blog post, tutorial, or practitioner guide |
| `[vendor claim]` | Statement from a company about their own product |
| `[source code]` | Direct reference to source code in a public repository |
| `[measured]` | The user's own measurements |
| `[unknown]` | Genuinely unknown — no evidence exists |
