"""Rute za pauzu, nastavak, zaustavljanje i reset obrade."""
from flask import jsonify, request


def rute(app, izvor):
    """izvor je modul app: stanje i pomocne funkcije citaju se iz njega pri svakom pozivu."""
    @app.route("/control/<action>", methods=["POST"])
    def control(action):
        try:
            action = action.lower()
            if action == "pause":
                izvor.SHARED_CONTROLS["pause"] = True
                izvor.SHARED_STATS["status"] = "PAUZIRANO"
            elif action == "resume":
                izvor.SHARED_CONTROLS["pause"] = False
                izvor.SHARED_STATS["status"] = "OBRADA U TOKU..."
            elif action == "stop":
                izvor.SHARED_CONTROLS["stop"] = True
                izvor.SHARED_CONTROLS["pause"] = False
                izvor.SHARED_STATS["status"] = "ZAUSTAVLJENO"
            elif action == "reset":
                izvor.SHARED_CONTROLS["stop"] = True
                izvor.SHARED_CONTROLS["pause"] = False
                izvor.SHARED_CONTROLS["reset"] = True

                active_book = izvor.SHARED_STATS.get("current_file", "")
                reset_result = {}
                if active_book:
                    reset_result = izvor._obrisi_checkpoint_i_kes(active_book)

                izvor.SHARED_STATS.update(
                    {
                        "status": "IDLE",
                        "pct": 0,
                        "ok": "0 / 0",
                        "skipped": 0,
                        "current_file": "",
                        "active_engine": "---",
                        "live_audit": "",
                        "output_file": "",
                        "quality_scores": {},
                        "glosar_problemi": {},
                        "knjiga_mode": None,
                        "knjiga_mode_info": "",
                    }
                )
                return jsonify({"ok": True, "action": action, "reset": reset_result})
            else:
                return jsonify({"error": f"Nepoznata akcija: {action}"}), 400
            return jsonify({"ok": True, "action": action})
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    # ═════════════════════════════════════════════════════════════════════════
    # API RESET FULL — novi endpoint
    # ═════════════════════════════════════════════════════════════════════════

    @app.route("/api/reset_full", methods=["POST"])
    def api_reset_full():
        """
        Potpuni reset za zadanu knjigu:
          - Briše checkpoint direktorij + keš (book_analysis.json, quality_scores.json, .chk)
          - Resetuje izvor.SHARED_STATS
        Body: {"book": "ime.epub"}
        """
        try:
            data = request.get_json(force=True) or {}
            book = data.get("book", "").strip()
            if not book:
                return jsonify({"error": "Nedostaje parametar 'book'"}), 400

            izvor.SHARED_CONTROLS["stop"] = True
            izvor.SHARED_CONTROLS["pause"] = False
            izvor.SHARED_CONTROLS["reset"] = True

            reset_result = izvor._obrisi_checkpoint_i_kes(book)

            izvor.SHARED_STATS.update(
                {
                    "status": "IDLE",
                    "pct": 0,
                    "ok": "0 / 0",
                    "skipped": 0,
                    "current_file": "",
                    "active_engine": "---",
                    "live_audit": "Sistem u potpunosti resetovan.\n",
                    "output_file": "",
                    "quality_scores": {},
                    "glosar_problemi": {},
                    "knjiga_mode": None,
                    "knjiga_mode_info": "",
                }
            )
            return jsonify(
                {
                    "ok": reset_result.get("ok", False),
                    "book": book,
                    "reset": reset_result,
                }
            )
        except Exception as e:
            return jsonify({"error": str(e)}), 500
