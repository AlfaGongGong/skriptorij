import json

import pytest

from config.ai_config import AKTIVNI_PROVIDERI
import api_fleet
from network import model_discovery as md


def _prov():
    for p in AKTIVNI_PROVIDERI:
        if p.upper() not in ("GEMINI", "GEMMA"):
            return p.upper()
    return "GEMINI"


@pytest.fixture
def fm(tmp_path):
    prov = _prov()
    cfg = tmp_path / "dev_api.json"
    cfg.write_text(json.dumps({prov: ["S03KEY_AAAA_0001", "S03KEY_BBBB_0002"]}), "utf-8")
    f = api_fleet.FleetManager(config_path=cfg, state_path=tmp_path / "state.json")
    f._prov_test = prov
    return f


def test_peek_key_ne_pomice_kotac(fm):
    prov = fm._prov_test
    prije = fm._rr_index.get(prov, 0)
    k1 = fm.peek_key(prov)
    k2 = fm.peek_key(prov)
    assert k1 and k1 == k2
    assert fm._rr_index.get(prov, 0) == prije
    fm.get_best_key(prov)
    assert fm._rr_index.get(prov, 0) == prije + 1


def test_get_active_model_sve_mrtvo_ne_pomice_kotac(fm, monkeypatch):
    prov = fm._prov_test
    md.clear_model_list_cache(prov)
    fm.resolved_models[prov] = "s03-mrtvi-model"
    md.mark_model_dead(prov, "s03-mrtvi-model")
    pozvano = []
    monkeypatch.setattr(md, "trigger_rediscover_background", lambda p, k: pozvano.append((p, k)))
    prije = fm._rr_index.get(prov, 0)
    try:
        fm.get_active_model(prov, "")
    finally:
        md.clear_dead_models(prov)
    assert fm._rr_index.get(prov, 0) == prije
    assert pozvano and pozvano[0][0] == prov


def test_reload_preusmjerava_discovery_na_novu_flotu(fm, monkeypatch):
    stara = fm.fleet
    monkeypatch.setitem(md._FLEET_REF, "fleet", stara)
    poz = []
    monkeypatch.setattr(md, "start_background_discovery", lambda f: poz.append(f))
    fm.reload()
    assert fm.fleet is not stara
    assert poz and poz[0] is fm.fleet
