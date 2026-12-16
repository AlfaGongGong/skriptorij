from utils.checkpoint_cleaner import _je_placeholder, _no_cisti_chk_fajlove, _ocisti_json_wrapper
from utils.file_utils import secure_filename


def test_omotac_s_navodnicima():
    assert _ocisti_json_wrapper(r'{"korektura": "<p class=\"x\">Tekst</p>"}') == '<p class="x">Tekst</p>'
    assert _ocisti_json_wrapper('{"korektura": "<p class="x">Tekst je tu</p>"}') == '<p class="x">Tekst je tu</p>'
    assert _ocisti_json_wrapper('<!-- sha -->\n{"tekst": "<p class="x">Tekst</p>", "n": "a"}') == '<!-- sha -->\n<p class="x">Tekst</p>'


def test_odrezan_omotac_ide_ponovo():
    s = '{"korektura": "<p class="x">Pola reče'
    assert _ocisti_json_wrapper(s) == s
    assert _je_placeholder(s)


def test_kratki_blokovi_ostaju():
    assert not _je_placeholder("<p>II</p>")
    assert not _je_placeholder('<p><img src="a.png"/></p>')
    assert _je_placeholder("<p></p>")


def test_ciscenje_ne_brise(tmp_path):
    (tmp_path / "a.chk").write_text("<p></p>", encoding="utf-8")
    assert _no_cisti_chk_fajlove(tmp_path) == 1
    assert not (tmp_path / "a.chk").exists()
    assert len(list((tmp_path / "odbaceno").iterdir())) == 1


def test_cirilicna_imena_ostaju_razlicita():
    a, b = secure_filename("Книга.epub"), secure_filename("Роман.epub")
    assert a != b and a.endswith(".epub") and b.endswith(".epub")
