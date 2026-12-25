"""P34: provjere da obrada nije izgubila tekst i da je gotova knjiga ispravna.

R14b-7 ciscenje ulaza, R13a-16 naslovi, R13c-14 poglavlja u stilizatoru, R14a-17 gotov EPUB.
"""
import copy
import logging
import re
import zipfile
from collections import Counter

from bs4 import BeautifulSoup

from epub.chk_omotac import JSON_KLJUCEVI

logger = logging.getLogger(__name__)

_BLOK = ("p", "div", "br", "h1", "h2", "h3", "h4", "h5", "h6", "li", "ul", "ol", "tr", "td", "th",
         "table", "blockquote", "section", "body", "title", "hr", "pre", "figure", "figcaption")
_OMOTAC_RX = re.compile(r"\{[\s\"\u201e\u201c\u201d\u2018\u2019\u201a\u201b]*(?:" + "|".join(JSON_KLJUCEVI)
                        + r")[\s\"\u201e\u201c\u201d\u2018\u2019\u201a\u201b]*:", re.I)
_SMECE_RX = re.compile(r"\\[ntr\"/]|[{}\"\u201e\u201c\u201d\u2018\u2019\u201a\u201b\\]")
# rijeci koje u hrvatskom ne postoje (bez a, to, he, i, is, on, in)
_EN = frozenset(("the", "and", "of", "was", "that", "with", "had", "his", "her", "you", "they",
                 "from", "were", "would", "their", "what", "which", "could", "been", "she"))
_NASLOVNE = frozenset(("chapter", "poglavlje", "part", "dio", "section", "prolog", "epilog"))


def rijeci(el):
    """Rijeci vidljivog teksta; blok oznake razdvajaju, inline oznake ne."""
    soup = BeautifulSoup(str(el), "html.parser")
    for t in soup.find_all(_BLOK):
        t.insert_before("\n")
        t.append("\n")
    return soup.get_text().split()


def isti_tekst(prije, poslije):
    """R14b-7: ciscenje oznaka ne smije promijeniti niz rijeci."""
    return rijeci(prije) == rijeci(poslije)


def isti_tekst_bez_omotaca(prije, poslije):
    """R14b-7 za JSON omotace: smiju nestati samo omotac i ponovljeni tekst."""
    def skup(html):
        t = " ".join(rijeci(html))
        return set(_SMECE_RX.sub(" ", _OMOTAC_RX.sub(" ", t)).split())
    return not (skup(prije) - skup(poslije))


def _kljuc(r):
    return re.sub(r"\W+", "", r).lower()


def naslov_pojeo_tekst(prije, poslije, naslov_rijeci):
    """R13a-16: vraca True ako je nakon naslovnih zahvata nestalo vise od naslova."""
    dopustene = {_kljuc(r) for r in naslov_rijeci} | _NASLOVNE
    nestalo = Counter(map(_kljuc, prije)) - Counter(map(_kljuc, poslije))
    nestalo.pop("", None)
    neobjasnjeno = sum(n for r, n in nestalo.items() if r not in dopustene and not r.isdigit())
    return neobjasnjeno > 8 or sum(nestalo.values()) > 30


def dodaj_naslov_sigurno(jezgra, soup, broj, naslov=None, knjiga=""):
    body = soup.find("body")
    if not body:
        return jezgra(soup, broj, naslov=naslov, knjiga=knjiga)
    kopija = copy.copy(body)
    prije = rijeci(body)
    stari = [w for h in body.find_all(["h1", "h2", "h3"]) for w in h.get_text(" ").split()]
    final = jezgra(soup, broj, naslov=naslov, knjiga=knjiga)
    body = soup.find("body")
    dopusteno = (final or "").split() + (naslov or "").split("\n")[0].split() + stari
    if not naslov_pojeo_tekst(prije, rijeci(body), dopusteno):
        return final
    logger.warning("[R13a-16] naslov bi izbrisao tekst, vracam izvorno tijelo (poglavlje %s)", broj)
    body.replace_with(kopija)
    final = final or "POGLAVLJE %d" % broj
    for h in kopija.find_all("h1"):
        h.name = "p"
    h1 = soup.new_tag("h1")
    h1["class"] = "booklyfi-naslov"
    h1.string = final
    kopija.insert(0, h1)
    return final


def provjeri_poglavlja(poglavlja, preskoceni, nedostaju, files):
    """R13c-14: popis upozorenja prije zapisa stiliziranog EPUB-a."""
    poruke = []
    if nedostaju:
        poruke.append("%d dokumenata iz spinea nema u EPUB-u: %s" % (len(nedostaju), ", ".join(nedostaju[:10])))
    for href, razlog, html in preskoceni:
        n = len(rijeci(html.decode("utf-8", errors="replace")))
        if n > 300:
            poruke.append("preskocen dokument s %d rijeci: %s (%s)" % (n, href, razlog))
    bez = [p["href"] for p in poglavlja if p["full_path"] not in files]
    if bez:
        poruke.append("poglavlja bez sadrzaja: %s" % ", ".join(bez[:10]))
    return poruke


def _engleski_odlomci(soup):
    n = 0
    for p in soup.find_all(["p", "li", "blockquote"]):
        w = [_kljuc(x) for x in p.get_text().split()]
        if len(w) >= 12 and sum(x in _EN for x in w) / len(w) >= 0.2:
            n += 1
    return n


def provjeri_gotov_epub(putanja, chk_dir=None):
    """R14a-17: popis upozorenja za gotov EPUB (prazan popis = sve u redu)."""
    poruke = []
    try:
        with zipfile.ZipFile(putanja) as z:
            if z.testzip():
                poruke.append("zip je ostecen: %s" % z.testzip())
            prvi = z.infolist()[0] if z.infolist() else None
            if not prvi or prvi.filename != "mimetype" or prvi.compress_type != zipfile.ZIP_STORED:
                poruke.append("mimetype nije prvi nekomprimirani zapis")
            dok = {}
            for n in z.namelist():
                if n.lower().endswith((".xhtml", ".html", ".htm")):
                    dok[n] = BeautifulSoup(z.read(n).decode("utf-8", errors="replace"), "html.parser")
        imena = {}
        for n, s in dok.items():
            imena.setdefault(n.rsplit("/", 1)[-1], []).append(s)
        if chk_dir is not None and chk_dir.exists():
            skupovi = set()
            for f in chk_dir.glob("*.chk"):
                m = re.match(r"(.+?)_blok_\d+$", f.stem)
                if m:
                    skupovi.add(m.group(1))
            nema = sorted(k for k in skupovi if not any(s.get_text(strip=True) for s in imena.get(k, [])))
            if nema:
                poruke.append("%d od %d prevedenih poglavlja nedostaje: %s"
                              % (len(nema), len(skupovi), ", ".join(nema[:10])))
        for n, s in dok.items():
            ime = n.rsplit("/", 1)[-1]
            if "[[NEPREVEDENO" in s.get_text():
                poruke.append("NEPREVEDENO u %s" % ime)
            e = _engleski_odlomci(s)
            if e:
                poruke.append("engleski tekst u %s: %d odlomaka" % (ime, e))
    except Exception as ex:
        poruke.append("EPUB se ne moze provjeriti: %s: %s" % (type(ex).__name__, ex))
    return poruke
