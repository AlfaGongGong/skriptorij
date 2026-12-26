"""Kartice blokova: konkretne greske, EN izvornik, rucni ispravak, ponovni prijevod."""
import hashlib
import json
import logging
import re
from pathlib import Path

from bs4 import BeautifulSoup
from flask import jsonify, request

from config.settings import CHECKPOINT_BASE_DIR, SHARED_STATS
from utils.chk_pregled import (html_iz_teksta, ocjene_iz, plain_iz_html,
                               tekst_iz_chk, ucitaj_review)
from utils.file_utils import atomic_write_text

logger = logging.getLogger(__name__)
TAGOVI = ["p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote"]
SUFIKSI = (".chk", ".lektura.chk", ".prevod.chk")
NEMA = "Nema zabilježene konkretne greške: niska ocjena je samo dojam AI ocjenjivača."


def _sigurno(x):
    return isinstance(x, str) and bool(x.strip()) and not any(z in x for z in ("/", "\\", "..", "\x00"))


def _cdir(knjiga):
    knjiga = knjiga or SHARED_STATS.get("current_file", "")
    if not knjiga:
        p = Path(CHECKPOINT_BASE_DIR).parent / "last_book.json"
        try:
            from config.settings import PROJECTS_ROOT
            p = Path(PROJECTS_ROOT) / "last_book.json"
            knjiga = json.loads(p.read_text("utf-8")).get("last_book", "")
        except Exception:
            return None
    s = Path(knjiga).stem
    s = re.sub(r"^(?:PREVEDENO_)+", "", s, flags=re.I)
    s = re.sub(r"(?:_PREVEDENO|_STYLED)+$", "", s, flags=re.I)
    clean = re.sub(r"[^a-zA-Z0-9_-]", "", s)
    d = Path(CHECKPOINT_BASE_DIR) / ("_skr_" + clean) / "checkpoints"
    return d if clean and d.is_dir() else None


