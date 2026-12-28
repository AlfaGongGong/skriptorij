"""Parkiran model ne smije sakriti potrosenu dnevnu kvotu."""
from config.ai_config import GOOGLE_MODEL_POOL
from network import model_discovery, model_health
from network.quota_tracker import QuotaTracker


def _qt(tmp_path, monkeypatch):
    monkeypatch.setattr(QuotaTracker, "_PERSIST_PATH", str(tmp_path / "q.json"))
    monkeypatch.setattr(model_discovery, "get_effective_google_pool", lambda p: list(p))
    monkeypatch.setattr(model_discovery, "get_dead_models", lambda p: [])
    qt = QuotaTracker()
    qt.register_key("GEMINI", "kljuc-test-0001")
    imena = [m["model"] for m in GOOGLE_MODEL_POOL]
    for m in imena[1:]:
        qt.set_model_cooldown("GEMINI", "kljuc-test-0001", m, 8 * 3600, "dnevni limit modela")
    return qt, imena[0]


def test_slobodan_model_znaci_da_kvote_ima(tmp_path, monkeypatch):
    qt, _ = _qt(tmp_path, monkeypatch)
    monkeypatch.setattr(model_health, "parkiran", lambda m: False)
    assert qt.dnevna_kvota_iscrpljena(provs=["GEMINI"])[0] is False


def test_parkiran_model_se_ne_broji(tmp_path, monkeypatch):
    qt, prvi = _qt(tmp_path, monkeypatch)
    monkeypatch.setattr(model_health, "parkiran", lambda m: m == prvi)
    iscrpljena, ostalo = qt.dnevna_kvota_iscrpljena(provs=["GEMINI"])
    assert iscrpljena is True and ostalo > 3600
