import asyncio
import threading
import time

from network import http_client as H
from processing import workers as W


class Fake:
    def __init__(self):
        self.niti = []
        self.poruke = []

    def buildlive_epub(self):
        self.niti.append(threading.get_ident())
        time.sleep(0.2)

    def log(self, m, *a, **k):
        self.poruke.append(m)


def test_live_epub_radi_u_zasebnoj_niti_i_preskace_preklapanje():
    f = Fake()

    async def run():
        await asyncio.gather(W._live_epub_u_niti(f), W._live_epub_u_niti(f))

    asyncio.run(run())
    assert len(f.niti) == 1
    assert f.niti[0] != threading.get_ident()
    assert f._live_epub_radi is False


def test_retry_odustaje_kad_je_ukupni_rok_istekao(monkeypatch):
    monkeypatch.setattr(W, "_RETRY_UKUPNI_ROK_S", -1.0)

    class Flota:
        def get_best_key(self, p):
            raise AssertionError("provider se ne smije zvati poslije roka")

    f = Fake()
    qa = {"ukupno": 3, "razlog": "slab"}
    out = W._retry_s_feedbackom(f, "tekst", "orig", qa, Flota(), 1)
    assert out == ("tekst", qa, False)


def test_api_call_koristi_kratak_connect_timeout(monkeypatch):
    zabiljezeno = {}

    class Odg:
        status_code = 500
        text = ""
        headers = {}

    class Sesija:
        def post(self, url, **kw):
            zabiljezeno["timeout"] = kw.get("timeout")
            return Odg()

    monkeypatch.setattr(H, "_get_http_session", lambda: Sesija())
    monkeypatch.setattr(H, "_get_next_proxy", lambda: None)
    monkeypatch.setattr(H.time if hasattr(H, "time") else time, "sleep", lambda s: None)
    r = H.api_call("GROQ", "m", "kljuc123456", "s", "u", timeout=77)
    assert r is None
    assert zabiljezeno["timeout"] == (10, 77)
