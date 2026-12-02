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
    PROJECTS_ROOT,
    SHARED_CONTROLS,
    SHARED_STATS,
)

bp = Blueprint("quality_routes", __name__)
logger = logging.getLogger(__name__)


def _get_quality_cache_path() -> Path | None:
    """Pronalazi quality_scores.json za aktivni ili zadnji projekt."""
    import re as _re

    # L3b: tocna mapa aktivne knjige (objavljuje engine)
    _sd = SHARED_STATS.get("skr_dir", "")
    if _sd:
        _c = Path(_sd) / "checkpoints" / "quality_scores.json"
        if _c.exists():
            return _c

    # 1. Aktivni output_file → stem → _skr_{stem}/checkpoints/
    output_file = SHARED_STATS.get("output_file", "")
    if output_file:
        stem = _re.sub(r"[^a-zA-Z0-9_\-]", "", Path(output_file).stem)
        candidate = (
            CHECKPOINT_BASE_DIR / f"_skr_{stem}" / "checkpoints" / "quality_scores.json"
        )
        if candidate.exists():
            return candidate

    # 2. Aktivna knjiga iz SHARED_STATS
    current = SHARED_STATS.get("current_file", "")
    if current:
        stem = _re.sub(r"[^a-zA-Z0-9_\-]", "", Path(current).stem)
        candidate = (
            CHECKPOINT_BASE_DIR / f"_skr_{stem}" / "checkpoints" / "quality_scores.json"
        )
        if candidate.exists():
            return candidate

    # 3. Najnoviji _skr_ direktorij
    if CHECKPOINT_BASE_DIR.exists():
        skr_dirs = sorted(
            CHECKPOINT_BASE_DIR.glob("_skr_*"),
            key=lambda d: d.stat().st_mtime,
            reverse=True,
        )
        for skr in skr_dirs:
            qs = skr / "checkpoints" / "quality_scores.json"
            if qs.exists():
                return qs

    return None


