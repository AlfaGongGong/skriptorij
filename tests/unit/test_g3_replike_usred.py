# -*- coding: utf-8 -*-
"""G3: govor usred EN odlomka u HR smije ici u novi red s crticom."""
from core.strukturna_kapija import provjeri

EN = (
    "<p>Bast looked up. \u201cReshi?\u201d</p><p>\u201cYes,\u201d he said.</p>"
    "<p>Kote shrugged. \u201cGo.\u201d He waited. \u201cNow.\u201d</p>"
    "<p>\u201cNo.\u201d</p><p>The room was quiet.</p>"
)
HR = (
    "<p>Bast podigne pogled.</p><p>\u2014 Reshi?</p><p>\u2014 Da \u2014 rekao je.</p>"
    "<p>Kote slegne ramenima.</p><p>\u2014 Idi.</p><p>\u2014 Sada.</p>"
    "<p>\u2014 Ne.</p><p>U sobi je bilo tiho.</p>"
)


def test_replike_iz_sredine_odlomka_prolaze():
    assert not [x for x in provjeri(EN, HR) if x.startswith("replike")]


def test_izmisljene_replike_i_dalje_padaju():
    en = "<p>Day came.</p><p>Men arrived.</p><p>Rain fell.</p>"
    hr = "<p>\u2014 Dan.</p><p>\u2014 Ljudi.</p><p>\u2014 Kisa.</p>"
    assert any(x.startswith("replike") for x in provjeri(en, hr))
