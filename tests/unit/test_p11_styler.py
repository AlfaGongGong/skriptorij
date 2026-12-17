import pytest
from bs4 import BeautifulSoup

from epub.styler import _dodaj_dropcap, _skrati_overlap, _ukloni_sve


def _rijeci(n, pref="w"):
    return " ".join(f"{pref}{i}" for i in range(n))


def test_overlap_html_se_ne_dira():
    prev = _rijeci(20)
    nxt = "<p>" + _rijeci(20) + " <em>novi</em> kraj</p>"
    assert _skrati_overlap(prev, nxt) == (nxt, 0)


def test_overlap_plain_cuva_odlomke():
    prev = _rijeci(20)
    nxt = _rijeci(20) + " rep\n\nDrugi odlomak"
    out, n = _skrati_overlap(prev, nxt)
    assert n == 20
    assert out == "rep\n\nDrugi odlomak"


def test_dropcap_ne_mijenja_velicinu_slova_teksta():
    orig = "ivan je isao kroz sumu i pricao je o svemu sto ga je mucilo godinama unazad."
    soup = BeautifulSoup("<html><body><h1>N</h1><p>" + orig + "</p></body></html>", "html.parser")
    if not _dodaj_dropcap(soup):
        pytest.skip("dropcap slika nije dostupna u ovom okruzenju")
    _ukloni_sve(soup)
    assert soup.find("p").get_text().strip() == orig
