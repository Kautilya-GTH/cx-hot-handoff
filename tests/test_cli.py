from src.cli import main


def test_cli_end_to_end(tmp_path, capsys):
    db = str(tmp_path / "h.sqlite")
    assert main(["seed", "--db", db]) == 0
    assert main(["simulate", "--db", db, "--opportunity", "OPP-1002",
                 "--stage", "Closed Won", "--notify"]) == 0
    out = capsys.readouterr().out
    assert "Onboarding brief v1 (final terms)" in out and "within 10-minute target: True" in out
    assert main(["notes", "--db", db, "--account", "ACC-002"]) == 0
    assert "[crm-sync]" in capsys.readouterr().out
    assert main(["runs", "--db", db]) == 0
    assert "OPP-1002 | Closed Won | 1 | crm" in capsys.readouterr().out
