"""Workers: bounded queue passes plus the supervised daemon that calls them.

The per-queue workers remain the unit of correctness. The daemon in ADR-0012 is
only a small loop around those workers, with idle backoff and observable liveness.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta

import psycopg

from video_library.adapters.cmd import (
    CmdError,
    CmdProviderError,
    CmdUsageError,
)
from video_library.adapters.codex import CodexError
from video_library.adapters.hermes import (
    HermesError,
    HermesProviderError,
    HermesUsageError,
)
from video_library.adapters.zcode import (
    ZcodeError,
    ZcodeProviderError,
    ZcodeUsageError,
)
from video_library.enrichment import (
    ARTIFACT_TYPE,
    BOOTSTRAP_TAXONOMY_VERSION,
    OUTPUT_SCHEMA,
    PROMPT_VERSION,
    SCHEMA_VERSION,
    EnrichmentError,
    build_prompt,
    validate,
)
from video_library.models import (
    ErrorClass,
    TaxonomyAxis,
    TranscriptResult,
    TranscriptStatus,
    VideoState,
)
from video_library.protocols import (
    DiscoveryError,
    DiscoveryProvider,
    LlmProvider,
    MetadataProvider,
    TranscriptProvider,
)
from video_library.services import sync_source
from video_library.storage import Job, Storage

FETCH_METADATA = "fetch_metadata"
SYNC_SOURCE = "sync_source"

PACING_MIN_SECONDS = 4.0
PACING_MAX_SECONDS = 8.0
BLOCK_COOLDOWN = timedelta(hours=6)
RETRY_BACKOFF = timedelta(minutes=10)
# A 429 cleared in 9 minutes on 2026-07-20, so minutes-scale defer is
# proportionate. Deliberate starting value: 5 minutes lets a single job
# re-probe fast while the rest of the queue is not parked. The repetition
# counter is observable via the worker report, so the next incident can
# correct it from a number, not a guess.
RATE_LIMIT_BACKOFF = timedelta(minutes=5)
# Escalate to the BLOCKED policy after this many RATE_LIMITED outcomes
# observed within `RATE_LIMIT_ESCALATION_WINDOW`. A single 429 is a pacing
# signal; a run of them is closer to a ban surface and warrants the
# hours-scale defer. The count is read from `jobs` (see
# `recent_rate_limit_count`) so a daemon tick that processes one job can
# still see the row an earlier tick wrote.
RATE_LIMIT_REPEATED_ESCALATION = 3
# The window in which `recent_rate_limit_count` looks for prior 429 rows.
# Deliberate starting value: long enough that a daemon that ticks every
# 60 s still accumulates the count across a few minutes, short enough
# that a healthy system that gets one 429 per hour will never escalate.
# 15 min is well under `BLOCK_COOLDOWN = 6h` and well over `PACING_MAX_SECONDS`.
RATE_LIMIT_ESCALATION_WINDOW = timedelta(minutes=15)
# Setting key read at escalation time. Empty / unset means the worker does
# not probe and escalates straight to the BLOCKED policy — a human must opt
# in to probe traffic. Set this to a stable, well-cached public video id
# only when the operator has decided the probe is safe for this origin.
RATE_LIMIT_PROBE_SETTING_KEY = "transcript.rate_limit_probe_video_id"
DAEMON_JOBS_PER_QUEUE = 1
DAEMON_MAX_IDLE_SECONDS = 60.0
DEFAULT_HEARTBEAT_SECONDS = 30.0

# A block is provider-wide, so trying the fallback means aiming more traffic at
# the same origin from the same IP that just refused us. These classes stop the
# chain instead of advancing it. The *worker* decides what to do with them:
# BLOCKED keeps hours-scale behaviour; RATE_LIMITED is minutes-scale and only
# escalates after observed repetition (see `_handle_blocking_outcome`).
BLOCKING_ERRORS = frozenset({ErrorClass.BLOCKED, ErrorClass.RATE_LIMITED})


def _job_log(
    event: str,
    job: Job,
    *,
    queue: str,
    provider: str | None = None,
    model: str | None = None,
    state: str | None = None,
) -> None:
    """Emit one identifier-safe lifecycle line for journald and the admin SSE."""
    fields = [
        f"event={event}",
        f"queue={queue}",
        f"job_id={job.id}",
        f"attempt={job.attempt}/{job.max_attempts}",
    ]
    if provider:
        fields.append(f"provider={provider}")
    if model:
        fields.append(f"model={model}")
    if state:
        fields.append(f"state={state}")
    print(f"worker {' '.join(fields)}", flush=True)


def _stored_job_state(storage: Storage, job_id: int) -> str:
    row = storage.job_row(job_id)
    return "missing" if row is None else str(row["state"])


@dataclass
class WorkerReport:
    claimed: int = 0
    stored: int = 0
    not_found: int = 0
    failed: int = 0
    deferred: int = 0
    circuit_opened_on: ErrorClass | None = None
    errors: dict[str, int] = field(default_factory=dict)

    @property
    def blocked(self) -> bool:
        return self.circuit_opened_on is not None


def _sleep_seconds(jitter: Callable[[float, float], float]) -> float:
    return jitter(PACING_MIN_SECONDS, PACING_MAX_SECONDS)


def _summary(provider: str, error_class: ErrorClass, raw: str | None) -> str:
    """Build the `error_summary` the worker writes back to the `jobs` table.

    The provider name is preserved so an operator can tell the two providers
    apart from a row alone. The upstream diagnostic is the adapter's job; the
    fallback here is the class name, so an empty adapter summary never collapses
    a 429 into "blocked".
    """
    return f"{provider}: {raw or error_class.value}"


def _defer_with_evidence(
    storage: Storage,
    job: Job,
    *,
    retry_in: timedelta,
    error_class: ErrorClass,
    error_summary: str,
) -> None:
    """Defer one job and record the evidence the breaker needs to be debugged later.

    Writes `error_summary` so the next incident can read the reason from
    `jobs` without re-running anything, and stamps `rate_limited_at` when the
    class is `RATE_LIMITED` — this is the path a job takes when it genuinely
    observed a 429, so it is the only path that feeds the escalation counter.
    """
    storage.defer(
        job.id,
        retry_in=retry_in,
        error_class=error_class,
        error_summary=error_summary,
        observed_rate_limit=error_class is ErrorClass.RATE_LIMITED,
    )


def _defer_bulk(
    storage: Storage,
    job: Job,
    *,
    retry_in: timedelta,
    error_class: ErrorClass,
    error_summary: str,
) -> None:
    """Defer one job as part of the breaker's own blast radius.

    Records the diagnostic like any other defer — the job that tripped the
    breaker is precisely the row an operator will read first, so blanking its
    reason is the opposite of what we want. What this helper withholds is
    `observed_rate_limit`: the breaker's *action* on this job is not a fresh
    429 observation, so it must not feed the counter that decided the action.

    Keeping those two independent is the point. An earlier design suppressed
    `error_summary` to stay out of the counter, which bought a correct count by
    destroying the diagnostic.
    """
    storage.defer(
        job.id,
        retry_in=retry_in,
        error_class=error_class,
        error_summary=error_summary,
        observed_rate_limit=False,
    )


def _defer_queue_with_evidence(
    storage: Storage,
    job: Job,
    *,
    retry_in: timedelta,
    error_class: ErrorClass,
) -> int:
    """Defer the rest of the claimable queue and return how many moved."""
    return storage.defer_queue(
        job_type=job.job_type,
        retry_in=retry_in,
        error_class=error_class,
        exclude_job_id=job.id,
    )


def _open_blocking_circuit(
    storage: Storage,
    job: Job,
    result_error_class: ErrorClass,
    *,
    provider: str,
    error_summary: str,
) -> int:
    """Apply the BLOCKED policy: hours-scale, whole queue, run stops.

    The job that tripped the breaker is deferred the same way regardless of
    class: with its diagnostic, and without an `observed_rate_limit` stamp.
    Parking a job is the breaker's own action, never a fresh 429 observation,
    so it must not feed the counter that decided to park it — and that is now
    a separate column, so withholding it costs no diagnostic.

    `defer_queue` is bulk collateral and has never stamped the counter either.
    """
    _defer_bulk(
        storage,
        job,
        retry_in=BLOCK_COOLDOWN,
        error_class=result_error_class,
        error_summary=error_summary,
    )
    return _defer_queue_with_evidence(
        storage, job, retry_in=BLOCK_COOLDOWN, error_class=result_error_class
    )


def _probe_transcript_open(
    providers: list[TranscriptProvider],
    *,
    probe_video_id: str,
    languages: list[str],
    sleep: Callable[[float], object],
    jitter: Callable[[float, float], float],
) -> bool:
    """One cheap request through the primary provider to test the wall.

    The primary is the cheaper and faster of the two (ADR-0002: ~2 requests vs
    yt-dlp's ~4+). The probe walks the whole chain the same way the worker
    does, so a fallback that answers does not mask a still-blocked primary,
    but the chain returns the *first* blocking class it sees, and that is the
    one that decides.

    Returns True only when a transcript actually came back. A `NOT_FOUND`
    or `UNKNOWN` outcome is not evidence the wall is gone, it is evidence
    we do not yet know. The previous goal's looser `not in BLOCKING_ERRORS`
    check would let a sustained ban hide behind a benign failure: the
    request reaches YouTube, the wall is up, but `UNKNOWN` is reported,
    and the worker resets its count. Strict-found is the only honest
    signal. A single attempt, no retry, no extra pacing.
    """
    result = fetch_with_chain(
        providers,
        probe_video_id,
        languages,
        sleep=sleep,
        jitter=jitter,
    )
    return result.status is TranscriptStatus.FOUND


@dataclass
class _RateLimitState:
    """Per-run flag: have we already opened the breaker in this run?

    The escalation *count* is read from the `jobs` table on entry (see
    `recent_rate_limit_count`) — that is what survives a daemon tick. The
    only thing kept in memory is the "already escalated" flag, because two
    escalations within one run is a logic error, not a rate-limit signal.
    """

    escalated: bool = False


def _load_probe_video_id(storage: Storage, *, queue: str) -> str | None:
    """Read the rate-limit probe video id from `app_settings`.

    Unset / empty / missing means no probe. The function does not catch
    storage errors — the daemon's caller does, and a failure there is
    surfaced as a log line (see `_safe_load_probe_video_id`). Two callers
    (the daemon tick, the CLI worker subcommand) share this so the
    read shape cannot drift.
    """
    settings = storage.get_settings("transcript.")
    raw_probe = settings.get(RATE_LIMIT_PROBE_SETTING_KEY, "")
    return raw_probe.strip() or None


def _safe_load_probe_video_id(storage: Storage, *, queue: str) -> str | None:
    """Daemon-friendly wrapper that logs settings-read failures distinctly.

    A deliberately unset probe is silent (operator chose not to opt in). A
    broken read is logged once per call, with enough context to tell the
    two cases apart from `journald`. The probe is disabled either way
    (operator's choice or storage error), so a failure is not fatal.
    """
    try:
        return _load_probe_video_id(storage, queue=queue)
    except psycopg.Error as exc:
        print(
            "worker event=rate_limit_probe_settings_read_failed "
            f"queue={queue} error={type(exc).__name__}: {exc}",
            flush=True,
        )
        return None


def _handle_blocking_outcome(
    storage: Storage,
    job: Job,
    *,
    error_class: ErrorClass,
    provider: str,
    error_summary: str | None,
    providers: list[TranscriptProvider],
    languages: list[str],
    sleep: Callable[[float], object],
    jitter: Callable[[float, float], float],
    rate_state: _RateLimitState,
    report: WorkerReport,
    probe_video_id: str | None,
) -> bool:
    """Apply the right policy for one BLOCKED / RATE_LIMITED outcome.

    `BLOCKED` keeps the existing behaviour: hours-scale, whole queue, run stops.
    `RATE_LIMITED` defers only this job for minutes and bumps a per-run counter.
    When the counter crosses the escalation threshold, the worker does **one**
    probe through the primary provider. A successful probe resets the counter
    and lets the run continue; a failed probe opens the breaker the same way
    a block does. A None `probe_video_id` skips the probe and escalates
    straight to the BLOCKED policy.

    The function takes the typed fields it needs rather than a `TranscriptResult`
    so the same helper serves the metadata provider, which has a `MetadataResult`
    with the same `error_class` / `error_summary` shape but no `segments`.

    Returns False when the run must stop, True otherwise.
    """
    summary = _summary(provider, error_class, error_summary)

    if error_class is ErrorClass.BLOCKED:
        also_deferred = _open_blocking_circuit(
            storage,
            job,
            error_class,
            provider=provider,
            error_summary=summary,
        )
        report.deferred += 1 + also_deferred
        report.circuit_opened_on = error_class
        return False

    if error_class is ErrorClass.RATE_LIMITED:
        # The count is read from `jobs` on entry. This is the fix for the
        # 2026-07-20 daemon reachability bug: a per-run counter never sees
        # the rows the previous tick left behind, so the threshold was
        # mathematically unreachable when `DAEMON_JOBS_PER_QUEUE = 1`.
        # Reading from the table means a tick that has processed one 429
        # sees the one it just wrote, plus any earlier 429s still in the
        # window. The job's own row has already been deferred by the time
        # we get here — the count we read is "how many 429s came before
        # this one in the window", and we add 1 to count this one.
        #
        # The 2026-07-20 follow-up fixed the self-amplification defect
        # by reading only evidence-bearing defers (`error_summary IS NOT
        # NULL`), so opening the breaker does not feed its own counter,
        # and by scoping to `job.job_type` so the three queues escalate
        # independently.
        # "How many *other* jobs on this queue hit a 429 recently" — this job
        # is excluded because the `+ 1` below is its own outcome. A job that
        # was rate limited earlier in the window and is now being retried would
        # otherwise be counted twice.
        recent_before = storage.recent_rate_limit_count(
            RATE_LIMIT_ESCALATION_WINDOW,
            job_type=job.job_type,
            exclude_job_id=job.id,
        )
        if recent_before + 1 < RATE_LIMIT_REPEATED_ESCALATION:
            # Soft signal: this job pays the minutes; the rest of the queue
            # keeps flowing. The repetition count is the visible artefact,
            # so the next incident can read it from `jobs` directly.
            _defer_with_evidence(
                storage,
                job,
                retry_in=RATE_LIMIT_BACKOFF,
                error_class=ErrorClass.RATE_LIMITED,
                error_summary=summary,
            )
            report.deferred += 1
            return True

        if rate_state.escalated:
            # We already escalated in this run. Subsequent 429s share the
            # same breaker — same as BLOCKED. The per-job defer here is the
            # breaker's own action on the current job, not a fresh 429, so
            # `_defer_bulk` keeps it out of the counter while still recording
            # the diagnostic.
            also_deferred = _defer_queue_with_evidence(
                storage, job, retry_in=BLOCK_COOLDOWN, error_class=ErrorClass.RATE_LIMITED
            )
            _defer_bulk(
                storage,
                job,
                retry_in=BLOCK_COOLDOWN,
                error_class=ErrorClass.RATE_LIMITED,
                error_summary=summary,
            )
            report.deferred += 1 + also_deferred
            report.circuit_opened_on = ErrorClass.RATE_LIMITED
            return False

        rate_state.escalated = True
        if probe_video_id and providers:
            wall_gone = _probe_transcript_open(
                providers,
                probe_video_id=probe_video_id,
                languages=languages,
                sleep=sleep,
                jitter=jitter,
            )
        else:
            wall_gone = False
        if wall_gone:
            # The wall is gone; keep the run moving. The this-job defer is
            # still minutes-scale because that is the right cost for a real
            # 429 — we just do not park the queue. The DB-backed count
            # keeps this row visible on the next tick, so a sustained wall
            # will re-escalate without a probe.
            print(
                "worker event=rate_limit_probe_succeeded "
                f"job_id={job.id} queue={job.job_type}",
                flush=True,
            )
            _defer_with_evidence(
                storage,
                job,
                retry_in=RATE_LIMIT_BACKOFF,
                error_class=ErrorClass.RATE_LIMITED,
                error_summary=summary,
            )
            report.deferred += 1
            return True

        print(
            "worker event=rate_limit_probe_failed "
            f"job_id={job.id} queue={job.job_type}",
            flush=True,
        )
        # Probe failed: the wall is real. The single failing job is
        # parked as bulk collateral (the breaker's own action, not a
        # real 429) so the counter does not see it.
        also_deferred = _open_blocking_circuit(
            storage,
            job,
            ErrorClass.RATE_LIMITED,
            provider=provider,
            error_summary=summary,
        )
        report.deferred += 1 + also_deferred
        report.circuit_opened_on = ErrorClass.RATE_LIMITED
        return False

    # A different blocking class the caller has not introduced yet. Treat it
    # the safe way: BLOCKED behaviour. This keeps the helper future-proof
    # without a silent fall-through.
    also_deferred = _open_blocking_circuit(
        storage,
        job,
        error_class,
        provider=provider,
        error_summary=summary,
    )
    report.deferred += 1 + also_deferred
    report.circuit_opened_on = error_class
    return False


def fetch_with_chain(
    providers: list[TranscriptProvider],
    video_youtube_id: str,
    languages: list[str],
    *,
    sleep: Callable[[float], object],
    jitter: Callable[[float, float], float],
) -> TranscriptResult:
    """Try providers in order until one answers usefully.

    Order is API primary, yt-dlp fallback (ADR-0002), decided on ban surface.
    The fallback fires when the primary genuinely could not find the transcript —
    a different extraction path may still succeed — but never when the primary was
    blocked, because the fallback shares our IP and would only deepen the block.
    """
    last: TranscriptResult | None = None
    for index, provider in enumerate(providers):
        if index > 0:
            sleep(_sleep_seconds(jitter))
        result = provider.fetch(video_youtube_id, languages)
        last = result

        if result.status is TranscriptStatus.FOUND:
            return result
        if result.error_class in BLOCKING_ERRORS:
            return result

    assert last is not None
    return last


def _coverage(result: TranscriptResult, known_duration_ms: int | None) -> float | None:
    """How much of the video the transcript's last timestamp reaches.

    Guards against a well-formed but truncated transcript, which otherwise looks
    exactly like success. Measured against duration rather than character count
    because auto-caption formats duplicate text and inflate characters.

    The duration can come from what we already knew about the video or from the
    provider. The primary provider reports no duration, so without the first
    source this guard would silently do nothing on the primary path — which is
    exactly where it matters most.
    """
    duration_ms = known_duration_ms or result.provider_metadata.get("video_duration_ms")
    if not duration_ms or not result.segments:
        return None
    return result.segments[-1].end_ms / int(duration_ms)


def process_transcript_job(
    storage: Storage,
    job: Job,
    providers: list[TranscriptProvider],
    languages: list[str],
    *,
    sleep: Callable[[float], object],
    jitter: Callable[[float, float], float],
    report: WorkerReport,
    rate_state: _RateLimitState,
    probe_video_id: str | None,
) -> bool:
    """Run one fetch job. Returns False when the run must stop."""
    identity = storage.video_identity(job.subject_id)
    if identity is None:
        storage.fail(job.id, error_class=ErrorClass.UNKNOWN, error_summary="video row missing")
        report.failed += 1
        return True
    youtube_id, known_duration_ms = identity

    result = fetch_with_chain(providers, youtube_id, languages, sleep=sleep, jitter=jitter)

    if result.error_class in BLOCKING_ERRORS:
        # Not this job's fault, so it does not pay for it: defer without spending
        # an attempt. The breaker policy (BLOCKED vs RATE_LIMITED) lives in
        # `_handle_blocking_outcome`, which the two worker sites share so a
        # minutes-only defer cannot drift between them.
        return _handle_blocking_outcome(
            storage,
            job,
            error_class=result.error_class or ErrorClass.UNKNOWN,
            provider=result.provider,
            error_summary=result.error_summary,
            providers=providers,
            languages=languages,
            sleep=sleep,
            jitter=jitter,
            rate_state=rate_state,
            report=report,
            probe_video_id=probe_video_id,
        )

    if result.status is TranscriptStatus.FOUND:
        # A provider that learned the duration teaches it to the video row, so the
        # next fetch on any path can be coverage-checked.
        provider_duration = result.provider_metadata.get("video_duration_ms")
        if known_duration_ms is None and provider_duration:
            storage.set_video_duration(job.subject_id, int(provider_duration))

        storage.save_transcript(
            video_id=job.subject_id,
            result=result,
            coverage_ratio=_coverage(result, known_duration_ms),
        )
        storage.advance_video_state(job.subject_id, VideoState.TRANSCRIPT_READY)
        storage.complete(job.id)
        storage.enqueue(
            job_type="enrich_video",
            subject_type="video",
            subject_id=job.subject_id,
            input_hash=result.transcript_hash or "",
        )
        storage.advance_video_state(job.subject_id, VideoState.ENRICHMENT_PENDING)
        report.stored += 1
        return True

    error_class = result.error_class or ErrorClass.UNKNOWN
    report.errors[error_class.value] = report.errors.get(error_class.value, 0) + 1

    if result.status is TranscriptStatus.NOT_FOUND:
        # No provider has it. Not a failure to retry — a state to recover from,
        # by manual import or opt-in ASR.
        storage.fail(job.id, error_class=error_class, error_summary=result.error_summary)
        storage.advance_video_state(job.subject_id, VideoState.NEEDS_TRANSCRIPT)
        report.not_found += 1
        return True

    retry_in = RETRY_BACKOFF if result.status is TranscriptStatus.RETRYABLE_ERROR else None
    state = storage.fail(
        job.id,
        error_class=error_class,
        error_summary=result.error_summary,
        retry_in=retry_in,
    )
    if state.value == "failed":
        storage.advance_video_state(job.subject_id, VideoState.FAILED_TERMINAL)
        report.failed += 1
    return True


@dataclass
class EnrichmentReport:
    claimed: int = 0
    written: int = 0
    cached: int = 0
    failed: int = 0
    proposals: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


def _classify_llm_failure(exc: Exception) -> tuple[ErrorClass, timedelta | None]:
    """Map an LLM adapter's exception onto the shared taxonomy and a retry policy.

    A provider's own exception type must not escape the adapter boundary, and it
    must not escape *this function* either: an unhandled adapter error takes the
    whole daemon down with it. That is not hypothetical — a Hermes exit 4 (the
    provider returned non-JSON) crash-looped the worker nineteen times on
    2026-07-20 because `HermesError` was simply absent from the except clause,
    so systemd restarted, claimed the next job, and died again.

    `retry_in=None` means terminal: do not spend more attempts on something that
    will fail identically next time.
    """
    if isinstance(exc, HermesUsageError):
        # Bad flags, a rejected reasoning effort, an oversized prompt — the call
        # never reached the provider and the next attempt would be identical.
        # Fail terminally so the operator sees it instead of watching the retry
        # budget drain.
        return ErrorClass.UNKNOWN, None
    if isinstance(exc, HermesProviderError):
        # Network, auth, capacity, or the provider's own timeout. Genuinely
        # transient, so it keeps its retry budget.
        return ErrorClass.NETWORK, RETRY_BACKOFF
    if isinstance(exc, HermesError):
        # Schema mismatch or an invalid response body. Sampling is not
        # deterministic, so a retry can legitimately succeed where this one did
        # not — but the class records that the *shape* was wrong, not the call.
        return ErrorClass.PARSE_CHANGED, RETRY_BACKOFF
    if isinstance(exc, CmdUsageError):
        # Bad flags or an oversized prompt — the call never reached the
        # provider. Fail terminally so the operator sees it.
        return ErrorClass.UNKNOWN, None
    if isinstance(exc, CmdProviderError):
        # Network, auth, capacity, or the provider's own timeout. Genuinely
        # transient, so it keeps its retry budget.
        return ErrorClass.NETWORK, RETRY_BACKOFF
    if isinstance(exc, CmdError):
        # Schema mismatch or non-JSON response. Retryable via sampling.
        return ErrorClass.PARSE_CHANGED, RETRY_BACKOFF
    if isinstance(exc, ZcodeUsageError):
        # Bad config (no zai apiKey), oversized prompt — the call never
        # reached the provider. Fail terminally so the operator sees it.
        return ErrorClass.UNKNOWN, None
    if isinstance(exc, ZcodeProviderError):
        # Network, auth, capacity, timeout, or a non-idle projection.
        # Genuinely transient, so it keeps its retry budget.
        return ErrorClass.NETWORK, RETRY_BACKOFF
    if isinstance(exc, ZcodeError):
        # Schema mismatch or non-JSON response. Retryable via sampling.
        return ErrorClass.PARSE_CHANGED, RETRY_BACKOFF
    # Codex and validation failures keep the behaviour they have always had.
    return ErrorClass.UNKNOWN, RETRY_BACKOFF


def process_enrichment_job(
    storage: Storage,
    job: Job,
    llm: LlmProvider,
    *,
    report: EnrichmentReport,
) -> None:
    """Summarize one video in a single structured call."""
    transcript = storage.latest_transcript(job.subject_id)
    if transcript is None:
        storage.fail(job.id, error_class=ErrorClass.UNKNOWN, error_summary="no transcript")
        report.failed += 1
        return

    identity = storage.video_identity(job.subject_id)
    title = storage.video_title(job.subject_id)
    duration_ms = identity[1] if identity else None

    # The cache key is checked before spending anything: an unchanged transcript
    # must never buy a second call (FR-005).
    existing = storage.find_artifact(
        video_id=job.subject_id,
        artifact_type=ARTIFACT_TYPE,
        input_hash=transcript.transcript_hash,
        prompt_version=PROMPT_VERSION,
        taxonomy_version=BOOTSTRAP_TAXONOMY_VERSION,
    )
    if existing is not None:
        storage.complete(job.id)
        storage.advance_video_state(job.subject_id, VideoState.COMPLETE)
        report.cached += 1
        return

    prompt = build_prompt(transcript.segments, title=title, duration_ms=duration_ms)
    try:
        response = llm.structured_output(prompt, OUTPUT_SCHEMA)
        output = validate(dict(response.output), transcript_end_ms=transcript.segments[-1].end_ms)
    except (CodexError, HermesError, CmdError, ZcodeError, EnrichmentError) as exc:
        error_class, retry_in = _classify_llm_failure(exc)
        storage.fail(
            job.id,
            error_class=error_class,
            error_summary=str(exc)[:500],
            retry_in=retry_in,
        )
        report.failed += 1
        return

    storage.save_artifact(
        video_id=job.subject_id,
        artifact_type=ARTIFACT_TYPE,
        input_hash=transcript.transcript_hash,
        model=llm.model,
        provider=llm.name,
        prompt_version=PROMPT_VERSION,
        schema_version=SCHEMA_VERSION,
        taxonomy_version=BOOTSTRAP_TAXONOMY_VERSION,
        output=output,
        model_options=llm.model_options,
        input_tokens=response.input_tokens,
        output_tokens=response.output_tokens,
    )

    # Topics are candidates, never nodes. They queue for batch review, where a
    # decision has enough evidence to be worth making.
    for topic in output.get("topics") or []:
        _, created = storage.record_proposal(
            taxonomy_version=BOOTSTRAP_TAXONOMY_VERSION,
            axis=TaxonomyAxis.TOPIC,
            proposed_name=str(topic),
        )
        if created:
            report.proposals += 1

    storage.complete(job.id)
    storage.advance_video_state(job.subject_id, VideoState.COMPLETE)
    report.written += 1
    report.input_tokens += response.input_tokens or 0
    report.output_tokens += response.output_tokens or 0


def run_enrichment_worker(
    storage: Storage,
    llm: LlmProvider,
    *,
    max_jobs: int,
    owner: str = "worker-1",
    commit: Callable[[], None] = lambda: None,
    on_job_start: Callable[[Job], None] = lambda _job: None,
) -> EnrichmentReport:
    report = EnrichmentReport()

    for _ in range(max_jobs):
        job = storage.claim(job_type="enrich_video", owner=owner)
        if job is None:
            break
        report.claimed += 1
        # Make the running claim visible before the long LLM call. A crash can
        # then be observed and recovered through the existing lease.
        commit()
        _job_log(
            "job_started",
            job,
            queue="enrich_video",
            provider=llm.name,
            model=llm.model,
        )
        on_job_start(job)
        process_enrichment_job(storage, job, llm, report=report)
        _job_log(
            "job_finished",
            job,
            queue="enrich_video",
            provider=llm.name,
            model=llm.model,
            state=_stored_job_state(storage, job.id),
        )
        commit()

    return report


def run_transcript_worker(
    storage: Storage,
    providers: list[TranscriptProvider],
    *,
    languages: list[str],
    max_jobs: int,
    owner: str = "worker-1",
    sleep: Callable[[float], object] = time.sleep,
    jitter: Callable[[float, float], float] = random.uniform,
    commit: Callable[[], None] = lambda: None,
    on_job_start: Callable[[Job], None] = lambda _job: None,
    probe_video_id: str | None = None,
) -> WorkerReport:
    """Claim up to `max_jobs` fetch jobs, paced, stopping on a block.

    Each job commits on its own so an interrupted run keeps what it already
    fetched — the batch is restartable, and re-running skips what landed.

    `probe_video_id` is the single source of truth for the rate-limit probe:
    when set, a third (or later) `RATE_LIMITED` in this run triggers one
    cheap request through the primary provider before opening the breaker.
    None disables the probe and escalates straight to the BLOCKED policy.
    """
    report = WorkerReport()
    rate_state = _RateLimitState()

    for index in range(max_jobs):
        job = storage.claim(job_type="fetch_transcript", owner=owner)
        if job is None:
            break
        report.claimed += 1
        commit()
        provider_names = ",".join(provider.name for provider in providers)
        _job_log(
            "job_started",
            job,
            queue="fetch_transcript",
            provider=provider_names,
        )
        on_job_start(job)

        if index > 0:
            sleep(_sleep_seconds(jitter))

        keep_going = process_transcript_job(
            storage,
            job,
            providers,
            languages,
            sleep=sleep,
            jitter=jitter,
            report=report,
            rate_state=rate_state,
            probe_video_id=probe_video_id,
        )
        _job_log(
            "job_finished",
            job,
            queue="fetch_transcript",
            provider=provider_names,
            state=_stored_job_state(storage, job.id),
        )
        commit()
        if not keep_going:
            break

    return report


def process_metadata_job(
    storage: Storage,
    job: Job,
    provider: MetadataProvider,
    *,
    report: WorkerReport,
    rate_state: _RateLimitState,
) -> bool:
    """Fetch one video's title and publisher. Returns False when the run must stop.

    Metadata is orthogonal to the transcript/enrichment state machine, so a
    success or failure here never moves `VideoState`; it only fills the publisher
    columns. The block handling mirrors the transcript worker because it shares an
    origin surface: a refusal parks the whole queue rather than the next caller
    walking back into it. The transcript-style split (BLOCKED vs RATE_LIMITED)
    still applies, but there is no probe here — the metadata provider is a
    different network surface and a probe is not justified for it.
    """
    identity = storage.video_identity(job.subject_id)
    if identity is None:
        storage.fail(job.id, error_class=ErrorClass.UNKNOWN, error_summary="video row missing")
        report.failed += 1
        return True
    youtube_id, _ = identity

    result = provider.fetch(youtube_id)

    if result.error_class in BLOCKING_ERRORS:
        return _handle_blocking_outcome(
            storage,
            job,
            error_class=result.error_class or ErrorClass.UNKNOWN,
            provider=result.provider,
            error_summary=result.error_summary,
            providers=[],
            languages=[],
            sleep=lambda _seconds: None,
            jitter=lambda _low, _high: 0.0,
            rate_state=rate_state,
            report=report,
            probe_video_id=None,
        )

    if result.status is TranscriptStatus.FOUND:
        assert result.metadata is not None
        storage.set_video_metadata(
            job.subject_id,
            title=result.metadata.title,
            channel_title=result.metadata.channel_title,
            channel_id=result.metadata.channel_id,
        )
        storage.complete(job.id)
        report.stored += 1
        return True

    error_class = result.error_class or ErrorClass.UNKNOWN
    report.errors[error_class.value] = report.errors.get(error_class.value, 0) + 1

    if result.status is TranscriptStatus.NOT_FOUND:
        # Private, removed or embedding-disabled: no title to fetch, not a retry.
        storage.fail(job.id, error_class=error_class, error_summary=result.error_summary)
        report.not_found += 1
        return True

    retry_in = RETRY_BACKOFF if result.status is TranscriptStatus.RETRYABLE_ERROR else None
    state = storage.fail(
        job.id, error_class=error_class, error_summary=result.error_summary, retry_in=retry_in
    )
    if state.value == "failed":
        report.failed += 1
    return True


def run_metadata_worker(
    storage: Storage,
    provider: MetadataProvider,
    *,
    max_jobs: int,
    owner: str = "worker-1",
    sleep: Callable[[float], object] = time.sleep,
    jitter: Callable[[float, float], float] = random.uniform,
    commit: Callable[[], None] = lambda: None,
    on_job_start: Callable[[Job], None] = lambda _job: None,
) -> WorkerReport:
    """Claim up to `max_jobs` metadata jobs, paced, stopping on a block."""
    report = WorkerReport()
    rate_state = _RateLimitState()

    for index in range(max_jobs):
        job = storage.claim(job_type=FETCH_METADATA, owner=owner)
        if job is None:
            break
        report.claimed += 1
        commit()
        _job_log(
            "job_started",
            job,
            queue=FETCH_METADATA,
            provider=provider.name,
        )
        on_job_start(job)

        if index > 0:
            sleep(_sleep_seconds(jitter))

        keep_going = process_metadata_job(
            storage, job, provider, report=report, rate_state=rate_state
        )
        _job_log(
            "job_finished",
            job,
            queue=FETCH_METADATA,
            provider=provider.name,
            state=_stored_job_state(storage, job.id),
        )
        commit()
        if not keep_going:
            break

    return report


def process_source_sync_job(
    storage: Storage,
    job: Job,
    provider: DiscoveryProvider,
    *,
    report: WorkerReport,
    rate_state: _RateLimitState,
) -> bool:
    """Discover one playlist and enqueue only videos new to the library."""
    playlist_ref = storage.playlist_ref(job.subject_id)
    if playlist_ref is None:
        storage.fail(job.id, error_class=ErrorClass.UNKNOWN, error_summary="playlist row missing")
        report.failed += 1
        return True

    try:
        sync_report = sync_source(
            storage,
            provider,
            playlist_id=job.subject_id,
            playlist_ref=playlist_ref,
        )
    except DiscoveryError as error:
        if error.error_class in BLOCKING_ERRORS:
            # No probe on this path: the discovery provider is a different
            # network surface (playlist enumeration) and a probe is not
            # justified for it. The BLOCKED / RATE_LIMITED split still
            # applies, so a soft 429 here no longer parks the queue for
            # six hours.
            return _handle_blocking_outcome(
                storage,
                job,
                error_class=error.error_class,
                provider=provider.name,
                error_summary=str(error),
                providers=[],
                languages=[],
                sleep=lambda _seconds: None,
                jitter=lambda _low, _high: 0.0,
                rate_state=rate_state,
                report=report,
                probe_video_id=None,
            )

        retryable = error.error_class in {ErrorClass.NETWORK, ErrorClass.UNKNOWN}
        state = storage.fail(
            job.id,
            error_class=error.error_class,
            error_summary=str(error),
            retry_in=RETRY_BACKOFF if retryable else None,
        )
        report.errors[error.error_class.value] = (
            report.errors.get(error.error_class.value, 0) + 1
        )
        if state.value == "failed":
            report.failed += 1
        return True

    storage.complete(job.id)
    report.stored += sync_report.seen
    return True


def run_source_sync_worker(
    storage: Storage,
    provider: DiscoveryProvider,
    *,
    max_jobs: int,
    owner: str = "worker-1",
    commit: Callable[[], None] = lambda: None,
    on_job_start: Callable[[Job], None] = lambda _job: None,
) -> WorkerReport:
    report = WorkerReport()
    rate_state = _RateLimitState()
    for _ in range(max_jobs):
        job = storage.claim(job_type=SYNC_SOURCE, owner=owner)
        if job is None:
            break
        report.claimed += 1
        commit()
        _job_log(
            "job_started",
            job,
            queue=SYNC_SOURCE,
            provider=provider.name,
        )
        on_job_start(job)
        keep_going = process_source_sync_job(
            storage, job, provider, report=report, rate_state=rate_state
        )
        _job_log(
            "job_finished",
            job,
            queue=SYNC_SOURCE,
            provider=provider.name,
            state=_stored_job_state(storage, job.id),
        )
        commit()
        if not keep_going:
            break
    return report


def _stop_requested(stop: Callable[[], bool] | object | None) -> bool:
    if stop is None:
        return False
    is_set = getattr(stop, "is_set", None)
    if callable(is_set):
        return bool(is_set())
    if callable(stop):
        return bool(stop())
    raise TypeError("stop must be a callable or an Event-like object")


def _sleep_with_heartbeats(
    storage: Storage,
    *,
    worker_id: str,
    seconds: float,
    heartbeat_every: float,
    note: str,
    sleep: Callable[[float], object],
    stop: Callable[[], bool] | object | None,
) -> None:
    """Sleep without letting the worker's heartbeat become stale."""
    remaining = seconds
    while remaining > 0 and not _stop_requested(stop):
        chunk = min(remaining, heartbeat_every)
        sleep(chunk)
        remaining -= chunk
        if _stop_requested(stop):
            break
        storage.upsert_heartbeat(worker_id, note=note)
        storage.commit()


def run_daemon(
    storage: Storage,
    *,
    providers: list[TranscriptProvider],
    llm: LlmProvider,
    metadata_provider: MetadataProvider,
    worker_id: str,
    poll_interval: float,
    discovery_provider: DiscoveryProvider | None = None,
    jitter: Callable[[float, float], float] = random.uniform,
    sleep: Callable[[float], object] = time.sleep,
    stop: Callable[[], bool] | object | None = None,
    heartbeat_every: float = DEFAULT_HEARTBEAT_SECONDS,
    languages: list[str] | None = None,
) -> None:
    """Drain small passes from every queue until a clean stop is requested.

    A heartbeat is committed before and after every possible job. This is
    deliberately enough for the first daemon milestone: a long provider or LLM
    call is bracketed without adding a heartbeat thread that could outlive it.
    """
    if poll_interval <= 0:
        raise ValueError("poll_interval must be greater than zero")
    if heartbeat_every <= 0:
        raise ValueError("heartbeat_every must be greater than zero")

    transcript_languages = languages or ["en"]
    idle_delay = poll_interval
    idle_cap = max(poll_interval, DAEMON_MAX_IDLE_SECONDS)

    def heartbeat(*, queue: str | None = None, note: str | None = None) -> None:
        storage.upsert_heartbeat(worker_id, queue=queue, note=note)
        storage.commit()

    heartbeat(note="starting")
    print(f"worker event=daemon_started worker_id={worker_id}", flush=True)

    while not _stop_requested(stop):
        claimed = 0
        provider_work_since_pace = False
        stopped_between_jobs = False

        queues = (
            ("sync_source", "transcript", "metadata", "enrichment")
            if discovery_provider is not None
            else ("transcript", "metadata", "enrichment")
        )
        for queue in queues:
            if _stop_requested(stop):
                stopped_between_jobs = True
                break

            if queue in {"sync_source", "transcript", "metadata"} and provider_work_since_pace:
                heartbeat(note="pacing")
                _sleep_with_heartbeats(
                    storage,
                    worker_id=worker_id,
                    seconds=_sleep_seconds(jitter),
                    heartbeat_every=heartbeat_every,
                    note="pacing",
                    sleep=sleep,
                    stop=stop,
                )
                provider_work_since_pace = False
                if _stop_requested(stop):
                    stopped_between_jobs = True
                    break

            # The queue helper claims at most one job. Writing immediately before
            # it means a long provider/model call is visible as work on this queue.
            heartbeat(queue=queue, note="polling")
            if _stop_requested(stop):
                stopped_between_jobs = True
                break

            # Read once per tick so an operator can change the setting without
            # restarting the daemon. A deliberately unset probe is silent; a
            # broken settings read is logged and falls through to "no probe".
            probe_video_id = _safe_load_probe_video_id(storage, queue="transcript")

            if queue == "sync_source":
                assert discovery_provider is not None
                report = run_source_sync_worker(
                    storage,
                    discovery_provider,
                    max_jobs=DAEMON_JOBS_PER_QUEUE,
                    owner=worker_id,
                    commit=storage.commit,
                    on_job_start=lambda _job: heartbeat(queue=queue, note="running"),
                )
            elif queue == "transcript":
                report = run_transcript_worker(
                    storage,
                    providers,
                    languages=transcript_languages,
                    max_jobs=DAEMON_JOBS_PER_QUEUE,
                    owner=worker_id,
                    sleep=sleep,
                    jitter=jitter,
                    commit=storage.commit,
                    on_job_start=lambda _job: heartbeat(queue=queue, note="running"),
                    probe_video_id=probe_video_id,
                )
            elif queue == "metadata":
                report = run_metadata_worker(
                    storage,
                    metadata_provider,
                    max_jobs=DAEMON_JOBS_PER_QUEUE,
                    owner=worker_id,
                    sleep=sleep,
                    jitter=jitter,
                    commit=storage.commit,
                    on_job_start=lambda _job: heartbeat(queue=queue, note="running"),
                )
            else:
                report = run_enrichment_worker(
                    storage,
                    llm,
                    max_jobs=DAEMON_JOBS_PER_QUEUE,
                    owner=worker_id,
                    commit=storage.commit,
                    on_job_start=lambda _job: heartbeat(queue=queue, note="running"),
                )

            claimed += report.claimed
            if queue in {"sync_source", "transcript", "metadata"} and report.claimed:
                provider_work_since_pace = True
            if report.claimed:
                note = "blocked" if getattr(report, "blocked", False) else "processed"
                heartbeat(queue=queue, note=note)

        if stopped_between_jobs:
            break

        if claimed:
            if provider_work_since_pace:
                heartbeat(note="pacing")
                _sleep_with_heartbeats(
                    storage,
                    worker_id=worker_id,
                    seconds=_sleep_seconds(jitter),
                    heartbeat_every=heartbeat_every,
                    note="pacing",
                    sleep=sleep,
                    stop=stop,
                )
                if _stop_requested(stop):
                    break
            idle_delay = poll_interval
            heartbeat(note="active")
            continue

        heartbeat(note="idle")
        sleep_seconds = min(
            idle_cap,
            max(0.0, jitter(idle_delay * 0.9, idle_delay * 1.1)),
        )
        print(f"worker event=idle next_poll_seconds={sleep_seconds:.1f}", flush=True)
        _sleep_with_heartbeats(
            storage,
            worker_id=worker_id,
            seconds=sleep_seconds,
            heartbeat_every=heartbeat_every,
            note="idle",
            sleep=sleep,
            stop=stop,
        )
        idle_delay = min(idle_delay * 2, idle_cap)

    heartbeat(note="stopped")
    print(f"worker event=daemon_stopped worker_id={worker_id}", flush=True)
