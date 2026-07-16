# Transcript Provider Spike Plan

- Status: **Executed** (2026-07-16). The plan is kept as written for the record;
  §9 lists where the executed spike deviated from it and why.
- Time target: 1–2 working days
- Code target: not a production adapter, but a rerunnable measurement harness

## 1. Questions to answer

1. With what success rate can manual and auto transcripts be obtained for
   third-party videos?
2. How do `youtube-transcript-api` and subtitle-only `yt-dlp` differ on the same
   videos?
3. Can `not_found`, a transient block/rate-limit, and an upstream parse change be
   distinguished reliably?
4. Are the language, generated/manual, and segment timestamp metadata preserved?
5. Is personal-library scale sustainable without cookies, a proxy, or
   video/audio download?

## 2. Sample

30 fixed video IDs, stored in `research/fixtures/transcript-sample-v1.json`.
Neither video content nor transcripts are copied into the repository.

The sample covers these properties; some may overlap in the same video:

| Property | Minimum count |
|---|---:|
| Manual caption visible in the UI | 8 |
| Auto caption visible in the UI | 8 |
| Multiple language/translation tracks | 4 |
| Turkish as the main language | 8 |
| English as the main language | 8 |
| Captions disabled or absent | 4 |
| Longer than 60 minutes | 4 |
| Shorter than 5 minutes | 3 |
| Live-stream recording/premiere | 2 |
| A permitted test video owned by the user | 2 if possible |

Each fixture carries its expected result not as ground truth but as a manual
pre-test UI observation: `expected_caption_presence`, `expected_languages`,
`expected_generation_kind`, `observed_at`.

## 3. Experiment conditions

- The same machine and connection.
- No cookies, no proxy, no signed-in user account.
- Video/audio download disabled.
- Each provider is tried independently on every video; one succeeding does not
  skip the other.
- At most two retries per provider; exponential backoff with jitter.
- The engine waits a randomized 4–8 seconds between provider calls (mean 6 s).
  `yt-dlp` adds internal extraction/subtitle sleeps but performs zero retries. A
  429/block opens that provider's circuit while healthy jobs for another provider
  continue; the engine defers the remaining jobs with a `retry_at` and records
  the event.
- The provider version, Python version, date, IP environment type (local/cloud —
  not the IP itself) and a command/config hash are recorded.

## 4. Results to record

Each `(run_id, video_id, provider)` row:

- `status`: `found | not_found | retryable_error | terminal_error`;
- a normalized `error_class` and a short redacted error;
- duration and attempt count;
- language, manual/generated and segment count;
- first/last timestamp, count of empty/inverted segments;
- the normalized transcript hash and character count;
- whether a video/audio file was created;
- a bounded summary of provider-specific metadata;
- the attempted provider list and source metrics;
- a possible transcript-truncation flag, measured against video duration;
- cache status: `hit | miss | negative_hit | fallback`.

Transcript text is never written to the default result report. Comparison is done
via the hash, segment metrics, and at most short redacted fixture samples.

## 5. Proposed entry thresholds

These thresholds must be approved before any result is seen:

- On videos observed to have captions in the UI, the combined retrieval rate of
  the two unofficial providers is at least `90%`.
- The provider chosen as primary reaches at least `80%` retrieval on its own.
- Zero false `found` results in the control group without captions.
- In retrieved transcripts, timestamps are monotonic and at least `99%` of
  segments carry non-empty text.
- On a cold run, p95 per video is under `20 seconds`.
- Unclassifiable/transient errors after two retries do not exceed `10%` of all
  attempts.
- No video/audio media file is created in any test.

Additional contract cases:

- track ranking for manual/auto in the same language;
- rolling VTT overlap dedup;
- the `exp=xpe`/PO-token error class;
- SPA/browser page identity change;
- positive/negative cache TTL;
- comparing browser panel capture against the direct adapter's hash/segments on
  at least 5 problem videos.

If a threshold is missed, the result is not automatically improved by "adding a
few more retries or a proxy"; the scope narrows to official/manual-only or to an
allowlisted hybrid.

## 6. The provider selection score

The primary choice is not fixed in advance. The decision weights:

- retrieval accuracy and error discrimination: `40%`;
- timestamp/language/provenance quality: `25%`;
- latency and retry behaviour: `15%`;
- maintenance surface/dependency weight: `10%`;
- ease of integration with the playlist metadata flow: `10%`.

One provider may be primary and the other only a fallback for specific error
classes. Blindly calling both providers on the same video is not production
behaviour.

## 7. Outputs

- a rerunnable spike CLI;
- fake/fixture tests and classified error mapping;
- a CSV/JSON measurement result containing no raw text;
- a provider comparison report;
- an A/B/C decision proposal for ADR-0002;
- the chosen adapter contract and the production retry budget.

## 8. Out of spike scope

- proxy and cookie solutions;
- audio download/Whisper benchmarks;
- LLM summary quality;
- vector search;
- a continuous scheduler or a UI.

## 9. How the executed spike deviated from this plan

Recorded so the plan is not read as a description of what happened.

- **The sample is narrower than §2.** The v1 fixture is 30 English videos from a
  single channel. There is no video without captions, no Turkish content, and
  nothing over 60 minutes. That was a deliberate trade: the roadmap requires
  measuring block/rate-limit behaviour under a sequential single-channel bulk
  load, and that scenario is the main use case. The cost is that the "captions
  absent" control group of §5 could not be exercised, so the "zero false `found`"
  threshold is untested rather than passed. `transcript-sample-v2` adds these
  classes.
- **Pacing became 4–8 s jittered** rather than a flat 6 s (same mean). §3 above
  is updated to the executed value.
- **Browser panel capture was not compared** (§5's last contract case). The run
  produced no problem subset — 60/60 succeeded — so there were no problem videos
  to compare against. See ADR-0004.
- **Concurrency 2 was not measured.** The gate's purpose was a safe rhythm, and
  raising concurrency is a separate experiment.

Results and the decision: `2026-07-16-transcript-spike-results.md` and ADR-0002.
