# -*- coding: utf-8 -*-
"""Dotjerivanje ostavlja trag u datotecnom dnevniku."""
import asyncio

import core.dotjerivanje as d


def test_ishod_se_zapisuje(monkeypatch):
    zapisi = []

    class Dnevnik:
        def warning(self, poruka, *a):
            zapisi.append(poruka % a)

    class Engine:
        async def _call_ai_engine(self, *a, **k):
            return "{}", None

    monkeypatch.setattr(d, "_DNEVNIK", Dnevnik())
    monkeypatch.setattr(d, "_nepoznate", lambda u: set(u) & {"nabol\u010dio"})
    monkeypatch.delenv("BOOKLYFI_DOTJERAJ", raising=False)
    asyncio.run(d.dotjeraj(Engine(), "x", "<p>nabol\u010dio</p>", "", "f", 1))
    assert any("nepoznatih 1, ispravljeno 0" in z for z in zapisi)
