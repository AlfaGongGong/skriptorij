# -*- coding: utf-8 -*-
"""Verifier B dio 1/2: R9-19 (limit popravaka), R9-4/R9-5 (timeout, sync verzija)."""
import asyncio
import json
from pathlib import Path

from core import verifier as V
from processing import verifier_hook as vh

EN = "<p>He did not go to the city.</p>"
HR = "<p>Otišao je u grad.</p>"


class _Fake:
    def __init__(self, tmp, odgovori):
        self.checkpoint_dir = Path(tmp)
        self.odgovori = list(odgovori)

    async def _call_ai_engine(self, prompt, idx, **kw):
        return (self.odgovori.pop(0), "FAKE")

    def _atomic_write(self, p, t):
        Path(p).write_text(t, "utf-8")

    def log(self, m, lvl="info"):
        pass


def test_popravak_bez_limita_uvijek_dozvoljen(monkeypatch):
    monkeypatch.delenv("BOOKLYFI_VERIFIER_FIX_MAX", raising=False)
    monkeypatch.setattr(vh, "_POPRAVAKA", 0)
    assert all(vh._popravak_dozvoljen() for _ in range(5))


def test_popravak_limit_od_dva(monkeypatch):
    monkeypatch.setenv("BOOKLYFI_VERIFIER_FIX_MAX", "2")
    monkeypatch.setattr(vh, "_POPRAVAKA", 0)
    assert [vh._popravak_dozvoljen() for _ in range(4)] == [True, True, False, False]


def test_popravak_neispravan_limit_je_bez_limita(monkeypatch):
    monkeypatch.setenv("BOOKLYFI_VERIFIER_FIX_MAX", "abc")
    monkeypatch.setattr(vh, "_POPRAVAKA", 0)
    assert vh._popravak_dozvoljen() is True


def test_blok_preko_limita_preskace_popravak(tmp_path, monkeypatch):
    monkeypatch.setenv("BOOKLYFI_VERIFIER", "1")
    monkeypatch.setenv("BOOKLYFI_VERIFIER_FIX", "1")
    monkeypatch.setenv("BOOKLYFI_VERIFIER_FIX_MAX", "1")
    monkeypatch.setattr(vh, "_POPRAVAKA", 1)
    flags = json.dumps({"ok": False, "greske": [{
        "tip": "negacija", "en_fragment": "did not go", "hr_fragment": "Otišao je", "objasnjenje": "x"}]})
    f = _Fake(tmp_path, [flags])
    out = asyncio.run(vh.verifikuj_blok(f, HR, EN, "b3", 3, "f", "naracija", {}))
    assert out["verifier"] == "flags" and out["limit_popravaka"] is True
    assert f.odgovori == []
    z = json.loads((tmp_path / "quality_verifier.json").read_text("utf-8"))["b3"]
    assert z["popravak"] == "preskocen_limit" and z["verifier"] == "flags"


def test_async_timeout_prekida_adapter():
    stanje = {"otkazan": False}

    async def spor(prompt, sys_p):
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            stanje["otkazan"] = True
            raise

    r = asyncio.run(V.provjeri_blok_async(EN, HR, {}, fleet=spor, timeout=0.05))
    assert r["status"] == "timeout" and stanje["otkazan"] is True


def test_sync_verzija_je_oznacena_za_tools():
    assert "R9-4" in V.provjeri_blok.__doc__ and "tools" in V.provjeri_blok.__doc__
