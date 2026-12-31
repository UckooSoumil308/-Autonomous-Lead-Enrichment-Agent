"""The onboarding scripts work without credentials or live requests."""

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

    def invoke(command, cwd):
        assert cwd == run.ROOT
        calls.append(command[1:])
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
