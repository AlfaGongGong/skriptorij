"""Stil, datoteke, monitor, revizija (registracija)."""


def rute(app, izvor):
    """izvor je modul app: stanje se cita iz njega pri svakom pozivu."""
    from api.routes.qualities import style_epub_endpoint, style_epub_preview_css

    app.add_url_rule("/api/style_epub", view_func=style_epub_endpoint, methods=["POST"])
    app.add_url_rule(
        "/api/style_epub/preview_css", view_func=style_epub_preview_css, methods=["GET"]
    )

    from api.file_browser import api_browse_files, api_upload_from_path

    app.add_url_rule("/api/browse_files", view_func=api_browse_files, methods=["POST"])
    app.add_url_rule(
        "/api/upload_from_path", view_func=api_upload_from_path, methods=["POST"]
    )
    from api.routes.monitor import bp as monitor_bp

    app.register_blueprint(monitor_bp)
    # P2.3 qualities: blueprint qualities.py nikad nije bio registriran; prenosimo samo rute kojih jos nema
    try:
        from flask import Flask as _QF
        from api.routes.qualities import bp as _qbp

        _qtmp = _QF("_qtmp")
        _qtmp.register_blueprint(_qbp)
        for _qr in _qtmp.url_map.iter_rules():
            _qm = _qr.methods - {"HEAD", "OPTIONS"}
            _postoji = {(r.rule, m) for r in app.url_map.iter_rules() for m in r.methods}
            if any((_qr.rule, m) in _postoji for m in _qm):
                continue
            try:
                app.add_url_rule(
                    _qr.rule,
                    endpoint="q_" + _qr.endpoint.split(".")[-1],
                    view_func=_qtmp.view_functions[_qr.endpoint],
                    methods=sorted(_qm),
                )
            except Exception as _qe:
                print("[P2.3] ruta nije dodana:", _qr.rule, repr(_qe))
    except Exception as _qe2:
        print("[P2.3] qualities rute nisu registrirane:", repr(_qe2))

    # P2.6: rute revizije iz blueprinta processing, pojedinacno. Cijeli blueprint se NE registrira
    # jer bi duplicirao rute koje vec postoje u app.py (vidi api/__init__.py).
    from api.routes import processing as _p26

    for _rule, _fn, _m in (
        ("/revizija", _p26.revizija_stranica, ["GET"]),
        ("/api/review/kartice", _p26.review_kartice, ["GET"]),
        ("/api/review/odluka", _p26.review_odluka, ["POST"]),
        ("/api/review/odluke/stat", _p26.review_odluke_stat, ["GET"]),
        ("/api/review/prevedi", _p26.review_prevedi, ["POST"]),
        ("/api/review/zavrsi", _p26.review_zavrsi, ["POST"]),
        ("/api/review/zavrsi/status", _p26.review_zavrsi_status, ["GET"]),
    ):
        app.add_url_rule(_rule, endpoint="p26_" + _fn.__name__, view_func=_fn, methods=_m)

    from api.routes.blokovi import rute as _blokovi_rute

    _blokovi_rute(app)
