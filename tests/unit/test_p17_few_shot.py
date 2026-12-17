import pytest

from core import few_shot_global as fs

EN1 = "He walked slowly through the empty streets of the city at night."
BS1 = "Hodao je polako kroz prazne ulice grada u noci."
EN2 = "Logen looked at the sword for a long time in the dark room."
BS2 = "Dugo je gledao Logena u mracnoj sobi pored maca."


@pytest.fixture
def baza(tmp_path, monkeypatch):
    monkeypatch.setattr(fs, "FEW_SHOT_PATH", tmp_path / "fs.json")
    monkeypatch.setattr(fs, "_aktualni_zabranjeni", lambda: fs._regex_iz_oblika(set()))
    return fs


def test_prazan_popis_zabranjenih_ne_odbija_nista():
    assert fs._regex_iz_oblika(set()).search("bilo koji tekst") is None
    assert fs._regex_iz_oblika({"Foo"}).search("rekao je Foo.") is not None
    assert fs._regex_iz_oblika({"Foo"}).search("rekao je Foom") is None  # R10a-16: cijela rijec


def test_vlastita_imena():
    assert fs._vlastita_imena(BS1) == set()
    assert fs._vlastita_imena(BS2) == {"Logena"}


def test_tuda_knjiga_samo_bez_imena(baza):
    fs.dodaj_odlican_prevod(EN1, BS1, 9.5, "naracija", "A")
    fs.dodaj_odlican_prevod(EN2, BS2, 9.5, "naracija", "A")
    assert len(fs.load_shots()) == 2
    iz_b = [s["bs"] for s in fs.pronadji_slicne(EN2, "naracija", 3, "B")]
    assert BS2 not in iz_b
    iz_a = [s["bs"] for s in fs.pronadji_slicne(EN2, "naracija", 3, "A")]
    assert BS2 in iz_a
    assert BS1 in [s["bs"] for s in fs.pronadji_slicne(EN1, "naracija", 3, "B")]


def test_kontaminirani_ne_ulaze(baza):
    fs.dodaj_odlican_prevod(EN1, "{„korektura: nesto", 9.5, "naracija", "A")
    fs.dodaj_odlican_prevod(EN1, "[[NEPREVEDENO: chunk 3]]", 9.5, "naracija", "A")
    assert fs.load_shots() == []


def test_ogranicenje_po_knjizi(baza, monkeypatch):
    monkeypatch.setattr(fs, "MAX_PO_KNJIZI", 1)
    fs.dodaj_odlican_prevod(EN1, BS1, 9.5, "naracija", "A")
    fs.dodaj_odlican_prevod(EN2, BS2, 9.5, "naracija", "A")
    fs.dodaj_odlican_prevod(EN2, BS2, 9.5, "naracija", "B")
    assert sorted(s.get("knjiga") for s in fs.load_shots()) == ["A", "B"]


def test_predmemorija_prati_promjene(baza):
    assert fs.load_shots() == []
    fs.dodaj_odlican_prevod(EN1, BS1, 9.5, "naracija", "A")
    assert len(fs.load_shots()) == 1
    fs.dodaj_odlican_prevod(EN2, BS2, 9.5, "naracija", "A")
    assert len(fs.load_shots()) == 2
    assert fs.broj_primjera() == 2
