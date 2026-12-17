"""P13: jedan popis kljuceva JSON omotaca (epub/chk_omotac.py) u parseru, styleru i packageru."""
import json
import zipfile
from pathlib import Path

from epub.chk_omotac import JSON_KLJUCEVI, izvuci_iz_omotaca, odescapiraj_tekst, spasi_pokvareni
from epub.parser import _ocisti_epub_html, _strip_json_artifacts_from_html


def test_obican_tekst_nije_omotac():
    assert izvuci_iz_omotaca("Obican tekst.") == ("Obican tekst.", "nije")
    assert izvuci_iz_omotaca("{ne znam}")[1] == "nije"


def test_valjani_json_svi_kljucevi():
    for k in JSON_KLJUCEVI:
        assert izvuci_iz_omotaca('{"%s": "Dobar dan."}' % k) == ("Dobar dan.", "ok")


def test_prazan_finalno_polirano_koristi_sljedeci_kljuc():  # R13b-9
    t = '{"finalno_polirano": "", "tekst": "Pravi prijevod."}'
    assert izvuci_iz_omotaca(t) == ("Pravi prijevod.", "ok")


def test_sve_prazno_je_prazan():
    assert izvuci_iz_omotaca('{"finalno_polirano": "  "}') == ("", "prazan")


def test_nepoznat_kljuc_je_pokvaren():  # R13b-10
    t = '{"odgovor": "Nesto"}'
    assert izvuci_iz_omotaca(t) == (t, "pokvaren")


def test_tipografski_navodnici():
    assert izvuci_iz_omotaca('{\u201ekorektura": \u201eOvo je tekst."}') == ("Ovo je tekst.", "ok")


def test_neescapirani_navodnici_unutra():
    t = '{"tekst": "Rekao je "dobro" i otisao."}'
    assert izvuci_iz_omotaca(t) == ('Rekao je "dobro" i otisao.', "ok")


def test_odsjecen_omotac_je_pokvaren_i_spasiv():
    t = '{"korektura": "<div>Pocetak teksta'
    v, st = izvuci_iz_omotaca(t)
    assert st == "pokvaren" and v == t
    assert spasi_pokvareni(t) == "<div>Pocetak teksta"


def test_odescapiranje():  # R14b-3
    assert odescapiraj_tekst('Ovo je \\"citat\\" tekst') == 'Ovo je "citat" tekst'


def _obradi(tmp_path, html):
    f = tmp_path / "p.xhtml"
    f.write_text(html, encoding="utf-8")
    n = _strip_json_artifacts_from_html([f])
    return n, f.read_text(encoding="utf-8")


def test_parser_kljuc_tekst(tmp_path):  # R14b-2
    n, out = _obradi(tmp_path, '<html><body><p>{"tekst": "Dobar dan."}</p></body></html>')
    assert n == 1 and "Dobar dan." in out and "tekst" not in out


def test_parser_escapirani_navodnici(tmp_path):  # R14b-3
    n, out = _obradi(tmp_path, '<p>{"korektura": "Ovo je \\"citat\\" tekst"}</p>')
    assert 'Ovo je "citat" tekst' in out and "\\" not in out


def test_parser_ugnijezdeni_cuva_tekst_ispred(tmp_path):  # R14-4
    n, out = _obradi(tmp_path, '<p>Uvodna recenica.{ "korektura": "Druga recenica."}</p>')
    assert "Uvodna recenica." in out and "Druga recenica." in out and "korektura" not in out


def test_parser_ugnijezdeni_bez_duplikata(tmp_path):
    n, out = _obradi(tmp_path, '<p>Uputi dramaticne{ \u201ekorektura": \u201eUputi dramaticne price."}</p>')
    assert out.count("Uputi dramaticne") == 1


def test_ocisti_html_ne_lijepi_rijeci():  # R14b-1
    assert "</em> vise" in _ocisti_epub_html("<p><em>nikada</em>\nvise</p>")
    assert "</b> <b>" in _ocisti_epub_html("<p><b>a</b>\n<b>b</b></p>")


def test_ocisti_html_skida_novi_red_na_pocetku_bloka():
    assert _ocisti_epub_html("<p>\nTekst</p>") == "<p>Tekst</p>"


OPF = (
    '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0" '
    'unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
    '<dc:title>Test</dc:title><dc:creator>Autor</dc:creator>'
    '<dc:identifier id="id">x1</dc:identifier><dc:language>en</dc:language></metadata>'
    '<manifest><item id="c1" href="ch1.xhtml" media-type="application/xhtml+xml"/></manifest>'
    '<spine><itemref idref="c1"/></spine></package>'
)
CONT = (
    '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
    '<rootfiles><rootfile full-path="content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'
)
CH = "<html><body><h1>One</h1><p>" + "word " * 80 + "</p></body></html>"
A0 = "<p>Rijec " + "rijec " * 60 + "kraj.</p>"
ZB = "<p>Zebra " + "zebra " * 60 + "kraj.</p>"


def _run_styler(tmp_path, monkeypatch, blokovi):
    import config.settings as cfg
    monkeypatch.delenv("BOOKLYFI_FINALIZE_OTVORENO", raising=False)
    monkeypatch.setattr(cfg, "CHECKPOINT_BASE_DIR", tmp_path / "cp")
    ck = tmp_path / "cp" / "_skr_abcdefghij_knjiga" / "checkpoints"
    ck.mkdir(parents=True)
    for i, tekst in blokovi.items():
        (ck / f"ch1.xhtml_blok_{i}.chk").write_text(tekst, encoding="utf-8")
    from epub.styler import run_epub_styler
    ep = tmp_path / "abcdefghij_knjiga.epub"
    with zipfile.ZipFile(ep, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", CONT)
        z.writestr("content.opf", OPF)
        z.writestr("ch1.xhtml", CH)
    out = tmp_path / "out.epub"
    return run_epub_styler(ep, output_path=out), out


def test_styler_prazan_kljuc_koristi_tekst(tmp_path, monkeypatch):  # R13b-9
    omotac = json.dumps({"finalno_polirano": "", "tekst": ZB})
    res, out = _run_styler(tmp_path, monkeypatch, {0: A0, 1: omotac})
    assert res["ok"] is True, res
    with zipfile.ZipFile(out) as z:
        sve = " ".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith((".xhtml", ".html")))
    assert "zebra zebra zebra" in sve.lower()
    assert "finalno_polirano" not in sve


def test_styler_pokvaren_omotac_ne_pravi_epub(tmp_path, monkeypatch):  # R13b-10
    res, out = _run_styler(tmp_path, monkeypatch, {0: A0, 1: '{"odgovor": "Nesto"}'})
    assert res["ok"] is False and "P13" in res["error"], res
    assert not out.exists()
