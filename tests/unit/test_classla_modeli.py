"""classla modeli se skidaju samo kad ih nema."""

import sys
import types

import core.classla_provjera as cp


def _pripremi(monkeypatch, tmp_path):
    pozivi = []
    fake = types.SimpleNamespace(
        download=lambda *a, **k: pozivi.append(k["dir"]),
        Pipeline=lambda *a, **k: object(),
    )
    monkeypatch.setitem(sys.modules, "classla", fake)
    monkeypatch.setattr(cp, "_BASE", str(tmp_path))
    monkeypatch.setattr(cp, "_NLP", None)
    monkeypatch.setattr(cp, "_PAO", False)
    monkeypatch.setattr(cp, "_PAO_DO", 0.0)
    return pozivi


def test_nema_modela_skida(monkeypatch, tmp_path):
    pozivi = _pripremi(monkeypatch, tmp_path)
    assert cp._nlp() is not None
    assert len(pozivi) == 1


def test_modeli_postoje_ne_skida(monkeypatch, tmp_path):
    (tmp_path / "data" / "classla_resources" / "hr").mkdir(parents=True)
    pozivi = _pripremi(monkeypatch, tmp_path)
    assert cp._nlp() is not None
    assert pozivi == []
