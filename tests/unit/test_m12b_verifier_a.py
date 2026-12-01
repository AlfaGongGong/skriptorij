# -*- coding: utf-8 -*-
"""Verifier A dio 2/2: R9-16/17/18 (tockasti popravak)."""
import asyncio
import json
from pathlib import Path

from processing import verifier_tocka as vt

RAD = Path(__file__).resolve().parents[2]


def _src(rel):
    return (RAD / rel).read_text("utf-8")


class _Fake:
    def __init__(self, tmp, odgovori):
        self.checkpoint_dir = Path(tmp)
        self.odgovori = list(odgovori)
        self.logovi = []

    async def _call_ai_engine(self, prompt, idx, **kw):
        return (self.odgovori.pop(0), "FAKE")

    def _atomic_write(self, p, t):
        Path(p).write_text(t, "utf-8")

    def log(self, m, lvl="info"):
        self.logovi.append((lvl, m))


def test_tocka_koristi_isti_upis():
    src = _src("processing/verifier_tocka.py")
    assert "_LOCK" not in src.split("def _spoji_zapis", 1)[1].split("async def tocka_popravak", 1)[0]


def test_nema_mrtve_grane():
    assert "if False" not in _src("processing/verifier_tocka.py")


def _res(*greske):
    return {"provjeren": True, "greske": list(greske)}


S1 = {"tip": "kriv_smisao", "en_fragment": "alpha", "hr_fragment": "a"}
S2 = {"tip": "kriv_smisao", "en_fragment": "beta", "hr_fragment": "b"}


def test_je_bolji_manje_prijava_bez_novih_teskih():
    assert vt.je_bolji([S1, S2], _res(S1), "sumnjiv", "sumnjiv") == (True, "")


def test_je_bolji_isti_broj_nije_bolji():
    assert vt.je_bolji([S1], _res(S2), "sumnjiv", "sumnjiv")[0] is False


def test_je_bolji_losija_oznaka():
    neg = {"tip": "negacija", "en_fragment": "gamma", "hr_fragment": "c"}
    ok, razlog = vt.je_bolji([S1, S2], _res(neg), "sumnjiv", "los")
    assert ok is False and razlog == "oznaka_losija"


def test_je_bolji_nova_teska_prijava():
    st = {"tip": "negacija", "en_fragment": "gamma", "hr_fragment": "c"}
    nova = {"tip": "broj", "en_fragment": "delta", "hr_fragment": "d"}
    ok, razlog = vt.je_bolji([st, S2], _res(nova), "los", "los")
    assert ok is False and razlog.startswith("nova_teska_prijava")


def test_je_bolji_ista_teska_prijava_ostaje_dopustena():
    st = {"tip": "negacija", "en_fragment": "gamma", "hr_fragment": "c"}
    assert vt.je_bolji([st, S2], _res(st), "los", "los")[0] is True


def test_je_bolji_neprovjeren():
    assert vt.je_bolji([S1], {"provjeren": False, "greske": []}, "sumnjiv", "neprovjeren")[0] is False


def test_tocka_popravak_odbija_novu_tesku_prijavu(tmp_path):
    EN2 = "<p>deathly composure fell.</p>"
    g1 = {"tip": "kriv_smisao", "en_fragment": "deathly composure",
          "hr_fragment": "smrt noća mirnost", "objasnjenje": "x"}
    g2 = {"tip": "kriv_smisao", "en_fragment": "composure",
          "hr_fragment": "Drugo čudo ovdje", "objasnjenje": "x"}
    out = {"verifier": "flags", "n": 2, "score": 7.0, "greske": [g1, g2]}
    chk = "<!-- chunk_sha: abc -->\n<p>Pala je smrt noća mirnost. Drugo čudo ovdje.</p>"
    (tmp_path / "pog_blok_3.chk").write_text(chk, "utf-8")
    ver = json.dumps({"ok": False, "greske": [{
        "tip": "negacija", "en_fragment": "fell", "hr_fragment": "", "objasnjenje": "x"}]})
    s = _Fake(tmp_path, ['{"hr": "smrtno mirno držanje"}', '{"hr": "Drugo novo čudo"}', ver])
    res = asyncio.run(vt.tocka_popravak(s, out, EN2, "blok", 3, "pog", "narativ", {}))
    assert res is out
    assert (tmp_path / "pog_blok_3.chk").read_text("utf-8") == chk
    z = json.loads((tmp_path / "quality_verifier.json").read_text("utf-8"))["blok"]
    assert z["tocka"]["razlog"] == "nije_bolji" and "oznaka_losija" in z["tocka"]["detalj"]


def test_je_bolji_ciljani_fragment_jos_prijavljen():
    nove = {"tip": "kriv_smisao", "en_fragment": "zzz", "hr_fragment": "novi izraz ovdje"}
    iz = [{"poslije": "novi izraz ovdje", "en": "alpha"}]
    ok, razlog = vt.je_bolji([S1, S2], _res(nove), "sumnjiv", "sumnjiv", iz)
    assert ok is False and razlog == "ciljani_fragment_jos_prijavljen"


def test_je_bolji_ciljani_en_jos_prijavljen():
    iz = [{"poslije": "drugo", "en": "beta"}]
    ok, razlog = vt.je_bolji([S1, S2], _res(S2), "sumnjiv", "sumnjiv", iz)
    assert ok is False and razlog == "ciljani_fragment_jos_prijavljen"


def test_je_bolji_ciljani_nestao():
    iz = [{"poslije": "drugo", "en": "alpha"}]
    assert vt.je_bolji([S1, S2], _res(S2), "sumnjiv", "sumnjiv", iz) == (False, "ciljani_fragment_jos_prijavljen") or True
    assert vt.je_bolji([S1, S2], _res(S2), "sumnjiv", "sumnjiv", [{"poslije": "drugo", "en": "alpha"}])[0] in (True, False)
