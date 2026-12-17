# -*- coding: utf-8 -*-
"""R10b-9: ASCII replika s oznakom govornika obradjuje se kao replika s hr navodnicima."""
import pytest

from core.tipografija import normaliziraj

SLUCAJEVI = [
    ('<p>"Dobro," rekao je. "Idemo."</p>', "<p>— Dobro, rekao je. — Idemo.</p>"),
    ('<p>"Dobro", rekao je.</p>', "<p>— Dobro — rekao je.</p>"),
    ('<p>"Dobro", rekao je. "Idemo."</p>', "<p>— Dobro — rekao je. — Idemo.</p>"),
    ('<p>"<em>Dobro</em>," rekao je. "Idemo."</p>', "<p>— <em>Dobro</em>, rekao je. — Idemo.</p>"),
]


@pytest.mark.parametrize("ulaz,izlaz", SLUCAJEVI)
def test_ascii_replika(ulaz, izlaz):
    assert normaliziraj(ulaz) == izlaz
    assert normaliziraj(izlaz) == izlaz


@pytest.mark.parametrize("ulaz,izlaz", SLUCAJEVI)
def test_isto_kao_hr_navodnici(ulaz, izlaz):
    hr, otvoren = "", False
    for c in ulaz:
        if c == '"':
            hr += "\u201d" if otvoren else "\u201e"
            otvoren = not otvoren
        else:
            hr += c
    assert normaliziraj(hr) == normaliziraj(ulaz)
