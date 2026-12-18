"""P28: zavrsni koraci knjige i zastita od dvostruke stilizacije (run.py)."""
import json
import sys
import types
from types import SimpleNamespace

import run


def _lazni_manager(monkeypatch, klasa):
    modul = types.ModuleType("epub.manager")
    modul.EpubStylerManager = klasa
    monkeypatch.setitem(sys.modules, "epub.manager", modul)


class _Nikad:
    def __init__(self, *a, **k):
        raise AssertionError("ne smije se stilizirati")


def test_stiliziran_epub_se_ne_stilizira_ponovo(monkeypatch, tmp_path):
    _lazni_manager(monkeypatch, _Nikad)
    rez = run._auto_stilizuj(tmp_path / "Knjiga_PREVEDENO_STYLED.epub")
    assert rez["ok"] is True and rez["preskoceno"]


def test_nepostojeci_fajl_i_prazna_putanja(tmp_path):
    assert run._auto_stilizuj(tmp_path / "nema.epub")["ok"] is False
    assert run._auto_stilizuj("")["ok"] is False
    assert run._auto_stilizuj(None)["ok"] is False


def test_istodobna_stilizacija_se_preskace(monkeypatch, tmp_path):
    f = tmp_path / "a.epub"
    f.write_bytes(b"x")
    _lazni_manager(monkeypatch, _Nikad)
    kljuc = str(f.resolve())
    run._STIL_U_TOKU.add(kljuc)
    try:
        rez = run._auto_stilizuj(f)
    finally:
        run._STIL_U_TOKU.discard(kljuc)
    assert rez["ok"] is True and rez["preskoceno"]


def test_izuzetak_vraca_rjecnik_i_oslobada_kljuc(monkeypatch, tmp_path):
    f = tmp_path / "a.epub"
    f.write_bytes(b"x")

    class Pada:
        def __init__(self, *a, **k):
            pass

        def stilizuj(self):
            raise RuntimeError("kvar")

    _lazni_manager(monkeypatch, Pada)
    rez = run._auto_stilizuj(f)
    assert rez["ok"] is False and "kvar" in rez["error"]
    assert str(f.resolve()) not in run._STIL_U_TOKU


def test_uspjesna_stilizacija_oslobada_kljuc(monkeypatch, tmp_path):
    f = tmp_path / "a.epub"
    f.write_bytes(b"x")

    class Ok:
        def __init__(self, *a, **k):
            pass

        def stilizuj(self):
            return {"ok": True, "chapters": 3}

    _lazni_manager(monkeypatch, Ok)
    rez = run._auto_stilizuj(f)
    assert rez["ok"] is True
    assert str(f.resolve()) not in run._STIL_U_TOKU


def _engine(tmp_path, ncx=None, fin=None):
    logs = []
    stats = {}

    def _ok():
        return None

    e = SimpleNamespace(
        html_files=[],
        log=lambda m, t="info": logs.append(m),
        generate_ncx=ncx or _ok,
        finalize=fin or _ok,
        out_path=tmp_path / "o.epub",
        shared_stats=stats,
        checkpoint_dir=tmp_path,
        book_path=tmp_path / "b.epub",
        knjiga_mode="PREVOD",
        model_name="X",
    )
    return e, stats, logs


def _tisina(monkeypatch, pozivi):
    monkeypatch.setattr(run, "_obrada_karantene_kraj_knjige", lambda e: pozivi.append("karantena"))
    monkeypatch.setattr(run, "_qa_mjerac_kraj_knjige", lambda e: pozivi.append("qa"))
    monkeypatch.setattr(
        run, "_auto_stilizuj", lambda p, s=None: pozivi.append("stil") or {"ok": True}
    )


def test_pad_ncx_ne_prekida_ostale_korake(monkeypatch, tmp_path):
    def ncx():
        raise RuntimeError("ncx kvar")

    pozivi = []
    _tisina(monkeypatch, pozivi)
    e, stats, _ = _engine(tmp_path, ncx=ncx)
    greske = run._zavrsi_knjigu(e, stats, auto_retro=True)
    assert greske == ["ncx"]
    assert pozivi == ["karantena", "qa", "stil"]
    assert stats["status"].startswith("ZAVRŠENO (AUTO-RETRO)")
    assert stats["pct"] == 100
    ba = json.loads((tmp_path / "book_analysis.json").read_text("utf-8"))
    assert ba["knjiga_mode"] == "PREVOD"


def test_pad_finalize_preskace_stilizaciju(monkeypatch, tmp_path):
    def fin():
        raise RuntimeError("finalize kvar")

    pozivi = []
    _tisina(monkeypatch, pozivi)
    e, stats, _ = _engine(tmp_path, fin=fin)
    greske = run._zavrsi_knjigu(e, stats)
    assert "finalize" in greske
    assert "stil" not in pozivi
    assert stats["status"].startswith("GREŠKA")


def test_bez_gresaka_normalni_tok(monkeypatch, tmp_path):
    pozivi = []
    _tisina(monkeypatch, pozivi)
    e, stats, _ = _engine(tmp_path)
    assert run._zavrsi_knjigu(e, stats) == []
    assert pozivi == ["karantena", "qa", "stil"]
