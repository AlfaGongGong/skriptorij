"""M06 DIO 2/2: odrezan odgovor (R5-3), model kljuca (R5-8), rok izmedju modela (R5-9). Bez mreze."""
import asyncio
import time

import network.http_client as hc


def _gem(finish, tekst):
    return {"candidates": [{"finishReason": finish, "content": {"parts": [{"text": tekst}]}}]}


def test_gemini_odrezan_ne_prolazi():
    assert hc._extract_gemini_native(_gem("MAX_TOKENS", "pola recenice")) is None
    assert hc._extract_gemini_native(_gem("STOP", "cijela recenica.")) == "cijela recenica."


def test_gemini_odrezan_prolazi_uz_zastavicu(monkeypatch):
    monkeypatch.setenv("BOOKLYFI_ODREZAN_PROLAZI", "1")
    assert hc._extract_gemini_native(_gem("MAX_TOKENS", "pola")) == "pola"


def test_gemini_razlog_je_max_tokens_za_boost():
    assert "MAX_TOKENS" in hc._diagnose_empty_gemini_response(_gem("MAX_TOKENS", "pola"))


def test_openai_odrezan_ne_prolazi():
    d = {"choices": [{"finish_reason": "length", "message": {"content": "pola"}}]}
    assert hc._extract_openai_compat(d) is None
    assert "finish_reason=length" in hc._diagnose_openai_compat_empty_response(d)
    d2 = {"choices": [{"finish_reason": "stop", "message": {"content": " gotovo "}}]}
    assert hc._extract_openai_compat(d2) == "gotovo"
    d3 = {"choices": [{"message": {"content": "bez razloga"}}]}
    assert hc._extract_openai_compat(d3) == "bez razloga"


class _KS:
    def __init__(self, key):
        self.key = key
        self.success_rate = 1.0
        self.available = True


class _FlotaG:
    def __init__(self, kljucevi):
        self.fleet = {"GEMINI": [_KS(k) for k in kljucevi]}


class _MotorG:
    def __init__(self, kljucevi):
        self.fleet = _FlotaG(kljucevi)

    def log(self, *a, **k):
        pass


def _priprema(monkeypatch, fake_post):
    monkeypatch.setattr(hc, "_F14_MODEL_503", {})
    monkeypatch.setattr(hc, "_get_google_model_pool",
                        lambda: [{"model": "m1"}, {"model": "m2"}, {"model": "m3"}])
    monkeypatch.setattr(hc, "_model_slobodan", lambda *a, **k: True)
    monkeypatch.setattr(hc, "_async_http_post", fake_post)

    async def fs(d, *a, **k):
        return None

    monkeypatch.setattr(asyncio, "sleep", fs)


def test_gemini_rok_vrijedi_i_izmedju_modela(monkeypatch):
    sat = [1000.0]
    monkeypatch.setattr(time, "time", lambda: sat[0])
    pozivi = []

    async def fake_post(self_, url, headers, payload, prov, prov_upper, key, _proxy=None):
        pozivi.append(key)
        sat[0] += 40.0
        return None

    _priprema(monkeypatch, fake_post)
    monkeypatch.setenv("BOOKLYFI_GEMINI_MAX_TOTAL_S", "30")
    rez = asyncio.run(hc._call_gemini_with_full_rotation(_MotorG(["m06b_k1"]), None, "tekst", 0.5, 100))
    assert rez == (None, "GEMINI_TIMEOUT")
    assert len(pozivi) == 1


def test_timeout_ne_mijenja_model_nego_ide_na_sljedeci_kljuc(monkeypatch):
    pozivi = []

    async def fake_post(self_, url, headers, payload, prov, prov_upper, key, _proxy=None):
        pozivi.append(key)
        hc._F12_STATUS[(key, url)] = "timeout20s"
        return None

    _priprema(monkeypatch, fake_post)
    rez = asyncio.run(hc._call_gemini_with_full_rotation(_MotorG(["m06b_a", "m06b_b"]), None, "t", 0.5, 100))
    assert rez == (None, None)
    assert sorted(pozivi) == ["m06b_a", "m06b_b"]


def test_jedan_spor_poziv_ne_gasi_gemini(monkeypatch):
    monkeypatch.delenv("BOOKLYFI_GEMINI_MAX_TOTAL_S", raising=False)
    monkeypatch.setattr(hc, "_GEMINI_TIMEOUT", 40)
    sat = [1000.0]
    monkeypatch.setattr(time, "time", lambda: sat[0])
    pozivi = []

    async def fake_post(self_, url, headers, payload, prov, prov_upper, key, _proxy=None):
        pozivi.append(key)
        sat[0] += 40.0
        hc._F12_STATUS[(key, url)] = "timeout40s"
        return None

    _priprema(monkeypatch, fake_post)
    asyncio.run(hc._call_gemini_with_full_rotation(_MotorG(["m06b_s1", "m06b_s2"]), None, "t", 0.5, 100))
    assert sorted(pozivi) == ["m06b_s1", "m06b_s2"]
