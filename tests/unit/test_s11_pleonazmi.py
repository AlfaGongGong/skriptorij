# -*- coding: utf-8 -*-
import re

from core.kalkovi.pleonazmi import PLEONAZMI


def _pl(t):
    for pat, rep in PLEONAZMI:
        t = re.sub(pat, rep, t, flags=re.IGNORECASE)
    return t


def test_spusti_dolje_pistolj_ostaje():
    assert _pl("spusti dolje pištolj!") == "spusti dolje pištolj!"
    assert "spusti se" not in _pl("Spusti dolje pištolj!").lower()


def test_pravi_pleonazam_se_i_dalje_uklanja():
    assert _pl("htio je popeti se gore") == "htio je popeti se"
    assert _pl("on se vratio se natrag") == "on se vratio se"
