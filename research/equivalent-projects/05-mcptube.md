# mcptube

- URL: https://github.com/0xchamin/mcptube
- Branch/HEAD: `vision` / `e619bc1c0ab425ecb7b214819b9f434fdf4809a3`
- Reviewed commit date: 2026-04-13
- Licence: `pyproject.toml` and the README say MIT; the clone has no `LICENSE`
  file
- Stack: Python 3.12, FastMCP, Typer, yt-dlp, LiteLLM, SQLite/wiki
- GitNexus: 1,144 nodes, 1,928 edges, 36 clusters, 85 flows
- Approximate test files: 23; no CI workflow found

## The actual source flow

```text
McpTubeService.add_video
    -> parse video_id
    -> repository.exists
    -> YouTubeExtractor.extract
         -> yt-dlp extract_info(download=False)
         -> pick JSON3 from subtitles/automatic_captions
         -> download the caption URL with urlopen
         -> parse into timestamp segments
    -> SQLite save
    -> optional LLM classify
    -> optional scene frames + vision
    -> WikiEngine single-pass knowledge extraction/update
```

Evidence:

- `src/mcptube/ingestion/youtube.py::YouTubeExtractor`
- `src/mcptube/service.py::McpTubeService.add_video`
- `src/mcptube/storage/sqlite.py::SQLiteVideoRepository`
- `src/mcptube/wiki/engine.py::WikiEngine.ingest_video`
- `src/mcptube/wiki/extractor.py::KnowledgeExtractor.extract`

## Documentation drift

The README says `YouTubeExtractor` uses `youtube-transcript-api` for transcripts
and `yt-dlp` for metadata. The reviewed `vision` branch source does both through
the `yt-dlp` info dict. The README also links to a `LICENSE` file that is absent
from the shallow clone. The upstream licence/branch situation must be verified
before any direct reuse.

## Strengths

- The extractor, service, repository and wiki boundaries are clean.
- Manual subtitles are chosen ahead of auto-captions.
- JSON3 is mapped directly onto a timestamp segment model.
- Summary, timestamps, entities, topics and concepts are extracted in a single
  LLM call.
- CLI and MCP are thin façades; business logic lives in the service layer.
- The wiki update accumulates entity/topic contributions across videos.

## What we take

- The `TranscriptProvider` adapter boundary and JSON3 parser fixtures.
- A single structured LLM call.
- Having CLI and MCP call the same application service.
- Source video + timestamp provenance on entity/topic contributions.

## What should not be taken

- `exists()`-then-insert correctness; that is not a race-safe Postgres
  constraint.
- Freely creating wiki topics/concepts for every new video. We have a taxonomy ID
  allowlist plus proposal review.
- A `_LANG_PREFERENCE` hard-wired to English.
- Fetching the caption URL directly with stdlib `urlopen`; there is no
  host/size/redirect policy.
- The whole scene/vision/vector/wiki stack from day one.

## Can it be used directly?

It can be used as a separate MCP server product, but it does not satisfy our
playlist membership, job, taxonomy and artifact model. It is a source of
architectural patterns rather than a fork/dependency. No code is copied until the
licence file is clarified.

## Verdict

The best single-pass knowledge extraction reference. Its acquisition and storage
implementation is not sufficient for production scale.
