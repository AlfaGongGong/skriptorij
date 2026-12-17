"""P06: .chk blokovi idu samo u pravu knjigu i pravo poglavlje."""
import types
import zipfile

from epub import packager as P

CONT = (
    '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
    '<rootfiles><rootfile full-path="content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'
)
CH = "<html><body><h1>One</h1><p>" + "word " * 80 + "</p></body></html>"
TXT = "<p>Rijec " + "rijec " * 60 + "kraj.</p>"


def _opf(hrefs):
    items = "".join(
        f'<item id="c{i}" href="{h}" media-type="application/xhtml+xml"/>' for i, h in enumerate(hrefs)
    )
    refs = "".join(f'<itemref idref="c{i}"/>' for i in range(len(hrefs)))
    return (
        '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0" '
        'unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        "<dc:title>Test</dc:title><dc:creator>Autor</dc:creator>"
        '<dc:identifier id="id">x1</dc:identifier><dc:language>en</dc:language></metadata>'
        f"<manifest>{items}</manifest><spine>{refs}</spine></package>"
    )


def _styler(tmp_path, monkeypatch, ime_epub, mapa, hrefs=("ch1.xhtml",)):
    import config.settings as cfg
    from epub.styler import run_epub_styler

    monkeypatch.delenv("BOOKLYFI_FINALIZE_OTVORENO", raising=False)
    monkeypatch.setattr(cfg, "CHECKPOINT_BASE_DIR", tmp_path / "cp")
    ck = tmp_path / "cp" / ("_skr_" + mapa) / "checkpoints"
    ck.mkdir(parents=True)
    (ck / "ch1.xhtml_blok_0.chk").write_text(TXT, encoding="utf-8")
    ep = tmp_path / (ime_epub + ".epub")
    with zipfile.ZipFile(ep, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", CONT)
        z.writestr("content.opf", _opf(hrefs))
        for h in hrefs:
            z.writestr(h, CH)
    out = tmp_path / "out.epub"
    return run_epub_styler(ep, output_path=out), out


def _tekst(epub):
    with zipfile.ZipFile(epub) as z:
        return " ".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist())


def test_styler_ne_uzima_slicnu_knjigu(tmp_path, monkeypatch):
    res, out = _styler(tmp_path, monkeypatch, "abcdefghij_knjiga", "abcdefghij_knjiga_a")
    assert res["ok"] is True, res
    assert "rijec rijec" not in _tekst(out)


def test_styler_nalazi_knjigu_po_autoru_i_naslovu(tmp_path, monkeypatch):
    res, out = _styler(tmp_path, monkeypatch, "nesto_PREVEDENO", "AutorTest")
    assert res["ok"] is True, res
    assert "rijec rijec" in _tekst(out)


def test_styler_dva_dokumenta_istog_imena(tmp_path, monkeypatch):
    res, out = _styler(
        tmp_path, monkeypatch, "moja_knjiga", "moja_knjiga", ("a/ch1.xhtml", "b/ch1.xhtml")
    )
    assert res["ok"] is False and "vise dokumenata" in res["error"], res
    assert not out.exists()


def _engine(w):
    return types.SimpleNamespace(
        work_dir=w, checkpoint_dir=w / "checkpoints", clean_book_name="x" * 40,
        log=lambda *a, **k: None, shared_stats={},
    )


def test_packager_dva_dokumenta_istog_imena(tmp_path):
    w = tmp_path / "w"
    for d in ("a", "b"):
        (w / d).mkdir(parents=True)
        (w / d / "ch1.html").write_text("<html><body><p>ORIGINAL</p></body></html>", encoding="utf-8")
    (w / "checkpoints").mkdir()
    (w / "checkpoints" / "ch1.html_blok_0.chk").write_text("<p>Prijevod</p>", encoding="utf-8")
    e = _engine(w)
    assert P._spoji_chk_u_html(e) == 0
    assert e._spoji_rupe == ["ch1.html"]
    for d in ("a", "b"):
        assert "ORIGINAL" in (w / d / "ch1.html").read_text(encoding="utf-8")


def test_packager_bez_chk_ne_trazi_drugu_mapu(tmp_path):
    w = tmp_path / "w"
    (w / "checkpoints").mkdir(parents=True)
    (w / "ch1.html").write_text("<html><body><p>ORIGINAL</p></body></html>", encoding="utf-8")
    e = _engine(w)
    assert P._spoji_chk_u_html(e) == 0
    assert e._spoji_bez_skr is True
