"""End-to-end runs of the terminal commands, as a user would type them."""

import json

from honest_alpha.cli import main


def test_survivorship_command_writes_report_and_json(tmp_path, capsys):
    html, js = tmp_path / "s.html", tmp_path / "s.json"
    assert main(["survivorship", "--out", str(html), "--json", str(js)]) == 0
    out = capsys.readouterr().out
    assert "survivorship bias +7.2 pts" in out
    page = html.read_text()
    assert page.startswith("<!doctype html>") and page.rstrip().endswith("</html>")
    for section in ("Every strategy, three ways", "Where the bias comes from", "Limitations"):
        assert section in page
    data = json.loads(js.read_text())  # strict JSON: NaN would fail here
    assert len(data["strategies"]) == 28


def test_leak_demo_catches_both_cheats(capsys):
    assert main(["leak-demo"]) == 0
    out = capsys.readouterr().out
    assert out.count("LEAK DETECTED") == 2
    assert "-> honest" in out


def test_missing_file_gives_a_clear_error(tmp_path, capsys):
    assert main(["audit", "--csv", str(tmp_path / "nope.csv"), "--out", ""]) == 2
    assert "honest-alpha: error:" in capsys.readouterr().err
