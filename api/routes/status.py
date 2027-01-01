"""Modeli, stanje obrade i checkpointi."""
import json
import re
from pathlib import Path
from flask import jsonify, request


def rute(app, izvor):
    """izvor je modul app: stanje se cita iz njega pri svakom pozivu."""
    @app.route("/api/dev_models")
    def api_dev_models():
        try:
            models = []
            try:
                raw = json.loads(Path("dev_api.json").read_text("utf-8"))
                has_keys = {
                    prov.upper()
                    for prov, v in raw.items()
                    if prov.upper() not in {"EPUB_BACKGROUND", "PROXIES", "PROXIES_OFF"}
                    and (
                        (
                            isinstance(v, list)
                            and any(k.strip() for k in v if isinstance(k, str))
                        )
                        or (isinstance(v, dict) and v)
                    )
                }
                if has_keys:
                    models.append("V10_TURBO")
                    models.append("V8_TURBO")
                    for prov in [
                        "GEMINI",
                        "GROQ",
                        "CEREBRAS",
                        "MISTRAL",
                        "SAMBANOVA",
                        "TOGETHER",
                        "OPENROUTER",
                        "COHERE",
                        "CHUTES",
                        "HUGGINGFACE",
                        "KLUSTER",
                        "FIREWORKS",
                        "GEMMA",
                    ]:
                        if prov in has_keys:
                            models.append(prov)
            except Exception:
                izvor.logger.warning("[C2_parse] app.py:299 Exception")
            if not models:
                models = ["V10_TURBO", "V8_TURBO", "GEMINI", "GROQ", "MISTRAL"]
            return jsonify(models)
        except Exception:
            return jsonify(["V10_TURBO", "V8_TURBO"]), 200

    # ═════════════════════════════════════════════════════════════════════════
    # STATUS
    # ═════════════════════════════════════════════════════════════════════════

    @app.route("/api/status")
    def api_status():
        try:
            # book_name iz current_file, a za .html iz zapisa engine-a
            try:
                _book = izvor.SHARED_STATS.get("current_file", "")
                if _book and not _book.endswith(".html"):
                    izvor.SHARED_STATS["book_name"] = _book
                else:
                    _name = izvor._ime_iz_loga(izvor.SHARED_STATS.get("live_audit", ""))
                    _name = re.sub(r"_[a-f0-9]{20,}", "", _name, flags=re.IGNORECASE)
                    _name = re.sub(r"--.*$", "", _name).replace("_", " ").strip()
                    if _name:
                        izvor.SHARED_STATS["book_name"] = _name
            except Exception:
                izvor.logger.exception("[status] ime knjige nije procitano")

            fleet = izvor._get_fleet()
            summary = fleet.get_fleet_summary()
            total_keys = sum(v["total"] for v in summary.values())

            raw_qs = dict(izvor.SHARED_STATS.get("quality_scores") or {})
            normalized_qs: dict[str, float] = {}
            for k, v in raw_qs.items():
                if isinstance(v, (int, float)):
                    normalized_qs[k] = float(v)
                elif isinstance(v, dict) and "score" in v:
                    normalized_qs[k] = float(v["score"])

            # FIX: eksplicitno vrati book_name (ako postoji u SHARED_STATS)
            book_name = izvor.SHARED_STATS.get("book_name", "")
            current_file = izvor.SHARED_STATS.get("current_file", "")

            # Ako je current_file HTML, izvuci ime knjige iz live_audit
            if not book_name and current_file:
                if current_file.endswith((".html", ".xhtml")):
                    book_name = izvor._ime_iz_loga(izvor.SHARED_STATS.get("live_audit", ""))
                else:
                    book_name = current_file

            return jsonify(
                {
                    **izvor.SHARED_STATS,
                    "book_name": book_name,
                    "current_file": current_file,
                    "quality_scores": normalized_qs,
                    "glosar_problemi": dict(izvor.SHARED_STATS.get("glosar_problemi") or {}),
                    "fleet_active": total_keys,
                    "output_dir": str(izvor.OUTPUT_DIR),
                }
            )
        except Exception as e:
            return jsonify({**izvor.SHARED_STATS, "error": str(e)}), 500

    # ═════════════════════════════════════════════════════════════════════════
    # CHECKPOINTS
    # ═════════════════════════════════════════════════════════════════════════

    @app.route("/api/checkpoints")
    def api_checkpoints():
        try:
            book = request.args.get("book", "").strip()
            if not book:
                return jsonify({"count": 0})

            book_path = izvor._putanja_u_mapi(izvor.INPUT_DIR, book)
            count, checkpoint_dir = izvor._get_checkpoint_count(book_path)

            return jsonify(
                {
                    "count": count,
                    "book": book_path.stem,
                    "checkpoint_dir": str(checkpoint_dir) if checkpoint_dir else None,
                }
            )
        except Exception as e:
            return jsonify({"count": 0, "error": str(e)}), 200
