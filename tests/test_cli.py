import pytest

from estimator.__main__ import main


@pytest.mark.parametrize("name,code,text", [
    ("good", 0, "$7,180.80"), ("missing_size", 1, "How long"),
    ("gas_line", 1, "scope check"), ("license_limit", 1, "license check")])
def test_samples(capsys, monkeypatch, name, code, text):
    from conftest import ROOT
    monkeypatch.chdir(ROOT)
    assert main([f"sample/inquiry_{name}.json", "--today", "2026-12-29"]) == code
    assert text in capsys.readouterr().out


def test_bad_file(capsys, tmp_path):
    p = tmp_path / "x.json"
    p.write_text("{}")
    assert main([str(p)]) == 2
