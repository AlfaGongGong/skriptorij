from bs4 import BeautifulSoup

from core.chunking import _sigurno_rezi


def _rijeci(html):
    return len(BeautifulSoup(html, "html.parser").get_text(" ", strip=True).split())


def test_blok_s_oznakama_se_ne_dira():
    c = "<p><em>x</em> " + "rijec. " * 1100 + "</p>"
    assert _sigurno_rezi(c, 100) == [c]


def test_blok_s_klasom_ili_naslovom_se_ne_dira():
    c1 = '<p class="a">' + "rijec. " * 1100 + "</p>"
    c2 = "<h2>Naslov</h2><p>" + "rijec. " * 1100 + "</p>"
    assert _sigurno_rezi(c1, 100) == [c1]
    assert _sigurno_rezi(c2, 100) == [c2]


def test_obican_p_se_i_dalje_rezi_bez_gubitka_rijeci():
    c = "<p>" + "rijec. " * 1100 + "</p>"
    izlaz = _sigurno_rezi(c, 100)
    assert len(izlaz) > 1
    assert sum(_rijeci(x) for x in izlaz) == 1100
