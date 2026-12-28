"""Parkiranje ne smije ostaviti pool bez ijednog modela."""
import time

from config.ai_config import GOOGLE_MODEL_POOL
from network import model_health as mh

IMENA = [m["model"] for m in GOOGLE_MODEL_POOL]


def _postavi(monkeypatch, parkirani):
    monkeypatch.setattr(mh, "_ukljuceno", lambda: True)
    monkeypatch.setattr(mh, "_ucitano", True)
    monkeypatch.setattr(mh, "_stanje", {m: {"until": time.time() + 3600} for m in parkirani})


def test_jedan_parkiran_se_preskace(monkeypatch):
    _postavi(monkeypatch, IMENA[:1])
    assert mh.parkiran(IMENA[0]) is (len(IMENA) > 1)


def test_svi_parkirani_znaci_nijedan(monkeypatch):
    _postavi(monkeypatch, IMENA)
    assert not any(mh.parkiran(m) for m in IMENA)


def test_model_izvan_poola_ostaje_parkiran(monkeypatch):
    _postavi(monkeypatch, ["neki-model"])
    assert mh.parkiran("neki-model") is True
