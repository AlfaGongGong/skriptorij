"""Zajednicka priprema testova: bez mreze i main.py uvezen prije prvog zahtjeva."""
import os
import socket
import tempfile

import pytest

# main.py dodaje rutu na app; mora se uvesti prije nego neki test posalje prvi zahtjev
# (inace Flask baca "setup method 'route' can no longer be called"). Uvoz postavlja
# i varijable okoline, pa se one vracaju na staro.
if not os.environ.get("BOOKLYFI_LOG_DIR"):
    os.environ["BOOKLYFI_LOG_DIR"] = tempfile.mkdtemp(prefix="booklyfi_testlog_")
_okolina = dict(os.environ)
import main  # noqa: E402, F401

os.environ.clear()
os.environ.update(_okolina)

_LOKALNO = ("127.", "localhost", "::1", "0.0.0.0")


@pytest.fixture(autouse=True)
def _bez_mreze_u_testovima(monkeypatch):
    """Test ne smije ovisiti o internetu ni trositi stvarne kljuceve."""
    stari_info, stari_connect = socket.getaddrinfo, socket.socket.connect

    def _info(host, *a, **k):
        if host and not str(host).startswith(_LOKALNO):
            raise OSError(f"mreza je u testovima iskljucena ({host})")
        return stari_info(host, *a, **k)

    def _connect(self, adresa):
        if isinstance(adresa, tuple) and not str(adresa[0]).startswith(_LOKALNO):
            raise OSError(f"mreza je u testovima iskljucena ({adresa[0]})")
        return stari_connect(self, adresa)

    # stari testovi provjeravaju put s AI ocjenom
    monkeypatch.setenv("BOOKLYFI_AI_OCJENA", "1")
    monkeypatch.setattr(socket, "getaddrinfo", _info)
    monkeypatch.setattr(socket.socket, "connect", _connect)
    for ime in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(ime, raising=False)
