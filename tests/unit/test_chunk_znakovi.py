"""Blok s puno oznaka i malo rijeci dijeli se i po znakovima."""
from bs4 import BeautifulSoup

from core.chunking import MAX_CHARS, chunk_html

STAVKA = '<p class="calibre6"><a class="calibre11" href="split_%03d.html#filepos2771">Naslov %d</a></p>\n'
TOC = "".join(STAVKA % (i, i) for i in range(190))


def _rijeci(x):
    return BeautifulSoup(x, "html.parser").get_text(" ", strip=True).split()


def test_sadrzaj_se_dijeli_bez_gubitka():
    for ulaz in (TOC, "<div>" + TOC + "</div>"):
        ch = chunk_html(ulaz)
        assert len(ch) > 1
        assert all(len(c) <= MAX_CHARS + 500 for c in ch)
        assert _rijeci("".join(ch)) == _rijeci(ulaz)


def test_obican_tekst_ostaje_jedan_blok():
    assert len(chunk_html("<p>Ovo je obicna recenica.</p>" * 50)) == 1
