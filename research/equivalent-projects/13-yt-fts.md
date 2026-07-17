# yt-fts (YouTube Full Text Search)

- URL: https://github.com/NotJoeMartinez/yt-fts
- Review date: 2026-07-16
- Reviewed version: `main`; ~425 commits, ~1.8k stars
- Status: **Abandoned** — the README says plainly "This project is abandoned"
- Licence: **Unlicense / public domain** (`LICENSE` file verified by raw fetch)
- Stack: Python (pip package), subtitle scraping via yt-dlp, SQLite + FTS
  (Enhanced Query Syntax), semantic search (OpenAI/Gemini embeddings + chromadb),
  LLM/RAG chat, a summary command

> **Method difference:** no source clone + GitNexus was done; this is a
> README/PyPI-based preliminary review. The relevant modules must be verified in
> the source before any reuse.

## What it does

Downloads all of a channel's or playlist's captions with yt-dlp, loads them into
SQLite, and offers full-text search from the command line. A search result
produces a **timestamped YouTube URL** — exactly our FR-009 (return to source),
proven. On top of that it adds semantic search with embeddings, RAG chat and
video summaries.

## The command surface that matters to us

- `download --playlist --jobs N --cookies-from-browser` — parallel subtitle
  downloading (8 jobs by default; our spike starts at concurrency 1–2, and that
  difference is valuable for comparing block behaviour).
- `diagnose` — a separate command that diagnoses 403/block problems. That this
  command **exists at all** is independent evidence of the pressure YouTube
  applies to unofficial access, and of our ADR-0002 risk.
- `update` — per-channel incremental refresh; its "retry captions added later"
  behaviour resembles our `needs_transcript` retry idea.
- `export --format txt|vtt` — transcript export.

## Strengths

- The FTS + timestamp link UX is simple and proven; the leanest reference
  implementation of our Phase 5 search layer.
- That it adds semantic search **on top of** FTS as an option is the same
  evolution as our "full-text first, vector only if measured" decision
  (NFR-009).
- Unlicense: taking code is entirely free licence-wise (attribution is still
  recorded).

## Weaknesses

- Abandoned; not a dependency or fork candidate.
- SQLite + CLI; no job/lease, no retry classification, no provenance.
- No LLM classification/taxonomy; library management is channel-centric.
- Cookie use is presented as a normalized default, which is contrary to our safe
  defaults.

## What we take

- The FTS schema/query pattern and timestamped URL generation (code reuse
  allowed).
- The `diagnose` idea: adding a small connectivity/block diagnostic subcommand to
  the spike harness is operationally valuable.
- A reference in the ADR-0002 evidence set, as a documented example of the
  block/403 reality.

## What we do not take

- Loading the origin with 8 parallel jobs by default.
- Presenting cookies as the ordinary solution.
- The channel-centric data model (for us, the video is canonical and playlist
  membership is separate).

## Can it be used directly?

Not as a product (abandoned, narrow scope). As code, yes — thanks to the
Unlicense, the FTS/export/diagnose patterns can be adapted freely.

## Verdict

The best lean reference for Phase 5 (search), and independent evidence of the
unofficial access risk. Not a dependency; a source of patterns and selective
code.

> **Note (2026-07-16):** its evidentiary value proved narrower than assumed. The
> block we hit was diagnosed by measurement as a **time-based rate/guest-session
> soft block** that lifted on its own, triggered by our own request rate — not a
> persistent fingerprint detection. That `diagnose` exists still shows blocks are
> real; it does not show they are permanent. See
> `docs/transcript-acquisition.md` §7.
