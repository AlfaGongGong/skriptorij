"""T02: retro lektura, cistac blokova i normalizator dijaloga (testovi ponasanja)."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import config.settings as settings
from processing import retro
from processing.workers import _normalizuj_dijalog_pipeline
from utils import checkpoint_cleaner as cc

_DOBAR = "<p>Ana je cijelo jutro sjedila kraj prozora i gledala kako kiša pada na stari grad.</p>"


def test_finalni_i_medukorak():
    assert retro._je_finalni_chk(Path("c.html_blok_0.chk"))
    assert not retro._je_finalni_chk(Path("c.html_blok_0.prevod.chk"))
    assert not retro._je_finalni_chk(Path("c.html_blok_0.lektura.chk"))


def test_jedan_blok_jedan_fajl():
    ulaz = [Path("a_blok_0.prevod.chk"), Path("a_blok_0.chk"), Path("a_blok_1.prevod.chk")]
    assert [p.name for p in retro._jedinstveni_chk(ulaz)] == ["a_blok_0.chk", "a_blok_1.prevod.chk"]


def test_prazan_ili_skracen_tekst_ne_gazi_stari():
    assert not retro._novi_tekst_je_siguran(_DOBAR, "")
    assert not retro._novi_tekst_je_siguran(_DOBAR, "<p>Ana.</p>")
    assert retro._novi_tekst_je_siguran(_DOBAR, _DOBAR)


def test_html_za_prompt_cuva_odlomak_i_naglasak():
    izlaz = retro._inline_html_za_prompt(
        '<p style="x" class="a"><a href="#n">Ivan</a> <em>ide</em></p>', "rezerva")
    assert "<em>ide</em>" in izlaz and "Ivan" in izlaz and 'class="a"' in izlaz
    assert "<a" not in izlaz and "style" not in izlaz


def test_rod_iz_glosara():
    glosar = {"Ana": {"rod": "Ž"}, "Grad": {"rod": "?"}, "X": "tekst"}
    motor = SimpleNamespace(book_context=SimpleNamespace(_glosar=glosar))
    assert retro._izvuci_glosar_rod(motor) == {"Ana": "Ž"}


def test_popis_za_reviziju(tmp_path):
    (tmp_path / "c_blok_0.chk").write_text(_DOBAR, "utf-8")
    (tmp_path / "c_blok_1.chk").write_text("<p>Da.</p>", "utf-8")
    (tmp_path / "c_blok_2.chk").write_text(_DOBAR, "utf-8")
    (tmp_path / "quality_scores.json").write_text(json.dumps({"c_blok_2": 3.0}), "utf-8")
    (tmp_path / "human_review.json").write_text(
        json.dumps([{"stem": "stari_blok", "reason": "G6"}]), "utf-8")
    motor = SimpleNamespace(
        checkpoint_dir=tmp_path,
        log=lambda *a, **k: None,
        _atomic_write=lambda p, s: Path(p).write_text(s, "utf-8"),
    )
    popis = {x["stem"]: x for x in asyncio.run(retro.mark_for_review(motor))}
    assert set(popis) == {"stari_blok", "c_blok_1", "c_blok_2"}
    assert "Prekratak" in popis["c_blok_1"]["reason"]
    assert popis["c_blok_2"]["severity"] == "score"


def test_json_omotac():
    assert cc._ocisti_json_wrapper('{"finalno_polirano": "<p>Ana</p>"}') == "<p>Ana</p>"
    assert cc._ocisti_json_wrapper('{"tekst": "<p class="x">Ana</p>"}') == '<p class="x">Ana</p>'
    assert cc._ocisti_json_wrapper(_DOBAR) == _DOBAR


def test_placeholder():
    assert cc._je_placeholder("")
    assert cc._je_placeholder("<p>[[NEPREVEDENO: greska]]</p>")
    assert cc._je_placeholder('{"tekst": "prekinuto')
    assert not cc._je_placeholder("<p>II</p>")
    assert not cc._je_placeholder(_DOBAR)


def test_ciscenje_mape(tmp_path):
    (tmp_path / "a.chk").write_text(json.dumps({"tekst": _DOBAR}, ensure_ascii=False), "utf-8")
    (tmp_path / "b.chk").write_text("<p>[[NEPREVEDENO]]</p>", "utf-8")
    (tmp_path / "c.chk").write_text(_DOBAR, "utf-8")
    assert cc._no_cisti_chk_fajlove(tmp_path) == 2
    assert (tmp_path / "a.chk").read_text("utf-8") == _DOBAR
    assert not (tmp_path / "b.chk").exists()
    assert len(list((tmp_path / "odbaceno").iterdir())) == 1
    assert (tmp_path / "c.chk").read_text("utf-8") == _DOBAR


def test_reset_ne_brise_tudu_knjigu(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "CHECKPOINT_BASE_DIR", tmp_path)
    tuda = tmp_path / "_skr_The_Wheel_of_Time"
    tuda.mkdir()
    for ime in ("The_Wheel_of_Osheim", "Књига", ""):
        assert cc.full_reset(ime)["obrisano_dir"] is None
    assert tuda.is_dir()
    assert cc.full_reset("The_Wheel_of_Time")["ok"]
    assert not tuda.exists()


def test_dijalog_ne_gubi_tekst_i_oznake():
    html = '<p>"<em>Ne</em>," rekla je Ana.</p><p>Gledao je film „Titanic“ sinoć.</p>'
    novi, promjena, _ = _normalizuj_dijalog_pipeline(html)
    assert promjena > 0
    assert "<em>Ne</em>" in novi and "rekla je Ana." in novi and "Titanic" in novi
    assert '"<em>' not in novi
    drugi, opet, _ = _normalizuj_dijalog_pipeline(novi)
    assert opet == 0 and drugi == novi
