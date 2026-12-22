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
