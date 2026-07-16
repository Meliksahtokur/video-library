from video_library.transcript_spike import (
    AttemptResult,
    Segment,
    aggregate,
    normalize_error,
    parse_duration_label,
    parse_vtt,
    run_scheduler,
    transcript_metrics,
)


def test_parse_vtt_preserves_timestamps_and_text() -> None:
    segments = parse_vtt(
        "WEBVTT\n\n00:00:01.000 --> 00:00:03.500\n<00:00:01.000>Hello\n\n"
        "00:00:04.000 --> 00:00:05.000\nWorld\n"
    )

    assert segments == [Segment(1000, 2500, "Hello"), Segment(4000, 1000, "World")]
    assert transcript_metrics(segments)["reverse_timestamp_count"] == 0


def test_normalize_error_is_stable() -> None:
    assert normalize_error("HTTP Error 429: Too Many Requests") == "rate_limited"
    assert normalize_error("Sign in to confirm you are not a bot") == "blocked"
    assert normalize_error("No subtitles are available") == "not_available"
    assert normalize_error("Unable to extract player response") == "parse_changed"


def test_incomplete_run_keeps_frozen_fixture_as_success_denominator() -> None:
    result = aggregate([
        {"status": "found", "duration_ms": 100, "language": "en", "is_generated": True},
        {"status": "not_run"},
    ])

    assert result["completion_rate"] == 0.5
    assert result["success_rate"] == 0.5


def test_deferred_jobs_are_never_counted_as_attempted() -> None:
    """The earlier harness showed 60/60 while most jobs never ran."""
    result = aggregate([
        {"status": "found", "duration_ms": 100, "attempt_count": 1, "language": "en"},
        {"status": "deferred", "error_class": "blocked", "attempt_count": 0},
        {"status": "deferred", "error_class": "blocked", "attempt_count": 0},
    ])

    assert result["attempted_count"] == 1
    assert result["deferred_count"] == 2
    assert result["completion_rate"] == 1 / 3


def test_block_defers_remaining_jobs_without_sleeping_in_process() -> None:
    current = [0.0]
    calls: list[str] = []
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        current[0] += seconds

    def blocked(video_id: str, _languages: list[str]) -> AttemptResult:
        calls.append(f"blocked:{video_id}")
        return AttemptResult("retryable_error", "rate_limited")

    def healthy(video_id: str, _languages: list[str]) -> AttemptResult:
        calls.append(f"healthy:{video_id}")
        return AttemptResult("found", language="en", segments=[Segment(0, 1, "ok")])

    providers = run_scheduler(
        [{"youtube_video_id": "v1", "title": "One", "channel": "Maker", "duration": "0:10"},
         {"youtube_video_id": "v2", "title": "Two", "channel": "Maker", "duration": "0:10"}],
        ["en"], {"blocked": blocked, "healthy": healthy},
        max_retries=1, monotonic=lambda: current[0], sleep=sleep,
        jitter=lambda low, high: low,
    )

    # The blocked provider is called exactly once, then never again.
    assert calls.count("blocked:v1") == 1
    assert "blocked:v2" not in calls
    # The healthy provider still finishes both videos.
    assert calls.count("healthy:v1") == 1 and calls.count("healthy:v2") == 1
    # No cooldown sleep: only pacing waits, each bounded by the jitter window.
    assert all(seconds <= 4 for seconds in slept)

    blocked_rows = next(item for item in providers if item["provider"] == "blocked")["rows"]
    assert blocked_rows[0]["status"] == "deferred" and blocked_rows[0]["attempt_count"] == 1
    assert blocked_rows[1]["status"] == "deferred" and blocked_rows[1]["attempt_count"] == 0
    assert all("retry_at" in row for row in blocked_rows)
    assert next(item for item in providers if item["provider"] == "blocked")["stopped_for_block"]


def test_pacing_is_jittered_within_the_configured_window() -> None:
    current = [0.0]
    windows: list[tuple[float, float]] = []

    def sleep(seconds: float) -> None:
        current[0] += seconds

    def jitter(low: float, high: float) -> float:
        windows.append((low, high))
        return (low + high) / 2

    def healthy(_video_id: str, _languages: list[str]) -> AttemptResult:
        return AttemptResult("found", language="en", segments=[Segment(0, 1, "ok")])

    run_scheduler(
        [{"youtube_video_id": f"v{index}", "title": "T", "channel": "C"} for index in range(3)],
        ["en"], {"only": healthy},
        pacing_min_seconds=4, pacing_max_seconds=8,
        monotonic=lambda: current[0], sleep=sleep, jitter=jitter,
    )

    # A fixed interval is a machine signature; every wait is drawn from 4–8 s.
    assert windows == [(4, 8), (4, 8)]


def test_truncated_transcript_is_flagged_against_video_duration() -> None:
    # 10 s of captions on a 60 s video: well-formed, but silently truncated.
    short = transcript_metrics([Segment(0, 10_000, "hi")], video_duration_ms=60_000)
    full = transcript_metrics([Segment(0, 58_000, "hi")], video_duration_ms=60_000)

    assert short["truncated_suspected"] is True
    assert full["truncated_suspected"] is False


def test_parse_duration_label_handles_fixture_formats() -> None:
    assert parse_duration_label("30:29") == 1_829_000
    assert parse_duration_label("1:02:03") == 3_723_000
    assert parse_duration_label(None) is None
    assert parse_duration_label("bogus") is None
