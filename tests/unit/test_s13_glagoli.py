# -*- coding: utf-8 -*-
from core.kalkovi import glagoli_mapa as gm
from core.kalkovi.da_konjugator import konjuguj


def test_nema_izmisljenih_oblika_ni_duplikata():
    sve = [o for p in gm.GLAGOLI_PARADIGME for o in p]
    assert "htjednem" not in sve and "reku" not in sve
    assert len(set(gm.GLAGOLI_PARADIGME)) == len(gm.GLAGOLI_PARADIGME)


def test_cestica_da_nije_glagol():
    assert gm.dobij_glagol("da") is None


def test_znati_nije_modal():
    for o in ("znam", "znaš", "zna", "znamo", "znate", "znaju"):
        assert gm.dobij_modal_lica(o) == set()


def test_mogu_ima_dva_lica():
    assert {"1sg", "3pl"} <= gm.dobij_modal_lica("mogu")


def test_konjugator_trece_lice_mnozine():
    assert konjuguj("Oni mogu da rade.") == ("Oni mogu raditi.", 1)


def test_konjugator_znam_da_ostaje():
    assert konjuguj("Znam da radim.") == ("Znam da radim.", 0)


def test_konjugator_staro_ponasanje_ostaje():
    assert konjuguj("Želim da radim") == ("Želim raditi", 1)
    assert konjuguj("Mogu da radim") == ("Mogu raditi", 1)
    assert konjuguj("Želiš da radim") == ("Želiš da radim", 0)
    assert konjuguj("Želimo da idu") == ("Želimo da idu", 0)
