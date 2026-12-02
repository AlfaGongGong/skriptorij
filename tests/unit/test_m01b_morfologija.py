import re

from core.kalkovi.glagoli import GLAGOLI
from core.kalkovi.morfologija_blacklist import (
    HALUCINACIJA_WHITELIST,
    HALUCIRANI_OBLICI,
    skeniraj_halucinacije,
)


def _p(s):
    for p, r in GLAGOLI:
        s = re.sub(p, r, s, flags=re.I)
    return s


def test_skener_ne_hvata_obicne_glagole():
    for s in ["davao je novac", "prodavao je robu", "skrivao se", "otkrivao je",
              "pozivao ga je", "predavao je", "pokrivao ga je"]:
        assert skeniraj_halucinacije(s) == [], s


def test_skener_hvata_poznate_bez_duplikata():
    n = skeniraj_halucinacije("Hodavao je i Gledavao.")
    assert [x["oblik"].lower() for x in n] == ["hodavao", "gledavao"]
    assert len(skeniraj_halucinacije("uzdisnuo je")) == 1


def test_whitelist_bez_sukoba():
    assert not (set(HALUCIRANI_OBLICI) & HALUCINACIJA_WHITELIST)


def test_glagoli_bez_duplikata_i_pokrivaju_popis():
    pat = [p for p, _ in GLAGOLI]
    assert len(pat) == len(set(pat))
    for k, v in HALUCIRANI_OBLICI.items():
        if k == "sijedio":
            continue
        assert _p(k) == v, (k, _p(k))


def test_obicni_glagoli_ostaju():
    assert _p("davao je novac") == "davao je novac"
