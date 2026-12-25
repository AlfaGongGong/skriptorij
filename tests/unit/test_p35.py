import base64

from bs4 import BeautifulSoup

from epub.styling import _inject_epub_global_css
from epub.zajednicko import objedini


def _knjiga():
    b64 = base64.b64encode(b"\x89PNG-proba").decode()
    str_ = (
        '<html><head><style type="text/css">p { margin:0; }</style></head><body>'
        '<div><img alt="" src="data:image/png;base64,' + b64 + '"/></div></body></html>'
    ).encode()
    opf = b'<package><manifest><item id="a" href="t/a.xhtml"/></manifest></package>'
    return {"OEBPS/content.opf": opf, "OEBPS/t/a.xhtml": str_, "OEBPS/t/b.xhtml": str_}


def test_jedna_slika_i_jedan_css():
    f = _knjiga()
    assert objedini(f, "OEBPS/content.opf") == (1, 1)
    a = f["OEBPS/t/a.xhtml"].decode()
    assert "data:image" not in a and "<style" not in a
    assert 'src="../booklyfi-slika-' in a and 'href="../booklyfi-' in a
    assert f["OEBPS/content.opf"].decode().count("booklyfi-z-") == 2
    prije = dict(f)
    assert objedini(f, "OEBPS/content.opf") == (0, 0)
    assert f == prije


def test_bez_manifesta_nista_se_ne_mijenja():
    f = _knjiga()
    f["OEBPS/content.opf"] = b"<package/>"
    prije = dict(f)
    assert objedini(f, "OEBPS/content.opf") == (0, 0)
    assert f == prije


def test_css_i_bez_head_i_html():
    s = BeautifulSoup("<p>tekst</p>", "html.parser")
    _inject_epub_global_css(s)
    assert s.find("style", id="booklyfi-style")
