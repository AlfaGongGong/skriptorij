"""C04: sitne ispravke jezicnih pravila."""
import core.glosar_ekstrakcija as ge
from core.kalkovi.dijalog import DIJALOG_KALKOVI
from core.kalkovi.engine import KalkoviEngine
from core.kalkovi.morfologija_blacklist import HALUCIRANI_OBLICI, skeniraj_halucinacije
from core.kalkovi.pleonazmi import PLEONAZMI


def test_docstring_je_modulski():
    assert ge.__doc__ and ge.__doc__.startswith("core/glosar_ekstrakcija.py")


def test_nema_pravila_dobro():
    assert not any("Dobro" in p for p, _ in DIJALOG_KALKOVI)


def test_sijedio_ostaje():
    assert "sijedio" not in HALUCIRANI_OBLICI
    assert skeniraj_halucinacije("Djed je brzo sijedio.") == []


def test_nastavlja_dalje_i_dalje_radi():
    out, _ = KalkoviEngine(PLEONAZMI).primijeni("On nastavlja dalje s poslom.")
    assert out == "On nastavlja s poslom."
