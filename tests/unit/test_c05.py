"""C05: kratki blokovi i prazna pravila."""
from core.kalkovi.engine import KalkoviEngine
from core.kalkovi.kalkovi_da import KALKOVI
from core.metrics import classify_metrics


def test_kratak_blok_nije_odrezan():
    assert classify_metrics({"reci_ukupno": 10}) == "KRATKO"
    assert classify_metrics({"reci_ukupno": 0}) == "TRUNCATED"


def test_nema_pravila_koja_ne_mijenjaju_nista():
    assert not any(p == r"\b" + z + r"\b" for p, z in KALKOVI)


def test_ostala_pravila_rade():
    out, n = KalkoviEngine(KALKOVI).primijeni("S obzirom da kasni, idemo.")
    assert out.startswith("Budući da") and n == 1
