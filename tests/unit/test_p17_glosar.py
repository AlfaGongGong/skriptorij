import json
import types

import pytest

from core import glosar_ekstrakcija as ge


class Fleet:
    def get_best_key(self, p):
        return types.SimpleNamespace(key="k")

    def get_active_model(self, p):
        return "m"


@pytest.fixture(autouse=True)
def _bez_kvote(monkeypatch):
    monkeypatch.setattr(ge, "_kvota_iscrpljena", lambda p: False)


def test_normalizacija_rezultata(monkeypatch):
    import network.http_client as hc

    odg = json.dumps({"rezultati": [
        {"en": "orso", "kategorija": "ime", "hr": "", "spoji_sa": None, "forbidden_variants": "x"},
        {"en": "WOLF", "izbaci": True},
    ]})
    monkeypatch.setattr(hc, "api_call", lambda **k: odg)
    r = ge.posalji_ai_batch("EN", ["Orso", "Wolf"], Fleet())
    assert r["Orso"]["kategorija"] == "termin"
    assert r["Orso"]["hr"] == "Orso"
    assert r["Orso"]["spoji_sa"] == ""
    assert r["Orso"]["forbidden_variants"] == []
    assert r["Wolf"] == {"izbaci": True}


def test_istekao_rok_nema_poziva(monkeypatch):
    import network.http_client as hc

    pozivi = []
    monkeypatch.setattr(hc, "api_call", lambda **k: pozivi.append(1))
    monkeypatch.setattr(ge, "GLOSAR_BATCH_ROK_S", 0)
    r = ge.posalji_ai_batch("EN", ["Orso"], Fleet())
    assert pozivi == []
    assert r["Orso"]["fallback"] is True


def test_iscrpljena_kvota_preskace_providera(monkeypatch):
    import network.http_client as hc

    pozivi = []
    monkeypatch.setattr(hc, "api_call", lambda **k: pozivi.append(1))
    monkeypatch.setattr(ge, "_kvota_iscrpljena", lambda p: True)
    r = ge.posalji_ai_batch("EN", ["Orso"], Fleet())
    assert pozivi == []
    assert r["Orso"]["fallback"] is True


def test_timeout_ne_prelazi_180(monkeypatch):
    import network.http_client as hc

    tmo = []

    def lazni(**k):
        tmo.append(k["timeout"])
        return ""

    monkeypatch.setattr(hc, "api_call", lazni)
    ge.posalji_ai_batch("EN", ["Orso"], Fleet())
    assert tmo and all(0 < t <= 180 for t in tmo)
