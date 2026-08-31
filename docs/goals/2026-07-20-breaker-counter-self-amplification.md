# Goal: Stop the breaker from counting its own blast radius

Repository: `/home/melik/video-library`
Base branch: `agent/control-panel`. The two previous goals
(`2026-07-20-transcript-breaker-proportionality.md`,
`2026-07-20-breaker-followup-escalation-reachability.md`) are implemented but
**uncommitted** in the working tree. Build on that diff; do not revert it.
`docs/goals/` is untracked scratch and stays out of any commit.

Baseline: **261 passed, 8 deselected**, verified independently.

## What the previous round got right

Preserve all of this:

- The escalation counter moved out of per-run memory into `jobs`
  (`storage.py:953`, `recent_rate_limit_count`). It now survives a daemon tick
  and a process restart, and it is readable from a row query. That was the
  correct call.
- The window is time-bounded (`RATE_LIMIT_ESCALATION_WINDOW = 15 min`,
  `worker.py:70`).
- The CLI now resolves the probe through the same helper as the daemon
  (`_safe_load_probe_video_id`, `worker.py:263`), so the two entrypoints
  cannot disagree.
- The settings read no longer swallows failures: narrowed to `psycopg.Error`
  and logged as `rate_limit_probe_settings_read_failed`, distinct from a
  deliberately-unset probe.
- The diagnostic leak is closed — bare `[youtube] <id>:` and `youtu.be/<id>`
  forms no longer reach `error_summary`. Verified by measurement.

Do not redo any of it.

## The defect: the counter counts the rows the breaker itself writes

`recent_rate_limit_count` (`storage.py:953`) counts rows matching
`state = 'deferred' AND error_class = 'rate_limited'` inside the window.

Escalation opens the circuit via `defer_queue` (`storage.py:984`), whose
`UPDATE` sets **exactly that stamp** on every other claimable job
(`storage.py:1013-1017`: `state = 'deferred'`, `error_class = %s`,
`updated_at = now()`).

So the act of opening the breaker manufactures its own future evidence.
Measured on the test database, 8 pending jobs, mirroring the 2026-07-20
incident:

```
count before escalation: 0
circuit opened, rows moved: 8
count AFTER escalation  : 8
```

`RATE_LIMIT_REPEATED_ESCALATION = 3` (`worker.py:64`). Consequences:

1. After one escalation the count is pinned at 8 for the full 15-minute
   window. The check at `worker.py:337-338`
   (`recent_before + 1 < RATE_LIMIT_REPEATED_ESCALATION`) is then false for
   **every** subsequent 429, so the minutes-scale path is skipped entirely.
2. The probe is opt-in and unset by default, so `wall_gone = False` and the
   next single 429 re-opens a six-hour whole-queue freeze.

Net: the system still reaches the exact behaviour of the original incident —
a six-hour freeze of eight untouched jobs — it just needs three 429s to get
there the first time, and one thereafter. The disproportion was moved, not
removed.

This is the same failure pattern recorded in
`feedback-dont-destroy-your-own-measurement`: the actor's own action
contaminates the signal it later reads.

### Secondary: no queue isolation

`recent_rate_limit_count` has no `job_type` predicate. `defer_queue` is called
from the metadata and source-sync paths too, with the same stamp, so a 429 on
one queue inflates the escalation counter of another. The three queues are
related network surfaces but they are not the same surface, and today they
cannot be reasoned about separately.

## Required

1. **Separate "a job hit a 429" from "the breaker parked this job."** The
   counter must only see the former. Options, in rough order of preference —
   pick one and justify it in the ADR:
   - Count only single-job defers. The evidence-bearing write is
     `_defer_with_evidence` / `storage.defer`, which also sets
     `error_summary`; the bulk `defer_queue` does not. If you key on that
     distinction, verify it holds for every caller rather than assuming it.
   - Give the bulk collateral defer a distinct marker so it is excluded by
     construction, rather than inferred.
   - Record the escalation events themselves (when the breaker opened) instead
     of counting deferred rows, and reason from that.

   Whatever you choose, the invariant to state and test is: **opening the
   circuit must not increase the count that decides whether to open the
   circuit.**

