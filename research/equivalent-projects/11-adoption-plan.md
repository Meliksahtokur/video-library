# Our Adoption Plan

## The target architectural composition

```text
Discovery
  YouTube Data API -------- primary for public/custom playlists
  yt-dlp flat ------------- no-key fallback
  browser companion ------- Watch Later/private/ad-hoc intake

Transcript
  youtube-transcript-api -- direct provider candidate
  yt-dlp subtitle-only ---- direct provider candidate
  browser panel capture --- interactive recovery
  hosted adapter ---------- 1k-10k optional overflow
  ASR worker -------------- explicit opt-in exception

Knowledge
  Postgres FTS ------------ V1 search
  structured LLM ---------- one call, fixed taxonomy IDs
  taxonomy proposals ------ batch governance
```

## Use directly, now

### `youtube-transcript-api`

A pinned Python dependency behind a narrow adapter. Library exceptions are mapped
onto the shared error taxonomy. Whether it is primary is a benchmark result.

### `yt-dlp`

A pinned CLI/package. Two separate adapters:

- `YtDlpFlatDiscoveryProvider`;
- `YtDlpSubtitleProvider`.

Subprocess timeout, temp directory, output limits, `YTDLP_NO_PLUGINS` and version
capture are mandatory. Audio is never enabled automatically in the same adapter.

### Postgres

Rather than carrying over the equivalent projects' SQLite/JSON/in-memory queue
design, apply the unique constraints, lease and artifact provenance from the
current spec.

## Adapt selectively

### summarize

- attempted-provider diagnostics;
- positive/negative cache;
- the transcript truncation guard;
- the SPA page identity check;
- a comprehensive caption fixture/test matrix.

If MIT code is taken, a third-party notice and the exact upstream commit must be
recorded.

### SubtideX

- transcript panel open/scroll/capture;
- MAIN-world player/Innertube access;
- PO-token-aware fallback;
- content-script reinjection.

In our version, the CSV download is replaced by an authenticated loopback import,
a modular selector layer and automated DOM tests.

### mcptube

- a single structured knowledge extraction call;
- the entity/topic timestamp contribution model;
- the CLI/MCP thin-façade pattern.

The taxonomy allowlist/proposal flow is preserved instead of free-form topic
creation.

### BiliSum

- an isolated ASR subprocess for videos without captions;
- audio reuse, chunking, checkpointing and retry;
- a transcript snapshot before enrichment.

This phase does not start until V1's direct transcript success is measured.

## Inspiration only — do not copy code

- `youtube-transcriber`: AGPL; the extension fast path, queue UX and MCP tools.
- `video-chapters-extension`: GPL; a clean domain/browser separation.
- `youtube-summarizer`: no licence; playlist pagination and partial success
  tests.

## The first implementation task order

1. Domain models and provider Protocols.
2. Fake providers + Postgres state-machine/idempotency tests.
3. The `youtube-transcript-api` adapter.
4. The `yt-dlp` subtitle-only subprocess adapter.
5. The 30-video benchmark CLI and fixture manifest.
6. The provider decision, ADR-0002.
7. Playlist discovery adapters.
8. A thin browser companion proof-of-concept.
9. Structured enrichment/taxonomy.
10. The library UI and full-text search.

This order turns research into implementation accuracy; it does not put UI or RAG
ahead of the acquisition decision.

> **Progress (2026-07-16):** items 3–6 are done, in a different order than
> planned. The measurement harness (5) and the adapters (3, 4) were built first,
> against a frozen fixture, and ADR-0002 (6) is now Accepted with option A. Items
> 1–2 — the domain models, protocols and Postgres idempotency — are Phase 1 and
> start next. Item 8 is deferred: the spike produced no problem subset for the
> companion to recover (ADR-0004).

## Tests added to the Phase 0 benchmark

After the equivalent-project research, the following should be added to the
existing spike plan:

- a transcript truncation check against video duration;
- same-language manual/auto track ranking;
- rolling VTT caption dedup;
- rejecting a stale video's transcript on SPA navigation;
- positive/negative cache and TTL;
- the `exp=xpe`/PO-token error class;
- comparing browser panel capture against the direct adapter's hash/segments;
- upstream request/success rate at concurrency 1 and 2;
- provider attempts and source metrics in the output.

Of these, the truncation guard and the provider attempts/source metrics were
implemented and measured. The browser capture comparison and concurrency 2 were
not — see `research/transcript-spike-plan.md` §9 for why.

## The hosted provider gate

A hosted adapter is implemented only if one of these is measured:

- the direct combined success rate is below the acceptance threshold;
- the estimated duration/operator burden for 1,000 videos is unacceptable;
- a block/circuit breaker keeps stopping the batch;
- a one-off 10,000-video migration is time-constrained.

First the 30 shared videos, then a 100-video trial. If the vendor response
differs from the canonical model, the adapter normalizes it; the domain layer
knows nothing about vendors.

## Licence/attribution record

| Project | Code reuse policy |
|---|---|
| summarize | selective reuse possible, with an MIT notice |
| SubtideX | selective reuse possible, with an MIT notice |
| youtube-transcript-api | dependency, MIT attribution |
| yt-dlp | dependency/tool, Unlicense recorded |
| BiliSum | selective MIT possible, in the ASR phase |
| mcptube | no copying until the licence file is verified |
| youtube-transcriber | no AGPL code copying |
| video-chapters-extension | no GPL code copying |
| youtube-summarizer | no licence, no code copying |

## Final decision

A composable adapter architecture, not a fork. V1's distinguishing value is not
fetching transcripts itself; it is provider resilience, a restartable 10k batch,
provenance, a controlled taxonomy, and portfolio-level tests/benchmarks.
