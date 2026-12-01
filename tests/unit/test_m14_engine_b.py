# -*- coding: utf-8 -*-
"""M14 Engine B: R7-3 sazetak poglavlja, R7-15 stabilan broj, R7-11/26 kanon izvan konstruktora, R7-17 force."""
import asyncio
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from analysis import book_context as bc
from core.engine import SkriptorijAllInOne as E

P1 = "<p>Prva recenica poglavlja je dovoljno duga. Srednja recenica ovdje. Zadnja recenica poglavlja je takoder duga.</p>"


class _LazniFleet:
    fleet = {}

    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        return lambda *a, **k: None


@pytest.fixture
def engine(tmp_path, monkeypatch):
    import core.engine as eng
    import network.model_discovery as md

    monkeypatch.setattr(eng, "CHECKPOINT_BASE_DIR", tmp_path / "cp")
    monkeypatch.setattr(eng, "OUTPUT_DIR", tmp_path / "out")
    monkeypatch.setattr(eng, "FleetManager", _LazniFleet)
    monkeypatch.setattr(md, "start_background_discovery", lambda *a, **k: None)
    monkeypatch.delenv("BOOKLYFI_FORCE_REPROCESS", raising=False)
    epub = tmp_path / "Mala_Knjiga.epub"
    with zipfile.ZipFile(epub, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
    return eng.SkriptorijAllInOne(str(epub), "test", {"quality_scores": {}}, {"stop": False})


def test_jeftin_sazetak_prva_i_zadnja():
    s = bc._jeftin_sazetak(P1)
    assert s.startswith("Prva recenica") and s.endswith("takoder duga.") and "Srednja" not in s
    assert bc._jeftin_sazetak("") == ""


def _fake_engine(tmp_path, poziva):
    class _BC:
        def dodaj_poglavlje(self, **kw):
            poziva.append(kw)

    ns = SimpleNamespace(
        _chapter_summaries={}, _chapter_order=["a.html", "b.html"], checkpoint_dir=Path(tmp_path),
        context_mgr=SimpleNamespace(book_context=_BC()),
        _atomic_write=lambda p, t: Path(p).write_text(t, "utf-8"),
    )
    ns._save_chapter_summaries = lambda: E._save_chapter_summaries(ns)
    return ns


def test_sazetak_stize_do_lektora_sljedeceg_poglavlja(tmp_path):
    poz = []
    ns = _fake_engine(tmp_path, poz)
    asyncio.run(bc._generiraj_chapter_summary(ns, "a.html", P1))
    assert "a.html" in ns._chapter_summaries
    assert "Prva recenica" in E._get_chapter_summary_for_lektor(ns, "b.html")
    d = json.loads((tmp_path / "chapter_summaries.json").read_text("utf-8"))
    assert "a.html" in d["summaries"]


def test_broj_poglavlja_je_redni_broj_a_ne_hash(tmp_path):
    poz = []
    ns = _fake_engine(tmp_path, poz)
    asyncio.run(bc._generiraj_chapter_summary(ns, "b.html", P1))
    asyncio.run(bc._generiraj_chapter_summary(ns, "nepoznato.html", P1))
    assert poz[0]["broj"] == 2
    import zlib
    assert poz[1]["broj"] == zlib.crc32(b"nepoznato.html") & 0x7FFFFFFF


def test_konstruktor_ne_generira_kanon(tmp_path, monkeypatch):
    import core.engine as eng

    zvano = []
    monkeypatch.setattr(E, "_auto_generiraj_kanon", lambda self: zvano.append("auto"))
    monkeypatch.setattr(E, "_dopuni_uloge_kanon", lambda self: zvano.append("uloge"))
    monkeypatch.setattr(eng, "CHECKPOINT_BASE_DIR", tmp_path / "cp")
    monkeypatch.setattr(eng, "OUTPUT_DIR", tmp_path / "out")
    monkeypatch.setattr(eng, "FleetManager", _LazniFleet)
    import network.model_discovery as md
    monkeypatch.setattr(md, "start_background_discovery", lambda *a, **k: None)
    epub = tmp_path / "K.epub"
    with zipfile.ZipFile(epub, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
    e = eng.SkriptorijAllInOne(str(epub), "t", {"quality_scores": {}}, {})
    assert zvano == []
    e.pripremi_kanon()
    assert zvano == ["auto", "uloge"]


def test_pripremi_kanon_greska_koraka_ne_ruši(engine, monkeypatch):
    def _puk(self):
        raise RuntimeError("x")

    monkeypatch.setattr(E, "_auto_generiraj_kanon", _puk)
    zvano = []
    monkeypatch.setattr(E, "_dopuni_uloge_kanon", lambda self: zvano.append(1))
    engine.pripremi_kanon()
    assert zvano == [1]


def test_force_reprocess_zadano_ugasen_a_env_ga_pali(engine, tmp_path, monkeypatch):
    assert engine._force_reprocess is False
    import core.engine as eng

    monkeypatch.setenv("BOOKLYFI_FORCE_REPROCESS", "1")
    epub = tmp_path / "Mala_Knjiga.epub"
    e2 = eng.SkriptorijAllInOne(str(epub), "test", {"quality_scores": {}}, {})
    assert e2._force_reprocess is True
