# Phase 0B Transcript Spike Result

- Run time: 2026-07-16T19:55:07+00:00 — 2026-07-16T20:03:04+00:00
- Fixture: transcript-sample-v1; 30 videos
- Conditions: local network, no cookies/proxy, concurrency 1, subtitles only
- The raw measurement is not public; this report contains no video or playlist ID and no transcript text.

## Result summary

| Provider | Attempted | Deferred | Found / fixture | Success | Median s | p95 s | Circuit opened | Media |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| youtube_transcript_api | 30 | 0 | 30 / 30 | 100.0% | 1.63 | 8.91 | no | 0 |
| yt_dlp | 30 | 0 | 30 / 30 | 100.0% | 8.82 | 10.92 | no | 0 |

## Frozen threshold evaluation

- Combined retrieval ≥90%: **passed** (100.0%)
- One primary candidate ≥80%: **passed**
- Provider p95 <20 s/video: **passed**
- No media file created in attempted calls: **passed**

## Errors and integrity

### youtube_transcript_api

- Error classes: none
- Languages: en: 30
- Track type: generated: 30
- Results with reverse timestamps: 0; minimum non-empty segment ratio: 100.00%
- Truncation guard: 0 result(s) below 50% of video duration; minimum coverage 99.8%

### yt_dlp

- Error classes: none
- Languages: en: 30
- Track type: generated: 30
- Results with reverse timestamps: 0; minimum non-empty segment ratio: 98.77%
- Truncation guard: 0 result(s) below 50% of video duration; minimum coverage 99.8%

## Decision status

The run is complete: every fixture job reached the adapter and none was deferred. Frozen thresholds all passed.

This measures retrieval only. It does not by itself decide the A/B/C access-policy question, which remains the user's explicit choice (see ADR-0002).
