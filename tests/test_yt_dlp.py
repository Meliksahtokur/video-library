"""The classified-failure path of the yt-dlp adapter must carry evidence.

The 2026-07-20 incident logged `"yt_dlp: yt_dlp"` as the breaker reason —
the same word as the provider name. An operator looking at the `jobs` table
could not tell apart an HTTP 429 from a parse change without re-running
the call. The fix is a real diagnostic: the matched signal token (or a
sanitised tail) plus the class, identifier-free and length-bounded.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from video_library.adapters import yt_dlp
from video_library.adapters.yt_dlp import YtDlpSubtitleProvider
from video_library.models import ErrorClass, TranscriptResult, TranscriptStatus


@dataclass
class _FakeCompleted:
    """Stand-in for `subprocess.CompletedProcess` with the fields we read."""

    stdout: str = ""
    stderr: str = ""
    returncode: int = 1


def test_429_failure_carries_a_real_diagnostic_not_the_provider_name() -> None:
    """The breaker reason is now distinguishable at a glance."""
    completed = _FakeCompleted(
        stderr="HTTP Error 429: Too Many Requests for url https://www.youtube.com/watch?v=abc123def456"
    )
    # We are exercising the diagnostic the adapter would write; the rest of
    # the call (subprocess) is the part we have faked. The diagnostic is the
    # whole point of the goal.
    upstream = f"{completed.stdout}\n{completed.stderr}"
    error_class = yt_dlp.classify(upstream)
    diagnostic = yt_dlp.diagnostic_for(upstream, error_class)

    assert error_class is ErrorClass.RATE_LIMITED
    assert diagnostic.startswith("rate_limited:429")
    # No identifier leaks into the diagnostic.
    assert "abc123def456" not in diagnostic
    assert "youtube.com" not in diagnostic
    assert diagnostic != "yt_dlp"


def test_blocked_failure_carries_the_matched_signal() -> None:
    completed = _FakeCompleted(stderr="ERROR: RequestBlocked by YouTube")
    upstream = f"{completed.stdout}\n{completed.stderr}"
    error_class = yt_dlp.classify(upstream)
    diagnostic = yt_dlp.diagnostic_for(upstream, error_class)

    assert error_class is ErrorClass.BLOCKED
    assert "requestblocked" in diagnostic


def test_unknown_failure_falls_back_to_sanitised_text() -> None:
    completed = _FakeCompleted(
        stderr="Some opaque upstream line https://example.com/?v=zzzz9999xxx"
    )
    upstream = f"{completed.stdout}\n{completed.stderr}"
    error_class = yt_dlp.classify(upstream)
    diagnostic = yt_dlp.diagnostic_for(upstream, error_class)

    assert error_class is ErrorClass.UNKNOWN
    assert "zzzz9999xxx" not in diagnostic
    assert "example.com" not in diagnostic


def test_diagnostic_length_is_bounded() -> None:
    completed = _FakeCompleted(stderr="something happened " * 200)
    upstream = f"{completed.stdout}\n{completed.stderr}"
    diagnostic = yt_dlp.diagnostic_for(upstream, yt_dlp.classify(upstream))
    assert len(diagnostic) <= 200


@pytest.mark.parametrize(
    "stderr, expected",
    [
        ("HTTP Error 429: Too Many Requests", "rate_limited:429"),
        ("ERROR: RequestBlocked", "blocked:requestblocked"),
        ("ERROR: Sign in to confirm you're not a bot", "blocked:sign in to confirm"),
        ("Timed out waiting for response", "network:timed out"),
    ],
)
def test_classified_failures_never_collapse_to_the_provider_name(
    stderr: str, expected: str
) -> None:
    """Across the breaker-triggering classes, the diagnostic carries the signal."""
    completed = _FakeCompleted(stderr=stderr)
    upstream = f"{completed.stdout}\n{completed.stderr}"
    error_class = yt_dlp.classify(upstream)
    diagnostic = yt_dlp.diagnostic_for(upstream, error_class)
    assert diagnostic.startswith(expected)
    assert diagnostic != "yt_dlp"


def test_fetch_returns_a_transcript_result_with_the_diagnostic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The integration point: the diagnostic reaches the worker.

    We do not need a real subprocess — we just need the post-`classify` branch
    to receive the diagnostic the breaker will see.
    """
    provider = YtDlpSubtitleProvider()
    monkeypatch.setattr(
        "subprocess.run",
        lambda *args, **kwargs: _FakeCompleted(stderr="HTTP Error 429: Too Many Requests"),
    )
    result: TranscriptResult = provider.fetch("any_video", ["en"])
    assert result.status is TranscriptStatus.RETRYABLE_ERROR
    assert result.error_class is ErrorClass.RATE_LIMITED
    assert result.error_summary is not None
    assert result.error_summary.startswith("rate_limited:429")
    assert result.error_summary != "yt_dlp"


def test_unknown_class_diagnostic_strips_bare_video_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The matched-signal path's diagnostic must not leak bare video IDs.

    This is the test the previous goal should have had: yt-dlp's normal
    output is bare IDs (`[youtube] dQw4w9WgXcQ: …`), and the sanitiser
    that only catches the `?v=` URL form lets them through.

    The current text is actually classified as `NOT_AVAILABLE` by
    yt-dlp's own downcast (because `classify()` returns `UNKNOWN` and
    yt-dlp's adapter then maps that to `NOT_AVAILABLE`). The diagnostic
    still has to be identifier-free: the matched-signal path uses
    `_strip_id_shapes` as defence-in-depth, but here `diagnostic_for` is
    called with `NOT_AVAILABLE` and the only signal that matches is
    none — so the result is the class prefix plus, at most, an
    exception name. Either way, no bare id should survive.
    """
    provider = YtDlpSubtitleProvider()
    monkeypatch.setattr(
        "subprocess.run",
        lambda *args, **kwargs: _FakeCompleted(
            stderr=(
                "[youtube] dQw4w9WgXcQ: Downloading webpage\n"
                "[youtube] dQw4w9WgXcQ: Downloading tv client config\n"
                "ERROR: [youtube] dQw4w9WgXcQ: Requested format is not available"
            )
        ),
    )
    result = provider.fetch("dQw4w9WgXcQ", ["en"])
    # yt-dlp downcasts UNKNOWN-classified output to NOT_AVAILABLE; the
    # diagnostic the worker sees is therefore a NOT_AVAILABLE emission.
    # The point of the test is that no bare id survives in the
    # diagnostic, whatever class the adapter chose.
    assert result.error_class is ErrorClass.NOT_AVAILABLE
    assert result.error_summary is not None
    assert "dQw4w9WgXcQ" not in result.error_summary, (
        "a bare video id must not survive in the diagnostic — the previous "
        "goal's guard test only covered the matched-token path, which "
        f"short-circuits before the sanitiser. Got: {result.error_summary!r}"
    )
    assert result.error_summary == "not_available"
