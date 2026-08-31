"""Mapping upstream noise onto the shared error taxonomy.

Adapters never let a provider's own exception escape. The caller's decision
differs per class — `not_available` will not become available by asking again,
while `rate_limited` will — so collapsing them into "it failed" is what turns a
soft block into a ban.

The diagnostic the worker writes to `jobs.error_summary` is a *whitelist*
emission, not a sanitised echo. Anything we do not explicitly trust
(provider, class, matched signal token, recognised exception class) is
dropped. The 2026-07-20 follow-up caught the previous goal's sanitiser
echoing yt-dlp's `[youtube] <id>:` form unchanged because the
`?v=<id>` regex did not cover the bare-id shape that yt-dlp actually
prints. The right fix is not a stronger sanitiser — it is to stop
echoing raw text at all in the UNKNOWN path.
"""

from __future__ import annotations

import re

from video_library.models import ErrorClass

# Exception class names we trust enough to put in a diagnostic. A bare
# alphanumeric fragment is *not* trusted: the previous goal's regex
# `[A-Za-z0-9_-]{11}` would happily consume a hex string. Recognising
# a class by name (a Python convention) is the only safe path.
_RECOGNISED_EXCEPTIONS: frozenset[str] = frozenset({
    "TimeoutError",
    "ConnectionError",
    "ConnectionResetError",
    "ConnectionRefusedError",
    "DNSError",
    "SSLError",
    "ProtocolError",
    "ChunkedEncodingError",
    "ContentDecodingError",
    "RequestException",
    "HTTPError",
    "TooManyRedirects",
    "MissingSchema",
    "InvalidURL",
    "ValueError",
    "KeyError",
    "OSError",
    "JSONDecodeError",
})

# Strip things that would make the diagnostic an identifier, in the
# matched-signal path's neighbourhood. The sanitiser is now only used
# for matched-signal contexts that mention extra context we want to
# keep; the UNKNOWN path is a whitelist.
_URL = re.compile(r"https?://\S+", re.IGNORECASE)
_VIDEO_ID = re.compile(r"[?&]v=[A-Za-z0-9_\-]{6,}")
_YT_DLP_BARE_ID = re.compile(r"\[youtube\]\s+([A-Za-z0-9_\-]{11})\s*:")
_YT_BARE_ID = re.compile(r"\byoutu\.be/([A-Za-z0-9_\-]{11})\b")
_PATH = re.compile(r"/[\w./\-]+\.(?:py|log|tmp|json|vtt|info\.json)\b", re.IGNORECASE)
_BYTES = re.compile(r"b(['\"]).*?\1")
_BOUND = 200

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


def first_matched_token(message: str) -> str | None:
    """The first signal token that would have classified `message`, if any.

    Order matches `_SIGNALS`, so a 429 mentioning "unavailable" returns "429".
    A miss returns None (caller decides whether to fall back to a sanitised
    line of the original text).
    """
    value = message.lower()
    for _, tokens in _SIGNALS:
        for token in tokens:
            if token in value:
                return token
    return None


def _strip_id_shapes(text: str) -> str:
    """Replace every known id-bearing shape with a placeholder.

    This is a defence-in-depth helper, not the primary defence: the
    UNKNOWN-path diagnostic does not echo raw text at all. The matched-
    signal path *does* echo a small extra context when the token's class
    is helpful (e.g. `"timeout"` plus the exception class), so this
    helper runs there to make sure no id survives in the wrapped tail.
    """
    cleaned = _URL.sub("<url>", text)
    cleaned = _YT_DLP_BARE_ID.sub("[youtube] <id>:", cleaned)
    cleaned = _YT_BARE_ID.sub("youtu.be/<id>", cleaned)
    cleaned = _VIDEO_ID.sub("", cleaned)
    cleaned = _PATH.sub("<path>", cleaned)
    cleaned = _BYTES.sub("", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _recognised_exception_name(text: str) -> str | None:
    """First class name from `_RECOGNISED_EXCEPTIONS` mentioned in `text`.

    Order is alphabetical (frozenset iteration is stable for a given
    build), but the call sites do not rely on order — a present class
    name is what matters. None if nothing matches.
    """
    for name in sorted(_RECOGNISED_EXCEPTIONS):
        if name in text:
            return name
    return None


def diagnostic_for(message: str, error_class: ErrorClass) -> str:
    """Build a short, identifier-free diagnostic for the `error_summary` column.

    Whitelist, not sanitiser:

    - When the matched signal path classified the message, emit the
      class prefix plus the matched signal token. The signal token is a
      short, recognisable string from `_SIGNALS` (e.g. `"429"`,
      `"ipblocked"`), not raw upstream text.
    - When the message is unclassified (`UNKNOWN`), the diagnostic is
      the class prefix plus — at most — a recognised exception class
      name. No raw text echo. The 2026-07-20 follow-up caught the
      previous goal's `_sanitise` echoing yt-dlp's `[youtube] <id>:`
      form unchanged: a sanitiser that tries to remove "all identifiers"
      will miss the next shape, but a whitelist that never echoes raw
      text cannot leak one in the first place.
    - The result is always bounded to `_BOUND` characters and never
      contains a video id, a tempdir, or a `b'...'` repr.
    """
    token = first_matched_token(message)
    if token is not None:
        return f"{error_class.value}:{token}"[:_BOUND]

    # UNKNOWN path. Whitelist: recognised exception class name only.
    exc_name = _recognised_exception_name(message)
    if exc_name is not None:
        return f"{error_class.value}:{exc_name}"[:_BOUND]

    return error_class.value[:_BOUND]
