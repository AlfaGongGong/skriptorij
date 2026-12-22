# B01-D1: epub/styler.py (R12-4, R12-8, R13-6, R13a-4, R13a-5, R13a-15, R13c-6)
import time
from pathlib import Path

from bs4 import BeautifulSoup

import epub.styler as S

BS = chr(92)
DUGO = "Ovo je dugacak odlomak teksta koji se ponavlja, i ima vise od osamdeset znakova ukupno u sebi."


def _soup(h):
    return BeautifulSoup(h, "html.parser")


# ---- R12-4
def test_r12_4_prefiks_se_uklanja_a_duzi_ostaje():
    s = _soup("<body><p>" + DUGO + "</p><p>" + DUGO + " Nastavak koji ga cini duzim.</p><p>Sasvim drugi tekst bez veze s ostalim odlomcima u poglavlju.</p></body>")
    n = S._ukloni_duplikate_p(s)
    t = [p.get_text() for p in s.find_all("p")]
    assert n == 1 and len(t) == 2 and "Nastavak" in t[0], t


def test_r12_4_kratka_replika_ispod_praga_ostaje():
    kratka = "Ne, nikada vise to necu ponoviti, rekla je tiho i okrenula se."  # < 80 znakova
    assert 30 <= len(kratka) < 80
    s = _soup("<body><p>" + kratka + "</p><p>Medu tim.</p><p>" + kratka + "</p></body>")
    assert S._ukloni_duplikate_p(s) == 0 and len(s.find_all("p")) == 3


def test_r12_4_brzo_na_velikom_poglavlju():
    ps = "".join("<p>Odlomak broj %d. %s</p>" % (i, "rijec " * 30) for i in range(3000))
    s = _soup("<body>" + ps + "</body>")
    t0 = time.time()
    assert S._ukloni_duplikate_p(s) == 0
    assert time.time() - t0 < 5


# ---- R12-8
def test_r12_8_nav_u_podmapi_unquote_i_dvije_tocke():
    nav = '<nav epub:type="toc"><ol><li><a href="../Text/pog%201.xhtml#a">Prvo</a></li><li><a href="../Text/p2.xhtml">Drugo</a></li></ol></nav>'
    files = {"OEBPS/nav/toc.xhtml": nav.encode(), "OEBPS/Text/pog 1.xhtml": b"x", "OEBPS/Text/p2.xhtml": b"x"}
    m = S._izvuci_toc_mapu(files, "OEBPS")
    assert m.get("OEBPS/Text/pog 1.xhtml") == "Prvo" and m.get("OEBPS/Text/p2.xhtml") == "Drugo", m


def test_r12_8_ncx_i_stari_oblik_i_trazenje():
    ncx = '<ncx><navMap><navPoint><navLabel><text>Prvo</text></navLabel><content src="Text/c%201.xhtml#x"/></navPoint></navMap></ncx>'
    files = {"OEBPS/toc.ncx": ncx.encode(), "OEBPS/Text/c 1.xhtml": b"x"}
    m = S._izvuci_toc_mapu(files, "OEBPS")
    assert m == {"OEBPS/Text/c 1.xhtml": "Prvo"}, m
    assert S._toc_trazi(m, "Text/c%201.xhtml", "OEBPS/Text/c%201.xhtml") == "Prvo"
    # stari oblik: href vec pocinje s opf_dir, a nav je u korijenu arhive
    nav = '<nav epub:type="toc"><ol><li><a href="OEBPS/Text/a.xhtml">A</a></li></ol></nav>'
    m2 = S._izvuci_toc_mapu({"nav.xhtml": nav.encode(), "OEBPS/Text/a.xhtml": b"x"}, "OEBPS")
    assert m2 == {"OEBPS/Text/a.xhtml": "A"}, m2


# ---- R13-6
def _blok(n, rijec="lipa"):
    return "<p>" + " ".join("%s%d" % (rijec, i) for i in range(n)) + "</p>"


