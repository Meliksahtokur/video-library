# Measurement Fixtures (Phase 0B)

The transcript spike's measurement set is frozen in `transcript-sample-v1.json`.
Because the manifest is sampled from the user's personal list, it is **not
committed** (gitignored, local only); this directory documents only the schema
and the selection criteria. Spike reports are written without video identities,
by class (success rate, error class, latency distribution).

## Manifest schema

```json
{
  "fixture_version": "transcript-sample-v1",
  "frozen_at": "YYYY-MM-DD",
  "source": { "type": "playlist | channel | link_list", "...": "source identity (local)" },
  "scenario_coverage": { "channel_bulk_sequential": "...", "known_gaps": ["..."] },
  "thresholds_frozen": {
    "combined_retrieval_success": ">=90%",
    "primary_provider_success": ">=80%",
    "p95_latency_per_video": "<20s"
  },
  "videos": [
    {
      "position": 1,
      "youtube_video_id": "...",
      "title": "...",
      "channel": "...",
      "duration": "MM:SS",
      "expected": { "language": "en", "captions": "unverified" }
    }
  ]
}
```

## Properties of the v1 set (identifier-free summary)

- 30 videos, all from **a single channel** — the whole set satisfies the
  "sequential bulk fetch from one channel" scenario the roadmap requires, so
  block/rate-limit behaviour is measured under a 30-video sequential load.
- Language: English; duration range ~16–52 min; publication range ~10 months.
- Known gaps (accepted for v1 and noted in the spike report): no video without
  captions, no Turkish content, no video over 60 minutes, and age-restricted
  status unverified. If needed, `transcript-sample-v2` adds these classes.

## Rules

- The thresholds were frozen **before** the measurement and cannot be changed to
  match the results (changing them requires a new fixture version plus a recorded
  rationale).
- All candidates (`youtube-transcript-api`, subtitle-only `yt-dlp`, and the
  browser companion if used) are measured on the same fixture version, so the
  results stay comparable.
- Adding or removing a video from the manifest bumps the fixture version; once
  the `-v1` file is frozen it does not change.
