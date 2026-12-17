import asyncio

from core import quality

CIST = "Marko je dugo sjedio kraj prozora i gledao kako kiša pada po krovovima staroga grada. " * 2


class Lazni:
    def __init__(self):
        self.pozivi = 0

    async def _call_ai_engine(self, *a, **k):
        self.pozivi += 1
        return '{"ocjena": 9.0}', "X"


def _ocijeni(idx, uzorkuj):
    obj, meta = Lazni(), {}
    o = asyncio.run(quality._scoruj_kvalitetu(
        CIST, None, idx, "x", self_obj=obj, meta_out=meta, uzorkuj=uzorkuj))
    return o, obj.pozivi, meta["status"]


def test_cist_blok_se_preskace(monkeypatch):
    monkeypatch.delenv("BOOKLYFI_OCJENA_SVAKI", raising=False)
    assert _ocijeni(1, True) == (8.0, 0, "heur_uzorak")


def test_svaki_treci_ide_na_ai(monkeypatch):
    monkeypatch.delenv("BOOKLYFI_OCJENA_SVAKI", raising=False)
    assert _ocijeni(3, True)[1] == 1


def test_ponovna_ocjena_uvijek_ide_na_ai():
    assert _ocijeni(1, False)[1] == 1


def test_iskljucivanje_uzorka(monkeypatch):
    monkeypatch.setenv("BOOKLYFI_OCJENA_SVAKI", "1")
    assert _ocijeni(1, True)[1] == 1
