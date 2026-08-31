"""Identifier-free error taxonomy and diagnostic helpers.

The adapters collapse an upstream exception onto one of the shared error
classes and a short diagnostic. The diagnostic lives in the `jobs` table —
a future incident has to read it without re-running anything, which is why
URLs, video IDs, paths, and bytes-repr fragments never survive.
"""

from __future__ import annotations

from video_library.adapters.errors import classify, diagnostic_for, first_matched_token
from video_library.models import ErrorClass


def test_classify_prefers_rate_limited_signals_over_blocked_phrases() -> None:
    # "429" must win; otherwise a soft 429 mentions "unavailable" and gets
    # mis-classified as a missing video. This was the regression that turned
    # soft blocks into bans.
    assert classify("HTTP Error 429: too many requests; video unavailable") is (
        ErrorClass.RATE_LIMITED
    )


def test_classify_falls_through_to_unknown_when_nothing_matches() -> None:
    assert classify("an opaque upstream message") is ErrorClass.UNKNOWN


def test_first_matched_token_returns_the_signal_that_classified_it() -> None:
    assert first_matched_token("HTTP 429 slow down please") == "429"
    assert first_matched_token("RequestBlocked: try again later") == "requestblocked"
    assert first_matched_token("nothing to see here") is None


def test_diagnostic_for_uses_the_matched_token_for_known_classes() -> None:
    # The signal survives at a glance, the class prefix prevents ambiguity,
    # and no identifier leaks in.
    text = "HTTP Error 429: too many requests for https://www.youtube.com/watch?v=abc123def45"
    diagnostic = diagnostic_for(text, ErrorClass.RATE_LIMITED)
    assert diagnostic == "rate_limited:429"


def test_diagnostic_for_uses_whitelist_in_unknown_path() -> None:
    """The UNKNOWN path emits the class prefix plus, at most, an exception class name.

    No raw text echo. The previous goal's `_sanitise` echoed upstream
    text after a regex dance; that dance had a hole (bare `[youtube] <id>:`
    form), and the next shape yt-dlp prints will find another one. A
    whitelist that never echoes raw text cannot leak.
    """
    text = (
        "Traceback (most recent call last):\n"
        "  File \"/tmp/video-library/yt_dlp.json\", line 1\n"
        "    b'some bytes payload'\n"
        "an opaque upstream message"
    )
    diagnostic = diagnostic_for(text, ErrorClass.UNKNOWN)
    # No path, no bytes-repr, no newline, no raw text echo.
    assert "/tmp" not in diagnostic
    assert "b'" not in diagnostic
    assert "\n" not in diagnostic
    assert "opaque upstream" not in diagnostic
    # Recognised exception names that appear in the text survive, but
    # the raw surrounding text does not. There is no recognised name
    # here, so the diagnostic is just the class prefix.
    assert diagnostic == "unknown"


def test_diagnostic_for_respects_the_length_bound() -> None:
    text = "noise " * 500
    assert len(diagnostic_for(text, ErrorClass.UNKNOWN)) <= 200


def test_diagnostic_for_an_empty_string_returns_just_the_class() -> None:
    assert diagnostic_for("", ErrorClass.NOT_AVAILABLE) == "not_available"


def test_unknown_diagnostic_does_not_contain_a_bare_id() -> None:
    """The UNKNOWN path is a whitelist. yt-dlp's `[youtube] <id>:` form is raw text.

    The previous goal's `_sanitise` only caught `?v=<id>`. yt-dlp's normal
    output is bare IDs in `[youtube] <id>:` form, and the regex did not
    cover that shape. The new diagnostic is a whitelist, so the shape
    does not matter: no recognised exception class is in this text, and
    the result is just the class prefix.
    """
    text = (
        "[youtube] dQw4w9WgXcQ: Downloading webpage\n"
        "[youtube] dQw4w9WgXcQ: Downloading tv client config\n"
        "ERROR: [youtube] dQw4w9WgXcQ: Requested format is not available"
    )
    diagnostic = diagnostic_for(text, ErrorClass.UNKNOWN)
    assert "dQw4w9WgXcQ" not in diagnostic
    assert "[youtube]" not in diagnostic
    assert diagnostic == "unknown"


def test_unknown_diagnostic_emits_a_recognised_exception_name() -> None:
    """Whitelist emission: class prefix + recognised exception class name.

    The point of the new shape is that we only emit a known set of tokens
    in the UNKNOWN path: the exception class name (when present and
    recognisable) and nothing else. A bare 11-char run is never trusted.
    `JSONDecodeError` is recognised but is not a `_SIGNALS` token, so
    this test exercises the whitelist branch, not the matched-signal
    branch.
    """
    text = "Traceback: JSONDecodeError at /tmp/foo.py line 1"
    diagnostic = diagnostic_for(text, ErrorClass.UNKNOWN)
    assert "/tmp" not in diagnostic
    assert "Traceback" not in diagnostic
    assert diagnostic == "unknown:JSONDecodeError"


def test_unknown_diagnostic_does_not_echo_unrecognised_text() -> None:
    """No recognisable exception class, no raw text.

    The UNKNOWN path is a whitelist, not a sanitised echo. A bare
    alphanumeric fragment that does not match any whitelist shape is
    dropped, not echoed.
    """
    text = "deadbeef1234abcdef5678 cannot be parsed"
    diagnostic = diagnostic_for(text, ErrorClass.UNKNOWN)
    assert diagnostic == "unknown"


def test_diagnostic_for_strips_video_ids_from_matched_signal_text() -> None:
    """The matched-signal path uses `_strip_id_shapes` on any extra context it appends.

    `_strip_id_shapes` covers the bare-id shapes yt-dlp prints. The
    matched-signal path itself only emits the class prefix and the
    matched signal token, so the strip is a defence-in-depth check
    that future additions to the matched path cannot re-introduce a
    leak. With no extra context, the result is the class prefix + token.
    """
    text = "?v=abc123def456&t=42 timed out"
    diagnostic = diagnostic_for(text, ErrorClass.NETWORK)
    assert "abc123def456" not in diagnostic
    assert diagnostic == "network:timed out"
