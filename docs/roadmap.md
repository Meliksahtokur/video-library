# MVP Roadmap

The product core is a **caption library engine**: it acquires captions **in bulk,
without downloading media**, from the user's personal lists, publisher playlists,
every video on a channel, or a supplied list of links; an LLM reads and
summarizes those captions and classifies them against a controlled taxonomy; the
user reads the summaries and searches the library.

The second life of that knowledge (vectorization, per-project `.md`
constitution/architecture-decision files, a local knowledge library) is a **V2
decision** (`D-007`) and is not made until the engine is solid.

Each phase produces the evidence that justifies the next phase's spend.

## Immediate priority — retune the request/backoff model to be more aggressive

**Observed 2026-07-20:** we issued many transcript requests within ~15 minutes
and were **not** banned. The current breaker treats a single rate-limit as
cause to defer for minutes and, on repetition, to freeze the whole queue for
hours (`BLOCK_COOLDOWN = 6h`). That is measurably too conservative — the block
does not behave the way the current model assumes. YouTube tolerated repeated
requests without a ban, so the pipeline is leaving throughput on the table by
backing off far harder than the origin actually requires.

Replace the flat "5-minute defer, then jump to 6 hours" step with a **graduated,
dynamic backoff ladder** for `RATE_LIMITED` (this is a refinement of the
just-built proportionality work in `worker.py` — `RATE_LIMIT_BACKOFF`,
`recent_rate_limit_count`, the escalation threshold — not a rewrite of it):

- After a heavy rejection, wait a short interval (~15–20 s) and retry.
- If still rejected after ~3 attempts at that interval, step up: ~1 min, then
  ~3 min, then ~5 / 8 / 10 min, climbing only as repetition continues.
- The numbers above are **illustrative, not fixed**. Derive the ladder
  dynamically from observed rejection density (how many rejections in the recent
  window, how spaced), so it tightens only when the origin actually pushes back
  and relaxes when it does not. Do not hard-code a guessed constant where a
  measured signal is available — the `jobs` table already carries the timing the
  ladder needs (`rate_limited_at`, `attempt`, `updated_at`).
- Only escalate to a true whole-queue, hours-scale freeze on a **real** sustained
  block (`ErrorClass.BLOCKED`: BotGuard / `IpBlocked` / "sign in to confirm"),
  which is a different signal from a soft 429 and must stay distinct.

Constraints carried from the breaker work: stay anonymous (no cookies, login,
proxy, or browser), add no concurrency or retry storms beyond the ladder itself,
keep the `PACING_MIN/MAX_SECONDS` spacing, and keep `BLOCKED` strict. The point
is to stop over-braking on soft signals, not to hammer the origin.

## Phase 0A — Equivalent project and provider research *(complete)*

- The closest open-source projects were cloned and reviewed through their source
  and GitNexus (reports 01–11); product-scale equivalents were added from web
  research (12–15).
- Licences were recorded and the build decision was made in ADR-0005: no existing
  product provides the combination of subtitle-only bulk acquisition plus a
  controlled taxonomy.

## Phase 0B — Transcript spike *(complete)*

- A frozen 30-video fixture, including a subset pulled consecutively from a
  single channel (bulk acquisition is the main use case, so block/rate-limit
  behaviour had to be measured under sequential load).
- `youtube-transcript-api` and subtitle-only `yt-dlp` adapter prototypes.
- Success, error class, language/timestamps, duration and block/rate-limit were
  measured.

Exit gate — satisfied:

- **Provider order:** `youtube-transcript-api` primary, `yt-dlp` fallback,
  decided on ban surface rather than speed (ADR-0002).
- **Retry policy:** jittered 4–8 s pacing, bounded retry, and a circuit breaker
  that defers the remainder of a run instead of retrying into a block.
- **Accepted usage risk:** option A — general use of unofficial adapters
  (ADR-0002).

Result: 60/60 jobs, both providers 30/30, combined retrieval 100%, p95 under
20 s, minimum coverage 99.8%, no deferrals, no media files. The browser companion
prototype was not needed — the run produced no problem subset — so it is deferred
to a recovery role (ADR-0004).

## Phase 1 — Core package and schema *(complete)*

- Python package and migration infrastructure: plain SQL migrations applied in
  order and checksummed, so an edited migration that already ran is refused
  rather than silently diverging from a fresh database.
