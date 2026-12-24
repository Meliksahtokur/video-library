import subprocess
from pathlib import Path

from video_library.adapters.codex import CodexLlmProvider


def test_codex_exec_keeps_session_record(monkeypatch):
    seen = []

    def fake_run(command, **kwargs):
        seen.append(command)
        Path(command[command.index("-o") + 1]).write_text("{}", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    CodexLlmProvider(executable="/bin/true").structured_output("hi", {"type": "object"})

    assert seen and "exec" in seen[0]
    assert "--ephemeral" not in seen[0]
