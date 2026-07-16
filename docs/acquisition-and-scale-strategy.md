# Acquisition and Scale Strategy

This document treats playlist/video discovery and transcript acquisition as
separate problems. That a method can list a playlist does not mean it can
download a third-party transcript.

## 1. Discovery options

### YouTube Data API

The most stable metadata path for public/custom playlists. A
`playlistItems.list` call costs 1 quota unit and returns at most 50 items per
page. The default total quota is 10,000 units/day. Public data is read with an
API key, private user data with OAuth.

Sources:

- https://developers.google.com/youtube/v3/docs/playlistItems/list
- https://developers.google.com/youtube/v3/getting-started#quota

Limits:

- `Watch Later` items cannot be read through the API.
- Private playlists require an OAuth setup and token lifecycle.
- The Captions API is a different permission/quota surface than the discovery
  API.

### `yt-dlp --flat-playlist`

Can extract playlist/video IDs and basic metadata without an API key. It can act
as a fallback to the official API adapter. Its advantage is that a single
dependency buys the whole YouTube extractor ecosystem; its risk is that it
depends on undocumented web/Innertube behaviour and upstream changes.

### Browser extension / manual import

The best personal entry point for Watch Later, a private flow, or a single video.
The extension may send only the video ID/URL; if it can also obtain the
transcript, it can deliver the segments in the same request.

## 2. Transcript options

| Method | Automation | Bulk | Strength | Core risk | Suggested role |
|---|---:|---:|---|---|---|
| Official Captions API | high | low | an official contract | download needs video-edit permission, 200 quota | owned videos only |
| `youtube-transcript-api` | high | medium | light, timestamps, manual/auto | undocumented API, IP/block, PO token | direct adapter candidate |
| `yt-dlp` subtitle-only | high | medium | broad extractors, many languages, playlists | heavy dependency, block/PO token | direct adapter candidate/fallback |
| Our own `captionTracks` adapter | high | medium | the smallest control surface | the maintenance burden and fragility are ours | spike/research, not a first choice |
| Browser extension DOM | user-triggered | low | a real browser/UI; can work when token-gated | DOM drift, not unattended | recovery + Add to Library |
| Headless browser | high | low/medium | UI/session behaviour | heavy, selector/cookie fragility | not the main path |
| Hosted transcript API | high | high | the vendor carries the IP/anti-block operation | cost, vendor lock-in, data/policy | optional adapter at 1k–10k |
| Audio + local/cloud ASR | high | high* | covers videos with no captions | media access, cost, duration | explicit opt-in, last resort |

`*` ASR scale is not transcript-fetch scale; audio acquisition and compute are
separate bottlenecks.

Official captions reference:

- `captions.list`: 50 units and OAuth
- `captions.download`: 200 units and permission to edit the video
- https://developers.google.com/youtube/v3/docs/captions/list
- https://developers.google.com/youtube/v3/docs/captions/download

## 3. The direct HTTP reality

`youtube-transcript-api` runs no headless browser. It fetches the watch HTML,
uses the Innertube key/context to request the player data, finds the
`captionTracks` URL and downloads the transcript payload directly. That is fast,
but it is the YouTube web client's undocumented surface.

Writing a similar flow from scratch is possible; in the first release its
maintenance cost means it stays behind an existing adapter. We add our own
adapter only when:

- both libraries fail on the same error surface;
- a meaningful success gain from a different client/context has been measured;
- fixtures and live contract tests can be written.

## 4. `yt-dlp` concurrency, explained

`yt-dlp` can select several subtitle languages in a single run:
`--sub-langs "tr,en.*,de"` or `--sub-langs all`. `--write-subs` and
`--write-auto-subs` control the manual/auto tracks; `--skip-download` prevents
the media file from being downloaded.

That `--concurrent-fragments` defaults to `1` is not a limit on subtitles or on
the number of playlist videos; it is for DASH/HLS media fragments. Within a
single CLI process, high-level video/subtitle work generally stays serial. The
application may add parallelism with a worker pool, but concurrency toward the
YouTube origin is never raised without measurement.

Official option reference: https://github.com/yt-dlp/yt-dlp

## 5. Browser companion design

Instead of a headless bot, a small Manifest V3 extension is proposed:

```text
YouTube watch page
      |
      +--> Add to Library: video_id + canonical URL
      |
      +--> Capture Transcript:
              1. use the player caption data if present
              2. open the transcript panel
              3. scroll/read the virtualized segments
              4. send the timestamp segments to localhost
```

The local service:

- listens on `127.0.0.1` only;
- requires a pairing token;
- enforces an origin allowlist and a size limit;
- accepts no raw cookies;
- feeds the import into the normal `transcript_pending/ready` pipeline.

An open-source example of this pattern: https://github.com/yniijia/SubtideX

## 6. Hosted API vs MCP

