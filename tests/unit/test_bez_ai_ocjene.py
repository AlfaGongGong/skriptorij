import asyncio

from core.quality import _scoruj_kvalitetu
from processing.workers import _qa_ai_ocjena

CIST = "Starac je polako hodao cestom prema selu i gledao kako se sunce spusta iza brda."


async def _zabranjen(*a, **k):
    raise AssertionError("AI ocjenjivac se ne smije zvati")


def test_bez_ai_poziva(monkeypatch):
    monkeypatch.delenv("BOOKLYFI_AI_OCJENA", raising=False)
    meta = {}
    o = asyncio.run(_scoruj_kvalitetu(CIST, _zabranjen, 1, "x", meta_out=meta))
    assert o >= 8.5 and meta["status"] == "bez_ai"
    assert asyncio.run(_scoruj_kvalitetu("Prvo poglavlje: Povratak", _zabranjen, 0, "x")) >= 8.0
    assert _qa_ai_ocjena(CIST, object())["ukupno"] >= 8.5
