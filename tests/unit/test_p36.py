import pytest

from core.kalkovi import rod_detektor as r


@pytest.mark.parametrize("tekst", [
    "Ono što sam vidio je Marija.",
    "Zadnje što si rekao je Marija.",
    "Kad sam došao je Marija spavala.",
    "Ono što sam jučer vidio je Marija.",
])
def test_glagol_uz_sam_ostaje(monkeypatch, tekst):
    monkeypatch.setattr(r, "_zapisi_rod_gresku", lambda *a: None)
    assert r._koriguj_chunk(tekst, {"Marija": "Ž"}, "x") == (tekst, 0)


@pytest.mark.parametrize("tekst", ["Rekao je Marija.", "Došao sam, a onda rekao je Marija."])
def test_obicna_korekcija_radi(monkeypatch, tekst):
    monkeypatch.setattr(r, "_zapisi_rod_gresku", lambda *a: None)
    assert "ekla je Marija" in r._koriguj_chunk(tekst, {"Marija": "Ž"}, "x")[0]
