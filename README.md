# Video Library

A **caption library engine**: a small, standalone service that acquires captions
in bulk — without downloading media — from personal lists, publisher playlists,
every video on a channel, or a supplied list of links; summarizes each video in a
single structured LLM call, classifies it against a controlled taxonomy, and
builds a searchable personal knowledge library. What happens to that knowledge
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

Next comes Phase 1: the core package, the Postgres schema and the idempotency
guarantees. Canonical product and technical scope live in [SPEC.md](SPEC.md).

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
