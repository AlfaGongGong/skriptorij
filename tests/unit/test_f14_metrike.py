import logging

from core import metrics
from core.metrics import (
    _navodnici_greske,
    _normalizuj_broj,
    check_accuracy,
    compute_metrics,
)
from core.strukturna_kapija import provjeri, skini_tisucice


def _kodovi(hr, en, glosar=None):
    return [i["code"] for i in check_accuracy(hr, en, glosar or {})["issues"]]


def test_hrvatski_navodnici_nisu_greska():
    assert _navodnici_greske("Rekao je \u201edobro\u201d i otišao.") == 0
    assert _navodnici_greske("Rekao je \u201edobro\u201c i otišao.") == 0
    assert _navodnici_greske("He said \u201cfine\u201d and left.") == 0


def test_neparni_navodnici_i_dalje_greska():
    assert _navodnici_greske("Rekao je \u201edobro i otišao.") == 1
    assert _navodnici_greske("He said \u201cfine and left.") == 1


def test_compute_metrics_hr_navodnici_bez_tipografske_greske():
    m = compute_metrics("<p>Rekao je \u201edobro\u201d i otišao kući.</p>")
    assert m["tipografija_greske"] == 0


def test_normalizacija_tisucica():
    assert skini_tisucice("1,000") == "1000"
    assert skini_tisucice("1.000") == "1000"
    assert skini_tisucice("1 000") == "1000"
    assert skini_tisucice("1\u00a0000") == "1000"
    assert skini_tisucice("1,000,000") == "1000000"
    assert skini_tisucice("godine 2005 100 ljudi") == "godine 2005 100 ljudi"
    assert _normalizuj_broj("1,000") == "1000"
    assert _normalizuj_broj("1 000") == "1000"
    assert _normalizuj_broj("3,5") == "3.5"
    assert _normalizuj_broj("2005") == "2005"


def test_check_accuracy_tisucice_nisu_razlika_brojeva():
    en = "<p>He had 1,000 coins.</p>"
    for hr in (
        "<p>Imao je 1000 novčića.</p>",
        "<p>Imao je 1.000 novčića.</p>",
        "<p>Imao je 1 000 novčića.</p>",
        "<p>Imao je 1\u00a0000 novčića.</p>",
    ):
        assert "brojevi_razlika" not in _kodovi(hr, en), hr


def test_check_accuracy_prava_razlika_brojeva_ostaje():
    en = "<p>He had 1,000 coins.</p>"
    assert "brojevi_razlika" in _kodovi("<p>Imao je 2 000 novčića.</p>", en)


def test_kapija_tisucice():
    en = "<p>He had 1,000 coins.</p>"
    for hr in ("<p>Imao je 1 000 novčića.</p>", "<p>Imao je 1000 novčića.</p>", "<p>Imao je 1.000 novčića.</p>"):
        assert not [r for r in provjeri(en, hr) if r.startswith("brojevi")], hr
    assert [r for r in provjeri(en, "<p>Imao je 2 000 novčića.</p>") if r.startswith("brojevi")]


def test_imena_s_padezima():
    en = "<p>I saw Ana in town.</p>"
    assert "imena_nedostaju" not in _kodovi("<p>Vidio sam Anu u gradu.</p>", en, {"Ana": "Ana"})
    assert "imena_nedostaju" in _kodovi("<p>Vidio sam nekoga u gradu.</p>", en, {"Ana": "Ana"})


def test_visercjecno_ime_s_padezom():
    en = "<p>The Red Queen spoke.</p>"
    hr = "<p>Nije ništa rekao Crvenoj kraljici.</p>"
    assert "imena_nedostaju" not in _kodovi(hr, en, {"Red Queen": "Crvena kraljica"})


def test_docstring_bez_todo():
    assert "TODO" not in (check_accuracy.__doc__ or "")


def test_greska_ekstrakcije_se_loguje(monkeypatch, caplog):
    def _puca(_t):
        raise ValueError("kvar")

    monkeypatch.setattr(metrics, "_ekstrahuj_cist_tekst", _puca)
    with caplog.at_level(logging.WARNING):
        assert metrics._cist("x") == ""
    assert "ekstrakcija" in caplog.text
