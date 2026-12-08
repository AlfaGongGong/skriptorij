"""M06 DIO 1/2: stagger (R5-10), ponovna provjera (R5-6), brave pri cekanju (R5-7),
timeouti (R5-4/R5-19), connect timeout (R5-14). Bez mreze; sleep je lazan."""
import asyncio

import pytest
import requests

import network.http_client as hc
import network.rate_limiter as rl


def test_stagger_rezervira_termine(monkeypatch):
    waits = []

    async def fake_sleep(d, *a, **k):
        waits.append(d)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(rl, "_GLOBAL_LAST_CALL", 0.0)
    monkeypatch.setitem(rl._PROVIDER_COOLDOWN_UNTIL, "GROQ", 0.0)

    async def run():
        await asyncio.gather(*[rl._throttle_provider("GROQ", key="m06k%d" % i) for i in range(5)])

    asyncio.run(run())
    s = sorted(waits)
    assert len(s) == 4, s
    assert s[-1] >= 1.6, s
    assert all(b - a > 0.15 for a, b in zip(s, s[1:])), s


def _tracker(monkeypatch, odgovori):
    import network.quota_tracker as qt

    pozivi = []

    def fake(provider, key):
        pozivi.append(1)
        return odgovori[min(len(pozivi) - 1, len(odgovori) - 1)]

    monkeypatch.setattr(qt.quota_tracker, "is_key_available", fake)
    monkeypatch.setattr(qt.quota_tracker, "record_request", lambda *a, **k: None)

    async def fake_sleep(d, *a, **k):
        return None

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    return pozivi


def test_provjera_ponovo_nakon_cekanja(monkeypatch):
    pozivi = _tracker(monkeypatch, [(False, "min_gap 0.01s"), (True, "")])
    asyncio.run(rl.acquire_key("m06_key1", "GROQ"))
    rl.release_key("m06_key1", "GROQ")
    assert len(pozivi) >= 2


def test_nedostupan_nakon_cekanja_baca_gresku(monkeypatch):
    pozivi = _tracker(monkeypatch, [(False, "cooldown čekanje 1s")])
    with pytest.raises(RuntimeError):
        asyncio.run(rl.acquire_key("m06_key2", "GROQ"))
    assert len(pozivi) == 3
    assert rl.get_key_semaphore("m06_key2")._value == 1


def test_rpd_se_ne_ceka(monkeypatch):
    pozivi = _tracker(monkeypatch, [(False, "RPD 100/100")])
    with pytest.raises(RuntimeError):
        asyncio.run(rl.acquire_key("m06_key3", "GROQ"))
    assert len(pozivi) == 2
    assert rl.get_key_semaphore("m06_key3")._value == 1


class _Odg:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self.headers = {}
        self.text = ""
        self._body = body if body is not None else {"choices": []}

    def json(self):
        return self._body


class _Sesija:
    def __init__(self, odg=None, iznimka=None):
        self.odg = odg
        self.iznimka = iznimka
        self.kwargs = []

    def post(self, url, **kw):
        self.kwargs.append(kw)
        if self.iznimka:
            raise self.iznimka
        return self.odg


class _Flota:
    def record_request(self, *a, **k):
        pass

    def record_failure(self, *a, **k):
        pass

    def analyze_response(self, *a, **k):
        pass


class _Motor:
    fleet = _Flota()

    def log(self, *a, **k):
        pass


def _pripremi(monkeypatch, sesija):
    import network.quota_tracker as qt

    dogadaji, cooldowni = [], []

    async def acq(key, prov=None):
        dogadaji.append("acquire")

    def rel(key, prov=None):
        dogadaji.append("release")

    async def fake_sleep(d, *a, **k):
        dogadaji.append(("sleep", d))

    monkeypatch.setattr(hc, "acquire_key", acq)
    monkeypatch.setattr(hc, "release_key", rel)
    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(hc, "_get_http_session", lambda: sesija)
    monkeypatch.setattr(qt.quota_tracker, "set_key_cooldown",
                        lambda p, k, s, r="": cooldowni.append((p, k, s)))
    monkeypatch.setattr(qt.quota_tracker, "record_model_request", lambda *a, **k: None, raising=False)
    return dogadaji, cooldowni


