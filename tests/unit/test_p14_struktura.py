import asyncio

import pytest

from processing import pipeline as P


class Fake:
    def __init__(self, odgovori):
        self.odgovori = list(odgovori)

    def log(self, *a, **k):
        pass

    async def _call_ai_engine(self, prompt, idx, **kw):
        return self.odgovori.pop(0)


@pytest.fixture(autouse=True)
def _bez_extracta(monkeypatch):
    monkeypatch.setattr(P, "_smart_extract", lambda r: r)


def _run(f, chunk):
    return asyncio.run(P._posalji_po_paragrafima(f, chunk, 1, "k.xhtml", "sys", "tip"))


def test_naslov_ostaje_naslov_kad_model_vrati_p():
    u = P._f14_uskladi_okvir("h2", '<h2 id="a">Title</h2>', "<p>Naslov</p>")
    assert u == '<h2 id="a">Naslov</h2>'


def test_naslov_bez_oznaka_se_omota():
    assert P._f14_uskladi_okvir("h3", "<h3>Title</h3>", "Naslov") == "<h3>Naslov</h3>"


def test_lista_s_manje_stavki_se_odbija():
    assert P._f14_uskladi_okvir("ul", "<ul><li>a</li><li>b</li></ul>", "<ul><li>x</li></ul>") is None


def test_lista_gola_tekst_se_odbija():
    assert P._f14_uskladi_okvir("ul", "<ul><li>a</li><li>b</li></ul>", "a, b") is None


def test_lista_ol_umjesto_ul_se_ispravlja():
    u = P._f14_uskladi_okvir("ul", "<ul><li>a</li></ul>", "<ol><li>x</li></ol>")
    assert u == "<ul><li>x</li></ul>"


def test_odlomak_ostaje_kao_prije():
    assert P._f14_uskladi_okvir("p", "<p>A</p>", "Tekst") == "<p>Tekst</p>"
    assert P._f14_uskladi_okvir("p", "<p>A</p>", "<p>Tekst</p>") == "<p>Tekst</p>"


def test_citat_ostaje_citat():
    u = P._f14_uskladi_okvir("blockquote", "<blockquote>A</blockquote>", "<p>Citat</p>")
    assert u == "<blockquote>Citat</blockquote>"


def test_naslov_pretvoren_u_p_vraca_se_u_naslov_u_petlji():
    f = Fake([("<p>Naslov</p>", "G")])
    out, mark = _run(f, "<h2>Title</h2>")
    assert mark == 0 and out == "<h2>Naslov</h2>"


def test_losa_lista_dva_puta_daje_marker_a_original_ostaje():
    f = Fake([("a, b", "G"), ("a, b", "G")])
    out, mark = _run(f, "<ul><li>a</li><li>b</li></ul>")
    assert mark == 1
    assert "[[MANUAL: chunk 1, dio 1]]" in out
    assert "<li>a</li>" in out


def test_losa_lista_pa_dobar_ponovni_pokusaj():
    f = Fake([("a, b", "G"), ("<ul><li>x</li><li>y</li></ul>", "G")])
    out, mark = _run(f, "<ul><li>a</li><li>b</li></ul>")
    assert mark == 0 and out == "<ul><li>x</li><li>y</li></ul>"
