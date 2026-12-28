"""Zadnji pokusaj prije oznake [[NEPREVEDENO]]: blok se prevodi odlomak po odlomak.

Kad cijeli blok padne, obicno smeta jedan dio. Ostali se prevode i upisuju, a
oznaka ostaje samo na odlomku koji ni sam ne prolazi (uz EN izvornik u komentaru).
Gasi se s BOOKLYFI_DOVRSI=0.
"""
from __future__ import annotations

import logging
import os
import re

from bs4 import BeautifulSoup, NavigableString

from core.text_utils import _detektuj_en_ostatke, _je_placeholder, _smart_extract

logger = logging.getLogger(__name__)

_LISTOVI = ("p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "td", "th",
            "dt", "dd", "figcaption", "div")
_SLOVO = re.compile(r"[^\W\d_]")
_TAG = re.compile(r"<\s*([a-zA-Z][\w-]*)")
_POKUSAJA = 2
_MAX_PADOVA_ZAREDOM = 3  # nema veze ili kvote: ne vrti dalje


def treba(res, izvor):
    if res is None or "[[NEPREVEDENO" in res:
        return True
    return len(res.strip()) < 50 and len(izvor.strip()) >= 200


async def _prevedi(engine, html, i, file_name, sustav):
    """Vraca prijevod jednog dijela ili None."""
    goli = re.sub(r"<[^>]+>", "", html).strip()
    for _ in range(_POKUSAJA):
        raw, _prov = await engine._call_ai_engine(
            "Engleski tekst za prevod:\n" + html, i, uloga="PREVODILAC",
            filename=file_name, sys_override=sustav, tip_bloka="naracija")
        t = (_smart_extract(raw) or "").strip() if raw else ""
        m = re.fullmatch(r"<p\b[^>]*>(.*)</p>", t, re.S)
        if m and not html.lstrip().startswith("<p"):
            t = m[1].strip()
        if not t or "[[NEPREVEDENO" in t or _je_placeholder(t):
            continue
        if sorted(x.lower() for x in _TAG.findall(t)) != sorted(x.lower() for x in _TAG.findall(html)):
            continue
        duljina = len(re.sub(r"<[^>]+>", "", t))
        if len(goli) > 80 and not 0.6 <= duljina / len(goli) <= 1.8:
            continue
        if len(goli) > 80 and _detektuj_en_ostatke(t) > 0.10:
            continue
        return t
    return None


async def _dio(engine, html, i, file_name, sustav):
    """Cijeli dio; ako ne prodje, a cisti je tekst, po polovicama recenica."""
    t = await _prevedi(engine, html, i, file_name, sustav)
    if t is not None or "<" in html:
        return t
    r = re.split(r"(?<=[.!?\u201d\"])\s+", html.strip())
    if len(r) < 2:
        return None
    pola = len(r) // 2
    a = await _dio(engine, " ".join(r[:pola]), i, file_name, sustav)
    b = await _dio(engine, " ".join(r[pola:]), i, file_name, sustav) if a is not None else None
    return None if a is None or b is None else a + " " + b


async def dovrsi(engine, chunk, i, file_name):
    """Vraca HTML bloka ili None kad nista nije uspjelo (tada ostaje stari put s oznakom)."""
    soup = BeautifulSoup(chunk, "html.parser")
    if not _SLOVO.search(soup.get_text()):
        return chunk  # slika, ornament, broj: nema sto prevoditi
    listovi = [t for t in soup.find_all(_LISTOVI)
               if not t.find(_LISTOVI) and _SLOVO.search(t.get_text())]
    goli_tekst = [s for s in soup.find_all(string=True)
                  if type(s) is NavigableString and _SLOVO.search(s)
                  and not any(p in listovi for p in s.parents)
                  and s.parent.name not in ("style", "script", "title")]
    try:
        sustav = engine._get_prevodilac_prompt(
            glosar_chunk=engine._extract_relevant_glossary(chunk), prev_kraj="", tip_bloka="naracija")
    except Exception:
        logger.exception("dovrsi: prompt")
        sustav = "Prevedi na hrvatski. Sacuvaj HTML oznake. Vrati samo prijevod."
    uspjelo, palo, zaredom = 0, 0, 0
    for n, el in enumerate(listovi + goli_tekst, 1):
        tekstni = isinstance(el, NavigableString)
        html = str(el).strip() if tekstni else el.decode_contents()
        t = None
        if zaredom < _MAX_PADOVA_ZAREDOM and not getattr(engine, "kvota_stop", False):
            t = await _dio(engine, html, i, file_name, sustav)
        if t is None:
            palo, zaredom = palo + 1, zaredom + 1
            oznaka = "[[NEPREVEDENO: blok %d, dio %d]]<!-- EN: %s -->" % (i, n, html.replace("--", "- -"))
            t = oznaka
            engine.log("[%s] Blok %d dio %d ne prolazi: %s" % (file_name, i, n, re.sub(r"<[^>]+>", "", html)[:80]), "warning")
        else:
            uspjelo, zaredom = uspjelo + 1, 0
        if tekstni:
            el.replace_with(BeautifulSoup(t, "html.parser"))
        else:
            el.clear()
            el.append(BeautifulSoup(t, "html.parser"))
    if not uspjelo:
        return None
    engine.log("[%s] Blok %d dovrsen po dijelovima: %d uspjelo, %d palo" % (file_name, i, uspjelo, palo),
               "warning" if palo else "info")
    return str(soup)


async def dovrsi_sve(engine, chunks, results, file_name):
    """Mijenja results na mjestu. Nikad ne baca."""
    if os.environ.get("BOOKLYFI_DOVRSI", "1") == "0":
        return
    kontrole = getattr(engine, "shared_controls", None) or {}
    for i, (res, _eng) in enumerate(results):
        try:
            if kontrole.get("stop"):
                return
            if not treba(res, chunks[i]):
                continue
            novo = await dovrsi(engine, chunks[i], i, file_name)
            if novo is None:
                continue
            results[i] = (novo, "PO_DIJELOVIMA")
            from processing.pipeline import _chk_write
            _chk_write(engine, file_name, i, novo, chunk_for_hash=chunks[i])
        except Exception as e:
            logger.warning("dovrsi preskocen (blok %s): %s: %s", i, type(e).__name__, e)
