# Equivalent Project Reviews

This folder holds source-based reviews of projects that solve the same or
neighbouring problems as `video-library`. A README's marketing claim is not
evidence on its own; every report separates the cloned commit, the licence, the
GitNexus graph, and the exact file/function review.

## Method

1. The repo was cloned with `--depth 1` under
   `/tmp/video-library-peer-research-20260716b`.
2. Branch, HEAD, commit date and the licence file were recorded.
3. It was indexed with GitNexus 1.6.9 and targeted flow/symbol queries were run.
4. The transcript acquisition, retry, queue, storage, LLM, browser and test flows
   were verified in the source.
5. The verdict was classified as `use directly`, `use as an adapter`, `adapt the
   pattern`, `inspiration only`, or `do not use`.

A live YouTube fetch benchmark is out of scope for this folder; that work belongs
to the [transcript spike plan](../transcript-spike-plan.md).

## Reports

- [Comparison matrix](00-comparison-matrix.md)
- [steipete/summarize](01-steipete-summarize.md)
- [lifesized/youtube-transcriber](02-youtube-transcriber.md)
- [SubtideX](03-subtidex.md)
- [video-chapters-extension](04-video-chapters-extension.md)
- [mcptube](05-mcptube.md)
- [BiliSum](06-bilisum.md)
- [youtube-summarizer](07-youtube-summarizer.md)
- [youtube-transcript-api](08-youtube-transcript-api.md)
- [yt-dlp](09-yt-dlp.md)
- [Hosted APIs and 10,000 videos](10-hosted-api-and-10000-videos.md)
- [Adoption plan](11-adoption-plan.md)

Product-scale equivalents (the 2026-07-16 addendum; source clone + GitNexus were
**not** done — this is a web/documentation-based preliminary review, and the
method difference is marked in each report):

- [tldw_server](12-tldw-server.md) — the closest product competitor; the ADR-0005
  gate
- [yt-fts](13-yt-fts.md) — an FTS + timestamp link reference (Unlicense)
- [Karakeep](14-karakeep.md) — a neighbouring bookmark + AI tag product (AGPL)
- [TubeArchivist](15-tubearchivist.md) — a download-first archive neighbour (GPL)

## Overall verdict

Forking a single project is not the right move. The strongest combination:

- direct adapter dependency: `youtube-transcript-api`;
- second direct adapter/subprocess: `yt-dlp` subtitle-only;
- provider policy, diagnostics and cache pattern: `steipete/summarize`;
- the browser companion's base: SubtideX's MIT-licensed extraction ideas;
- the extension → server segment fast path and the MCP surface: the
  `youtube-transcriber` design, without copying code;
- a single structured LLM pass: the mcptube pattern, with our taxonomy allowlist;
- the ASR exception path: BiliSum's subprocess/chunk/retry pattern.

Because `youtube-transcriber` is AGPL, `video-chapters-extension` is GPL and
`youtube-summarizer` is unlicensed, their code is not copied by default. The same
policy applies to `tldw_server`/`TubeArchivist` (GPL) and `Karakeep` (AGPL);
`yt-fts` (Unlicense) is open to selective code reuse.

The build decision itself was once gated on actually trying the closest product
competitor, `tldw_server`. **That gate was resolved by scope clarification rather
than by the trial** — see
[ADR-0005](../../docs/decisions/0005-build-vs-adopt-tldw.md). The trial remains
optional, as a coexist evaluation for a future RAG/chat surface.
