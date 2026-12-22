"""C02: tihi log za ocekivanu gresku, proba mape checkpointa, kopija stanja."""
import logging

import app as app_mod
import core.model_profiles as profili
from config import ai_config, settings


def test_ocekivana_greska_nije_error(monkeypatch, caplog):
    monkeypatch.setattr(profili, "PROFILI", None)
    with caplog.at_level(logging.DEBUG, logger=ai_config.logger.name):
        assert ai_config.get_provider_for_model("gemini_25_flash") == "GEMINI"
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


def test_proba_mape_ne_ostavlja_datoteku(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "_ANDROID_CHECKPOINT_DIR", tmp_path / "cp")
    assert settings._resolve_checkpoint_base() == tmp_path / "cp"
    assert list((tmp_path / "cp").iterdir()) == []


def test_zamjenska_mapa_se_prijavi(tmp_path, monkeypatch, capsys):
    (tmp_path / "fajl").write_text("x", "utf-8")
    monkeypatch.setattr(settings, "_ANDROID_CHECKPOINT_DIR", tmp_path / "fajl" / "cp")
    monkeypatch.setattr(settings, "_LOCAL_CHECKPOINT_DIR", tmp_path / "lokalno")
    assert settings._resolve_checkpoint_base() == tmp_path / "lokalno"
    assert "nije dostupan" in capsys.readouterr().err


def test_quality_vraca_ocjene_i_glosar(monkeypatch):
    monkeypatch.setitem(app_mod.SHARED_STATS, "quality_scores", {"a_blok_0": 9.0})
    monkeypatch.setitem(app_mod.SHARED_STATS, "glosar_problemi", {"a.html": ["x"]})
    a = app_mod.create_app()
    a.config["TESTING"] = True
    with a.test_client() as c:
        d = c.get("/api/quality").get_json()
    assert d["scores"] == {"a_blok_0": 9.0}
    assert d["glosar_problemi"] == {"a.html": ["x"]}
