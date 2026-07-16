# lifesized/youtube-transcriber

- URL: https://github.com/lifesized/youtube-transcriber
- Branch/HEAD: `main` / `7a666b47ff9f296cc67e1e2ae2357f0177c5c13a`
- Reviewed commit date: 2026-06-12
- Licence: AGPL-3.0 (`LICENSE` present)
- Stack: Next.js, TypeScript, Prisma/SQLite, Chrome extension, MCP server
- GitNexus: 1,366 nodes, 2,916 edges, 65 clusters, 115 flows
- Approximate test files: 2; no CI workflow found

## Why is it the closest product?

It combines transcript retrieval, a local library, duplicate detection, queue UX,
a browser extension and an MCP surface in one product. Our taxonomy/playlist
membership/Postgres layer is missing from it, but the product flow is very close.

## The actual transcript flow

```text
POST /api/transcripts
    -> normalize platform/video_id
    -> SQLite unique videoId duplicate lookup
    -> fast-path save if client segments arrived
    -> otherwise fetchTranscript
         -> WEB page scrape ---------+
         -> yt-dlp subtitle-only ----+--> Promise.any, fastest wins
         -> optional Innertube clients
         -> audio + local/cloud Whisper if all fail
    -> save transcript JSON
```

Source evidence:

- `app/api/transcripts/route.ts::POST`
- `lib/transcript.ts::fetchTranscript`
- `lib/transcript.ts::fetchTranscriptWebFallback`
- `lib/transcript.ts::fetchSubtitlesViaYtdlp`
- `lib/transcript.ts::transcribeAudioFallback`
- `prisma/schema.prisma::Video`

## Highly valuable patterns

- A fast path that skips captions/ASR entirely when the extension sends
  panel-scraped segments to the server.
- The extension's local/cloud mode and queue UX.
- Mapping both the caption XML and the VTT parser onto the same canonical
  `startMs/durationMs` model.
- Rolling overlap cleanup for auto-captions.
- Running the metadata fetch in parallel with the transcript fetch.
- An MCP surface with `transcribe`, `list_transcripts`, `search_transcripts`,
  `get_transcript` and progress notifications.
- A clear MCP error message when the local service is absent.

## Critical problems

- Copying or adapting AGPL code can create a strong copyleft obligation for a
  distributed network service. We will not copy code by default.
- Racing caption page scraping against yt-dlp with `Promise.any` on every video
  doubles the upstream load for the same video; at 10,000 videos that is a bad
  policy.
- The queue is essentially a browser/UI session queue, not a durable Postgres
  lease.
- It has a SQLite `videoId` duplicate check, but no playlist membership, no
  transcript version/hash and no artifact provenance.
- Provider config API keys are stored as plain string fields in SQLite.
- The test/CI surface is very small relative to the product's scope.

## Can it be used directly?

Running it as a separate process, as an MCP/local app, is technically possible,
but it splits our product's canonical storage and taxonomy flow in two. Neither a
direct dependency nor a fork is recommended.

## What we take

- The extension → canonical segment import contract.
- Local service discovery/health and progress UI.
- Browser queue ergonomics.
- Keeping MCP as a thin façade added later.
- Test cases for VTT rolling-caption dedup; the implementation is rewritten.

## Verdict

The best product/UX reference, but because of AGPL and low test maturity, a
source of behaviour/spec rather than of code.
