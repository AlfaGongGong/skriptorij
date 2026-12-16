"""P04: app.py cita i pise samo u mapi bas te knjige."""
import json

import pytest

import app as A


@pytest.fixture
def okolina(monkeypatch, tmp_path):
    monkeypatch.setattr(A, "CHECKPOINT_BASE_DIR", tmp_path)
    monkeypatch.setattr(A, "INPUT_DIR", tmp_path)
    monkeypatch.setattr(A, "SHARED_STATS", {"status": "IDLE", "pct": 0, "quality_scores": {}})
    d = tmp_path / "_skr_The_Wheel_of_Time" / "checkpoints"
    d.mkdir(parents=True)
    (d / "ch1.html_blok_0.chk").write_text("tudji tekst", "utf-8")
    (d / "human_review.json").write_text(json.dumps([{"stem": "ch1.html_blok_0"}]), "utf-8")
    app = A.create_app()
    app.config["TESTING"] = True
    return app.test_client(), d


def test_slicno_ime_nema_mapu(okolina):
    assert A._mapa_knjige("The_Wheel_of_Osheim.epub") is None


def test_tocno_ime(okolina):
    assert A._mapa_knjige("PREVEDENO_The_Wheel_of_Time.epub") == okolina[1].parent


def test_bez_aktivne_nema_tudjih_blokova(okolina):
    c, _ = okolina
    assert c.get("/api/review/list").get_json() == []
    assert c.get("/api/review/chunk/ch1.html_blok_0").status_code == 404


def test_druga_aktivna_ne_vidi_blok(okolina):
    c, _ = okolina
    A.SHARED_STATS["aktivna_knjiga"] = "Sasvim_Druga.epub"
    assert c.get("/api/review/chunk/ch1.html_blok_0").status_code == 404


def test_aktivna_vidi_svoj_blok_i_tokom_obrade(okolina):
    c, _ = okolina
    A.SHARED_STATS.update(current_file="ch7.xhtml", aktivna_knjiga="The_Wheel_of_Time.epub")
    assert c.get("/api/review/chunk/ch1.html_blok_0").get_json()["text"] == "tudji tekst"


def test_epub_text_slicna_404(okolina):
    assert okolina[0].get("/api/epub_text/The_Wheel_of_Osheim.epub").status_code == 404


def test_promjena_knjige_brise_stare_ocjene(okolina):
    A.SHARED_STATS["quality_scores"] = {"x": 9.0}
    A._zapamti_knjigu("Nova.epub")
    assert A.SHARED_STATS["quality_scores"] == {}
    assert A._aktivna_knjiga() == "Nova.epub"
