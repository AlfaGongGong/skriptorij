"""D01: kozmetika koja mijenja ponasanje."""
import logging
import os
import time

import app
from config import system_logger as sl
from epub.pdf_ulaz import _kapa, _naslov
from epub.styler import _img_popravi


def test_nav_toc_samo_cijela_rijec():
    assert app._je_pomocna_datoteka("OEBPS/toc.xhtml")
    assert app._je_pomocna_datoteka("OEBPS/nav.xhtml")
    assert not app._je_pomocna_datoteka("OEBPS/Stockholm.xhtml")
    assert not app._je_pomocna_datoteka("OEBPS/photocopy.xhtml")


def test_ime_iz_loga():
    assert app._ime_iz_loga("x Engine inicijaliziran: Knjiga.epub<br>") == "Knjiga.epub"
    assert app._ime_iz_loga("") == ""


def test_kratice_ostaju_velike():
    assert _naslov("THE FBI FILES II") == "The FBI files II"
    assert _naslov("KRV I SREBRO") == "Krv i srebro"
    assert _kapa("FBI agents came") == "FBI agents came"


def test_svg_imena_nakon_popravka_slike():
    files = {"a.xhtml": b'<html><body><svg viewBox="0 0 1 1"></svg><img src="x.jpg"/></body></html>'}
    assert _img_popravi(files) == 1
    assert b"viewBox" in files["a.xhtml"]


def test_stari_logovi_se_brisu(tmp_path):
    star, nov = tmp_path / "sistem_01-01-2020.log", tmp_path / "sistem_02-01-2020.log"
    star.write_text("a")
    nov.write_text("b")
    os.utime(star, (time.time() - 40 * 86400,) * 2)
    assert sl._obrisi_stare(tmp_path, 30) == 1
    assert nov.exists() and not star.exists()


def test_jedan_datotecni_handler():
    a = [h for h in logging.getLogger("system").handlers if isinstance(h, sl.DailyFileHandler)]
    assert len(a) == 1
