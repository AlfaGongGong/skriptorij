"""Potpun prijevod bez tocke na kraju nije prekinut tekst; odrezan i dalje jest."""
from types import SimpleNamespace

from processing import pipeline as P


def _ns(tmp_path):
    return SimpleNamespace(log=lambda *a, **k: None, chunk_skips=0, checkpoint_dir=tmp_path)


def test_potpun_bez_tocke_prolazi(tmp_path):
    ns = _ns(tmp_path)
    en = "<p>DAW Books are distributed by Penguin Group.</p>"
    hr = "<p>Knjige DAW Books distribuira Penguin Group (SAD)</p><p>Sva prava</p>"
    assert P._kapija_prekinut(ns, en, hr, "a", 0) is None
    assert ns.chunk_skips == 0
    assert (tmp_path / "human_review.json").exists()


def test_odrezan_se_i_dalje_odbija(tmp_path):
    ns = _ns(tmp_path)
    en = "<p>He walked down the old road until the sun finally set.</p>"
    assert P._kapija_prekinut(ns, en, "<p>Hodao je starom</p>", "a", 0) == "TRUNCATED"


def test_odsjecen_html_se_odbija(tmp_path):
    ns = _ns(tmp_path)
    assert P._kapija_prekinut(ns, "<p>Kraj.</p>", "<p>Ovo je sasvim dugacak kraj</p><", "a", 0) == "TRUNCATED"
