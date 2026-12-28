"""Ispravak pojedinacnih nepostojecih rijeci prije kapija."""
import asyncio
import json
import logging
import os
import re

from core.oov_kapija import _nepoznate, rijeci

logger = logging.getLogger(__name__)
MAX_RIJECI = 25
_DNEVNIK = logging.getLogger("skriptorij.audit")  # warning ide u logs/sistem_*.log
_OZNAKE = re.compile(r"(<!--.*?-->|<[^>]*>)", re.S)
_SUSTAV = (
    "Ti si hrvatski lektor. Dobit ces rijeci iz prijevoda kojih nema u rjecniku, s kontekstom i engleskim "
    "izvornikom. Za svaku vrati ispravan hrvatski oblik u istom rodu, broju, padezu i vremenu. Ako je rijec "
    "ispravna (dijalekt, stari ili izmisljeni naziv), vrati je nepromijenjenu. Odgovori samo JSON objektom "
    '{"rijec": "ispravak"}.'
)


def _sumnjive(izvor, glosar, finalno):
    poznato = {w.lower() for w in rijeci(izvor)} | {w.lower() for w in rijeci(str(glosar or ""))}
    kand = sorted({w for w in rijeci(finalno) if len(w) >= 3 and w.islower() and w not in poznato})
    return sorted(_nepoznate(kand)) if kand else []


def _zamijeni(html, stara, nova):
    rx = re.compile(r"(?<![\w'’])" + re.escape(stara) + r"(?![\w'’])")
    return "".join(d if i % 2 else rx.sub(lambda m: nova, d) for i, d in enumerate(_OZNAKE.split(html)))


async def dotjeraj(engine, izvor, finalno, glosar, file_name, chunk_idx):
    """Vraca popravljeni tekst; pri bilo kojoj gresci vraca ulaz."""
    if not finalno or "NEPREVEDENO" in finalno or os.environ.get("BOOKLYFI_DOTJERAJ", "1") == "0":
        return finalno
    try:
        lose = await asyncio.to_thread(_sumnjive, izvor, glosar, finalno)
        if not lose:
            return finalno
        if len(lose) > MAX_RIJECI:
            _DNEVNIK.warning("[%s] Blok %s: dotjerivanje preskoceno, %d nepoznatih", file_name, chunk_idx, len(lose))
            return finalno  # posao OOV kapije
        broj = 0
        tekst = " ".join(_OZNAKE.sub(" ", finalno).split())
        stavke = []
        for w in lose:
            i = max(tekst.find(w), 0)
            stavke.append("- %s | %s" % (w, tekst[max(0, i - 80):i + 80]))
        en = " ".join(_OZNAKE.sub(" ", izvor or "").split())[:3000]
        raw, _ = await engine._call_ai_engine(
            "RIJECI:\n%s\n\nIZVORNIK:\n%s" % ("\n".join(stavke), en), chunk_idx,
            uloga="KOREKTOR", filename=file_name, sys_override=_SUSTAV)
        m = re.search(r"\{.*\}", raw or "", re.S)
        ispravci = json.loads(m[0]) if m else {}
        for stara, nova in ispravci.items():
            if stara not in lose or not isinstance(nova, str):
                continue
            nova = nova.strip()
            if not nova or nova == stara or len(nova.split()) > 4 or re.search(r"[<>&{}]", nova):
                continue
            if await asyncio.to_thread(_nepoznate, sorted({w.lower() for w in rijeci(nova)})):
                continue
            finalno = _zamijeni(finalno, stara, nova)
            broj += 1
            _DNEVNIK.warning("[%s] Blok %s: dotjerano %s -> %s", file_name, chunk_idx, stara, nova)
            engine.log("[%s] Blok %s: dotjerano %s -> %s" % (file_name, chunk_idx, stara, nova), "tech")
        _DNEVNIK.warning("[%s] Blok %s: dotjerivanje: nepoznatih %d, ispravljeno %d", file_name, chunk_idx, len(lose), broj)
    except Exception as e:
        _DNEVNIK.warning("dotjerivanje preskoceno: %s: %s", type(e).__name__, e)
    return finalno
