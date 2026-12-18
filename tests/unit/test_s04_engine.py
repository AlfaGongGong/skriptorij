import asyncio
import json
from types import SimpleNamespace

import core.engine as E

K = E.SkriptorijAllInOne


def _ns(tmp_path, ime="Knjiga"):
    poruke = []
    ns = SimpleNamespace(
        book_path=tmp_path / (ime + ".epub"),
        clean_book_name=ime,
        checkpoint_dir=tmp_path / "chk",
        _chapter_summaries={},
        _chapter_order=[],
        poruke=poruke,
    )
    ns.checkpoint_dir.mkdir()
    ns.log = lambda msg, ltype="info", en_text="": poruke.append((ltype, msg))
    ns._upozori = lambda poruka, greska=None: K._upozori(ns, poruka, greska)
    return ns


def _ima_upozorenje(ns):
    return any(lt == "warning" for lt, _ in ns.poruke)


def test_upozori_ne_baca_ni_kad_log_pada(tmp_path):
    ns = _ns(tmp_path)

    def pokvaren(*a, **k):
        raise RuntimeError("log pao")

    ns.log = pokvaren
    K._upozori(ns, "proba", ValueError("x"))


def test_pokvaren_kanon_je_vidljiv(tmp_path, monkeypatch):
    kd = tmp_path / "kanon"
    kd.mkdir()
    monkeypatch.setattr(E, "_kanon_dir_cfg", lambda: kd)
    monkeypatch.setattr(E, "_kanon_zrcalo_cfg", lambda: tmp_path / "zrcalo")
    (kd / "Knjiga.json").write_text("{pokvareno", encoding="utf-8")
    ns = _ns(tmp_path)
    assert K._ucitaj_kanon_glosar(ns) == ""
    assert _ima_upozorenje(ns)


def test_ispravan_kanon_daje_linije(tmp_path, monkeypatch):
    kd = tmp_path / "kanon"
    kd.mkdir()
    monkeypatch.setattr(E, "_kanon_dir_cfg", lambda: kd)
    monkeypatch.setattr(E, "_kanon_zrcalo_cfg", lambda: tmp_path / "zrcalo")
    (kd / "Knjiga.json").write_text(
        json.dumps({"termini": {"Aria": {"hr": "Arija", "kategorija": "lik", "potvrdjeno": True}}}),
        encoding="utf-8",
    )
    ns = _ns(tmp_path)
    assert "Aria -> Arija" in K._ucitaj_kanon_glosar(ns)
    assert not _ima_upozorenje(ns)


def test_sazeci_se_ucitaju(tmp_path):
    ns = _ns(tmp_path)
    (ns.checkpoint_dir / "chapter_summaries.json").write_text(
        json.dumps({"summaries": {"a.html": "Prva."}, "order": ["a.html"]}), encoding="utf-8"
    )
    K._load_chapter_summaries(ns)
    assert ns._chapter_summaries == {"a.html": "Prva."}
    assert ns._chapter_order == ["a.html"]


def test_pokvaren_sazetak_ostavlja_prazno_i_javlja(tmp_path):
    ns = _ns(tmp_path)
    (ns.checkpoint_dir / "chapter_summaries.json").write_text("[1, 2", encoding="utf-8")
    K._load_chapter_summaries(ns)
    assert ns._chapter_summaries == {}
    assert _ima_upozorenje(ns)


def test_pogresan_tip_sazetaka_se_ne_prihvaca(tmp_path):
    ns = _ns(tmp_path)
    (ns.checkpoint_dir / "chapter_summaries.json").write_text(
        json.dumps({"summaries": ["x"], "order": "y"}), encoding="utf-8"
    )
    K._load_chapter_summaries(ns)
    assert ns._chapter_summaries == {}
    assert ns._chapter_order == []


def test_omot_glosara_javlja_gresku(tmp_path, monkeypatch):
    async def pada(*a, **k):
        raise RuntimeError("glosar pao")

    monkeypatch.setattr("analysis.book_context._inkrementalna_analiza_glosara", pada)
    ns = _ns(tmp_path)
    asyncio.run(K._inkrementalna_analiza_glosara(ns, "tekst", "a.html"))
    assert _ima_upozorenje(ns)


def test_omot_sazetka_javlja_gresku(tmp_path, monkeypatch):
    async def pada(*a, **k):
        raise RuntimeError("sazetak pao")

    monkeypatch.setattr("analysis.book_context._generiraj_chapter_summary", pada)
    ns = _ns(tmp_path)
    asyncio.run(K._generiraj_chapter_summary(ns, "a.html", "tekst"))
    assert _ima_upozorenje(ns)
