from pathlib import Path

R = Path(__file__).resolve().parents[2]


def _t(p):
    return (R / p).read_text("utf-8")


def test_mrtve_datoteke():
    for p in ("static/js/services", "static/js/utils", "static/js/api-client.js",
              "static/js/ui/notifications.js", "static/js/intro/post-processing.js"):
        assert not (R / p).exists()
    assert "api-client" not in _t("static/sw.js")


def test_mrtvi_kod():
    js = _t("static/js/main.js")
    for n in ("function showReport", "function applyHighlights", "function sacuvajReviziju"):
        assert n not in js
    assert "post-processing" not in _t("templates/intro.html")
    assert "intro-subtitle-text" not in _t("templates/intro.html")
    assert "this.rain" not in _t("static/js/intro/intro-animation.js")


def test_css_zagrade():
    for p in ("static/css/style.css", "static/css/intro.css"):
        c = _t(p)
        assert c.count("{") == c.count("}")
