"""Stranice, popis i upload knjiga."""
from pathlib import Path
from flask import jsonify, make_response, redirect, render_template, request


def rute(app, izvor):
    """izvor je modul app: stanje se cita iz njega pri svakom pozivu."""
    @app.route("/intro")
    def intro():
        return render_template("intro.html")

    @app.route("/")
    def index():
        if request.cookies.get("intro_seen_run") != izvor.SERVER_RUN_ID:
            resp = make_response(redirect("/intro"))
            resp.set_cookie("intro_seen_run", izvor.SERVER_RUN_ID)
            return resp
        return render_template("index.html")

    # ═════════════════════════════════════════════════════════════════════════
    # KNJIGE
    # ═════════════════════════════════════════════════════════════════════════

    @app.route("/api/books")
    @app.route("/api/files")
    def api_books():
        try:
            books = izvor._list_books()
            return jsonify({"books": books, "files": [b["name"] for b in books]})
        except Exception as e:
            return jsonify({"error": str(e), "books": [], "files": []}), 500

    @app.route("/api/upload_book", methods=["POST"])
    def api_upload_book():
        try:
            f = request.files.get("file")
            if not f:
                return jsonify({"error": "Nema fajla u zahtjevu"}), 400
            ext = Path(f.filename).suffix.lower()
            if ext not in {".epub", ".mobi", ".pdf"}:
                return jsonify({"error": f"Nepodržani format: {ext}"}), 400
            safe_name = izvor._secure_filename(f.filename)
            dest = Path(izvor.INPUT_DIR) / safe_name
            dest.parent.mkdir(parents=True, exist_ok=True)
            f.save(dest)
            return jsonify({"ok": True, "name": safe_name, "path": str(dest)})
        except Exception as e:
            return jsonify({"error": str(e)}), 500
