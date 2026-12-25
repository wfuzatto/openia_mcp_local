import subprocess
from pathlib import Path

import pytest

from bridge import worker


def test_cli_uses_stdin_and_no_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "unused")
    monkeypatch.setenv("CODEX_API_KEY", "unused")
    monkeypatch.setenv("OPENIA_CLIENT_TOKEN", "unused")
    monkeypatch.setattr(worker.shutil, "which", lambda _: "codex.exe")
    payload = "ação; --dangerously-bypass-approvals-and-sandbox"

    def run(args, **kwargs):
        assert (
            not {"OPENAI_API_KEY", "CODEX_API_KEY", "OPENIA_CLIENT_TOKEN"}
            & kwargs["env"].keys()
        )
        if args[1] == "login":
            return subprocess.CompletedProcess(args, 0, b"", b"Logged in using ChatGPT")
        assert payload not in str(args)
        assert payload in kwargs["input"].decode()
        assert "read-only" in args and "--ignore-user-config" in args
        assert "shell_tool" in args and "apps" in args and "plugins" in args
        assert not kwargs.get("shell")
        Path(args[args.index("--output-last-message") + 1]).write_text("ok")
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(worker.subprocess, "run", run)
    assert worker.answer(payload) == "ok"


def test_reject_api_login(monkeypatch):
    monkeypatch.setattr(worker.shutil, "which", lambda _: "codex.exe")
    monkeypatch.setattr(
        worker.subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(
            [], 0, b"Logged in using an API key", b""
        ),
    )
    with pytest.raises(RuntimeError):
        worker.verify_login()
