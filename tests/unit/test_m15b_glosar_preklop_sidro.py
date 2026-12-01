# -*- coding: utf-8 -*-
"""M15b: glosar, preklop, sidro (R10a-11/22/24/27/29/30/31)."""
import json
import types
import zipfile

from core import gate_provjere as GP
from core import glosar_ekstrakcija as GE
from core import poravnanje as PO
from core import sidro as SD
from core import zbirka as ZB


# R10a-11
def test_cir2lat_verzal_dvoslovno():
    assert GP.cir2lat("ЉУБАВ") == "LJUBAV"
    assert GP.cir2lat("ЊЕГОШ И ЏАК") == "NJEGOŠ I DŽAK"
    assert GP.cir2lat("Љубав, Џон") == "Ljubav, Džon"


def test_ruska_slova_prijavljena():
    t, info = GP.gate_blok("<p>Мы здесь</p>")
    assert "ы" in t and "nepretvorena" in info and "ы" in info
    t2, info2 = GP.gate_blok("<p>Добар дан</p>")
    assert t2 == "<p>Dobar dan</p>" and "nepretvorena" not in info2


# R10a-22
def test_fallback_bez_kategorije():
    class Fleet:
        def get_best_key(self, p):
            return None

    r = GE.posalji_ai_batch("EN", ["Orso", "Wolf"], Fleet())
    assert r["Orso"]["fallback"] is True and r["Orso"]["kategorija"] == ""


def _epub(p, tekst):
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("OEBPS/content.opf", "<package><metadata></metadata></package>")
        z.writestr("OEBPS/ch1.xhtml", "<html><body><p>" + tekst + "</p></body></html>")


def test_kanon_se_ne_sprema_uz_sam_fallback(tmp_path, monkeypatch):
    from core import engine as EN

    kd = tmp_path / "kanon"
    kd.mkdir()
    monkeypatch.setattr(EN, "_kanon_dir_cfg", lambda: str(kd))
    monkeypatch.setattr(EN, "_kanon_zrcalo_cfg", lambda: str(tmp_path / "zrcalo"))
    ep = tmp_path / "Knjiga.epub"
    _epub(ep, "Aldren went home. Aldren slept. Aldren woke. Torrun came. Torrun left. Torrun ran. " * 5)

    def lazni(jezik, batch, fleet, sistem=None):
        return {t: {"kategorija": "", "hr": t, "spoji_sa": "", "fallback": True} for t in batch}

    monkeypatch.setattr(GE, "posalji_ai_batch", lazni)
    monkeypatch.setattr(GE, "detektuj_jezik", lambda p: "EN")
    s = types.SimpleNamespace(book_path=str(ep), fleet=object(), clean_book_name="Knjiga",
                              log=lambda *a, **k: None)
    assert EN.SkriptorijAllInOne._auto_generiraj_kanon(s) is False
    assert not list(kd.glob("*.json"))

    def pravi(jezik, batch, fleet, sistem=None):
        return {t: {"kategorija": "lik", "hr": t, "spoji_sa": ""} for t in batch}

    monkeypatch.setattr(GE, "posalji_ai_batch", pravi)
    assert EN.SkriptorijAllInOne._auto_generiraj_kanon(s) is True
    d = json.loads(next(kd.glob("*.json")).read_text(encoding="utf-8"))
    assert d["termini"]["Aldren"]["potvrdjeno"] is True


# R10a-24
def test_stop_rijeci_samo_funkcijske():
    for w in ("Beauty", "Order", "Company", "Wolf", "Dragon", "Citadel", "Hope", "Light", "Dark", "Star"):
        assert w not in GE.STOP_RIJECI
    for w in ("The", "And", "Mr", "Captain", "However"):
        assert w in GE.STOP_RIJECI


# R10a-27
def test_prevelik_opf(tmp_path, monkeypatch):
    ep = tmp_path / "x.epub"
    with zipfile.ZipFile(ep, "w") as z:
        z.writestr("content.opf", "<package><dc:creator>Ivo Andric</dc:creator>" + " " * 2000 + "</package>")
    monkeypatch.setattr(ZB, "_OPF_MAX", 100)
    monkeypatch.setattr(GE, "OPF_MAX_BAJTOVA", 100)
    assert ZB.je_zbirka(ep) == (False, "")
    assert GE.opf_autori(ep) == set()
    monkeypatch.setattr(GE, "OPF_MAX_BAJTOVA", 10 ** 7)
    assert "Andric" in GE.opf_autori(ep)


# R10a-29
def test_sidro_kes_chk(tmp_path):
    ck = tmp_path
    (ck / "ch1.html_blok_0.chk").write_text("<p>Prvi blok teksta.</p>", encoding="utf-8")
    (ck / "ch1.html_blok_1.chk").write_text("<!-- x --><p>Drugi blok.</p>", encoding="utf-8")
    (ck / "ch1.html_blok_1.prevod.chk").write_text("<p>NE</p>", encoding="utf-8")
    t1 = SD._chk_tekst(ck, "ch1.html")
    assert "Prvi blok" in t1 and "Drugi blok" in t1 and "NE" not in t1
    assert SD._chk_tekst(ck, "ch1.html") is t1
    import os
    p = ck / "ch1.html_blok_1.chk"
    p.write_text("<p>Treci blok teksta.</p>", encoding="utf-8")
    os.utime(p, (1, 1))
    assert "Treci" in SD._chk_tekst(ck, "ch1.html")


# R10a-30
def test_preklop_uklonjeni_dio_i_spremanje(tmp_path):
    from processing import parallel as PA

    assert PA._uklonjeni_dio("<p>Echo.</p><p>Novo.</p>", "<p>Novo.</p>") == "<p>Echo.</p>"
    assert PA._uklonjeni_dio("abc", "") == "abc"
    eng = types.SimpleNamespace(checkpoint_dir=tmp_path)
    PA._spremi_uklonjeno(eng, "ch1.html", 3, "<p>Echo.</p>")
    assert (tmp_path / "preklop_uklonjeno" / "ch1.html_blok_3.txt").read_text(encoding="utf-8") == "<p>Echo.</p>"


# R10a-31
def test_recenice_ne_lome_iza_skracenica():
    assert PO.recenice("Dr. Watson je stigao. Mr. Holmes je čekao.") == [
        "Dr. Watson je stigao.", "Mr. Holmes je čekao."]
    assert PO.recenice("J. R. R. Tolkien wrote it. Then he slept.") == [
        "J. R. R. Tolkien wrote it.", "Then he slept."]
    assert PO.recenice("Prof. Horvat govori. Gđa. Ana sluša.") == ["Prof. Horvat govori.", "Gđa. Ana sluša."]
    assert PO.recenice("He said it was I. Then silence.") == ["He said it was I.", "Then silence."]
