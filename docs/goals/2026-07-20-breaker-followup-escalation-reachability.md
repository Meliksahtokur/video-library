# Goal: Make the rate-limit escalation reachable, and close the diagnostic leak

Repository: `/home/melik/video-library`
Base branch: `agent/control-panel` — the previous goal
(`2026-07-20-transcript-breaker-proportionality.md`) is implemented but
**uncommitted** in the working tree. Build on that diff; do not revert it.
`docs/goals/` is untracked scratch and stays out of any commit.

## Context: what the previous goal got right

Do not redo this work. It is sound and must be preserved:

- `_handle_blocking_outcome` (`worker.py:229`) is now the single breaker
  policy, shared by the transcript, metadata, and source-sync sites. The two
  queues can no longer drift. Keep that property.
- `BLOCKED` still gets hours-scale defer + whole-queue move + run stops.
- `_TimeoutSession` (`youtube_api.py`) uses `setdefault` correctly and
  preserves the one-long-lived-session-per-batch property.
- `yt_dlp.py:182`'s `"yt_dlp: yt_dlp"` is genuinely fixed.
- Suite is **250 passed, 8 deselected**, verified independently. That is the
  baseline; any new failure is yours.

## The problem: the tests drive the worker differently than production does

All three defects below share one root cause — the new behaviour is exercised
only through direct `run_transcript_worker(...)` calls with arguments no
entrypoint actually produces. Green tests are therefore not evidence that the
feature works. Treat "a test passes" and "the code path runs in production" as
separate claims for the whole of this goal.

## Defect 1 — the probe never runs in production, on any path

The probe-driven reopen is the centrepiece of the previous goal. It is
currently unreachable from both entrypoints, for two *different* reasons.

**Daemon path.** `run_transcript_worker` allocates a fresh `_RateLimitState()`
per call (`worker.py:665`; same pattern at `:796`, `:905`). The daemon calls it
with `max_jobs=DAEMON_JOBS_PER_QUEUE`, and `DAEMON_JOBS_PER_QUEUE = 1`
(`worker.py:65`, used at all four daemon call sites). So `rate_state.count`
goes 0 → 1 and is discarded every tick. `RATE_LIMIT_REPEATED_ESCALATION = 3`
(`worker.py:59`) is **mathematically unreachable**. A persistent rate limit
defers 5 minutes, forever, with no escalation and no probe.

**CLI path.** `cli.py:292-299` never passes `probe_video_id`, so it defaults to
`None` → `wall_gone = False` → straight to the 6-hour whole-queue freeze.
Escalation is reachable here (the operator picks `--max-jobs`), but the probe
is not.

Net effect: the daemon can never escalate, and the CLI can never probe. The
one production path that *does* escalate falls back to exactly the six-hour
freeze this work set out to eliminate.

The existing tests use `max_jobs=5` / `max_jobs=10` **and** an explicit probe
ID — a combination neither entrypoint produces.

### Required

1. **The escalation counter must survive a single `run_*_worker` call.**
   In-process per-run state cannot work when the daemon's run is one job long.
   Preferred approach, in order:
   - Derive the signal from data already persisted: the `jobs` table carries
     `attempt`, `error_class`, and `updated_at`. "How many `RATE_LIMITED`
     outcomes in the last N minutes" is answerable from a query, needs no new
     column, and survives a daemon restart — which per-run state does not.
   - A new column or a small settings-backed counter is acceptable **if** you
     justify it in the ADR. A new table is not.

   Whichever you choose, the window must be time-bounded. A counter that only
   ever increments will escalate eventually on a healthy system, which is the
   same disproportion in slower motion.

2. **Wire `probe_video_id` on the CLI path** (`cli.py:292-299`), reading the
   same `RATE_LIMIT_PROBE_SETTING_KEY` setting the daemon reads
   (`worker.py:1048`) so the two entrypoints cannot disagree. Factor the read
   rather than duplicating the string.

3. **Keep the opt-in.** An unset probe setting still means "no probe traffic".
   Do not invent a default video ID. Escalating without a probe stays the
   documented safe fallback.

## Defect 2 — the data-boundary guarantee fails on the fallback path

`diagnostic_for` (`errors.py:105`) is safe when a signal token matches. When
`classify()` returns `UNKNOWN` it falls through to `_sanitise`
(`errors.py:95`), whose `_VIDEO_ID` pattern (`errors.py:20`) is
`[?&]v=[A-Za-z0-9_\-]{6,}` — it only strips the **URL query** form. Bare IDs
are yt-dlp's normal output format. Measured on the current tree:

```
in : [youtube] dQw4w9WgXcQ: Downloading webpage
     [youtube] dQw4w9WgXcQ: Downloading tv client config
     ERROR: [youtube] dQw4w9WgXcQ: Requested format is not available
out: 'not_available:[youtube] dQw4w9WgXcQ: Downloading webpage [youtube] dQw4w9WgXcQ: ...'
```

That string is written to `jobs.error_summary` and persisted. It violates the
data-boundary rule the previous goal listed as non-negotiable.

The test that claims to guard this
(`tests/test_yt_dlp.py:30`, `test_429_failure_carries_a_real_diagnostic_not_the_provider_name`)
asserts on a **429 input**, which matches a token and short-circuits at
`errors.py:115` — it never reaches the sanitiser. The negative assertion is
vacuous for the only path that leaks.

### Required

