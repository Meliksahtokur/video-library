"""In-memory providers for tests.

Only the *providers* are faked. Storage is never faked: the exit gate is that
Postgres constraints prevent duplicates, and a fake store proving that would
prove nothing about the constraint that actually ships.
"""

from __future__ import annotations

from datetime import UTC, datetime

from video_library.models import (
    DiscoveredVideo,
    DiscoveryPage,
    ErrorClass,
    Segment,
    TranscriptResult,
    TranscriptStatus,
)


class FakeDiscoveryProvider:
    """Serves canned pages and counts calls, so tests can assert on request volume."""

    name = "fake_discovery"

    def __init__(self, pages: dict[str, list[DiscoveryPage]] | None = None) -> None:
        self._pages = pages or {}
        self.calls: list[tuple[str, str | None]] = []

    def set_playlist(self, ref: str, videos: list[DiscoveredVideo]) -> None:
        self._pages[ref] = [DiscoveryPage(videos=videos, cursor=None)]

    def set_pages(self, ref: str, pages: list[DiscoveryPage]) -> None:
        self._pages[ref] = pages

    def list_playlist(self, playlist_ref: str, cursor: str | None = None) -> DiscoveryPage:
        self.calls.append((playlist_ref, cursor))
        pages = self._pages.get(playlist_ref)
        if not pages:
            return DiscoveryPage(videos=[], cursor=None)
        if cursor is None:
            return pages[0]
        for index, page in enumerate(pages[:-1]):
            if page.cursor == cursor:
                return pages[index + 1]
        raise LookupError(f"unknown cursor {cursor!r} for {playlist_ref!r}")


class FakeTranscriptProvider:
    """Returns scripted results per video id, and records what it was asked for."""

    name = "fake_transcript"

    def __init__(self, results: dict[str, TranscriptResult] | None = None) -> None:
        self._results = results or {}
        self.calls: list[str] = []

    def set_found(
        self,
        video_id: str,
        segments: list[Segment],
        *,
        language: str = "en",
        is_generated: bool = True,
    ) -> None:
        self._results[video_id] = TranscriptResult(
            status=TranscriptStatus.FOUND,
            provider=self.name,
            provider_version="test",
            language=language,
            is_generated=is_generated,
            segments=segments,
            retrieved_at=datetime.now(UTC),
        )

    def set_error(
        self,
        video_id: str,
        *,
        status: TranscriptStatus,
        error_class: ErrorClass,
        summary: str | None = None,
    ) -> None:
        self._results[video_id] = TranscriptResult(
            status=status,
            provider=self.name,
            error_class=error_class,
            error_summary=summary,
        )

    def fetch(self, video_id: str, preferred_languages: list[str]) -> TranscriptResult:
        self.calls.append(video_id)
        return self._results.get(
            video_id,
            TranscriptResult(status=TranscriptStatus.NOT_FOUND, provider=self.name),
        )


class FakeLlmProvider:
    """Returns a canned artifact and counts calls.

    The call count is the assertion that matters: an unchanged transcript must
    never produce a second one.
    """

    name = "fake_llm"

    def __init__(
        self,
        output: dict | None = None,
        model: str = "fake-model-1",
        model_options: dict | None = None,
    ) -> None:
        self.model = model
        self.model_options = model_options or {"reasoning_effort": "fake", "recorded": "observed"}
        self._output = output or {}
        self.calls: list[str] = []

    def structured_output(self, prompt: str, schema: dict) -> FakeLlmResponse:
        self.calls.append(prompt)
        return FakeLlmResponse(output=dict(self._output), input_tokens=100, output_tokens=50)


class FakeLlmResponse:
    def __init__(
        self,
        output: dict,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> None:
        self.output = output
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


def segments(*texts: str, step_ms: int = 5_000) -> list[Segment]:
    """Build simple sequential segments for tests."""
    return [
        Segment(start_ms=index * step_ms, duration_ms=step_ms, text=text)
        for index, text in enumerate(texts)
    ]
