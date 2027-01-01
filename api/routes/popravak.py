"""Ponovna lektura losih blokova."""
from pathlib import Path
from flask import jsonify, request


def rute(app, izvor):
    """izvor je modul app: stanje se cita iz njega pri svakom pozivu."""
    @app.route("/api/fix/bad_blocks", methods=["POST"])
    def api_fix_bad_blocks():
        import asyncio
        import threading

        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            data = {}
        book = data.get("book") or izvor.SHARED_STATS.get("current_file", "")
        try:
            threshold = float(data.get("threshold", 11.0))
        except (TypeError, ValueError):
            return jsonify({"error": "threshold mora biti broj"}), 400
        model = data.get("model", izvor.SHARED_STATS.get("active_engine", "V10_TURBO"))
        if not book or not isinstance(book, str):
            return jsonify({"error": "Nije odabrana knjiga"}), 400
        full_path = str(izvor._putanja_u_mapi(izvor.INPUT_DIR, book))
        if not Path(full_path).exists():
            return jsonify({"error": f"Knjiga nije pronađena: {book}"}), 404
        if izvor.SHARED_STATS.get("fix_bad_active"):
            return jsonify({"error": "Re-lektura loših blokova je već u toku"}), 409
        izvor.SHARED_STATS["fix_bad_active"] = True
        izvor._zapamti_knjigu(Path(book).name)
        izvor.SHARED_CONTROLS.update({"pause": False, "stop": False, "reset": False})
        izvor.SHARED_STATS.update(
            {"status": "AI RE-LEKTURA BLOKA...", "current_file": book, "pct": 0}
        )

        def _run():
            try:
                from core.engine import SkriptorijAllInOne
                from processing.retro import retroaktivna_relektura_v10

                engine = SkriptorijAllInOne(
                    full_path, model, izvor.SHARED_STATS, izvor.SHARED_CONTROLS
                )
                asyncio.run(
                    retroaktivna_relektura_v10(
                        engine, force=False, only_bad=True, bad_threshold=threshold
                    )
                )
                izvor.SHARED_STATS.update({"status": "ZAVRŠENO", "pct": 100})
            except Exception as exc:
                import traceback

                izvor.SHARED_STATS["status"] = f"GREŠKA: {exc}"
                izvor.SHARED_STATS["live_audit"] = (
                    izvor.SHARED_STATS.get("live_audit", "")
                    + f"\n[ERROR] {traceback.format_exc()}"
                )

        def _run_i_oslobodi():
            try:
                _run()
            finally:
                izvor.SHARED_STATS["fix_bad_active"] = False

        threading.Thread(target=_run_i_oslobodi, daemon=True).start()
        return jsonify({"status": "started", "book": book, "threshold": threshold})
