# TubeArchivist

- URL: https://github.com/tubearchivist/tubearchivist
- Review date: 2026-07-16
- Reviewed version: `master`/`develop`; ~2,666 commits, ~8.3k stars
- Licence: **GPL-3.0** (`LICENSE` file verified by raw fetch)
- Stack: a Django backend + a separate frontend, **Elasticsearch + Redis
  required**, Docker-only installation, 2–4 GB RAM recommended; video downloading
  via yt-dlp; Jellyfin/Plex plugins, a Firefox/Chrome companion extension

> **Method difference:** no source clone + GitNexus was done; this is a
> product-scale preliminary review based on the README/official docs.

## What it does

A self-hosted YouTube media server: it subscribes to channels, **downloads**
videos with yt-dlp, indexes metadata in Elasticsearch, plays them offline in a
web interface, and tracks watched/unwatched state. It has a scheduler for
automatic periodic scanning/downloading.

## Overlap with our spec

The only overlapping layer is "subscribe to a source → notice new content →
index → search". That it has run this layer at scale, for years, on top of
yt-dlp is valuable living evidence for our discovery/sync design. The rest points
the other way:

- The product's goal is a **media archive** (the video file itself); ours is
  knowledge derived from the transcript. That is the exact opposite of our
  "transcript-first, no downloading" principle.
- No LLM summary/classification; search is at the metadata/title level.
- Elasticsearch + Redis + a permanently running Docker stack is exactly the
  runtime weight ADR-0003 deliberately rejects.

## Strengths

- A proven, 8k+ star operation combining subscriptions + a scheduler + yt-dlp; it
  has lived with the rate-limit/block reality for years.
- Another mature example with a companion browser extension (a third reference
  alongside SubtideX and tldw).
- Library lifecycle ideas such as watched/unwatched state.

## What we take

- Scheduler/subscription behaviour patterns at the product level only:
  incremental channel scan frequency, and a user-visible queue/download status.
- Its companion extension's scope boundary ("send from the page to the service")
  as an example.

## What we do not take

- Any GPL code copy.
- The ES + Redis + daemon architecture (an ADR-0003 violation).
- The download-first model.

## Can it be used directly?

A different problem: yes for a user who wants to archive video files, no for our
knowledge-library goal. Side-by-side use could even make sense (the archive in
TubeArchivist, the knowledge here), but no dependency is created.

## Verdict

The most mature solution to the neighbouring problem, and proof of the thesis
that "subscription-watching can be sustained on yt-dlp for years". An
architectural anti-example: a reference showing why our lightweight runtime
decision is right.