def _json(p):
    try:
        d = json.loads(p.read_text("utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _citaj(cdir, stem):
    for suf in SUFIKSI:
        p = cdir / (stem + suf)
        if p.is_file():
            return p, p.read_text("utf-8", errors="replace")
    return None, ""


def _tijelo(raw):
    t = re.sub(r"^\s*<!--\s*chunk_sha[^>]*-->\s*", "", raw)
    try:
        t = tekst_iz_chk(t) if t else ""
    except Exception:
        pass
    return t


def _en(cdir, stem, raw, kes):
    m = re.match(r"(.*)_blok_(\d+)$", stem)
    if not m:
        return ""
    ime, i = m.group(1), int(m.group(2))
    if ime not in kes:
        fs = [f for f in (cdir / "izvor_en").glob("*.en")
              if f.name == ime + ".en" or f.name.endswith("__" + ime + ".en")]
        kes[ime] = []
        if len(fs) == 1:
            from core.chunking import chunk_html
            kes[ime] = chunk_html(fs[0].read_text("utf-8", errors="ignore"), 500)
    ch = kes[ime]
    h = re.search(r"chunk_sha:(?:v2:[a-f0-9]*:[a-f0-9]*:)?([a-f0-9]+)", raw)
    if h:
        for c in ch:
            if hashlib.sha256(c.encode("utf-8")).hexdigest()[:16] == h.group(1):
                return plain_iz_html(c)
    return plain_iz_html(ch[i]) if i < len(ch) else ""


def _nepreveden(tijelo):
    return "[[NEPREVEDENO" in tijelo or not plain_iz_html(tijelo)


def _analiza(cdir, stem, ctx):
    from core.quality import _izracunaj_heuristicki_score

    raw = _citaj(cdir, stem)[1]
    t = _tijelo(raw)
    hr = plain_iz_html(t)
    en = _en(cdir, stem, raw, ctx["en"])
    ocjena = ctx["ocjene"].get(stem)
    if _nepreveden(t):
        return {"razlozi": ["Blok NIJE preveden"], "isjecak": en[:220], "neprevedeno": True, "ocjena": ocjena}
    razlozi, isjecak = [], ""
    rucno = ocjena is not None and ocjena >= 10
    if not rucno:
        v = ctx["ver"].get(stem) or ctx["ver"].get(stem + ".chk") or {}
        for g in (v.get("greske") or []) if isinstance(v, dict) else []:
            if not isinstance(g, dict):
                continue
            frag = str(g.get("hr_fragment") or "").strip()
            if frag and frag not in hr:
                continue
            razlozi.append("Verifikator: %s%s" % (g.get("tip", "greška"), (" → „%s“" % frag[:90]) if frag else ""))
            isjecak = isjecak or frag[:220]
        razlozi += [r for r in _izracunaj_heuristicki_score(t)[1] if r != "Bez heurističkih problema"]
        if en and len(hr) < 0.75 * len(en):
            razlozi.append("Vjerojatno fali tekst: prijevod je %d%% duljine izvornika" % round(100 * len(hr) / len(en)))
        st = ctx["status"].get(stem) or {}
        if isinstance(st, dict) and st.get("razlog") and (ocjena or 0) < 8.5:
            razlozi.append("AI ocjenjivač: " + str(st["razlog"]))
        if ctx["rev"].get(stem):
            razlozi.append("Označeno: " + str(ctx["rev"][stem])[:200])
    return {"razlozi": razlozi[:6], "isjecak": isjecak or hr[:140], "neprevedeno": False, "ocjena": ocjena}


def _ctx(cdir):
    return {"en": {}, "ocjene": ocjene_iz(cdir), "ver": _json(cdir / "quality_verifier.json"),
            "status": _json(cdir / "quality_status.json"),
            "rev": {x["stem"]: x.get("reason", "") for x in ucitaj_review(cdir)}}


def popis():
    cdir = _cdir(request.args.get("book", ""))
    if cdir is None:
        return jsonify({"ok": False, "greska": "Nema aktivne knjige"}), 404
    ctx, out = _ctx(cdir), {}
    stemovi = set(ctx["ocjene"]) | {f.stem for f in cdir.glob("*_blok_*.chk")
                                    if not f.name.endswith((".prevod.chk", ".lektura.chk"))}
    for s in stemovi:
        try:
            out[s] = _analiza(cdir, s, ctx)
        except Exception:
            logger.exception("[blokovi] analiza %s", s)
    return jsonify({"ok": True, "blokovi": out, "nema": NEMA})


def _listovi(t):
    soup = BeautifulSoup(t, "html.parser")
    return soup, [e for e in soup.find_all(TAGOVI) if not e.find(TAGOVI)]


def detalj():
    cdir, stem = _cdir(request.args.get("book", "")), request.args.get("blok", "")
    if cdir is None or not _sigurno(stem):
        return jsonify({"ok": False, "greska": "Neispravna knjiga ili blok"}), 400
    ctx = _ctx(cdir)
    a = _analiza(cdir, stem, ctx)
    raw = _citaj(cdir, stem)[1]
    t = _tijelo(raw)
    listovi = _listovi(t)[1]
    if a["neprevedeno"]:
        odlomci = [""]
    else:
        odlomci = [e.get_text() for e in listovi] or [plain_iz_html(t)]
    return jsonify({"ok": True, "en": _en(cdir, stem, raw, ctx["en"]), "odlomci": odlomci, **a})


def _ocjena(cdir, stem, v):
    from api.routes.qualities import _write_quality_scores

    p = cdir / "quality_scores.json"
    d = _json(p)
    if v is None:
        d.pop(stem, None)
    else:
        d[stem] = v
    _write_quality_scores(p, d)
    ss = SHARED_STATS.get("quality_scores")
    if isinstance(ss, dict):
        if v is None:
            ss.pop(stem, None)
        elif stem in ss:
            ss[stem] = v


def spremi():
    from api.routes.qualities import _revizija_brava
    from core.chk_cilj import sa_zaglavljem

    d = request.get_json(silent=True) or {}
    cdir, stem, novi = _cdir(d.get("book", "")), d.get("blok", ""), d.get("odlomci")
    if cdir is None or not _sigurno(stem) or not isinstance(novi, list) or not all(isinstance(x, str) for x in novi):
        return jsonify({"ok": False, "greska": "Neispravni podaci"}), 400
    spojeno = "\n\n".join(x for x in novi if x.strip())
    if not spojeno or "NEPREVEDENO" in spojeno or re.search(r"<\s*script", spojeno, re.I):
        return jsonify({"ok": False, "greska": "Tekst je prazan ili neispravan"}), 400
    with _revizija_brava():
        p, raw = _citaj(cdir, stem)
        t = _tijelo(raw)
        soup, listovi = _listovi(t)
        if listovi and not _nepreveden(t) and len(listovi) == len(novi):
            for e, n in zip(listovi, novi):
                if n != e.get_text():
                    e.string = n
            html = str(soup)
        else:
            html = html_iz_teksta(spojeno)
        if p is not None:
            (cdir / "_rucni_backup").mkdir(exist_ok=True)
            atomic_write_text(cdir / "_rucni_backup" / p.name, raw, encoding="utf-8")
            html = sa_zaglavljem(p, html)
        atomic_write_text(cdir / (stem + ".chk"), html, encoding="utf-8")
        _ocjena(cdir, stem, 10.0)
        rp = cdir / "human_review.json"
        if rp.exists():
            ostalo = [x for x in ucitaj_review(cdir) if x.get("stem") != stem]
            atomic_write_text(rp, json.dumps(ostalo, ensure_ascii=False, indent=2), encoding="utf-8")
    return jsonify({"ok": True})


def ponovo():
    from api.routes.qualities import _revizija_brava

    d = request.get_json(silent=True) or {}
    cdir, stem = _cdir(d.get("book", "")), d.get("blok", "")
    if cdir is None or not _sigurno(stem):
        return jsonify({"ok": False, "greska": "Neispravni podaci"}), 400
    if not _en(cdir, stem, _citaj(cdir, stem)[1], {}):
        return jsonify({"ok": False, "greska": "Nema spremljenog engleskog izvornika, blok ne diram"}), 409
    with _revizija_brava():
        cilj = cdir / "_ponovo_backup"
        cilj.mkdir(exist_ok=True)
        for suf in SUFIKSI:
            p = cdir / (stem + suf)
            if p.is_file():
                p.replace(cilj / p.name)
        _ocjena(cdir, stem, None)
    return jsonify({"ok": True})


def rute(app):
    for put, fn, m in (("/api/blokovi", popis, "GET"), ("/api/blokovi/detalj", detalj, "GET"),
                       ("/api/blokovi/spremi", spremi, "POST"), ("/api/blokovi/ponovo", ponovo, "POST")):
        app.add_url_rule(put, endpoint="blokovi_" + fn.__name__, view_func=fn, methods=[m])
