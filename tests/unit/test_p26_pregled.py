"""P26: pregled i rucni ispravak bloka (utils/chk_pregled.py i app.py)."""
import ast
import json
import os

from utils.chk_pregled import (
    finalni_chk,
    ocjena_broj,
    ocjene_iz,
    ocjene_iz_dict,
    tekst_iz_chk,
)

KORIJEN = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_ocjena_broj():
    assert ocjena_broj(7) == 7.0
    assert ocjena_broj({"score": "6.5"}) == 6.5
    assert ocjena_broj({"score": None}) is None
    assert ocjena_broj("x") is None
    assert ocjena_broj(True) is None


def test_ocjene_iz_dict_preskace_neispravne():
    assert ocjene_iz_dict({"a": 5, "b": {"score": 8}, "c": "x", "d": None}) == {"a": 5.0, "b": 8.0}
    assert ocjene_iz_dict([1, 2]) == {}


def test_ocjene_iz_cita_fajl_i_podnosi_kvar(tmp_path):
    assert ocjene_iz(tmp_path) == {}
    (tmp_path / "quality_scores.json").write_text("{pokvareno")
    assert ocjene_iz(tmp_path) == {}
    (tmp_path / "quality_scores.json").write_text(json.dumps({"a": 3, "b": "x"}))
    assert ocjene_iz(tmp_path) == {"a": 3.0}


def test_finalni_chk_prirodni_redoslijed(tmp_path):
    for n in ("ch10.chk", "ch2.chk", "ch1.chk", "ch1.prevod.chk", "ch1.lektura.chk"):
        (tmp_path / n).write_text("x")
    assert [f.name for f in finalni_chk(tmp_path)] == ["ch1.chk", "ch2.chk", "ch10.chk"]


def test_tekst_iz_chk():
    assert tekst_iz_chk("Obican tekst.") == "Obican tekst."
    assert tekst_iz_chk('{"translated": "Dobar dan."}') == "Dobar dan."
    assert tekst_iz_chk('{"finalno_polirano": "", "tekst": "Pravi prijevod."}') == "Pravi prijevod."


def test_rute_revizije_validacija_i_upis(tmp_path, monkeypatch):
    import app as A

    monkeypatch.setattr(A, "_chk_dir", lambda book: tmp_path)
    monkeypatch.setattr(A, "_aktivna_knjiga", lambda: "k.epub")
    monkeypatch.setattr(A, "SHARED_STATS", {})
    app = A.create_app()
    pravila = [r.rule for r in app.url_map.iter_rules()]
    for p in ("/api/epub_preview", "/api/epub_text/<path:book>", "/api/epub_plain/<path:book>"):
        assert pravila.count(p) == 1

    chk = tmp_path / "a.chk"
    chk.write_text("Staro.", "utf-8")
    c = app.test_client()
    r = c.post("/api/review/chunk/a", json={"text": "   "})
    assert r.status_code == 400 and "ne smije biti prazan" in r.get_json()["error"]
    assert chk.read_text("utf-8") == "Staro."
    assert c.post("/api/review/chunk/a", json={"text": "Novo."}).status_code == 200
    assert chk.read_text("utf-8") == "Novo."
    assert json.loads((tmp_path / "quality_scores.json").read_text("utf-8"))["a"] == 10.0
    src = open(os.path.join(KORIJEN, "api", "routes", "revizija_blokova.py"), encoding="utf-8").read()
    assert "_QS_LOCK as _qs_lock" in src
