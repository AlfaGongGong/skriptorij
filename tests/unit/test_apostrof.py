"""Citanje odgovora modela ne smije pretvoriti apostrof u navodnik."""
from core.text_utils import _smart_extract


def test_rezervno_citanje_cuva_apostrof_i_navodnike():
    raw = '{"finalno_polirano": "<p>Rekao je \u201ene", that\u2019s it.</p>"}'
    assert _smart_extract(raw) == '<p>Rekao je \u201ene", that\u2019s it.</p>'


def test_tipografski_omotac_cuva_apostrof():
    raw = '{\u201ekorektura": "<p>It\u2019s fine.</p>"}'
    assert _smart_extract(raw) == "<p>It\u2019s fine.</p>"
