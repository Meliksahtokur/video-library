# ADR-0015: Transcript circuit breaker proportionality

- Status: **Accepted**
- Date: 2026-07-20

## Context

On 2026-07-20 a single `HTTP 429` from the `yt_dlp` fallback deferred the
entire transcript queue for six hours. The same video fetched cleanly nine
minutes later through `youtube_transcript_api` (983 segments, 1.28 s) — the
six-hour freeze was answering a condition that no longer existed. The goal
file `docs/goals/2026-07-20-transcript-breaker-proportionality.md` records the
incident.

The breaker (`worker.py`) collapsed two error classes into one policy:

```python
BLOCKING_ERRORS = frozenset({ErrorClass.BLOCKED, ErrorClass.RATE_LIMITED})
...
storage.defer(job.id, retry_in=BLOCK_COOLDOWN, ...)        # hours
also_deferred = storage.defer_queue(job_type=..., retry_in=BLOCK_COOLDOWN, ...)
```

`adapters/errors.py` already states the principle this goal enforces:

> `not_available` will not become available by asking again, while
> `rate_limited` will — so collapsing them into "it failed" is what turns a
> soft block into a ban.

The adapter layer honoured that. The breaker then re-collapsed the two.

Three problems in the worker, all in our own code:

1. A single 429 froze the whole queue for hours with no retry and no re-probe.
2. The `youtube-transcript-api` path had no HTTP timeout, so a stalled socket
   held the only queue slot for over seven minutes on the same day.
3. The `error_summary` `"yt_dlp: yt_dlp"` carried no evidence — the same word
   as the provider name, so the `jobs` table could not tell an HTTP 429
   apart from a parse change without re-running the call.

## Decision — two policies, not one

`BLOCKING_ERRORS` stays a single set, because the *chain* still has to stop
when either class arrives. The *policy* applied to each class is now
distinct:

| ErrorClass | Per-job defer | Queue move | Run stop | Trigger |
|---|---|---|---|---|
| `BLOCKED` | hours | yes | yes | one occurrence |
| `RATE_LIMITED` | minutes | no | no | one occurrence |
| `RATE_LIMITED` | hours | yes | yes | 3rd in the same run |

The two policies share a single helper (`_handle_blocking_outcome`) so the
three breaker sites — transcript, metadata, source-sync — cannot drift. The
metadata and source-sync paths do not probe; only the transcript worker has
the probe-driven reopen below. The metadata provider is a different network
surface and a probe is not justified for it.

## Decision — durations and thresholds

Every number is observable from the worker report and the `jobs` table.

| Constant | Value | Status | Reason |
|---|---|---|---|
| `RATE_LIMIT_BACKOFF` | 5 minutes | deliberate starting value | today a 429 cleared in 9 min; 5 min lets a single job re-probe fast without parking the queue |
| `RATE_LIMIT_REPEATED_ESCALATION` | 3 occurrences within `RATE_LIMIT_ESCALATION_WINDOW` | deliberate starting value | one 429 is a pacing signal; a run of three is closer to a ban surface and warrants hours-scale defer |
| `RATE_LIMIT_ESCALATION_WINDOW` | 15 minutes | deliberate starting value | long enough that a daemon tick accumulates across a few minutes, short enough that one 429 per hour never escalates |
| `BLOCK_COOLDOWN` | 6 hours | unchanged | still measured excessive for 429; still the right answer for a real block |
| `TRANSCRIPT_HTTP_TIMEOUT_SECONDS` | `(5.0, 30.0)` | deliberate starting value | connect generous, read well under the 15-minute job lease; revisitable on the next incident |

None of these is a guess in the sense the goal rules out: each is a
deliberate starting value with a reason it is safe, observable so the next
incident can correct it from a number, and recorded here so a future
operator does not have to re-derive the why.

## 2026-07-20 follow-up — counter location, probe reach, diagnostic leak

The first three bullets of the goal file above were answered, and 250
tests passed. The follow-up goal
`docs/goals/2026-07-20-breaker-followup-escalation-reachability.md` caught
three production defects the original round had not tested for. The
original ADR above is now known to be partially false; this section
records the corrections.

### Counter lives in `jobs`, not in `_RateLimitState`

