# Phase 0B Transcript Spike Result

- Run time: 2026-07-16T13:09:49+00:00 — 2026-07-16T13:11:43+00:00
- Fixture: transcript-sample-v1; 30 videos
- Conditions: local network, no cookies/proxy, concurrency 1, subtitles only
- The raw measurement is not public; this report contains no video or playlist ID and no transcript text.

## Result summary

| Provider | Attempted | Found / fixture | Success | Median s | p95 s | Cooldown opened | Media |
|---|---:|---:|---:|---:|---:|---|---:|
| youtube_transcript_api | 19 | 18 / 30 | 60.0% | 3.08 | 11.21 | yes | 0 |
| yt_dlp | 1 | 0 / 30 | 0.0% | 21.71 | 21.71 | yes | 0 |

## Frozen threshold evaluation

- Combined retrieval ≥90%: **not evaluated (run incomplete)** (60.0%)
- One primary candidate ≥80%: **not evaluated (run incomplete)**
- Provider p95 <20 s/video: **not evaluated (run incomplete)**
- No media file created in attempted calls: **passed**

## Errors and integrity

### youtube_transcript_api

- Error classes: blocked: 1
- Languages: en: 18
- Track type: generated: 18
- Results with reverse timestamps: 0; minimum non-empty segment ratio: 100.00%

### yt_dlp

- Error classes: rate_limited: 1
- Languages: none
- Track type: none
- Results with reverse timestamps: 0; minimum non-empty segment ratio: -

## Decision status

An incomplete run is insufficient evidence for provider selection or the A/B/C access-policy decision. Provider order, retry budget, and unofficial-access policy remain unchanged until the user decides.
