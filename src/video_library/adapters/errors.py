"""Mapping upstream noise onto the shared error taxonomy.

Adapters never let a provider's own exception escape. The caller's decision
differs per class — `not_available` will not become available by asking again,
while `rate_limited` will — so collapsing them into "it failed" is what turns a
soft block into a ban.
"""

from __future__ import annotations

from video_library.models import ErrorClass

# Ordered: the first match wins, so the more specific signals come first. A 429
# mentioning "unavailable" is a rate limit, not a missing video.
_SIGNALS: list[tuple[ErrorClass, tuple[str, ...]]] = [
    (
        ErrorClass.RATE_LIMITED,
        ("429", "too many requests", "rate limit", "rate-limit"),
    ),
    (
        ErrorClass.BLOCKED,
        (
            "requestblocked",
            "ipblocked",
            "sign in to confirm",
            "not a bot",
            "captcha",
            "access denied",
            "po token",
            "potoken",
        ),
    ),
    (
        ErrorClass.AUTH_REQUIRED,
        ("login required", "private video", "members-only", "age restricted", "age-restricted"),
    ),
    (
        ErrorClass.NOT_AVAILABLE,
        (
            "no transcript",
            "transcripts are disabled",
            "subtitles are not available",
            "no subtitles",
            "video unavailable",
            "removed by the uploader",
        ),
    ),
    (
        ErrorClass.PARSE_CHANGED,
        ("unable to extract", "unparsable", "unsupported url", "extractor error"),
    ),
    (
        ErrorClass.NETWORK,
        ("timed out", "timeout", "connection", "temporary failure", "network"),
    ),
]


def classify(message: str) -> ErrorClass:
    """Map upstream error text to a stable, identifier-free error class."""
    value = message.lower()
    for error_class, tokens in _SIGNALS:
        if any(token in value for token in tokens):
            return error_class
    return ErrorClass.UNKNOWN
