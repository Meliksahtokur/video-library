"""The oEmbed metadata adapter — title and publisher, no API key.

The deterministic publisher layer (`taxonomy.md` §0) needs a video's title and
channel, not its captions. YouTube's public oEmbed endpoint returns exactly that
(`title`, `author_name`, `author_url`) with no key and from a light, rarely
rate-limited path — a different origin from the caption endpoint that gets
IP-blocked, so it does not share that ban surface.

What it does not give: the `UC…` channel id (only the channel URL, often a
`@handle`) and the publish date. `channel_id` is therefore a stable publisher
*key* — the `UC…` id when present, otherwise the handle — which is enough to
group and filter by publisher. A precise channel id / publish date would need the
official Data API and is out of scope here.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Protocol

from video_library.models import (
    ErrorClass,
    MetadataResult,
    TranscriptStatus,
    VideoMetadata,
)

PROVIDER = "youtube_oembed"
OEMBED_ENDPOINT = "https://www.youtube.com/oembed"
DEFAULT_TIMEOUT_SECONDS = 15


class _Opener(Protocol):
    def __call__(self, url: str, *, timeout: float) -> Any: ...


def _default_opener(url: str, *, timeout: float) -> Any:
    return urllib.request.urlopen(url, timeout=timeout)  # noqa: S310 (https only, below)


def channel_key(author_url: str | None) -> str | None:
    """Reduce a channel URL to a stable publisher key.

    `https://www.youtube.com/@Handle` -> `@Handle`;
    `https://www.youtube.com/channel/UC…` -> `UC…`. Anything else falls back to
    the URL's last path segment so two videos from one channel still collide.
    """
    if not author_url:
        return None
    path = urllib.parse.urlparse(author_url).path.strip("/")
    if not path:
        return None
    segment = path.split("/")[-1]
    return segment or None


class OEmbedMetadataProvider:
    """Fetches one video's title and publisher through YouTube oEmbed."""

    name = PROVIDER

    def __init__(
        self,
        *,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        opener: _Opener | None = None,
    ) -> None:
        self._timeout = timeout_seconds
        self._open = opener or _default_opener

    def fetch(self, youtube_id: str) -> MetadataResult:
        query = urllib.parse.urlencode(
            {"url": f"https://www.youtube.com/watch?v={youtube_id}", "format": "json"}
        )
        url = f"{OEMBED_ENDPOINT}?{query}"

        try:
            with self._open(url, timeout=self._timeout) as response:
                payload = json.load(response)
        except urllib.error.HTTPError as exc:
            return self._http_error(exc.code)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            # Transient network trouble is retryable, never terminal — a terminal
            # verdict would strand a video over a flaky moment.
            return self._error(
                TranscriptStatus.RETRYABLE_ERROR, ErrorClass.NETWORK, type(exc).__name__
            )
        except json.JSONDecodeError:
            return self._error(
                TranscriptStatus.RETRYABLE_ERROR, ErrorClass.PARSE_CHANGED, "non_json_oembed"
            )

        title = payload.get("title")
        if not isinstance(title, str) or not title.strip():
            return self._error(
                TranscriptStatus.TERMINAL_ERROR, ErrorClass.PARSE_CHANGED, "missing_title"
            )

        author = payload.get("author_name")
        author_url = payload.get("author_url")
        return MetadataResult(
            status=TranscriptStatus.FOUND,
            provider=self.name,
            metadata=VideoMetadata(
                title=title.strip(),
                channel_title=author.strip() if isinstance(author, str) and author.strip() else None,
                channel_id=channel_key(author_url if isinstance(author_url, str) else None),
                channel_url=author_url if isinstance(author_url, str) else None,
            ),
        )

    def _http_error(self, code: int) -> MetadataResult:
        if code == 429:
            # The one status that means "the endpoint is refusing us": treat it
            # like a block so the worker's circuit breaker parks the whole queue.
            return self._error(TranscriptStatus.RETRYABLE_ERROR, ErrorClass.RATE_LIMITED, "http_429")
        if code in (401, 403, 404):
            # Private, embedding-disabled or removed — no title exists to fetch.
            return MetadataResult(
                status=TranscriptStatus.NOT_FOUND,
                provider=self.name,
                error_class=ErrorClass.NOT_AVAILABLE,
                error_summary=f"http_{code}",
            )
        if 500 <= code < 600:
            return self._error(TranscriptStatus.RETRYABLE_ERROR, ErrorClass.NETWORK, f"http_{code}")
        return self._error(TranscriptStatus.TERMINAL_ERROR, ErrorClass.UNKNOWN, f"http_{code}")

    def _error(
        self, status: TranscriptStatus, error_class: ErrorClass, diagnostic: str
    ) -> MetadataResult:
        return MetadataResult(
            status=status,
            provider=self.name,
            error_class=error_class,
            error_summary=diagnostic,
        )
