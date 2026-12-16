import threading
import types

from api_fleet import FleetManager
from config.ai_config import get_min_gap, get_rpm_safe, get_tpm_safe
from config.model_roles import pick_model_for_role


def test_limiti():
    assert get_min_gap("GEMINI") == 5.0
    assert get_rpm_safe("GEMINI") == 12
    assert get_tpm_safe("GROQ") == 6400


def test_nepoznata_latencija_ne_gasi_pravila():
    modeli = [{"model": "a-full", "rpd": 20}, {"model": "b-lite", "rpd": 500}]
    assert pick_model_for_role("PREVODILAC", modeli) == "b-lite"


def test_brojac_kljuceva_za_prijevod():
    def k(ime):
        return types.SimpleNamespace(key=ime, available=True)

    flota = types.SimpleNamespace(
        lock=threading.Lock(),
        fleet={"GEMINI": [k("a"), k("b")], "GEMMA": [k("a"), k("b")], "GROQ": [k("g")]},
    )
    assert FleetManager.get_translation_key_count(flota) == 2
