# -*- coding: utf-8 -*-
import re

from core.kalkovi.ekavizmi import EKAVIZMI


def _ek(t):
    for pat, rep, _ in EKAVIZMI:
        t = re.sub(pat, rep, t, flags=re.IGNORECASE)
    return t


def test_riječi_koje_nisu_ekavizmi_ostaju():
    assert _ek("Novi CEO je stigao") == "Novi CEO je stigao"
    assert _ek("Pogledao je video na telefonu") == "Pogledao je video na telefonu"
    assert _ek("Vera je ušla u sobu") == "Vera je ušla u sobu"
    assert _ek("Upalio je svetlo") == "Upalio je svetlo"
    assert _ek("Svetla grada") == "Svetla grada"


def test_cesti_ekavizmi_se_ispravljaju():
    assert _ek("želeo je da vidi") == "želio je da vidi"
    assert _ek("razumeo je svet") == "razumio je svijet"
    assert _ek("hteo je videti more") == "htio je vidjeti more"
    assert _ek("lepa reka i beli sneg") == "lijepa rijeka i bijeli snijeg"
    assert _ek("mleko i telo i zvezda") == "mlijeko i tijelo i zvijezda"


def test_obican_ekavizam_i_dalje_radi():
    assert _ek("sedeo je ovde") == "sjedio je ovdje"
