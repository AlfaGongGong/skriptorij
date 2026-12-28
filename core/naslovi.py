"""Broj u naslovu poglavlja racuna se iz EN izvornika, ne prepusta se modelu."""
import re
from difflib import get_close_matches

from epub.redni import _BROJ, _RIJECI, _T

_U = "one two three four five six seven eight nine".split()
_D = "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TE = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_EN = {w: i + 1 for i, w in enumerate(_U + _D)}
_EN.update({w: 20 + 10 * i for i, w in enumerate(_TE)})
_NUM = r"(?:(?:%s)(?:[-\s](?:%s)(?![a-z]))?|%s|\d{1,2})(?![a-z0-9])" % (
    "|".join(_TE), "|".join(_U), "|".join(_D + _U))
_IZVOR = re.compile(r"(?:CHAPTER|(?:^|(?<=>))\s*Chapter)\s+((?i:%s))" % _NUM)
_HR = re.compile(
    r"(?<!\w)(?:(?P<red>(?:(?:%s)\s+)?[^\W\d_]+[oea])\s+(?:poglavlje|glava)(?!\w)"
    r"|(?:poglavlje|glava)\s+\d{1,2}(?!\d)"
    r"|chapter\s+(?:%s))" % ("|".join(_T), _NUM), re.I)

# i obrnuti red rijeci: "POGLAVLJE PETNAESTO"
_HR = re.compile(_HR.pattern + r"|(?<!\w)(?:poglavlje|glava)\s+(?:%s)[oea](?!\w)" % "|".join(
    w.replace(" ", r"\s+") for w in sorted(_BROJ, key=len, reverse=True)), re.I)


def _broj(s):
    if s.isdigit():
        return int(s)
    return sum(_EN[w] for w in re.split(r"[-\s]+", s.lower()))


def _nadji(html):
    for m in _HR.finditer(html):
        red = m["red"]
        # _BROJ cuva osnove: "devetnaest", "dvadeset pet"
        if red:
            osnova = " ".join(red.lower().split())[:-1]
            # ostecen broj ("JANAESTO") priznaje se samo u naslovu velikim slovima
            if osnova not in _BROJ and not (m[0].isupper() and get_close_matches(osnova, _BROJ, 1, 0.8)):
                continue
        prije = html[:m.start()].rstrip()
        if not m[0].isupper() and prije and not prije.endswith(">"):
            continue  # spominjanje poglavlja usred recenice
        yield m


def uskladi(izvor, prijevod):
    """Mijenja naslove samo kad ih je u izvorniku i prijevodu jednako."""
    brojevi = [_broj(m[1]) for m in _IZVOR.finditer(izvor or "")]
    nadjeni = list(_nadji(prijevod or ""))
    if not brojevi or len(brojevi) != len(nadjeni) or any(n not in _RIJECI for n in brojevi):
        return prijevod
    for n, m in reversed(list(zip(brojevi, nadjeni))):
        novi = _RIJECI[n] + ("e" if n % 10 == 3 and n != 13 else "o") + " poglavlje"
        if m[0].isupper():
            novi = novi.upper()
        elif m[0][0].isupper():
            novi = novi.capitalize()
        prijevod = prijevod[:m.start()] + novi + prijevod[m.end():]
    return prijevod
