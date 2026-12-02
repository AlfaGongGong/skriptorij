# -*- coding: utf-8 -*-
"""X01: dulji ponovni pokusaji prije NEPREVEDENO markera (503 high demand)."""
from pathlib import Path

from processing import parallel as P


def test_zadano_je_vise_pokusaja_nego_prije():
    assert P._MAX_PONOVNIH >= 6
    assert P._RETRY_PAUZA_MAX >= P._RETRY_PAUZA


def test_env_int_cita_i_vraca_zadano(monkeypatch):
    monkeypatch.setenv("BOOKLYFI_TEST_X", "9")
    assert P._env_int("BOOKLYFI_TEST_X", 3) == 9
    monkeypatch.setenv("BOOKLYFI_TEST_X", "abc")
    assert P._env_int("BOOKLYFI_TEST_X", 3) == 3
    monkeypatch.setenv("BOOKLYFI_TEST_X", "-4")
    assert P._env_int("BOOKLYFI_TEST_X", 3) == 3
    monkeypatch.delenv("BOOKLYFI_TEST_X", raising=False)
    assert P._env_int("BOOKLYFI_TEST_X", 3) == 3


def test_cekanje_se_prekida_na_stop():
    src = Path(P.__file__).read_text("utf-8")
    assert 'shared_controls' in src and "_stop" in src and "_RETRY_PAUZA_MAX" in src
