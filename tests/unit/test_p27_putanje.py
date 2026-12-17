"""P27: putanje knjiga ostaju u svojim mapama, a poglavlja se ne mijesaju."""
import json

import pytest

import app as A
from utils.file_utils import putanja_u_mapi


def test_putanja_u_mapi(tmp_path):
    b = tmp_path / "in"
    (b / "pod").mkdir(parents=True)
    assert putanja_u_mapi(b, "k.epub") == b / "k.epub"
    assert putanja_u_mapi(b, "pod/k.epub") == b / "pod" / "k.epub"
    assert putanja_u_mapi(b, "../k.epub") == b / "k.epub"
    assert putanja_u_mapi(b, "/etc/k.epub") == b / "k.epub"
    assert putanja_u_mapi(b, str(b / "pod" / "k.epub")) == b / "pod" / "k.epub"
    assert putanja_u_mapi(b, "") == b / ""


@pytest.fixture
def klijent(tmp_path, monkeypatch):
    import config.settings as cfg

    ul, iz = tmp_path / "in", tmp_path / "out"
    ul.mkdir()
    iz.mkdir()
    monkeypatch.setattr(A, "INPUT_DIR", ul)
    monkeypatch.setattr(cfg, "INPUT_DIR", ul)
    monkeypatch.setattr(cfg, "OUTPUT_DIR", iz)
    app = A.create_app()
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c, ul, iz, tmp_path


def test_start_ne_prima_putanju_izvan_ulazne_mape(klijent):
    c, ul, _, tmp = klijent
    (tmp / "tudja.epub").write_bytes(b"x")
    r = c.post("/api/start", json={"book": str(tmp / "tudja.epub")})
    assert r.status_code == 404
    r = c.post("/api/start", json={"book": "../tudja.epub"})
    assert r.status_code == 404


def test_stilizacija_odbija_putanju_izvan_mapa(klijent):
    c, _, _, tmp = klijent
    (tmp / "tudja.epub").write_bytes(b"x")
    r = c.post("/api/style_epub", json={"epub_path": str(tmp / "tudja.epub")})
    assert r.status_code == 400
    r = c.post("/api/style_epub", json={"file": "../tudja.epub"})
    assert r.status_code == 404


def test_css_samo_iz_izlazne_mape(klijent):
    c, _, iz, tmp = klijent
    (tmp / "tajna.css").write_text("a{}", "utf-8")
    (iz / "ok.css").write_text("b{}", "utf-8")
    assert c.get("/api/style_epub/preview_css?file=../tajna.css").status_code == 404
    assert c.get("/api/style_epub/preview_css?file=ok.css").status_code == 200


def test_ocjene_samo_za_to_poglavlje(klijent, monkeypatch, tmp_path):
    c, *_ = klijent
    from api.routes import qualities as Q

    f = tmp_path / "qs.json"
    f.write_text(
        json.dumps({"ch1.html_blok_1": 9, "ch1.html_blok_2": 8, "ch10.html_blok_1": 3}),
        "utf-8",
    )
    monkeypatch.setattr(Q, "_get_quality_cache_path", lambda: f)
    for ime in ("ch1.html", "ch1"):
        d = c.get("/api/quality_scores/file/" + ime).get_json()
        assert sorted(d["scores"]) == ["ch1.html_blok_1", "ch1.html_blok_2"], ime


def test_glob_u_stemu_ne_hvata_tudje_blokove(tmp_path):
    from api.routes.processing import _resolve_chunk_path

    (tmp_path / "ch1.html_blok_3.chk").write_text("a", "utf-8")
    (tmp_path / "ch2.html_blok_3.chk").write_text("b", "utf-8")
    assert not _resolve_chunk_path(tmp_path, "*_blok_3").exists()
    assert not _resolve_chunk_path(tmp_path, "[c]h2_blok_3").exists()
    assert _resolve_chunk_path(tmp_path, "ch1_blok_3").read_text("utf-8") == "a"
