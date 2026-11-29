import json
from pathlib import Path

from core import engine as E


def _mk(base, ime, chk=True, html=True):
    d = base / ("_skr_" + ime)
    (d / "checkpoints").mkdir(parents=True)
    (d / "text").mkdir()
    if chk:
        (d / "checkpoints" / "a_blok_0.chk").write_text("x")
    if html:
        (d / "text" / "a.xhtml").write_text("<p>x</p>")
    return d


def test_tudi_folder_istog_autora(tmp_path):
    _mk(tmp_path, "Joe_Abercrombie_The_Blade_Itself")
    assert E._f10_skr_po_imenu("Joe_Abercrombie_The_Heroes", tmp_path) is None


def test_zamijenjen_redoslijed(tmp_path):
    d = _mk(tmp_path, "Carstvo_vampira_Dzej_Kristof")
    assert E._f10_skr_po_imenu("Dzej_Kristof_Carstvo_vampira", tmp_path) == d


def test_naslov_bez_autora(tmp_path):
    d = _mk(tmp_path, "The_Trouble_With_Peace")
    assert E._f10_skr_po_imenu("Joe_Abercrombie_The_Trouble_With_Peace", tmp_path) == d


def test_dva_kandidata_nijedan(tmp_path):
    _mk(tmp_path, "Carstvo_vampira_Dzej_Kristof")
    _mk(tmp_path, "Kristof_Dzej_Vampira_Carstvo")
    assert E._f10_skr_po_imenu("Dzej_Kristof_Carstvo_vampira", tmp_path) is None


def test_bez_chk_nije_kandidat(tmp_path):
    _mk(tmp_path, "Carstvo_vampira_Dzej_Kristof", chk=False)
    assert E._f10_skr_po_imenu("Dzej_Kristof_Carstvo_vampira", tmp_path) is None


def _eng(path):
    e = object.__new__(E.SkriptorijAllInOne)
    e.book_path = Path(path)
    e.clean_book_name = "Dej_Kristof_Carstvo_vampira"
    return e


def test_kanon_ids_prvi_je_clean():
    ids = E._f10_kanon_ids("/x/PREVEDENO_Džej_Kristof_Carstvo_vampira_STYLED.epub", "Dej_Kristof_Carstvo_vampira")
    assert ids[0] == "Dej_Kristof_Carstvo_vampira"
    assert "Džej_Kristof_Carstvo_vampira" in ids
    assert len(set(ids)) == len(ids)


def test_kanon_ids_bez_clean_imena():
    assert E._f10_kanon_ids("/x/book.epub")[0] == "book"


def test_kanon_cita_novo_i_staro_ime(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "_kanon_dir_cfg", lambda: str(tmp_path))
    monkeypatch.setattr(E, "_kanon_zrcalo_cfg", lambda: str(tmp_path / "zrcalo"))
    kanon = {"termini": {"Katherine": {"hr": "Katarina", "kategorija": "lik", "potvrdjeno": True}}}
    e = _eng(tmp_path / "Džej_Kristof_Carstvo_vampira.epub")
    assert e._ucitaj_kanon_glosar() == ""
    staro = tmp_path / "Džej_Kristof_Carstvo_vampira.json"
    staro.write_text(json.dumps(kanon), encoding="utf-8")
    assert "Katherine -> Katarina" in e._ucitaj_kanon_glosar()
    staro.unlink()
    (tmp_path / "Dej_Kristof_Carstvo_vampira.json").write_text(json.dumps(kanon), encoding="utf-8")
    assert "Katherine -> Katarina" in e._ucitaj_kanon_glosar()
