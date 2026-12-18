import datetime
import json
import sys
import threading
import types

import api_fleet
from config.ai_config import AKTIVNI_PROVIDERI

UTC = datetime.timezone.utc


def _prov():
    for p in AKTIVNI_PROVIDERI:
        if p.upper() not in ("GEMINI", "GEMMA"):
            return p.upper()
    return "GEMINI"


def _fm(tmp_path):
    prov = _prov()
    cfg = tmp_path / "dev_api.json"
    cfg.write_text(json.dumps({prov: ["S03KEY_CCCC_0001"]}), "utf-8")
    return api_fleet.FleetManager(config_path=cfg, state_path=tmp_path / "st.json"), prov


def test_parse_trajanje():
    f = api_fleet._parse_trajanje_s
    assert f("30") == 30.0
    assert f("30.5") == 30.5
    assert f("2m59.5s") == 179.5
    assert f("1h2m3s") == 3723.0
    assert f("500ms") == 0.5
    assert f("45s") == 45.0
    assert f("abc") is None
    assert f("") is None
    assert f(None) is None


def test_pacifik_pomak_ljeto_zima_i_granice():
    f = api_fleet._pacifik_utc_pomak_h
    assert f(datetime.datetime(2026, 7, 1, tzinfo=UTC)) == -7
    assert f(datetime.datetime(2026, 1, 1, tzinfo=UTC)) == -8
    assert f(datetime.datetime(2026, 3, 8, 9, 59, tzinfo=UTC)) == -8
    assert f(datetime.datetime(2026, 3, 8, 10, 0, tzinfo=UTC)) == -7
    assert f(datetime.datetime(2026, 11, 1, 8, 59, tzinfo=UTC)) == -7
    assert f(datetime.datetime(2026, 11, 1, 9, 0, tzinfo=UTC)) == -8


def test_ponoc_pacifika_bez_tzdata(monkeypatch):
    fake = types.ModuleType("zoneinfo")

    def ZoneInfo(k):
        raise KeyError(k)

    fake.ZoneInfo = ZoneInfo
    monkeypatch.setitem(sys.modules, "zoneinfo", fake)
    s = api_fleet._sekunde_do_ponoci_pacifika()
    assert 60.0 < s <= 86400.0 + 3600.0 + 60.0


def test_brojaci_pod_lockom(tmp_path):
    fm, prov = _fm(tmp_path)
    key = "S03KEY_CCCC_0001"

    def rad():
        for _ in range(500):
            fm.record_failure(prov, key)
            fm.record_request(prov, key)

    niti = [threading.Thread(target=rad) for _ in range(4)]
    for n in niti:
        n.start()
    for n in niti:
        n.join()
    ks = fm._find_key(prov, key)
    assert ks.calls_failed == 2000
    assert ks.total_requests == 2000


def test_zajednicka_flota(tmp_path, monkeypatch):
    monkeypatch.setattr(api_fleet, "_active_fleet", None)
    cfg = tmp_path / "dev_api.json"
    cfg.write_text(json.dumps({_prov(): ["S03KEY_DDDD_0001"]}), "utf-8")
    a = api_fleet.get_shared_fleet(cfg, state_path=tmp_path / "st.json")
    b = api_fleet.get_shared_fleet(cfg, state_path=tmp_path / "st.json")
    assert a is b
    assert api_fleet.get_active_fleet() is a