MCP is a tool contract, not an access provider. An MCP server can expose
`get_transcript(video_id)`, but behind it there is still a direct adapter, a
hosted API or ASR. MCP solves neither the scale nor the blocking problem.

Hosted transcript services may be evaluated for a one-off or periodic
10,000-video batch. Evaluation criteria:

- manual/auto transcripts and language selection;
- timestamp segments;
- a playlist/batch endpoint;
- async jobs/webhooks;
- rate limit and retry headers;
- an error taxonomy;
- data storage/retention;
- price, and whether failed requests are billed;
- export and the ease of switching vendors.

The `youtube-transcript-api` project lists SerpAPI, TranscriptAPI, Supadata and
DumplingAI as hosted alternatives; none of these has been verified or chosen by
this project yet.

## 6b. Decision — the scale-threshold strategy (2026-07-16, agreed)

The DIY-versus-external-service question was closed as **"first/then"**, not
"either/or":

- **Personal and small jobs (≈30–500 videos, home/residential IP):** the
  `yt-dlp` / `youtube-transcript-api` direct adapters, with bounded sequential
  fetching plus backoff. Tool cost is zero; maintenance is `pip install -U` plus
  adapter tests. The real trigger for a block is not the tool but the IP type:
  datacenter IPs are blocked hard, while a home IP tolerates a measured
  sequential load far better (the Phase 0B spike measures this).
- **Large/client jobs (thousands of videos, from a server, with a deadline):**
  the operation is outsourced, by either of two equivalent routes:
  (a) a **hosted transcript API** plugged in as an adapter behind the
  `TranscriptProvider` protocol (the "Hosted transcript API" row in §2);
  (b) the direct adapters run behind a **paid residential proxy / IP rotation
  service**. What is bought is not cheapness but predictability: the ban risk and
  the anti-block maintenance move to the vendor.
- **No custom scraper is written from scratch.** `yt-dlp` already *is* a
  community-maintained custom scraper (patched for Innertube changes within
  days); running that race alone is a loss of time and money in every scenario.
  Our own `captionTracks` adapter comes up only under the narrow conditions in §3.

Price survey (verified 2026-07; plans change, so check again before ordering):

| Provider | Entry plan | ~1,000-video cost |
|---|---|---|
| TranscriptAPI | $5/mo (1K credits) | ~$1.5–2.5 |
| Supadata | $17/mo (3K), $47/mo (30K) | ~$1.6–5.7 |
| youtube-transcript.io | $9/mo | low; light feature set |
| SearchAPI | $40/mo (~5K searches) | ~$8 — expensive for this job |

The cost reality: on a typical client job (a 500–2,000-video channel), transcript
acquisition costs $1–12 while LLM summarization of the same job costs $30–150.
The transcript layer is **1–5%** of the total. In budget planning the bottleneck
is the LLM side, not acquisition.

Risks: hosted transcript APIs do the same grey-area scraping and can shut down —
which is why the adapter chain is never tied to a single vendor. The legal side
of delivering scraped data to a client is handled in the engagement contract,
independently of the tool.

## 7. The scale plan

### 100 videos

```text
single sync -> single transcript worker -> single enrichment worker
```

- Concurrency 1.
- Local/home IP.
- Cache and idempotency.
- No hosted API.

### 1,000 videos

```text
manifest -> Postgres jobs -> bounded worker pool -> provider budgets
```

- Concurrency 1 as the baseline first; then 2, and at most a measured 3.
- A per-provider circuit breaker.
- Retryable and terminal errors distinguished.
- A browser/manual recovery list for failed videos.
- The LLM queue is independent of the transcript queue.

### 10,000 videos

```text
batch batches
   |
   +--> direct-provider budget
   +--> hosted-provider budget (optional)
   +--> manual/ASR exception queue
   |
checkpoint + metrics + resumable execution
```

- 10,000 videos are never called at once.
- Batches are partitioned per source playlist/channel and per provider.
- Every batch is stoppable, restartable, and produces the same result.
- If the success rate drops, the circuit breaker stops the batch; there is no
  automatic aggressive retry from a new IP/proxy.
- Even with a hosted provider, the transcript hash/provenance is stored in the
  shared model; changing vendors does not break enrichment.
- ASR passes a separate cost/permission gate.

## 8. The selection algorithm

The provider order is not hard-coded:

```text
policy = language + source + scale_tier + last_provider_health

cache hit                         -> return
owned video + official available  -> official
direct provider primary           -> try
classified fallback condition     -> direct provider secondary
interactive recovery allowed      -> browser/manual request
explicit ASR opt-in               -> ASR
otherwise                         -> needs_transcript
```

Provider health is judged over a bounded window with a minimum sample count, not
from the last 5–10 requests. For personal use, an operator-visible suggestion is
preferred over a sudden automatic provider flip.
