"""T04 (R8-20): ocjenjivanje, chunking i kalkovi (bez mreze i AI poziva)."""
import asyncio

import pytest

from core import chunking as ch
from core import quality as q
from core.kalkovi.engine import KalkoviEngine
from core.kalkovi.pleonazmi import PLEONAZMI

PROZA = (
    "Marko je polako otvorio stara drvena vrata i zakoračio u hladnu kuhinju. "
    "Na stolu je stajala šalica kave koju nitko nije dotaknuo od jutra."
)


def _ocijeni(tekst, odgovor, **kw):
    """Vraca (ocjena, meta, pozivi) s laznim ocjenjivacem."""
    pozivi, meta = [], {}

    async def motor(prompt, idx, **k):
        pozivi.append(prompt)
        if isinstance(odgovor, Exception):
            raise odgovor
        return odgovor, "lazni"

    ocjena = asyncio.run(
        q._scoruj_kvalitetu(tekst, motor, kw.pop("idx", 1), "ch1", meta_out=meta, **kw)
    )
    return ocjena, meta, pozivi


# --- ocjenjivanje ---------------------------------------------------------

def test_prazan_i_engleski_tekst_dobivaju_najnizu_ocjenu():
    assert q.ocijeni_kvalitet("") == 1.0
    engleski = "The man walked into the room and he looked at the window for a long time. " * 3
    assert q.ocijeni_kvalitet(engleski) == 1.0


def test_cista_proza_prolazi_a_kalk_snizava():
    cista = q.ocijeni_kvalitet(PROZA)
    assert cista >= 9.0
    assert q.ocijeni_kvalitet(PROZA + " Bio je u stanju da to učini.") < cista


def test_ocjena_iz_json_odgovora_s_ugnijezdenim_kriterijima():
    raw = 'Evo: {"ocjena": "7,5", "kriteriji": {"jezik": 7}} kraj'
    ocjena, meta, pozivi = _ocijeni(PROZA, raw, izvornik="Mark opened the door.")
    assert len(pozivi) == 1 and "IZVORNIK (EN" in pozivi[0]
    assert meta["status"] == "ai_ok" and meta["ai"] == 7.5
    assert ocjena == round(meta["heur"] * 0.25 + 7.5 * 0.75, 1)


@pytest.mark.parametrize("odgovor", [None, "nema ocjene", RuntimeError("pao")])
def test_bez_ai_ocjene_najvise_osam(odgovor):
    ocjena, meta, _ = _ocijeni(PROZA, odgovor)
    assert meta["status"] == "heur_only" and ocjena <= 8.0


def test_paratekst_ne_trosi_ai_poziv():
    ocjena, meta, pozivi = _ocijeni("<p>Copyright 2020. ISBN 123.</p>", "x")
    assert ocjena == 10.0 and meta["status"] == "nonprose" and not pozivi


def test_uzorkovanje_cistih_blokova(monkeypatch):
    monkeypatch.setenv("BOOKLYFI_OCJENA_SVAKI", "3")
    _, meta, pozivi = _ocijeni(PROZA, '{"ocjena": 9}', idx=1, uzorkuj=True)
    assert meta["status"] == "heur_uzorak" and not pozivi
    _, meta, pozivi = _ocijeni(PROZA, '{"ocjena": 9}', idx=3, uzorkuj=True)
    assert meta["status"] == "ai_ok" and len(pozivi) == 1


def test_sazetak_ocjena_prihvaca_oba_oblika():
    s = q.quality_summary({"a": 9.0, "b": {"score": 8.2}, "c": 5.0, "d": 2.0, "e": "x"})
    assert (s["total"], s["excellent"], s["good"], s["poor"], s["critical"]) == (4, 1, 1, 1, 1)
    assert q.quality_summary({})["has_data"] is False


# --- chunking -------------------------------------------------------------

def _rijeci(html):
    from bs4 import BeautifulSoup

    return BeautifulSoup(html, "html.parser").get_text(" ", strip=True).split()


def test_dugi_odlomak_se_reze_bez_gubitka_i_cuva_oznake():
    ulaz = "<p>" + "Ovo je <em>jedna</em> kratka rečenica. " * 20 + "</p>"
    blokovi = ch.chunk_html(ulaz, max_words=20)
    assert len(blokovi) > 1
    assert all(len(_rijeci(b)) <= 20 for b in blokovi)
    assert sum((_rijeci(b) for b in blokovi), []) == _rijeci(ulaz)
    assert "".join(blokovi).count("<em>jedna</em>") == 20


def test_slika_sidro_i_entiteti_ostaju():
    ulaz = '<p><a id="s1"></a>Tom &amp; Jerry idu.</p><img src="a.png"/><hr/>'
    spojeno = "".join(ch.chunk_html(ulaz, max_words=2))
    for dio in ('id="s1"', "a.png", "<hr", "&amp;"):
        assert dio in spojeno


def test_entiteti_ne_kvare_oznake_pri_rezanju():
    ulaz = '<div class="x"><p class="y"><em>a</em> Tom &amp; Jerry &lt;3 idu kući.</p></div>'
    spojeno = "".join(ch.chunk_html(ulaz, max_words=2))
    assert _rijeci(spojeno) == _rijeci(ulaz)
    assert spojeno.count("<em>a</em>") == 1
    assert spojeno.count('<p class="y">') == spojeno.count("</p>")


def test_blok_bez_rijeci_se_spaja_sa_susjednim():
    blokovi = ch.chunk_html('<img src="a.png"/><p>jedan dva</p><p>tri četiri</p>', max_words=2)
    assert all(_rijeci(b) for b in blokovi)


def test_provjera_sacuvanosti_baca_gresku():
    with pytest.raises(ch.ChunkingError):
        ch._provjeri_sacuvanost("<p>jedan dva</p>", ["<p>jedan</p>"])


def test_kontekstni_prozor():
    blokovi = ["<p>Prva. Druga. Treća.</p>", "<p>Sredina.</p>", "<p>Četvrta. Peta.</p>"]
    assert ch.get_context_window(None, blokovi, 1, "x") == ("Druga. Treća.", "Četvrta.")


# --- kalkovi --------------------------------------------------------------

def test_kalk_cuva_veliko_slovo_oznake_i_glosar():
    e = KalkoviEngine([(r"\blijep\b", "krasan")])
    izlaz, n = e.primijeni('<p title="lijep">Lijep dan, lijep grad.</p>')
    assert izlaz == '<p title="lijep">Krasan dan, krasan grad.</p>' and n == 2
    assert e.primijeni("Lijep Brijeg", glosar={"Lijep Brijeg": None}) == ("Lijep Brijeg", 0)


def test_neispravan_reload_ne_prazni_engine():
    e = KalkoviEngine([(r"\ba\b", "b")])
    e.reload([("(", "x"), ("samo",)])
    assert e.broj_patterna == 1 and e.primijeni("a")[0] == "b"


def test_dinamicki_kalk_samo_cijela_rijec():
    e = KalkoviEngine([("dan", "noć", "dinamicki")])
    assert e.primijeni("dan danas")[0] == "noć danas"


def test_pleonazmi_iz_stvarnih_pravila():
    e = KalkoviEngine(PLEONAZMI)
    assert e.primijeni("Vratio se natrag kući.")[0] == "Vratio se kući."
