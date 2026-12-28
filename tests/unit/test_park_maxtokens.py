"""Odrezan odgovor (MAX_TOKENS) ne smije parkirati model."""
import asyncio

from network import http_client as hc

URL = "https://x/v1beta/models/gemini-proba:generateContent"


def _zovi(monkeypatch, odgovor):
    zapisi = []

    async def post(*a, **k):
        return odgovor

    monkeypatch.delenv("BOOKLYFI_ODREZAN_PROLAZI", raising=False)
    monkeypatch.setattr(hc, "_mh_post_stari", post)
    monkeypatch.setattr(hc._mh, "zabiljezi", lambda *a, **k: zapisi.append(a))
    asyncio.run(hc._async_http_post(None, URL, {}, {}, "GEMINI", "GEMINI", "kljuc"))
    return zapisi


def test_odrezan_se_ne_broji(monkeypatch):
    o = {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "pola"}]}}]}
    assert _zovi(monkeypatch, o) == []


def test_stvarno_prazan_se_broji(monkeypatch):
    o = {"candidates": [{"finishReason": "STOP", "content": {"parts": []}}]}
    z = _zovi(monkeypatch, o)
    assert len(z) == 1 and z[0][1] is False
