"""Redni broj poglavlja ispisan riječima: ispravlja onaj koji iskače iz niza (18, 99, 20 -> 19)."""
import re

_J = "prv drug treć četvrt pet šest sedm osm devet".split()
_D = ("deset jedanaest dvanaest trinaest četrnaest petnaest šesnaest sedamnaest "
      "osamnaest devetnaest").split()
_T = "dvadeset trideset četrdeset pedeset šezdeset sedamdeset osamdeset devedeset".split()
_RIJECI = {i + 1: w for i, w in enumerate(_J)}
_RIJECI.update({i + 10: w for i, w in enumerate(_D)})
for _i, _t in enumerate(_T):
    _RIJECI[20 + 10 * _i] = _t
    _RIJECI.update({20 + 10 * _i + j + 1: _t + " " + w for j, w in enumerate(_J)})
_BROJ = {w: n for n, w in _RIJECI.items()}
_RX = re.compile(r"^(\s*(?:poglavlje\s+)?)((?:(?:%s)\s+)?[^\W\d_]+)([oe])(?![^\W\d_])(.*)$" % "|".join(_T),
                 re.I | re.S)


def _rastavi(naslov):
    m = _RX.match(naslov or "")
    n = _BROJ.get(" ".join(m[2].lower().split())) if m else None
    return (n, m) if n else (None, None)


def popravi(naslovi):
    """Mijenja samo broj kojem se oba susjedna broja slažu (razlikuju se za 2)."""
    izlaz = list(naslovi)
    brojevi = [(i,) + _rastavi(t) for i, t in enumerate(naslovi)]
    brojevi = [x for x in brojevi if x[1]]
    for (_, a, _m), (i, b, m), (_, c, _n) in zip(brojevi, brojevi[1:], brojevi[2:]):
        if c - a == 2 and b != a + 1:
            rijec = _RIJECI[a + 1] + ("e" if (a + 1) % 10 == 3 and a + 1 != 13 else "o")
            if m[2].isupper():
                rijec = rijec.upper()
            elif m[2][0].isupper():
                rijec = rijec.capitalize()
            izlaz[i] = m[1] + rijec + m[4]
    return izlaz


def popravi_poglavlja(poglavlja, files):
    """Ispravlja p["naslov"] i h1 u datoteci; vraća popis (staro, novo)."""
    from bs4 import BeautifulSoup

    s = [p for p in poglavlja if p.get("_ima_h1")]
    promjene = []
    for p, novo in zip(s, popravi([p.get("naslov") or "" for p in s])):
        staro = p.get("naslov") or ""
        if novo == staro:
            continue
        soup = BeautifulSoup(files[p["full_path"]].decode("utf-8", errors="replace"), "html.parser")
        soup.find("h1").string = novo
        files[p["full_path"]] = str(soup).encode("utf-8")
        p["naslov"] = novo
        promjene.append((staro, novo))
    return promjene
