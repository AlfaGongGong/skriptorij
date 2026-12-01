# -*- coding: utf-8 -*-
"""Verifier B dio 2/2: R9-20 ponovni prolaz blokova sa skipom na kraju knjige."""
import asyncio
import json
from pathlib import Path

from processing import verifier_hook as vh

EN = "<p>He did not go to the city.</p>"
HR = "<p>Otišao je u grad.</p>"
OK = json.dumps({"ok": True, "greske": []})


class _Fake:
    def __init__(self, tmp, odgovori):
        self.checkpoint_dir = Path(tmp)
        self.odgovori = list(odgovori)
        self.pozvano = 0

    async def _call_ai_engine(self, prompt, idx, **kw):
        self.pozvano += 1
        return (self.odgovori.pop(0), "FAKE")

    def _atomic_write(self, p, t):
        Path(p).write_text(t, "utf-8")

    def log(self, m, lvl="info"):
        pass


def _setup(monkeypatch, tmp, odgovori):
    monkeypatch.setenv("BOOKLYFI_VERIFIER", "1")
    monkeypatch.delenv("BOOKLYFI_VERIFIER_MAX", raising=False)
    monkeypatch.setattr(vh, "_BROJAC", 0)
    return _Fake(tmp, odgovori)


def test_skip_sprema_izvor_pa_ponovni_prolaz_ga_provjeri(tmp_path, monkeypatch):
    f = _setup(monkeypatch, tmp_path, ["smece bez jsona", "jos smeca", OK])
    out = asyncio.run(vh._verifikuj_osnovni(f, HR, EN, "f_blok_3", 3, "f", "naracija", {"He": "On"}))
    assert out["verifier"] == "skip"
    assert (tmp_path / "verifier_en" / "f_blok_3.json").exists()
    (tmp_path / "f_blok_3.chk").write_text("<!-- chunk_sha abc -->\n" + HR, "utf-8")
    f.odgovori = [OK]
    rez = asyncio.run(vh.ponovni_prolaz(f))
    assert rez["kandidata"] == 1 and rez["provjereno"] == 1
    z = json.loads((tmp_path / "quality_verifier.json").read_text("utf-8"))["f_blok_3"]
    assert z["verifier"] == "ok" and z["ponovljeno"] is True
    assert not (tmp_path / "verifier_en" / "f_blok_3.json").exists()


def test_blok_se_ponavlja_najvise_jednom(tmp_path, monkeypatch):
    f = _setup(monkeypatch, tmp_path, [])
    (tmp_path / "quality_verifier.json").write_text(
        json.dumps({"f_blok_1": {"verifier": "skip", "ponovljeno": True}}), "utf-8")
    rez = asyncio.run(vh.ponovni_prolaz(f))
    assert rez["kandidata"] == 0 and f.pozvano == 0


def test_bez_izvora_ne_rusi_i_ne_zove_ai(tmp_path, monkeypatch):
    f = _setup(monkeypatch, tmp_path, [])
    (tmp_path / "quality_verifier.json").write_text(
        json.dumps({"f_blok_2": {"verifier": "skip"}}), "utf-8")
    rez = asyncio.run(vh.ponovni_prolaz(f))
    assert rez["bez_izvora"] == 1 and f.pozvano == 0


def test_iskljucen_verifier_nista_ne_radi(tmp_path, monkeypatch):
    f = _Fake(tmp_path, [])
    monkeypatch.delenv("BOOKLYFI_VERIFIER", raising=False)
    assert asyncio.run(vh.ponovni_prolaz(f))["kandidata"] == 0
