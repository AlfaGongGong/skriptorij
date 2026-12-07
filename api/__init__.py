"""API paket — registrira Blueprint rute.

NAPOMENA: paket NIJE aktiviran u app.py create_app(); rute su u app.py,
a iz qualities.py i processing.py ih app.py prenosi pojedinacno (P2.3, P2.6).
C01b: mrtvi blueprinti (books, control, export, fleet, keys) su u archive/mrtve_rute.
"""

from flask import Flask

from api.routes.qualities import bp as quality_bp

from .routes import processing


def register_blueprints(app: Flask) -> None:
    """Registrira preostale Blueprint-e na Flask instancu."""
    app.register_blueprint(quality_bp)
    app.register_blueprint(processing.bp)
