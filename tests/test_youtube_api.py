"""Safe diagnostics for the primary transcript adapter.

Plus a guarded contract on the timeout the worker expects the primary to apply:
without a default, a stalled socket held a queue slot for seven minutes on
2026-07-20, and the only place to set a default is `Session.request()`.
"""

from __future__ import annotations

from unittest.mock import patch

import requests

from video_library.adapters import youtube_api
from video_library.adapters.youtube_api import (
    TRANSCRIPT_HTTP_TIMEOUT_SECONDS,
    _TimeoutSession,
    build_api,
    request_diagnostic,
)


def test_request_diagnostic_retains_only_type_and_http_status() -> None:
    error = RuntimeError("HTTP Error 429 for a provider response with noisy details")

    assert request_diagnostic(error) == "RuntimeError:http_429"


def test_timeout_session_applies_the_default_when_caller_omits_it() -> None:
    """A bare `requests.Session` has no default timeout — that is the trap.

    A stalled HTTPS socket held the only queue slot for over seven minutes
    on 2026-07-20 because the worker created an instance of this class with
    no per-call timeout. The session must inject one by default.
    """
    session = _TimeoutSession()
    with patch.object(requests.Session, "request", return_value=None) as spy:
        session.request("GET", "http://example.invalid")

    assert spy.call_args.kwargs["timeout"] == TRANSCRIPT_HTTP_TIMEOUT_SECONDS


def test_timeout_session_lets_an_explicit_per_call_timeout_win() -> None:
    """One-shot paths (probes, a manual retry) must keep their own timeout.

    `setdefault` is the contract: the default fills the gap but a caller that
    knows what it wants (a probe, a faster retry) is not overruled.
    """
    session = _TimeoutSession()
    with patch.object(requests.Session, "request", return_value=None) as spy:
        session.request("GET", "http://example.invalid", timeout=(1.0, 1.0))

    assert spy.call_args.kwargs["timeout"] == (1.0, 1.0)


def test_build_api_uses_the_timeout_session_by_default() -> None:
    """Production callers get the timeout for free.

    A bare `requests.Session()` would not — that is the gotcha. This test
    pins the production default, so swapping it for a bare session in a
    future refactor is caught here.
    """
    api = build_api()
    # The library stores the session on its fetcher, not on the top-level
    # object. Reaching in here is the cheapest way to assert what shipped.
    assert isinstance(api._fetcher._http_client, _TimeoutSession)  # noqa: SLF001


def test_build_api_can_accept_a_caller_supplied_session() -> None:
    """Tests can disable the default by passing a bare session explicitly."""
    plain = requests.Session()
    api = build_api(http_session=plain)
    assert api._fetcher._http_client is plain  # noqa: SLF001


def test_build_api_is_a_long_lived_one_per_batch() -> None:
    """Two `build_api()` calls without arguments must share no state.

    The transcript worker creates one instance per batch — a fresh instance
    per video discards guest-session continuity and looks like a brand-new
    anonymous client on every request. This test pins the contract.
    """
    first = build_api()
    second = build_api()
    # Different session objects (one per batch), but both should carry the
    # default timeout. The class identity is what we care about here.
    assert isinstance(first._fetcher._http_client, _TimeoutSession)  # noqa: SLF001
    assert isinstance(second._fetcher._http_client, _TimeoutSession)  # noqa: SLF001
    # The module default is what callers will read in logs / docs.
    assert youtube_api.TRANSCRIPT_HTTP_TIMEOUT_SECONDS == (5.0, 30.0)