def _get_metrics_path() -> Path | None:
    """Pronalazi quality_metrics.json za aktivni ili zadnji projekt."""
    import re as _re

    output_file = SHARED_STATS.get("output_file", "")
    if output_file:
        stem = _re.sub(r"[^a-zA-Z0-9_\-]", "", Path(output_file).stem)
        candidate = (
            CHECKPOINT_BASE_DIR
            / f"_skr_{stem}"
            / "checkpoints"
            / "quality_metrics.json"
        )
        if candidate.exists():
            return candidate

    current = SHARED_STATS.get("current_file", "")
    if current:
        stem = _re.sub(r"[^a-zA-Z0-9_\-]", "", Path(current).stem)
        candidate = (
            CHECKPOINT_BASE_DIR
            / f"_skr_{stem}"
            / "checkpoints"
            / "quality_metrics.json"
        )
        if candidate.exists():
            return candidate

    qs_path = _get_quality_cache_path()
    if qs_path:
        candidate = qs_path.parent / "quality_metrics.json"
        if candidate.exists():
            return candidate
    return None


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
        file_scores = {k: v for k, v in scores.items() if k.startswith(file_name)}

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

        import re as _re

        clean = _re.sub(r"[^a-zA-Z0-9_\-]", "", Path(book).stem)
        chk_dir = Path(PROJECTS_ROOT) / f"_skr_{clean}" / "checkpoints"

        if not chk_dir.exists():
            return jsonify({"error": f"Checkpoint dir nije pronađen: {chk_dir}"}), 404

        # Briši .chk fajlove za označene stemove
        obrisano = 0
        za_retro = []
        for stem in stems:
            chk = chk_dir / f"{stem}.chk"
            if chk.exists():
                try:
                    chk.unlink()
                    obrisano += 1
                    za_retro.append(stem)
                except Exception:
                    pass
            # Ukloni iz quality_scores
            SHARED_STATS.get("quality_scores", {}).pop(stem, None)

        if not za_retro:
            return jsonify(
                {
                    "status": "ok",
                    "obrisano": 0,
                    "poruka": "Nijedan .chk fajl nije pronađen — možda već obrisani.",
                }
            )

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
                asyncio.run(retroaktivna_relektura_v10(eng, force=True, only_bad=False))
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
                "poruka": f"Pokrenuta relektura za {obrisano} označenih blokova",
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
            book = SHARED_STATS.get("current_file", "")
            import re as _re

            clean = _re.sub(r"[^a-zA-Z0-9_\-]", "", Path(book).stem) if book else ""
            review_path = (
                Path(PROJECTS_ROOT)
                / f"_skr_{clean}"
                / "checkpoints"
                / "human_review.json"
                if clean
                else None
            )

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
        # Spremi bilješku u notes fajl
        book = SHARED_STATS.get("current_file", "")
        import json as _j
        import re as _re

        clean = _re.sub(r"[^a-zA-Z0-9_\-]", "", Path(book).stem) if book else ""
        if clean:
            notes_path = (
                Path(PROJECTS_ROOT)
                / f"_skr_{clean}"
                / "checkpoints"
                / "review_notes.json"
            )
            notes = {}
            if notes_path.exists():
                with contextlib.suppress(Exception):
                    notes = _j.loads(notes_path.read_text("utf-8"))
            notes[stem] = {"note": note, "ts": __import__("time").time()}
            atomic_write_text(notes_path, 
                _j.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8"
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
        if auto and _t_stil.time() - _STIL_ZAVRSENO.get(kljuc, 0) < 600:
            return "automatska stilizacija je nedavno vec odradjena"
        _STIL_U_TIJEKU[kljuc] = _t_stil.time()
    return None


def _stil_kraj(kljuc):
    with _STIL_LOCK:
        _STIL_U_TIJEKU.pop(kljuc, None)
        _STIL_ZAVRSENO[kljuc] = _t_stil.time()


@bp.route("/api/style_epub", methods=["POST"])
def style_epub_endpoint():
    """
    Jedinstveni endpoint za stilizovanje EPUB-a preko EpubStylerManager-a.
    """
    from flask import request, jsonify
    from config.settings import INPUT_DIR, OUTPUT_DIR, SHARED_STATS
    from epub.manager import EpubStylerManager

    data = request.get_json(silent=True) or {}
    audit_msgs = []

    def _log(msg, atype="info"):
        from utils.logging import add_audit
        audit_msgs.append({"msg": msg, "type": atype})
        add_audit(msg, atype, shared_stats=SHARED_STATS)

    epub_path = None
    if "epub_path" in data:
        epub_path = Path(data["epub_path"])
    elif "file" in data:
        fname = data["file"]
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
        output_path = Path(OUTPUT_DIR) / output_path

    options = data.get("options", {})
    _kljuc_stil = str(epub_path.resolve())
    _preskoci = _stil_pocni(_kljuc_stil, bool(data.get("auto")))
    if _preskoci:
        return jsonify({"ok": True, "preskoceno": True, "poruka": _preskoci}), 200

    try:
        try:
            manager = EpubStylerManager(epub_path=epub_path, output_path=output_path, log_callback=_log)
            result = manager.stilizuj(options=options)
        finally:
            _stil_kraj(_kljuc_stil)
        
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

    css_path = Path(OUTPUT_DIR) / fname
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


@bp.route("/api/qa_flags")
def qa_flags():
    """
    Vraca sve blokove s QA ocjenom < 9.5 (QA-FLAG).
    Query parametri:
      ?file=<knjiga_id>  (opcionalno)
    """
    import json as _json
    from pathlib import Path as _P

    from config.settings import CHECKPOINT_BASE_DIR

    file_filter = request.args.get("file", "")

    rezultati = []
    try:
        if not _P(CHECKPOINT_BASE_DIR).exists():
            return (
                _json.dumps({"ok": True, "flags": []}),
                200,
                {"Content-Type": "application/json"},
            )

        # Prolaz kroz sve checkpoint foldere
        for chk_dir in _P(CHECKPOINT_BASE_DIR).glob("_skr_*"):
            if not chk_dir.is_dir():
                continue
            knjiga = chk_dir.name.replace("_skr_", "", 1)

            if file_filter and file_filter not in knjiga:
                continue

            cdir = chk_dir / "checkpoints"
            if not cdir.exists():
                continue

            for chk in sorted(cdir.glob("*.chk")):
                # Preskoci medjukorake
                if ".prevod.chk" in chk.name or ".lektura.chk" in chk.name:
                    continue
                try:
                    content = chk.read_text(encoding="utf-8", errors="replace")
                except Exception:
                    continue

                # Trazi QA ocjenu
                ocjena = None
                razlog = ""
                if content.strip().startswith("{"):
                    try:
                        data = _json.loads(content)
                        ocjena = (
                            data.get("score")
                            or data.get("ocjena")
                            or data.get("ukupno")
                        )
                        razlog = data.get("razlog", "") or data.get("reason", "")
                        if ocjena is None:
                            # Iz JSON-a uzmi tekst
                            for k in ("text", "content", "translated", "html", "tekst"):
                                if k in data:
                                    content = data[k]
                                    break
                    except Exception:
                        logger.exception("[C1_http] qualities.py:727 Exception")

                # Ako nema ocjene u JSON-u, probaj iz imena quality_scores
                if ocjena is None:
                    qs_path = cdir / "quality_scores.json"
                    if qs_path.exists():
                        try:
                            qs = _json.loads(qs_path.read_text(encoding="utf-8"))
                            ocjena = qs.get(chk.stem)
                        except Exception:
                            logger.exception("[C1_http] qualities.py:737 Exception")

                # QA-FLAG ako < 9.5 ili ima marker
                ima_flag = "QA-FLAG" in content[:500] or (
                    ocjena is not None and float(ocjena) < __import__("core.quality", fromlist=["_QUALITY_RESCUE_THRESHOLD"])._QUALITY_RESCUE_THRESHOLD
                )

                if ima_flag:
                    # Očisti tekst za prikaz
                    tekst = content
                    if "<!-- QA-FLAG" in tekst:
                        # Nađi razlog iz markera
                        import re as _re

                        m = _re.search(
                            r"<!-- QA-FLAG: ocjena=([0-9.]+) razlog=([^>]+) -->", tekst
                        )
                        if m:
                            with contextlib.suppress(Exception):
                                ocjena = float(m.group(1))
                            razlog = m.group(2).strip()
                        tekst = tekst.replace(m.group(0), "").strip() if m else tekst

                    from bs4 import BeautifulSoup as _BS

                    try:
                        soup = _BS(tekst, "html.parser")
                        plain = soup.get_text(" ", strip=True)
                    except Exception:
                        plain = tekst

                    rezultati.append(
                        {
                            "knjiga": knjiga,
                            "blok": chk.stem,
                            "fajl": chk.name,
                            "ocjena": float(ocjena) if ocjena is not None else None,
                            "razlog": razlog[:500],
                            "tekst": plain[:1000],
                        }
                    )
    except Exception as e:
        return (
            _json.dumps({"ok": False, "greska": str(e)}),
            500,
            {"Content-Type": "application/json"},
        )

    rezultati.sort(key=lambda x: x["ocjena"] or 0)
    return (
        _json.dumps(
            {"ok": True, "flags": rezultati, "ukupno": len(rezultati)},
            ensure_ascii=False,
        ),
        200,
        {"Content-Type": "application/json"},
    )


@bp.route("/api/qa_flags/save", methods=["POST"])
def qa_flags_save():
    """Sacuvaj rucno ispravljeni chunk i oznaci kao rijesen."""
    import json as _json
    from pathlib import Path as _P

    from config.settings import CHECKPOINT_BASE_DIR

    data = request.get_json() or {}
    knjiga = data.get("knjiga", "")
    blok = data.get("blok", "")
    novi_tekst = data.get("tekst", "")

    if not knjiga or not blok or not novi_tekst:
        return (
            _json.dumps({"ok": False, "greska": "Nedostaju parametri"}),
            400,
            {"Content-Type": "application/json"},
        )

    chk_path = (
        _P(CHECKPOINT_BASE_DIR) / ("_skr_" + knjiga) / "checkpoints" / (blok + ".chk")
    )
    if not chk_path.exists():
        return (
            _json.dumps({"ok": False, "greska": "Blok ne postoji"}),
            404,
            {"Content-Type": "application/json"},
        )

    # Sacuvaj novi tekst (bez QA-FLAG markera — rijeseno)
    atomic_write_text(chk_path, novi_tekst, encoding="utf-8")

    return (
        _json.dumps({"ok": True, "poruka": "Sacuvano"}),
        200,
        {"Content-Type": "application/json"},
    )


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
        from config.settings import CHECKPOINT_BASE_DIR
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

        cache = _get_quality_cache_path()
        qv = cache.parent / "quality_verifier.json" if cache else None
        if not qv or not qv.exists():
            return jsonify({"has_data": False})
        out = sazetak_oznaka(json.loads(qv.read_text("utf-8")))
        out["has_data"] = out["ukupno"] > 0
        return jsonify(out)
    except Exception as e:
        logger.error("verifier_summary greška: %s", e, exc_info=True)
        return jsonify({"has_data": False})
