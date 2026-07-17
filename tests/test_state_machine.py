"""The video state machine (architecture.md §3).

The job state machine is covered in test_idempotency.py; this file covers the
video's own lifecycle, which is what the library surface reads.
"""

from __future__ import annotations

import pytest

from video_library.models import (
    VIDEO_TRANSITIONS,
    DiscoveredVideo,
    IllegalTransition,
    VideoState,
    check_video_transition,
)
from video_library.storage import Storage

pytestmark = pytest.mark.postgres


def _video(video_id: str = "vid_a") -> DiscoveredVideo:
    return DiscoveredVideo(youtube_video_id=video_id, title="A title")


def test_every_state_has_a_transition_rule() -> None:
    """A state missing from the map would raise KeyError instead of refusing cleanly."""
    assert set(VIDEO_TRANSITIONS) == set(VideoState)


def test_the_happy_path_is_allowed() -> None:
    path = [
        VideoState.DISCOVERED,
        VideoState.TRANSCRIPT_PENDING,
        VideoState.TRANSCRIPT_READY,
        VideoState.ENRICHMENT_PENDING,
        VideoState.COMPLETE,
    ]
    for current, target in zip(path, path[1:], strict=False):
        check_video_transition(current, target)


def test_a_video_cannot_skip_the_transcript() -> None:
    """Summarizing something we never fetched is the one thing this must not allow."""
    with pytest.raises(IllegalTransition):
        check_video_transition(VideoState.DISCOVERED, VideoState.ENRICHMENT_PENDING)


def test_a_complete_video_cannot_silently_reopen_for_enrichment() -> None:
    """Only a new transcript re-opens a finished video (FR-005)."""
    with pytest.raises(IllegalTransition):
        check_video_transition(VideoState.COMPLETE, VideoState.ENRICHMENT_PENDING)

    check_video_transition(VideoState.COMPLETE, VideoState.TRANSCRIPT_PENDING)


def test_re_asserting_the_current_state_is_a_no_op() -> None:
    """The enrichment cache hit re-asserts `complete`; that path must not raise."""
    for state in VideoState:
        check_video_transition(state, state)


def test_a_video_that_needed_a_transcript_can_be_rescued() -> None:
    """Manual import and opt-in ASR are the recovery paths; neither may be blocked."""
    check_video_transition(VideoState.NEEDS_TRANSCRIPT, VideoState.TRANSCRIPT_PENDING)
    check_video_transition(VideoState.NEEDS_TRANSCRIPT, VideoState.TRANSCRIPT_READY)


def test_the_error_message_says_what_is_allowed() -> None:
    with pytest.raises(IllegalTransition, match="transcript_pending"):
        check_video_transition(VideoState.DISCOVERED, VideoState.COMPLETE)


def test_a_new_video_starts_as_discovered(storage: Storage) -> None:
    video_id, _ = storage.upsert_video(_video())
    assert storage.get_video_state(video_id) == VideoState.DISCOVERED


def test_advancing_persists_the_state(storage: Storage) -> None:
    video_id, _ = storage.upsert_video(_video())
    storage.advance_video_state(video_id, VideoState.TRANSCRIPT_PENDING)

    assert storage.get_video_state(video_id) == VideoState.TRANSCRIPT_PENDING


def test_storage_refuses_an_illegal_transition(storage: Storage) -> None:
    video_id, _ = storage.upsert_video(_video())

    with pytest.raises(IllegalTransition):
        storage.advance_video_state(video_id, VideoState.COMPLETE)

    assert storage.get_video_state(video_id) == VideoState.DISCOVERED


def test_advancing_an_unknown_video_is_an_error(storage: Storage) -> None:
    with pytest.raises(LookupError):
        storage.advance_video_state(999_999, VideoState.TRANSCRIPT_PENDING)
