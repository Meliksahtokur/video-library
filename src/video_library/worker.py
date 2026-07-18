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

from video_library.adapters.codex import CodexError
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
DAEMON_JOBS_PER_QUEUE = 1
DAEMON_MAX_IDLE_SECONDS = 60.0
DEFAULT_HEARTBEAT_SECONDS = 30.0

# A block is provider-wide, so trying the fallback means aiming more traffic at
# the same origin from the same IP that just refused us. These classes stop the
# chain instead of advancing it.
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


def fetch_with_chain(
    providers: list[TranscriptProvider],
    video_youtube_id: str,
    languages: list[str],
    *,
    sleep: Callable[[float], None],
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
    sleep: Callable[[float], None],
    jitter: Callable[[float, float], float],
    report: WorkerReport,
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
        # an attempt, and stop the run rather than marching the rest of the batch
        # into the same wall.
        storage.defer(
            job.id,
            retry_in=BLOCK_COOLDOWN,
            error_class=result.error_class,
            error_summary=f"{result.provider}: {result.error_summary or result.error_class.value}",
        )
        # Stopping this run is not enough. The block belongs to the provider, not
        # to this job, so every other claimable job has to move too — otherwise the
        # next caller (a cron tick minutes from now) walks right back into it.
        also_deferred = storage.defer_queue(
            job_type=job.job_type,
            retry_in=BLOCK_COOLDOWN,
            error_class=result.error_class,
            exclude_job_id=job.id,
        )
        report.deferred += 1 + also_deferred
        report.circuit_opened_on = result.error_class
        return False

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
    except (CodexError, EnrichmentError) as exc:
        storage.fail(
            job.id,
            error_class=ErrorClass.UNKNOWN,
            error_summary=str(exc)[:500],
            retry_in=RETRY_BACKOFF,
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
    sleep: Callable[[float], None] = time.sleep,
    jitter: Callable[[float, float], float] = random.uniform,
    commit: Callable[[], None] = lambda: None,
    on_job_start: Callable[[Job], None] = lambda _job: None,
) -> WorkerReport:
    """Claim up to `max_jobs` fetch jobs, paced, stopping on a block.

    Each job commits on its own so an interrupted run keeps what it already
    fetched — the batch is restartable, and re-running skips what landed.
    """
    report = WorkerReport()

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
            storage, job, providers, languages, sleep=sleep, jitter=jitter, report=report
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
) -> bool:
    """Fetch one video's title and publisher. Returns False when the run must stop.

    Metadata is orthogonal to the transcript/enrichment state machine, so a
    success or failure here never moves `VideoState`; it only fills the publisher
    columns. The block handling mirrors the transcript worker because it shares an
    origin surface: a refusal parks the whole queue rather than the next caller
    walking back into it.
    """
    identity = storage.video_identity(job.subject_id)
    if identity is None:
        storage.fail(job.id, error_class=ErrorClass.UNKNOWN, error_summary="video row missing")
        report.failed += 1
        return True
    youtube_id, _ = identity

    result = provider.fetch(youtube_id)

    if result.error_class in BLOCKING_ERRORS:
        storage.defer(
            job.id,
            retry_in=BLOCK_COOLDOWN,
            error_class=result.error_class,
            error_summary=f"{result.provider}: {result.error_summary or result.error_class.value}",
        )
        also_deferred = storage.defer_queue(
            job_type=job.job_type,
            retry_in=BLOCK_COOLDOWN,
            error_class=result.error_class,
            exclude_job_id=job.id,
        )
        report.deferred += 1 + also_deferred
        report.circuit_opened_on = result.error_class
        return False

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
    sleep: Callable[[float], None] = time.sleep,
    jitter: Callable[[float, float], float] = random.uniform,
    commit: Callable[[], None] = lambda: None,
    on_job_start: Callable[[Job], None] = lambda _job: None,
) -> WorkerReport:
    """Claim up to `max_jobs` metadata jobs, paced, stopping on a block."""
    report = WorkerReport()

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

        keep_going = process_metadata_job(storage, job, provider, report=report)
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
            storage.defer(
                job.id,
                retry_in=BLOCK_COOLDOWN,
                error_class=error.error_class,
                error_summary=str(error),
            )
            also_deferred = storage.defer_queue(
                job_type=job.job_type,
                retry_in=BLOCK_COOLDOWN,
                error_class=error.error_class,
                exclude_job_id=job.id,
            )
            report.deferred += 1 + also_deferred
            report.circuit_opened_on = error.error_class
            return False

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
        keep_going = process_source_sync_job(storage, job, provider, report=report)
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
