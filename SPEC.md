# Video Library — Canonical Product and Technical Spec

- Version: `0.1-draft`
- Date: 2026-07-16
- Target: personal use, open-source portfolio quality, an architecture that can
  grow to a restartable batch of 10,000 videos
- Canonical status: the product and system boundary are fixed; the transcript
  provider order is decided (ADR-0002, Phase 0B measured)

This file is the product's canonical spec. The subordinate documents carry the
rationale behind decisions and the research evidence. In case of conflict, what
this spec explicitly decides prevails; `Proposed` ADRs do not count as decided.

## 1. Problem

Selected YouTube videos pile up in playlists, but they are hard to find again,
hard to compare, and hard to turn into knowledge. The product is a **caption
library engine**. The system must:

1. discover videos from personal lists, publisher playlists, every video on a
   channel, link lists, or a direct user action;
2. acquire the existing timestamped transcript in bulk, without downloading
   media;
3. summarize each video once and classify it against a controlled taxonomy;
4. store the result in a personal library that is searchable, filterable, and
   able to jump back to the source timestamp.

The second life of that knowledge (vectorization, per-project `.md`
constitution/architecture-decision outputs, a local knowledge library) is out of
V1 scope; it is decided under `D-007` once the engine is solid.

## 2. Product principles

- **Personal-first, scalable:** the first deploy is single-user and single-worker;
  the data model and job protocol suit a 10,000-video batch.
- **Transcript-first:** downloading video/audio is not the normal path.
- **The program fetches, the LLM interprets:** the LLM makes no discovery,
  scraping or retry decisions.
- **A video is processed once:** playlist membership and video identity are
  separate.
- **Evidence is preserved:** summaries and classifications are tied to
  timestamped transcript segments.
- **Provider independence:** no undocumented upstream becomes the single lasting
  dependency.
- **Portfolio quality:** reproducible setup, tests, benchmarks, ADRs and
  observability are part of the product.

## 3. Scope

### In V1 scope

- Scanning configured YouTube playlists.
- Channel sources: scanning every video on a channel via its uploads playlist (a
  channel is normalized to a playlist with `source_type=channel`).
- Single video URL/ID import and bulk link import from a file (`ingest --file`).
- A safe ingest surface for a browser extension or manual transcript import.
- Acquiring both manual and auto-generated transcripts.
- Storing timestamp segments and provider provenance.
- Summary plus classification in a single structured LLM call.
- An allowlist of existing taxonomy IDs, and a proposal queue.
- Filters for playlist, topic, content type, level, purpose and language.
- Postgres full-text search.
- Restartable jobs, bounded retry, and basic metrics.

### Out of V1 scope

- A browser/cookie bot that drives a YouTube account automatically.
- Redistribution of transcripts or media.
- Audio download/ASR by default.
- A multi-agent debate per video.
- Vector-only search from day one.
- Multi-tenant SaaS billing.

## 4. Source intake

```text
                     VIDEO LIBRARY INTAKE

    Playlist / channel (uploads)  Browser extension        CLI/API
    YouTube Data API / flat       Add to Library           URL/ID or --file
            |                           |                      |
            +---------------------------+----------------------+
                                        |
                                        v
                              normalize video_id
                                        |
                                        v
                          videos + playlist_videos upsert
```

Rules:

- For public/custom playlist metadata the first choice is the official YouTube
  Data API.
- A channel source is not a separate concept; it is normalized to the channel's
  uploads playlist (`UU...`) and scanned through the same playlist path.
- A personal/private playlist may use an optional OAuth adapter; without OAuth,
  personal lists enter via a browser/manual export import.
- Link-list import (`--file`) normalizes the URL/ID on each line into the same
  upsert/job path; bulk import is idempotent.
- `Watch Later` cannot be read through the official API, so it is not a supported
  source; a browser extension or direct URL import is used instead.
- The discovery fallback that needs no API key/OAuth is the
  `yt-dlp --flat-playlist` adapter; it is not assumed to give the same accuracy
  guarantee as the official API.

## 5. End-to-end workflow

```text
[sync/import]
     |
     v
discovered
     |
     v
transcript_pending
     |
     +--> direct transcript adapter A
     |          |
     |       found? ------ yes -------+
     |          | no/block            |
     +--> direct transcript adapter B  |
     |          |                      |
     |       found? ------ yes -------+
     |          | no/token-gated       |
     +--> browser/manual import inbox  |
     |          |                      |
     |       supplied? ---- yes -------+
     |          | no                   |
     +--> needs_transcript             |
                |                      |
                +-- opt-in ASR --------+
                                       |
                                       v
                              normalize + hash
                                       |
                                       v
                              transcript_ready
                                       |
                          artifact cache key exists?
                              | yes          | no
                              v              v
                           complete   enrichment_pending
                                             |
                                             v
                                  structured LLM output
                                             |
                                             v
                              schema + taxonomy validation
                                   | valid        | invalid
                                   v              v
                              artifact save   one repair max
                                   |              |
                                   +------> complete/failed
```

