# GitNexus Structural Analysis

> Status: **A historical analysis of the first five repos.** The refreshed
> decision and source inspection reports, covering nine repos, live under
> [equivalent-projects](equivalent-projects/).

- Date: 2026-07-16
- Tool: GitNexus `1.6.9`
- Researcher: Goose `deepseek-v4-flash`, Codex review
- Sources: `/tmp/video-library-oss-research-20260716/repos`

A second Goose task, with a clean context, indexed five clones with GitNexus. The
first research round's conclusion that "GitNexus was unusable" came not from the
tool being absent but from that round never calling it.

## Index results

| Repo | HEAD | Nodes | Edges | Flows | Duration |
|---|---|---:|---:|---:|---:|
| `yt-dlp` | `aefce1eea4d0b6bab1ec2bd3beff09bff91a39c8` | 16,729 | 60,006 | 300* | 12.9 s |
| `youtube-transcript-api` | `72d79711ec4db95262660029b4d63298b0820502` | 381 | 679 | 9 | 5.6 s |
| `mcptube` | `e619bc1c0ab425ecb7b214819b9f434fdf4809a3` | 1,144 | 1,928 | 85 | 6.8 s |
| `BiliSum` | `73eebcb6f26efe434c83c4c9dfa1bb175b791c7f` | 5,246 | 16,287 | 300* | 13.2 s |
| `framedex` | `9afc678753f330d0dcf0901f2676fa78920b2552` | 1,034 | 1,610 | 24 | 6.7 s |

`*` GitNexus hit its 300-flow limit; flow coverage is incomplete for those two
repos. All indexing runs succeeded.

## Central flows

### `yt-dlp`

- `yt_dlp/extractor/youtube/_video.py::_SUBTITLE_FORMATS`
- `yt_dlp/extractor/youtube/_base.py::YoutubeBaseInfoExtractor._extract_response`
- `yt_dlp/utils/_utils.py::RetryManager`
- `yt_dlp/downloader/fragment.py::FragmentFD.download_fragment`

The graph confirmed that subtitle acquisition rides on the general
retry/downloader infrastructure, and that there is no library idempotency or LLM
layer. That is why yt-dlp should be kept purely as an acquisition adapter.

### `youtube-transcript-api`

- `youtube_transcript_api/_api.py::YouTubeTranscriptApi`
- `youtube_transcript_api/_transcripts.py::TranscriptListFetcher._fetch_captions_json`
- `youtube_transcript_api/_transcripts.py::TranscriptList`
- `youtube_transcript_api/proxies.py::ProxyConfig.retries_when_blocked`

The graph showed that the single-video transcript flow is small and
self-contained. That a proxy mechanism exists does not make it our default; it is
merely part of the upstream error surface.

### `mcptube`

- `src/mcptube/service.py::McpTubeService.add_video`
- `src/mcptube/ingestion/youtube.py::YouTubeExtractor._extract_transcript`
- `src/mcptube/wiki/extractor.py::KnowledgeExtractor.extract`
- `src/mcptube/wiki/engine.py::WikiEngine.ingest_video`
- `src/mcptube/storage/sqlite.py::SQLiteVideoRepository.exists`
- `src/mcptube/storage/vectorstore.py::ChromaVectorStore`

This project shows the structural flow closest to our target: extraction →
storage → classification → wiki enrichment. It has a duplicate check, but a
video-ID pre-query is no substitute for a Postgres constraint/lease. It also
supports Chroma; that is not our MVP choice.

### `BiliSum`

- `packages/core/src/video_sum_core/pipeline/real.py::RealPipelineRunner._run_from_url`
- `_should_retry_transcription` and `_should_retry_llm_transport_error` in the
  same file
- `apps/service/src/video_sum_service/integrations.py::fetch_bilibili_subtitle`

`_run_from_url` centralizes the probe → audio → transcribe → summarize → visual
note → transcript export → result export flow. From that broad flow our service
should take only the provider boundary and the error/retry discrimination;
audio/ASR and visual notes do not move into the MVP.

### `framedex`

- `src/framedex/index_videos.py::transcribe_audio_whisperx`
- `src/framedex/pipeline.py::describe_frames_cli`
- `src/framedex/query.py::matches`
- `src/framedex/runner.py::record_result`

Framedex uses no subtitle adapter; it runs WhisperX ASR and vision analysis over
local media. That corrects the earlier cross-comparison's generalization that
"all three projects get subtitles via yt-dlp".

## GitNexus limitations

- With several repos indexed, a query must be scoped explicitly with `--repo`.
- `context` requires a full UID for some symbols; a method name alone may not be
  enough.
- The 300-flow limit produces a partial view on large repos.
- Domain concepts such as "idempotency" can escape a graph query when the naming
  is not explicit; constraints and tests still require source inspection.
- Cross-repo synthesis is not automatic; these results were compared by hand.

## Effect on the architecture decision

The structural analysis did not change the initial design, but it strengthened
its boundaries:

1. acquisition adapters must be separated from enrichment and storage;
2. `mcptube`'s single-pass knowledge extraction idea is useful, but our ID
   allowlist/proposal contract should be used instead of a free-form wiki
   taxonomy;
3. retry must be specific to the provider/error class;
4. idempotency must not be copied from upstream projects; it must be atomic in
   Postgres;
5. the ASR and vision channels must stay explicitly in a later phase.
