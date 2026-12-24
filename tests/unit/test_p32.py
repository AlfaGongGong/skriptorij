from pathlib import Path


def _f(p):
    return Path(p).read_text("utf-8")


def test_sucelje():
    js = _f("static/js/main.js")
    assert "auto_stiliziraj" not in js
    assert 'replace(/ /g, "&nbsp;")' not in js
    assert "Posao završen!" not in js
    assert "Patern D" not in js
    assert "h.shift()" in js
    assert "Brisanje nije uspjelo" in js
    assert "Naredba nije uspjela" in js
    for p in ("static/js/main.js", "static/js/heatmap.js", "templates/index.html"):
        assert "6.5–8.5" not in _f(p) and "4.0–6.5" not in _f(p)
