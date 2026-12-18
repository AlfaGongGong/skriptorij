import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from utils import chk_pregled as cp


def _self(tmp):
    return SimpleNamespace(
        checkpoint_dir=tmp,
        log=lambda *a, **k: None,
        _atomic_write=lambda p, s: Path(p).write_text(s, encoding="utf-8"),
    )


def test_spoji_review_zadrzava_pipeline_zapis_i_spaja_razloge():
    post = [
        {"stem": "a_blok_1", "score": 4.0, "tip": "x", "reason": "score 4.0 < 6.5", "preview": "p"},
        {"stem": "b_blok_2", "reason": "Score: 3.0/10", "izvor": "retro"},
        {"stem": "d_blok_4", "reason": "rod", "tip": "-"},
    ]
    novo = [
        {"stem": "a_blok_1", "file": "a_blok_1.chk", "score": 4.0, "reason": "Prekratak tekst",
         "severity": "score", "preview": "q", "izvor": "retro"},
        {"stem": "c_blok_3", "reason": "Prekratak tekst", "izvor": "retro"},
    ]
    out = {x["stem"]: x for x in cp.spoji_review(post, novo)}
    assert set(out) == {"a_blok_1", "c_blok_3", "d_blok_4"}
    assert "score 4.0 < 6.5" in out["a_blok_1"]["reason"]
    assert "Prekratak tekst" in out["a_blok_1"]["reason"]
    assert out["a_blok_1"]["tip"] == "x"
    assert "izvor" not in out["a_blok_1"]
    assert out["a_blok_1"]["file"] == "a_blok_1.chk"


def test_plain_i_html_iz_teksta():
    h = '<p class="x">Prvi <em>odlomak</em>.</p><p>Drugi &amp; kraj.</p>'
    p = cp.plain_iz_html(h)
    assert p == "Prvi odlomak.\n\nDrugi & kraj."
    assert cp.html_iz_teksta(p) == "<p>Prvi odlomak.</p>\n<p>Drugi &amp; kraj.</p>"
    assert cp.html_iz_teksta("<p>vec html</p>") == "<p>vec html</p>"


def test_mark_for_review_cuva_pipeline_zapis_i_dijalog_na_golom_tekstu(tmp_path):
    from processing.retro import mark_for_review

    (tmp_path / "k.html_blok_0.chk").write_text(
        '<p class="x">Rekao je da dolazi sutra ujutro, kad sunce izađe iznad brda i kad se magla podigne.</p>',
        encoding="utf-8",
    )
    (tmp_path / "k.html_blok_1.chk").write_text(
        "<p>„Dolazim“, rekla je Ana mirno i tiho, dok je gledala kroz prozor u daljinu.</p>",
        encoding="utf-8",
    )
    (tmp_path / "human_review.json").write_text(
        json.dumps([{"stem": "k.html_blok_9", "score": 3.0, "tip": "-", "reason": "score 3.0 < 6.5", "preview": "x"}]),
        encoding="utf-8",
    )
    asyncio.run(mark_for_review(_self(tmp_path)))
    stavke = {x["stem"]: x for x in json.loads((tmp_path / "human_review.json").read_text("utf-8"))}
    assert "k.html_blok_9" in stavke
    assert "Dijalog bez em-crtice" in stavke["k.html_blok_1"]["reason"]
    assert "k.html_blok_0" not in stavke or "Dijalog" not in stavke["k.html_blok_0"]["reason"]
    asyncio.run(mark_for_review(_self(tmp_path)))
    stavke2 = json.loads((tmp_path / "human_review.json").read_text("utf-8"))
    assert len([x for x in stavke2 if x["stem"] == "k.html_blok_1"]) == 1
    assert any(x["stem"] == "k.html_blok_9" for x in stavke2)
