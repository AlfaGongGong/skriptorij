"""C01 DIO 1/2: flota i nadzor kljuceva (bez mreze)."""
import json
import uuid

import pytest
from flask import Flask

import api_fleet
from api.routes import monitor
from network.quota_tracker import QuotaTracker, quota_tracker


@pytest.fixture
def flota(tmp_path, monkeypatch):
    monkeypatch.setattr(QuotaTracker, "_PERSIST_PATH", str(tmp_path / "cd.json"))
    kljuc = "testni-" + uuid.uuid4().hex
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"GEMINI": [kljuc]}), "utf-8")
    return api_fleet.FleetManager(cfg, tmp_path / "stanje.json"), kljuc


def _reset(monkeypatch, fm, prefix):
    monkeypatch.setattr(monitor, "_fleet", lambda: fm)
    app = Flask(__name__)
    app.register_blueprint(monitor.bp)
    return app.test_client().post(
        "/api/monitor/reset_key", json={"provider": "GEMINI", "key_prefix": prefix}
    )


def test_reload_cuva_brojace(flota):
    fm, _ = flota
    fm.fleet["GEMINI"][0].calls_ok = 7
    fm._dirty = True
    fm.reload()
    assert fm.fleet["GEMINI"][0].calls_ok == 7


def test_isti_kljuc_broji_se_jednom(flota):
    fm, _ = flota
    assert fm.get_total_active_keys() == 1


def test_reset_stvarno_skida_pauzu(flota, monkeypatch):
    fm, kljuc = flota
    quota_tracker.set_key_cooldown("GEMINI", kljuc, 500, "proba")
    quota_tracker.set_model_cooldown("GEMINI", kljuc, "m1", 500, "proba")
    assert not quota_tracker.is_key_available("GEMINI", kljuc)[0]
    r = _reset(monkeypatch, fm, kljuc[:6] + "\u2026" + kljuc[-4:])
    assert r.get_json() == {"ok": True, "reset": 1}
    assert quota_tracker.is_key_available("GEMINI", kljuc)[0]
    assert quota_tracker.is_model_available("GEMINI", kljuc, "m1")[0]


def test_reset_odbija_kratak_prefiks_i_praznu_flotu(flota, monkeypatch):
    fm, kljuc = flota
    assert _reset(monkeypatch, fm, kljuc[:1]).status_code == 400
    assert _reset(monkeypatch, None, kljuc[:6]).status_code == 503
