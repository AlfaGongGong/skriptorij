"""S01/S02: rate_limiter ponovo provjerava kljuc nakon semafora (R4-18); otkazivanje ne zakljucava slotove (R5-5)."""
import asyncio
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from network import rate_limiter as rl
from network.quota_tracker import quota_tracker as qt


def _stanje(prov):
    return rl.get_provider_semaphore(prov)._value, rl._GLOBAL_SEMAPHORE._value


@pytest.fixture()
def lazni(monkeypatch):
    zapis = {"record": 0}

    async def nop(provider, key=None):
        return None

    def record(provider, key):
        zapis["record"] += 1

    monkeypatch.setattr(rl, "_throttle_provider", nop)
    monkeypatch.setattr(qt, "record_request", record)
    return zapis


def _slijed(monkeypatch, odgovori):
    brojac = {"i": 0}

    def lazna(provider, key):
        i = brojac["i"]
        brojac["i"] += 1
        return odgovori[i] if i < len(odgovori) else (True, "")

    monkeypatch.setattr(qt, "is_key_available", lazna)
    return brojac


def test_cooldown_nakon_semafora_baca_gresku_i_otpusta_slotove(monkeypatch, lazni):
    key = "KEY_S01_COOLDOWN_0001"
    _slijed(monkeypatch, [(True, ""), (False, "cooldown 30s (429)")])
    prije = _stanje("GROQ")
    with pytest.raises(RuntimeError, match="nakon čekanja na semafor"):
        asyncio.run(rl._acquire_key_orig(key, "GROQ"))
    assert _stanje("GROQ") == prije
    sem = rl.get_key_semaphore(key)
    assert sem.acquire(blocking=False)
    sem.release()
    assert lazni["record"] == 0


def test_min_gap_nakon_semafora_se_docekuje(monkeypatch, lazni):
    key = "KEY_S01_MINGAP_0001"
    _slijed(monkeypatch, [(True, ""), (False, "min_gap (0.4s < 0.6s)")])
    cekanja = []
    pravi_sleep = asyncio.sleep

    async def sleep(s, *a, **k):
        cekanja.append(s)
        await pravi_sleep(0)

    monkeypatch.setattr(rl.asyncio, "sleep", sleep)
    prije = _stanje("GROQ")
    asyncio.run(rl._acquire_key_orig(key, "GROQ"))
    rl.release_key(key, "GROQ")
    assert lazni["record"] == 1
    assert any(0.2 <= c <= 0.3 for c in cekanja), cekanja
    assert _stanje("GROQ") == prije


def test_uspjesan_put_biljezi_zahtjev(monkeypatch, lazni):
    key = "KEY_S01_OK_0001"
    _slijed(monkeypatch, [(True, ""), (True, "")])
    prije = _stanje("GROQ")
    asyncio.run(rl._acquire_key_orig(key, "GROQ"))
    rl.release_key(key, "GROQ")
    assert lazni["record"] == 1
    assert _stanje("GROQ") == prije


def test_otkazivanje_cekanja_ne_ostavlja_zauzete_slotove(monkeypatch, lazni):
    key = "KEY_S02_CANCEL_0001"
    monkeypatch.setattr(qt, "is_key_available", lambda p, k: (True, ""))
    sem = rl.get_key_semaphore(key)
    assert sem.acquire(blocking=False)  # kljuc je zauzet: drugi poziv mora cekati
    prije = _stanje("GROQ")

    async def glavno():
        zadatak = asyncio.ensure_future(rl._acquire_key_orig(key, "GROQ"))
        await asyncio.sleep(0.4)
        zadatak.cancel()
        with pytest.raises(asyncio.CancelledError):
            await zadatak

    try:
        asyncio.run(glavno())
        assert _stanje("GROQ") == prije
    finally:
        sem.release()
