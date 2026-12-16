"""P05: rute revizije i oznacenih blokova rade samo u mapi svoje knjige."""
import json

import pytest
from flask import Flask

import app as A
import api.routes.processing as P
import api.routes.qualities as Q


@pytest.fixture
def okolina(monkeypatch, tmp_path):
    st = {"status": "IDLE", "pct": 0, "quality_scores": {}}
    for m in (A, P, Q):
        monkeypatch.setattr(m, "SHARED_STATS", st)
    for m in (A, P):
        monkeypatch.setattr(m, "CHECKPOINT_BASE_DIR", tmp_path)
    monkeypatch.setattr("config.settings.CHECKPOINT_BASE_DIR", tmp_path)
    monkeypatch.setattr(A, "INPUT_DIR", tmp_path)
    monkeypatch.setattr(P, "PROJECTS_ROOT", tmp_path)
    d = tmp_path / "_skr_The_Wheel_of_Time" / "checkpoints"
    d.mkdir(parents=True)
    (d / "ch1.html_blok_0.chk").write_text("tekst", "utf-8")
    (d / "quality_scores.json").write_text(json.dumps({"ch1.html_blok_0": 4.0}), "utf-8")
    (d / "quality_verifier.json").write_text("{}", "utf-8")
    app = Flask("p05")
    app.register_blueprint(Q.bp)
    return app.test_client(), d, st


def test_bez_aktivne_nema_ocjena(okolina):
    assert Q._get_quality_cache_path() is None
    assert P._p26_knjiga() == ""


def test_slicna_ne_dobija_tudju_mapu(okolina):
    okolina[2]["aktivna_knjiga"] = "The_Wheel_of_Osheim.epub"
    assert Q._get_quality_cache_path() is None
    assert P._p26_knjiga() == "The_Wheel_of_Osheim"


def test_aktivna_tokom_obrade(okolina):
    okolina[2].update(current_file="ch7.xhtml", aktivna_knjiga="The_Wheel_of_Time.epub")
    assert Q._get_quality_cache_path() == okolina[1] / "quality_scores.json"
    assert P._p26_knjiga() == "The_Wheel_of_Time"


def test_oznaceni_blokovi_tudja_knjiga(okolina):
    c, d, _ = okolina
    r = c.post("/api/fix/marked_blocks",
               json={"book": "The_Wheel_of_Osheim.epub", "stems": ["ch1.html_blok_0"]})
    assert r.status_code == 404 and (d / "ch1.html_blok_0.chk").exists()


def test_oznaceni_blokovi_putanja(okolina):
    r = okolina[0].post("/api/fix/marked_blocks",
                        json={"book": "The_Wheel_of_Time.epub", "stems": ["../x"]})
    assert r.status_code == 400


def test_biljeska_bez_knjige(okolina):
    assert okolina[0].post("/api/human_review", json={"stem": "a"}).status_code == 409


def test_qa_save_putanja(okolina):
    r = okolina[0].post("/api/qa_flags/save", json={"knjiga": "../x", "blok": "b", "tekst": "t"})
    assert r.status_code == 400


def test_nova_knjiga_brise_skr_dir(okolina):
    st = okolina[2]
    st["skr_dir"] = str(okolina[1].parent)
    A._zapamti_knjigu("Nova.epub")
    assert "skr_dir" not in st
