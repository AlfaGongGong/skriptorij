"""T03: obnova kljuceva, stanje kvota, router i mrezni pomocnici (bez mreze i stvarnih kljuceva)."""
import asyncio
import threading
from types import SimpleNamespace

import pytest

import api_fleet
import network.quota_tracker as qtm
from network import http_client as hc
from network import key_renewal as kr
from network import provider_router as pr
from network import rate_limiter as rl

K = "T03KLJUC_AAAA_123456"


@pytest.fixture()
def qt(tmp_path, monkeypatch):
    t = qtm.QuotaTracker()
    monkeypatch.setattr(t, "_PERSIST_PATH", str(tmp_path / "q.json"))
    monkeypatch.setattr(qtm, "quota_tracker", t)
    monkeypatch.setattr(rl, "_PROVIDER_COOLDOWN_UNTIL", {})
    monkeypatch.setattr(rl, "_LAST_CALLS_KEY", {})
    monkeypatch.delenv("BOOKLYFI_503_PROVIDER_COOLDOWN", raising=False)
    return t


def _kq(qt, prov="GROQ"):
    qt.register_key(prov, K, min_gap_s=0)
    return qt._get_provider(prov).get_key(K)


class Flota:
    def __init__(self, *provs):
        self.lock = threading.RLock()
        self.spremljeno = 0
        self.fleet = {
            p: [SimpleNamespace(key=K, calls_ok=5, calls_failed=3,
                                calls_rejected={"x": 1}, _last_503_time=99.0)]
            for p in provs
        }

    def _find_key(self, prov, key):
        return next((k for k in self.fleet.get(prov, []) if k.key == key), None)

    def _save_state(self):
        self.spremljeno += 1

    def has_available_key(self, prov):
        return False


def _fm(monkeypatch, fm):
    monkeypatch.setattr(api_fleet, "get_active_fleet", lambda: fm)


def test_nepoznat_kljuc(qt, monkeypatch):
    _fm(monkeypatch, None)
    r = kr.renew_key("groq", K, "rpm_reset")
    assert r["ok"] is False and r["provider"] == "GROQ"
    assert r["key_masked"] == "...123456" and K not in str(r)


def test_nepoznat_nacin(qt, monkeypatch):
    _kq(qt)
    _fm(monkeypatch, None)
    r = kr.renew_key("GROQ", K, "krivo")
    assert r["ok"] is False and "Nepoznat" in r["error"]


def test_rpm_reset_skida_cooldown(qt, monkeypatch):
    kq = _kq(qt)
    kq.set_cooldown_external(500, "t")
    fm = Flota("GROQ")
    _fm(monkeypatch, fm)
    rl._LAST_CALLS_KEY[("GROQ", K)] = 1.0
    r = kr.renew_key("GROQ", K, "rpm_reset")
    assert r["ok"], r["error"]
    assert kq.cooldown_remaining() == 0
    assert ("GROQ", K) not in rl._LAST_CALLS_KEY
    assert fm.fleet["GROQ"][0]._last_503_time == 0.0
    assert fm.fleet["GROQ"][0].calls_ok == 5 and fm.spremljeno == 1


def test_unban_cisti_samo_401(qt, monkeypatch):
    kq = _kq(qt)
    kq.record_error(429, 10)
    kq.record_error(401)
    kq.record_error(401)
    _fm(monkeypatch, None)
    assert kr.renew_key("GROQ", K, "unban")["ok"]
    assert 401 not in kq.errors and kq.errors[429] == 1
    assert kq.cooldown_remaining() == 0 and kq._consecutive_401 == 0


def test_full_reset_gemini_i_gemma(qt, monkeypatch):
    for p in ("GEMINI", "GEMMA"):
        _kq(qt, p).set_cooldown_external(500, "t")
    fm = Flota("GEMINI", "GEMMA")
    _fm(monkeypatch, fm)
    r = kr.renew_key("GEMINI", K, "full_reset")
    assert r["ok"], r["error"]
    for p in ("GEMINI", "GEMMA"):
        ks = fm.fleet[p][0]
        assert (ks.calls_ok, ks.calls_failed, ks.calls_rejected) == (0, 0, {})
        assert qt._get_provider(p).get_key(K).cooldown_remaining() == 0


