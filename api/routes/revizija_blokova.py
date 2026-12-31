"""Rute za pregled i rucni ispravak blokova."""
import json
import re
from pathlib import Path

from flask import jsonify, request

from utils.chk_pregled import finalni_chk as _finalni_chk
from utils.chk_pregled import ocjene_iz as _ocjene_iz
from utils.chk_pregled import ocjene_iz_dict as _ocjene_iz_dict
from utils.chk_pregled import tekst_iz_chk as _tekst_iz_chk
from utils.file_utils import atomic_write_text


def rute(app, izvor):
    """izvor je modul app: stanje i pomocne funkcije citaju se iz njega pri svakom pozivu."""
    # REVIEW — lista blokova za relekturu + označavanje za REFIX
    # ═════════════════════════════════════════════════════════════════════════

    @app.route("/api/review/list")
    def api_review_list():
        """
        Vraća listu blokova označenih za ljudsku reviziju iz human_review.json.
        Čita iz najnovijeg _skr_ direktorija (ili onog koji odgovara aktivnoj knjizi).
        """
        try:
            review_path = None
            _d = izvor._chk_dir(izvor._aktivna_knjiga())
            if _d and (_d / "human_review.json").exists():
                review_path = _d / "human_review.json"

            if review_path is None:
                return jsonify([])

            items = json.loads(review_path.read_text("utf-8"))

            # R3 FIX: primijeni threshold param koji šalje frontend
            try:
                threshold = float(request.args.get("threshold", 10.0))
            except (ValueError, TypeError):
                threshold = 10.0

            # Normalizacija: osiguraj da svaki item ima i "stem" i "file" polje
            for item in items:
                file_val = item.get("file", "")
                stem_val = item.get("stem", "")
                if not stem_val and file_val:
                    item["stem"] = (
                        file_val[:-4] if file_val.endswith(".chk") else file_val
                    )
                if not file_val and stem_val:
                    item["file"] = stem_val + ".chk"

            # R3 FIX: filtriraj po threshold-u
            # - score blokovi: prikaži ako score < threshold
            # - heuristic blokovi (EN ostatak, dijalog): prikaži uvijek ako threshold >= 10
            #   ali sakrij ako korisnik traži samo loše score-ove (threshold < 10)
            if threshold < 10.0:
                filtered = []
                for item in items:
                    score = item.get("score")
                    severity = item.get("severity", "heuristic")
                    # Uvijek prikaži score blokove ispod threshold
                    if score is not None and score < threshold:
                        filtered.append(item)
                    # Heuristic blokove prikaži samo ako nemaju dobar score
                    elif severity == "heuristic" and (
                        score is None or score < threshold
                    ):
                        filtered.append(item)
                items = filtered

            # Dodaj info koji stemovi su već označeni za REFIX
            marked = set(izvor.SHARED_CONTROLS.get("refix_stems", []))
            for item in items:
                item["marked"] = item.get("stem", "") in marked

            # Vraćamo direktno array — frontend radi items.map() bez .items property
            return jsonify(items)
        except Exception as e:
            return jsonify(
                {"error": str(e)}
            ), 500  # 500 sa errorom je ok, frontend ga hvata

    @app.route("/api/review/mark", methods=["POST"])
    def api_review_mark():
        """
        Označava blokove za selektivnu REFIX relekturu.
        Body: {"book": "ime.epub", "stems": ["chapter056.html_blok_0", ...]}
        Nakon ovoga pokreni /api/start s tool=REFIX.
        """
        try:
            data = request.get_json(force=True) or {}
            stems = data.get("stems", [])
            book = data.get("book", "").strip()

            if not isinstance(stems, list) or not stems:
                return jsonify(
                    {"error": "Nedostaje 'stems' lista (mora biti neprazan niz)"}
                ), 400

            izvor.SHARED_CONTROLS["refix_stems"] = [str(s) for s in stems]
            if book:
                izvor.SHARED_CONTROLS["refix_book"] = book

            return jsonify(
                {
                    "ok": True,
                    "marked": len(stems),
                    "stems": stems,
                    "book": book or izvor.SHARED_CONTROLS.get("refix_book", ""),
                }
            )
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/review/clear", methods=["POST"])
    def api_review_clear():
        """Briše označene stemove iz izvor.SHARED_CONTROLS (nakon završenog REFIX-a)."""
        try:
            izvor.SHARED_CONTROLS.pop("refix_stems", None)
            izvor.SHARED_CONTROLS.pop("refix_book", None)
            return jsonify({"ok": True})
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    # ═════════════════════════════════════════════════════════════════════════
    # REVIEW — GET i POST za pojedinačni chunk (.chk fajl)
    # GET  /api/review/chunk/<stem>  → vraća tekst iz .chk fajla
    # POST /api/review/chunk/<stem>  → upisuje izmijenjeni tekst u .chk fajl
    # ═════════════════════════════════════════════════════════════════════════

    def _find_chk_path(stem: str) -> Path | None:
        """P04: .chk samo iz mape aktivne knjige; isto ime bloka postoji u svakoj knjizi."""
        clean = stem[:-4] if stem.endswith(".chk") else stem
        d = izvor._chk_dir(izvor._aktivna_knjiga())
        if d is None:
            return None
        candidate = d / f"{clean}.chk"
        return candidate if candidate.exists() else None

    @app.route("/api/review/chunk/<path:stem>", methods=["GET"])
    def api_review_chunk_get(stem):
        """
        Vraća tekst prevoda iz .chk fajla za dati stem.
        Odgovor: {"stem": str, "text": str, "path": str}
        """
        # FIX A1: spreci path traversal
        if "/" in stem or "\\" in stem or ".." in stem:
            return jsonify({"error": "invalid stem"}), 400

        try:
            chk_path = _find_chk_path(stem)
            if chk_path is None:
                return jsonify(
                    {"error": f"Chunk nije pronađen: {stem}", "text": ""}
                ), 404

            raw = chk_path.read_text("utf-8", errors="replace")

            # .chk fajlovi mogu biti plain tekst ili JSON {"translated": "..."}
            text = raw
            try:
                obj = json.loads(raw)
                if isinstance(obj, dict):
                    # Pokušaj uobičajene ključeve
                    text = (
                        obj.get("translated")
                        or obj.get("text")
                        or obj.get("content")
                        or obj.get("output")
                        or raw
                    )
            except (json.JSONDecodeError, ValueError):
                pass  # plain tekst, OK

            return jsonify(
                {
                    "stem": stem,
                    "text": text,
                    "path": str(chk_path),
                }
            )
        except Exception as e:
            return jsonify({"error": str(e), "text": ""}), 500

    @app.route("/api/review/chunk/<path:stem>", methods=["DELETE"])
    def api_review_chunk_delete(stem):
        """Briše .chk fajl za dati stem — koristi se za AI re-obradu jednog bloka."""
        # FIX A1: spreci path traversal
        if "/" in stem or "\\" in stem or ".." in stem:
            return jsonify({"error": "invalid stem"}), 400

        try:
            chk_path = _find_chk_path(stem)
            if chk_path is None or not chk_path.exists():
                return jsonify({"ok": True, "note": "Fajl već ne postoji"}), 200
            chk_path.unlink()
            return jsonify({"ok": True, "deleted": str(chk_path)})
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/review/chunk/<path:stem>", methods=["POST"])
    def api_review_chunk_post(stem):
        """
        Upisuje izmijenjeni tekst prevoda u .chk fajl.
        Ručna izmjena dobija automatsku ocjenu 10.0 (human_edit=True).
        Body: {"text": "novi tekst prevoda"}
        """
        # FIX A1: spreci path traversal
        if "/" in stem or "\\" in stem or ".." in stem:
            return jsonify({"error": "invalid stem"}), 400

        try:
            chk_path = _find_chk_path(stem)
            if chk_path is None:
                return jsonify({"error": f"Chunk nije pronađen: {stem}"}), 404

            data = request.get_json(force=True, silent=True)
            if not isinstance(data, dict):
                return jsonify({"error": "tijelo mora biti JSON objekt"}), 400
            new_text = data.get("text", "")
            if not isinstance(new_text, str):
                return jsonify({"error": "'text' mora biti string"}), 400
            if not new_text.strip():
                return jsonify({"error": "'text' ne smije biti prazan"}), 400
            if len(new_text) > 2_000_000:
                return jsonify({"error": "'text' je predug"}), 413

            raw = chk_path.read_text("utf-8", errors="replace")

            # Sačuvaj u istom formatu kao originalni fajl
            try:
                obj = json.loads(raw)
                if isinstance(obj, dict):
                    # Ažuriraj odgovarajući ključ
                    for key in ("translated", "text", "content", "output"):
                        if key in obj:
                            obj[key] = new_text
                            break
                    else:
                        obj["translated"] = new_text
                    atomic_write_text(chk_path, 
                        json.dumps(obj, ensure_ascii=False, indent=2), "utf-8"
                    )
                else:
                    atomic_write_text(chk_path, new_text, "utf-8")
            except (json.JSONDecodeError, ValueError):
                # Plain tekst fajl
                atomic_write_text(chk_path, new_text, "utf-8")

            # ── Automatska ocjena 10.0 za ručnu izmjenu ──
            try:
                import json as _json
                from datetime import datetime as _dt

                if chk_path:
                    # Koristi isti direktorij gdje je .chk fajl
                    qs_dir = chk_path.parent
                    qs_path = qs_dir / "quality_scores.json"

                    try:
                        from processing.pipeline import _QS_LOCK as _qs_lock
                    except Exception:
                        import threading as _thr_qs

                        _qs_lock = _thr_qs.Lock()
                    with _qs_lock:
                        scores = {}
                        if qs_path.exists():
                            try:
                                scores = _json.loads(qs_path.read_text("utf-8"))
                            except Exception:
                                scores = {}
                        if not isinstance(scores, dict):
                            scores = {}
                        scores[stem] = 10.0
                        atomic_write_text(
                            qs_path,
                            _json.dumps(scores, indent=2, ensure_ascii=False),
                            encoding="utf-8",
                        )
                    meta_path = qs_dir / "human_edits.json"
                    meta = {}
                    if meta_path.exists():
                        try:
                            meta = json.loads(meta_path.read_text("utf-8"))
                        except Exception:
                            meta = {}
                    if not isinstance(meta, dict):
                        meta = {}
                    meta[stem] = {
                        "source": "human",
                        "edited_at": _dt.now().isoformat(timespec="seconds"),
                        "note": "Ručna izmjena — automatska ocjena 10.0",
                    }
                    atomic_write_text(
                        meta_path,
                        json.dumps(meta, indent=2, ensure_ascii=False),
                        encoding="utf-8",
                    )
                    print(f"[review] Ručna izmjena {stem} — ocjena 10.0 upisana")
            except Exception as _e:
                print(f"[review] Ne mogu upisati ocjenu: {_e}")

            # FIX: osvježi izvor.SHARED_STATS quality_scores da UI odmah vidi
            try:
                if "quality_scores" not in izvor.SHARED_STATS:
                    izvor.SHARED_STATS["quality_scores"] = {}
                izvor.SHARED_STATS["quality_scores"][stem] = 10.0
                # FIX: ne diraj pct ovdje — pusti glavni proces da ga računa
                print(
                    f"[review] SHARED_STATS ažuriran: {stem} = 10.0, pct = {izvor.SHARED_STATS.get('pct')}%"
                )
            except Exception as _e:
                print(f"[review] Ne mogu ažurirati SHARED_STATS: {_e}")

            # FIX: ukloni blok iz human_review.json (riješen je ručno)
            try:
                hr_path = chk_path.parent / "human_review.json"
                if hr_path.exists():
                    hr_data = json.loads(hr_path.read_text("utf-8"))
                    if isinstance(hr_data, list):
                        novi_hr = [item for item in hr_data if item.get("stem") != stem]
                        if len(novi_hr) != len(hr_data):
                            atomic_write_text(hr_path, 
                                json.dumps(novi_hr, ensure_ascii=False, indent=2),
                                encoding="utf-8",
                            )
                            print(
                                f"[review] Uklonjen {stem} iz human_review.json ({len(hr_data)} → {len(novi_hr)})"
                            )
            except Exception as _e:
                print(f"[review] Ne mogu ažurirati human_review.json: {_e}")

            return jsonify(
                {
                    "ok": True,
                    "stem": stem,
                    "path": str(chk_path),
                    "score": 10.0,
                    "source": "human",
                }
            )
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/epub_preview", methods=["GET"])
    def epub_preview():
        """Plain text iz .chk fajlova aktivne knjige (P26: JSON omotaci raspakirani, prirodni redoslijed)."""
        from flask import Response

        try:
            book = izvor._aktivna_knjiga()
            if not book:
                return Response("Nema aktivne knjige.", mimetype="text/plain")

            chk_dir = izvor._chk_dir(book)
            if chk_dir is None or not chk_dir.exists():
                return Response("Nema checkpointa za ovu knjigu.", mimetype="text/plain")

            chk_files = _finalni_chk(chk_dir)
            if not chk_files:
                return Response(
                    "Obrada u toku — nema jos sacuvanih blokova.", mimetype="text/plain"
                )

            dijelovi = []
            for chk in chk_files:
                try:
                    t = _tekst_iz_chk(chk.read_text("utf-8", errors="ignore")).strip()
                except Exception:
                    continue
                if t:
                    dijelovi.append(t)

            if not dijelovi:
                return Response("Checkpointi su prazni.", mimetype="text/plain")

            return Response("\n\n".join(dijelovi), mimetype="text/plain; charset=utf-8")

        except Exception as e:
            return Response(f"Greska: {e}", mimetype="text/plain")

    # ═════════════════════════════════════════════════════════════════════════
    # EPUB TEXT / PLAIN — za Revizija tab (B3 FIX; P26: zajednicki kod u utils/chk_pregled.py)
    # ═════════════════════════════════════════════════════════════════════════

    def _blokovi_knjige(book, plain):
        """Spaja tekst finalnih blokova s ocjenama. Vraca (odgovor, status_kod)."""
        chk_dir = izvor._chk_dir(book)
        if chk_dir is None or not chk_dir.exists():
            return jsonify({"error": f"Nema checkpointa za: {book}", "blocks": []}), 404

        scores = _ocjene_iz(chk_dir)
        if not scores and chk_dir == izvor._chk_dir(izvor._aktivna_knjiga()):
            scores = _ocjene_iz_dict(dict(izvor.SHARED_STATS.get("quality_scores") or {}))

        chk_files = _finalni_chk(chk_dir)
        if not chk_files:
            return jsonify({"blocks": [], "total": 0, "message": "Nema finalnih blokova."}), 200

        blocks = []
        for chk in chk_files:
            try:
                text = _tekst_iz_chk(chk.read_text("utf-8", errors="ignore"))
                if plain:
                    try:
                        from bs4 import BeautifulSoup as _BS

                        text = _BS(text, "html.parser").get_text(separator=" ", strip=True)
                    except Exception:
                        text = re.sub(r"<[^>]+>", " ", text).strip()
            except Exception:
                continue
            score = scores.get(chk.stem)
            blocks.append(
                {
                    "stem": chk.stem,
                    "text": text if plain else text.strip(),
                    "score": round(score, 1) if score is not None else None,
                }
            )
        return jsonify({"blocks": blocks, "total": len(blocks), "book": book}), 200

    @app.route("/api/epub_text/<path:book>")
    def api_epub_text(book):
        """Svi finalni .chk blokovi knjige s ocjenama. Response: {"blocks": [{"stem","text","score"}], "total": N}"""
        try:
            return _blokovi_knjige(book, plain=False)
        except Exception as e:
            return jsonify({"error": str(e), "blocks": []}), 500

    @app.route("/api/epub_plain/<path:book>")
    def api_epub_plain(book):
        """Kao epub_text, ali bez HTML-a (za pretragu i usporedbu)."""
        try:
            return _blokovi_knjige(book, plain=True)
        except Exception as e:
            return jsonify({"error": str(e), "blocks": []}), 500
