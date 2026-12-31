"""L2: naslovi poglavlja na hrvatskom i u istom obliku; bez uzastopnih ponavljanja u sadrzaju."""
import re

from bs4 import BeautifulSoup

from epub.redni import _rastavi

_FIKSNI = {
    "prologue": "Prolog",
    "epilogue": "Epilog",
    "foreword": "Predgovor",
    "preface": "Predgovor",
    "introduction": "Uvod",
    "acknowledgements": "Zahvale",
    "acknowledgments": "Zahvale",
    "interval one": "Prvi interval",
    "interval two": "Drugi interval",
    "interval three": "Tre\u0107i interval",
    "final interval": "Posljednji interval",
}


def naslov_hr(t):
    """'Prologue' -> 'Prolog', 'Prvo poglavlje' i 'Chapter 1' -> '1. poglavlje'. Ostalo ne dira."""
    kljuc = " ".join((t or "").split()).lower().rstrip(".")
    if kljuc in _FIKSNI:
        return _FIKSNI[kljuc]
    m = re.match(r"^chapter (\d{1,3})$", kljuc)
    if m:
        return m.group(1) + ". poglavlje"
    n, m = _rastavi(kljuc)
    if n and not m[1].strip() and m[4].strip() == "poglavlje":
        return "%d. poglavlje" % n
    return t


def primijeni(poglavlja, files):
    """Mijenja h1 i p['naslov']; vraca popis (staro, novo)."""
    promjene = []
    prethodni = None
    for p in poglavlja:
        if not p.get("_ima_h1"):
            continue
        staro = p.get("naslov") or ""
        novo = naslov_hr(staro)
        if novo != staro:
            soup = BeautifulSoup(files[p["full_path"]].decode("utf-8", errors="replace"), "html.parser")
            h1 = soup.find("h1")
            if h1 is not None:
                h1.string = novo
                files[p["full_path"]] = str(soup).encode("utf-8")
                p["naslov"] = novo
                promjene.append((staro, novo))
        kljuc = (p.get("naslov") or "").strip().lower()
        if kljuc and kljuc == prethodni:
            p["_ima_h1"] = False  # isti naslov kao prethodni: samo jedna stavka u sadrzaju
        prethodni = kljuc
    return promjene
