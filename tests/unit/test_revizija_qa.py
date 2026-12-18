"""REVIZIJA 2/2: qa_flags (aktivna knjiga, pun tekst, ocjena 0, human_review) i qa_flags_save."""
import json
from types import SimpleNamespace

import pytest
from flask import Flask

import api.routes.qualities as Q


def _w(p, tekst):
    p.write_text(tekst, "utf-8")


@pytest.fixture
def okolina(monkeypatch, tmp_path):
    st = {"status": "IDLE", "quality_scores": {}}
    monkeypatch.setattr(Q, "SHARED_STATS", st)
    monkeypatch.setattr(Q, "CHECKPOINT_BASE_DIR", tmp_path)

    knjiga = tmp_path / "_skr_Knjiga"
    d = knjiga / "checkpoints"
    d.mkdir(parents=True)
    st["skr_dir"] = str(knjiga)

    tudja = tmp_path / "_skr_Druga" / "checkpoints"
    tudja.mkdir(parents=True)
    _w(tudja / "z_blok_0.chk", "<p>tudji</p>")
    _w(tudja / "quality_scores.json", json.dumps({"z_blok_0": 1.0}))

    dug = "<p>" + ("Dugi odlomak. " * 120) + "</p>"
    _w(d / "a_blok_0.chk", dug)
    _w(d / "b_blok_1.chk", "<p>Dobar blok.</p>")
    _w(d / "c_blok_2.chk", "<p>Oznacen u pipelineu.</p>")
    _w(d / "e_blok_4.chk", "<p>Losa ocjena.</p>")
    _w(d / "a_blok_0.prevod.chk", "<p>medukorak</p>")
    _w(
        d / "quality_scores.json",
        json.dumps(
            {"a_blok_0": {"score": 0}, "b_blok_1": 9.5, "c_blok_2": 9.5, "e_blok_4": "xx"}
        ),
    )
    _w(
        d / "human_review.json",
        json.dumps(
            [
                {"stem": "c_blok_2", "score": 9.5, "reason": "Dijalog bez em-crtice", "izvor": "retro"},
                {"stem": "x_blok_9", "reason": "drugo"},
            ]
        ),
    )

    app = Flask(__name__)
    app.register_blueprint(Q.bp)
    return SimpleNamespace(client=app.test_client(), d=d, st=st)


def test_qa_flags_samo_aktivna_knjiga_pun_tekst_ocjena_nula(okolina):
    r = okolina.client.get("/api/qa_flags")
    assert r.status_code == 200
    j = r.get_json()
    assert j["ok"] is True
    assert [x["blok"] for x in j["flags"]] == ["a_blok_0", "c_blok_2"]
    a, c = j["flags"]
    assert a["ocjena"] == 0.0
    assert a["knjiga"] == "Knjiga"
    assert len(a["tekst"]) > 1000
    assert "<p>" not in a["tekst"]
    assert c["razlog"] == "Dijalog bez em-crtice"
    assert j["ukupno"] == 2


def test_qa_flags_file_parametar_i_neispravno_ime(okolina):
    r = okolina.client.get("/api/qa_flags?file=Druga")
    j = r.get_json()
    assert [x["blok"] for x in j["flags"]] == ["z_blok_0"]
    assert j["flags"][0]["tekst"] == "tudji"
    assert okolina.client.get("/api/qa_flags?file=../x").status_code == 400


def test_qa_flags_bez_aktivne_knjige_je_prazan(okolina):
    okolina.st["skr_dir"] = ""
    okolina.st["current_file"] = ""
    r = okolina.client.get("/api/qa_flags?file=NemaOvoga")
    assert r.get_json() == {"ok": True, "flags": [], "ukupno": 0}


def test_save_upisuje_html_ocjenu_10_i_brise_stem_iz_review(okolina):
    r = okolina.client.post(
        "/api/qa_flags/save",
        json={"knjiga": "Knjiga", "blok": "c_blok_2", "tekst": "Ispravljen tekst bloka."},
    )
    assert r.status_code == 200 and r.get_json()["ok"] is True
    assert (okolina.d / "c_blok_2.chk").read_text("utf-8") == "<p>Ispravljen tekst bloka.</p>"
    qs = json.loads((okolina.d / "quality_scores.json").read_text("utf-8"))
    assert qs["c_blok_2"] == 10.0
    assert qs["a_blok_0"] == {"score": 0}
    assert okolina.st["quality_scores"]["c_blok_2"] == 10.0
    hr = json.loads((okolina.d / "human_review.json").read_text("utf-8"))
    assert [x["stem"] for x in hr] == ["x_blok_9"]
    flags = okolina.client.get("/api/qa_flags").get_json()["flags"]
    assert [x["blok"] for x in flags] == ["a_blok_0"]


@pytest.mark.parametrize(
    "tijelo,kod",
    [
        ({"knjiga": "Knjiga", "blok": "c_blok_2", "tekst": "   "}, 400),
        ({"knjiga": "Knjiga", "blok": "c_blok_2", "tekst": "<script>x()</script>"}, 400),
        ({"knjiga": "Knjiga", "blok": "c_blok_2", "tekst": "NEPREVEDENO blok"}, 400),
        ({"knjiga": "../Knjiga", "blok": "c_blok_2", "tekst": "x"}, 400),
        ({"knjiga": "Knjiga", "blok": "a_blok_0.prevod", "tekst": "x"}, 400),
        ({"knjiga": "Knjiga", "blok": "nema_blok_7", "tekst": "x"}, 404),
    ],
)
def test_save_odbija_neispravno(okolina, tijelo, kod):
    prije = (okolina.d / "c_blok_2.chk").read_text("utf-8")
    r = okolina.client.post("/api/qa_flags/save", json=tijelo)
    assert r.status_code == kod
    assert r.get_json()["ok"] is False
    assert (okolina.d / "c_blok_2.chk").read_text("utf-8") == prije


def test_save_tijelo_koje_nije_objekt(okolina):
    r = okolina.client.post(
        "/api/qa_flags/save", data='"tekst"', content_type="application/json"
    )
    assert r.status_code == 400


def test_save_jako_skracen_tekst_trazi_potvrdu(okolina):
    prije = (okolina.d / "a_blok_0.chk").read_text("utf-8")
    tijelo = {"knjiga": "Knjiga", "blok": "a_blok_0", "tekst": "Kratko."}
    r = okolina.client.post("/api/qa_flags/save", json=tijelo)
    assert r.status_code == 409
    assert r.get_json()["potrebna_potvrda"] is True
    assert (okolina.d / "a_blok_0.chk").read_text("utf-8") == prije
    r2 = okolina.client.post("/api/qa_flags/save", json={**tijelo, "potvrdi": True})
    assert r2.status_code == 200
    assert (okolina.d / "a_blok_0.chk").read_text("utf-8") == "<p>Kratko.</p>"
