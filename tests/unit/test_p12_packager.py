from bs4 import BeautifulSoup

from epub.packager import _ocisti_jednoslovne_spanove


def _tekst(html):
    soup = BeautifulSoup(html, "html.parser")
    res = _ocisti_jednoslovne_spanove(soup)
    return soup.get_text(), res


def test_pravo_slovo_ostaje():
    t, res = _tekst("<p>Ona <span>I</span> on <span>a</span> ja</p>")
    assert t == "Ona I on a ja"
    assert res == (0, 2)


def test_duplikat_dropcapa_se_brise():
    t, res = _tekst("<p><span>T</span>The end</p>")
    assert t == "The end"
    assert res == (1, 0)


def test_span_sa_stilom_se_ne_dira():
    t, res = _tekst('<p><span style="font-size:1px">T</span>he end</p>')
    assert t == "The end"
    assert res == (0, 0)
