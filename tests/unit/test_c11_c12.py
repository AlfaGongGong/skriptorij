from bs4 import BeautifulSoup

import network.model_discovery as md
from epub import pdf_ulaz, styler


def test_tablica_cuva_sliku_i_oznake():
    s = BeautifulSoup(
        '<body><table><tr><td><img src="a.png"/></td><td><em>x</em></td></tr></table></body>',
        "html.parser",
    )
    styler._normalizuj(s)
    assert s.find("img") and s.find("em") and not s.find("table")


def test_write_stvara_mapu_bez_ostatka(tmp_path):
    out = tmp_path / "nova" / "k.epub"
    styler._write(out, {"mimetype": b"application/epub+zip", "a.txt": b"a"})
    assert out.exists() and not list(out.parent.glob("*.tmp"))


def test_provjera_xhtml():
    assert not styler._provjeri_xhtml({"a.xhtml": b"<html><body><p>a&nbsp;b</p></body></html>"})
    assert styler._provjeri_xhtml({"b.xhtml": b"<html><body><p>a</body></html>"})


def test_mrtvi_model_se_ne_ozivljava_odmah():
    md.clear_dead_models("GEMINI")
    md.mark_model_dead("GEMINI", "gemini-test-flash")
    md._set_cached_model_list("GEMINI", ["gemini-test-flash"])
    assert "gemini-test-flash" in md.get_dead_models("GEMINI")
    md.clear_dead_models("GEMINI")
    md.clear_model_list_cache("GEMINI")


def test_jezik_pdf():
    def sek(t):
        return [{"odlomci": [("p", t)]}]

    assert pdf_ulaz._jezik_sekcija(sek("the man and the dog of his house was there " * 5)) == "en"
    assert pdf_ulaz._jezik_sekcija(sek("čovjek i pas su bili u kući cijeli dan " * 5)) == "hr"
