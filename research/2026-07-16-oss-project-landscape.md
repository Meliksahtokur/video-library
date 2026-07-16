# Open Source Project Review

> Status: **A historical first sweep.** The broader, source-based current review
> under [equivalent-projects](equivalent-projects/) is canonical. Neither the
> provider order nor the BiliSum/mcptube behaviour described in this file should
> be used as decision evidence.

- Date: 2026-07-16
- Researcher: Goose `deepseek-v4-flash`, Codex verification/review
- Workspace: `/tmp/video-library-oss-research-20260716`
- Status: source and GitNexus review complete

## Conclusion

Among the five repos, no single project meets the whole target flow directly and
reliably. The most efficient approach is to build a small service and borrow
narrow pieces:

- for transcripts, race the `youtube-transcript-api` and `yt-dlp` adapters in an
  empirical spike;
- for playlist metadata/discovery, evaluate the official API — or, where needed,
  yt-dlp's flat extraction — as a separate adapter;
- take `mcptube`'s single LLM pass and its extractor boundary that preserves
  transcript timestamps as a model;
- keep `BiliSum`'s multi-provider ASR and bounded retry pattern only for an
  opt-in fallback when no transcript is found;
- leave `framedex`'s vision pipeline out of the MVP.

Because the research draft wrote the provider order the wrong way round in two
different places, the order is not yet an architectural decision.
`youtube-transcript-api`'s lightness and `yt-dlp`'s broader extraction surface
must be measured in the 30-video spike.

## The reviewed shortlist

| Repo | Reviewed HEAD | Licence | Role for this project |
|---|---|---|---|
| `yt-dlp/yt-dlp` | `aefce1eea4d0b6bab1ec2bd3beff09bff91a39c8` | Unlicense | playlist/subtitle-only adapter candidate |
| `jdepoix/youtube-transcript-api` | `72d79711ec4db95262660029b4d63298b0820502` | MIT | lightweight transcript adapter candidate |
| `0xchamin/mcptube` | `e619bc1c0ab425ecb7b214819b9f434fdf4809a3` | MIT in metadata, file missing | ingestion and single-pass enrichment pattern |
| `lycohana/BiliSum` | `73eebcb6f26efe434c83c4c9dfa1bb175b791c7f` | MIT | YouTube audio/ASR exception-path pattern |
| `Simbastack-hq/framedex` | `9afc678753f330d0dcf0901f2676fa78920b2552` | MIT | a future local-video/vision reference |

No code should be copied from a project with a missing licence file or
contradictory licence metadata until the situation is verified.

## Verified source findings

### `yt-dlp`

- `yt_dlp/YoutubeDL.py::process_subtitles` chooses language/format from the
  manual and auto caption sets.
- The `writesubtitles`, `writeautomaticsub`, `subtitleslangs` and
  `subtitlesformat` options make a subtitle-only flow possible.
- In the output, manual tracks appear as `subtitles` and automatic ones as
  `automatic_captions`.
- Playlist/channel extraction can be used as an adapter surface separate from
  transcript acquisition.

The idea to borrow: keep the rich upstream extractor behind our own domain model.
Never leak the raw yt-dlp info dict into the data model.

### `youtube-transcript-api`

- `YouTubeTranscriptApi.fetch()` returns timestamped snippets.
- `list()` allows choosing a manual/generated transcript.
- `FetchedTranscript.is_generated` is directly useful for provenance.
- `_errors.py` contains separable error classes such as disabled, unavailable,
  blocked, age-restricted, not-found and token-required.
- It offers no playlist discovery; it is focused on single-video transcripts.

The idea to borrow: map upstream exception classes losslessly onto a shared
provider error taxonomy.

### `mcptube`

- `src/mcptube/ingestion/youtube.py` uses yt-dlp with `skip_download=True`,
  manual and auto subtitles, JSON3 parsing and timestamped segment generation.
- `src/mcptube/service.py::add_video` sequences extract, save, classify and wiki
  ingest; it applies simple idempotency via `exists()`.
- The wiki engine extracts summary, timestamps, entities, topics and concepts in
  a single LLM pass.
- It has SQLite/FTS5 plus a Chroma layer.

The idea to borrow: a single structured LLM call and timestamp evidence. Not
taken: code whose licence file is unverified, treating SQLite idempotency as a
multi-worker guarantee, and wiki/vector complexity from day one.

### `BiliSum`

- `packages/core/src/video_sum_core/pipeline/real.py` is subtitle-first only for
  Bilibili; on a YouTube URL it downloads audio and runs ASR.
- It includes a yt-dlp probe, ASR retry, and a chunking approach for long audio.
- It gathers local Whisper/FunASR and API-based providers under one pipeline.
- The knowledge service indexes summary/chapter/note fragments with Chroma.

The idea to borrow: the ASR provider protocol and bounded chunk processing for
long media. In the MVP, ASR is not an automatic default, and neither Chroma nor
agentic RAG is adopted.

### `framedex`

Uses ffprobe/Whisper, frame sampling and vision backends over local video files.
It does not overlap directly with the YouTube playlist/transcript problem. It may
serve as a reference later if a need for caption-less local video or visual
chaptering appears.

## Candidates found but not cloned

`edit-mind`, `chubbyskills`, `yt-bulk-subtitles-downloader`, `youtube-skills`,
`youtube-rag-scraper`, `youtube_summarizer` and `langchain_yt_tools` were
scanned. Most did not make the top five because they are single-function
wrappers, local-video focused, low-activity/unlicensed, or unnecessarily general
RAG/UI projects. During the transcript spike, a bulk subtitle tool's
error/rate-limit behaviour could be compared separately, but it is not a
production dependency candidate.

## Review corrections to the research draft

1. **The provider order is not proven.** The draft gave both a yt-dlp-first and a
   youtube-transcript-api-first order. ADR-0002 waits for the spike result.
2. **A proxy is not a default.** The likelihood of cloud IP blocking must be
   measured; setting up a residential proxy or using the user's cookie from the
   start is not recommended.
3. **No copyright/legal rating was given.** The risk of personal transcript use
   cannot be classified as "low" without a source. Terms of use are a separate
   decision and, if needed, a legal assessment.
4. **The official API's remit was narrowed.** Because of ownership/authorization
   constraints it does not count as a general third-party transcript source; the
   exact behaviour will be verified against official documentation and a live
   spike.
5. **A vector DB is early.** The Chroma patterns are interesting, but nothing is
   chosen before a full-text baseline and a measured need.
6. **ASR is a last resort.** Because of cost and policy, downloading audio is an
   explicit opt-in, not an automatic fallback.

## This review's effect on the architecture

- The adapter protocol must hold; no upstream library may leak into the domain
  model.
- The transcript result must carry provider, language, generated/manual, segments
  and a hash.
- A provider must distinguish `not_found`, `retryable_error` and
  `terminal_error`.
- Enrichment must be a single structured call; instead of mcptube's free-form
  topic/entity generation, a fixed taxonomy ID allowlist plus proposal governance
  applies.
- Search starts with Postgres full-text; embeddings are measured later.

## GitNexus appendix

Five repos were indexed successfully with GitNexus 1.6.9. The structural flows
and the tool's limits are recorded in a
[separate report](2026-07-16-gitnexus-analysis.md).

## Open work

- Tie the official YouTube API/captions behaviour to a decision record backed by
  primary docs.
- Freeze the 30-video sample and the pass/fail thresholds before any results.
- Build a spike harness for both unofficial adapters, using the same error
  taxonomy and fixture set.