The original ADR claimed "every number is observable from the worker
report". The escalation count was not. The `count` field on
`_RateLimitState` lived one `run_transcript_worker` call long. The
daemon calls that function with `max_jobs=DAEMON_JOBS_PER_QUEUE = 1`,
so the counter died between ticks and the threshold of 3 was
mathematically unreachable in production.

The fix is `storage.recent_rate_limit_count(RATE_LIMIT_ESCALATION_WINDOW)`,
a SELECT over the `jobs` table:

```sql
SELECT count(*) FROM jobs
 WHERE error_class = 'rate_limited'
   AND state = 'deferred'
   AND updated_at >= now() - %s::interval
```

This survives a daemon tick, a process restart, and an operator who
reads the `jobs` table during an incident. `_RateLimitState` is now a
single boolean — `escalated` — kept in memory only because two
escalations within one run is a logic error, not a rate-limit signal.

### The probe reached the daemon and the CLI, both

The original ADR claimed "the worker does **one** cheap request
through the primary provider". Two reachability defects hid this:

1. The daemon's call shape (`max_jobs=1`) prevented the counter from
   crossing the threshold, so the probe never fired. Fix: DB-backed
   count, see above.
2. The CLI subcommand `worker` (one-shot, run by an operator) did not
   pass `probe_video_id` to `run_transcript_worker` at all. The daemon
   had the wiring; the CLI did not. Fix: a shared helper
   `_load_probe_video_id(storage, queue=...)` that both the daemon
   tick and the CLI call, with a wrapper `_safe_load_probe_video_id`
   that logs settings-read failures distinctly.

The probe fires exactly once per escalation, and only `result.status
is TranscriptStatus.FOUND` counts as success. The original
`result.error_class not in BLOCKING_ERRORS` was looser than the real
signal: a `NOT_FOUND` (which `classify()` returns as `UNKNOWN` after
the matched-signal path misses) would have been counted as "wall
gone", letting a sustained ban hide behind a benign failure. Strict
`FOUND` is the only honest signal.

### The diagnostic is a whitelist, not a sanitiser

The original ADR claimed "URL, video-id, path, and bytes-repr
fragments are stripped; the result is hard bounded to 200 characters".
The sanitiser only matched the `?v=<id>` URL form. yt-dlp's normal
output is bare IDs in `[youtube] <id>:` form, which the regex did not
cover. The goal's test list explicitly named this:

> the bare 11-char `dQw4w9WgXcQ` survived in the `error_summary`
> because the previous regex only matched `?v=<id>`

A stronger regex would have closed this one shape. The next shape
yt-dlp prints will find another hole. The fix is not a stronger
sanitiser, it is to stop echoing raw text at all in the UNKNOWN path.

The new `diagnostic_for` is a whitelist emission:

- matched-signal path: `class + ":" + signal_token` (e.g.
  `"rate_limited:429"`). The signal token is a short string from
  `_SIGNALS`, not raw upstream text.
- UNKNOWN path: `class + ":" + recognised_exception_name` when the
  message contains a name from a small whitelist (`TimeoutError`,
  `JSONDecodeError`, etc.); otherwise just `class`. No raw text echo.

The defence-in-depth helper `_strip_id_shapes` is kept, but only the
matched-signal path consumes its output (and that path never appends
extra context today). The UNKNOWN path's safety no longer depends on
the sanitiser.

### A broken settings read is visible, not silent

The original round's daemon tick had a single `try/except Exception`
around the settings read, swallowing any failure into an empty string.
A broken read and a deliberately unset probe were indistinguishable
from journald. The follow-up narrows the catch to `psycopg.Error` and
emits:

```
worker event=rate_limit_probe_settings_read_failed queue=transcript error=OperationalError: connection lost
```

A deliberately unset probe remains silent.

## 2026-07-20 follow-up #2 — counter self-amplification

The previous round's `recent_rate_limit_count` matched the
breaker's own output. The fix moved the count into `jobs` so it
survives a daemon tick, but `defer_queue` set
`state='deferred', error_class='rate_limited', updated_at=now()` —
the same stamp `_defer_with_evidence` writes. The counter therefore
read the breaker's blast radius and pinned the count at the queue
size for the full 15-minute window. Every subsequent 429 saw the
breaker's own output and re-escalated, so the system still reached
the exact behaviour of the 2026-07-20 incident — a six-hour freeze
of untouched jobs — it just needed three 429s to get there the first
time and one thereafter.

