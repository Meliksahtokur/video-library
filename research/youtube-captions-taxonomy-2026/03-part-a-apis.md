---
title: "Part A: Hosted Transcript APIs (2026)"
part: A
topic: hosted-apis
tags: [part-a, apis, supadata, transcript-api, pricing]
date: 2026-07-17
---

# Part A: Hosted Transcript APIs (2026)

## A11. Hosted transcript APIs — verified surface, price snapshot, and unknowns

Hosted APIs are explicit acquisition fallbacks, not the default path. This file
records only behavior and prices visible in first-party documentation on
2026-07-17. Prices and vendor claims can change; verify them again before purchase.

## 1. The official YouTube boundary

The official YouTube Data API caption-download method requires OAuth authorization
and permission to edit the video. It therefore does not provide a general method
for downloading captions from arbitrary public videos. [official docs]
(https://developers.google.com/youtube/v3/docs/captions/download)

This explains the market for hosted public-transcript APIs, but it does not reveal
how any vendor implements its service. Do not infer an undocumented endpoint,
proxy architecture, cache policy, or YouTube agreement unless the vendor states it.

## 2. First-party vendor snapshot

### Supadata

Sources: [pricing](https://supadata.ai/pricing) and
[documentation](https://docs.supadata.ai/) [official docs].

| Plan | Included credits/month | Price | Request limit |
|---|---:|---:|---:|
| Free | 100 | $0 | 1/second |
| Basic | 300 | $5 | 10/second |
| Pro | 3,000 | $17 | 10/second |
| Mega | 30,000 | $47 | 50/second |

Verified details:

- one fetched transcript costs one credit;
- generating a missing transcript costs two credits per generated minute, not
  one credit per video;
- paid plans expose batch transcript endpoints;
- Supadata lists JavaScript/Python SDKs, n8n, Make, Zapier, Active Pieces, and MCP.

The earlier research line that listed MCP integration and then said MCP was not
supported was contradictory. The current official documentation lists MCP.

### TranscriptAPI

Source: [product and pricing page](https://transcriptapi.com/) [official docs].

| Billing | Included credits/month | Price | Top-up | Request limit |
|---|---:|---:|---:|---:|
| Monthly | 1,000 | $5/month | $2.50/1,000 | 200 RPM |
| Annual | 1,000 | $54/year ($4.50/month equivalent) | $1.50/1,000 | 300 RPM |

Verified details:

- one successful transcript request costs one credit;
- failed requests do not consume a credit;
- REST API and MCP access are included;
- top-up credits require an active subscription and have documented expiry rules;
- latest-upload RSS and channel-handle resolution are advertised as free.

Performance and volume numbers on the page are vendor claims, not independent
measurements, and are not used to select a provider here.

### Scrapingdog

Sources: [transcript product page](https://www.scrapingdog.com/youtube-transcripts-api/)
and [pricing](https://www.scrapingdog.com/pricing/) [official docs/vendor claim].

| Plan | Request credits | Price | Concurrency |
|---|---:|---:|---:|
| Free | 200 | $0 | 1 |
| Lite | 200,000 | $40/month | 5 |
| Standard | 1,000,000 | $90/month | 50 |

Scrapingdog explicitly says that its transcript product manages proxies and
captchas and returns timestamped segments. That is a vendor description of its
own service, not independent verification. Its pricing page also says that credit
cost varies by API; the reviewed public page does not state how many request
credits one transcript call consumes. A 10,000-transcript cost cannot therefore
be calculated honestly from the published totals alone.

### OutlierKit

Source: [pricing](https://outlierkit.com/app/pricing) [official docs].

OutlierKit is a broader YouTube research product. Its current pricing page lists
Hobby at $199/year for 100 monthly credits, Pro at $299/year for 500 monthly
credits, and Max at $999/year for 2,000 monthly credits. API access starts at Pro.
The same page lists credit costs for research and analysis actions but does not
identify a transcript endpoint or a per-transcript credit cost. It is excluded
from the transcript-cost comparison rather than assigning an invented rate.

## 3. Reproducible 10,000-transcript arithmetic

The arithmetic below assumes an existing transcript costs one credit and excludes
tax, generated-transcript minutes, translation, retries, and videos with no usable
caption.

| Provider/plan | Calculation | Advertised-cost interpretation |
|---|---|---:|
| Supadata Mega | 30,000 included credits | $47 for one month |
| TranscriptAPI monthly | $5 + 9 × $2.50 top-ups | $27.50 for that month |
| TranscriptAPI annual pricing | $4.50 monthly equivalent + 9 × $1.50 top-ups | $18 usage-equivalent month, with $54 annual billing commitment |
| Scrapingdog | Per-transcript credit cost not published on reviewed page | Unknown |
| OutlierKit | Per-transcript product/rate not published on reviewed page | Unknown |

This is a price snapshot, not a reliability result. The lowest arithmetic total
does not establish transcript availability, track-selection quality, timestamp
fidelity, privacy, retention, or operational fit.

## 4. What is verified about implementation

- Scrapingdog explicitly claims a rotating proxy pool and automatic captcha
  handling for its transcript product. [vendor claim]
- The reviewed Supadata and TranscriptAPI pages describe public API behavior but
  do not document their upstream request path. Their mechanism remains unknown.
- No reviewed source proves that every hosted provider uses the same YouTube
  endpoint, the same proxy model, or an official YouTube agreement.
- A hosted API must be treated as a separate provider in provenance. Its output
  and risk metadata cannot be silently labeled as `youtube-transcript-api` or yt-dlp.

## 5. Project decision

Do not choose a hosted provider from price tables alone. If direct adapters remain
blocked or a backlog needs overflow capacity:

1. run an identifier-safe canary against candidate providers;
2. measure success rate, timestamp fidelity, manual-versus-auto track identity,
   latency, and failure semantics;
3. review terms, retention, and deletion behavior;
4. record provider and risk metadata in every acquired transcript;
5. keep the provider explicit and replaceable.

This preserves the repository's transcript-first policy without silently making
an unofficial hosted service the default.

## 6. Remaining uncertainties

1. Vendor pricing, credit accounting, and rate limits can change after this snapshot.
2. Supadata's generated-transcript path is a different acquisition mode from
   caption retrieval and must not be enabled silently.
3. Scrapingdog's public pricing does not expose transcript credit consumption.
4. OutlierKit's reviewed pricing does not establish a transcript product rate.
5. Supadata and TranscriptAPI do not document the upstream mechanism on the pages
   reviewed here.
6. No vendor was live-tested in this research pass; reliability remains unmeasured.
