"""Duzi HR prijevod nije halucinacija i ne smije pokretati spasavanje (trosilo je kvotu)."""
import asyncio

from tests.unit.test_l58_smoke import EN_CHUNK, HR_PREVOD, _lazni, engine  # noqa: F401

HR_DUZI = HR_PREVOD.replace("</p>", " Ni on sam, iskreno govoreći, nije to mogao sebi nikako objasniti, koliko god se trudio.</p>")


def _pokreni(engine, hr):
    spasavanja = []

    async def _spas(*a, **k):
        spasavanja.append(a)
        return None, None

    engine._call_single_provider = _spas
    engine.fleet.fleet = {"GEMINI": []}
    engine.fleet.get_active_model = lambda *a: "m"
    _lazni(engine, lambda u, p: (hr, "LAZNI"))
    asyncio.run(engine.process_chunk_with_ai(EN_CHUNK, "", "", 0, "chapter001.html"))
    return spasavanja


def test_duzi_prijevod_bez_spasavanja(engine):  # noqa: F811
    assert 1.12 < len(HR_DUZI) / len(EN_CHUNK) < 1.5
    assert not _pokreni(engine, HR_DUZI)


def test_prekratak_prijevod_i_dalje_spasava(engine):  # noqa: F811
    assert _pokreni(engine, "<p>Starac je hodao cestom i nije znao.</p>")
