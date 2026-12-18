# -*- coding: utf-8 -*-
import inspect
import xml.etree.ElementTree as ET
from types import SimpleNamespace

from epub import packager as pk


def test_container_xml_se_regenerira_i_ponovno_ne_dira(tmp_path):
    (tmp_path / "OEBPS").mkdir()
    (tmp_path / "OEBPS" / "content.opf").write_text("<package/>", "utf-8")
    assert pk._osiguraj_container_xml(tmp_path) is True
    c = (tmp_path / "META-INF" / "container.xml").read_text("utf-8")
    ET.fromstring(c.encode("utf-8"))
    assert 'full-path="OEBPS/content.opf"' in c
    assert pk._osiguraj_container_xml(tmp_path) is False


def test_container_bez_opf_ne_rusi(tmp_path):
    assert pk._osiguraj_container_xml(tmp_path) is False


def test_ncx_escape_i_kodiranje(tmp_path):
    s = SimpleNamespace(
        work_dir=tmp_path,
        toc_entries=[("A & B <c>", "Text/ch 1 čšž.xhtml#x")],
        book_context={"title": "T & U"},
        clean_book_name='Q&R "x"',
        log=lambda *a, **k: None,
    )
    pk.generate_ncx(s)
    xml = (tmp_path / "toc.ncx").read_text("utf-8")
    ET.fromstring(xml.split("?>", 1)[1].split("\n", 1)[1].replace(
        '<!DOCTYPE ncx PUBLIC "-//NISO//DTD ncx 2005-1//EN" "http://www.daisy.org/z3986/2005/ncx-2005-1.dtd">', "").encode("utf-8"))
    assert "ch%201" in xml and " " not in xml.split('src="')[1].split('"')[0]
    assert "A &amp; B &lt;c&gt;" in xml


def test_css_ulazi_u_manifest_jednom(tmp_path):
    (tmp_path / "OEBPS").mkdir()
    opf = tmp_path / "OEBPS" / "content.opf"
    opf.write_text('<package><manifest>\n  <item id="a" href="a.xhtml" media-type="application/xhtml+xml"/>\n</manifest></package>', "utf-8")
    css = tmp_path / "OEBPS" / "styles.css"
    css.write_text("p{}", "utf-8")
    assert pk._dodaj_css_u_manifest(tmp_path, css) is True
    assert 'href="styles.css"' in opf.read_text("utf-8")
    assert pk._dodaj_css_u_manifest(tmp_path, css) is False


def test_metapodaci_se_standardiziraju_iza_pakovanja():
    src = inspect.getsource(pk.finalize)
    assert src.index("standardizuj_metapodatke(") > src.index("os.replace(str(self.out_path) + \".tmp\"")
