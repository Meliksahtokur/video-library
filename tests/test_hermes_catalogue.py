"""Tests for the local Ollama Cloud catalogue loader."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from video_library.adapters.hermes_catalogue import (
    MAX_PROMPT_CHARS,
    HermesCatalogue,
    HermesCatalogueUnavailable,
    load_hermes_catalogue,
    prompt_exceeds_budget,
)


def _write(tmp_path: Path, name: str, content: str) -> Path:
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


def test_load_returns_models_and_cached_at(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "catalogue.json",
        '{"models": ["zeta", "alpha", "beta"], "cached_at": 1700000000.5}',
    )
    cat = load_hermes_catalogue(path=path)
    assert cat is not None
    # Deterministic order: sorted.
    assert cat.models == ("alpha", "beta", "zeta")
    assert cat.cached_at == 1700000000.5
    assert cat.path == path


def test_load_dedupes_and_skips_non_strings_and_blanks(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "catalogue.json",
        '{"models": ["alpha", "alpha", "", "  ", 42, null, "beta"]}',
    )
    cat = load_hermes_catalogue(path=path)
    assert cat is not None
    assert cat.models == ("alpha", "beta")
    assert cat.cached_at is None


def test_load_missing_file_returns_none(tmp_path: Path) -> None:
    assert load_hermes_catalogue(path=tmp_path / "absent.json") is None


def test_load_unreadable_file_returns_none(tmp_path: Path) -> None:
    path = _write(tmp_path, "catalogue.json", "{}")
    path.chmod(0o000)
    try:
        result = load_hermes_catalogue(path=path)
    finally:
        path.chmod(0o600)
    if os.geteuid() == 0:  # root bypasses mode bits; do not assert then
        pytest.skip("running as root; cannot make file unreadable via mode")
    assert result is None


def test_load_malformed_json_returns_none(tmp_path: Path) -> None:
    path = _write(tmp_path, "catalogue.json", "{not valid")
    assert load_hermes_catalogue(path=path) is None


def test_load_non_object_root_returns_none(tmp_path: Path) -> None:
    path = _write(tmp_path, "catalogue.json", "[]")
    assert load_hermes_catalogue(path=path) is None
    path.write_text("null", encoding="utf-8")
    assert load_hermes_catalogue(path=path) is None
    path.write_text("42", encoding="utf-8")
    assert load_hermes_catalogue(path=path) is None


def test_load_missing_or_non_list_models_returns_none(tmp_path: Path) -> None:
    path = _write(tmp_path, "catalogue.json", '{"models": "alpha"}')
    assert load_hermes_catalogue(path=path) is None
    path.write_text('{"models": {"alpha": true}}', encoding="utf-8")
    assert load_hermes_catalogue(path=path) is None


def test_load_empty_models_returns_none(tmp_path: Path) -> None:
    path = _write(tmp_path, "catalogue.json", '{"models": []}')
    assert load_hermes_catalogue(path=path) is None
    path.write_text('{"models": ["", "  ", null, 42]}', encoding="utf-8")
    assert load_hermes_catalogue(path=path) is None


def test_load_uses_env_var_when_path_not_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write(tmp_path, "cat.json", '{"models": ["alpha"]}')
    monkeypatch.setenv("HERMES_CATALOGUE_PATH", str(path))
    cat = load_hermes_catalogue()
    assert cat is not None
    assert cat.models == ("alpha",)
    assert cat.path == path


def test_load_makes_no_network_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Discovery must never open a socket; the catalogue is a local file."""
    import socket
    import urllib.request

    path = _write(tmp_path, "cat.json", '{"models": ["alpha"]}')

    def explode(*_args, **_kwargs):
        raise AssertionError("catalogue loader must not touch the network")

    monkeypatch.setattr(urllib.request, "urlopen", explode)
    real_socket = socket.socket

    def guarded_socket(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("catalogue loader must not open a socket")

    monkeypatch.setattr(socket, "socket", guarded_socket)
    try:
        assert load_hermes_catalogue(path=path) is not None
    finally:
        socket.socket = real_socket  # belt-and-braces if monkeypatch fixture tears down late


def test_prompt_exceeds_budget_is_character_based() -> None:
    assert prompt_exceeds_budget("a" * (MAX_PROMPT_CHARS - 1)) is False
    assert prompt_exceeds_budget("a" * MAX_PROMPT_CHARS) is False
    assert prompt_exceeds_budget("a" * (MAX_PROMPT_CHARS + 1)) is True


def test_catalogue_is_frozen() -> None:
    cat = HermesCatalogue(models=("alpha",), cached_at=None, path=Path("/tmp/x"))
    with pytest.raises((AttributeError, TypeError)):
        cat.models = ("beta",)  # type: ignore[misc]


def test_unavailable_error_is_a_runtime_error() -> None:
    assert issubclass(HermesCatalogueUnavailable, RuntimeError)
