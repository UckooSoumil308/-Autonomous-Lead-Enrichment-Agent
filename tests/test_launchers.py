"""The onboarding scripts work without credentials or live requests."""

import subprocess

import pytest

import run
import setup_project


def test_first_setup_preserves_user_config(tmp_path, monkeypatch):
    monkeypatch.setattr(setup_project, "ROOT", tmp_path)
    (tmp_path / ".env.example").write_bytes(b"EXAMPLE=\n")
    setup_project.create_config()
    assert (tmp_path / ".env").read_bytes() == b"EXAMPLE=\n"
    (tmp_path / ".env").write_bytes(b"EXAMPLE=custom\n")
    setup_project.create_config()
    assert (tmp_path / ".env").read_bytes() == b"EXAMPLE=custom\n"


def test_missing_environment(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(run, "PYTHON", tmp_path / "missing")
    assert run.main([]) == 1
    assert "setup_project.py" in capsys.readouterr().err


def test_launcher_routes_commands_and_returns_exit_code(monkeypatch):
    calls = []
    monkeypatch.setattr(run, "PYTHON", run.ROOT / "run.py")

    monkeypatch.setenv("PYTHONPATH", "another-project")
    monkeypatch.setenv("CONDA_PREFIX", "other-env")

    def invoke(command, cwd, env):
        assert env["PYTHONPATH"] == str(run.ROOT / "src")
        assert "CONDA_PREFIX" not in env
        assert command[1:3] == ["-s", "-P"]
        assert cwd == run.ROOT
        calls.append(command[3:])
        return 2

    monkeypatch.setattr(run.subprocess, "call", invoke)
    assert run.main([]) == 2
    assert run.main(["--input", "a file.json", "--corroborate"]) == 2
    assert run.main(["--check", "--provider", "groq"]) == 2
    assert calls == [
        ["-m", "lead_enrichment"],
        ["-m", "lead_enrichment", "--input", "a file.json", "--corroborate"],
        ["-m", "lead_enrichment.checks", "--provider", "groq"],
    ]


@pytest.mark.parametrize("success", [True, False])
def test_import_repair_rechecks_and_stops(monkeypatch, success):
    commands = []

    def invoke(command, **kwargs):
        commands.append(command)
        if "sync" in command:
            assert "--reinstall-package" in command
            return subprocess.CompletedProcess(command, 0)
        assert "-I" in command
        return subprocess.CompletedProcess(
            command, 0 if success and len(commands) == 3 else 1, stderr="missing package"
        )

    monkeypatch.setattr(subprocess, "run", invoke)
    if success:
        setup_project.verify_package("uv", {})
    else:
        with pytest.raises(RuntimeError, match="missing package"):
            setup_project.verify_package("uv", {})
    assert len(commands) == 3


def test_browser_failure_blocks_success(monkeypatch, capsys):
    monkeypatch.setattr(setup_project.sys, "platform", "linux")
    monkeypatch.setattr(setup_project, "find_uv", lambda: "uv")
    monkeypatch.setattr(subprocess, "call", lambda *a, **k: 0)

    def invoke(command, **kwargs):
        if "playwright" in command:
            assert "--with-deps" in command
        if setup_project.BROWSER_CHECK in command:
            raise subprocess.CalledProcessError(1, command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", invoke)
    with pytest.raises(RuntimeError, match="Chromium failed"):
        setup_project.setup(with_deps=True)
    assert "Setup complete" not in capsys.readouterr().out