def _posalji(prov, url="https://example.invalid/v1/chat/completions"):
    return asyncio.run(hc._async_http_post(_Motor(), url, {}, {}, prov, prov, "m06_kljuc"))


@pytest.mark.parametrize("prov,ocekivano", [("MISTRAL", 60), ("GROQ", 30), ("NVIDIA", 90), ("CEREBRAS", 30)])
def test_timeout_po_provideru(monkeypatch, prov, ocekivano):
    s = _Sesija(_Odg(200))
    _pripremi(monkeypatch, s)
    _posalji(prov)
    assert s.kwargs[0]["timeout"] == (10, ocekivano)


def test_503_oslobada_brave_prije_cekanja(monkeypatch):
    s = _Sesija(_Odg(503, {"error": {"status": "UNAVAILABLE"}}))
    d, _ = _pripremi(monkeypatch, s)
    assert _posalji("MISTRAL") is None
    assert d.count("release") == 1, d
    _cekanja = [i for i, x in enumerate(d) if isinstance(x, tuple) and x[0] == "sleep"]
    assert _cekanja, d
    assert d.index("release") < _cekanja[0], d


def test_500_oslobada_brave_prije_cekanja(monkeypatch):
    s = _Sesija(_Odg(500, {"error": {}}))
    d, _ = _pripremi(monkeypatch, s)
    assert _posalji("MISTRAL") is None
    assert d.count("release") == 1, d
    assert d.index("release") < d.index(("sleep", 2.0)), d


def test_connect_timeout_nije_cooldown_kljuca(monkeypatch):
    s = _Sesija(iznimka=requests.exceptions.ConnectTimeout("nema veze"))
    d, c = _pripremi(monkeypatch, s)
    assert _posalji("MISTRAL") is None
    assert c == []
    assert d.count("release") == 1


def test_read_timeout_ostaje_cooldown(monkeypatch):
    s = _Sesija(iznimka=requests.exceptions.ReadTimeout("sporo"))
    d, c = _pripremi(monkeypatch, s)
    assert _posalji("MISTRAL") is None
    assert len(c) == 1 and c[0][2] == 30.0


def test_ponovni_pokusaj_veze_koristi_isti_timeout(monkeypatch):
    s = _Sesija(iznimka=requests.exceptions.ConnectionError("pala veza"))
    _pripremi(monkeypatch, s)
    assert _posalji("MISTRAL") is None
    assert len(s.kwargs) == 3
    assert s.kwargs[1]["timeout"] == (10, 60)


def test_cekanje_min_gap_je_razlika_a_ne_prosli_dio():
    assert abs(rl._cekanje_za_razlog("min_gap (0.6s < 7.5s)") - 7.2) < 0.01
    assert rl._cekanje_za_razlog("provider cooldown 0s (503 server)") == 1.0
    assert rl._cekanje_za_razlog("cooldown 12s (timeout)") == 12.0
    assert rl._cekanje_za_razlog("RPD 100/100") is None


def test_async_post_nedostupan_kljuc_vraca_none(monkeypatch):
    """B01: RuntimeError iz acquire_key ne smije probiti poziv; _async_http_post vraća None."""
    import asyncio as _aio

    from network import http_client as hc

    async def _baci(key, prov=None):
        raise RuntimeError("Ključ nedostupan nakon čekanja: provider cooldown 5s (503 server)")

    monkeypatch.setattr(hc, "acquire_key", _baci)

    class _Self:
        def __init__(self):
            self.poruke = []

        def log(self, msg, level="info"):
            self.poruke.append(msg)

    s = _Self()
    r = _aio.run(hc._async_http_post(s, "http://x.invalid/b01", {}, {}, "GEMMA", "GEMINI", "b01_kljuc_1234"))
    assert r is None
    assert hc._F12_STATUS.get(("b01_kljuc_1234", "http://x.invalid/b01")) == "nedostupan"
    assert any("nedostupan" in m for m in s.poruke)
