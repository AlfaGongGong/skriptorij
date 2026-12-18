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


def test_app_zakljucavanje_validacija_i_sintaksa():
    src = open(os.path.join(KORIJEN, "app.py"), encoding="utf-8").read()
    ast.parse(src)
    assert "_QS_LOCK as _qs_lock" in src
    assert "fix_bad_active" in src
    assert "_putanja_u_mapi(INPUT_DIR, book)" in src
    assert src.count("def epub_preview(") == 1
    assert src.count("def api_epub_text(") == 1
    assert src.count("def api_epub_plain(") == 1
    assert "'text' ne smije biti prazan" in src