def test_r13_6_isti_dugi_blokovi_se_brisu():
    a = _blok(30)
    assert S._nadji_duplikate_blokova([a, "<p>nesto sasvim drugo " + "x " * 5 + "</p>", a], [0, 1, 2], "f.xhtml", "kn_test") == {2}


def test_r13_6_kratki_blok_ostaje():
    a = _blok(10)
    assert S._nadji_duplikate_blokova([a, a], [0, 1], "f.xhtml", "kn_test") == set()


def test_r13_6_kratak_sadrzan_u_dugom_ostaje():
    dug = _blok(200)
    kratak = _blok(25)
    assert S._nadji_duplikate_blokova([dug, kratak], [0, 1], "f.xhtml", "kn_test") == set()


# ---- R13a-4
def test_r13a_4_emoji_u_u_obliku():
    s = _soup("<body><p>Ha " + BS + "ud83d" + BS + "ude00 ok " + BS + "u010d</p></body>")
    S._razdvoji_literalne_nl(s)
    assert s.find("p").get_text() == "Ha \U0001F600 ok \u010d"
    str(s).encode("utf-8")


def test_r13a_4_samostalni_surogat_ne_rusi_zapis():
    s = _soup("<body><p>Pa " + BS + "ud83d kraj</p></body>")
    S._razdvoji_literalne_nl(s)
    str(s).encode("utf-8")


# ---- R13a-15
def test_r13a_15_ugnijezdeni_tagovi_i_doslovni_nl():
    s = _soup("<body><p>Prvi <em>a</em> tekst" + BS + "n" + BS + "nDrugi dio <em>b</em> kraj</p></body>")
    n = S._razdvoji_literalne_nl(s)
    ps = s.find_all("p")
    assert n == 1 and len(ps) == 2, str(s)
    assert ps[0].get_text() == "Prvi a tekst" and ps[1].get_text() == "Drugi dio b kraj", str(s)
    assert BS + "n" not in str(s)


def test_r13a_15_nl_unutar_em_postaje_razmak():
    s = _soup("<body><p>Pocetak <em>x" + BS + "ny</em> kraj</p></body>")
    S._razdvoji_literalne_nl(s)
    assert BS + "n" not in str(s) and len(s.find_all("p")) == 1
    assert s.find("p").get_text() == "Pocetak x y kraj"


# ---- R13a-5
def test_r13a_5_tekst_iza_diva_u_istom_spanu_ostaje_iza():
    s = _soup("<body><p>A <span>B <div>X</div> C</span> D</p></body>")
    assert S._div_iz_inline(s) == 1
    assert s.find("div").find_parent(["p"]) is None
    tekst = " ".join(s.get_text(" ").split())
    assert tekst == "A B X C D", tekst


def test_r13a_5_jednostavan_slucaj_kao_prije():
    s = _soup("<body><p>Prije <div>X</div> Poslije</p></body>")
    S._div_iz_inline(s)
    assert [e.name for e in s.body.find_all(True, recursive=False)] == ["p", "div", "p"]
    assert " ".join(s.get_text(" ").split()) == "Prije X Poslije"


# ---- R13c-6
def test_r13c_6_los_dokument_vraca_ok_false_s_imenom(monkeypatch):
    fixture = Path(__file__).resolve().parents[1] / "golden" / "fixtures"
    epubi = sorted(fixture.glob("*.epub"))
    if not epubi:
        return
    import core.jezik_epub as J

    monkeypatch.setattr(J, "ocijeni_knjigu", lambda *a, **k: (True, "", {}))

    def puca(soup):
        raise RuntimeError("probni pad")

    monkeypatch.setattr(S, "_normalizuj", puca)
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        r = S.run_epub_styler(str(epubi[0]), output_path=str(Path(d) / "o.epub"))
    assert r.get("ok") is False
    assert "probni pad" in r.get("error", "") and (".xhtml" in r["error"] or ".html" in r["error"]), r
