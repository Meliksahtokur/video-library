"""The localhost panel's bounded systemd user-service adapter."""

from __future__ import annotations

import stat
import subprocess
from pathlib import Path

from video_library import worker_service


def test_source_sync_timer_is_enqueue_only_and_persistent() -> None:
    root = Path(__file__).resolve().parents[1] / "deploy" / "systemd"
    service = (root / "video-library-source-sync.service").read_text("utf-8")
    timer = (root / "video-library-source-sync.timer").read_text("utf-8")

    assert "video-library source-sync-due" in service
    assert "worker --loop" not in service
    assert "OnUnitActiveSec=12h" in timer
    assert "Persistent=true" in timer


def test_worker_service_status_distinguishes_process_state(monkeypatch) -> None:
    output = """LoadState=loaded
ActiveState=active
SubState=running
UnitFileState=enabled
MainPID=4242
Result=success
NRestarts=3
"""
    monkeypatch.setattr(
        worker_service,
        "_run_systemctl",
        lambda *arguments: subprocess.CompletedProcess(arguments, 0, output, ""),
    )

    assert worker_service.worker_service_status() == {
        "available": True,
        "installed": True,
        "active": True,
        "enabled": True,
        "state": "running",
        "substate": "running",
        "detail": "success",
        "pid": 4242,
        "restarts": 3,
    }


def test_worker_service_invocation_id_is_read_from_systemd(monkeypatch) -> None:
    monkeypatch.setattr(
        worker_service,
        "_run_systemctl",
        lambda *arguments: subprocess.CompletedProcess(arguments, 0, "abc123\n", ""),
    )

    assert worker_service.worker_service_invocation_id() == "abc123"


def test_install_worker_service_is_private_stable_and_auto_restarting(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(worker_service.shutil, "which", lambda name: f"/opt/bin/{name}")
    monkeypatch.setattr(worker_service, "_run_systemctl", lambda *args: calls.append(args))

    worker_service.install_worker_service("postgresql://local/db?sslmode=disable")

    unit = (tmp_path / "systemd/user/video-library-worker.service").read_text()
    environment = tmp_path / "video-library/worker.env"
    assert 'ExecStart="/opt/bin/video-library" worker --loop' in unit
    assert "--worker-id=video-library-worker" in unit
    assert "Restart=always" in unit
    assert "WantedBy=default.target" in unit
    assert f"EnvironmentFile={environment}" in unit
    assert environment.read_text() == (
        'VIDEO_LIBRARY_DSN="postgresql://local/db?sslmode=disable"\n'
    )
    assert stat.S_IMODE(environment.stat().st_mode) == 0o600
    assert calls == [
        ("daemon-reload",),
        ("enable", "--now", "video-library-worker.service"),
    ]


def test_start_installs_missing_service(monkeypatch) -> None:
    installed: list[str] = []
    monkeypatch.setattr(
        worker_service,
        "worker_service_status",
        lambda: {"available": True, "installed": False},
    )
    monkeypatch.setattr(
        worker_service,
        "install_worker_service",
        lambda dsn: installed.append(dsn),
    )

    message = worker_service.control_worker_service("start", dsn="postgresql:///library")

    assert installed == ["postgresql:///library"]
    assert message == "Worker service installed, enabled, and started."


def test_restart_refreshes_unit_before_restarting(monkeypatch) -> None:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(
        worker_service,
        "worker_service_status",
        lambda: {"available": True, "installed": True},
    )
    monkeypatch.setattr(
        worker_service,
        "install_worker_service",
        lambda dsn: calls.append(("install", dsn)),
    )
    monkeypatch.setattr(worker_service, "_run_systemctl", lambda *args: calls.append(args))

    message = worker_service.control_worker_service("restart", dsn="postgresql:///library")

    assert calls == [
        ("install", "postgresql:///library"),
        ("restart", "video-library-worker.service"),
    ]
    assert message == "Worker restarted."
