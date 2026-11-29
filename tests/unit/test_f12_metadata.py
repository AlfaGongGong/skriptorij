import uuid

from bs4 import BeautifulSoup

from core.metadata import standardizuj_metapodatke

OPF = """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="{uid}">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">
<dc:title>Knjiga</dc:title><dc:creator>Autor</dc:creator>
{ids}
</metadata><manifest/><spine/></package>"""

PATH = "OEBPS/content.opf"


def _run(uid, ids, epub_bytes=None, tmp_path=None, ime="a.epub"):
    epub = None
    if epub_bytes is not None:
        epub = tmp_path / ime
        epub.write_bytes(epub_bytes)
        epub = str(epub)
    files = {PATH: OPF.format(uid=uid, ids=ids).encode("utf-8")}
    st = standardizuj_metapodatke(files, PATH, epub_path=epub)
    assert st["ok"]
    return files


def _soup(files):
    return BeautifulSoup(files[PATH].decode("utf-8"), "xml")


def _idovi(s):
    return [t.get_text(strip=True) for t in s.find_all("dc:identifier")]


def _uid_tag(s):
    ref = s.find("package").get("unique-identifier")
    nadjeni = [t for t in s.find_all("dc:identifier") if t.get("id") == ref]
    assert len(nadjeni) == 1, "unique-identifier ne pokazuje na postojeci dc:identifier"
    return nadjeni[0]


def test_isbn_ostaje_i_uid_je_uuid():
    ids = '<dc:identifier id="BookId" opf:scheme="ISBN">9781234567890</dc:identifier>'
    s = _soup(_run("BookId", ids))
    assert "9781234567890" in _idovi(s)
    isbn = [t for t in s.find_all("dc:identifier") if t.get_text(strip=True) == "9781234567890"][0]
    assert any(k.endswith("scheme") and v == "ISBN" for k, v in isbn.attrs.items())
    u = _uid_tag(s)
    assert u.get_text(strip=True).startswith("urn:uuid:")
    uuid.UUID(u.get_text(strip=True)[9:])


def test_viseci_unique_identifier_se_popravlja():
    ids = '<dc:identifier id="a">urn:uuid:11111111-1111-1111-1111-111111111111</dc:identifier>'
    s = _soup(_run("Nepostoji", ids))
    assert s.find("package").get("unique-identifier") == "a"
    assert _idovi(s) == ["urn:uuid:11111111-1111-1111-1111-111111111111"]


def test_drugi_identifikator_se_ne_brise():
    ids = (
        '<dc:identifier id="u">urn:uuid:22222222-2222-2222-2222-222222222222</dc:identifier>'
        '<dc:identifier id="i" opf:scheme="ISBN">9780000000002</dc:identifier>'
    )
    s = _soup(_run("i", ids))
    assert "9780000000002" in _idovi(s)
    assert _uid_tag(s).get("id") == "u"


def test_stabilan_uuid_iz_hasha(tmp_path):
    a1 = _uid_tag(_soup(_run("x", "", b"isti sadrzaj", tmp_path))).get_text(strip=True)
    a2 = _uid_tag(_soup(_run("x", "", b"isti sadrzaj", tmp_path))).get_text(strip=True)
    b = _uid_tag(_soup(_run("x", "", b"drugi sadrzaj", tmp_path))).get_text(strip=True)
    assert a1 == a2
    assert a1 != b


def test_bez_identifikatora_nastaje_ispravan_uid():
    s = _soup(_run("", ""))
    assert _uid_tag(s).get_text(strip=True).startswith("urn:uuid:")


def test_idempotentno():
    ids = '<dc:identifier id="BookId" opf:scheme="ISBN">9781234567890</dc:identifier>'
    f1 = _run("BookId", ids)
    s1 = _soup(f1)
    st = standardizuj_metapodatke(f1, PATH)
    assert st["ok"]
    s2 = _soup(f1)
    assert _idovi(s1) == _idovi(s2)
    assert s1.find("package").get("unique-identifier") == s2.find("package").get("unique-identifier")


def test_tocni_duplikati_se_spajaju():
    ids = (
        '<dc:identifier id="a">9781234567890</dc:identifier>'
        '<dc:identifier id="b">9781234567890</dc:identifier>'
    )
    s = _soup(_run("a", ids))
    assert _idovi(s).count("9781234567890") == 1
    _uid_tag(s)
