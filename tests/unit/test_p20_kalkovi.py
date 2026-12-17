import json

from core import kalkovi
from core.kalkovi.engine import kalkovi_engine
from processing import pipeline


class S:
    morfo_validator = None

    def __init__(self, book_path):
        self.book_path = book_path

    def log(self, *a, **k):
        pass


def test_pipeline_stiti_imena_iz_kanona(tmp_path, monkeypatch):
    termini = {"Vera": {"hr": "Vera", "kategorija": "lik"}, "thing": {"hr": "stvar"}}
    (tmp_path / "knjiga.json").write_text(json.dumps({"termini": termini}), "utf-8")
    monkeypatch.setattr(pipeline, "_kanon_dir_cfg", lambda: str(tmp_path))
    monkeypatch.setattr(pipeline, "_get_karantena_detektor", lambda: None)
    monkeypatch.setattr(pipeline, "_get_rod_detektor", lambda: None)
    vidjeno = []

    def lazni(tekst, glosar=None, blok_id=""):
        vidjeno.append(glosar)
        return tekst, 0

    monkeypatch.setattr(kalkovi_engine, "primijeni", lazni)
    pipeline._primijeni_kalkove_i_validator(S("knjiga.epub"), "<p>Vera je došla.</p>", "f", 0)
    assert vidjeno == [{"Vera": "Vera"}]


def test_ime_iz_glosara_se_ne_mijenja():
    izlaz, _ = kalkovi_engine.primijeni("Ceo je došao.", glosar={"Ceo": "Ceo"})
    assert izlaz == "Ceo je došao."


def test_veliko_slovo_ostaje():
    izlaz, _ = kalkovi_engine.primijeni("Deca su otišla.")
    assert izlaz.startswith("Djeca")


def test_reload_ne_prazni_engine():
    n = kalkovi.reload_dinamicki_kalkove()
    assert n > 0 and n == kalkovi_engine.broj_patterna
