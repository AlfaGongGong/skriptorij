# -*- coding: utf-8 -*-
from core.kalkovi.dinamicki_lista import DINAMICKI_KALKOVI


def _parovi():
    return [(str(u[0]), str(u[1])) for u in DINAMICKI_KALKOVI if isinstance(u, (list, tuple)) and len(u) >= 2]


def test_nema_pravila_koja_kvare_rod():
    p = _parovi()
    assert ("porodično", "obiteljski") not in p
    assert ("porodični", "obiteljski") not in p


def test_nema_pravila_koje_kvari_veznik():
    assert ("mislim da je bolje da", "mislim da je bolje") not in _parovi()


def test_nema_identicnih_zamjena():
    assert [x for x in _parovi() if x[0] == x[1]] == []


def test_ostala_pravila_i_dalje_postoje():
    p = _parovi()
    assert ("porodica", "obitelj") in p and ("deca", "djeca") in p
