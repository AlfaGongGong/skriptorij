"""S15: PDF ulaz: zaglavlja/podnozja, odlomci bez uvlake, rezervna poglavlja (R15b-1, R15b-2, R15b-3)."""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from epub import pdf_ulaz as pu


def _sekcije(stranice):
    return pu.parsiraj_sekcije(pu.stranice_iz_layout("\f".join(stranice)))


def _odlomci(sekcije):
    return [v for s in sekcije for t, v in s["odlomci"] if t == "p"]


def _slovo(n):
    return chr(97 + n % 26) * 3 + chr(97 + (n // 26) % 26) * 2


def test_zaglavlja_i_podnozja_se_izbacuju():
    stranice = []
    for pn in range(1, 9):
        x = _slovo(pn)
        stranice.append("\n".join([
            "MOJA KNJIGA AUTOR",
            "",
            f"    {x} prva recenica stranice je duga i nastavlja se",
            f"nastavak recenice {x} bez uvlake i dalje se nastavlja",
            f"nastavak recenice {x} bez uvlake kraj odlomka",
            "",
            f"    drugi odlomak {x} stranice",
            f"zadnji red {x}",
            "",
            str(pn),
        ]))
    sek = _sekcije(stranice)
    tekst = " ".join(_odlomci(sek))
    assert "MOJA KNJIGA" not in tekst
    assert not re.search(r"\d", tekst)
    assert len(_odlomci(sek)) == 16


def test_rubovi_traze_najmanje_6_stranica():
    stranice = ["ZAGLAVLJE\n\n    tekst stranice " + chr(97 + i) * 5 + "\n" + str(i) for i in range(5)]
    assert pu._ponavljajuci_rubovi(pu.stranice_iz_layout("\f".join(stranice))) == (set(), set())


def test_odlomci_po_praznom_retku_kad_nema_uvlaka():
    linije = []
    for k in range(12):
        x = _slovo(k)
        linije += [
            f"{x} prvi red odlomka {k}",
            f"{x} drugi red odlomka",
            f"{x} treci red odlomka",
            f"{x} cetvrti red odlomka",
            f"{x} zadnji red odlomka",
            "",
        ]
    sek = _sekcije(["\n".join(linije)])
    assert len(_odlomci(sek)) == 12


def test_stari_nacin_s_uvlakom_ostaje_nepromijenjen():
    linije = []
    for k in range(3):
        x = _slovo(k)
        linije.append(f"    {x} prvi red odlomka")
        for j in range(13):
            linije.append(f"{x} red {_slovo(j)} nastavak odlomka")
            if k == 1 and j == 6:
                linije.append("")  # prazan redak usred odlomka se i dalje ignorira
        linije.append("")
    sek = _sekcije(["\n".join(linije)])
    assert len(_odlomci(sek)) == 3


def test_poglavlja_rezervni_uzorak_kad_nema_ornamenta():
    stranice = []
    for pn in range(1, 36):
        x = _slovo(pn)
        linije = []
        if pn == 1:
            linije += ["Chapter 1", ""]
        elif pn == 12:
            linije += ["Chapter 2: The Storm", ""]
        elif pn == 24:
            linije += ["CHAPTER III", "", " " * 20 + "THE END", ""]
        linije += [f"    {x} prva recenica ovdje", f"{x} druga recenica ovdje"]
        stranice.append("\n".join(linije))
    sek = _sekcije(stranice)
    assert len(sek) == 3
    assert [s["broj"] for s in sek] == ["1", "2", "III"]
    assert sek[1]["naslov"] == "The storm"
    assert sek[2]["naslov"] == "The end"


def test_poglavlja_s_ornamentom_i_dalje_rade():
    stranice = ["\n".join([
        " " * 20 + "✦ I ✦",
        "",
        " " * 20 + "PRVO POGLAVLJE",
        "",
        "    prvi odlomak poglavlja nastavlja se ovdje",
        "nastavak odlomka ovdje",
    ])]
    sek = _sekcije(stranice)
    assert len(sek) == 1
    assert sek[0]["broj"] == "I"
    assert sek[0]["naslov"] == "Prvo poglavlje"
