# Video Library

A **caption library engine**: a small, standalone service that acquires captions
in bulk — without downloading media — from personal lists, publisher playlists,
every video on a channel, or a supplied list of links; distills each video into a
deep, structured learning document in a single LLM call, classifies it against a
controlled taxonomy, and builds a searchable personal knowledge library. What happens to that knowledge
next (vectorization, per-project `.md` outputs, a local library) is a V2 decision
(`D-007`).

This project is not a module running inside `tools-bank` or `is-motoru`. It
borrows only proven design patterns from `is-motoru`; `tools-bank` stays outside
it, used for development, research and review orchestration.

## Status

The transcript spike is complete and the acquisition policy is decided
(ADR-0002, option A): captions are acquired through unofficial adapters, with
`youtube-transcript-api` as primary and subtitle-only `yt-dlp` as fallback. Over
a frozen 30-video fixture both providers reached 30/30, at a median of 1.63 s and
8.82 s respectively, with no media files created — see
[the spike report](research/2026-07-16-transcript-spike-results.md).

Phases 1 and 2 are in place: the core package, the PostgreSQL schema and the
idempotency guarantees, plus end-to-end acquisition — fetch, store, enrich —
and deterministic source-sync counts. A 32-video library has been processed end
to end (32/32 transcripts and 32/32 structured **learning documents** persisted):
each video is distilled into a deep, faithful, structured document — not a short
abstract — that a reader can study from without watching (ADR-0010). Topic
candidates are gathered for taxonomy induction; freezing taxonomy v1 is the next
step. 110 tests run against a real PostgreSQL.

The local browser includes a read viewer and a separate control panel. Public
playlist URLs pasted into the control panel are discovered by the supervised
daemon through metadata-only `yt-dlp --flat-playlist`; no media is downloaded.
The viewer provides server-rendered browsing, search, facet filters, timestamped
detail pages, and the matching JSON read API without exposing a public network
interface.

Canonical product and technical scope live in [SPEC.md](SPEC.md).

## Quick start

Requires Python 3.12+ and a PostgreSQL you can create a database in.

```bash
createdb video_library
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -e .

export VIDEO_LIBRARY_DSN=postgresql:///video_library
.venv/bin/video-library migrate
.venv/bin/video-library source-add UC_channel_id_here --type channel
.venv/bin/video-library source-list
.venv/bin/video-library serve
```

To run the tests, point them at a database they are allowed to wipe:

```bash
createdb video_library_test
uv pip install --python .venv/bin/python -e ".[dev]"
VIDEO_LIBRARY_TEST_DSN=postgresql:///video_library_test .venv/bin/python -m pytest
```

The Postgres-backed tests skip cleanly when `VIDEO_LIBRARY_TEST_DSN` is unset.
The default suite stays fast and excludes real-browser tests. Run the complete
suite, including headless Chromium interaction checks, with:

```bash
VIDEO_LIBRARY_TEST_DSN=postgresql:///video_library_test scripts/test-all.sh
```

`scripts/test-ui.sh` runs only the headless browser suite. It installs the
matching Chromium headless shell if needed and keeps failure screenshots and
Playwright traces under `test-results/`.

## Core decisions

- One service, one Postgres, and initially one worker.
- Source sync runs once or twice a day via a systemd timer or cron.
- A video is processed once even if it appears in several playlists.
- The LLM is not called again unless the transcript changed.
- A video's summary and all of its classifications come from a single
  structured-output call.
- The LLM may only select existing taxonomy IDs; instead of inventing a category
  it emits a `taxonomy_proposal`.
- Redis, Celery, Kafka, Temporal and any long-running bespoke daemon are outside
  the MVP.
- Discovery uses the official API for public/custom playlists; Watch
  Later/private/ad-hoc entry is served by direct URL import, with a browser
  companion deferred until a case needs it (ADR-0004).
- The architecture starts single-user and grows to 10,000 videos on a
  restartable-batch design.

## Document map

- [Canonical spec](SPEC.md)
- [Architecture](docs/architecture.md)
- [Transcript acquisition policy and spike](docs/transcript-acquisition.md)
- [Acquisition and scale strategy](docs/acquisition-and-scale-strategy.md)
- [Taxonomy and the LLM contract](docs/taxonomy.md)
- [Data model](docs/data-model.md)
- [MVP roadmap](docs/roadmap.md)
- [Portfolio quality standard](docs/portfolio-quality.md)
- [Security and privacy](docs/security-and-privacy.md)
- [is-motoru pattern inventory](docs/is-motoru-patterns.md)
- [Decision records](docs/decisions/)
- [Open source research](research/)
- [Equivalent project reviews](research/equivalent-projects/)
