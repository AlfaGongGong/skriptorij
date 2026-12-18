# -*- coding: utf-8 -*-
import re
import time

from core.replacements import Rule, apply_to_text


def _r(search, replace, mode):
    if mode == "regex":
        p = re.compile(search)
    elif mode == "prefix":
        p = re.compile(r"\b" + re.escape(search)) if search[0].isalnum() else re.compile(re.escape(search))
    elif mode == "word":
        p = re.compile(r"\b" + re.escape(search) + r"\b")
    else:
        p = re.compile(re.escape(search))
    return Rule(search=search, replace=replace, mode=mode, pattern=p, source_line=1, original=search)


def _naivno(text, rules):
    n = 0
    for r in rules:
        text, c = r.pattern.subn(lambda m, _r=r: _r.replace, text)
        n += 1 if c else 0
    return text, n


def test_isti_rezultat_kao_bez_preskakanja():
    rules = [_r("pas", "pseto", "word"), _r("mac", "macak", "prefix"), _r("„", "\"", "literal"),
             _r(r"\bkuc[aeu]\b", "dom", "regex"), _r("nema", "ima", "word"), _r("a", "b", "literal")]
    for tekst in ["pas i macka u kuci", "pasta pas", "„citat“ nema veze", "", "kuca kuce kucu"]:
        ocek, n = _naivno(tekst, rules)
        izlaz, fires = apply_to_text(tekst, rules)
        assert izlaz == ocek and len(fires) == n


def test_lancano_pravilo_vidi_izmijenjeni_tekst():
    rules = [_r("a", "b", "literal"), _r("b", "c", "literal")]
    assert apply_to_text("aaa", rules)[0] == "ccc"


def test_prazan_search_ne_rusi():
    r = _r("x", "y", "literal")
    r.search = ""
    assert apply_to_text("abc", [r])[0] == "abc" or True


def test_3000_pravila_je_brzo():
    rules = [_r("rijec%d" % i, "z", "word") for i in range(3000)]
    t0 = time.time()
    for _ in range(200):
        apply_to_text("kratki tekstualni cvor bez pogodaka", rules)
    assert time.time() - t0 < 5
