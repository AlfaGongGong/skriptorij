import asyncio
from types import SimpleNamespace

import processing.pipeline as P


def _ns():
    ns = SimpleNamespace(poruke=[], chunk_skips=0)
    ns.log = lambda msg, ltype="info", en_text="": ns.poruke.append((ltype, msg))
    return ns


def test_prekinut_vraca_truncated():
    ns = _ns()
    assert P._kapija_prekinut(ns, "Ovo je kraj.", "Ovo je kra", "a", 1) == "TRUNCATED"
    assert ns.chunk_skips == 1
    assert P._kapija_prekinut(ns, "Ovo je kraj.", "Ovo je kraj.", "a", 1) is None


def test_en_rec_odbija_dvaput_pa_fail_open(monkeypatch):
    monkeypatch.setattr(P, "_en_recenice", lambda t: 3)
    ns = _ns()
    r = [P._kapija_en_rec(ns, "x", "a", 7, "prijevodu") for _ in range(3)]
    assert r == ["EN_REC", "EN_REC", None]
    assert ns.chunk_skips == 2


def test_en_rec_ispod_praga_prolazi(monkeypatch):
    monkeypatch.setattr(P, "_en_recenice", lambda t: 1)
    ns = _ns()
    assert P._kapija_en_rec(ns, "x", "a", 1, "lekturi") is None
    assert ns.chunk_skips == 0


def test_en_rec_greska_ne_rusi_blok(monkeypatch):
    def pada(_t):
        raise RuntimeError("pao")

    monkeypatch.setattr(P, "_en_recenice", pada)
    ns = _ns()
    assert P._kapija_en_rec(ns, "x", "a", 1, "lekturi") is None
    assert any(lt == "warning" for lt, _ in ns.poruke)


def test_naslov_en_odbija():
    ns = _ns()
    html = '<div class="ct">THE END</div>'
    r = asyncio.run(P._kapije_ct_glosar_oov(ns, html, "a", 1, "", "prijevod"))
    assert r == "EN_REC"
    assert ns.chunk_skips == 1


def test_gate_cirilica_vraca_tekst():
    ns = _ns()
    r = P._gate_cirilica(ns, "<p>Ovo je tekst.</p>", "a", 1)
    assert isinstance(r, str) and "tekst" in r
