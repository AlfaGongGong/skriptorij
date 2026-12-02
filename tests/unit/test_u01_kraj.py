# -*- coding: utf-8 -*-
"""U01a: jasan kraj procesa, bez Downloada (staticke provjere fajlova)."""
from pathlib import Path

R = Path(__file__).resolve().parents[2]


def _t(p):
    return (R / p).read_text("utf-8")


def test_revizija_ima_jasan_kraj():
    h = _t("templates/revizija.html")
    for k in ("function zKraj", "function zProgres", 'id="z-kraj"', 'id="b-pocetna"', "zKraj(s);"):
        assert k in h, k
    skripta = h.split("<script>")[1]
    assert "{{" not in skripta and "{%" not in skripta   # Jinja ne smije dirati JS


def test_main_js_bez_download_prozora():
    j = _t("static/js/main.js")
    assert 'dlBtn.onclick = () => { window.location.href = "/api/download"' not in j
    assert "showReport(s); } catch (_) {} }, 800" not in j
    assert 'finalBtn?.classList.remove("hidden")' not in j


def test_main_js_ima_kraj_i_spinner_staje():
    j = _t("static/js/main.js")
    assert "function _kraj_prikaz" in j
    assert "window._procAktivan = engineActive" in j
    assert "window._procAktivan !== false" in j


def test_main_js_stilizacija_bez_preuzimanja():
    j = _t("static/js/main.js")
    assert "$btnDlEpub.style.display = 'inline-flex'" not in j
