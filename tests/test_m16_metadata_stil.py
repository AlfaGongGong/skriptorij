# -*- coding: utf-8 -*-
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest

from core import stil

OPF = (
    '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="BookId">'
    '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">'
    '<dc:title>T</dc:title><dc:creator>A</dc:creator>'
    '<dc:identifier id="BookId">urn:uuid:11111111-1111-1111-1111-111111111111</dc:identifier>%s</metadata>'
    '<manifest><item id="c" href="c.jpg" media-type="image/jpeg"%s/></manifest></package>'
)


def test_recenice_hr_skracenice_i_redni_brojevi():
    assert len(stil._recenice("Dana 3. ožujka 1999. godine otišao je u Zagreb, tj. kući.")) == 1
    assert len(stil._recenice("XIX. stoljeće bilo je burno, npr. u Parizu.")) == 1
    assert len(stil._recenice("Otišao je. Došla je.")) == 2
    assert len(stil._recenice("Vidio je 3. Sutra je otišao.")) == 2
    assert len(stil._recenice("Mr. Smith je došao.")) == 1


def test_slug():
    assert stil.slug("Đurđa Đ") == "djurdja_dj"
    assert stil.slug("Jo Nesbø") == "jo_nesbo"
    assert stil.slug("Иво Андрић") == "ivo_andric"
    assert stil.slug("Joe Abercrombie") == "joe_abercrombie"
    assert stil.slug("Abercrombie, Joe") == "joe_abercrombie"
    assert stil.slug("") == "nepoznat_autor"


def test_iskljucenje_datoteka():
    for n in ("discovery.xhtml", "stockholm_1.xhtml", "navy.xhtml", "chapter01.xhtml", "Section0001.xhtml"):
        assert not stil._je_iskljucen(n), n
    for n in ("toc.xhtml", "nav.xhtml", "cover.xhtml", "titlepage.xhtml", "about_the_author.xhtml",
              "acknowledgments.xhtml", "title_page.xhtml", "also_by.xhtml", "toc1.xhtml"):
        assert stil._je_iskljucen(n), n


def test_metadata_zanr_i_cover():
    pytest.importorskip("lxml")
    from core import metadata

    f = {"o.opf": (OPF % ("", "")).encode("utf-8")}
    r = metadata.standardizuj_metapodatke(f, "o.opf")
    assert r.get("ok")
    assert b"Fantasy" not in f["o.opf"]
    assert metadata.provjeri_metapodatke(f, "o.opf")["ima_cover"] is False

    f = {"o.opf": (OPF % ("<dc:subject>Krimi</dc:subject>", "")).encode("utf-8")}
    metadata.standardizuj_metapodatke(f, "o.opf")
    assert b"Krimi" in f["o.opf"] and b"Fantasy" not in f["o.opf"]

    f = {"o.opf": (OPF % ("", ' properties="cover-image"')).encode("utf-8")}
    assert metadata.provjeri_metapodatke(f, "o.opf")["ima_cover"] is True

    f = {"o.opf": (OPF % ('<meta name="cover" content="c"/>', "")).encode("utf-8")}
    assert metadata.provjeri_metapodatke(f, "o.opf")["ima_cover"] is True
