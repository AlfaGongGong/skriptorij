import asyncio
from types import SimpleNamespace

import core.engine as E
from core.quality import _QUALITY_RESCUE_THRESHOLD

K = E.SkriptorijAllInOne


def _hvataj_send(monkeypatch):
    uhvaceno = []

    async def lazni(eng, prag):
        uhvaceno.append(prag)
        return "ok"

    monkeypatch.setattr("processing.retro.send_to_fix", lazni)
    return uhvaceno


def test_send_to_fix_zadani_prag_je_jedinstveni(monkeypatch):
    u = _hvataj_send(monkeypatch)
    asyncio.run(K.send_to_fix(SimpleNamespace()))
    assert u == [_QUALITY_RESCUE_THRESHOLD]


def test_send_to_fix_izricit_prag_ostaje(monkeypatch):
    u = _hvataj_send(monkeypatch)
    asyncio.run(K.send_to_fix(SimpleNamespace(), 7.0))
    asyncio.run(K.send_to_fix(SimpleNamespace(), 0.0))
    assert u == [7.0, 0.0]


def test_rod_korekcija_zadani_prag_je_jedinstveni(monkeypatch):
    u = []

    def lazna(eng, samo_loše=False, bad_threshold=None):
        u.append(bad_threshold)
        return {}

    monkeypatch.setattr("processing.retro.retroaktivna_rod_korekcija", lazna)
    K.retroaktivna_rod_korekcija(SimpleNamespace())
    K.retroaktivna_rod_korekcija(SimpleNamespace(), bad_threshold=5.0)
    assert u == [_QUALITY_RESCUE_THRESHOLD, 5.0]