This is the same failure pattern recorded in
`feedback-dont-destroy-your-own-measurement`: the actor's own action
contaminates the signal it later reads. The follow-up goal
`docs/goals/2026-07-20-breaker-counter-self-amplification.md`
records the fix.

### Counting rule — error_summary IS NOT NULL is the marker

The counter matches three predicates now, not one:

```sql
SELECT count(*) FROM jobs
 WHERE error_class = 'rate_limited'
   AND state = 'deferred'
   AND error_summary IS NOT NULL
   AND job_type = %s
   AND updated_at >= now() - %s::interval
```

`error_summary IS NOT NULL` is the marker that separates "a job hit
a 429" from "the breaker parked this job":

- `_defer_with_evidence` always passes a summary. A minutes-only
  per-job defer writes a row the counter sees.
- `_defer_bulk` writes `error_summary = NULL`. The breaker's own
  action on the current job is not evidence of a fresh 429.
- `defer_queue` does not write `error_summary`. Bulk collateral
  has always been NULL and the counter now excludes it.

The invariant: opening the circuit must not increase the count that
decides whether to open the circuit. The original `defer_queue`
write set every column the counter matched, and the counter read
its own output. The new marker keys on a column the breaker's
collateral paths do not touch.

### Escalation path uses `_defer_bulk`, not `_defer_with_evidence`

`_open_blocking_circuit` and the `rate_state.escalated` branch in
`_handle_blocking_outcome` use `_defer_bulk` for the per-job defer,
so the row's `error_summary` is NULL and the counter does not see
it. `_defer_with_evidence` is reserved for two cases:

- a minutes-only per-job defer on the RATE_LIMITED path (the row
  represents a real 429 that the breaker chose to absorb for
  minutes, not a parked job);
- a BLOCKED-class per-job defer (the counter only matches
  `error_class = 'rate_limited'`, so a BLOCKED row cannot feed the
  counter regardless of `error_summary`).

The four breaker sites still share `_handle_blocking_outcome` and
`_open_blocking_circuit`; the helpers `_defer_with_evidence` and
`_defer_bulk` are the only split.

### Queue scoping — three independent counters

The three queues share an origin IP but are different network
surfaces. `recent_rate_limit_count` takes `job_type` and the worker
passes `job.job_type`. A 429 on one queue does not push another over
its threshold. The metadata and source-sync paths do not probe
(their surfaces are different), and a 429 on the source-sync
discovery provider does not move the transcript count.

### Recovery path — the cooldown still has a future

With the counter fixed, the post-cooldown path actually works. The
goal's `test_post_cooldown_single_429_gets_minutes_not_instant_freeze`
exercises it: open the breaker with three daemon-shaped runs,
expire the cooldown, run one more 429, observe minutes-scale
defer. The previous round's self-amplification bug pinned the count
at 8 and broke this exact path. The fix is not in the cooldown
itself — `BLOCK_COOLDOWN = 6h` and `RATE_LIMIT_BACKOFF = 5min` are
unchanged. The fix is that the counter no longer reads the
breaker's own output, so the next 429 sees `count = 0` (or `1`,
whichever the real evidence supports) and the minutes-only path
is reachable again.

### What this fix did not change

- The durations and thresholds are unchanged: 5-minute backoff,
  15-minute window, 3-occurrence threshold, 6-hour BLOCKED
  cooldown, `(5.0, 30.0)` HTTP timeout. The follow-up goal did not
  ask for new measurements and we did not invent any.
- The probe stays opt-in. Empty `transcript.rate_limit_probe_video_id`
  means no probe and the worker escalates straight to BLOCKED.
- The diagnostic shape is unchanged. The diagnostic is a whitelist
  emission; the new bulk defer does not write a summary, but the
  minutes-only per-job defer does.
- The four breaker sites still share `_handle_blocking_outcome`.
  They cannot drift in their counting rules.

## Decision — probe-driven reopen

