import asyncio
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class _Kljuc:
    def __init__(self, key):
        self.key = key


class _Fleet:
    def __init__(self, ima=False):
        self.fleet = {"GEMINI": [_Kljuc("k1"), _Kljuc("k2")]}
        self._ima = ima

    def has_available_key(self, p):
        return self._ima


class _Lazni:
    def __init__(self, ima=False, stop=False):
        self.fleet = _Fleet(ima)
        self.shared_controls = {"stop": stop}


def _kvota(monkeypatch, odgovor):
    import network.quota_tracker as qt
    monkeypatch.setattr(qt.quota_tracker, "is_key_available", lambda p, k: odgovor)


def test_dnevna_kvota_iscrpljena(monkeypatch):
    from network.provider_router import _kvote_iscrpljene
    _kvota(monkeypatch, (False, "cooldown 20000.0s"))
    assert _kvote_iscrpljene(_Lazni(), ["GEMINI"]) is True


def test_kratki_cooldown_nije_dnevna_kvota(monkeypatch):
    from network.provider_router import _kvote_iscrpljene
    _kvota(monkeypatch, (False, "cooldown 30.0s"))
    assert _kvote_iscrpljene(_Lazni(), ["GEMINI"]) is False


def test_slobodan_kljuc_nije_iscrpljeno(monkeypatch):
    from network.provider_router import _kvote_iscrpljene
    _kvota(monkeypatch, (False, "cooldown 20000.0s"))
    assert _kvote_iscrpljene(_Lazni(ima=True), ["GEMINI"]) is False
    _kvota(monkeypatch, (True, ""))
    assert _kvote_iscrpljene(_Lazni(), ["GEMINI"]) is False


def test_neprepoznat_razlog_ostaje_staro_ponasanje(monkeypatch):
    from network.provider_router import _kvote_iscrpljene
    _kvota(monkeypatch, (False, "nepoznato"))
    assert _kvote_iscrpljene(_Lazni(), ["GEMINI"]) is False


def test_ima_slobodan_kljuc(monkeypatch):
    from network.provider_router import _ima_slobodan_kljuc
    _kvota(monkeypatch, (True, ""))
    assert _ima_slobodan_kljuc(_Lazni(), ["GEMINI"]) is True
    _kvota(monkeypatch, (False, "cooldown 20s"))
    assert _ima_slobodan_kljuc(_Lazni(), ["GEMINI"]) is False


def test_cekaj_stop_prekida_i_prolazi():
    from network.provider_router import _cekaj_stop
    assert asyncio.run(_cekaj_stop(_Lazni(stop=True), 30.0)) is True
    assert asyncio.run(_cekaj_stop(_Lazni(stop=False), 0.05)) is False


def test_izvor_router():
    src = (ROOT / "network/provider_router.py").read_text("utf-8")
    assert src.count("except ContentFilterError as cfe2") == 2
    assert "await asyncio.sleep(wait_s)" not in src
    assert "await asyncio.sleep(30.0)" not in src
    assert "await asyncio.sleep(60.0)" not in src
    assert "raise RuntimeError(\"nema slobodnog GEMINI kljuca\")" in src