- Sanitise bare YouTube IDs, not just the `?v=` form. Note that a naive
  `[A-Za-z0-9_-]{11}` will also eat ordinary words and hex fragments; prefer
  anchoring on the surrounding yt-dlp syntax (`[youtube] <id>:`) and on
  `watch?v=` / `youtu.be/`, and accept that an unrecognised shape falls back
  to dropping the segment rather than passing it through.
- Consider inverting the default: emit the matched token plus a **whitelisted**
  set of shapes (HTTP status, exception class name) rather than
  blacklist-scrubbing arbitrary upstream text. A whitelist cannot leak a form
  nobody anticipated; a blacklist already has, twice.
- Rewrite the guard test so it exercises the **`UNKNOWN` fallback path** with
  realistic yt-dlp output containing a bare ID, and assert the ID is absent.
  A test that passes on the current tree has not reproduced the defect —
  confirm it fails before your fix, and say so in the report.
- Audit `_PATH` and `_BYTES` (`errors.py:21-22`) for the same
  narrower-than-claimed problem while you are here.

## Defect 3 — the probe-settings read silently swallows every failure

`worker.py:1046-1050`:

```python
try:
    settings = storage.get_settings("transcript.")
    raw_probe = settings.get(RATE_LIMIT_PROBE_SETTING_KEY, "")
except Exception:
    raw_probe = ""
```

A bare `except Exception` yielding a silent empty string means that if the
settings read ever breaks, the probe disappears with no signal anywhere — the
same self-blinding that made the original incident expensive to diagnose. The
operator who deliberately enabled the probe would see the six-hour freeze and
no explanation.

### Required

Narrow the catch to what you actually expect (a DB/storage error), and **log**
when the probe is disabled by a failed read, distinguishing it from
"deliberately unset". Do not make it fatal — a broken settings read should not
stop the daemon — but it must be visible.

The settings round-trip itself is **fine**; do not "fix" it. Verified against
the test DB: `get_settings("transcript.")` returns full unstripped keys and
`psycopg` decodes the `jsonb` value to a plain `str` (`'abc123'`).

## Non-negotiable behavior

Carried forward unchanged from the previous goal, and still binding:

1. `BLOCKED` keeps hours-scale backoff and still moves the whole queue.
2. A single 429 is a pacing signal — minutes-scale, this job only.
3. No new request volume, no concurrency, no retry storms. Existing
   `PACING_MIN/MAX_SECONDS` spacing stays.
4. Anonymous stays anonymous: no cookies, login, account, proxy, or headless
   browser. No new runtime dependency.
5. Error summaries carry no transcript text, URLs, video IDs, or response
   bodies.
6. No guessed constants. A new duration is measured, or justified in the ADR
   as a deliberate starting value, or made observable.
7. Keep all four breaker sites sharing one policy function. If they diverge,
   one queue behaves differently from another for the same upstream failure.

## Housekeeping

The previous run left `.hermes/plans/` inside the repository root. It is
untracked scratch from the agent's own tooling and does not belong in the
project directory — remove it, and make sure this run does not recreate it.

## Tests

Follow current pytest/PostgreSQL conventions. Fakes only — **no network calls
in the suite.** Add focused tests; do not loosen existing assertions.

1. **Reachability, daemon shape**: escalation triggers under
   `max_jobs=DAEMON_JOBS_PER_QUEUE` across repeated worker runs — i.e. drive
   the worker the way the daemon does, not with `max_jobs=5`. This is the test
   whose absence hid the defect; it must fail on the current tree.
2. **Reachability, CLI shape**: the CLI path resolves a probe ID from the
   setting, and resolves to `None` when unset.
3. The escalation window is time-bounded: `RATE_LIMITED` outcomes spread far
   enough apart do **not** escalate.
4. Escalation state survives a simulated daemon restart (or, if you chose a
   query-derived signal, is correctly reconstructed from `jobs`).
5. `UNKNOWN`-class yt-dlp output containing a bare video ID produces a
   diagnostic with no ID. Assert the negative explicitly, on the fallback path.
6. A failed settings read disables the probe **and** logs, distinctly from a
   deliberately unset probe.
7. Regression guards preserved: `BLOCKED` still hours-scale + whole queue;
   a single 429 still defers only its own job; a stalled request is still
   `NETWORK` and does not open the breaker.
8. Every existing worker, adapter, and admin test still passes.

## Verification and delivery gates

```bash
VIDEO_LIBRARY_TEST_DSN=postgresql:///video_library_test \
PYTHONPATH="$PWD/src" .venv/bin/pytest -q
.venv/bin/ruff check src tests
PYTHONPATH="$PWD/src" .venv/bin/python -m compileall -q src tests
git diff --check
```

Baseline is **250 passed, 8 deselected**.

For each of the three defects, report the test that **fails before** your fix
and passes after. A test that was green on arrival did not reproduce anything;
saying "all green" without that before/after pair is not evidence and will be
rejected.

Update ADR-0015 (`docs/decisions/0015-circuit-breaker-proportionality.md`) to
record where the escalation counter now lives and why, the fact that the
per-run counter was unreachable in daemon mode, and the diagnostic
whitelist/blacklist decision. Correct any claim in it that the previous
implementation did not actually deliver.

Report changed files, exact commands and results, the before/after test
evidence, and `git status --short`. Do not commit without explicit approval,
and do not commit `docs/goals/`.
