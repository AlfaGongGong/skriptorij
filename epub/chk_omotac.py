"""P13: jedan popis kljuceva JSON omotaca i jedno ciscenje (parser, styler, packager).

AI ponekad vrati tekst bloka u omotacu {"finalno_polirano": "..."}. Ovdje je jedino mjesto
koje zna koji su kljucevi i kako se omotac skida (R14-4, R14b-2, R14b-3, R14b-4, R13b-9, R13b-10).
"""
import json
import re

# Redoslijed je prioritet: prvi neprazan string pobjedjuje (R13b-9).
JSON_KLJUCEVI = ("finalno_polirano", "korektura", "translated", "tekst", "text", "prijevod")

# ASCII i tipografski navodnici (AI ih ponekad koristi u omotacu)
NAVODNICI = "\u201e\u201c\u201d\u2018\u2019\u201a\u201b\""
_KLJ = "(?:" + "|".join(JSON_KLJUCEVI) + ")"
_Q = "[" + NAVODNICI + "]"
_QS = "[" + NAVODNICI + r"\s]"
_TYPO_Q = re.compile("[\u201e\u201c\u201d\u2018\u2019\u201a\u201b]")

# pocetak omotaca na pocetku teksta
POCETAK_RX = re.compile(r"^\s*\{" + _QS + "*" + _KLJ + _QS + r"*:", re.I)
# isti uzorak bilo gdje u tekstu (ugnijezdeni omotac)
ULOMAK_RX = re.compile(r"\{" + _QS + "*" + _KLJ + _QS + r"*:", re.I)
# cijeli omotac s vrijednoscu do kraja
_PUN_RX = re.compile(
    r"^\s*\{" + _QS + "*" + _KLJ + _QS + r"*:\s*" + _Q + r"(.*)" + _Q + r"\s*\}*\s*$",
    re.I | re.S,
)


def odescapiraj_tekst(v):
    """Skida JSON escape-e iz vrijednosti omotaca (R14b-3)."""
    try:
        return json.loads('"' + v + '"')
    except Exception:
        return v.replace('\\"', '"').replace("\\n", "\n").replace("\\t", "\t").replace("\\/", "/")


def izvuci_iz_omotaca(t):
    """Vraca (tekst, status). status: nije | ok | prazan | pokvaren."""
    if not isinstance(t, str):
        return t, "nije"
    s = t.strip()
    if not s.startswith("{"):
        return t, "nije"
    for kand in (s, _TYPO_Q.sub('"', s)):
        try:
            d = json.loads(kand)
        except Exception:
            continue
        if not isinstance(d, dict):
            return t, "nije"
        for k in JSON_KLJUCEVI:
            v = d.get(k)
            if isinstance(v, str) and v.strip():
                return v, "ok"
        prisutni = [k for k in JSON_KLJUCEVI if k in d]
        if not prisutni:
            return t, "pokvaren"
        if all(d[k] is None or (isinstance(d[k], str) and not d[k].strip()) for k in prisutni):
            return "", "prazan"
        return t, "pokvaren"
    m = _PUN_RX.match(s)
    if m:
        v = odescapiraj_tekst(m.group(1))
        return (v, "ok") if v.strip() else ("", "prazan")
    if POCETAK_RX.match(s):
        return t, "pokvaren"
    return t, "nije"


def spasi_pokvareni(t):
    """Za omotac koji se ne da parsirati: skida prefiks i zavrsne zagrade; bez prefiksa vraca t."""
    s = t.strip()
    n = POCETAK_RX.sub("", s, count=1)
    if n == s:
        return t
    n = re.sub(r"^\s*" + _Q, "", n, count=1)
    n = re.sub(r"(?:" + _Q + r")?\s*\}+\s*$", "", n)
    return odescapiraj_tekst(n.strip())
