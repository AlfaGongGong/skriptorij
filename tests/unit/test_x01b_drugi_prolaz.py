# -*- coding: utf-8 -*-
"""X01b: drugi prolaz spasava blokove koji su pali nakon svih ponovnih pokusaja."""
import asyncio

from processing import parallel as P


class _E:
    def __init__(self, uspjeh_od):
        self.pozivi = {}
        self.uspjeh_od = uspjeh_od
        self.shared_controls = {}
        self.kvota_stop = False
        self.logovi = []

    def log(self, m, lvl="info"):
        self.logovi.append(m)

    async def process_chunk_with_ai(self, chunk, p, n, idx, fn):
        self.pozivi[idx] = self.pozivi.get(idx, 0) + 1
        if self.pozivi[idx] >= self.uspjeh_od:
            return "<p>prevedeno</p>", "GEMINI"
        return None, "TRUNCATED"


def _run(e, results):
    ap = P.AdaptiveParallelism(e)
    ctx = lambda c, i: ""
    return asyncio.run(ap.drugi_prolaz(["a", "b", "c"], "f.xhtml", results, ctx, ctx))


def test_spasava_blok(monkeypatch):
    monkeypatch.setattr(P, "_DRUGI_PROLAZ_PAUZA", 0)
    e = _E(uspjeh_od=1)
    r = _run(e, [("x", "OK"), (None, "TRUNCATED"), ("y", "OK")])
    assert r[1] == ("<p>prevedeno</p>", "GEMINI") and e.pozivi == {1: 1}


def test_drugi_krug_pa_odustaje(monkeypatch):
    monkeypatch.setattr(P, "_DRUGI_PROLAZ_PAUZA", 0)
    e = _E(uspjeh_od=99)
    r = _run(e, [("x", "OK"), (None, "TRUNCATED"), ("y", "OK")])
    assert r[1][0] is None and e.pozivi[1] == P._DRUGI_PROLAZ


def test_stop_i_kvota_bez_poziva(monkeypatch):
    monkeypatch.setattr(P, "_DRUGI_PROLAZ_PAUZA", 0)
    e = _E(uspjeh_od=1)
    r = _run(e, [("x", "OK"), (None, "QUOTA_STOP"), ("y", "OK")])
    assert e.pozivi == {} and r[1][0] is None
    e2 = _E(uspjeh_od=1)
    e2.kvota_stop = True
    _run(e2, [(None, "TRUNCATED")] * 3)
    assert e2.pozivi == {}
