"""C09+C10: tipografija i izrada EPUB-a."""
import zipfile
from types import SimpleNamespace

from bs4 import BeautifulSoup

import config.settings as settings
from core.tipografija import normaliziraj_soup
from epub import packager, parser


def test_znak_za_ince_ostaje():
    s = BeautifulSoup('<p>Daske od 5" su skupe.</p>', "html.parser")
    normaliziraj_soup(s)
    assert '5"' in s.get_text()


def test_live_epub_ima_mimetype_prvi(tmp_path, monkeypatch):
    wd = tmp_path / "rad"
    wd.mkdir()
    (wd / "a.xhtml").write_text("<p>a</p>", "utf-8")
    (wd / "mimetype").write_text("application/epub+zip", "utf-8")
    monkeypatch.setattr(settings, "INPUT_DIR", tmp_path)
    packager.buildlive_epub(SimpleNamespace(work_dir=wd, clean_book_name="K", book_path=wd / "k.epub", log=print))
    with zipfile.ZipFile(tmp_path / "(LIVE)_K.epub") as z:
        prvi = z.infolist()[0]
    assert prvi.filename == "mimetype" and prvi.compress_type == zipfile.ZIP_STORED
    assert not list(tmp_path.glob("*.tmp"))


def test_prazna_funkcija_obrisana():
    assert not hasattr(parser, "_zamijeni_epub_css")
    assert "galley" in packager._STARE_KLASE
