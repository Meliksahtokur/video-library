# Architecture

## 1. System boundary

`video-library` is a standalone ingestion and enrichment service that watches
selected YouTube playlists as sources. Its relationship to external systems:

```text
YouTube Data API / yt-dlp flat     Browser companion / CLI import
                 \                         /
                  \                       /
                   ---- discovery/intake ----
                              |
                              v
                      Postgres + jobs <------ library UI / CLI
                              ^
                              |
                   transcript -> enrichment
                     adapters    structured LLM
```

`tools-bank` is not part of this flow. It may be used for code research,
implementation and review; it is not a production executor, scheduler or event
bus. `is-motoru` is likewise not a dependency, only a source of patterns.

## 2. Components

### `sync-playlists`

- Scans the configured playlists page by page.
- Upserts video metadata.
- Updates `playlist_videos` membership state.
- Creates idempotent work for new videos or videos missing a transcript.
- Does not delete a video removed from a playlist; it marks the membership
  `removed`.
- `Watch Later` cannot be read through the official API, so it is completed via
  browser/manual import.

### Browser companion

- Sends the video ID/URL from the current YouTube page to the loopback ingest
  endpoint.
- Can capture, from the visible transcript panel, a transcript the direct adapter
  could not obtain — with its timestamp segments.
- Never sends cookies or account credentials to the service.
- It is a user-triggered recovery/intake surface, not a headless crawler.
- **Deferred** — the Phase 0B spike produced no problem subset, so it is not
  built until a real case needs it (ADR-0004).

### Worker

A single process in `--once` mode is enough to begin with. It takes a lease from
Postgres, runs the work and closes the result atomically. Job types:

- `fetch_transcript`
- `enrich_video`
- later, `index_chunks`

A run exits after claiming a bounded number of jobs. A systemd timer or cron
invokes the worker again, so no separate daemon or supervisor is needed. A
10,000-video batch can run under the same protocol with multiple workers; global
and per-provider concurrency policy bounds the load on the origin.

### Transcript adapters

They implement a protocol that does not depend on a single provider. The output
carries the language, manual/auto status, segment timestamps, a hash of the raw
text and the provider evidence. Details in the
[transcript acquisition document](transcript-acquisition.md).

### Enrichment

The transcript is normalized and hashed. If an artifact with the same hash,
prompt/schema version and taxonomy version already exists, no LLM call is made.
Otherwise a single structured-output call produces:

- a short and a detailed summary;
- topic tree node IDs;
- content type, level, purpose and language;
- open-ended entity/keyword lists;
- candidate taxonomy proposals;
- confidence and evidence timestamps.

Schema validation and the category-ID check are done deterministically in the
application layer.

## 3. State machine

```mermaid
stateDiagram-v2
    [*] --> discovered
    discovered --> transcript_pending
    transcript_pending --> transcript_ready
    transcript_ready --> enrichment_pending
    enrichment_pending --> complete

    transcript_pending --> needs_transcript
    transcript_pending --> retryable
    enrichment_pending --> retryable
    retryable --> transcript_pending
    retryable --> enrichment_pending
    transcript_pending --> failed_terminal
    enrichment_pending --> failed_terminal
```

`retryable` must not lose the next target on its own; because the job row carries
`job_type` and `retry_at`, it returns to the correct stage. `needs_transcript`
means the automatic provider chain is exhausted and a manual import or opt-in ASR
is required.

## 4. Invocation model

The execution model is decided in ADR-0007: **the primary path is an explicit
trigger**, and every way of running the engine is a different *caller* of that
same trigger rather than a different program.

For playlist membership, simple and observable polling is the safer discovery
mechanism. WebSub push is deferred on effort-versus-benefit grounds, not
feasibility:

1. `sync --once` on a cron (or twice a day for a slow-moving source);
2. then `worker --once --max-jobs N`;
3. failed work is claimed on a later pass once `retry_at` arrives.

A manual `POST /ingest`, the browser companion or a UI trigger all call the same
use-case layer. Freshness is an optimization; the periodic full reconcile remains
the correctness net.

## 5. Idempotency and concurrency

- `videos.youtube_video_id` unique.
- `playlist_videos(playlist_id, video_id)` unique.
- `transcripts(video_id, language, provider, transcript_hash)` unique.
- `artifacts(video_id, artifact_type, input_hash, prompt_version,
  taxonomy_version)` unique.
- The logical unique key for an active job: `(job_type, subject_type, subject_id,
  input_hash)`.
- Work is claimed with `FOR UPDATE SKIP LOCKED` and a timed lease.
- The upsert and the "is this new?" decision resolve within a single Postgres
  statement/transaction; a query-then-insert race is never relied upon.

## 6. LLM load policy

The LLM is not used for discovery, downloading, retries, or simple
language/provider decisions. It interprets content only once the transcript is
ready. The gates that reduce cost:

1. no call while the transcript hash is unchanged;
2. a short/empty/low-quality transcript is rejected deterministically;
3. summary and classification in a single call;
4. the output is bounded by a JSON schema;
5. taxonomy proposals are not sent to a strong model one at a time; they are
   reviewed in batches;
6. deterministic chunking plus map/reduce engages only for long transcripts.

## 7. Observability

For the first release, `sync_runs`, `jobs` and structured logs are enough. The
core measurements: videos discovered, transcript success rate per provider, retry
reason, LLM calls and tokens, artifact cache hits, and total latency.

Later, event records named `video.discovered`, `transcript.ready` and
`summary.done` may be added. Those events are for observability/outbox; they are
not an executor.
