"""M01d dio 3: radnik ne stvara detektor, greška pokretanja se logira (R11b-8)."""
from pathlib import Path

from core.kalkovi import dinamicki_detektor as D
from processing import pipeline as P

RAD = Path(__file__).resolve().parents[2]


def test_radnik_ne_stvara_detektor():
    src = (RAD / "processing/workers.py").read_text("utf-8")
    assert "DinamickiDetektor" not in src


def test_greska_pokretanja_se_logira_jednom(monkeypatch):
    def puknI():
        raise RuntimeError("baza")

    poruke = []
    monkeypatch.setattr(D, "DinamickiDetektor", puknI)
    monkeypatch.setattr(P, "_karantena_detektor", None)
    monkeypatch.setattr(P.logger, "warning", lambda *a, **k: poruke.append(a))
    assert P._get_karantena_detektor() is None
    assert P._get_karantena_detektor() is None
    assert len(poruke) == 1 and "[M01d]" in poruke[0][0]