The transcript adapter A/B order is configuration. Phase 0B measured it and
ADR-0002 fixed it: **A = `youtube-transcript-api`, B = subtitle-only `yt-dlp`**.
The deciding factor was ban surface, not speed.

## 6. Components

### Discovery

`DiscoveryProvider` maps playlist/video metadata into the common model:

```python
class DiscoveryProvider(Protocol):
    async def list_playlist(
        self,
        playlist_ref: str,
        cursor: str | None,
    ) -> DiscoveryPage: ...
```

Providers:

- `youtube_data_api`
- `yt_dlp_flat`
- `manual_or_extension`

### Transcript acquisition

```python
class TranscriptProvider(Protocol):
    async def fetch(
        self,
        video_id: str,
        preferred_languages: list[str],
    ) -> TranscriptResult: ...
```

`TranscriptResult`:

- `status`: `found | not_found | retryable_error | terminal_error`
- `provider`, `provider_version`
- `language`, `is_generated`
- `segments[]`: `start_ms`, `duration_ms`, `text`
- `retrieved_at`, `transcript_hash`
- bounded/redacted provider metadata
- a normalized error class

### Storage and jobs

Postgres is both the truth store and the job queue at low/medium volume. Work is
claimed with `FOR UPDATE SKIP LOCKED`, a timed lease and an attempt budget.
Unique constraints replace application-side duplicate checks.

### Enrichment

The LLM input is the normalized transcript, video metadata, the active taxonomy
nodes and a JSON schema. One call produces the artifact:

- a short and a detailed summary;
- topic node IDs;
- content type, level, purpose and language;
- entities/keywords;
- timestamp evidence;
- a taxonomy proposal for content that fits no existing node.

## 7. CLI contract

These names are the target contract for V1:

```text
video-library playlist add URL_OR_ID [--provider auto]
video-library channel add URL_OR_ID [--provider auto]
video-library playlist list
video-library sync --once [--playlist ID]
video-library ingest URL_OR_ID... [--file LINKS_FILE]
video-library transcript import VIDEO_ID FILE --format json|vtt|srt|text
video-library worker --once [--queue transcript|enrichment] [--max-jobs N]
video-library benchmark transcript --manifest FILE
video-library taxonomy proposals list
video-library taxonomy proposals review
video-library serve [--host 127.0.0.1] [--port 8788]
```

The MVP timer sequence:

```text
video-library sync --once
video-library worker --once --queue transcript --max-jobs 50
video-library worker --once --queue enrichment --max-jobs 20
```

## 8. Functional requirements

- `FR-001`: the same YouTube video ID maps to a single `videos` row across
  multiple playlists.
- `FR-002`: a membership removed from a playlist becomes `removed`; the video is
  not deleted.
- `FR-003`: transcript timestamp segments, language, and manual/generated status
  are preserved.
- `FR-004`: `not_found`, block/rate-limit, auth, parse and network errors are
  distinguished.
- `FR-005`: enrichment is not repeated while the transcript hash is unchanged.
- `FR-006`: the LLM may only select from the taxonomy IDs it was given.
- `FR-007`: non-matching content creates no node; it produces a proposal.
- `FR-008`: every artifact carries the model, provider, prompt/schema/taxonomy
  version and the input hash.
- `FR-009`: the user can return to the moment in the original video via a
  timestamp link.
- `FR-010`: browser/manual import enters the same normalize/job pipeline.
- `FR-011`: a channel source is normalized to its uploads playlist; channel and
  playlist scans use the same sync/membership path.
- `FR-012`: bulk link import from a file is idempotent; supplying the same file
  twice creates no duplicate video or job.
- `FR-013`: transcript acquisition downloads no video/audio media file for any
  source type; the subtitle-only flow holds for every bulk operation.

## 9. Non-functional requirements

- `NFR-001`: all work is idempotent and resumes after a process restart.
- `NFR-002`: a 10,000-video backlog completes through bounded batches and
  resumable jobs, not a single command.
- `NFR-003`: global and per-provider concurrency/rate limits are configurable.
- `NFR-004`: one provider's failure stops neither the other provider nor the
  other videos.
