"""P29: raspakiranje, nacin i petlje (run.py)."""
import asyncio
import json
from types import SimpleNamespace

import run


def test_ocjena_broj():
    assert run._ocjena_broj(7) == 7.0
    assert run._ocjena_broj({"score": 6}) == 6.0
    assert run._ocjena_broj({"score": "x"}) == 0.0
    assert run._ocjena_broj(None, 10.0) == 10.0
    assert run._ocjena_broj({"score": None}, 10.0) == 10.0


def _engine_chk(tmp_path):
    logs = []
    return SimpleNamespace(
        checkpoint_dir=tmp_path,
        book_path=tmp_path / "b.epub",
        log=lambda m, t="info": logs.append(m),
    ), logs


def test_pametni_reset_podrzava_dict_ocjene(tmp_path):
    (tmp_path / "a.chk").write_text("x")
    (tmp_path / "b.chk").write_text("x")
    scores = {"a": {"score": 0.0}, "b": 10.0}
    (tmp_path / "quality_scores.json").write_text(json.dumps(scores))
    e, _ = _engine_chk(tmp_path)
    stats = {"quality_scores": dict(scores)}
    assert run._pametni_reset_cachea(e, scores, stats) == 1
    assert not (tmp_path / "a.chk").exists()
    assert (tmp_path / "b.chk").exists()
    assert json.loads((tmp_path / "quality_scores.json").read_text()) == {"b": 10.0}


def test_pametni_reset_prazan_json_kad_su_svi_losi(tmp_path):
    (tmp_path / "a.chk").write_text("x")
    scores = {"a": 0.0}
    (tmp_path / "quality_scores.json").write_text(json.dumps(scores))
    e, _ = _engine_chk(tmp_path)
    stats = {"quality_scores": dict(scores)}
    assert run._pametni_reset_cachea(e, scores, stats) == 1
    assert json.loads((tmp_path / "quality_scores.json").read_text()) == {}


def test_strategija_pad_detekcije_vraca_prevod(tmp_path):
    e, _ = _engine_chk(tmp_path)

    def pada(*a, **k):
        raise RuntimeError("kvar")

    e._detect_knjiga_mode = pada
    assert run._odredi_strategiju(e, [], {}) == "PREVOD"


def test_strategija_nevaljan_rezultat_vraca_prevod(tmp_path):
    e, _ = _engine_chk(tmp_path)
    e._detect_knjiga_mode = lambda *a, **k: None
    assert run._odredi_strategiju(e, [], {}) == "PREVOD"


def _engine_pog(radnik):
    logs = []

    async def glosar(t, n):
        return None

    return SimpleNamespace(
        log=lambda m, t="info": logs.append(m),
        process_single_file_worker=radnik,
        buildlive_epub=lambda: None,
        _chapters_processed=0,
        GLOSAR_UPDATE_INTERVAL=0,
        _inkrementalna_analiza_glosara=glosar,
    ), logs


def test_poglavlje_pad_ne_rusi_i_ne_broji(tmp_path):
    hf = tmp_path / "p.html"
    hf.write_text("tekst")

    async def pada(f):
        raise RuntimeError("kvar")

    e, logs = _engine_pog(pada)
    assert asyncio.run(run._obradi_poglavlje(e, hf, 1, 1)) is False
    assert e._chapters_processed == 0
    assert any("palo" in m for m in logs)


def test_poglavlje_uspjeh_broji_i_glosar_interval_nula(tmp_path):
    hf = tmp_path / "p.html"
    hf.write_text("tekst")

    async def radi(f):
        return None

    e, _ = _engine_pog(radi)
    assert asyncio.run(run._obradi_poglavlje(e, hf, 1, 1)) is True
    assert e._chapters_processed == 1


def test_javi_neuspjela_postavlja_gresku():
    logs = []
    e = SimpleNamespace(log=lambda m, t="info": logs.append(m))
    stats = {}
    run._javi_neuspjela(e, stats, ["a.html", "b.html"])
    assert stats["status"].startswith("GREŠKA")


def test_only_files_skup(monkeypatch):
    monkeypatch.setenv("BOOKLYFI_ONLY_FILES", " a.html, b.html ,")
    assert run._only_files_skup() == {"a.html", "b.html"}
    monkeypatch.delenv("BOOKLYFI_ONLY_FILES")
    assert run._only_files_skup() == set()
