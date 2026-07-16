from video_library.transcript_spike import (
    AttemptResult,
    Segment,
    aggregate,
    normalize_error,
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


def test_blocked_provider_waits_while_other_provider_finishes() -> None:
    current = [0.0]
    calls: list[str] = []
    progress: list[str] = []

    def sleep(seconds: float) -> None:
        current[0] += seconds

    def first(video_id: str, _languages: list[str]) -> AttemptResult:
        calls.append(f"first:{video_id}")
        if calls.count("first:v1") == 1:
            return AttemptResult("retryable_error", "rate_limited")
        return AttemptResult("found", language="en", segments=[Segment(0, 1, "ok")])

    def second(video_id: str, _languages: list[str]) -> AttemptResult:
        calls.append(f"second:{video_id}")
        return AttemptResult("found", language="en", segments=[Segment(0, 1, "ok")])

    providers = run_scheduler(
        [{"youtube_video_id": "v1", "title": "One", "channel": "Maker"},
         {"youtube_video_id": "v2", "title": "Two", "channel": "Maker"}],
        ["en"], 6, 1, 10, 60, {"first": first, "second": second},
        monotonic=lambda: current[0], sleep=sleep, reporter=progress.append,
    )

    assert calls == ["first:v1", "second:v1", "second:v2", "first:v1", "first:v2"]
    assert providers[0]["cooldown_events_seconds"] == [10]
    assert any("WAIT" in event for event in progress)
    assert any("[####" in event and "Maker — One" in event for event in progress)
