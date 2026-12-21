import pytest

from blog_writer import cli


def test_rejects_bad_word_count():
    with pytest.raises(SystemExit):
        cli.parse_args(["topic", "--words", "50"])


def test_parses_options():
    args = cli.parse_args(["AI in healthcare", "--words", "800", "--model", "x/y", "--quiet"])
    assert (
        args.topic == "AI in healthcare"
        and args.words == 800
        and args.model == "x/y"
        and args.quiet
    )


def test_missing_keys_exit_code(monkeypatch, capsys):
    monkeypatch.setattr(cli.Settings, "from_env", classmethod(lambda cls, **kw: cli.Settings()))
    assert cli.main(["topic", "--quiet"]) == 2
    assert "OPENROUTER_API_KEY" in capsys.readouterr().err
