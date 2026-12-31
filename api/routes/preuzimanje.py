"""Rute za preuzimanje knjiga."""
from pathlib import Path

from flask import jsonify, send_file


def rute(app, izvor):
    """izvor je modul app: stanje i pomocne funkcije citaju se iz njega pri svakom pozivu."""
    @app.route("/api/download")
    def api_download():
        try:
            output_file = izvor.SHARED_STATS.get("output_file", "")
            target = None

            if output_file:
                p = Path(output_file)
                if p.exists():
                    target = p
                else:
                    target = izvor._find_epub(p.name)

            if target is None:
                target = izvor._latest_prevedeno()

            if target is None or not target.exists():
                return jsonify({"error": "Nema završenog EPUB fajla"}), 404

            return send_file(
                target,
                as_attachment=True,
                download_name=target.name,
                mimetype="application/epub+zip",
            )
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/download/<path:name>")
    def api_download_by_name(name):
        # L60a: frontend (kartica stilizacije) trazi /api/download/<ime.epub>; ruta nije postojala (404).
        # Samo ime fajla (bez putanje), samo .epub, samo iz poznatih mapa; symlink van mape se odbija.
        try:
            if Path(name).name != name or not name.lower().endswith(".epub"):
                return jsonify({"error": "Neispravno ime fajla"}), 400
            for baza in (Path(izvor.OUTPUT_DIR), Path(izvor.INPUT_DIR), Path(izvor.INPUT_DIR).parent / "STYLED"):
                p = baza / name
                if p.is_file() and p.resolve().parent == baza.resolve():
                    return send_file(
                        p,
                        as_attachment=True,
                        download_name=p.name,
                        mimetype="application/epub+zip",
                    )
            return jsonify({"error": "EPUB nije pronađen"}), 404
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/download_live")
    def api_download_live():
        try:
            target = izvor._latest_live()
            if target is None or not target.exists():
                return jsonify({"error": "Nema live EPUB fajla"}), 404
            return send_file(
                target,
                as_attachment=True,
                download_name=target.name,
                mimetype="application/epub+zip",
            )
        except Exception as e:
            return jsonify({"error": str(e)}), 500
