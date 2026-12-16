import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

import api_fleet
from api_fleet import FleetManager
from network.quota_tracker import quota_tracker

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
K1 = "AIzaP01KEY0000001"
K2 = "AIzaP01KEY0000002"


def _fleet(tmp_path):
    cfg = tmp_path / "dev_api.json"
    quota_tracker._providers.clear()
    quota_tracker._PERSIST_PATH = str(tmp_path / "quota_cooldowns.json")
    cfg.write_text(json.dumps({"GEMINI": [K1, K2]}), "utf-8")
    return FleetManager(config_path=str(cfg), state_path=str(tmp_path / "st.json"))


def _tijelo(finish):
    return {"candidates": [{"finishReason": finish, "content": {"parts": []}}]}


def _bez_env(monkeypatch):
    monkeypatch.delenv("BOOKLYFI_503_KEY_HLADJENJE_S", raising=False)
    monkeypatch.delenv("BOOKLYFI_503_PROVIDER_COOLDOWN", raising=False)


def test_503_zadano_ne_hladi_kljuc(tmp_path, monkeypatch):
    _bez_env(monkeypatch)
    fm = _fleet(tmp_path)
    for k in (K1, K2):
        fm.analyze_response("GEMINI", k, 503, {}, None)
    assert all(ks._last_503_time > 0 for ks in fm.fleet["GEMINI"])
    assert fm.has_available_key("GEMINI") is True
    assert fm.get_best_key("GEMINI") in (K1, K2)


def test_503_hladjenje_se_moze_ukljuciti(tmp_path, monkeypatch):
    _bez_env(monkeypatch)
    monkeypatch.setenv("BOOKLYFI_503_KEY_HLADJENJE_S", "60")
    fm = _fleet(tmp_path)
    for k in (K1, K2):
        fm.analyze_response("GEMINI", k, 503, {}, None)
    assert fm.has_available_key("GEMINI") is False
    assert fm.get_best_key("GEMINI") is None


def test_blokiran_prompt_i_blocklist_ne_kaznjavaju_kljuc(tmp_path, monkeypatch):
    fm = _fleet(tmp_path)
    poz = []
    monkeypatch.setattr(quota_tracker, "set_key_cooldown", lambda *a, **k: poz.append(a))
    fm.analyze_response("GEMINI", K1, 200, {}, {"promptFeedback": {"blockReason": "OTHER"}})
    for f in ("BLOCKLIST", "SPII", "OTHER"):
        fm.analyze_response("GEMINI", K1, 200, {}, _tijelo(f))
    assert poz == [] and fm.fleet["GEMINI"][0].calls_failed == 0


def test_obnova_cisti_sve_sto_blokira_kljuc(tmp_path, monkeypatch):
    from network import key_renewal
    _bez_env(monkeypatch)
    fm = _fleet(tmp_path)
    api_fleet.register_active_fleet(fm)
    try:
        kq = quota_tracker._get_provider("GEMINI").get_key(K1)
        kq.set_cooldown_external(500.0, "test")
        kq.set_model_cooldown("gemini-x", 500.0, "dnevni limit modela")
        quota_tracker.set_provider_cooldown("GEMINI", 500.0, "503 server")
        fm.fleet["GEMINI"][0]._last_503_time = time.time()
        assert quota_tracker.is_key_available("GEMINI", K1)[0] is False
        r = key_renewal.renew_key("GEMINI", K1, "rpd_reset")
        assert r["ok"] is True, r
        assert quota_tracker.is_key_available("GEMINI", K1)[0] is True
        assert kq.model_cooldown("gemini-x")[0] == 0.0
        assert fm.fleet["GEMINI"][0]._last_503_time == 0.0
    finally:
        api_fleet.register_active_fleet(None)


def test_key_renewal_koristi_javne_metode():
    src = open(os.path.join(ROOT, "network", "key_renewal.py"), encoding="utf-8").read()
    assert "kq._" not in src
