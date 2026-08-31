# Goal: Make the transcript circuit breaker proportionate, and stop losing the evidence

Repository: `/home/melik/video-library`
Base branch: `agent/control-panel` (currently at `12d8e06`)
Implement directly in this worktree. `docs/goals/` is untracked scratch and must
stay out of any implementation commit.

## Objective

The transcript pipeline stalls for hours on conditions that clear in seconds.
Three defects, all in our own code, none requiring a new dependency, a browser,
cookies, or an account:

1. A single transient HTTP 429 freezes the **entire** transcript queue for six
   hours, with no retry and no re-probe.
2. The `youtube-transcript-api` path has **no HTTP timeout**, so a stalled
   connection holds the only queue slot until the 15-minute lease expires.
3. The failure that trips the breaker records `"yt_dlp: yt_dlp"` as its summary,
   destroying the evidence needed to tell these cases apart.

Fix the disproportion, not the strictness. A real sustained block does exist and
the breaker must still handle it.

## Measured evidence from the 2026-07-20 incident

Do not re-derive this; it cost a live diagnosis. Facts, with how they were
obtained:

- Job 155 (`fetch_transcript`) failed at 12:38 with `error_class=rate_limited`,
  `error_summary="yt_dlp: yt_dlp"`. The provider chain was
  `youtube_transcript_api,yt_dlp`; the 429 came from the **yt_dlp fallback**.
- The breaker then deferred eight further jobs by six hours **with
  `attempt = 0`** — the adapter was never called for them, and job 155 itself
  never retried.
- Nine minutes later the **same video** fetched cleanly through
  `youtube_transcript_api`, bypassing our code: **983 segments in 1.28 s**. The
  IP was not blocked. The six-hour freeze was answering a condition that no
  longer existed.
- After the queue was released manually, job 155 hung on an open HTTPS socket to
  Google (`WCHAN=wait_woken`, `ESTAB`, `Send-Q 754`) for over seven minutes.
  There is no timer that explains this: the only sleep in `worker.py` is
  `PACING_MIN/MAX_SECONDS` (4–8 s), and `BLOCK_COOLDOWN` defers a job rather than
  blocking the process. It was a network stall with no timeout.

Prior research (`research/2026-07-17-youtube-acquisition-at-scale.md`, memory
`project-youtube-block-diagnosis`) established, and today's measurement is
consistent with:

- The block is **IP-based**. A headless browser changes fingerprint, not IP, so
  it is expensive and does not address the mechanism. **Do not add one.**
- The official API is closed for this purpose: `captions.download` still
  requires OAuth **as the video owner**. Not a quota problem.
- `BLOCK_COOLDOWN = 6 hours` was never a measurement. It was a guess, once
  measured **insufficient** (2026-07-17) and now measured **excessive**. Replace
  the guess with a probe; do not substitute a different guess.
- yt_dlp costs ~4+ requests per video against `youtube_transcript_api`'s ~2–3,
  and it is the heavier provider that drew the 429. A 429 from the fallback does
  not prove the primary is blocked — that was directly disproved today.

## Non-negotiable behavior

1. **A sustained block still stops the run.** `ErrorClass.BLOCKED` (BotGuard,
   `IpBlocked`, `RequestBlocked`, "sign in to confirm") keeps hours-scale
   backoff and still moves the whole queue. Do not weaken it.
2. **A 429 is a pacing signal, not a ban.** `ErrorClass.RATE_LIMITED` gets
   minutes-scale backoff and must escalate only on repetition, never on a single
   occurrence.
3. **No new request volume.** The fix must not add concurrency, parallelism, or
   retry storms. Any added retry has to be bounded and jittered, and the
   existing `PACING_MIN/MAX_SECONDS` spacing between provider calls stays.
4. **Anonymous stays anonymous.** No cookies, no login, no account, no proxy
   configuration, no `--extractor-args` credential material. Do not add a
   headless browser or any new runtime dependency.
5. **Data boundary holds.** Error summaries must never carry transcript text,
   full URLs, video IDs, or provider response bodies. Follow the existing
   identifier-free convention (see `request_diagnostic` below).
