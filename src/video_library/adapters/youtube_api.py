"""The `youtube-transcript-api` adapter — the primary provider (ADR-0002).

Primary on ban surface, not speed: it reaches timedtext in three requests per
video — GET `/watch` to scrape the InnerTube API key, POST `/youtubei/v1/player`
as the ANDROID client, then GET the caption `baseUrl` — while yt-dlp still issues
more requests for captions.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

import requests

from video_library.adapters.errors import classify
from video_library.models import (
    ErrorClass,
    Segment,
    TranscriptResult,
    TranscriptStatus,
)

PROVIDER = "youtube_transcript_api"
_HTTP_STATUS = re.compile(r"(?<!\d)([45]\d\d)(?!\d)")

# A stalled HTTPS socket to Google held the only queue slot for over seven
# minutes on 2026-07-20, because a bare `requests.Session` has no default
# timeout — `timeout` is a per-call argument to `Session.request()`. The
# connect window is generous; the read window is well under the 15-minute
# job lease so a real stall does not eat a slot. Deliberate starting value;
# observable via worker logs and revisitable on the next incident.
TRANSCRIPT_HTTP_TIMEOUT_SECONDS: tuple[float, float] = (5.0, 30.0)


def request_diagnostic(error: Exception) -> str:
    """Keep the exception type and HTTP status without persisting upstream noise."""
    status = _HTTP_STATUS.search(str(error))
    suffix = f":http_{status.group(1)}" if status else ""
    return f"{type(error).__name__}{suffix}"


class _TimeoutSession(requests.Session):
    """`requests.Session` that defaults to a bounded connect/read timeout.

    `setdefault` lets an explicit per-call timeout (e.g. a one-shot probe) still
    win, while a long-lived batch session picks up the default automatically.
    The default is injected only into the kwargs; we never re-route the call,
    so the underlying connection pool and cookie jar survive.
    """

    def request(self, *args: Any, **kwargs: Any) -> requests.Response:  # type: ignore[override]
        kwargs.setdefault("timeout", TRANSCRIPT_HTTP_TIMEOUT_SECONDS)
        return super().request(*args, **kwargs)


def build_api(http_session: requests.Session | None = None) -> Any:
    """Create one long-lived API object per batch.

    A fresh instance per video means a fresh `requests.Session`, which throws away
    guest-session continuity and makes us look like a brand new anonymous client
    on every single request — the surest way to be treated like one.

    The injected session carries a default timeout (`_TimeoutSession`); tests
    may pass a bare `requests.Session()` to disable it, but production callers
    must not.
    """
    from youtube_transcript_api import YouTubeTranscriptApi

    return YouTubeTranscriptApi(http_client=http_session or _TimeoutSession())


def provider_version() -> str | None:
    try:
        from importlib.metadata import version

        return version("youtube-transcript-api")
    except Exception:
        return None


class YouTubeTranscriptApiProvider:
    """Fetches captions through the undocumented timedtext path."""

    name = PROVIDER

    def __init__(self, api: Any | None = None) -> None:
        self._api = api if api is not None else build_api()
        self._version = provider_version()

    def fetch(self, video_id: str, preferred_languages: list[str]) -> TranscriptResult:
        from youtube_transcript_api import _errors as errors

        try:
            transcript_list = self._api.list(video_id)
            # find_transcript walks manually-created tracks before generated ones,
            # so a human-written caption always wins over an auto one.
            selected = transcript_list.find_transcript(preferred_languages)
            fetched = selected.fetch()
        except (
            errors.NoTranscriptFound,
            errors.TranscriptsDisabled,
            errors.VideoUnavailable,
            errors.VideoUnplayable,
        ) as exc:
            return self._not_found(type(exc).__name__)
        except errors.AgeRestricted as exc:
            return self._error(
                TranscriptStatus.TERMINAL_ERROR, ErrorClass.AUTH_REQUIRED, type(exc).__name__
            )
        except (errors.RequestBlocked, errors.IpBlocked) as exc:
            return self._error(
                TranscriptStatus.RETRYABLE_ERROR, ErrorClass.BLOCKED, type(exc).__name__
            )
        except errors.PoTokenRequired as exc:
            # A separate risk from an IP block, and never conflated with one: this
            # does not lift by waiting, so it is terminal for this provider.
            return self._error(
                TranscriptStatus.TERMINAL_ERROR, ErrorClass.BLOCKED, type(exc).__name__
            )
        except errors.YouTubeDataUnparsable as exc:
            return self._error(
                TranscriptStatus.RETRYABLE_ERROR, ErrorClass.PARSE_CHANGED, type(exc).__name__
            )
        except errors.YouTubeRequestFailed as exc:
            return self._error(
                TranscriptStatus.RETRYABLE_ERROR, classify(str(exc)), request_diagnostic(exc)
            )
        except errors.YouTubeTranscriptApiException as exc:
            return self._error(
                TranscriptStatus.TERMINAL_ERROR, classify(str(exc)), type(exc).__name__
            )
        except OSError as exc:
            return self._error(
                TranscriptStatus.RETRYABLE_ERROR, ErrorClass.NETWORK, type(exc).__name__
            )
        except Exception as exc:
            # An upstream release can introduce an exception this adapter has never
            # seen. Classifying it as unknown/terminal keeps the worker's contract;
            # letting it escape would crash a batch over one video.
            return self._error(
                TranscriptStatus.TERMINAL_ERROR, classify(str(exc)), type(exc).__name__
            )

        segments = [
            Segment(
                start_ms=round(item.start * 1000),
                duration_ms=round(item.duration * 1000),
                text=item.text,
            )
            for item in fetched
        ]
        if not segments:
            return self._error(
                TranscriptStatus.TERMINAL_ERROR, ErrorClass.PARSE_CHANGED, "empty_transcript"
            )

        return TranscriptResult(
            status=TranscriptStatus.FOUND,
            provider=self.name,
            provider_version=self._version,
            language=selected.language_code,
            is_generated=selected.is_generated,
            segments=segments,
            retrieved_at=datetime.now(UTC),
        )

    def _not_found(self, diagnostic: str) -> TranscriptResult:
        return TranscriptResult(
            status=TranscriptStatus.NOT_FOUND,
            provider=self.name,
            provider_version=self._version,
            error_class=ErrorClass.NOT_AVAILABLE,
            error_summary=diagnostic,
        )

    def _error(
        self, status: TranscriptStatus, error_class: ErrorClass, diagnostic: str
    ) -> TranscriptResult:
        return TranscriptResult(
            status=status,
            provider=self.name,
            provider_version=self._version,
            error_class=error_class,
            error_summary=diagnostic,
        )
