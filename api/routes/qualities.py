# api/routes/quality.py
"""
Rute za quality scores — dohvat i prikaz po blokovima i fajlovima.
"""

from utils.file_utils import atomic_write_text
import contextlib
import json
import logging
from pathlib import Path

from flask import Blueprint, jsonify, request

from config.settings import (
    CHECKPOINT_BASE_DIR,
    INPUT_DIR,
    SHARED_CONTROLS,
    SHARED_STATS,
)

bp = Blueprint("quality_routes", __name__)
logger = logging.getLogger(__name__)


def _aktivna_chk() -> Path | None:
    """P05: checkpoints mapa aktivne knjige ili None. Nikad najnovija tudja."""
    sd = SHARED_STATS.get("skr_dir", "")
    if sd and Path(sd).name.startswith("_skr_") and Path(sd).is_dir():
        return Path(sd) / "checkpoints"
    from app import _aktivna_knjiga, _chk_dir

    return _chk_dir(_aktivna_knjiga())


def _get_quality_cache_path() -> Path | None:
    d = _aktivna_chk()
    p = d / "quality_scores.json" if d else None
    return p if p and p.exists() else None


def _get_metrics_path() -> Path | None:
    d = _aktivna_chk()
    p = d / "quality_metrics.json" if d else None
    return p if p and p.exists() else None


@bp.route("/api/quality_scores")
def get_quality_scores():
    """
    Vraća quality scores za aktivan projekt.
    Response:
    {
      "scores": {"stem": score, ...},
      "summary": {avg, min, max, total, excellent, good, poor, critical, pct_print_ready},
      "by_file": {"filename": {avg, count, blocks: [{stem, score}]}},
      "has_data": bool
    }
    """
    try:
        from core.quality import quality_summary

        cache_path = _get_quality_cache_path()
        if not cache_path:
            return jsonify(
                {
                    "scores": {},
                    "summary": {},
                    "by_file": {},
                    "has_data": False,
                    "message": "Nema quality scores podataka. Pokreni obradu prvo.",
                }
            )

        scores = json.loads(cache_path.read_text("utf-8"))
        if not scores:
            return jsonify(
                {"scores": {}, "summary": {}, "by_file": {}, "has_data": False}
            )

        summary = quality_summary(scores)

        # Grupiši po fajlu
        by_file: dict = {}
        for stem, score in sorted(scores.items()):
            parts = stem.split("_blok_")
            file_name = parts[0] if len(parts) == 2 else stem
            if file_name not in by_file:
                by_file[file_name] = {"blocks": [], "total_score": 0.0, "count": 0}
            by_file[file_name]["blocks"].append(
                {"stem": stem, "score": round(score, 1)}
            )
            by_file[file_name]["total_score"] += score
            by_file[file_name]["count"] += 1

        # Izračunaj avg po fajlu
        for fn in by_file:
            cnt = by_file[fn]["count"]
            by_file[fn]["avg"] = (
                round(by_file[fn]["total_score"] / cnt, 2) if cnt else 0.0
            )
            del by_file[fn]["total_score"]
            # Sortiraj blokove po indeksu
            by_file[fn]["blocks"].sort(key=lambda x: x["stem"])

        # F3c: metrike (ako quality_metrics.json postoji)
        metrics_data = {}
        metrics_summary = {"OK": 0, "REVIEW": 0, "REJECT": 0, "TRUNCATED": 0}
        mp = _get_metrics_path()
        if mp:
            try:
                metrics_data = json.loads(mp.read_text("utf-8"))
                for m in metrics_data.values():
                    cls = m.get("quality_class", "?")
                    if cls in metrics_summary:
                        metrics_summary[cls] += 1
            except Exception:
                metrics_data = {}

        return jsonify(
            {
                "scores": scores,
                "summary": summary,
                "by_file": by_file,
                "metrics": metrics_data,
                "metrics_summary": metrics_summary,
                "has_data": True,
                "source": str(cache_path),
            }
        )

    except Exception as e:
        logger.error("quality_scores greška: %s", e, exc_info=True)
        return jsonify(
            {
                "error": "Interna greška pri učitavanju quality scores.",
                "has_data": False,
            }
        ), 500