6. **No guessed constants.** Every new duration must either be derived from
   measurement, justified in the ADR as a deliberate starting value with the
   reason it is safe, or made observable so the next incident can correct it.

## Required reconnaissance

Read `AGENTS.md`, ADR-0002 (provider order), ADR-0006, `worker.py`,
`adapters/errors.py`, `adapters/youtube_api.py`, `adapters/yt_dlp.py`,
`models.py` (`ErrorClass`, `TranscriptStatus`), `storage.py` (`defer`,
`defer_queue`, `fail`), and the existing worker/adapter tests.

The load-bearing lines, verified 2026-07-20:

| Location | What is there now |
| --- | --- |
| `worker.py:48` | `BLOCK_COOLDOWN = timedelta(hours=6)` |
| `worker.py:49` | `RETRY_BACKOFF = timedelta(minutes=10)` — exists, unused on this path |
| `worker.py:57` | `BLOCKING_ERRORS = frozenset({ErrorClass.BLOCKED, ErrorClass.RATE_LIMITED})` |
| `worker.py:178-199` | Transcript breaker: `defer` + `defer_queue`, both at `BLOCK_COOLDOWN`, then `return False` |
| `worker.py:~459-470` | The second breaker site, same shape — keep the two consistent |
| `adapters/errors.py:15-19` | `RATE_LIMITED` signals: `"429"`, `"too many requests"`, `"rate limit"`, `"rate-limit"` |
| `adapters/errors.py:20-31` | `BLOCKED` signals: `"requestblocked"`, `"ipblocked"`, `"sign in to confirm"`, … |
| `adapters/yt_dlp.py:182` | `self._error(RETRYABLE_ERROR, error_class, "yt_dlp")` — the literal that becomes `"yt_dlp: yt_dlp"` |
| `adapters/youtube_api.py:25-31` | `request_diagnostic()` — the correct pattern: `f"{type(error).__name__}{':http_%s' % status}"` |
| `adapters/youtube_api.py:34-43` | `build_api()` — constructs `YouTubeTranscriptApi()` with no client |

`adapters/errors.py` already states the principle this goal enforces:

> `not_available` will not become available by asking again, while
> `rate_limited` will — so collapsing them into "it failed" is what turns a soft
> block into a ban.

The adapter layer honours that. `BLOCKING_ERRORS` then re-collapses the two.

## Design requirements

### 1. HTTP timeout on the transcript API path

`YouTubeTranscriptApi.__init__` (v1.2.4) is:

```python
(self, proxy_config: ProxyConfig | None = None, http_client: requests.Session | None = None)
```

so a session is injectable. **Gotcha:** `requests.Session` has no default-timeout
setting — `timeout` is a per-call argument to `Session.request()`. Passing a bare
`Session()` changes nothing. Subclass it and supply the default in `request()`,
letting an explicit per-call timeout win:

```python
class _TimeoutSession(requests.Session):
    def request(self, *args, **kwargs):
        kwargs.setdefault("timeout", TRANSCRIPT_HTTP_TIMEOUT_SECONDS)
        return super().request(*args, **kwargs)
```

Preserve what `build_api()`'s docstring protects: **one long-lived session per
batch**, because a fresh session per video discards guest-session continuity and
makes us look like a brand-new anonymous client every request. The timeout must
not become a reason to rebuild the session.

Use a connect/read timeout tuple. The read timeout must be well under the
15-minute job lease — today's stall consumed the slot for minutes while
delivering nothing. A timeout produces `ErrorClass.NETWORK` (it already maps via
the `"timed out"` / `"timeout"` signals), which is retryable and must **not**
trip the breaker.

`yt_dlp.py` already bounds its subprocess (`timeout=self._timeout`, mapping to
`NETWORK` + `"yt_dlp_timeout"`); mirror that behaviour, do not change it.

### 2. Separate rate limiting from blocking in the worker

Split the single `BLOCKING_ERRORS` decision into two policies. Shape is yours,
but it must satisfy:

- `BLOCKED` → current behaviour: hours-scale defer, whole queue moves, run stops.
- `RATE_LIMITED` → minutes-scale defer for **this job**, and it must be possible
  for the queue to recover without a human. A single 429 must not park eight
  untouched jobs for six hours.
