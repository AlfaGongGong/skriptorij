from pathlib import Path

from processing.retro import (
    _jedinstveni_chk,
    _novi_tekst_je_siguran,
    _ocisti_stem,
)


def test_ocisti_stem():
    assert _ocisti_stem(Path("a.html_blok_0.prevod.chk")) == "a.html_blok_0"
    assert _ocisti_stem(Path("a.html_blok_0.chk")) == "a.html_blok_0"


def test_jedinstveni_pravi_chk_ima_prednost():
    a = [Path("a_blok_0.prevod.chk"), Path("a_blok_0.chk"), Path("a_blok_1.prevod.chk")]
    for lista in (a, list(reversed(a))):
        out = _jedinstveni_chk(lista)
        assert [p.name for p in out] == ["a_blok_0.chk", "a_blok_1.prevod.chk"]


def test_prazan_ili_skracen_nije_siguran():
    stari = "<p>Ovo je dovoljno dug odlomak teksta za provjeru.</p>"
    assert not _novi_tekst_je_siguran(stari, "")
    assert not _novi_tekst_je_siguran(stari, "<p>Kratko</p>")
    assert _novi_tekst_je_siguran(stari, stari.replace("dug", "dugačak"))
    assert _novi_tekst_je_siguran("", "")
