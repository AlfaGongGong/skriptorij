# -*- coding: utf-8 -*-
"""M15a: jezicne kapije (R10a-2/5/6/7/8/9/10/12/26/32)."""
import logging
import types

import pytest

from core import (classla_provjera as CL, glosar_linija as GL, jezik_epub as JE,
                  lektura_provjera as LP, mode_detekcija as MD, oov_kapija as OV,
                  strukturna_kapija as SK, gate_provjere as GP)


# R10a-2
def test_parsiraj_oba_oblika_i_spoji_sa():
    assert GL.parsiraj("- Beauty -> Ljepotica [lik]") == ("Beauty", "Ljepotica")
    assert GL.parsiraj("- Beauty -> Ljepotica (spoji sa: Bea) [lik]") == ("Beauty", "Ljepotica")
    assert GL.parsiraj("Beauty -> Ljepotica") == ("Beauty", "Ljepotica")
    assert GL.parsiraj("Beauty -> Ljepotica", trazi_kategoriju=True) is None
    assert GL.parsiraj("nema strelice") is None


def test_strukturna_mapa_bez_spoji_sa():
    m = SK._glosar_mapa("- Beauty -> Ljepotica (spoji sa: Bea) [lik]\n- King -> Kralj")
    assert m == {"beauty": "ljepotica", "king": "kralj"}


def test_oov_glosar_neprevedeno_i_dalje_radi():
    gl = "- Beauty -> Ljepotica (spoji sa: Bea) [lik]"
    assert OV.glosar_neprevedeno(gl, "<p>Vidjela je Beauty u kuci.</p>") == ["Beauty"]
    assert OV.glosar_neprevedeno("- Beauty -> Ljepotica", "<p>Beauty</p>") == []  # bez [kat] kao prije


# R10a-5
def test_oov_upozorenje_bez_hunspella(monkeypatch, caplog):
    monkeypatch.setattr(OV.shutil, "which", lambda x: None)
    OV._UPOZORENO.clear()
    with caplog.at_level(logging.WARNING):
        assert OV._nepoznate(["kuca"]) == set()
        OV._nepoznate(["kuca"])
    assert sum("OOV kapija ugasena" in r.message for r in caplog.records) == 1


# R10a-8
def test_kratki_engleski_blok_se_odbija():
    t = "<p>The man said that he was not going to the house with his friends from the city now.</p>"
    r = OV.provjeri(t)
    assert r["odbij"] and "kratki" in r["razlog"]
    assert not OV.provjeri("<p>Čovjek je rekao da ne ide u kuću sa svojim prijateljima iz grada danas.</p>")["odbij"]


# R10a-6
def test_classla_privremena_greska_ima_cooldown(monkeypatch, caplog):
    monkeypatch.setattr(CL, "_NLP", None)
    monkeypatch.setattr(CL, "_PAO", False)
    monkeypatch.setattr(CL, "_PAO_DO", 0.0)
    import sys
    fake = types.SimpleNamespace(Pipeline=lambda *a, **k: (_ for _ in ()).throw(MemoryError("mem")))
    monkeypatch.setitem(sys.modules, "classla", fake)
    with caplog.at_level(logging.WARNING):
        assert CL._nlp() is None
    assert CL._PAO is False and CL._PAO_DO > 0
    assert any("ponovni pokusaj" in r.message for r in caplog.records)


def test_classla_nedostaje_paket_je_trajno(monkeypatch, caplog):
    monkeypatch.setattr(CL, "_NLP", None)
    monkeypatch.setattr(CL, "_PAO", False)
    monkeypatch.setattr(CL, "_PAO_DO", 0.0)
    import sys
    monkeypatch.setitem(sys.modules, "classla", None)  # import -> ImportError
    with caplog.at_level(logging.WARNING):
        assert CL._nlp() is None
    assert CL._PAO is True


# R10a-7
def test_classla_cijeli_blok_u_dijelovima(monkeypatch):
    viđeno = []

    class _W:
        def __init__(self, t): self.text, self.upos = t, "NOUN"

    class _S:
        def __init__(self, t): self.words = [_W(x) for x in t.split()]

    def _nlp(t):
        viđeno.append(len(t))
        return types.SimpleNamespace(sentences=[_S(t[:40])])

    monkeypatch.setattr(CL, "_nlp", lambda: _nlp)
    html = "<p>" + ("rijec " * 3000) + "</p>"
    r = CL.analiza(html, max_znakova=6000)
    assert r is not None and len(viđeno) >= 3 and max(viđeno) <= 6000


# R10a-9
def test_jedan_veliki_engleski_dokument_odbija_knjigu():
    en = "<p>" + "the man and the woman was in the house with his dog " * 40 + "</p>"
    hr = "<p>" + "čovjek je otišao u kuću sa svojim psom i ženom " * 40 + "</p>"
    docs = [("a", hr)] * 20 + [("b", en)]
    ok, poruka, st = JE.ocijeni_knjigu(docs)
    assert ok is False and "b" in poruka
    assert JE.ocijeni_knjigu([("a", hr)] * 5)[0] is True


# R10a-10
def test_kratke_replike_se_broje():
    ulaz = "<p>Ne.</p><p>Idi odavde!</p><p>Stani.</p><p>Čekaj.</p><p>Hajde sada.</p><p>Dugačka rečenica o tome kako je jutro osvanulo nad gradom i svi su šutjeli.</p>"
    izlaz = "<p>Dugačka rečenica o tome kako je jutro osvanulo nad gradom i svi su šutjeli.</p>"
    r = LP.izostavljeno(ulaz, izlaz)
    assert r["kratke_izgubljene"] >= 3
    assert LP.izostavljeno(ulaz, ulaz)["kratke_izgubljene"] == 0


# R10a-12
def test_gate_ekavizmi_iz_glavnog_popisa():
    t, info = GP.gate_blok("<p>On je hteo da vidi mleko.</p>")
    assert "ekavizmi" in info and "hteo" in info


# R10a-26
def test_detektuj_jezik_endswith_velika_slova_i_log(tmp_path, caplog):
    import zipfile
    from core.glosar_ekstrakcija import detektuj_jezik
    p = tmp_path / "k.epub"
    tekst = "<html><body><p>" + "Čovjek je otišao u kuću i nije se vratio. Ona je rekla da će doći. " * 20 + "</p></body></html>"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("OEBPS/CH1.XHTML", tekst)
    with caplog.at_level(logging.INFO):
        assert detektuj_jezik(str(p)) == "HR"


# R10a-32
def test_odluci_mode_blizu_praga_upozorava(caplog):
    with caplog.at_level(logging.INFO):
        assert MD.odluci_mode(0.003, 0.2) in ("LEKTURA", "PREVOD")
        assert MD.odluci_mode(0.0, 0.12) == "PREVOD"
    assert any("BLIZU PRAGA" in r.message for r in caplog.records)
