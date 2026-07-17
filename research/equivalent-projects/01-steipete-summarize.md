# steipete/summarize

- URL: https://github.com/steipete/summarize
- Branch/HEAD: `main` / `be04012c61bf8a20eafc2c86c9318f9b40f3f971`
- Reviewed commit date: 2026-07-16
- Licence: MIT (`LICENSE` present)
- Stack: TypeScript monorepo, Node >=24, CLI + Chrome extension + optional daemon
- GitNexus: 11,307 nodes, 29,031 edges, 1,015 clusters, 300-flow limit
- Approximate test files: 621; 3 CI workflows

## The actual execution flow

```text
resolveTranscriptForLink
    -> transcript cache lookup
    -> YouTube provider
         -> youtubei get_transcript
         -> captionTracks
         -> yt-dlp audio + configured ASR
         -> native YouTube audio + ASR
         -> Apify as a last resort
    -> diagnostics + attemptedProviders
    -> positive/negative cache write
```

Source evidence:

- `packages/core/src/content/transcript/index.ts::resolveTranscriptForLink`
- `packages/core/src/content/transcript/providers/youtube.ts::fetchTranscript`
- `packages/core/src/content/transcript/providers/youtube/provider-flow.ts`
- `packages/core/src/content/transcript/cache.ts`

## Strengths

- The cache is consulted before provider selection, with a stale-cache fallback
  on failure.
- Strong diagnostics via `attemptedProviders`, source and notes.
- A cache-compatibility check driven by the timestamp/diarization requirement.
- Checking whether the YouTubei/captionTracks output is truncated relative to the
  video duration, and falling back if it is.
- A dense test surface for caption parser/provider edge cases.
- The browser extension can read `movie_player`, `ytInitialPlayerResponse` and
  `captionTracks` in the MAIN world; a panel fallback also exists.
- `@steipete/summarize-core/content/youtube-captions` is a published package
  export.

## What can be taken directly

Preserving the MIT terms and attribution, small language-independent
ideas/functions can be studied:

- caption track ranking and language preference;
- timestamp normalization;
- the truncated transcript quality gate;
- the attempted-provider diagnostics schema;
- the positive/negative cache distinction;
- the browser page identity check: not attaching an old video's transcript to the
  wrong video after an SPA navigation.

## Should it be a direct dependency?

By default, no. Running a Node 24 monorepo/daemon inside a Python service
enlarges the deployment and debug surface. There are two plausible uses:

1. as a research oracle only: a third comparison result in the spike;
2. as an optional external adapter: a `summarize --extract` subprocess.

The second should be considered only if the direct Python adapters show markedly
lower success.

## What should not be taken

- Moving a long list of ASR/LLM/web providers into V1.
- Automatic audio download + ASR when there are no captions.
- Surfaces outside video-library, such as Firecrawl/URL/PDF/podcast.
- Forking the whole CLI/daemon/extension product.

## Effect on our design

A provider result must not be merely `found/not_found/error`; it must carry
`attempted_providers`, quality flags, source metrics and cache status. A simple
truncated-content guard comparing the transcript's character count against the
video duration should be added to the Phase 0 spike.

> **Executed note (2026-07-16):** the truncation guard was implemented, but
> measured against **video duration** rather than character count. Auto-caption
> formats duplicate text and inflate character counts, so the character-count
> version of this check would have been misleading. The spike measured a minimum
> coverage of 99.8% and flagged nothing.

## Verdict

The best acquisition policy and test reference. Not a main dependency; an
MIT-licensed source of selective patterns/functions, and a behaviour oracle.
