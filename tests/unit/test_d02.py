from pathlib import Path

from processing import retro

ROOT = Path(__file__).resolve().parents[2]


def _t(p):
    return (ROOT / p).read_text(encoding="utf-8")


def test_clean_stem():
    assert retro._clean_stem(Path("a_blok_1.prevod.chk")) == "a_blok_1"
    assert retro._clean_stem(Path("a_blok_1.lektura.chk")) == "a_blok_1"
    assert retro._clean_stem(Path("a_blok_1.chk")) == "a_blok_1"


def test_run_shebang():
    assert _t("run.py").startswith("#!/usr/bin/env python3")


def test_sucelje():
    assert 'showConfirm("Reset"' in _t("static/js/main.js")
    assert "selectBadBlocks('critical')" in _t("templates/index.html")
    assert "contextmenu" in _t("static/js/heatmap.js")
