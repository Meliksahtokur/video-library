# ADR-0005: Build vs adopt — the tldw_server trial

- Status: **Accepted — integrate-first; only the core is written**
- Date: 2026-07-16 (decided the same day; the stance was corrected that evening)

> **Correction (2026-07-16, from the user):** the first version of this ADR said
> "option B (build)" and recorded the user's stance far more rigidly than the
> user held it. In their own words: *"I never said we must build our own engine;
> there's nothing wrong with building one, but if a working product already
> exists there's no point reinventing it. The real work isn't writing an engine —
> it's optimizing the tools and wiring them together, a clean flow through the
> pipeline."*
>
> The operative stance is **integrate-first**: off-the-shelf tools (yt-dlp,
> youtube-transcript-api, LLM providers, tldw_server if useful) plus thin glue;
> **only the distinguishing core** (taxonomy governance, provenance,
> idempotency) is written from scratch. This does not invalidate the analysis
> below — it limits the scope of the word "build" to the core. For the full
> definition of the core and the tool boundary, see **ADR-0006**.

## Context

The Gate 0 survey of equivalent projects (reports 01–11) focused on
component-scale projects and missed the closest product-scale competitors. An
additional sweep on 2026-07-16 added four projects (reports 12–15). Among them
`rmusser01/tldw_server` (GPL-3.0, active beta) delivers an estimated 60–70% of
V1 user value today, via playlist ingest + transcription + LLM summary + RAG chat
+ a self-hosted library.

Under a "don't reinvent the wheel" principle, a build decision is not evidenced
until the closest existing solution has actually been tried.

## Proposal (as originally written)

Before Phase 1 (core package and schema) begins, spend at most one day:

1. Install `tldw_server` with the Docker single-user profile (`make quickstart`).
2. Ingest ~10 videos overlapping the spike sample (manual/auto captions, TR/EN,
   at least one without captions); supply a playlist if possible.
3. Record yes/no answers to:
   - Can it acquire timestamped transcripts without downloading media?
   - Does it continuously watch a playlist (sync), or is it drop-in only?
   - Does the summary output carry timestamp evidence, and can you return to the
     moment in the source?
   - Is classification controlled and versioned, or free text?
   - Are artifacts/provenance (model, prompt, input hash) traceable?
   - Is the install plus operational burden acceptable for personal use?
4. Write the outcome into this ADR.

## Decision options

- **A — Adopt:** if the need is met by what tldw gives, stop the `video-library`
  implementation or narrow it to the thin layer tldw does not provide.
- **B — Build (the default hypothesis):** if transcript-first policy, taxonomy
  governance, playlist sync, provenance and the portfolio goal are not met, the
  build continues and this ADR becomes the evidence record for the difference.
- **C — Coexist:** tldw is used as a side tool for RAG/chat; our service produces
  only its own distinguishing layers.

## Boundaries

- tldw_server is GPL-3.0; independently of the D-005 licence decision, no code is
  copied. Studying its patterns and product behaviour is free.
- This trial does not replace the transcript spike (Phase 0B). The spike measures
  unofficial providers; this trial compares product scope.

## Outcome — decision (2026-07-16)

The user clarified the product scope, and **B** was chosen in the form "write
only the core, integrate the rest". The decision closed through scope clarity
rather than through the trial:

- The core need is a **caption library engine**: bulk caption acquisition
  **without downloading media** from personal lists, publisher playlists,
  channel-bulk and link lists, plus LLM summaries and a controlled taxonomy.
- None of the surveyed products provides that combination: `tldw_server` is
  ASR-heavy and has no taxonomy governance; `yt-fts` is abandoned and does no
  enrichment; `Karakeep` has no transcript depth; `TubeArchivist` is
  download-first.
- The knowledge-output layer (vector / `.md` constitution / local library) was
  deliberately deferred to V2 (`D-007`); the priority is the engine's soundness.

The tldw_server Docker trial is no longer a mandatory gate; it remains optional,
as a **coexist (C)** evaluation for a future RAG/chat surface. Gate 0 is fully
closed by this decision.

Note (2026-07-16): tldw_server does **not** solve the acquisition problem — it
also uses yt-dlp/InnerTube server-side and takes the same rate block from the
same IP; Docker does not change the network egress. If it is ever evaluated, its
place is downstream in the pipeline (library/summary/RAG surface), not in the
acquisition layer.
