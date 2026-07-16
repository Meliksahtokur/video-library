# youtube-transcript-api

- URL: https://github.com/jdepoix/youtube-transcript-api
- Branch/HEAD: `master` / `72d79711ec4db95262660029b4d63298b0820502`
- Reviewed commit date: 2026-05-13
- Licence: MIT (`LICENSE` present)
- Stack: Python library/CLI, requests
- GitNexus: 381 nodes, 679 edges, 22 clusters, 9 flows
- Approximate test files: 21; 1 CI workflow

## The actual fetch flow

```text
YouTubeTranscriptApi.list/fetch
    -> GET the watch HTML
    -> INNERTUBE_API_KEY from the HTML
    -> POST youtubei/v1/player
    -> the captionTracks list
    -> GET the chosen baseUrl
    -> XML parse -> FetchedTranscriptSnippet
```

Evidence:

- `youtube_transcript_api/_api.py::YouTubeTranscriptApi`
- `_transcripts.py::TranscriptListFetcher._fetch_captions_json`
- `_transcripts.py::Transcript.fetch`
- `_transcripts.py::_TranscriptParser`
- `_errors.py`
- `proxies.py`

## Strengths

- A narrow, direct attack on the transcript problem.
- Manual/generated distinction and language preference.
- A timestamp + duration segment model.
- Translation track support.
- A rich exception taxonomy for disabled, unavailable, blocked, rate-limit, age
  restriction, PO token and parse errors.
- HTTP session/proxy dependency injection.
- No headless browser and no official API key required.

## Limits

- Bound to the undocumented YouTube web-client API.
- Block risk on cloud IPs and at high request volume.
- `PoTokenRequired` on `&exp=xpe` caption URLs.
- Per the README, cookie authentication is temporarily non-functional.
- No playlist/channel discovery.
- Its internal retry is mostly aimed at the proxy config/block scenario;
  application policy is still required.

## The direct-use decision

Yes: it should be used as a pinned dependency behind a narrow adapter. Domain
code never carries the library's exceptions directly; it maps them onto the
shared error taxonomy.

The adapter must add:

- timeout and response-size policy;
- provider/version and attempt metrics;
- language/manual-auto selection config;
- a normalized hash;
- a circuit breaker;
- live contract tests under a separate marker.

## Note on 10,000 videos

That the library's CLI accepts several video IDs does not amount to batch
storage/queueing. Concurrency and checkpointing must live in our Postgres job
layer. On a local/home IP, use concurrency `1` first, then a measured `2`; if the
block rate rises, apply a circuit breaker rather than aggressive retry.

## Verdict

The first direct provider candidate; the spike will make it primary or secondary.

> **Executed note (2026-07-16):** it became **primary**. Over the 30-video
> fixture it reached 30/30 at a median of 1.63 s, at roughly half the request
> surface of yt-dlp (~2 requests per video versus ~4+). The deciding factor was
> ban surface, not speed. Version in use: `1.2.4`, whose contract is
> instance-based `.fetch()`, not the pre-1.0 static `get_transcript`. See
> ADR-0002.
