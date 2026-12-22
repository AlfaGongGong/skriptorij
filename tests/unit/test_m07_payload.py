"""M07: zajednicki payload (R5-12), proxy cache (R5-13), fallback s kontekstom (R5-15). Bez mreze."""
import asyncio
import json
import time

import network.http_client as hc


def test_helper_nvidia_i_groq():
    p = hc._dopuni_payload_openai("NVIDIA", "m", {"max_tokens": 100})
    assert p["chat_template_kwargs"] == {"thinking": False}
    g = hc._dopuni_payload_openai("GROQ", "openai/gpt-oss-120b", {"max_tokens": 2400})
    assert g["reasoning_effort"] == "none" and g["max_tokens"] == 6000
    g2 = hc._dopuni_payload_openai("GROQ", "llama-3.3-70b", {"max_tokens": 2400})
    assert g2["reasoning_effort"] == "none" and g2["max_tokens"] == 2400
    m = hc._dopuni_payload_openai("MISTRAL", "mistral-small-latest", {"max_tokens": 2400})
    assert m == {"max_tokens": 2400}


class _F:
    def get_best_key(self, p):
        return "m07_k"


class _Motor:
    fleet = _F()

    def log(self, *a, **k):
        pass


def _async_payload(monkeypatch, prov, model):
    snimljeno = []

    async def fake_post(self_, url, headers, payload, p, pu, key, _proxy=None):
        snimljeno.append(dict(payload))
        return {"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}]}

    async def fs(d, *a, **k):
        return None

    monkeypatch.setattr(hc, "_async_http_post", fake_post)
    monkeypatch.setattr(asyncio, "sleep", fs)
    rez = asyncio.run(hc._call_single_provider(_Motor(), prov, model, "sys", "user", 0.5, 2400))
    assert rez[0] == "ok"
    return snimljeno[0]


def test_async_put_dobiva_iste_postavke(monkeypatch):
    p = _async_payload(monkeypatch, "GROQ", "openai/gpt-oss-120b")
    assert p["reasoning_effort"] == "none" and p["max_tokens"] == 6000
    n = _async_payload(monkeypatch, "NVIDIA", "neki/model")
    assert n["chat_template_kwargs"] == {"thinking": False}


def test_async_ekstre_se_mogu_ugasiti(monkeypatch):
    monkeypatch.setenv("BOOKLYFI_ASYNC_EKSTRE", "0")
    p = _async_payload(monkeypatch, "GROQ", "openai/gpt-oss-120b")
    assert "reasoning_effort" not in p and p["max_tokens"] == 2400


def test_proxy_prazan_popis_se_pamti(monkeypatch, tmp_path):
    cfg = tmp_path / "dev_api.json"
    monkeypatch.setattr("config.settings.CONFIG_PATH", str(cfg))
    monkeypatch.setattr(hc, "_proxy_cache", [])
    monkeypatch.setattr(hc, "_proxy_prazno_do", 0.0)
    assert hc._load_proxies() == []
    assert hc._proxy_prazno_do > time.time()
    cfg.write_text(json.dumps({"PROXIES": ["1.2.3.4:8080"]}), encoding="utf-8")
    assert hc._load_proxies() == []  # unutar 60 s se ne cita ponovo
    monkeypatch.setattr(hc, "_proxy_prazno_do", 0.0)
    ucitano = hc._load_proxies()
    assert ucitano == [{"http": "http://1.2.3.4:8080", "https": "http://1.2.3.4:8080"}]


class _Odg:
    def __init__(self, d):
        self._b = json.dumps(d).encode()

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _Flota:
    def get_best_key(self, p):
        return "m07_k"

    def get_active_model(self, p):
        return "gemini-x"


def _kontekst(monkeypatch, odgovor, system="sys"):
    import api_fleet
    import network.model_discovery as md
    import network.quota_tracker as qt

    zahtjevi = []

    def fake_urlopen(req, timeout=None):
        zahtjevi.append(json.loads(req.data))
        return _Odg(odgovor)

    monkeypatch.setattr(api_fleet, "get_active_fleet", lambda: _Flota())
    monkeypatch.setattr(api_fleet, "get_shared_fleet", lambda *a, **k: _Flota())
    monkeypatch.setattr(md, "get_cached_model_list", lambda p: [])
    monkeypatch.setattr(md, "get_dead_models", lambda p: [])
    monkeypatch.setattr(qt.quota_tracker, "is_model_available", lambda *a, **k: (True, ""))
    monkeypatch.setattr(qt.quota_tracker, "record_model_request", lambda *a, **k: None, raising=False)
    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    rez = hc._posalji_na_gemini_s_kontekstom(system, "Neki tekst za obradu.", 500, 5)
    return rez, zahtjevi


def test_kontekst_bez_triler_i_samo_prijevod(monkeypatch):
    od = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "Dovoljno dug odgovor."}]}}]}
    rez, zah = _kontekst(monkeypatch, od, system=None)
    assert rez == "Dovoljno dug odgovor."
    tekst = zah[0]["contents"][0]["parts"][0]["text"]
    assert "triler" not in tekst.lower()
    assert "SAMO prijevod" not in tekst


def test_kontekst_odrezan_se_odbacuje(monkeypatch):
    od = {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "Pola odgovora koji je odrezan"}]}}]}
    rez, _ = _kontekst(monkeypatch, od)
    assert rez is None
