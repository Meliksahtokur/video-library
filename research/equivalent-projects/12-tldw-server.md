# tldw_server (Too Long, Didn't Watch)

- URL: https://github.com/rmusser01/tldw_server
- Origin: a fork of `the-crypt-keeper/tldw`; see also https://www.tldwproject.com
- Review date: 2026-07-16
- Reviewed version: `main`, release line `0.1.40 Beta`; ~13,788 commits, ~1.4k
  stars
- Licence: **GPL-3.0** (`LICENSE` file verified by raw fetch)
- Stack: Python/FastAPI, Next.js WebUI + Admin UI, an in-repo browser extension,
  SQLite by default plus a "PostgreSQL Content Mode", 16+ LLM providers,
  OpenAI-compatible Chat/Audio/Embeddings/Evals endpoints, Whisper (local ASR), a
  RAG pipeline, Docker compose profiles

> **Method difference:** unlike reports 01–09, this one is not based on a source
> clone + GitNexus; it is a product-scale preliminary review from the README, the
> official documentation and a third-party review (XDA, 2025-08). Code-level
> claims must be verified in the source before any reuse.

## What it does

An API-first media analysis platform positioning itself as an "Open Source
NotebookLM" and a personal research assistant. It ingests video, audio,
documents, web pages and PDFs; it accepts a YouTube link, a link list file, or a
**playlist**. Transcription is done with local Whisper; any LLM provider
(including Ollama) can be chosen for summarization. It includes RAG chat over
your own media library, chunking, prompt tooling, eval comparison, TTS and
"Collections (read-it-later)". Entirely self-hosted.

## Overlap with our spec

| Our V1 scope | tldw_server |
|---|---|
| Video discovery from a playlist | drop-in playlist ingest exists; continuous sync/watch unclear |
| Transcript acquisition | present, but the dominant path is Whisper ASR (audio download) |
| A single structured LLM summary | summaries exist; no structured taxonomy output |
| Controlled taxonomy + proposals | absent; free-form summary/RAG |
| Timestamp evidence + return to source | partly (transcripts exist; no evidence contract) |
| A searchable library | present (FTS + RAG + chat) |
| Restartable batch / job provenance | unclear; beta, with a "rough edges" warning |

It delivers roughly 60–70% of the user-visible value today. What it does not
deliver is precisely our distinguishing layers: transcript-first (without
downloading media), taxonomy governance, artifact provenance and a measured
provider policy.

## Strengths

- A very broad, actively developed product with real users.
- A provider-independent LLM layer and an OpenAI-compatible API design.
- They are working on Postgres content mode, multi-user and AuthNZ.
- The browser extension is in-repo; a live example of our companion idea.

## Weaknesses / risks for us

- An enormous surface: evals, TTS, chatbooks, admin UI. The operational burden is
  high for a personal library need; the official wording is "Beta, expect rough
  edges".
- The default flow is ASR-heavy, which conflicts with our principle that
  downloading video/audio is not the normal path.
- Classification is free-form; there is no controlled axis/allowlist/proposal
  concept.
- GPL-3.0: copying code makes the derivative work GPL; no code reuse before our
  licence decision (D-005). Patterns/inspiration are free.

## What we take

- Its provider-independent LLM configuration pattern and the Docker
  profile/verify flow (setup → start → verify make targets) are a good example
  for portfolio quality.
- It confirms our decision to live with FTS before productizing chunking + RAG:
  most of tldw's complexity comes from the RAG/chat surface.

## What we do not take

- Any GPL code copy (categorically no, before the licence decision).
- The ASR-first default.
- A WebUI + admin + eval + TTS monolith in one repo; an anti-example for our
  scope discipline.

## Can it be used directly?

Yes — and it is a serious option. If "having a library" were the only goal, using
tldw_server instead of building would be defensible. What justifies our project
is the transcript-first policy, taxonomy governance, provenance and the portfolio
goal.

## Verdict

Of all the projects researched, the closest product competitor. It is not forked
and its code is not copied.

> **Update (2026-07-16):** the ADR-0005 gate — "the build decision is not
> evidenced until this product has actually been tried" — was **closed by scope
> clarification rather than by the trial**. The core need is bulk caption
> acquisition *without downloading media* plus a controlled taxonomy, and
> tldw_server is ASR-heavy with no taxonomy governance; no surveyed product
> provides the combination. Two further facts settled it:
>
> - tldw_server does **not** solve the acquisition problem. It also uses
>   yt-dlp/InnerTube server-side and takes the same rate block from the same IP;
>   Docker does not change the network egress. Its place, if ever, is downstream
>   in the pipeline.
> - The stance is integrate-first, not build-everything: only the distinguishing
>   core is written.
>
> The Docker trial remains optional, as a coexist (C) evaluation for a future
> RAG/chat surface. See ADR-0005.
