import zipfile

from bs4 import BeautifulSoup

from epub import provjera
from epub.parser import _ocisti_epub_html


def test_ciscenje_ne_smije_mijenjati_rijeci():
    assert provjera.isti_tekst("<p>a</p>\n<p>b</p>", "<p>a</p><p>b</p>")
    assert not provjera.isti_tekst("<p><em>a</em> b</p>", "<p><em>a</em>b</p>")
    html = "<p>x<img src='a'/>\ny</p>"
    assert provjera.isti_tekst(html, _ocisti_epub_html(html))


def test_omotac():
    a = '<p>{"finalno_polirano": "Dobar dan"}</p>'
    assert provjera.isti_tekst_bez_omotaca(a, "<p>Dobar dan</p>")
    assert not provjera.isti_tekst_bez_omotaca(a, "<p>Dobar</p>")


def test_naslov_ne_jede_tekst():
    tekst = " ".join("rijec%s" % chr(97 + i) for i in range(20))
    soup = BeautifulSoup("<body><p>%s</p></body>" % tekst, "html.parser")

    def losa(s, broj, naslov=None, knjiga=""):
        s.find("p").decompose()
        return "Naslov"

    assert provjera.dodaj_naslov_sigurno(losa, soup, 1) == "Naslov"
    assert tekst in soup.get_text()
    assert soup.find("h1").get_text() == "Naslov"


def test_gotov_epub(tmp_path):
    p = tmp_path / "k.epub"
    en = "the man was there and he said that they would go with the rest of them"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("a.xhtml", "<p>%s</p><p>[[NEPREVEDENO]]</p>" % en)
    chk = tmp_path / "chk"
    chk.mkdir()
    (chk / "b.xhtml_blok_0.chk").write_text("x", "utf-8")
    r = " | ".join(provjera.provjeri_gotov_epub(p, chk))
    assert "NEPREVEDENO" in r and "engleski" in r and "nedostaje" in r


def test_poglavlja():
    html = ("<p>" + "a " * 400 + "</p>").encode()
    r = provjera.provjeri_poglavlja([], [("x.xhtml", "marketing", html)], ["y.xhtml"], {})
    assert len(r) == 2