- `NFR-005`: secrets, cookies and transcript text never leak into logs.
- `NFR-006`: the browser import endpoint is loopback- and token-protected.
- `NFR-007`: tests run without external network, against fixtures/fake providers.
- `NFR-008`: live provider tests are a separate, explicitly opt-in test group.
- `NFR-009`: a vector DB is not mandatory until the full-text baseline has been
  measured.
- `NFR-010`: CI runs lint, type-check, unit/integration tests and a migration
  check.

## 10. Scale tiers

### 0–100 videos

- One worker, concurrency `1`.
- systemd timer/cron.
- Direct transcript adapter plus fallback.
- Postgres, full-text, a single LLM provider.

### 100–1,000 videos

- Restartable batch manifest.
- Transcript concurrency `1–3`, based on measurement.
- Provider circuit breaker and a daily request budget.
- A separate LLM concurrency/cost budget.
- A browser/manual recovery queue.

### 1,000–10,000 videos

- Multiple workers are possible, but origin/provider concurrency stays bounded by
  a central policy.
- A hosted transcript API adapter and/or a permitted ASR pool are evaluated.
- Per-batch checkpoints, error sampling and a failure report.
- Artifact/token/storage metrics and a cost estimate are mandatory.
- The Postgres job table is not moved to another queue without a measured
  bottleneck.

The 10,000-video target does not mean sending 10,000 requests at once; it means a
safe, stoppable batch that finishes within days.

## 11. Acceptance gates

### Gate 0 — Research *(passed)*

- Equivalent projects compared through source/GitNexus.
- Licences recorded for any code that could be used.
- Hosted API and browser approaches evaluated in a separate table.
- The closest product-scale competitor (`tldw_server`) assessed and the
  build/adopt decision recorded in ADR-0005.

### Gate 1 — Transcript spike *(passed)*

- The 30-video fixture manifest is frozen.
- Both direct adapters were measured at concurrency `1`. Concurrency `2` was
  **not** measured: the gate's purpose was to establish a safe rhythm, and §10
  caps transcript concurrency at `1–3` on the basis of measurement — raising it
  is a separate experiment, not a prerequisite.
- Browser import was **not** exercised: the run produced no problem subset
  (60/60 succeeded), so there were no problem videos to recover. The requirement
  is retired rather than waived; see ADR-0004.
- Provider order, retry and usage policy accepted in ADR-0002.

### Gate 2 — Core

- Migrations, constraints, the state machine and fake-provider tests are green.
- Repeating the same playlist/video/job produces no duplicate.

### Gate 3 — Enrichment

- The same transcript hash produces no second LLM call.
- An invented taxonomy ID never persists.
- Artifact provenance is complete.

### Gate 4 — Portfolio release

- A clean setup document and a demo fixture.
- CI green, benchmark report published.
- Architecture/ADRs/threat model current.
- A screenshot or a short demo.
- Remote/push/release only after the user's approval.

## 12. Open decisions

- `D-001`: ~~Direct transcript provider order~~ — **decided (2026-07-16):**
  `youtube-transcript-api` primary, subtitle-only `yt-dlp` fallback, on ban
  surface rather than speed (ADR-0002).
- `D-002`: ~~Unofficial adapter policy A/B/C~~ — **decided (2026-07-16):**
  option A, general use of unofficial adapters (ADR-0002). Cookies, proxies,
  tokens, ASR and hosted APIs remain separately gated.
- `D-003`: the V1 UI — server-rendered web, or Streamlit?
- `D-004`: should a first hosted transcript provider adapter be added?
- `D-005`: the open-source licence.
- `D-006`: ~~Build vs adopt~~ — **decided (2026-07-16):** build, in the
  integrate-first sense; ADR-0005 `Accepted`. No existing product provides the
  subtitle-only bulk acquisition plus controlled taxonomy engine.
- `D-007`: the knowledge output layer (V2) — pgvector, per-project `.md`
  constitution/architecture-decision outputs, or a local library/export? Not
  decided until the engine is solid. **Leaning (2026-07-16): adopt this layer,
  don't build it.** Mature tools that consume a markdown library are confirmed
  (AnythingLLM MIT 63k★, Open WebUI 145k★, Khoj AGPL 35k★, basic-memory MCP);
  the engine's only commitment is a clean `.md` export contract.

## 13. Related documents

- [Architecture](docs/architecture.md)
- [Acquisition and scale](docs/acquisition-and-scale-strategy.md)
- [Transcript policy](docs/transcript-acquisition.md)
- [Data model](docs/data-model.md)
- [Taxonomy](docs/taxonomy.md)
- [Security and privacy](docs/security-and-privacy.md)
- [Portfolio quality standard](docs/portfolio-quality.md)
- [Roadmap](docs/roadmap.md)
- [Equivalent project reviews](research/equivalent-projects/)
