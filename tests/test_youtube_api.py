"""Safe diagnostics for the primary transcript adapter."""

from video_library.adapters.youtube_api import request_diagnostic


def test_request_diagnostic_retains_only_type_and_http_status() -> None:
    error = RuntimeError("HTTP Error 429 for a provider response with noisy details")

    assert request_diagnostic(error) == "RuntimeError:http_429"
