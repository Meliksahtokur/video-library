# Karakeep (formerly Hoarder)

- URL: https://github.com/karakeep-app/karakeep — https://karakeep.app
- Review date: 2026-07-16
- Reviewed version: docs `v0.32.0`; the "under heavy development" warning is
  active
- Licence: **AGPL-3.0** (`LICENSE` file verified by raw fetch)
- Stack: TypeScript/Next.js, self-hosted; Chrome/Firefox/Safari extension,
  iOS/Android apps, a REST API, LLM support including Ollama

> **Method difference:** no source clone + GitNexus was done; this is a
> product-scale preliminary review based on the official documentation.

## What it does

A "bookmark everything" application: it saves links, notes, images and PDFs, and
generates **automatic tags and summaries with an LLM** (with local Ollama
support). It includes lists, full-text search, OCR, RSS auto-hoarding, a
rule-based management engine, full-page archiving (monolith) and **automatic
video archiving via yt-dlp**. Intake is very fluid, through the browser extension
and mobile apps.

## Overlap with our spec

At a glance it delivers the "drop a YouTube link → let the AI tag it → search
later" flow. Looked at closely, it solves a different problem:

- There is no transcript-first pipeline; a video's "content" is handled at the
  page-text/archive level, not as transcript segments.
- No timestamp evidence and no return to the moment in the video (FR-009).
- Tags are free-form LLM output; there is no controlled axis/allowlist/proposal
  governance (FR-006/007).
- No playlist sync concept (RSS exists, but watching a YouTube playlist is not a
  primary scenario).
- Video archiving **downloads media** via yt-dlp — the opposite of our principle.

## Strengths

- Intake UX maturity: extension + mobile + RSS + REST API + rule engine. A good
  product reference for our browser companion design.
- A working, popular example of automatic tagging with a local LLM (Ollama).
- Self-hosting first; an active community.

## What we take

- Companion/intake UX patterns (at the product behaviour level only).
- The rule-based engine idea: inspiration for deterministic rules later, such as
  "anything from this playlist gets this purpose tag".
- Its "correct an AI tag with human approval" flow may inspire the taxonomy
  proposal review UX.

## What we do not take

- Any AGPL code copy (categorically no; the same policy as
  `youtube-transcriber`).
- Free-form LLM tag generation; we have an allowlist + proposals.
- A video archiving default that downloads media.

## Can it be used directly?

If the user's need drops to "save the link, let AI tag it, find it later", then
yes — and in that scenario our project would be unnecessary. But our spec's core
requirements (timestamped transcript evidence, a controlled taxonomy, playlist
sync, provenance) are absent from Karakeep, and given its product philosophy they
are not expected to arrive.

## Verdict

A neighbour, not a competitor: it solves "bookmarks + AI tags", not our
"transcript-based knowledge library". No code reuse (AGPL); an inspiration source
for intake/governance UX.
