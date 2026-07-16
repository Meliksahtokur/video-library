# Hosted APIs and the 10,000-Video Options

Evaluating a hosted provider is for the scale where the direct adapters fail, or
where the operational cost stops making sense for personal use. The MCP-versus-
REST distinction is not access capacity; MCP is just another contract exposing
the same service to an agent.

## The options reviewed

### Supadata

The `/youtube/transcript/batch` endpoint in the official documentation:

- accepts a video ID list, a playlist ID or a channel ID;
- returns an async `jobId`;
- documents a `1–5000` limit per batch for playlists/channels;
- offers language and plain-text options.

Source: https://docs.supadata.ai/api-reference/endpoint/youtube/transcript-batch

Two or more batch jobs fit 10,000 videos naturally. But price, retention, the
behaviour on failed videos, timestamp/manual-auto provenance and the export terms
should not be chosen without verification in a live trial.

### TranscriptAPI.com

The official API documentation records:

- timestamp segments and language priority on the transcript endpoint;
- a free metadata/language info endpoint;
- playlist/channel pagination;
- a 200 request/minute/key rate limit and a `Retry-After` header;
- a claim that credits are charged only on a successful transcript response;
- REST and a hosted MCP surface.

Sources:

- https://transcriptapi.com/docs/api/
- https://transcriptapi.com/swagger

These features suit a controlled client-side batch in the 1,000–10,000 range. The
vendor's speed/success marketing claims do not count as independent evidence;
they must be compared against the direct adapters on the same 30-video fixture.

### SerpAPI YouTube Video Transcript

A per-video `youtube_video_transcript` engine offering language, ASR type,
chapters and timestamp snippets. It documents that a cached result with identical
parameters is free for 1 hour. Since no native batch endpoint appears, 10,000
videos would need a client-side queue.

Source: https://serpapi.com/youtube-video-transcript

SerpAPI is a strong vendor for general scraping operations, but for transcripts
alone it needs more orchestration than the batch-native options.

### Apify

Instead of a single canonical transcript API, there are various actors plus a
request queue/run infrastructure. Choosing an actor means evaluating the owner,
version, dataset schema, proxy cost and success rate separately.
`steipete/summarize` uses Apify as its last fallback; that is not sufficient
evidence for us to make it a first choice.

## The hosted provider adapter contract

A hosted result must map onto the same canonical model as a local one:

```text
provider + provider_version
video_id
language + is_generated
segments(start_ms, duration_ms, text)
transcript_hash
attempt/job_id
status/error_class/retry_after
cost_units (if any)
retrieved_at
```

A vendor payload never becomes the persistent schema of the `transcripts` table.

## Three realistic routes for 10,000 videos

### Route A — fully self-hosted, direct

```text
Postgres jobs -> 1-3 bounded workers -> YTA / yt-dlp -> cache
```

Pro: low cash cost, control over the data.
Con: it can take days; block/PO-token success is uncertain; operator time.

Use: the first attempt if a personal backlog can be processed without time
pressure.

### Route B — hybrid

```text
direct adapters
    -> only the retryable/blocked subset
    -> hosted batch provider
    -> browser/manual exception
```

Pro: the direct successes cost nothing; the hard subset goes to the vendor.
Con: two operational surfaces, and a result-equivalence test is required.

Use: the recommended 1,000–10,000 approach.

### Route C — hosted-first migration

```text
manifest -> hosted async batch -> canonical import -> enrichment
```

Pro: the fastest start and more predictable throughput.
Con: cost/vendor dependency, retention and usage policy.

Use: a one-off large archive import, if the trial result is good enough.

## Areas not to be decided without a benchmark

- retrieval success rate over the 30 shared videos;
- manual/auto and language accuracy;
- timestamp integrity;
- wall-clock time for a small 100-video batch;
- retry/429/5xx behaviour;
- hash equivalence for the same video;
- whether a failed request is billed;
- how long the API retains the raw transcript;
- data access after export/account closure.

## Verdict

The 10,000-video target does not make an external provider mandatory, but it does
make it sensible to reserve a place for a hybrid adapter now. The first hosted
spike candidates are batch-native Supadata and TranscriptAPI, which has detailed
rate-limit documentation. This is a benchmark shortlist, not a purchase decision.

> **Update (2026-07-16):** the scale-threshold decision in
> `docs/acquisition-and-scale-strategy.md` §6b supersedes the framing here.
> Personal/small jobs (≈30–500 videos) use the direct adapters; large/client jobs
> use a hosted API **or** a paid residential proxy. A 2026-07 price survey is
> recorded there. The cost reality worth carrying: on a 500–2,000-video job,
> transcript acquisition runs $1–12 while LLM summarization runs $30–150 — the
> acquisition layer is 1–5% of the total, so the budget bottleneck is the LLM
> side, not this one.
