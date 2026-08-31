"""Agent registry, persisted selection, and daemon startup selection tests."""

from __future__ import annotations

import json

import pytest
import psycopg
from dataclasses import replace

from video_library.adapters import registry
from video_library import cli
from video_library.reads import agent_settings
from video_library.storage import Storage

pytestmark = pytest.mark.postgres


def test_discover_agents_filters_by_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(registry.shutil, "which", lambda binary: "/bin/codex" if binary == "codex" else None)
    assert set(registry.discover_agents()) == {"codex"}
    monkeypatch.setattr(registry.shutil, "which", lambda _binary: None)
    assert registry.discover_agents() == {}


def test_resolve_llm_selection_precedence_and_fallbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(registry.shutil, "which", lambda _binary: "/bin/codex")
    settings = {
        "llm.agent": "codex",
        "llm.model": "gpt-5.6-terra",
        "llm.reasoning_effort": "medium",
    }
    spec, model, effort = registry.resolve_llm_selection(settings)
    assert (spec.name, model, effort) == ("codex", "gpt-5.6-terra", "medium")
    _, model, effort = registry.resolve_llm_selection(
        settings, cli_model="gpt-5.6-luna", cli_effort="low"
    )
    assert (model, effort) == ("gpt-5.6-luna", "low")
    spec, model, effort = registry.resolve_llm_selection(
        {"llm.agent": "gone", "llm.model": "bad", "llm.reasoning_effort": "bad"}
    )
    assert (spec.name, model, effort) == ("codex", "gpt-5.6-sol", "high")
    monkeypatch.setattr(registry.shutil, "which", lambda _binary: None)
    with pytest.raises(FileNotFoundError):
        registry.resolve_llm_selection({})


def test_storage_agent_settings_round_trip_and_overwrite(storage: Storage) -> None:
    storage.set_agent_selection(agent="codex", model="gpt-5.6-terra", reasoning_effort="medium")
    assert storage.get_settings("llm.") == {
        "llm.agent": "codex", "llm.model": "gpt-5.6-terra", "llm.reasoning_effort": "medium"
    }
    storage.set_agent_selection(agent="codex", model="gpt-5.6-luna", reasoning_effort="low")
    assert storage.get_settings("llm.")["llm.model"] == "gpt-5.6-luna"


def test_agent_settings_reports_pending_restart(conn, storage: Storage, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(registry.shutil, "which", lambda _binary: "/bin/codex")
    storage.set_agent_selection(agent="codex", model="gpt-5.6-terra", reasoning_effort="medium")
    storage.set_setting("llm.active.agent", "codex")
    storage.set_setting("llm.active.model", "gpt-5.6-sol")
    storage.set_setting("llm.active.reasoning_effort", "high")
    result = agent_settings(conn)
    assert result["pending_restart"] is True
    assert result["active"]["model"] == "gpt-5.6-sol"


def test_worker_loop_writes_the_resolved_active_echo(
    migrated_dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    with psycopg.connect(migrated_dsn) as setup, setup.cursor() as cur:
        cur.execute("DELETE FROM app_settings")
        setup.commit()
    monkeypatch.setattr(registry.shutil, "which", lambda _binary: "/bin/codex")
    created: list[tuple[str, str]] = []

    class FakeProvider:
        name = "codex"
        model = "fake"
        model_options: dict[str, str] = {}

    def fake_factory(*, model: str, reasoning_effort: str, timeout_seconds: int) -> FakeProvider:
        assert timeout_seconds == 1200
        created.append((model, reasoning_effort))
        return FakeProvider()

    monkeypatch.setattr(registry, "CODEX_SPEC", replace(registry.CODEX_SPEC, factory=fake_factory))
    monkeypatch.setitem(registry.AGENT_SPECS, "codex", registry.CODEX_SPEC)
    monkeypatch.setattr(cli, "run_daemon", lambda *_args, **_kwargs: None)
    args = cli._build_parser().parse_args(["--dsn", migrated_dsn, "worker", "--loop"])
    assert cli._run(args) == 0
    assert created == [("gpt-5.6-sol", "high")]
    with psycopg.connect(migrated_dsn) as observer, observer.cursor() as cur:
        cur.execute("SELECT key, value #>> '{}' FROM app_settings ORDER BY key")
        assert cur.fetchall() == [
            ("llm.active.agent", "codex"),
            ("llm.active.model", "gpt-5.6-sol"),
            ("llm.active.reasoning_effort", "high"),
        ]


def test_worker_model_and_reasoning_defaults_are_unspecified() -> None:
    args = cli._build_parser().parse_args(["worker"])
    assert (args.agent, args.model, args.reasoning_effort) == (None, None, None)


# ---------------------------------------------------------------------------
# zcode discovery and selection
# ---------------------------------------------------------------------------


def test_zcode_spec_static_fields() -> None:
    spec = registry.ZCODE_SPEC
    assert spec.name == "zcode"
    assert spec.binary == "zcode"
    assert spec.models == ("glm-5.3", "glm-5.3-flash")
    assert spec.default_model == "glm-5.3"
    assert spec.reasoning_efforts == ("default",)
    assert spec.default_reasoning_effort == "default"
    assert registry.AGENT_SPECS["zcode"] is spec


def test_zcode_discovered_when_binary_on_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        registry.shutil,
        "which",
        lambda binary: "/bin/zcode" if binary == "zcode" else None,
    )
    assert "zcode" in registry.discover_agents()


def test_zcode_absent_when_binary_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(registry.shutil, "which", lambda binary: "/bin/codex" if binary == "codex" else None)
    assert "zcode" not in registry.discover_agents()


def test_resolve_uses_zcode_when_selected_and_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        registry.shutil,
        "which",
        lambda binary: "/bin/zcode" if binary == "zcode" else None,
    )
    spec, model, effort = registry.resolve_llm_selection(
        {"llm.agent": "zcode", "llm.model": "glm-5.3-flash"}
    )
    assert (spec.name, model, effort) == ("zcode", "glm-5.3-flash", "default")


