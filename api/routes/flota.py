"""Stanje flote kljuceva."""
from flask import jsonify


def rute(app, izvor):
    """izvor je modul app: stanje se cita iz njega pri svakom pozivu."""
    @app.route("/api/fleet")
    def api_fleet():
        try:
            raw = izvor._get_fleet().get_fleet_ui()
            # Normalizacija — renderFleet očekuje {PROV: {total, success_rate, keys: [...]}}
            # get_fleet_ui() vraća upravo taj format, ali dodajemo obranu od None/praznog
            if not raw or not isinstance(raw, dict):
                return jsonify({})
            return jsonify(raw)
        except Exception:
            izvor.logger.exception("[api_fleet] Greška pri dohvaćanju flote")
            # Vraćamo prazan dict, NE {"error": "..."} — renderFleet ne zna obraditi error key
            return jsonify({}), 200
