import asyncio

from network import rate_limiter as rl
from network.quota_tracker import quota_tracker


def _patch(monkeypatch, odgovori):
    brojac = {"n": 0}

    def lazna(provider, key):
        i = brojac["n"]
        brojac["n"] += 1
        return odgovori[min(i, len(odgovori) - 1)]

    monkeypatch.setattr(quota_tracker, "is_key_available", lazna)
    return brojac


def test_nedostupan_nakon_semafora_oslobada_slotove(monkeypatch):
    _patch(monkeypatch, [(True, ""), (False, "cooldown 30s (429)")])
    kljuc = "KEY_S01_A"
    before = rl._GLOBAL_SEMAPHORE._value
    try:
        asyncio.run(rl._acquire_key_orig(kljuc, "TESTPROV"))
        assert False, "trebalo je baciti RuntimeError"
    except RuntimeError as e:
        assert "nakon čekanja na red" in str(e)
    assert rl._GLOBAL_SEMAPHORE._value == before
    sem = rl.get_key_semaphore(kljuc)
    assert sem.acquire(blocking=False)
    sem.release()


def test_kratki_min_gap_se_saceka_i_prolazi(monkeypatch):
    _patch(monkeypatch, [(True, ""), (False, "min_gap (1.0s < 1.2s)"), (True, "")])
    kljuc = "KEY_S01_B"
    asyncio.run(rl._acquire_key_orig(kljuc, "TESTPROV"))
    rl.release_key(kljuc, "TESTPROV")
    sem = rl.get_key_semaphore(kljuc)
    assert sem.acquire(blocking=False)
    sem.release()
