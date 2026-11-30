# -*- coding: utf-8 -*-
"""M12 dio 1/2 Verifier A: R9-1/2/3/12/13/14/18."""
import asyncio
import json
from pathlib import Path

from core import verifier as V
from processing import verifier_hook as vh

EN = "<p>He did not go to the city.</p>"
HR = "<p>Otišao je u grad.</p>"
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


def _odbacena():
    return json.dumps({"ok": False, "greske": [{
        "tip": "negacija", "en_fragment": "never ever", "hr_fragment": "nikada",
        "objasnjenje": "x"}]})


# R9-1 / R9-12: sve prijave odbacene nije savrsenih 10 i ostaje trag
def test_sve_odbaceno_nije_10_i_ima_trag():
    r = V.provjeri_blok(EN, HR, {}, fleet=lambda p, s: _odbacena())
    assert r["status"] == "ok" and r["ok"] is True and r["odbaceno"] == 1
    assert r["score"] < 10.0
    assert vh.sazetak(r) == {"verifier": "ok", "odbaceno": 1}


def test_cista_provjera_ostaje_10_bez_traga():
    r = V.provjeri_blok(EN, HR, {}, fleet=lambda p, s: '{"ok": true, "greske": []}')
    assert r["score"] == 10.0
    assert vh.sazetak(r) == {"verifier": "ok"}


def test_hook_biljezi_odbacene(tmp_path, monkeypatch):
    monkeypatch.setenv("BOOKLYFI_VERIFIER", "1")
    f = _Fake(tmp_path, [_odbacena()])
    out = asyncio.run(vh.verifikuj_blok(f, HR, EN, "b1", 1, "f", "naracija", {}))
    assert out == {"verifier": "ok", "odbaceno": 1}
    d = json.loads((tmp_path / "quality_verifier.json").read_text("utf-8"))
    assert d["b1"]["odbaceno"] == 1 and d["b1"]["oznaka"] == "ok"
    assert any("odbačeno" in m for _, m in f.logovi)


# R9-14: pokvaren JSON se ne gubi
def test_pokvaren_json_se_cuva(tmp_path, monkeypatch):
    monkeypatch.setenv("BOOKLYFI_VERIFIER", "1")
    (tmp_path / "quality_verifier.json").write_text("{pokvareno", "utf-8")
    f = _Fake(tmp_path, ['{"ok": true, "greske": []}'])
    asyncio.run(vh.verifikuj_blok(f, HR, EN, "b2", 2, "f", "naracija", {}))
    d = json.loads((tmp_path / "quality_verifier.json").read_text("utf-8"))
    assert "b2" in d
    sacuvani = list(tmp_path.glob("quality_verifier.json.corrupt_*"))
    assert len(sacuvani) == 1 and sacuvani[0].read_text("utf-8") == "{pokvareno"


def test_ucitaj_zapise_korijen_nije_objekt(tmp_path):
    p = tmp_path / "quality_verifier.json"
    p.write_text("[1, 2]", "utf-8")
    assert vh._ucitaj_zapise(p) == {}
    assert list(tmp_path.glob("quality_verifier.json.corrupt_*"))


# R9-18: jedno mjesto za read-modify-write
def test_upisi_zapis_spaja_i_zamjenjuje(tmp_path):
    f = _Fake(tmp_path, [])
    vh._upisi_zapis(f, "k", {"a": 1})
    vh._upisi_zapis(f, "k", None, b=2)
    d = json.loads((tmp_path / "quality_verifier.json").read_text("utf-8"))
    assert d["k"] == {"a": 1, "b": 2}
    vh._upisi_zapis(f, "k", {"c": 3})
    d = json.loads((tmp_path / "quality_verifier.json").read_text("utf-8"))
    assert d["k"] == {"c": 3}


# R9-2 / R9-3 / R9-13: svaka funkcija je definirana jednom
def test_jedna_definicija_svake_funkcije():
    h = _src("processing/verifier_hook.py")
    assert h.count("async def verifikuj_blok(") == 1
    assert "_verifikuj_blok_orig" not in h and "_verifikuj_blok_cijeli" not in h
    v = _src("core/verifier.py")
    assert v.count("def normaliziraj_greske(") == 1
    assert v.count("def izvuci_json(") == 1
    assert "_orig" not in v
    assert v.count("_PREDOMISLJANJE = ") == 1


def test_ponasanje_nakon_spajanja_ostaje():
    gr = [{"tip": "ostalo", "en_fragment": "did not", "hr_fragment": "",
           "objasnjenje": "Nema greške."}]
    assert V.normaliziraj_greske(gr, EN, HR) == ([], 1)
    dup = [{"tip": "broj", "en_fragment": "did not", "objasnjenje": "a"},
           {"tip": "broj", "en_fragment": "did not", "objasnjenje": "b"}]
    out, odb = V.normaliziraj_greske(dup, EN, HR)
    assert len(out) == 1 and odb == 1
    assert V.izvuci_json('{"ok": false, "greske": [{"tip": "dodano"}]]}')["greske"]
    odsjeceno = '{"ok": false, "greske": [{"tip": "dodano", "en_fragment": "did not"}, {"tip": "bro'
    assert len(V.izvuci_json(odsjeceno)["greske"]) == 1