- Escalation must be driven by **observed repetition**, not by one sample: if
  rate limiting persists across a bounded number of spaced attempts, escalate to
  the blocking policy and say so in the logs. Record enough state to make that
  decision (the `jobs` table already carries `attempt`, `error_class`, and
  `updated_at`; a new column is acceptable if justified, a new table is not).
- When the breaker does open, reopening must be **probe-driven**: attempt one
  cheap real request through the primary provider and let the result decide,
  instead of trusting a constant. Today's incident is exactly the case a probe
  fixes — the wall was gone and nothing checked.
- Do not spend a retry attempt on a job for a provider-wide condition; the
  existing comment at `worker.py:179-181` states that intent and it stays true.

Keep both breaker sites (`worker.py:178`, `~459`) consistent. If they diverge,
one queue will behave differently from the other for the same upstream failure.

### 3. Stop destroying the diagnostic

`yt_dlp.py:182` passes the literal `"yt_dlp"` after `classify()` has already read
`completed.stdout` + `completed.stderr`. The classification survives; the reason
does not. Carry a short, identifier-free diagnostic instead, mirroring
`request_diagnostic()` in `youtube_api.py` — e.g. the HTTP status yt-dlp
reported, or the matched signal token.

Constraints: no video IDs, no URLs, no response bodies, no file paths, and a hard
length bound. The point is to answer "why did the breaker open" from the `jobs`
table alone, without re-running anything.

Audit the other `error_summary` producers for the same defect while here; the
worker's `f"{result.provider}: {result.error_summary or result.error_class.value}"`
is only as good as what the adapter hands it.

## Tests

Follow current pytest/PostgreSQL conventions; add focused tests rather than
loosening existing assertions. Use fakes — **no network calls in the suite.**

1. Timeout is actually applied: the injected session carries the default
   timeout, an explicit per-call timeout still wins, and the API object is
   constructed once per batch rather than per video.
2. A stalled request surfaces as `NETWORK` (retryable) and does **not** open the
   breaker.
3. A single `RATE_LIMITED` result defers on the minutes-scale policy, and the
   rest of the queue is **not** parked for hours. Assert on the other jobs'
   `retry_at`, which is where today's incident was visible.
4. Repeated `RATE_LIMITED` across the escalation threshold does escalate, and the
   logs say so.
5. `BLOCKED` still gets the hours-scale policy and still moves the whole queue —
   a regression guard on the behaviour we are deliberately keeping.
6. Probe-driven reopen: a breaker whose probe succeeds resumes work; one whose
   probe fails stays shut. Assert exactly one probe request.
7. `error_summary` from the yt_dlp classified-failure path contains a real
   diagnostic, and contains **no** video ID, URL, or path. Assert the negative
   explicitly.
8. Preserve every existing worker, adapter, and admin test.

## Verification and delivery gates

```bash
VIDEO_LIBRARY_TEST_DSN=postgresql:///video_library_test \
PYTHONPATH="$PWD/src" .venv/bin/pytest -q
.venv/bin/ruff check src tests
PYTHONPATH="$PWD/src" .venv/bin/python -m compileall -q src tests
git diff --check
```

The suite is currently **222 passed, 8 deselected** (the deselected are the
pre-existing `-m 'not e2e'` set). Any new failure is yours.

One live probe is permitted after the unit tests pass: fetch a single transcript
through the real chain and report timing and provider. Do not run a batch, and do
not print transcript content. If the IP happens to be blocked at that moment,
report `INCONCLUSIVE` rather than reporting a pass you did not observe — the
whole point of this goal is that we stopped being able to tell those apart.

Update ADR-0002 or add a narrowly scoped ADR recording: the two policies and why
they differ, whatever durations you land on and their status (measured, or
deliberate starting value), the probe-driven reopen, and the fact that a
browser was considered and rejected because the block is IP-based.

Report changed files, exact commands and results, the live-probe verdict, and
`git status --short`. Do not commit without explicit approval, and do not commit
`docs/goals/`.
