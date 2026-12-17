from bs4 import BeautifulSoup

from core import model_profiles as MP
from processing import workers as W


def test_svi_anti_patterni_su_sigurni():
    for p in MP.PROFILI.values():
        for a in p.anti_patterne:
            assert MP._anti_pattern_siguran(a), (p.ime, a)


def test_prijevod_se_ne_brise_anti_patternima():
    t = "<p>Naravno, rekao je. Video sam ga.</p>"
    for ime in list(MP.PROFILI)[:8]:
        assert W._ocisti_anti_patterne(t, ime) == t


def test_dijalog_normalizator_ne_dira_komentar_s_originalom():
    h = '<p>[[MANUAL: chunk 1, dio 1]]<!-- EN: "Hello," he said -- and left. --></p>'
    out, n, _ = W._normalizuj_dijalog_pipeline(h)
    assert '<!-- EN: "Hello," he said -- and left. -->' in out


def test_dijalog_normalizator_pretvara_navodnike_u_crticu():
    out, n, _ = W._normalizuj_dijalog_pipeline('<p>"Zdravo", rekao je.</p>')
    assert n >= 1 and out.startswith("<p>—")
