# Transcript Acquisition Policy

Status: **Decided** (ADR-0002, option A). The spike that this document required
before implementation is complete; §7 records what it measured.

## 1. Why is this the riskiest layer?

Fetching playlist metadata is relatively stable and cheap. Automatically
acquiring captions for third-party videos is affected by video ownership,
subtitle type, language, rate limits, IP/cookie behaviour and upstream changes.
That is why provider success had to be measured before the LLM architecture.

## 2. The adapter chain

1. **Cache/import:** if the same transcript hash was fetched before, there is no
   external call.
2. **Official captions adapter:** the official path for videos within our
   authorization and ownership scope. It is not assumed to work for general
   third-party videos.
3. **Direct adapter A/B:** measured in the spike under identical conditions and
   now fixed — **A = `youtube-transcript-api`, B = subtitle-only `yt-dlp`**
   (ADR-0002; the deciding factor was ban surface, not speed).
4. **Browser/manual import:** user-triggered transcript-panel capture/import for
   token-gated or private user flows. Deferred; see ADR-0004.
5. **Hosted transcript adapter:** optional, and only at 1,000–10,000-video scale
   with a measured operational need. Scale-threshold decision (2026-07-16):
   personal/small jobs use the direct adapters, large/client jobs use a hosted
   API or a paid residential proxy — see
   [acquisition-and-scale-strategy.md §6b](acquisition-and-scale-strategy.md).
6. **Opt-in ASR:** if there are no captions, the video becomes
   `needs_transcript`. Downloading audio and running Whisper-style ASR is not an
   automatic default, because of cost and legal/operational risk.

A provider's "not found" result is never treated the same as a transient
network/rate-limit/parse error. The chain advances only on classified results.

## 3. The provider protocol

```python
class TranscriptProvider(Protocol):
    async def fetch(
        self,
        video_id: str,
        preferred_languages: list[str],
    ) -> TranscriptResult: ...
```

`TranscriptResult` carries at least:

- `status`: `found | not_found | retryable_error | terminal_error`
- `provider`
- `language`, and the source language where possible
- `is_generated`
- `segments[]`: `start_ms`, `duration_ms`, `text`
- `retrieved_at`
- `provider_metadata` (redacted and size-bounded)
- `transcript_hash`, over the normalized text

Rather than leaking adapter exceptions outward, they are mapped to a shared error
taxonomy: `rate_limited`, `blocked`, `auth_required`, `not_available`,
`parse_changed`, `network`, `unknown`.

## 4. Safe defaults

- Cookie/proxy use is not an MVP default.
- A user account's cookie is never silently wired into a central service.
- The browser companion sends no cookie or credential; only IDs/segments.
- Video/audio download happens only with an explicit opt-in.
- Raw provider responses are not logged without bound.
- Exponential backoff with jitter and a per-provider circuit breaker apply.
- No parallel provider calls against the same video; the job lease creates a
  single owner.
- The terms-of-use and access-policy decision is recorded before deploy.

## 5. The 30-video spike

The representative set was chosen deliberately:

- manual and auto transcripts;
- Turkish, English and multilingual;
- transcripts disabled/absent;
- short, long, and a live-stream recording;
- varying age and popularity;
- owned and third-party videos where possible.

Each video was tried independently against `youtube-transcript-api` and
subtitle-only `yt-dlp`. Measurements:

- success and correct `not_found` rate;
- language and manual/auto accuracy;
- segment/timestamp integrity;
- median/p95 duration;
- success after retry;
- request count and rate-limit/block signals;
- normalized text equivalence;
- upstream error class.

### Entry criteria

The unofficial path could enter the MVP only if:

- an accepted success threshold on the sample set is documented;
- `not_found` is distinguishable from a transient error;
- rate-limit behaviour is manageable with bounded retry;
- a timestamped transcript can be obtained without downloading the video;
- the usage risk is explicitly accepted by the user.

The numeric thresholds were frozen in `research/transcript-spike-plan.md` before
the spike started, and the target was not moved after the results came in. All
criteria were met; see ADR-0002.

## 6. Decision options

- **A — Accept unofficial:** the two direct adapters in the measured order;
  browser recovery and ASR opt-in.
- **B — Official/manual only:** owned videos and manual transcript import; no
  third-party automation.
- **C — Hybrid allowlist:** unofficial adapters only on explicitly chosen
  playlist/video sources.

The original default recommendation was **C**, widening to **A** if usage proved
satisfactory. **Decided (2026-07-16): A**, directly. Option C's allowlist bounds
the *breadth* of access, but the risk the spike actually measured is *rate*, and
rate is already governed by pacing, the circuit breaker and the provider order.
The allowlist would have slowed the operator without slowing the traffic. See
ADR-0002 for the full rationale and for what A does not license.

For the detailed options and the 100/1,000/10,000 scale policy, refer to
[acquisition-and-scale-strategy.md](acquisition-and-scale-strategy.md).

## 7. The block incident and its verified diagnosis (2026-07-16)

The first spike run was blocked after 18 successful transcripts; yt-dlp took a
429 on its first call from the same IP. The diagnosis was closed **by
measurement**.

**Finding: this was not a persistent fingerprint/BotGuard detection.** The same
day, with no code change at all, the default web client worked again
(`youtube-transcript-api`: 884 segments / 1.59 s; `yt-dlp`: json3 / 2.6 s). Had
the fingerprint diagnosis been right, the default client would have stayed
broken. What actually happened was a **time-based rate/guest-session soft block**
that lifted on its own. The deciding variables were the IP and the **rhythm**.

This means the common claim that "BotGuard/PoW makes the IP irrelevant" does not
hold for this case. A PO token is a separate risk, classified separately as
`PoTokenRequired`/403; it is never conflated with an IP 429.

Our own behaviour triggered the block:

- 30 videos × 2 providers = 60 jobs, with both providers called for every video;
- yt-dlp opened 2 subprocesses per job (manual first, then auto), each doing a
  full player extraction;
- the nominal "one request every 6 seconds" model amounted to roughly 4× that
  HTTP traffic in the field, because the 6 seconds sat *between jobs*, not
  *between requests*.

There was **no concurrency** in the harness; the "everything ran at once"
appearance was a false counter that, once the cooldown was exhausted, marked the
remaining jobs complete without ever calling the adapter.

The measures taken: a single call per provider (API primary / yt-dlp fallback), a
single subprocess in yt-dlp, `client=tv` + `skip=translated_subs`, one
long-lived session per batch, jitter instead of a fixed interval, and a
checkpoint plus `retry_at` instead of an in-process cooldown.

### Measured extractor settings

`--extractor-args "youtube:client=tv"` produced output **byte-identical** to the
default client (1767 events, 33,632 characters, the same timestamps). It is not a
ban-breaker; it was enabled permanently as cheap hardening, because it narrows
the JS challenge surface. `client=android` was not tried: the current PO-token
matrix requires a token for it, so `tv` is the cleaner choice.

Known fragility warnings (not blocking today): yt-dlp reports "no supported
JavaScript runtime (deno)" and "no impersonate target". Installing `deno` and
`curl_cffi` is cheap forward insurance; they are the first levers to reach for if
the block returns.
