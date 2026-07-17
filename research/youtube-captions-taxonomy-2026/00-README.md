---
title: "YouTube Caption Acquisition & Taxonomy Induction — Research Index (2026)"
part: index
tags: [index, readme, methodology]
date: 2026-07-17
---

# YouTube Caption Acquisition & Taxonomy Induction — Research (2026)

## About This Research

Commissioned 2026-07-17. Covers two connected problems for a personal YouTube subtitle library (Python 3.12, PostgreSQL 18, Linux, scale: hundreds to ~10,000 videos):

- **Part A:** Acquiring captions at scale without being IP-blocked
- **Part B:** Inducing a taxonomy over what is acquired

## Methodology

- **6 research files** were produced in parallel (3 per part); `07-synthesis.md`
  was written afterward as the cross-file synthesis
- **Sources:** GitHub issues, source code (yt-dlp, youtube-transcript-api), peer-reviewed papers (ACL, EACL, NAACL, ICML, arXiv), vendor documentation, community reports
- **Recency rule:** 2026 sources prioritized; older sources justified
- **Location:** Turkey, residential ISP, CGNAT possible
- **Every claim dated and sourced** with `[type]` labels
- **"Unknown" used** where evidence is genuinely absent — no invention

## File Index

| File | Part | Topic | Questions |
|------|------|-------|-----------|
| [`01-part-a-rate.md`](./01-part-a-rate.md) | A | Rate Limiting Mechanics | A1–A5: mechanism, subnet vs IP, block duration, sustainable rate, CGNAT |
| [`02-part-a-tools.md`](./02-part-a-tools.md) | A | Tools & Techniques | A6–A10: 2025→2026 changes, provider order, proxies, cookies, browsers |
| [`03-part-a-apis.md`](./03-part-a-apis.md) | A | Hosted APIs | A11: Supadata, TranscriptAPI, Scrapingdog, OutlierKit, pricing comparison |
| [`04-part-b-taxonomy.md`](./04-part-b-taxonomy.md) | B | Taxonomy Induction | B1–B3: state of art, fragmentation prevention, tooling |
| [`05-part-b-structure.md`](./05-part-b-structure.md) | B | Structure & Chunking | B4–B6: flat vs hierarchy, when to freeze, extraction vs chunking |
| [`06-part-b-retrieval.md`](./06-part-b-retrieval.md) | B | Retrieval & Embeddings | B7–B8: FTS vs pgvector, embedding models |
| [`07-synthesis.md`](./07-synthesis.md) | — | Synthesis | Cross-cutting findings, contradictions, final 3 recommendations |
| [`09-code-verified-corrections.md`](./09-code-verified-corrections.md) | — | Code-Verified Corrections | Installed-source corrections for provider request flow, PO-token policy, client behavior, and unresolved block scope |

## Quick Answers

**Part A — The three most important findings:**

1. Single-address blocking is the leading hypothesis, not a proven scope; a
   controlled address-change experiment is still required. [01](./01-part-a-rate.md#a2-does-youtube-block-single-addresses-or-subnets)
2. Keep `youtube-transcript-api` primary. The prior `yt-dlp client=tv` efficiency
   claim was reversed by installed-source inspection: `tv` requires player
   JavaScript and no client in yt-dlp 2026.07.04 has a required subtitle PO-token
   policy. [02](./02-part-a-tools.md#a7-provider-order-youtube-transcript-api-vs-yt-dlp-with-clienttv)
3. Hosted providers remain explicit fallbacks; compare live pricing and measured
   adapter costs at purchase time rather than relying on the unverified proxy-byte
   estimate. [03](./03-part-a-apis.md#8-cost-analysis-for-the-users-use-case)

**Part B — The three most important findings:**

1. The 89% singleton rate is **expected behavior** of per-document LLM tagging. The fix is cluster-then-name (BERTopic/HERCULES), not a better prompt. [04](./04-part-b-taxonomy.md#b1-state-of-the-art-for-llm-assisted-taxonomy-induction)
2. Review the 42 recurring terms as **v1 candidates**, retain singletons as
   proposals, and do not treat the draft as frozen taxonomy data. [05](./05-part-b-structure.md#b5-when-to-freeze-the-taxonomy-cold-start-problem)
3. Keep PostgreSQL FTS as the baseline and benchmark vector retrieval before
   accepting its embedding, storage, migration, and tuning lifecycle. [06](./06-part-b-retrieval.md#b7-retrieval-baseline-postgresql-ftsbm25-vs-pgvector-at-small-scale)

## Source Classification

| Label | Meaning |
|-------|---------|
| `[official docs]` | Official documentation |
| `[peer-reviewed]` | Peer-reviewed publication |
| `[preprint]` | Specific scholarly preprint; not peer reviewed |
| `[community report]` | GitHub issue, forum post — not verified |
| `[blog]` | Blog post or practitioner guide |
| `[vendor claim]` | Company statement about own product |
| `[source code]` | Direct reference to public repository |
| `[measured]` | User's own measurements |
| `[unknown]` | Genuinely unknown — no evidence exists |
