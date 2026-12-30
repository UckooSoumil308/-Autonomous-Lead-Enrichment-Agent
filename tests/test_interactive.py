import sys
from unittest.mock import AsyncMock

import pytest

from lead_enrichment import __main__ as cli
from lead_enrichment.extraction import assemble


@pytest.mark.parametrize("batch", [True, False])
def test_prompt_dispatch(batch, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["lead"])
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    entries = ["", "invalid", "WWW.Maple.com, pine.com" if batch else "WWW.Maple.com"]
    monkeypatch.setattr("builtins.input", lambda _: entries.pop(0))
    result = assemble("maple.com", None, "groq", {"status": "timeout"}, None)
    runner = AsyncMock(return_value=[result] if batch else result)
    monkeypatch.setattr(cli, "run_batch" if batch else "run", runner)
    assert cli.main() == 2  # Simulated provider failure still exports a record.
    assert runner.await_args.args[0] == (["maple.com", "pine.com"] if batch else "maple.com")
    assert (tmp_path / "outputs" / ("batch" if batch else "maple.com") / "output.json").exists()
    assert "Invalid domain" in capsys.readouterr().out


@pytest.mark.parametrize("entry", ["q", EOFError(), KeyboardInterrupt()])
def test_prompt_cancel(entry, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["lead"])
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)

    def reply(_):
        if isinstance(entry, BaseException):
            raise entry
        return entry

    monkeypatch.setattr("builtins.input", reply)
    assert cli.main() == 0
    assert not (tmp_path / "outputs").exists()


def test_no_prompt_for_automation(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["lead"])
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 2


@pytest.mark.parametrize("width", [35, 65])
def test_welcome(width):
    from io import StringIO

    from rich.console import Console

    from lead_enrichment.providers import Settings
    from lead_enrichment.terminal import Terminal

    console = Console(width=width, record=True, file=StringIO())
    Terminal(console).welcome(
        Settings(tavily_enabled=True, tavily_key="secret-key"), "auto", "auto"
    )
    text = console.export_text()
    assert "Lead Enrichment Agent" in text and "adaptive" in text
    assert "secret-key" not in text
    assert max(map(len, text.splitlines())) <= width
    if width == 35:
        assert "██" not in text
