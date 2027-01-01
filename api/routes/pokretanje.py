"""Procjena i pokretanje obrade."""
import contextlib
import os
import threading
import traceback
from pathlib import Path
from flask import jsonify, request


def rute(app, izvor):
    """izvor je modul app: stanje se cita iz njega pri svakom pozivu."""
    @app.route("/api/preflight_info", methods=["GET"])
    def api_preflight_info():
        """U1 — procena pre pokretanja: broj fajlova, blokova, aktivnih ključeva."""
        book = request.args.get("book", "")
        full_path = os.path.join(str(izvor.INPUT_DIR), book)
        if not book or not os.path.exists(full_path):
            return jsonify({"error": "Knjiga nije pronađena"}), 404

        files = 0
        blocks = 0
        try:
            import zipfile as _zf
            from bs4 import BeautifulSoup as _BS
            from core.chunking import chunk_html as _ch

            with _zf.ZipFile(full_path) as z:
                html_files = []
                for n in z.namelist():
                    if not n.endswith((".html", ".xhtml")):
                        continue
                    if izvor._je_pomocna_datoteka(n):
                        continue
                    html_files.append(n)
                files = len(html_files)
                for n in html_files:
                    try:
                        html = z.read(n).decode("utf-8", "replace")
                        soup = _BS(html, "html.parser")
                        text = str(soup.body) if soup.body else str(soup)
                        blocks += len(_ch(text, max_words=500))
                    except Exception:
                        blocks += 1
        except Exception as e:
            izvor.logger.warning(f"api_preflight_info: {e}")

        active_keys = 0
        try:
            fl = izvor._get_fleet()
            if fl:
                active_keys = fl.get_total_active_keys()
        except Exception:
            pass

        return jsonify({
            "book": book,
            "files": files,
            "blocks": blocks,
            "active_keys": active_keys,
        })

    @app.route("/api/start", methods=["POST"])
    def api_start():
        try:
            data = request.get_json(force=True) or {}
            book = data.get("book", "").strip()
            model = data.get("model", "V10_TURBO").strip()

            if not book:
                return jsonify({"error": "Nedostaje 'book' parametar"}), 400

            book_path = izvor._putanja_u_mapi(izvor.INPUT_DIR, book)
            if not book_path.exists():
                found = list(Path(izvor.INPUT_DIR).glob(f"**/{book_path.name}"))
                if not found:
                    return jsonify({"error": f"Knjiga nije pronađena: {book}"}), 404
                book_path = found[0]

            if izvor.SHARED_STATS.get("status", "IDLE") not in (
                "IDLE",
                "ZAUSTAVLJENO",
                "GREŠKA",
                "ZAVRŠENO",
            ):
                if izvor._engine_thread and izvor._engine_thread.is_alive():
                    return jsonify(
                        {"error": "Obrada je već u toku. Zaustavi je prvo."}
                    ), 409

            izvor.SHARED_CONTROLS["stop"] = False
            izvor.SHARED_CONTROLS["pause"] = False

            izvor._zapamti_knjigu(book_path.name)
            chk_count, _ = izvor._get_checkpoint_count(book_path)
            has_checkpoints = chk_count > 0

            izvor.SHARED_STATS.update(
                {
                    "status": "POKRETANJE...",
                    "pct": izvor.SHARED_STATS.get("pct", 0) if has_checkpoints else 0,
                    "ok": izvor.SHARED_STATS.get("ok", "0 / 0")
                    if has_checkpoints
                    else "0 / 0",
                    "skipped": 0,
                    "current_file": "",
                    "active_engine": model,
                    "live_audit": "💾 Nastavljam od checkpointa..."
                    if has_checkpoints
                    else "",
                    "output_file": izvor.SHARED_STATS.get("output_file")
                    if has_checkpoints
                    else "",
                    "output_dir": str(izvor.OUTPUT_DIR),
                    "est": "--:--:--",
                    "quality_scores": izvor.SHARED_STATS.get("quality_scores", {})
                    if has_checkpoints
                    else {},
                    "glosar_problemi": {},
                    # BUG #3 FIX: Ne resetovati knjiga_mode na None pri restartu kad
                    # postoje checkpointi — engine ga ionako setuje čim detektuje mode,
                    # ali frontend ga prikazuje odmah i None uzrokuje vizuelni reset.
                    "knjiga_mode": izvor.SHARED_STATS.get("knjiga_mode")
                    if has_checkpoints
                    else None,
                    "knjiga_mode_info": izvor.SHARED_STATS.get("knjiga_mode_info", "")
                    if has_checkpoints
                    else "",
                }
            )

            mode = data.get("tool", data.get("mode", "")).strip().upper()

            def run_engine():
                # ── A FIX: RETRO_ONLY — samo loši blokovi, ne cijela obrada ──
                if mode == "RETRO_ONLY":
                    import asyncio as _asyncio

                    from core.engine import SkriptorijAllInOne
                    from core.quality import _QUALITY_RESCUE_THRESHOLD
                    from processing.retro import retroaktivna_relektura_v10

                    try:
                        eng = SkriptorijAllInOne(
                            str(book_path), model, izvor.SHARED_STATS, izvor.SHARED_CONTROLS
                        )
                        import json as _j

                        qs_path = eng.checkpoint_dir / "quality_scores.json"
                        if qs_path.exists():
                            with contextlib.suppress(Exception):
                                izvor.SHARED_STATS["quality_scores"] = _j.loads(
                                    qs_path.read_text("utf-8")
                                )
                        izvor.SHARED_STATS["status"] = "RETRO: samo loši blokovi..."
                        _asyncio.run(
                            retroaktivna_relektura_v10(
                                eng,
                                force=False,
                                only_bad=True,
                                bad_threshold=_QUALITY_RESCUE_THRESHOLD,
                            )
                        )
                        # Nakon retro — mark_for_review + rebuild
                        _asyncio.run(eng.mark_for_review())
                        izvor._rebuild_epub(eng, izvor.SHARED_STATS, izvor.SHARED_CONTROLS)
                        izvor.SHARED_STATS["status"] = "ZAVRŠENO (RETRO)"
                        izvor.SHARED_STATS["pct"] = 100
                    except Exception as exc:
                        import traceback as _tb

                        izvor.SHARED_STATS["status"] = f"RETRO GREŠKA: {exc}"
                        izvor.SHARED_STATS["live_audit"] = (
                            izvor.SHARED_STATS.get("live_audit", "") + _tb.format_exc()
                        )
                    return

                # ── B FIX: REBUILD_EPUB — samo rebuild, bez ikakve AI obrade ──
                if mode == "REBUILD_EPUB":
                    from core.engine import SkriptorijAllInOne

                    try:
                        eng = SkriptorijAllInOne(
                            str(book_path), model, izvor.SHARED_STATS, izvor.SHARED_CONTROLS
                        )
                        izvor.SHARED_STATS["status"] = "REBUILD EPUB-a..."
                        izvor._rebuild_epub(eng, izvor.SHARED_STATS, izvor.SHARED_CONTROLS)
                        izvor.SHARED_STATS["status"] = "ZAVRŠENO (REBUILD)"
                        izvor.SHARED_STATS["pct"] = 100
                    except Exception as exc:
                        import traceback as _tb

                        izvor.SHARED_STATS["status"] = f"REBUILD GREŠKA: {exc}"
                    return

                try:
                    if mode == "RETRO":
                        import asyncio

                        from core.engine import SkriptorijAllInOne
                        from processing.retro import retroaktivna_relektura_v10

                        engine = SkriptorijAllInOne(
                            str(book_path), model, izvor.SHARED_STATS, izvor.SHARED_CONTROLS
                        )
                        engine.work_dir.mkdir(parents=True, exist_ok=True)
                        engine.checkpoint_dir.mkdir(parents=True, exist_ok=True)
                        izvor.SHARED_STATS["status"] = "RETRO RE-LEKTURA"
                        # FIX: pct iz broja ocjena / ukupno blokova
                        try:
                            import json as _json
                            from pathlib import Path as _P

                            _qs = _P(engine.checkpoint_dir) / "quality_scores.json"
                            if _qs.exists():
                                _scores = _json.loads(_qs.read_text("utf-8"))
                                _total = len(
                                    list(_P(engine.checkpoint_dir).glob("*.chk"))
                                )
                                _done = len(_scores)
                                izvor.SHARED_STATS["pct"] = min(
                                    99, int(_done / max(_total, 1) * 100)
                                )
                            else:
                                izvor.SHARED_STATS["pct"] = 0
                        except Exception:
                            izvor.SHARED_STATS["pct"] = 0
                        asyncio.run(
                            retroaktivna_relektura_v10(
                                engine,
                                force=False,
                                only_bad=True,
                                bad_threshold=izvor._PRAG_LOS,
                            )
                        )
                        izvor.SHARED_STATS["status"] = "ZAVRŠENO (RETRO)"
                        izvor.SHARED_STATS["pct"] = 100

                    elif mode == "REFIX":
                        # ── Selektivna relektura označenih blokova ────────────
                        import asyncio
                        import json as _json

                        from core.engine import SkriptorijAllInOne
                        from processing.retro import retroaktivna_relektura_v10

                        stems = izvor.SHARED_CONTROLS.get("refix_stems", [])
                        if not stems:
                            izvor.SHARED_STATS["status"] = "GREŠKA: nema označenih blokova"
                            return

                        engine = SkriptorijAllInOne(
                            str(book_path), model, izvor.SHARED_STATS, izvor.SHARED_CONTROLS
                        )
                        engine.work_dir.mkdir(parents=True, exist_ok=True)
                        engine.checkpoint_dir.mkdir(parents=True, exist_ok=True)

                        # Učitaj SVE quality scores s diska prije REFIX-a da
                        # prosječna ocjena cijelog epuba ostane stabilna tokom relekture.
                        qs_path = engine.checkpoint_dir / "quality_scores.json"
                        if qs_path.exists():
                            try:
                                raw_all = _json.loads(qs_path.read_text("utf-8"))
                                loaded: dict[str, float] = {}
                                for k, v in raw_all.items():
                                    try:
                                        if isinstance(v, (int, float)):
                                            loaded[k] = float(v)
                                        elif isinstance(v, dict) and "score" in v:
                                            loaded[k] = float(v["score"])
                                        else:
                                            izvor.SHARED_STATS.setdefault("live_audit", "")
                                            izvor.SHARED_STATS["live_audit"] += (
                                                f"\n⚠️ REFIX: neočekivani tip ocjene za {k}: {type(v).__name__}"
                                            )
                                    except (TypeError, ValueError) as _e:
                                        izvor.SHARED_STATS.setdefault("live_audit", "")
                                        izvor.SHARED_STATS["live_audit"] += (
                                            f"\n⚠️ REFIX: ne mogu pretvoriti ocjenu za {k}: {_e}"
                                        )
                                izvor.SHARED_STATS["quality_scores"] = loaded
                            except Exception as _load_err:
                                izvor.SHARED_STATS.setdefault("live_audit", "")
                                izvor.SHARED_STATS["live_audit"] += (
                                    f"\n⚠️ REFIX: greška pri učitavanju quality_scores.json: {_load_err}"
                                )

                        # Inicijaliziraj praćenje relekture
                        izvor.SHARED_STATS["refix_active"] = True
                        izvor.SHARED_STATS["refix_scores"] = {}

                        n = len(stems)
                        engine.log(
                            f"🔧 Selektivna relektura: {n} blokova → {stems[:5]}{'...' if n > 5 else ''}",
                            "system",
                        )

                        # stems_whitelist filtrira samo označene blokove (patch u retro.py)
                        asyncio.run(
                            retroaktivna_relektura_v10(
                                engine,
                                stems_whitelist=stems,
                            )
                        )

                        izvor.SHARED_CONTROLS.pop("refix_stems", None)
                        izvor.SHARED_CONTROLS.pop("refix_book", None)
                        izvor.SHARED_STATS["refix_active"] = False
                        izvor.SHARED_STATS["status"] = f"ZAVRŠENO (REFIX {n} blokova)"
                        izvor.SHARED_STATS["pct"] = 100

                    else:
                        from run import start_skriptorij_from_master

                        start_skriptorij_from_master(
                            str(book_path), model, izvor.SHARED_STATS, izvor.SHARED_CONTROLS
                        )
                except Exception as exc:
                    print("Engine greska:", traceback.format_exc())
                    izvor.SHARED_STATS["status"] = f"GREŠKA: {type(exc).__name__}"
                    izvor.SHARED_STATS["live_audit"] += f"\nGreska: {exc}"

            izvor._engine_thread = threading.Thread(
                target=run_engine, daemon=True, name="booklyfi-engine"
            )
            izvor._engine_thread.start()

            return jsonify(
                {
                    "ok": True,
                    "book": book_path.name,
                    "model": model,
                    "mode": "AUTO",
                }
            )

        except Exception as e:
            return jsonify({"error": str(e)}), 500
