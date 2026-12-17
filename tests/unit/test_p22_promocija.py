"""P22: automatska promocija dinamickih kalkova je ugasena po zadanom (R11b-1,3,4,5)."""
import ast
import sys
import types
from pathlib import Path


class _Engine:
    def __init__(self):
        self.poruke = []

    def log(self, msg, nivo="info"):
        self.poruke.append((msg, nivo))


def _funkcija():
    src = (Path(__file__).resolve().parents[2] / "run.py").read_text(encoding="utf-8")
    for n in ast.parse(src).body:
        if isinstance(n, ast.FunctionDef) and n.name == "_obrada_karantene_kraj_knjige":
            ns = {}
            exec(compile(ast.Module(body=[n], type_ignores=[]), "run.py", "exec"), ns)
            return ns["_obrada_karantene_kraj_knjige"]
    raise AssertionError("nema _obrada_karantene_kraj_knjige u run.py")


def _lazni_lanac(monkeypatch, pozivi):
    prom = types.ModuleType("core.kalkovi.dinamicki_promoter")
    val = types.ModuleType("core.kalkovi.dinamicki_validator")

    class P:
        def promoviraj(self, dry_run=False):
            pozivi.append("promoviraj")
            return {"promoviran": []}

    class V:
        def provjeri_sve_kandidate(self, dry_run=False):
            pozivi.append("validator")
            return {"promovirati": [], "odbiti": []}

    prom.DinamickiPromoter = P
    val.DinamickiValidator = V
    monkeypatch.setitem(sys.modules, "core.kalkovi.dinamicki_promoter", prom)
    monkeypatch.setitem(sys.modules, "core.kalkovi.dinamicki_validator", val)


def test_promocija_ugasena_po_zadanom(monkeypatch):
    monkeypatch.delenv("BOOKLYFI_DINAMICKI_PROMOCIJA", raising=False)
    pozivi, engine = [], _Engine()
    _lazni_lanac(monkeypatch, pozivi)
    _funkcija()(engine)
    assert pozivi == []
    assert any("ugašena" in m for m, _ in engine.poruke)


def test_promocija_se_moze_upaliti(monkeypatch):
    monkeypatch.setenv("BOOKLYFI_DINAMICKI_PROMOCIJA", "1")
    pozivi, engine = [], _Engine()
    _lazni_lanac(monkeypatch, pozivi)
    _funkcija()(engine)
    assert pozivi == ["validator", "promoviraj"]


def test_rucna_lista_i_dalje_radi():
    from core.kalkovi import SVE_LISTE_KAT
    from core.kalkovi.dinamicki_lista import DINAMICKI_KALKOVI

    assert len(DINAMICKI_KALKOVI) > 0
    assert any(e[2] == "dinamicki" for e in SVE_LISTE_KAT)
