# -*- coding: utf-8 -*-
"""M01d dio 1: baza karantene (R11b-9) — jedna konekcija po bloku, timeout, WAL, greška se prijavljuje, n-grami do 20."""
import logging
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from core.kalkovi import dinamicki_detektor as D

RAD = Path(__file__).resolve().parents[2]


@pytest.fixture
def det(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "_init_poznati", lambda: None)
    monkeypatch.setattr(D, "POZNATI_KALKOVI", {"__nema__"})
    monkeypatch.setattr(D, "POZNATI_REGEXI", [])
    monkeypatch.setattr(D, "_get_nlp", lambda: None)
    D._poznat_cached.cache_clear()
    yield D.DinamickiDetektor(db_path=tmp_path / "k.db")
    D._poznat_cached.cache_clear()


def _broj(det, tip=None):
    with closing(sqlite3.connect(det.db_path)) as c:
        if tip is None:
            return c.execute("SELECT COUNT(*) FROM kandidati").fetchone()[0]
        return c.execute("SELECT COUNT(*) FROM kandidati WHERE tip=?", (tip,)).fetchone()[0]


def _trigram(i):
    suf = chr(97 + i // 26) + chr(97 + i % 26)
    return f"zora{suf} kelo{suf} mira{suf}"


def _tekst(n_grupa, ponavljanja=3):
    return " ".join(" ".join([_trigram(i)] * ponavljanja) for i in range(n_grupa))


def test_ngrami_najvise_dvadeset_po_bloku(det):
    rez = det.analiziraj("", _tekst(30))
    fraze = [f for f, _ in rez["ngrami_ponavljanje"]]
    assert len(fraze) == D.NGRAM_MAX_PO_BLOKU == 20
    assert set(fraze) == {_trigram(i) for i in range(20)}
    assert _broj(det, "ngram_ponavljanje") == 20


def test_ngrami_cesci_imaju_prednost(det):
    tekst = _tekst(25) + " " + " ".join([_trigram(77)] * 6)
    rez = det.analiziraj("", tekst)
    fraze = dict(rez["ngrami_ponavljanje"])
    assert len(fraze) == 20
    assert fraze[_trigram(77)] == 6
    for i in range(17):
        assert _trigram(i) in fraze
    for i in range(17, 25):
        assert _trigram(i) not in fraze


def test_jedna_konekcija_po_bloku(det, monkeypatch):
    pozivi = []
    stvarni = sqlite3.connect

    def brojac(*a, **k):
        pozivi.append(1)
        return stvarni(*a, **k)

    monkeypatch.setattr(sqlite3, "connect", brojac)
    det.analiziraj("", "Dete je videla vreme. Moramo uzeti u obzir sve.")
    n = len(pozivi)
    monkeypatch.setattr(sqlite3, "connect", stvarni)
    assert n == 1
    assert _broj(det) >= 4


def test_timeout_baze(det):
    with closing(det._spoji()) as c:
        assert c.execute("PRAGMA busy_timeout").fetchone()[0] == D.DB_TIMEOUT_S * 1000


def test_wal_ukljucen(det, tmp_path):
    with closing(sqlite3.connect(tmp_path / "probni.db")) as c:
        mod = c.execute("PRAGMA journal_mode=WAL").fetchone()[0]
    if str(mod).lower() != "wal":
        pytest.skip("datotečni sustav ne podržava WAL")
    with closing(sqlite3.connect(det.db_path)) as c:
        assert c.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"


def test_greska_baze_nije_tiha(det, tmp_path, caplog):
    caplog.set_level(logging.WARNING, logger=D.log.name)
    det.db_path = tmp_path / "nema_mape" / "k.db"
    rez = det.analiziraj("", "Dete je videla vreme.")
    assert rez["ekavizmi"]
    assert det.db_greske == 1
    assert any("[M01d]" in r.getMessage() for r in caplog.records)


def test_zapisi_kandidata_zbraja(det):
    det._zapisi_kandidata("dete", "ekavizam", kontekst="a", knjiga="k", chunk_idx=1, score=7.0)
    det._zapisi_kandidata("dete", "ekavizam", kontekst="b", knjiga="k", chunk_idx=2, score=8.0)
    with closing(sqlite3.connect(det.db_path)) as c:
        red = c.execute("SELECT broj_pojavljivanja, ukupan_score FROM kandidati WHERE pattern='dete'").fetchone()
    assert red == (2, 15.0)


def test_smece_i_poznato_se_ne_upisuje(det, monkeypatch):
    det._zapisi_kandidata("<div class=x>", "ekavizam")
    assert _broj(det) == 0
    monkeypatch.setattr(D, "POZNATI_KALKOVI", {"poznata fraza"})
    D._poznat_cached.cache_clear()
    det._zapisi_kandidata("poznata fraza", "ekavizam")
    assert _broj(det) == 0


def test_nema_goleg_connecta():
    src = (RAD / "core/kalkovi/dinamicki_detektor.py").read_text("utf-8")
    assert "sqlite3.connect(self.db_path)" not in src
    assert "timeout=DB_TIMEOUT_S" in src


def test_statistika_i_top(det):
    det.analiziraj("", "Dete je videla vreme.")
    assert det.statistika()["ukupno_kandidata"] >= 3
    assert isinstance(det.dohvati_top_kandidate(min_pojavljivanja=1), list)
