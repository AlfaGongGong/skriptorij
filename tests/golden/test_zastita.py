"""F0 zastita prije selidbe koda: popis ruta i izlaz stilizatora na mini knjizi.

Namjerna promjena izlaza: ZASTITA_UPIS=1 pytest tests/golden/test_zastita.py
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[2]
FIX = Path(__file__).parent / "fixtures"


def _usporedi(ime, sada):
    put = FIX / ime
    if os.environ.get("ZASTITA_UPIS") == "1":
        put.write_text(json.dumps(sada, ensure_ascii=False, indent=1, sort_keys=True) + "\n", "utf-8")
    assert sada == json.loads(put.read_text("utf-8"))


def test_rute_i_metode_su_iste():
    kod = (
        "import json, main\n"
        "r = sorted(x.rule + ' ' + ','.join(sorted(x.methods - {'HEAD', 'OPTIONS'}))"
        " for x in main.app.url_map.iter_rules())\n"
        "print('RUTE=' + json.dumps(r))\n"
    )
    izlaz = subprocess.run(
        [sys.executable, "-c", kod], cwd=ROOT, capture_output=True, text=True, timeout=120, check=True
    ).stdout
    redak = next(x for x in izlaz.splitlines() if x.startswith("RUTE="))
    _usporedi("zastita_rute.json", json.loads(redak[5:]))


def _mini_knjiga(put):
    odlomak = "Ovo je dugačak odlomak probne knjige koji služi samo za provjeru slaganja poglavlja. " * 4
    dokumenti = [
        "<h1>Prologue</h1><p>%s</p>" % odlomak,
        "<h1>Uvod u noć</h1><p>%s</p><p>— Tko je to? — upitao je.</p>" % odlomak,
        "<h1>Chapter 2</h1><p>%s</p><p>* * *</p><p>%s</p>" % (odlomak, odlomak),
    ]
    stavke = "".join(
        '<item id="d%d" href="d%d.xhtml" media-type="application/xhtml+xml"/>' % (i, i) for i in range(len(dokumenti)))
    redom = "".join('<itemref idref="d%d"/>' % i for i in range(len(dokumenti)))
    opf = (
        '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Zaštitna proba</dc:title>'
        '<dc:creator>Autor</dc:creator><dc:language>hr</dc:language><dc:identifier id="id">z1</dc:identifier>'
        "</metadata><manifest>%s</manifest><spine>%s</spine></package>" % (stavke, redom))
    with zipfile.ZipFile(put, "w") as z:
        z.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        z.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
            "</rootfiles></container>")
        z.writestr("OEBPS/content.opf", opf)
        for i, tijelo in enumerate(dokumenti):
            z.writestr(
                "OEBPS/d%d.xhtml" % i,
                '<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml">'
                "<head><title>Zaštitna proba</title></head><body>%s</body></html>" % tijelo)


def _ujednaci(t):
    t = re.sub(r"\d{4}-\d\d-\d\dT[\d:.]+Z?", "VRIJEME", t)
    t = re.sub(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", "UUID", t)
    t = re.sub(r"\b20\d\d\b", "GODINA", t)
    return " ".join(t.split())


def test_izlaz_stilizatora_je_isti(tmp_path, monkeypatch):
    import core.jezik_epub
    from epub.styler import run_epub_styler

    monkeypatch.setattr(core.jezik_epub, "ocijeni_knjigu", lambda *a, **k: (True, "", {}))
    ulaz, izlaz = tmp_path / "zastita_mini_proba.epub", tmp_path / "izlaz.epub"
    _mini_knjiga(ulaz)
    res = run_epub_styler(str(ulaz), output_path=str(izlaz))
    assert res.get("ok") is True, res
    slika = {}
    with zipfile.ZipFile(izlaz) as z:
        for ime in sorted(z.namelist()):
            if ime.endswith((".xhtml", ".html", ".htm")):
                s = BeautifulSoup(z.read(ime).decode("utf-8"), "html.parser")
                tijelo = s.body or s
                slika[ime] = {
                    "oznake": [e.name + "." + ".".join(e.get("class") or []) for e in tijelo.find_all(True)],
                    "tekst": _ujednaci(tijelo.get_text(" ", strip=True)),
                }
            elif ime.endswith((".opf", ".ncx", ".css")):
                t = _ujednaci(z.read(ime).decode("utf-8"))
                slika[ime] = hashlib.sha256(t.encode("utf-8")).hexdigest()
            else:
                slika[ime] = "datoteka"
    _usporedi("zastita_stil.json", slika)
