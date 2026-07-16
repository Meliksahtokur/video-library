# Comparison Matrix

## Snapshot and structural maturity

| Project | HEAD | Licence status | GitNexus | Test surface* | Proximity |
|---|---|---|---:|---:|---|
| `steipete/summarize` | `be04012` | MIT file | 11,307 nodes / 300 flows | 621 | very high, acquisition/policy |
| `youtube-transcriber` | `7a666b4` | AGPL-3.0 | 1,366 / 115 | 2 | very high, product/extension/MCP |
| `SubtideX` | `8738fa4` | MIT file | 301 / 25 | 0 | very high, browser capture |
| `video-chapters-extension` | `73e6d01` | GPL-3.0+ | 1,274 / 106 | 35 | medium, a plain DOM example |
| `mcptube` | `e619bc1` | MIT in metadata, no file | 1,144 / 85 | 23 | high, knowledge model |
| `BiliSum` | `73eebcb` | MIT file | 5,246 / 300 | 46 | medium, ASR and a local app |
| `youtube-summarizer` | `c6d0303` | no licence found | 2,632 / 107 | 39 | medium, playlist/batch UX |
| `youtube-transcript-api` | `72d7971` | MIT file | 381 / 9 | 21 | a core dependency |
| `yt-dlp` | `aefce1e` | Unlicense | 16,729 / 300 | 93 | a core adapter/tool |

`*` An approximate count of test files based on filename/directory patterns; it
is not a measure of test liveness or coverage. 300 flows is GitNexus's upper
limit.

## Capability matrix

| Project | Direct caption | Browser | Playlist | Queue | Persistent library | LLM/taxonomy | MCP | ASR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| summarize | yes | yes | limited | no | cache | summary | no | multiple |
| youtube-transcriber | yes + yt-dlp | yes | no | UI queue | SQLite | free-form summary | yes | local/cloud |
| SubtideX | yes + DOM | yes | no | no | export | no | no | no |
| video-chapters-extension | DOM | yes | no | no | session | chapters | no | no |
| mcptube | yt-dlp | no | roadmap | no | SQLite/wiki | single pass | yes | no |
| BiliSum | not on YouTube | no | no | task store | SQLite/files | summary/RAG | no | strong |
| youtube-summarizer | YTA | no | official API | thread queue | JSON cache | summary | no | no |
| youtube-transcript-api | yes | no | no | no | no | no | no | no |
| yt-dlp | yes | no | yes | no | archive/file | no | no | extracts audio |

## Adoption decision

| Source | Decision | Rationale |
|---|---|---|
| youtube-transcript-api | direct dependency | narrow, MIT, a timestamp/manual-auto model |
| yt-dlp | direct executable/package adapter | playlist + subtitle variety; isolation required |
| summarize | adapt the patterns; an optional external adapter is conceivable | the most mature fallback/cache/diagnostics, but Node 24 and a broad product |
| SubtideX | selective MIT reuse possible for the browser companion | panel + InnerTube + PO-token-aware fallback |
| youtube-transcriber | design inspiration only | closest to our product, but AGPL and a thin test surface |
| mcptube | the knowledge/single-call pattern | we will build taxonomy governance and Postgres ourselves |
| BiliSum | the ASR exception path pattern only | audio/ASR is always expensive for YouTube |
| video-chapters-extension | DOM and domain model inspiration | no code reuse, because of GPL |
| youtube-summarizer | UX/test scenario inspiration | no licence, an old YTA API, in-memory/thread weight |

## Product-scale equivalents (the 2026-07-16 addendum, web-based preliminary review)

The projects below were missed in the first sweep; no source clone or GitNexus
was done, and they were reviewed at the README/official-docs level. Licences were
verified from the `LICENSE` file. Code-level claims must be verified in the
source before any reuse.

| Project | Activity | Licence | Proximity | Decision |
|---|---|---|---|---|
| [`tldw_server`](12-tldw-server.md) | active, 0.1.40 Beta, ~13.8k commits | GPL-3.0 | **the closest product competitor**: playlist ingest + transcribe + summary + RAG | the ADR-0005 gate, resolved by scope clarification; no code reuse |
| [`yt-fts`](13-yt-fts.md) | abandoned | Unlicense | a lean proof of the Phase 5 search layer | patterns + selective code reuse allowed |
| [`Karakeep`](14-karakeep.md) | active, v0.32.x | AGPL-3.0 | a neighbouring product: bookmarks + free-form AI tags | UX inspiration only; no code reuse |
| [`TubeArchivist`](15-tubearchivist.md) | active, ~8.3k stars | GPL-3.0 | a neighbouring product: a download-first archive | a subscription/scheduler product pattern; an architectural anti-example |

This addendum does not change the verdict of the first 9 reports. Gate 0's
"equivalent projects compared" item is closed: ADR-0005 records that no existing
product provides subtitle-only bulk acquisition plus a controlled taxonomy, and
the tldw_server trial became optional rather than mandatory.

## The most important source-code facts

1. When `summarize` finds no captions, it uses `yt-dlp` to download audio — not
   subtitles — and runs ASR; our fallback must stay subtitle-only.
2. `youtube-transcriber` races page scraping against `yt-dlp` subtitle-only with
   `Promise.any`; that is fast, but it doubles the upstream load for the same
   video. We must use serial, classified fallback.
3. At this commit, BiliSum is subtitle-first only for Bilibili; for YouTube it
   goes straight to audio download + ASR.
4. mcptube's README has drifted from its source: the README says
   `youtube-transcript-api`, while the `vision` branch source takes the
   transcript from the `yt-dlp` info dict.
5. `yt-dlp` selects a single preferred subtitle language by default; given an
   explicit `subtitleslangs` it can take several. `-N 1` is media fragment
   concurrency, not a subtitle limit.
