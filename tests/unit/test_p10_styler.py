from epub.styler import _je_toc_ime


def test_pravi_toc_i_nav_se_prepoznaju():
    for ime in ("OEBPS/toc.xhtml", "Text/Contents.html", "nav.xhtml",
                "sadrzaj.html", "OEBPS/toc01.xhtml", "part_toc.html"):
        assert _je_toc_ime(ime), ime


def test_poglavlja_sa_podnizom_se_ne_brisu():
    for ime in ("OEBPS/stock_market.xhtml", "Text/photocopy.html",
                "chapter05_autocratic.xhtml", "part0007_split_000.html",
                "navigator_story.xhtml", "discontents.html"):
        assert not _je_toc_ime(ime), ime