When the escalation threshold is crossed, the worker does **one** cheap
request through the primary provider (`YouTubeTranscriptApiProvider`),
instead of trusting a constant. The probe:

- uses the primary, not the fallback (cheaper, ~2 requests vs yt-dlp's ~4+);
- does not retry, does not pace, and does not move the queue;
- fires at most once per run, only when escalation is reached;
- reads its `video_id` from `app_settings` key
  `transcript.rate_limit_probe_video_id`; empty / unset means no probe —
  the worker escalates straight to the BLOCKED policy. This opt-in is
  deliberate: probe traffic is still traffic, and the operator must decide
  the probe is safe for this origin;
- emits `worker event=rate_limit_probe_succeeded` / `rate_limit_probe_failed`
  so the next incident can read the decision from journald or the admin SSE.

The 2026-07-20 incident is exactly what the probe fixes: a wall that was
already gone, and nothing checked.

## Decision — HTTP timeout on the transcript API path

`youtube-transcript-api` 1.2.4 accepts an `http_client: requests.Session`
parameter. Bare `requests.Session` has no default timeout — `timeout` is a
per-call argument. Subclassing with `request()` overridden via
`kwargs.setdefault("timeout", ...)` injects the default while letting an
explicit per-call timeout still win (probes, manual retries).

`build_api()` now constructs `YouTubeTranscriptApi(http_client=_TimeoutSession())`.
The session is built once per batch — a fresh session per video discards
guest-session continuity and looks like a brand-new anonymous client on
every request, which is what got the origin blocked in the first place
(`adapters/youtube_api.py:34-43` original docstring).

A timeout already maps to `ErrorClass.NETWORK` (the `"timed out"` /
`"timeout"` tokens in `adapters/errors.py:53-55`), and `NETWORK` does not
trip the breaker. The existing retry budget on `RETRYABLE_ERROR` handles
the post-timeout case. Net effect: a stalled socket stops holding the only
queue slot.

## Decision — diagnostic that survives at a glance

`yt_dlp.py:182` used to pass the literal `"yt_dlp"` as the `error_summary`.
`adapters/errors.py` now exposes a sibling helper:

```python
diagnostic_for(message: str, error_class: ErrorClass) -> str
```

The diagnostic prefers the matched signal token (e.g. `"429"`,
`"ipblocked"`, `"timed out"`) so the reason survives at a glance, and
falls back to a sanitised tail when `classify()` returned `UNKNOWN`. URL,
video-id, path, and bytes-repr fragments are stripped; the result is hard
bounded to 200 characters. The same `request_diagnostic()` discipline
already in `youtube_api.py:27-31` is now applied to the yt-dlp fallback.

The worker still prefixes the provider name (`"yt_dlp: rate_limited:429"`)
so an operator can tell the two providers apart from a row alone.

## Why not a headless browser

The block is IP-based (memory `project-youtube-block-diagnosis`, research
`2026-07-17-youtube-acquisition-at-scale.md`). A browser changes
fingerprint, not IP. Adding a headless browser would not address the
mechanism, and it would add a dependency, runtime cost, and a fingerprint
surface to maintain. The probe above is what checks the wall now.

## Consequences

- A single `RATE_LIMITED` is no longer hours-scale, so a transient 429
  does not park the rest of the queue.
- A real `BLOCKED` keeps its hours-scale, whole-queue behaviour — the
  regression guard at `test_a_block_defers_the_job_and_stops_the_run`
  pins it.
- A stalled HTTP request is no longer indistinguishable from a block.
- The `error_summary` column in `jobs` is now diagnostic, not a label.
- The probe requires operator opt-in; an unset
  `transcript.rate_limit_probe_video_id` keeps the previous escalation
  behaviour.
- The metadata and source-sync workers inherit the BLOCKED / RATE_LIMITED
  split but do not probe (different network surfaces).

## References

- Goal: `docs/goals/2026-07-20-transcript-breaker-proportionality.md`
- Plan: `.hermes/plans/2026-07-20-transcript-breaker-proportionality.md`
- ADR-0002: provider order, request-volume rationale
- ADR-0006: core / tool boundary
- `research/2026-07-17-youtube-acquisition-at-scale.md`
- `adapters/errors.py:1-7` — the principle this ADR enforces
