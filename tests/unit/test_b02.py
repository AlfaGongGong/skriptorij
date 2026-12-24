import zipfile

from bs4 import BeautifulSoup
from flask import Flask

import api.routes.processing as P
from epub.styler import _ukloni_stare_toc_stavke


def test_r13c8_nema_duplih_toc_stavki():
    opf = (
        "<package><manifest>"
        '<item id="ncxtoc" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
        '<item id="toc" href="nav.xhtml" properties="nav" media-type="application/xhtml+xml"/>'
        '<item id="c1" href="c1.xhtml" properties="nav svg" media-type="application/xhtml+xml"/>'
        "</manifest></package>"
    )
    m = BeautifulSoup(opf, "xml").find("manifest")
    _ukloni_stare_toc_stavke(m, {"toc.ncx", "nav.xhtml"})
    stavke = m.find_all("item")
    assert [i["id"] for i in stavke] == ["c1"]
    assert stavke[0]["properties"] == "svg"


def test_r18a2_nema_koda_pri_uvozu():
    assert not hasattr(P, "_init_review_state")


def test_r18a8_prazno_se_ne_pamti_i_imena_se_ne_gaze(monkeypatch, tmp_path):
    monkeypatch.setattr(P, "_P26_ORIGINALI", tmp_path)
    monkeypatch.setattr(P, "_p26_izvorni_epub", lambda: None)
    monkeypatch.setattr(P, "_P26_EN_CACHE", {})
    assert P._p26_en_tekstovi("moja_knjiga") == {}
    with zipfile.ZipFile(tmp_path / "moja knjiga.epub", "w") as z:
        z.writestr("a/Text/c.html", "<p>first part</p>")
        z.writestr("b/Text/c.html", "<p>second part</p>")
    t = P._p26_en_tekstovi("moja_knjiga")["c.html"]
    assert "first part" in t and "second part" in t


def _prevedi(monkeypatch, odgovor):
    monkeypatch.setattr(P, "_p26_ai_prevedi", lambda *a: odgovor)
    tijelo = {"en": "not at home", "hr": "kod kuće", "tip": "negacija"}
    with Flask(__name__).test_request_context(json=tijelo):
        r = P.review_prevedi()
    resp, kod = r if isinstance(r, tuple) else (r, 200)
    return resp.get_json(), kod


def test_r18a10_cirilica_se_pretvara(monkeypatch):
    assert _prevedi(monkeypatch, "није код куће") == ({"prijedlog": "nije kod kuće"}, 200)


def test_r18a10_engleski_se_odbija(monkeypatch):
    assert _prevedi(monkeypatch, "not at home")[1] == 502


def test_r18a9_tmp_se_brise_i_kad_engine_padne(monkeypatch, tmp_path):
    import tempfile

    import pytest

    import core.engine as eng

    izvor = tmp_path / "x.epub"
    izvor.write_bytes(b"x")
    rad = tmp_path / "rad"
    rad.mkdir()

    def puk(*a):
        raise RuntimeError("puk")

    monkeypatch.setattr(eng, "SkriptorijAllInOne", puk)
    monkeypatch.setattr(P, "_p26_knjiga", lambda: "K")
    monkeypatch.setattr(P, "_p26_izvorni_epub", lambda: izvor)
    monkeypatch.setattr(tempfile, "tempdir", str(rad))
    with pytest.raises(RuntimeError):
        P._p26_ai_prevedi("p", 1, "b")
    assert list(rad.iterdir()) == []


def test_r18a11_los_zapis_i_prirodni_redoslijed(monkeypatch, tmp_path):
    import json

    from core import odluke
    from core.verifier import OZNAKA_TEZKI_TIPOVI

    tip = sorted(set(OZNAKA_TEZKI_TIPOVI) - {"izostavljeno", "dodano"})[0]
    ck = tmp_path / "_skr_K" / "checkpoints"
    ck.mkdir(parents=True)
    d = {f"a_blok_{i}": {"greske": ["x", {"tip": tip, "en_fragment": f"en {i}", "hr_fragment": f"hr {i}"}]} for i in (10, 2)}
    d["pokvaren"] = "x"
    (ck / "quality_verifier.json").write_text(json.dumps(d), "utf-8")
    monkeypatch.setattr(P, "CHECKPOINT_BASE_DIR", tmp_path)
    monkeypatch.setattr(P, "_p26_knjiga", lambda: "K")
    monkeypatch.setattr(P, "_p26_en_tekstovi", lambda c: {})
    monkeypatch.setattr(odluke, "je_odbacen", lambda *a: False)
    monkeypatch.setattr(odluke, "odlucen", lambda *a: False)
    with Flask(__name__).test_request_context():
        r = P.review_kartice()
    assert [x["blok"] for x in r.get_json()] == ["a_blok_2", "a_blok_10"]


def test_r1_10_samo_blok_chk(tmp_path):
    from types import SimpleNamespace

    from processing.pipeline import _prip_ucitaj_brojke

    for ime in ("a.html_blok_0.chk", "a.html_blok_0.prevod.chk", "a.html_blok_0.stari.chk"):
        (tmp_path / ime).write_text("x", "utf-8")
    assert list(_prip_ucitaj_brojke(SimpleNamespace(checkpoint_dir=tmp_path))) == ["a.html_blok_0"]
