"""C06: seoba funkcije i predmemorija odluka."""
from pathlib import Path

from core import odluke, popravak_kapija
from core.text_utils import _je_prekinut_tekst


def test_prekinut_tekst_u_jezgri():
    assert _je_prekinut_tekst("Kraj.", "Kra")
    assert not _je_prekinut_tekst("Kraj.", "Kraj.")
    assert "processing.pipeline import" not in Path(popravak_kapija.__file__).read_text("utf-8")


def test_datoteka_se_cita_samo_kad_se_promijeni(tmp_path, monkeypatch):
    monkeypatch.setattr(odluke, "PUTANJA", tmp_path / "o.jsonl")
    brojac = []
    pravi = odluke._parsiraj
    monkeypatch.setattr(odluke, "_parsiraj", lambda: brojac.append(1) or pravi())
    odluke.zabiljezi("K", "b", "a", "b", "t", "ostavi")
    assert odluke.je_odbacen("a", "b") and odluke.je_odbacen("a", "b")
    assert len(brojac) == 1
    odluke.zabiljezi("K", "b", "c", "d", "t", "ostavi")
    assert odluke.je_odbacen("c", "d") and len(brojac) == 2


def test_nepoznata_odluka_ne_rusi_statistiku(tmp_path, monkeypatch):
    monkeypatch.setattr(odluke, "PUTANJA", tmp_path / "o.jsonl")
    odluke.PUTANJA.write_text('{"knjiga": "K", "kljuc": "x", "odluka": "cudno"}\n', "utf-8")
    assert odluke.statistika() == {}
