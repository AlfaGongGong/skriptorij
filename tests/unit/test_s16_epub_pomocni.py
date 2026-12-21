"""S16: epub/manager.py, epub/ocisti.py, epub/styling.py (R15a-12, R15a-15, R15a-16, R15a-18)."""
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from bs4 import BeautifulSoup

from epub import manager as M
from epub.ocisti import ocisti_epub
from epub.styling import _inject_epub_global_css

STRANICA_SVG = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>t</title></head><body>'
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10" preserveAspectRatio="xMidYMid meet">'
    '<defs><linearGradient id="g" gradientUnits="userSpaceOnUse"><stop offset="0"/></linearGradient></defs>'
    '<rect width="10" height="10" fill="url(#g)"/></svg>'
    '<p>Tekst</p><img src="nema.jpg"/></body></html>'
)
STRANICA_CISTA = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>t</title></head><body>'
    '<p>Tekst</p><img src="img.png"/></body></html>'
)
PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 4


def _epub(putanja, stranica):
    with zipfile.ZipFile(putanja, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("OEBPS/c1.xhtml", stranica, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/img.png", PNG, compress_type=zipfile.ZIP_STORED)


def test_manager_ne_cisti_kad_stilizacija_nije_uspjela(tmp_path, monkeypatch):
    import epub.ocisti as oc

    f = tmp_path / "ulaz.epub"
    f.write_bytes(b"x")
    pozivi = []
    monkeypatch.setattr(
        M.EpubStylerManager, "_stilizuj_bez_ciscenja",
        lambda self, *a, **k: {"ok": False, "epub_path": str(f), "error": "x"},
    )
    monkeypatch.setattr(oc, "ocisti_epub", lambda p, dry=False: pozivi.append(p) or {})
    r = M.EpubStylerManager(f).stilizuj()
    assert r["ok"] is False
    assert pozivi == []
    assert "ocisceno" not in r


def test_manager_cisti_kad_je_stilizacija_uspjela(tmp_path, monkeypatch):
    import core.epub_popravci as ep
    import epub.ocisti as oc

    f = tmp_path / "izlaz.epub"
    f.write_bytes(b"x")
    pozivi = []
    monkeypatch.setattr(
        M.EpubStylerManager, "_stilizuj_bez_ciscenja",
        lambda self, *a, **k: {"ok": True, "epub_path": str(f), "chapters": 1},
    )
    monkeypatch.setattr(oc, "ocisti_epub", lambda p, dry=False: pozivi.append(p) or {"img": 0})
    monkeypatch.setattr(ep, "popravi", lambda p: {"p": 1})
    r = M.EpubStylerManager(f).stilizuj()
    assert pozivi == [str(f)]
    assert r["ocisceno"] == {"img": 0}
    assert r["popravci"] == {"p": 1}


def test_ocisti_vraca_velika_slova_svg_imena(tmp_path):
    p = tmp_path / "k.epub"
    _epub(p, STRANICA_SVG)
    rez = ocisti_epub(p)
    assert rez["img"] == 1 and rez["datoteka"] == 1
    with zipfile.ZipFile(p) as z:
        tekst = z.read("OEBPS/c1.xhtml").decode("utf-8")
    assert 'viewBox="0 0 10 10"' in tekst
    assert 'preserveAspectRatio="xMidYMid meet"' in tekst
    assert "<linearGradient" in tekst and 'gradientUnits="userSpaceOnUse"' in tekst
    assert "viewbox=" not in tekst and "lineargradient" not in tekst
    assert "nema.jpg" not in tekst


def test_ocisti_ne_cita_slike_kad_nema_izmjena(tmp_path, monkeypatch):
    p = tmp_path / "k.epub"
    _epub(p, STRANICA_CISTA)
    citano = []
    original = zipfile.ZipFile.read

    def spy(self, name, pwd=None):
        citano.append(getattr(name, "filename", name))
        return original(self, name, pwd)

    monkeypatch.setattr(zipfile.ZipFile, "read", spy)
    rez = ocisti_epub(p)
    assert rez == {"img": 0, "link": 0, "datoteka": 0}
    assert "OEBPS/img.png" not in citano
    assert "OEBPS/c1.xhtml" in citano


def test_ocisti_cuva_sliku_i_mimetype_pri_izmjeni(tmp_path):
    p = tmp_path / "k.epub"
    _epub(p, STRANICA_SVG)
    ocisti_epub(p)
    with zipfile.ZipFile(p) as z:
        imena = [i.filename for i in z.infolist()]
        assert imena[0] == "mimetype"
        assert z.infolist()[0].compress_type == zipfile.ZIP_STORED
        assert z.read("mimetype") == b"application/epub+zip"
        assert z.read("OEBPS/img.png") == PNG


def test_style_ima_type_text_css_i_nema_duplikata():
    soup = BeautifulSoup("<html><head></head><body><p>x</p></body></html>", "html.parser")
    _inject_epub_global_css(soup)
    _inject_epub_global_css(soup)
    t = str(soup)
    assert t.count("<style") == 1
    assert 'type="text/css"' in t and 'id="booklyfi-style"' in t