def test_renew_provider(qt, monkeypatch):
    _kq(qt).set_cooldown_external(500, "t")
    _fm(monkeypatch, Flota("GROQ"))
    r = kr.renew_provider("groq", "rpd_reset")
    assert r["ok"] and r["total"] == 1 and r["success"] == 1
    assert kr.renew_provider("NEMA", "rpd_reset")["ok"] is False


def test_503_ne_hladi_kljuc(qt):
    kq = _kq(qt)
    kq.record_error(503)
    assert kq.cooldown_remaining() == 0


def test_401_dva_puta(qt):
    kq = _kq(qt)
    kq.record_error(401)
    assert 0 < kq.cooldown_remaining() <= 300
    kq.record_error(401)
    assert kq.cooldown_remaining() > 80000


def test_provider_cooldown_blokira(qt):
    _kq(qt)
    assert qt.is_key_available("GROQ", K)[0]
    qt.set_provider_cooldown("GROQ", 100, "t")
    assert not qt.is_key_available("GROQ", K)[0]
    assert qt.obnovi_kljuc("GROQ", K, dnevni=True)
    assert qt.is_key_available("GROQ", K)[0]


def test_router_slobodan_i_iscrpljen(qt):
    kq = _kq(qt)
    ja = SimpleNamespace(fleet=Flota("GROQ"))
    assert pr._ima_slobodan_kljuc(ja, ["GROQ"])
    assert not pr._kvote_iscrpljene(ja, ["GROQ"])
    kq.set_cooldown_external(100, "kratko")
    assert not pr._ima_slobodan_kljuc(ja, ["GROQ"])
    assert not pr._kvote_iscrpljene(ja, ["GROQ"])
    kq.set_cooldown_external(5000, "dnevno")
    assert pr._kvote_iscrpljene(ja, ["GROQ"])


def test_router_cekanje_staje_na_stop():
    ja = SimpleNamespace(shared_controls={"stop": True})
    assert asyncio.run(pr._cekaj_stop(ja, 60)) is True
    ja.shared_controls["stop"] = False
    assert asyncio.run(pr._cekaj_stop(ja, 0)) is False


@pytest.mark.parametrize("razlog,sek", [
    ("min_gap (1.0s < 5.0s)", 4.3),
    ("cooldown 200s (x)", 60.0),
    ("cooldown 0s (x)", 1.0),
    ("tpm_gate cekaj 30s", 31.0),
    ("nepoznato", None),
])
def test_cekanje_za_razlog(razlog, sek):
    got = rl._cekanje_za_razlog(razlog)
    assert got is None if sek is None else got == pytest.approx(sek)


def test_backoff_se_ne_skracuje(qt):
    rl.register_provider_backoff("groq", 100)
    prvi = rl._PROVIDER_COOLDOWN_UNTIL["GROQ"]
    rl.register_provider_backoff("groq", 5)
    rl.register_provider_backoff("groq", "krivo")
    assert rl._PROVIDER_COOLDOWN_UNTIL["GROQ"] == prvi


@pytest.mark.parametrize("tijelo,klasa", [
    ("InputTokensPerModelPerMinute", "429-TPM"),
    ("RequestsPerDay", "429-RPD"),
    ("RequestsPerMinute", "429-RPM"),
    (None, "429"),
])
def test_klasa_429(tijelo, klasa):
    assert hc._f12_klasa_429(tijelo) == klasa


def test_preopterecen_model(monkeypatch):
    monkeypatch.setattr(hc, "_F14_MODEL_503", {})
    assert not hc._f14_preopterecen("m")
    hc._f14_oznaci_503("m", 60)
    assert hc._f14_preopterecen("m")