- Postgres tables/constraints; the source model is normalized to a playlist via
  `source_type` (`playlist | channel | link_list`), where a channel is its
  uploads playlist (`UC...` → `UU...` at the boundary).
- Provider, storage and LLM protocols.
- State-machine and idempotency tests with fake providers.

Exit gate — satisfied: reprocessing the same video/membership/job creates no
duplicate. 56 tests, of which the load-bearing ones are:

- the same video in two playlists is one row; re-adding a membership does not
  duplicate; a removed membership keeps the video and can revive;
- the same transcript saved twice is one row, and the hash ignores segment
  boundaries — so the fallback provider cannot trigger a second LLM call for a
  transcript the primary already fetched;
- an unchanged input hash produces no second artifact; a changed prompt version
  does;
- an invented taxonomy ID cannot be persisted (the foreign key *is* the
  allowlist), and the same proposal from many videos merges into one review row;
- one active job per subject, while a finished job leaves the subject
  reprocessable; two workers racing get different jobs; an expired lease is
  reclaimable; a block *defers* without spending the retry budget.

Storage is deliberately not faked in those tests: the claim is that the
constraints prevent duplicates, and a fake store would prove nothing about the
schema that ships.

## Phase 2 — Source sync and bulk caption acquisition *(partly done)*

Done: `ingest --file`, both transcript adapters behind `TranscriptProvider`, the
transcript worker with jittered pacing and a circuit breaker, and the enrichment
worker (see ADR-0008 for what one enrichment call produces).

Public playlist discovery is available from the control panel: it queues a
restartable `sync_source` job and the daemon enumerates metadata through
`yt-dlp --flat-playlist` without downloading media. Still not done: the explicit
`sync --once` CLI/timer rescan and channel URL discovery. Until those exist,
"watch this channel and pick up new videos" does not work automatically. The RSS
+ cron trigger of ADR-0007 sits behind that.

What the first live run taught, none of which the fake providers could have:

- A block deferred only the job that hit it and left the rest of the queue
  claimable, so the next cron tick would have walked straight back into it. The
  circuit now closes over the whole queue.
- `coverage_ratio` was NULL on every primary fetch: the truncation guard measures
  against video duration and only yt-dlp reports one, so the guard was silently
  dead on the path that matters most.
- An enrichment cache hit — the cheapest path in the system — crashed on the
  state machine, because `complete -> complete` was not a listed transition.

This phase is the heart of the engine and covers all four of the user's entry
types:

- `sync --once`: scans configured playlist **and channel** sources (a channel as
  its uploads playlist; official API or `yt-dlp --flat-playlist`).
- `ingest URL_OR_ID... | --file links.txt`: bulk import from link lists.
- Personal/private lists: an OAuth adapter (optional) or a browser/manual export
  import; `Watch Later` only via the manual/companion path.
- `worker --once --max-jobs N`: the subtitle-only transcript worker.
- Restartable batch manifest, lease, retry/backoff and `sync_runs` visibility —
  a backlog of hundreds of videos resumes where it stopped after an interruption.
- **Re-scanning is cheap and visible:** when the same source is scanned again
  months later, existing videos (unique `youtube_video_id` plus an unchanged
  transcript hash) are skipped — no transcript refetch, no LLM call — and the
  user gets a sync summary: seen / new / already present / removed
  counts, from `sync_runs`.
- The provider chain chosen in Phase 0B.

Exit gate: a caption backlog of at least a few hundred videos from the user's
real lists/channels completes in bounded batches with no media file downloaded;
scanning the same source twice makes the second pass produce only changes; a
single provider failure does not stop the other videos.

## Phase 3 — Structured enrichment *(complete)*

- One JSON-schema call per video (ADR-0008): a learning document plus taxonomy
  classification, sections, entities and keywords.
- The artifact is a deep, faithful **learning document** in the reader's language
  (Turkish), not a short abstract (ADR-0010); topics stay canonical English.
- Artifact cache key and provenance (`model`, prompt/schema/taxonomy version,
  input hash); a version bump earns a fresh artifact and archives the old one.
- Allowlist validation against existing taxonomy IDs; content that fits no node
  becomes a `taxonomy_proposal`, merged by normalized name.