2. **Scope the count to one queue.** Add a `job_type` predicate so the three
   queues escalate independently. If you believe they should share a signal
   because they share an origin IP, that is a defensible position — but then
   say so explicitly in the ADR and make the sharing deliberate and symmetric,
   not an artifact of a missing `WHERE` clause.

3. **Re-check the post-escalation recovery path.** With the counter fixed,
   confirm what actually happens after a circuit opens and the cooldown
   expires: the queue becomes claimable again, and the next 429 should get the
   minutes-scale treatment, not an instant re-freeze. Trace it and test it.

## Non-negotiable behavior

Carried forward, still binding:

1. `BLOCKED` keeps hours-scale backoff and still moves the whole queue.
2. A single 429 is a pacing signal — minutes-scale, this job only.
3. No new request volume, concurrency, or retry storms. Existing
   `PACING_MIN/MAX_SECONDS` spacing stays.
4. Anonymous stays anonymous: no cookies, login, account, proxy, or headless
   browser. No new runtime dependency.
5. Error summaries carry no transcript text, URLs, video IDs, or response
   bodies.
6. No guessed constants. New durations are measured, justified as deliberate
   starting values, or made observable.
7. All four breaker sites keep sharing one policy function
   (`_handle_blocking_outcome`). They must not drift.
8. The probe stays opt-in. Do not invent a default video ID.

## Tests

Fakes only — **no network calls in the suite.** Add focused tests; do not
loosen existing assertions.

1. **The regression itself**: opening the circuit does not raise the count
   that gates opening the circuit. Assert the count immediately after an
   escalation is not inflated by the collateral `defer_queue` rows. This test
   must **fail on the current tree** — the measurement above is the shape to
   encode.
2. After an escalation and cooldown expiry, a subsequent single 429 gets
   minutes-scale treatment, not an immediate re-freeze.
3. Queue isolation: 429s recorded against one `job_type` do not push another
   `job_type` over its threshold.
4. Threshold still works for genuine repetition: three real 429s on distinct
   jobs, within the window, on one queue, do escalate.
5. Escalation state still survives a simulated daemon restart, driven at
   `max_jobs=DAEMON_JOBS_PER_QUEUE` (the daemon shape, not `max_jobs=5`).
6. Regression guards preserved: `BLOCKED` hours-scale + whole queue; a single
   429 defers only its own job; a stalled request is `NETWORK` and does not
   open the breaker; the `UNKNOWN`-class diagnostic leaks no video ID.
7. Every existing test still passes.

## Verification and delivery gates

```bash
VIDEO_LIBRARY_TEST_DSN=postgresql:///video_library_test \
PYTHONPATH="$PWD/src" .venv/bin/pytest -q
.venv/bin/ruff check src tests
PYTHONPATH="$PWD/src" .venv/bin/python -m compileall -q src tests
git diff --check
```

### Reporting requirements — read this before writing the report

The last two reports were rejected on the same ground. Do not repeat it.

- For the primary defect, show the test that **fails before** your fix and
  passes after, with both outputs. A suite that was green on arrival has not
  reproduced anything. "All green" without that before/after pair is not
  evidence and will be rejected a third time.
- Describe **this turn's** changes accurately. The previous report claimed "no
  changes, re-run only" while `cli.py`, `storage.py`, a new test module, and
  eleven tests had in fact landed. If a turn changed nothing, `git diff --stat`
  must show nothing.
- Report changed files, exact commands and results, and `git status --short`.

Update ADR-0015 (`docs/decisions/0015-circuit-breaker-proportionality.md`) to
record the counting rule and why the naive one was wrong, whether the queues
share an escalation signal, and correct any claim the implementation does not
actually deliver.

Do not commit without explicit approval, and do not commit `docs/goals/`.
