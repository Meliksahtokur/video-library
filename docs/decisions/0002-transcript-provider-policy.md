# ADR-0002: Third-party transcript policy

- Status: **Accepted** — option A (general use of unofficial adapters)
- Date: 2026-07-16

## Context

The official captions API cannot serve as a general transcript download path for
arbitrary third-party videos. Unofficial libraries reach much further, but they
carry upstream-change, blocking/rate-limit, and usage-policy risk.

This ADR was deliberately held at `Proposed` until a 30-video spike produced
measurements. The technical assumptions were:

1. `youtube-transcript-api` and subtitle-only `yt-dlp` are measured on equal terms;
2. the primary/fallback order is not fixed before results exist;
3. the browser companion is a user-triggered recovery path for problem videos;
4. a hosted transcript API enters only as an adapter, and only at a measured
   scale need;
5. ASR is opt-in only;
6. the provider chain starts narrow, behind an allowlist.

## Decision — option A: general use of unofficial adapters

The gate required an explicit choice between:

- **A: general use of unofficial adapters**
- B: official/manual only
- C: hybrid, restricted to an allowlist of playlists/videos

**A is chosen.** The measurement answered "do these adapters work"; it could not
answer "should we use them". That was a risk preference, and it is now recorded:
the project acquires captions through unofficial adapters as its normal path,
without a per-playlist allowlist.

Rationale:

- Option B would discard a spike that passed every frozen threshold and would
  reduce the product to videos whose owners published manual captions — a small
  minority. It answers a risk we have not actually observed.
- Option C's allowlist is bureaucracy without a corresponding safety gain here.
  The allowlist protects against *breadth* of access; the real risk we measured
  is *rate*, and rate is already governed by pacing, the circuit breaker, and
  the primary/fallback order below. An allowlist would slow the operator down
  without slowing the traffic down.
- A is what the measurement supports, and the guards that make it defensible are
  already implemented rather than promised.

### What option A does not license

A is a decision about the default path, not a removal of constraints. The
following remain in force and are **not** reopened by this ADR:

- Cookies, proxies, and tokens never become a silent default. Any use of them is
  a separate, explicit decision, and provider plus risk metadata is persisted per
  fetch (see `docs/security-and-privacy.md`).
- Subtitle-only access. The adapters never download media; the spike verified
  zero media files were produced.
- Pacing and the circuit breaker are not optional. When a provider signals a
  block, the run stops and defers the remainder rather than retrying into a ban.
- ASR remains opt-in (assumption 5); a hosted API remains gated on measured
  scale need (assumption 4). Neither is enabled by choosing A.

Assumption 6 ("the provider chain starts narrow, behind an allowlist") is
**superseded** by this decision. Assumptions 1–5 stand.

## Decision — provider order: API primary, yt-dlp fallback

A controlled single-video measurement:

| Provider | Duration | Requests/video | What it does |
|---|---:|---:|---|
| `youtube-transcript-api` | 1.59 s | ~2 | direct timedtext endpoint |
| `yt-dlp` (harness as it then stood) | 2.6 s | ~4+ | 2 subprocesses × full player extraction |

**`youtube-transcript-api` is primary, `yt-dlp` is fallback.** The deciding
factor is not speed but **ban surface**: yt-dlp fetched the same data with about
twice the requests, because it pulls more than captions require (the full player
response, the format list). Calling both for every video would have doubled
traffic for nothing. The Phase 0B benchmark calls both independently for
comparison; that is not the production rhythm.

Extractor settings fixed for the yt-dlp adapter: `youtube:client=tv` and
`youtube:skip=translated_subs`. `client=tv` was measured and produced output
**byte-identical** to the default client (same event count, same character
count, same timestamps). It is cheap hardening, not a ban-breaker. For the
rationale and the block diagnosis, see `docs/transcript-acquisition.md`.

## Spike result — 30 videos, full run (2026-07-16)

All three frozen thresholds passed; the run was complete (60/60 jobs reached an
adapter, no deferrals, the circuit never opened, no media files were created):

| Provider | Found | Success | Median | p95 |
|---|---:|---:|---:|---:|
| `youtube_transcript_api` | 30/30 | 100% | 1.63 s | 8.91 s |
| `yt_dlp` | 30/30 | 100% | 8.82 s | 10.92 s |

- Combined retrieval ≥90% → **100%, passed**
- One primary candidate ≥80% → **passed**
- p95 <20 s → **passed**
- Timestamp integrity: no inverted timestamps; the truncation guard flagged
  nothing, minimum coverage 99.8% (transcripts span essentially the full video
  duration).

yt-dlp's higher median comes mostly from its own `--sleep-subtitles 5`, not from
network latency; even so the API is ~5× faster at half the request surface. The
primary/fallback order is confirmed by this result.

Report: `research/2026-07-16-transcript-spike-results.md` (identifier-free).

## Consequences

- The Phase 0B exit gate is satisfied: provider order, retry policy, and accepted
  usage risk are all recorded.
- The browser companion (ADR-0004) has no problem subset to recover in this
  fixture — 60/60 succeeded. It stays a recovery path, not a Phase 1 dependency.
- If a block recurs and survives pacing, this ADR is revisited; option C becomes
  the natural fallback rather than a starting position.
