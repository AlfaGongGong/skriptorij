# -*- coding: utf-8 -*-
"""M01c: detektor kalkova (R11b-7, R11b-10, R11b-11, R0-5)."""
import re
from pathlib import Path

import pytest

from core.kalkovi import dinamicki_detektor as D

RAD = Path(__file__).resolve().parents[2]


@pytest.fixture
def det(tmp_path):
    return D.DinamickiDetektor(db_path=tmp_path / "k.db")


@pytest.mark.parametrize("p", ["ide do kuće", "bila je a", "udivljen sam", "zadivljeno lice"])
def test_hrvatske_fraze_nisu_smece(det, p):
    assert det._je_smece(p) is False


@pytest.mark.parametrize("p", ["<div class=x>", "the user input", "ab", "ide span element", "kuća,"])
def test_pravo_smece_ostaje_smece(det, p):
    assert det._je_smece(p) is True


def test_poznati_regex_i_tekst(monkeypatch):
    monkeypatch.setattr(D, "SVE_LISTE", [(r"\bdete\b", "dijete"), ("plain tekst", "x"), (r".*", "y"), ("(", "z")])
    poznati = D._ucitaj_poznate_kalkove()
    monkeypatch.setattr(D, "POZNATI_KALKOVI", poznati)
    assert "plain tekst" in poznati
    assert len(D.POZNATI_REGEXI) == 1
    assert D._poznat("dete") is True
    assert D._poznat("plain tekst") is True
    assert D._poznat("deteta") is False
    assert D._poznat("nesto sasvim drugo") is False


def test_poznat_bez_popisa_je_false(monkeypatch):
    monkeypatch.setattr(D, "POZNATI_KALKOVI", set())
    assert D._poznat("dete") is False


def test_ekavizmi_video_i_lepo_nisu_vise_kandidati():
    assert D.EKAVIZMI_REGEX.search("pustili smo video na zidu") is None
    assert D.EKAVIZMI_REGEX.search("Lepa i lepo") is None
    assert D.EKAVIZMI_REGEX.search("videla je vreme") is not None


def test_komentar_ekavizama_jednom():
    src = (RAD / "core/kalkovi/dinamicki_detektor.py").read_text("utf-8")
    assert src.count("# PRAVI ekavizmi") == 0 and src.count("EKAVIZMI_REGEX = re.compile(") == 1


def test_text_utils_nema_mrtvog_uvoza():
    import core.text_utils  # noqa: F401
    assert "_kalkovi_primijeni" not in (RAD / "core/text_utils.py").read_text("utf-8")
