# -*- coding: utf-8 -*-
"""M01d dio 2: ocjene i pragovi karantene (R11b-6): 0.0/None nije ocjena, jedan skup pragova."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from core.kalkovi import dinamicki_detektor as D
from core.kalkovi import dinamicki_promoter as P
from core.kalkovi import dinamicki_validator as V

RAD = Path(__file__).resolve().parents[2]


def _priprema(monkeypatch):
    monkeypatch.setattr(D, "_init_poznati", lambda: None)
    monkeypatch.setattr(D, "POZNATI_KALKOVI", {"__nema__"})
    monkeypatch.setattr(D, "POZNATI_REGEXI", [])
    monkeypatch.setattr(D, "_get_nlp", lambda: None)
    D._poznat_cached.cache_clear()


@pytest.fixture
def det(tmp_path, monkeypatch):
    _priprema(monkeypatch)
    yield D.DinamickiDetektor(db_path=tmp_path / "k.db")
    D._poznat_cached.cache_clear()


def _red(db, pattern, poj=5, ukupno=0.0, n_oc=0, knjige=("a", "b"), tip="ekavizam", status="kandidat"):
    with closing(sqlite3.connect(db)) as c:
        c.execute(
            "INSERT INTO kandidati (pattern, tip, broj_pojavljivanja, ukupan_score, broj_ocjena, knjige_set, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (pattern, tip, poj, ukupno, n_oc, json.dumps(list(knjige)), status),
        )
        c.commit()


def _brojke(db, pattern):
    with closing(sqlite3.connect(db)) as c:
        return c.execute(
            "SELECT broj_pojavljivanja, ukupan_score, broj_ocjena FROM kandidati WHERE pattern=?",
            (pattern,),
        ).fetchone()


def test_bez_ocjene_ne_dodaje_ocjenu(det):
    det._zapisi_kandidata("dete", "ekavizam", score=None)
    det._zapisi_kandidata("dete", "ekavizam", score=0.0)
    assert _brojke(det.db_path, "dete") == (2, 0.0, 0)


def test_ocjene_se_broje_a_prazne_ne(det):
    det._zapisi_kandidata("dete", "ekavizam", score=7.0)
    det._zapisi_kandidata("dete", "ekavizam", score=None)
    det._zapisi_kandidata("dete", "ekavizam", score=8.0)
    assert _brojke(det.db_path, "dete") == (3, 15.0, 2)


def test_analiziraj_bez_ocjene(det):
    det.analiziraj("", "Dete je videla vreme.", quality_score=None)
    with closing(sqlite3.connect(det.db_path)) as c:
        ukupno, oc, zbroj = c.execute(
            "SELECT COUNT(*), SUM(broj_ocjena), SUM(ukupan_score) FROM kandidati"
        ).fetchone()
    assert ukupno >= 3 and oc == 0 and zbroj == 0


def test_migracija_stare_baze(tmp_path, monkeypatch):
    _priprema(monkeypatch)
    db = tmp_path / "stara.db"
    with closing(sqlite3.connect(db)) as c:
        c.execute(
            "CREATE TABLE kandidati (id INTEGER PRIMARY KEY AUTOINCREMENT, pattern TEXT NOT NULL, "
            "tip TEXT NOT NULL, kontekst TEXT, knjiga TEXT, chunk_idx INTEGER, "
            "broj_pojavljivanja INTEGER DEFAULT 1, ukupan_score REAL DEFAULT 0.0, status TEXT DEFAULT 'kandidat')"
        )
        c.execute("INSERT INTO kandidati (pattern, tip, broj_pojavljivanja, ukupan_score) VALUES ('s1', 'ekavizam', 5, 30.0)")
        c.execute("INSERT INTO kandidati (pattern, tip, broj_pojavljivanja, ukupan_score) VALUES ('s2', 'ekavizam', 3, 0.0)")
        c.commit()
    D.DinamickiDetektor(db_path=db)
    assert _brojke(db, "s1") == (5, 30.0, 5)
    assert _brojke(db, "s2") == (3, 0.0, 0)
    with closing(sqlite3.connect(db)) as c:
        c.execute("UPDATE kandidati SET broj_ocjena = 2 WHERE pattern = 's1'")
        c.commit()
    D.DinamickiDetektor(db_path=db)
    assert _brojke(db, "s1")[2] == 2


def _v(avg, poj=5, knjige=("a", "b")):
    val = V.DinamickiValidator.__new__(V.DinamickiValidator)
    return val._ocijeni_kandidata(
        {"broj_pojavljivanja": poj, "avg_score": avg, "knjige_set": json.dumps(list(knjige))}
    )


def test_validator_bez_ocjena_ceka():
    treba, razlog = _v(None)
    assert treba is False and "nema ocjena" in razlog


def test_validator_granica_82_ukljucena():
    assert _v(8.2)[0] is True
    assert _v(8.3)[0] is False


def test_validator_odbija_iznad_88():
    treba, razlog = _v(8.9)
    assert treba is False and "previsok" in razlog


def test_validator_razvrstava_po_bazi(det):
    _red(det.db_path, "nema", ukupno=0.0, n_oc=0)
    _red(det.db_path, "granica", ukupno=82.0, n_oc=10)
    _red(det.db_path, "visok", ukupno=90.0, n_oc=10)
    rez = V.DinamickiValidator(db_path=det.db_path).provjeri_sve_kandidate(dry_run=True)
    assert [x["pattern"] for x in rez["promovirati"]] == ["granica"]
    assert [x["pattern"] for x in rez["odbiti"]] == ["visok"]
    assert "nema" in rez["cekati"]


@pytest.mark.parametrize(
    "ukupno,n,ocekivano",
    [
        (0.0, 0, "nema_ocjena"),
        (74.0, 10, "los_score"),
        (75.0, 10, "prihvatljiv"),
        (82.0, 10, "prihvatljiv"),
        (82.1, 10, "dobar_score_mozda_nije_kalk"),
    ],
)
def test_promoter_pragovi(det, ukupno, n, ocekivano):
    _red(det.db_path, "uzorak", ukupno=ukupno, n_oc=n, status="potvrden")
    avg, ocjena = P.DinamickiPromoter(db_path=det.db_path)._provjeri_korelaciju("uzorak")
    assert ocjena == ocekivano


def test_promoter_stara_baza_bez_broj_ocjena(tmp_path):
    db = tmp_path / "stara.db"
    with closing(sqlite3.connect(db)) as c:
        c.execute(
            "CREATE TABLE kandidati (id INTEGER PRIMARY KEY, pattern TEXT, tip TEXT, broj_pojavljivanja INT, "
            "ukupan_score REAL, knjige_set TEXT, rollback_count INT, status TEXT, validator_napomena TEXT, datum_zadnjeg TEXT)"
        )
        c.execute("INSERT INTO kandidati (pattern, tip, broj_pojavljivanja, ukupan_score, status) VALUES ('a', 'kalk', 10, 75.0, 'potvrden')")
        c.execute("INSERT INTO kandidati (pattern, tip, broj_pojavljivanja, ukupan_score, status) VALUES ('b', 'kalk', 10, 0.0, 'potvrden')")
        c.commit()
    p = P.DinamickiPromoter(db_path=db)
    assert p._provjeri_korelaciju("a")[1] == "prihvatljiv"
    assert p._provjeri_korelaciju("b")[1] == "nema_ocjena"


def test_promoviraj_ne_odlucuje_bez_ocjena(det, tmp_path, monkeypatch):
    lista = tmp_path / "dinamicki_lista.py"
    sadrzaj = "DINAMICKI_KALKOVI = [\n]\n"
    lista.write_text(sadrzaj, encoding="utf-8")
    monkeypatch.setattr(P, "DINAMICKI_LISTA_PATH", lista)
    _red(det.db_path, "nepoznato", ukupno=0.0, n_oc=0, status="potvrden")
    rez = P.DinamickiPromoter(db_path=det.db_path).promoviraj(dry_run=False)
    assert rez["ceka_ocjene"] == ["nepoznato"] and rez["promoviran"] == []
    assert lista.read_text("utf-8") == sadrzaj


def test_pragovi_na_jednom_mjestu():
    assert P.MAX_AVG_SCORE == V.MAX_AVG_SCORE == 8.2
    assert P.LOS_AVG_SCORE == V.LOS_AVG_SCORE == 7.5
    assert V.ODBIJ_AVG_SCORE == 8.8
    src_p = (RAD / "core/kalkovi/dinamicki_promoter.py").read_text("utf-8")
    assert "7.5" not in src_p and "8.2" not in src_p and "8.8" not in src_p
    src_v = (RAD / "core/kalkovi/dinamicki_validator.py").read_text("utf-8")
    assert "avg_score > 8.8" not in src_v
    assert '"avg_score"]) > 8.8' not in src_v


def test_pipeline_salje_none_kad_nema_ocjena():
    src = (RAD / "processing/pipeline.py").read_text("utf-8")
    assert "quality_score = None  # M01d2" in src
    assert "quality_score = 0.0" not in src