Exit gate — satisfied: no second LLM call while the transcript hash is unchanged;
an invented category ID never persists. Run to date: 32/32 videos enriched.

## Phase 4 — A simple library surface *(partly done)*

Done — the **read-only viewer** (ADR-0009), served by `video-library serve`:
server-rendered HTML + htmx, localhost-only, no authored JS. A library grid with
search and facet filters (topic, type, level, purpose, language, and
**publisher**), and detail pages rendering the learning document, timestamped
sections with YouTube links, and provenance. The same core reads back a JSON API.
The **publisher/title layer** is populated deterministically via oEmbed
(`taxonomy.md` §0) — real titles as labels, a publisher facet for categorizing by
channel.

Not done — the **control panel (v2)**: write actions over the same façade
(trigger sync/fetch/enrich, job-queue and circuit/block status, and the taxonomy
proposal review/freeze workflow). It is the next design (its own ADR for the write
surface); see `docs/ui.md`.

Exit gate: the user can find what they are looking for in a chosen collection
using metadata filters, and can read the learning documents comfortably. *(Met for
the read side; the control panel is a separate surface.)*

## Phase 5 — Search

- Postgres full-text search first.
- Deterministic chunking if a measured need appears.
- pgvector/embeddings if the value is proven.

Exit gate: separate vector infrastructure is added only if it shows a meaningful
quality gain over the full-text baseline.

## Phase 6 — Governance and ergonomics

- Batch taxonomy review for 20–30 proposals.
- Browser companion/manual add.
- More frequent triggers, or the API.
- Multiple workers and outbox/event visibility if needed.
- **Decouple enrichment from acquisition (measured 2026-07-20).** The daemon is
  single-threaded and round-robins its queues (`transcript → metadata →
  enrichment`, one job per pass, `DAEMON_JOBS_PER_QUEUE = 1`). One slow LLM call
  therefore blocks caption fetching for its whole duration — invisible while
  enrichment took seconds (Codex), dominant once a call took minutes or hung
  (an `ollama-cloud` model stalling at `reasoning-effort=high` on real
  content held the only slot for its full 20-minute deadline while transcript
  jobs waited behind it). A fetched transcript is durable and independent of
  whether its summary succeeds, so acquisition should not wait on enrichment:
  run enrichment on its own track (a separate worker/loop, or the queue-level
  concurrency this bullet already anticipates) so a stuck summary never stalls
  the caption backlog. Note the interaction with the rate-limit escalation
  counter, which was deliberately reasoned about under `DAEMON_JOBS_PER_QUEUE =
  1` — raising per-queue concurrency has to revisit `recent_rate_limit_count`.

## V2 — The knowledge output layer *(undecided, D-007)*

Options to evaluate separately once the engine is solid; no infrastructure is
committed to now:

- vectorizing what has been learned, with pgvector/embeddings (subject to the
  Phase 5 gate);
- per-project `.md` outputs: constitution, architecture decisions, lessons
  learned;
- a direct local knowledge library/export surface.

The data model is ready for all of these: because timestamped segments, artifact
JSON and provenance are preserved, the output layer can be added later.

**Leaning — adopt, not build (2026-07-16 survey):** mature, actively maintained
tools already consume a markdown folder as a knowledge base: AnythingLLM (MIT,
63k★), Open WebUI knowledge (145k★), Khoj (AGPL, 35k★), basic-memory (MCP, AGPL).
Reor is archived (eliminated). So V1's only commitment to this layer is to
produce clean `.md` exports in a predictable folder tree; the
merge/chat/RAG surface is left to existing tools. Keyword search (`rg`/grep)
works over the same export for free.

## Out of MVP scope

- Redis/Celery/Kafka/Temporal, and any bespoke scheduler or hand-written
  supervisor. A systemd-managed `worker --loop` is none of these and **is** in
  scope for the control panel (ADR-0012);
- an automatic browser/cookie/proxy ladder;
- a multi-LLM-agent flow per video;
- vector-only search from the start;
- tools-bank as a production runtime dependency.

## Portfolio release

- Reproducible local setup and a demo fixture.
- CI, benchmarks and the provider decision report.
- Current SPEC/ADRs/threat model.
- A screenshot or a short demo.
- Public remote/release only with the user's approval.
