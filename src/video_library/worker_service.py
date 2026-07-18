"""Small systemd user-service control surface for the local worker daemon."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

UNIT_NAME = "video-library-worker.service"
WORKER_ID = "video-library-worker"


class WorkerServiceError(RuntimeError):
    """A safe, operator-facing service-control failure."""


def _run_systemctl(*arguments: str) -> subprocess.CompletedProcess[str]:
    systemctl = shutil.which("systemctl")
    if systemctl is None:
        raise WorkerServiceError("systemctl is not available on this machine")
    try:
        return subprocess.run(
            [systemctl, "--user", *arguments],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.TimeoutExpired as error:
        raise WorkerServiceError("systemd did not answer within 30 seconds") from error
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or error.stdout or "systemctl failed").strip().splitlines()[-1]
        raise WorkerServiceError(detail) from error


def worker_service_status() -> dict[str, Any]:
    """Return service-manager state without mistaking a stale heartbeat for a process."""
    try:
        result = _run_systemctl(
            "show",
            UNIT_NAME,
            "--no-pager",
            "--property=LoadState,ActiveState,SubState,UnitFileState,MainPID,NRestarts,Result",
        )
    except WorkerServiceError as error:
        return {
            "available": False,
            "installed": False,
            "active": False,
            "state": "unavailable",
            "detail": str(error),
            "pid": 0,
            "restarts": 0,
        }

    properties = dict(
        line.split("=", 1) for line in result.stdout.splitlines() if "=" in line
    )
    installed = properties.get("LoadState") == "loaded"
    active = properties.get("ActiveState") == "active"
    state = "running" if active else "stopped" if installed else "not-installed"
    return {
        "available": True,
        "installed": installed,
        "active": active,
        "enabled": properties.get("UnitFileState") == "enabled",
        "state": state,
        "substate": properties.get("SubState", "unknown"),
        "detail": properties.get("Result", "unknown"),
        "pid": int(properties.get("MainPID", "0") or 0),
        "restarts": int(properties.get("NRestarts", "0") or 0),
    }


def worker_service_invocation_id() -> str | None:
    """Return the current service run id used to isolate its journal entries."""
    try:
        result = _run_systemctl(
            "show", UNIT_NAME, "--no-pager", "--property=InvocationID", "--value"
        )
    except WorkerServiceError:
        return None
    invocation_id = result.stdout.strip()
    return invocation_id or None


def _quoted(value: str) -> str:
    if "\n" in value or "\r" in value:
        raise WorkerServiceError("service values cannot contain newlines")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _unit_path(value: Path) -> str:
    """Escape a path for directives that require an unquoted absolute value."""
    raw = str(value)
    if not value.is_absolute() or "\n" in raw or "\r" in raw:
        raise WorkerServiceError("service paths must be absolute and single-line")
    return "".join(
        character
        if character not in {' ', '\t', '"', "'", "\\"}
        else f"\\x{ord(character):02x}"
        for character in raw
    )


def _atomic_write(path: Path, content: str, *, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent, text=True)
    try:
        os.fchmod(descriptor, mode)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.close(descriptor)
        except OSError:
            pass
        Path(temporary).unlink(missing_ok=True)
        raise


def install_worker_service(dsn: str) -> None:
    """Install an auto-restarting user unit using the current executable and DSN."""
    executable = shutil.which("video-library")
    if executable is None:
        raise WorkerServiceError("video-library is not installed on PATH")

    config_root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    unit_path = config_root / "systemd" / "user" / UNIT_NAME
    env_path = config_root / "video-library" / "worker.env"
    _atomic_write(env_path, f"VIDEO_LIBRARY_DSN={_quoted(dsn)}\n", mode=0o600)

    unit = f"""[Unit]
Description=Video Library worker daemon
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
EnvironmentFile={_unit_path(env_path)}
ExecStart={_quoted(executable)} worker --loop --worker-id={WORKER_ID}
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
"""
    _atomic_write(unit_path, unit, mode=0o644)
    _run_systemctl("daemon-reload")
    _run_systemctl("enable", "--now", UNIT_NAME)


def control_worker_service(action: str, *, dsn: str) -> str:
    """Run one allow-listed worker lifecycle action and return a short result."""
    if action not in {"start", "restart", "stop"}:
        raise ValueError(f"Unknown worker action: {action}")

    status = worker_service_status()
    if action in {"start", "restart"}:
        was_installed = status["installed"]
        install_worker_service(dsn)
        if action == "restart" and was_installed:
            _run_systemctl("restart", UNIT_NAME)
            return "Worker restarted."
        if was_installed:
            return "Worker started and automatic recovery enabled."
        return "Worker service installed, enabled, and started."
    if not status["available"]:
        raise WorkerServiceError(status["detail"])

    if not status["installed"]:
        return "Worker service is not installed."
    _run_systemctl("stop", UNIT_NAME)
    return "Worker stopped."
