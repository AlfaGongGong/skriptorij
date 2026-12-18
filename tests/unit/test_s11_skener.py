# -*- coding: utf-8 -*-
from core.kalkovi.morfologija_blacklist import HALUCIRANI_OBLICI, skeniraj_halucinacije


def test_obicni_imperfekt_nije_halucinacija():
    t = "davao prodavao skrivao otkrivao pozivao predavao pokrivao smijao bojao stajao pazio"
    assert skeniraj_halucinacije(t) == []


def test_pravi_haluciran_oblik_se_hvata_jednom():
    oblik = sorted(HALUCIRANI_OBLICI)[0]
    nalazi = skeniraj_halucinacije("On je " + oblik + " tamo.")
    assert len(nalazi) == 1