@bp.route("/api/quality_scores/file/<path:file_name>")
def get_quality_for_file(file_name):
    """Vraća quality scores samo za jedan fajl."""
    try:
        from core.quality import quality_summary

        cache_path = _get_quality_cache_path()
        if not cache_path:
            return jsonify({"error": "Nema podataka"}), 404

        scores = json.loads(cache_path.read_text("utf-8"))
        import re as _re

        _uzorak = _re.compile(
            r"^" + _re.escape(file_name) + r"(\.x?html?)?_blok_\d+$", _re.IGNORECASE
        )
        file_scores = {
            k: v for k, v in scores.items() if k == file_name or _uzorak.match(k)
        }

        return jsonify(
            {
                "file": file_name,
                "scores": file_scores,
                "summary": quality_summary(file_scores),
            }
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp.route("/api/quality_scores/send_to_fix", methods=["POST"])
def send_to_fix_route():
    """
    Dohvata listu loših blokova i pokreće send_to_fix na njima.
    POST body (opcionalno): {"threshold": 6.5}
    Delegira na /api/fix/bad_blocks koji pokreće thread.
    """

    # Delegiraj na processing route koji zna za threading
    try:
        data = request.get_json(silent=True) or {}
        threshold = float(data.get("threshold", 6.5))

        cache_path = _get_quality_cache_path()
        if not cache_path:
            return jsonify({"error": "Nema quality scores podataka"}), 404

        scores = json.loads(cache_path.read_text("utf-8"))
        losi = {k: v for k, v in scores.items() if v < threshold}

        return jsonify(
            {
                "losi_blokovi": len(losi),
                "threshold": threshold,
                "preporuka": (
                    "Pokreni /api/fix/bad_blocks POST s istim book i threshold parametrima"
                    if losi
                    else "Nema loših blokova"
                ),
                "blokovi": list(losi.keys())[:20],  # Max 20 u preview
            }
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ─── PATCH v4: Dodaj u api/routes/qualities.py (ili processing.py) ────────────


@bp.route("/api/fix/marked_blocks", methods=["POST"])
def fix_marked_blocks():
    """
    FIX 2: Korisnik ručno označava blokove u UI i šalje ih ovdje.
    Backend briše njihove .chk fajlove i pokreće retro samo za njih.

    POST body:
        {"book": "knjiga.epub", "stems": ["chapter002.html_blok_3", ...]}
    """
    try:
        data = request.get_json(silent=True) or {}
        book = data.get("book") or SHARED_STATS.get("current_file", "")
        stems = data.get("stems", [])
        model = data.get("model", SHARED_STATS.get("active_engine", "V10_TURBO"))

        if not book:
            return jsonify({"error": "Nije odabrana knjiga"}), 400
        if not stems:
            return jsonify({"error": "Nema označenih blokova"}), 400

        book = Path(str(book)).name
        if not isinstance(stems, list) or any(
            not isinstance(x, str) or not x or "/" in x or "\\" in x or ".." in x
            for x in stems
        ):
            return jsonify({"error": "Neispravna lista blokova"}), 400

        from app import _chk_dir, _zapamti_knjigu

        chk_dir = _chk_dir(book)
        if chk_dir is None or not chk_dir.exists():
            return jsonify({"error": f"Nema checkpointa za: {book}"}), 404

        # P05: .chk se ne brise; retro dobija samo oznacene blokove
        za_retro = [x for x in stems if (chk_dir / f"{x}.chk").exists()]
        obrisano = 0
        if not za_retro:
            return jsonify(
                {
                    "status": "ok",
                    "obrisano": 0,
                    "poruka": "Nijedan označeni blok nije pronađen u ovoj knjizi.",
                }
            )
        _zapamti_knjigu(book)

        # Pokreni retro pipeline u pozadini
        import asyncio
        import threading

        SHARED_CONTROLS.update({"pause": False, "stop": False, "reset": False})
        SHARED_STATS.update(
            {
                "status": f"RELEKTURA {len(za_retro)} OZNAČENIH BLOKOVA...",
                "current_file": book,
                "active_engine": model,
                "pct": 0,
            }
        )

        def _run():
            try:
                from core.engine import SkriptorijAllInOne
                from processing.retro import retroaktivna_relektura_v10

                full_path = str(Path(INPUT_DIR) / book)
                eng = SkriptorijAllInOne(
                    full_path, model, SHARED_STATS, SHARED_CONTROLS
                )
                # Učitaj scores
                import json as _j

                qs_path = eng.checkpoint_dir / "quality_scores.json"
                if qs_path.exists():
                    with contextlib.suppress(Exception):
                        SHARED_STATS["quality_scores"] = _j.loads(
                            qs_path.read_text("utf-8")
                        )
                SHARED_STATS["status"] = f"RELEKTURA {len(za_retro)} BLOKOVA..."
                asyncio.run(retroaktivna_relektura_v10(eng, stems_whitelist=za_retro))
                SHARED_STATS["status"] = "RELEKTURA ZAVRŠENA"
                SHARED_STATS["pct"] = 100
            except Exception as exc:
                import traceback as _tb

                SHARED_STATS["status"] = f"RELEKTURA GREŠKA: {exc}"
                SHARED_STATS["live_audit"] = (
                    SHARED_STATS.get("live_audit", "")
                    + f"[MARKED REFIX ERROR] {_tb.format_exc()}"
                )

        threading.Thread(target=_run, daemon=True).start()

        return jsonify(
            {
                "status": "Started",
                "book": book,
                "obrisano": obrisano,
                "stemovi": za_retro,
                "poruka": f"Pokrenuta relektura za {len(za_retro)} označenih blokova",
            }
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp.route("/api/human_review", methods=["GET", "POST"])
def human_review():
    """
    GET  → vraća JSON status ljudske revizije
    POST → sprema bilješku o reviziji

    FIX: Endpoint mora UVIJEK vraćati application/json
    """
    if request.method == "GET":
        try:
            _d = _aktivna_chk()
            review_path = _d / "human_review.json" if _d else None

            if review_path and review_path.exists():
                import json as _j

                items = _j.loads(review_path.read_text("utf-8"))
                return jsonify(
                    {
                        "status": "ok",
                        "review": f"Čovjek je označio {len(items)} blokova za reviziju.",
                        "items": items,
                        "count": len(items),
                    }
                )
            return jsonify(
                {
                    "status": "ok",
                    "review": "Nema blokova za reviziju.",
                    "items": [],
                    "count": 0,
                }
            )
        except Exception as e:
            return jsonify({"error": str(e), "status": "error"}), 500

    # POST — spremi bilješku
    try:
        data = request.get_json(silent=True) or {}
        stem = data.get("stem", "")
        note = data.get("note", "")
        if not stem:
            return jsonify({"error": "Nedostaje stem"}), 400
        import json as _j

        _d = _aktivna_chk()
        if _d is None or not _d.exists():
            return jsonify({"error": "Nema mape aktivne knjige; bilješka nije spremljena."}), 409
        notes_path = _d / "review_notes.json"
        notes = {}
        if notes_path.exists():
            with contextlib.suppress(Exception):
                notes = _j.loads(notes_path.read_text("utf-8"))
        notes[stem] = {"note": note, "ts": __import__("time").time()}
        atomic_write_text(
            notes_path, _j.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return jsonify({"status": "ok", "stem": stem})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ─── FIX FAZA2: Disk-level ažuriranje quality_scores.json ─────────────────────


def _write_quality_scores(cache_path, scores: dict):
    """Atomično piše quality scores na disk."""
    import json as _j

    tmp = cache_path.with_suffix(".tmp")
    tmp.write_text(_j.dumps(scores, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(cache_path)


@bp.route("/api/quality_scores/<path:stem>", methods=["DELETE"])
def delete_quality_score(stem):
    """
    Briše jedan stem iz quality_scores.json na disku.
    Poziva se nakon što korisnik obriše blok u Review tabu.
    """
    try:
        cache_path = _get_quality_cache_path()
        if not cache_path:
            return jsonify({"status": "ok", "note": "Nema cache-a — ništa za brisati"})

        scores = json.loads(cache_path.read_text("utf-8"))
        existed = stem in scores
        scores.pop(stem, None)

        # Ažuriraj i SHARED_STATS u memoriji
        SHARED_STATS.get("quality_scores", {}).pop(stem, None)

        _write_quality_scores(cache_path, scores)

        return jsonify(
            {"status": "ok", "stem": stem, "deleted": existed, "remaining": len(scores)}
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp.route("/api/quality_scores/<path:stem>", methods=["PATCH"])
def patch_quality_score(stem):
    """
    Postavlja score za stem na zadanu vrijednost (default 10.0).
    Poziva se nakon što korisnik ručno sačuva blok u Review tabu.
    Body: {"score": 10.0}  (opcionalno)
    """
    try:
        data = request.get_json(silent=True) or {}
        score = float(data.get("score", 10.0))

        cache_path = _get_quality_cache_path()
        if not cache_path:
            return jsonify({"status": "ok", "note": "Nema cache-a"})

        scores = json.loads(cache_path.read_text("utf-8"))
        scores[stem] = score

        # Ažuriraj i SHARED_STATS u memoriji
        if "quality_scores" not in SHARED_STATS:
            SHARED_STATS["quality_scores"] = {}
        SHARED_STATS["quality_scores"][stem] = score

        _write_quality_scores(cache_path, scores)

        return jsonify({"status": "ok", "stem": stem, "score": score})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


import os
import threading as _th_stil
import time as _t_stil

_STIL_LOCK = _th_stil.Lock()
_STIL_U_TIJEKU = {}
_STIL_ZAVRSENO = {}


def _stil_pocni(kljuc, auto):
    """None = nastavi. Tekst = preskoci: stilizacija te knjige je vec u tijeku, ili je
    AUTOMATSKA pokrenuta za nju prije manje od 10 min (sucelje je znalo slati vise poziva)."""
    with _STIL_LOCK:
        if kljuc in _STIL_U_TIJEKU:
            return "stilizacija za ovu knjigu je vec u tijeku"
        zavrseno = _STIL_ZAVRSENO.get(kljuc, 0)
        # C20 (R18b-8): ponovo prevedena knjiga (novija od zadnje stilizacije) se ne preskace
        novija = os.path.exists(kljuc) and os.path.getmtime(kljuc) > zavrseno
        if auto and _t_stil.time() - zavrseno < 600 and not novija:
            return "automatska stilizacija je nedavno vec odradjena"
        _STIL_U_TIJEKU[kljuc] = _t_stil.time()
    return None


def _stil_kraj(kljuc, uspjeh=True):
    with _STIL_LOCK:
        _STIL_U_TIJEKU.pop(kljuc, None)
        if uspjeh:  # C20 (R18b-8): pad ne smije blokirati novi automatski pokusaj
            _STIL_ZAVRSENO[kljuc] = _t_stil.time()


@bp.route("/api/style_epub", methods=["POST"])
def style_epub_endpoint():
    """
    Jedinstveni endpoint za stilizovanje EPUB-a preko EpubStylerManager-a.
    """
    from flask import request, jsonify
    from config.settings import INPUT_DIR, OUTPUT_DIR, SHARED_STATS
    from epub.manager import EpubStylerManager
    from utils.file_utils import putanja_u_mapi

    data = request.get_json(silent=True) or {}
    audit_msgs = []

    def _log(msg, atype="info"):
        from utils.logging import add_audit
        audit_msgs.append({"msg": msg, "type": atype})
        add_audit(msg, atype, shared_stats=SHARED_STATS)

    epub_path = None
    if "epub_path" in data:
        epub_path = Path(str(data["epub_path"]))
        from config import settings as _cfg

        _dozvoljeno = [Path(OUTPUT_DIR), Path(INPUT_DIR)]
        if getattr(_cfg, "STYLED_DIR", None):
            _dozvoljeno.append(Path(str(_cfg.STYLED_DIR)))
        try:
            _ok = any(b.resolve() in epub_path.resolve().parents for b in _dozvoljeno)
        except OSError:
            _ok = False
        if not _ok:
            return jsonify({"ok": False, "error": "epub_path mora biti u mapi knjiga"}), 400
    elif "file" in data:
        fname = Path(str(data["file"])).name
        stem = Path(fname).stem
        ext = Path(fname).suffix or ".epub"
        
        kandidati = [
            Path(OUTPUT_DIR) / fname,
            Path(INPUT_DIR) / fname,
            Path(OUTPUT_DIR) / f"{stem}_PREVEDENO{ext}",
            Path(INPUT_DIR) / f"{stem}_PREVEDENO{ext}",
            Path(OUTPUT_DIR) / f"{stem}_STYLED{ext}"
        ]
        for c in kandidati:
            if c.exists():
                epub_path = c
                break
    else:
        out_file = SHARED_STATS.get("output_file", "")
        if out_file:
            c = Path(OUTPUT_DIR) / out_file
            if c.exists():
                epub_path = c

    if epub_path is None or not epub_path.exists():
        return jsonify({"ok": False, "error": "EPUB fajl nije pronađen ni na jednoj lokaciji."}), 404

    output_path = data.get("output")
    if output_path:
        output_path = putanja_u_mapi(OUTPUT_DIR, str(output_path))

    options = data.get("options", {})
    _kljuc_stil = str(epub_path.resolve())
    _preskoci = _stil_pocni(_kljuc_stil, bool(data.get("auto")))
    if _preskoci:
        return jsonify({"ok": True, "preskoceno": True, "poruka": _preskoci}), 200

    try:
        result = None
        try:
            manager = EpubStylerManager(epub_path=epub_path, output_path=output_path, log_callback=_log)
            result = manager.stilizuj(options=options)
        finally:
            _stil_kraj(_kljuc_stil, bool(result and result.get("ok")))
        
        result["audit"] = audit_msgs[-30:]
        status_code = 200 if result.get("ok") else 500
        # G20 / DIO 3: odbijanje (knjiga nije prevedena do kraja) nije kvar servera
        if not result.get("ok") and str(result.get("error") or "").startswith("G20:"):
            result["g20"] = True
            result["poruka_korisniku"] = (
                "Stilizacija je zaustavljena da ne nastane engleski EPUB: prijevod nije "
                "potpun ili se nije mogao spojiti. Dovrsi prijevod knjige pa ponovi stilizaciju."
            )
            status_code = 422
        return jsonify(result), status_code

    except Exception as e:
        import traceback
        return jsonify({
            "ok": False,
            "error": f"Interna greška: {type(e).__name__}: {e}",
            "traceback": traceback.format_exc()[-400:],
            "audit": audit_msgs
        }), 500

@bp.route("/api/style_epub/preview_css", methods=["GET"])
def style_epub_preview_css():
    """Vraća Moon+ Reader CSS profil za pregled/download."""
    from pathlib import Path

    from config.settings import OUTPUT_DIR

    fname = request.args.get("file", "")
    if not fname:
        return "Nedostaje ?file= parametar", 400

    css_path = Path(OUTPUT_DIR) / Path(fname).name
    if not css_path.exists() or css_path.suffix != ".css":
        return "CSS fajl nije pronađen", 404

    content_css = css_path.read_text(encoding="utf-8")
    return (
        content_css,
        200,
        {
            "Content-Type": "text/css; charset=utf-8",
            "Content-Disposition": f'attachment; filename="{css_path.name}"',
        },
    )


# REVIZIJA DIO 2/2: rucna revizija sumnjivih blokova (qa_flags i qa_flags_save)
_REV_REZERVNA_BRAVA = _th_stil.Lock()


def _revizija_brava():
    """Brava ocjena pipelinea (_QS_LOCK); rezervna brava ako se pipeline ne moze uvesti."""
    try:
        from processing.pipeline import _QS_LOCK

        return _QS_LOCK
    except Exception:
        return _REV_REZERVNA_BRAVA


def _ime_sigurno(x) -> bool:
    return (
        isinstance(x, str)
        and bool(x.strip())
        and not any(z in x for z in ("/", "\\", "..", "\x00"))
    )


@bp.route("/api/qa_flags")
def qa_flags():
    """
    Sumnjivi blokovi aktivne knjige (ili ?file=<knjiga>): ocjena ispod praga,
    QA-FLAG marker ili stavka u human_review.json. Vraca pun tekst; ocjena 0 ostaje 0.
    """
    import re as _re

    from core.quality import _QUALITY_RESCUE_THRESHOLD
    from utils.chk_pregled import (
        finalni_chk,
        ocjena_broj,
        ocjene_iz,
        plain_iz_html,
        tekst_iz_chk,
        ucitaj_review,
    )

    try:
        file_filter = request.args.get("file", "")
        if file_filter:
            if not _ime_sigurno(file_filter):
                return jsonify({"ok": False, "greska": "Neispravna knjiga"}), 400
            cdir = Path(CHECKPOINT_BASE_DIR) / ("_skr_" + file_filter) / "checkpoints"
        else:
            cdir = _aktivna_chk()
        if cdir is None or not Path(cdir).is_dir():
            return jsonify({"ok": True, "flags": [], "ukupno": 0})

        cdir = Path(cdir)
        knjiga = cdir.parent.name.replace("_skr_", "", 1)
        ocjene = ocjene_iz(cdir)
        review = {x["stem"]: x for x in ucitaj_review(cdir)}
        marker = _re.compile(r"<!-- QA-FLAG: ocjena=([0-9.]+) razlog=([^>]+) -->")

        rezultati = []
        for chk in finalni_chk(cdir):
            stem = chk.stem
            try:
                raw = chk.read_text("utf-8", errors="replace")
            except OSError:
                continue

            ocjena = ocjene.get(stem)
            razlog = ""
            if raw.lstrip().startswith("{"):
                try:
                    d = json.loads(raw)
                except ValueError:
                    d = None
                if isinstance(d, dict):
                    if ocjena is None:
                        for k in ("score", "ocjena", "ukupno"):
                            v = ocjena_broj(d.get(k))
                            if v is not None:
                                ocjena = v
                                break
                    razlog = str(d.get("razlog") or d.get("reason") or "")

            try:
                tekst = tekst_iz_chk(raw)
            except Exception:
                tekst = raw

            m = marker.search(tekst)
            if m:
                if ocjena is None:
                    with contextlib.suppress(ValueError):
                        ocjena = float(m.group(1))
                razlog = razlog or m.group(2).strip()
                tekst = marker.sub("", tekst, count=1).strip()

            stavka = review.get(stem)
            if stavka is not None:
                razlog = razlog or str(stavka.get("reason") or "")
                if ocjena is None:
                    ocjena = ocjena_broj(stavka.get("score"))

            sumnjiv = (
                m is not None
                or stavka is not None
                or (ocjena is not None and ocjena < _QUALITY_RESCUE_THRESHOLD)
            )
            if not sumnjiv:
                continue

            rezultati.append(
                {
                    "knjiga": knjiga,
                    "blok": stem,
                    "fajl": chk.name,
                    "ocjena": ocjena,
                    "razlog": razlog[:500],
                    "tekst": plain_iz_html(tekst),
                    "izvor": (stavka or {}).get("izvor") or ("pipeline" if stavka else ""),
                }
            )

        rezultati.sort(key=lambda x: (x["ocjena"] is None, x["ocjena"] or 0.0))
        return jsonify({"ok": True, "flags": rezultati, "ukupno": len(rezultati)})
    except Exception as e:
        logger.error("qa_flags greška: %s", e, exc_info=True)
        return jsonify({"ok": False, "greska": str(e)}), 500


@bp.route("/api/qa_flags/save", methods=["POST"])
def qa_flags_save():
    """Sprema rucno ispravljen blok: provjera teksta, HTML, ocjena 10.0, stem ispada iz human_review.json."""
    import re as _re

    from utils.chk_pregled import html_iz_teksta, plain_iz_html, tekst_iz_chk

    def _odg(ok, poruka_ili_greska, status=200, **extra):
        kljuc = "poruka" if ok else "greska"
        return jsonify({"ok": ok, kljuc: poruka_ili_greska, **extra}), status

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _odg(False, "Tijelo zahtjeva mora biti JSON objekt", 400)

    knjiga = data.get("knjiga")
    blok = data.get("blok")
    novi_tekst = data.get("tekst")
    if not all(isinstance(x, str) for x in (knjiga, blok, novi_tekst)):
        return _odg(False, "Nedostaju ili su neispravni parametri", 400)
    if not knjiga.strip() or not blok.strip() or not novi_tekst.strip():
        return _odg(False, "Nedostaju parametri", 400)
    if not _ime_sigurno(knjiga) or not _ime_sigurno(blok) or blok.endswith(
        (".prevod", ".lektura")
    ):
        return _odg(False, "Neispravna knjiga ili blok", 400)

    cdir = Path(CHECKPOINT_BASE_DIR) / ("_skr_" + knjiga) / "checkpoints"
    chk_path = cdir / (blok + ".chk")
    if not chk_path.is_file():
        return _odg(False, "Blok ne postoji", 404)

    if _re.search(r"<\s*script", novi_tekst, _re.IGNORECASE):
        return _odg(False, "Tekst ne smije sadržavati <script", 400)
    if "NEPREVEDENO" in novi_tekst:
        return _odg(False, "Tekst sadrži oznaku NEPREVEDENO", 400)

    novi_html = html_iz_teksta(novi_tekst)
    plain_novi = plain_iz_html(novi_html)
    if not plain_novi:
        return _odg(False, "Tekst je prazan", 400)

    try:
        stari = plain_iz_html(
            tekst_iz_chk(chk_path.read_text("utf-8", errors="replace"))
        )
    except Exception:
        stari = ""
    if stari and len(plain_novi) < 0.5 * len(stari) and data.get("potvrdi") is not True:
        return _odg(
            False,
            "Tekst je kraći od polovice izvornog bloka; potvrdi spremanje",
            409,
            potrebna_potvrda=True,
        )

    upozorenja = []
    try:
        with _revizija_brava():
            atomic_write_text(chk_path, novi_html, encoding="utf-8")

            qs_path = cdir / "quality_scores.json"
            scores = {}
            if qs_path.exists():
                try:
                    raw = json.loads(qs_path.read_text("utf-8"))
                    if isinstance(raw, dict):
                        scores = raw
                except ValueError:
                    upozorenja.append("quality_scores.json je bio neispravan")
            scores[blok] = 10.0
            _write_quality_scores(qs_path, scores)

            try:
                aktivna = _aktivna_chk()
                if aktivna is not None and Path(aktivna).resolve() == cdir.resolve():
                    SHARED_STATS.setdefault("quality_scores", {})[blok] = 10.0
            except Exception:
                logger.warning("qa_flags_save: SHARED_STATS nije osvježen", exc_info=True)

            rp = cdir / "human_review.json"
            if rp.exists():
                try:
                    d = json.loads(rp.read_text("utf-8"))
                except ValueError:
                    d = None
                if isinstance(d, list):
                    nove = [
                        x
                        for x in d
                        if not (isinstance(x, dict) and x.get("stem") == blok)
                    ]
                    if len(nove) != len(d):
                        atomic_write_text(
                            rp,
                            json.dumps(nove, ensure_ascii=False, indent=2),
                            encoding="utf-8",
                        )
    except Exception as e:
        logger.error("qa_flags_save greška: %s", e, exc_info=True)
        return _odg(False, f"Spremanje nije uspjelo: {e}", 500)

    return _odg(True, "Sacuvano", 200, ocjena=10.0, upozorenja=upozorenja)


@bp.route("/api/report/<knjiga_id>")
def report_knjiga(knjiga_id):
    """Report za knjigu."""
    import json as _json

    try:
        from core.quality import generiraj_report

        r = generiraj_report(knjiga_id)
        return (
            _json.dumps({"ok": True, "report": r}, ensure_ascii=False),
            200,
            {"Content-Type": "application/json"},
        )
    except Exception as e:
        return (
            _json.dumps({"ok": False, "greska": str(e)}),
            500,
            {"Content-Type": "application/json"},
        )


@bp.route("/api/report")
def report_sve():
    """Report za sve knjige."""
    import json as _json
    from pathlib import Path as _P

    try:
        from core.quality import generiraj_report

        rezultati = []
        for chk_dir in _P(CHECKPOINT_BASE_DIR).glob("_skr_*"):
            if not chk_dir.is_dir():
                continue
            knjiga = chk_dir.name.replace("_skr_", "", 1)
            r = generiraj_report(knjiga)
            if "greska" not in r:
                rezultati.append(r)

        return (
            _json.dumps({"ok": True, "reporti": rezultati}, ensure_ascii=False),
            200,
            {"Content-Type": "application/json"},
        )
    except Exception as e:
        return (
            _json.dumps({"ok": False, "greska": str(e)}),
            500,
            {"Content-Type": "application/json"},
        )


# P2.24: sazetak verifikatora (EN<->HR) za aktivnu knjigu; koristi header indikator
@bp.route("/api/verifier_summary")
def verifier_summary():
    try:
        from core.verifier import sazetak_oznaka

        d = _aktivna_chk()
        qv = d / "quality_verifier.json" if d else None
        if not qv or not qv.exists():
            return jsonify({"has_data": False})
        out = sazetak_oznaka(json.loads(qv.read_text("utf-8")))
        out["has_data"] = out["ukupno"] > 0
        return jsonify(out)
    except Exception as e:
        logger.error("verifier_summary greška: %s", e, exc_info=True)
        return jsonify({"has_data": False})
