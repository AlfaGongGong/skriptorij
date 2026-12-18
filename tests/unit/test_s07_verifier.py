# -*- coding: utf-8 -*-
import json
from types import SimpleNamespace

from processing import verifier_hook as vh

ZAGL = "<!-- chunk_sha: abc -->\n"


def _s(tmp_path):
    return SimpleNamespace(checkpoint_dir=tmp_path)


def _zap(tmp_path, d):
    (tmp_path / "quality_verifier.json").write_text(json.dumps(d), "utf-8")


def test_cijeli_popravak_vraca_tekst_iz_chk(tmp_path):
    s = _s(tmp_path)
    (tmp_path / "k_blok_3.chk").write_text(ZAGL + "<p>Novi tekst.</p>", "utf-8")
    _zap(tmp_path, {"k_blok_3": {"verifier": "ok", "popravljen": True}})
    vh._zabiljezi_ishod(s, {"verifier": "ok"}, "k_blok_3", "k", 3)
    assert s._verifier_ishod["k_blok_3"] == ("popravljen", "<p>Novi tekst.</p>")


def test_tockasti_popravak_vraca_tekst_iz_chk(tmp_path):
    s = _s(tmp_path)
    (tmp_path / "k_blok_1.chk").write_text(ZAGL + "<p>Tocka.</p>", "utf-8")
    _zap(tmp_path, {"k_blok_1": {"verifier": "ok", "tocka": {"popravljeno": 2}}})
    vh._zabiljezi_ishod(s, {"verifier": "ok"}, "k_blok_1", "k", 1)
    assert s._verifier_ishod["k_blok_1"][0] == "popravljen"


def test_neispravljen_flags_se_biljezi(tmp_path):
    s = _s(tmp_path)
    _zap(tmp_path, {"k_blok_2": {"verifier": "flags", "tocka": {"popravljeno": 0}}})
    vh._zabiljezi_ishod(s, {"verifier": "flags"}, "k_blok_2", "k", 2)
    assert s._verifier_ishod["k_blok_2"] == ("flags", None)


def test_ok_bez_popravka_ne_ostavlja_trag(tmp_path):
    s = _s(tmp_path)
    _zap(tmp_path, {"k_blok_4": {"verifier": "ok"}})
    vh._zabiljezi_ishod(s, {"verifier": "ok"}, "k_blok_4", "k", 4)
    assert "k_blok_4" not in s._verifier_ishod


def test_none_ne_rusi(tmp_path):
    s = _s(tmp_path)
    vh._zabiljezi_ishod(s, None, "k_blok_5", "k", 5)