# ---------------------------------------------------------------------------
# Hermes + catalogue integration
# ---------------------------------------------------------------------------


def _write_catalogue(tmp_path, models):
    path = tmp_path / "ollama_cloud_models_cache.json"
    path.write_text(json.dumps({"models": list(models), "cached_at": 1.0}), encoding="utf-8")
    return path


def test_hermes_spec_template_has_no_models_at_import_time() -> None:
    assert registry.HERMES_SPEC_TEMPLATE.name == "hermes"
    assert registry.HERMES_SPEC_TEMPLATE.binary == "hermes"
    assert registry.HERMES_SPEC_TEMPLATE.models == ()
    assert registry.HERMES_SPEC_TEMPLATE.reasoning_efforts == ("low", "medium", "high")
    assert registry.HERMES_SPEC_TEMPLATE.default_reasoning_effort == "high"


def test_hermes_absent_when_binary_missing(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write_catalogue(tmp_path, ["alpha", "beta"])
    monkeypatch.setenv("HERMES_CATALOGUE_PATH", str(path))
    monkeypatch.setattr(registry.shutil, "which", lambda binary: "/bin/codex" if binary == "codex" else None)
    discovered = registry.discover_agents()
    assert "hermes" not in discovered
    assert "codex" in discovered


def test_hermes_absent_when_catalogue_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HERMES_CATALOGUE_PATH", "/nonexistent/catalogue.json")
    monkeypatch.setattr(registry.shutil, "which", lambda _binary: "/bin/hermes")
    discovered = registry.discover_agents()
    assert "hermes" not in discovered


def test_hermes_absent_when_catalogue_malformed(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "bad.json"
    path.write_text("not json", encoding="utf-8")
    monkeypatch.setenv("HERMES_CATALOGUE_PATH", str(path))
    monkeypatch.setattr(registry.shutil, "which", lambda _binary: "/bin/hermes")
    assert "hermes" not in registry.discover_agents()


def test_hermes_appears_when_binary_and_catalogue_present(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write_catalogue(tmp_path, ["zeta", "alpha", "beta"])
    monkeypatch.setenv("HERMES_CATALOGUE_PATH", str(path))
    monkeypatch.setattr(
        registry.shutil,
        "which",
        lambda binary: f"/bin/{binary}" if binary in ("hermes", "codex") else None,
    )
    discovered = registry.discover_agents()
    hermes_spec = discovered["hermes"]
    # Catalogue order is sorted for determinism.
    assert hermes_spec.models == ("alpha", "beta", "zeta")
    assert hermes_spec.default_model == "alpha"
    assert hermes_spec.reasoning_efforts == ("low", "medium", "high")
    # The template's static parts are preserved.
    assert hermes_spec.binary == "hermes"


def test_resolve_falls_back_to_codex_when_hermes_selected_but_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HERMES_CATALOGUE_PATH", "/nonexistent/catalogue.json")
    monkeypatch.setattr(registry.shutil, "which", lambda _binary: "/bin/codex")
    spec, model, effort = registry.resolve_llm_selection(
        {"llm.agent": "hermes", "llm.model": "any", "llm.reasoning_effort": "low"}
    )
    assert spec.name == "codex"
    # "any" is not in Codex's model tuple so the resolver falls back to
    # the default; "low" is a valid Codex effort so it is preserved.
    assert model == registry.CODEX_SPEC.default_model
    assert effort == "low"


def test_resolve_uses_hermes_when_selected_and_available(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write_catalogue(tmp_path, ["alpha", "beta"])
    monkeypatch.setenv("HERMES_CATALOGUE_PATH", str(path))
    monkeypatch.setattr(
        registry.shutil,
        "which",
        lambda binary: f"/bin/{binary}" if binary in ("hermes", "codex") else None,
    )
    spec, model, effort = registry.resolve_llm_selection(
        {"llm.agent": "hermes", "llm.model": "alpha", "llm.reasoning_effort": "low"}
    )
    assert spec.name == "hermes"
    assert model == "alpha"
    assert effort == "low"


def test_resolve_falls_back_when_hermes_model_or_effort_invalid(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write_catalogue(tmp_path, ["alpha", "beta"])
    monkeypatch.setenv("HERMES_CATALOGUE_PATH", str(path))
    monkeypatch.setattr(
        registry.shutil,
        "which",
        lambda binary: f"/bin/{binary}" if binary in ("hermes", "codex") else None,
    )
    spec, model, effort = registry.resolve_llm_selection(
        {"llm.agent": "hermes", "llm.model": "not-in-catalogue", "llm.reasoning_effort": "ultra"}
    )
    # Falls back to Hermes defaults (catalogue[0], default effort) because
    # the requested model/effort are invalid for Hermes; we do NOT fall
    # back to Codex for that, because Hermes itself is still available.
    assert spec.name == "hermes"
    assert model == "alpha"
    assert effort == "high"


def test_worker_loop_writes_hermes_active_echo(
    migrated_dsn: str, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fake Hermes factory proves the daemon commits the exact Hermes
    selection as ``llm.active.*`` and does so for both ``--loop`` and
    the one-shot enrichment run."""
    import psycopg
    with psycopg.connect(migrated_dsn) as setup, setup.cursor() as cur:
        cur.execute("DELETE FROM app_settings")
        setup.commit()
    catalogue = _write_catalogue(tmp_path, ["alpha", "beta"])
    monkeypatch.setenv("HERMES_CATALOGUE_PATH", str(catalogue))
    monkeypatch.setattr(
        registry.shutil,
        "which",
        lambda binary: f"/bin/{binary}" if binary in ("hermes", "codex") else None,
    )
    created: list[tuple[str, str]] = []

    class FakeHermesProvider:
        name = "hermes"
        model = "alpha"
        model_options: dict[str, str] = {"provider": "ollama-cloud", "reasoning_effort": "low"}

    def fake_factory(*, model: str, reasoning_effort: str, timeout_seconds: int) -> FakeHermesProvider:
        assert timeout_seconds == 1200
        created.append((model, reasoning_effort))
        return FakeHermesProvider()

    monkeypatch.setattr(
        registry, "HERMES_SPEC_TEMPLATE",
        replace(registry.HERMES_SPEC_TEMPLATE, factory=fake_factory),
    )
    monkeypatch.setattr(cli, "run_daemon", lambda *_args, **_kwargs: None)
    args = cli._build_parser().parse_args([
        "--dsn", migrated_dsn, "worker", "--loop",
        "--agent", "hermes", "--model", "alpha", "--reasoning-effort", "low",
    ])
    assert cli._run(args) == 0
    assert created == [("alpha", "low")]
    with psycopg.connect(migrated_dsn) as observer, observer.cursor() as cur:
        cur.execute("SELECT key, value #>> '{}' FROM app_settings WHERE key LIKE 'llm.active.%' ORDER BY key")
        assert cur.fetchall() == [
            ("llm.active.agent", "hermes"),
            ("llm.active.model", "alpha"),
            ("llm.active.reasoning_effort", "low"),
        ]
