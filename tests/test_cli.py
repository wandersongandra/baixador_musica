"""Testes basicos dos CLIs (sem rede)."""

import pytest

from hyperdl.cli import common
from hyperdl.cli.split import main as split_main
from hyperdl.cli.youtube import main as youtube_main


def test_banner_shows_version(capsys):
    # Regressao: print_banner levantava NameError (__version__ nao importado)
    common.print_banner("Teste", no_color=True)
    out = capsys.readouterr().out
    assert "Teste" in out and "v4." in out


@pytest.mark.parametrize("entry", [split_main, youtube_main])
def test_help_exits_cleanly(entry, capsys, monkeypatch):
    monkeypatch.setattr("sys.argv", ["prog", "--help"])
    with pytest.raises(SystemExit) as exc:
        entry()
    assert exc.value.code == 0
    assert "usage" in capsys.readouterr().out.lower()
