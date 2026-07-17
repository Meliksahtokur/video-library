# jaye773/youtube-summarizer

- URL: https://github.com/jaye773/youtube-summarizer
- Branch/HEAD: `main` / `c6d03031004c3431a8911dcaae9ae232285d7f5b`
- Reviewed commit date: 2026-02-15
- Licence: no licence found at the repo root
- Stack: Python/Flask, YouTube Data API, youtube-transcript-api, thread workers
- GitNexus: 2,632 nodes, 4,944 edges, 107 clusters, 107 flows
- Approximate test files: 39; 1 CI workflow

## The actual flow

```text
playlist URL
    -> YouTube Data API playlistItems.list(maxResults=50)
    -> metadata for each video
    -> youtube-transcript-api get_transcript
    -> LLM summary
    -> JSON summary cache
    -> SSE progress
```

Source evidence:

- `youtube_helpers.py::get_videos_from_playlist`
- `youtube_helpers.py::get_video_details`
- `youtube_helpers.py::get_transcript`
- `app.py::_process_playlist_url`
- `worker_manager.py::WorkerThread`
- `job_models.py::ProcessingJob`
- `cache.py`

## Strengths

- Playlist pagination and metadata batching in groups of 50.
- Isolating private/deleted videos within the playlist loop.
- Separating video, playlist and batch jobs.
- Progress/SSE and per-playlist user feedback.
- Distinguishing timeout/5xx retry from non-retryable 403/404.
- Tests for fallback and worker scenarios.

## Critical gaps

- Bound to the old `youtube-transcript-api==1.1.0` API contract.
- The transcript is joined into plain text, losing timestamp/manual-auto
  provenance.
- The cache key/usage is inconsistent across code paths; there is no transcript
  hash and no prompt version.
- A JSON file cache is unsuitable for concurrent workers and 10,000 videos.
- Thread/job state is not durable; there is no reliable resume after a process
  restart.
- The playlist loop is serial in the source.
- No licence; it must be treated as not copyable or redistributable.

## What we take

Not code, but these acceptance/test ideas:

- playlist pagination;
- partial success with private/deleted videos;
- progress events;
- the video/playlist/batch distinction;
- batch-fetching metadata with 50 IDs.

## Verdict

A playlist UX and error scenario reference. No direct use or code reuse, because
of the licence and the persistence design.
