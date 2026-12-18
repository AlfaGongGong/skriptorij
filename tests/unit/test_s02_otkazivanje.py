import asyncio

from network import rate_limiter as rl
from network.quota_tracker import quota_tracker


def test_otkazivanje_na_cekanju_oslobada_sve_slotove(monkeypatch):
    monkeypatch.setattr(quota_tracker, "is_key_available", lambda p, k: (True, ""))
    kljuc = "KEY_S02_A"
    prov = "TESTPROV2"

    async def main():
        key_sem = rl.get_key_semaphore(kljuc)
        prov_sem = rl.get_provider_semaphore(prov)
        assert key_sem.acquire(blocking=False)  # netko drugi drzi kljuc
        g0 = rl._GLOBAL_SEMAPHORE._value
        p0 = prov_sem._value
        t = asyncio.create_task(rl.acquire_key(kljuc, prov))
        await asyncio.sleep(2.0)  # ceka na key semafor, provider i globalni su uzeti
        t.cancel()
        try:
            await t
        except asyncio.CancelledError:
            pass
        key_sem.release()
        assert rl._GLOBAL_SEMAPHORE._value == g0
        assert prov_sem._value == p0
        assert key_sem.acquire(blocking=False)
        key_sem.release()

    asyncio.run(main())


def test_otkazivanje_u_throttleu_ne_zakljucava_kljuc(monkeypatch):
    monkeypatch.setattr(quota_tracker, "is_key_available", lambda p, k: (True, ""))
    kljuc = "KEY_S02_B"
    prov = "TESTPROV3"

    async def main():
        g0 = rl._GLOBAL_SEMAPHORE._value
        t = asyncio.create_task(rl.acquire_key(kljuc, prov))
        await asyncio.sleep(0.01)  # jos u throttleu / pocetku
        t.cancel()
        try:
            await t
        except asyncio.CancelledError:
            pass
        if not t.cancelled():
            # zadatak je stigao zavrsiti prije otkazivanja: pozivatelj mora osloboditi
            rl.release_key(kljuc, prov)
        sem = rl.get_key_semaphore(kljuc)
        assert sem.acquire(blocking=False)
        sem.release()
        assert rl._GLOBAL_SEMAPHORE._value == g0

    asyncio.run(main())
