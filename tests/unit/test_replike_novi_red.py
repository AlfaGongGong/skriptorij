from bs4 import BeautifulSoup

from core import tipografija as T


def _n(h):
    s = BeautifulSoup(h, "html.parser")
    T.normaliziraj_soup(s, razdvoji=True)
    return str(s)


def test_replika_usred_odlomka_ide_u_novi_red():
    assert _n('<p>Okrenuo se. "Bježi!"</p>') == "<p>Okrenuo se.</p><p>— Bježi!</p>"
    assert _n("<p>Rekao je: „Idemo.”</p>") == "<p>Rekao je:</p><p>— Idemo.</p>"


def test_umetnuti_tag_se_cuva():
    r = _n('<p id="a"><em>Stao je. "Ne."</em></p>')
    assert r == '<p id="a"><em>Stao je.</em></p><p><em>— Ne.</em></p>'


def test_naslov_u_navodnicima_ostaje():
    assert _n('<p>Gledao sam "Titanic" jučer.</p>') == "<p>Gledao sam „Titanic” jučer.</p>"


def test_idempotentno_i_bez_zastavice_ne_dijeli():
    r = _n('<p>Ustao je. "Hej," reče. "Što je?"</p>')
    assert _n(r) == r and r.count("<p>") == 2 and "„" not in r
    assert T.normaliziraj('<p>Stao je. "Ne."</p>').count("<p>") == 1
