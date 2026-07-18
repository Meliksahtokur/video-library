"""The worker: claim, run, close — bounded, paced, and stoppable.

`--once` on purpose (ADR-0003/0007): a run claims a bounded number of jobs and
exits. cron or a systemd timer calls it again. There is no daemon to supervise
and no scheduler to write.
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
from video_library.protocols import LlmProvider, MetadataProvider, TranscriptProvider
from video_library.storage import Job, Storage

FETCH_METADATA = "fetch_metadata"

PACING_MIN_SECONDS = 4.0
PACING_MAX_SECONDS = 8.0
BLOCK_COOLDOWN = timedelta(hours=6)
RETRY_BACKOFF = timedelta(minutes=10)

# A block is provider-wide, so trying the fallback means aiming more traffic at
# the same origin from the same IP that just refused us. These classes stop the
# chain instead of advancing it.
BLOCKING_ERRORS = frozenset({ErrorClass.BLOCKED, ErrorClass.RATE_LIMITED})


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
        storage.defer(job.id, retry_in=BLOCK_COOLDOWN, error_class=result.error_class)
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
        output = validate(
            dict(response.output), transcript_end_ms=transcript.segments[-1].end_ms
        )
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
) -> EnrichmentReport:
    report = EnrichmentReport()

    for _ in range(max_jobs):
        job = storage.claim(job_type="enrich_video", owner=owner)
        if job is None:
            break
        report.claimed += 1
        process_enrichment_job(storage, job, llm, report=report)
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

        if index > 0:
            sleep(_sleep_seconds(jitter))

        keep_going = process_transcript_job(
            storage, job, providers, languages, sleep=sleep, jitter=jitter, report=report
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
        storage.defer(job.id, retry_in=BLOCK_COOLDOWN, error_class=result.error_class)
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
) -> WorkerReport:
    """Claim up to `max_jobs` metadata jobs, paced, stopping on a block."""
    report = WorkerReport()

    for index in range(max_jobs):
        job = storage.claim(job_type=FETCH_METADATA, owner=owner)
        if job is None:
            break
        report.claimed += 1

        if index > 0:
            sleep(_sleep_seconds(jitter))

        keep_going = process_metadata_job(storage, job, provider, report=report)
        commit()
        if not keep_going:
            break

    return report
