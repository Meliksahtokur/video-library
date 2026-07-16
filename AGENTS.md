# Agent Instructions

This repository is the standalone `video-library` service.

Canonical product and technical scope live in `SPEC.md`. If a change conflicts
with the spec or an Accepted ADR, update the decision document first.

## Language

**English is the project language. No file that goes to the remote may be in
Turkish.** This repository is public.

- Source code, code comments, CLI and user-facing output, documentation,
  commit messages, ADRs, and file/directory names: **English**.
- The only exception is LLM-generated end-user content (summaries), which may
  be Turkish when the user asks for it.
- Conversation with the user may be Turkish; artifacts committed here may not.

Legacy debt: several canonical documents predate this rule and are still
Turkish (`SPEC.md`, `docs/roadmap.md`, ADR-0001..0005,
`docs/transcript-acquisition.md`, `docs/acquisition-and-scale-strategy.md`,
and the `muadil-proje-araştırmaları/` directory including its name). They are
translated opportunistically, not silently left as precedent. Do not add new
Turkish content to them.

## Core/tool boundary (ADR-0006)

This distinction is the one most often violated here. Read it before writing code.

- **Core = taxonomy mechanism + provenance + idempotency/state.** Invariants
  live here. The core language is **Python**, non-negotiable.
- **Tools = scrape adapters and the LLM.** Both are replaceable providers. The
  LLM is *not* core; the core is the part that distrusts the LLM.
- **Polyglot rule:** a boundary that carries no core knowledge may use any
  language (yt-dlp: irrelevant; browser companion: JS, mandatory; proxy-backed
  worker: Go, if scale justifies it). No component that knows the schema,
  idempotency, or taxonomy leaves the core — in any language.
- Never reimplement idempotency, provenance, or taxonomy rules outside the
  core. One invariant, one implementation.
- A new language boundary requires an ADR that argues for it.

## Execution model (ADR-0007)

- **The primary path is a trigger.** cron/systemd/WebSub are only different
  callers of the same entry point — do not write a daemon, a scheduler
  service, or a helper binary.
- New-video pickup: RSS feed + cron (10–15 min) plus a periodic full reconcile.
  WebSub is deferred on effort-versus-benefit grounds, not because it is
  unavailable; the door stays open.
- External surface: HTTP API + MCP, **two transports over one operation set**.
  Keep business logic out of the façades.

## Boundaries

- Do not add a `tools-bank` runtime dependency. It may be used only for
  development/review orchestration.
- Do not import `is-motoru` code directly. Adapt its protocol, idempotency, and
  error-isolation patterns to this service instead.
- Do not build the queue, vector DB, or a heavy UI before the transcript spike
  gate is genuinely resolved.
- Never commit a new secret, cookie, or token.
- Do not silently default to unofficial YouTube access; persist provider and
  risk metadata.
- Keep equivalent-project reviews under `muadil-proje-araştırmaları/`, one file
  per project, with source/commit/license and exact file/function evidence.

## Implementation principles

- Python package: `src/video_library/`
- Tests: `tests/`
- PostgreSQL constraints are the source of truth for idempotency.
- Jobs run with lease + bounded retry.
- Every LLM artifact stores model, prompt/schema version, input hash, and
  taxonomy version.
- The LLM may select existing taxonomy IDs only; non-matching content becomes a
  proposal.
- Transcript segments preserve their timestamps.
- Never commit personal data, full transcripts, cookies, or OAuth tokens as
  test fixtures.

## Git

Local commits are allowed. Push and remote creation are a separate user
approval gate.
