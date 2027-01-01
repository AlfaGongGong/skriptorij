from utils.file_utils import atomic_write_text
from api.routes.revizija_blokova import rute as _revizija_rute
from api.routes.kontrola import rute as _kontrola_rute
from api.routes.knjige import rute as _knjige_rute
from api.routes.status import rute as _status_rute
from api.routes.pokretanje import rute as _pokretanje_rute
from api.routes.flota import rute as _flota_rute
from api.routes.popravak import rute as _popravak_rute
from api.routes.dodatne import rute as _dodatne_rute
from api.routes.preuzimanje import rute as _preuzimanje_rute
from api.routes.ocjene import rute as _ocjene_rute
from api.routes.kljucevi import (  # noqa: F401
    _KEYS_LOCK,
    _MAX_PING_ERROR_LEN,
    _PING_CONNECT_TIMEOUT,
    _PING_READ_TIMEOUT,
    _dodaj_kljuc,
    _keys_cfg_load,
    _keys_cfg_save,
    _KeysCfgError,
    _kljucevi_stavke,
    _prov_cist,
)
from api.routes.kljucevi import rute as _kljucevi_rute
import contextlib
import json
import os
import re
import sys
import threading
import traceback
from pathlib import Path

from flask import (
    Flask,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
)

from api_fleet import FleetManager
from core.quality import _QUALITY_RESCUE_THRESHOLD as _PRAG_LOS
from utils.file_utils import putanja_u_mapi as _putanja_u_mapi
from utils.file_utils import secure_filename as _secure_filename


def _rebuild_epub(eng, shared_stats: dict, shared_controls: dict) -> None:
    """
    Pokretanje EPUB rebuild-a: HTML post-processing → finalize (pakovanje + kopiranje).
    Poziva se iz RETRO i REBUILD_EPUB modova.
    """
    from epub.packager import finalize

    try:
        eng.buildlive_epub()
    except Exception:
        logger.warning("[rebuild] zivi EPUB nije slozen", exc_info=True)
    finalize(eng)


_ENGINE_EPUB_RX = re.compile(r"Engine inicijaliziran:\s*([^\s<]+\.epub)")


def _ime_iz_loga(log: str) -> str:
    m = _ENGINE_EPUB_RX.search(log or "")
    return m.group(1) if m else ""


def _je_pomocna_datoteka(naziv: str) -> bool:
    """R16-14: nav/toc samo kao cijela rijec u imenu (Stockholm nije sadrzaj)."""
    ime = naziv.rsplit("/", 1)[-1].lower()
    return "booklyfi_00" in ime or bool({"nav", "toc"} & set(re.split(r"[^a-z]+", ime)))


# ── Fleet (B01-D2, R16-16: nista se ne pokrece pri uvozu modula) ──────────────
try:
    from config.settings import CONFIG_PATH as _CONFIG_PATH
except ImportError:
    _CONFIG_PATH = "dev_api.json"

import logging

logger = logging.getLogger("booklyfi.app")

_POZADINA_LOCK = threading.Lock()
_pozadina_pokrenuta = False


def _get_fleet() -> FleetManager:
    """Zajednicka flota procesa (api_fleet.get_shared_fleet): stvara se i registrira tek pri
    prvoj potrebi, ne pri uvozu app.py (uvoz u testovima ne ucitava config ni ne zove API-je)."""
    import api_fleet as _af

    return _af.get_shared_fleet(config_path=_CONFIG_PATH)


def pokreni_pozadinske_niti() -> bool:
    """R16-16: eksplicitni start pozadinskih niti (punjenje kesa modela i otkrivanje modela).
    Zove ga main.py prije app.run; uvoz app.py ih vise ne pokrece. Idempotentno; vraca True
    samo kad je start stvarno izvrsen."""
    global _pozadina_pokrenuta
    with _POZADINA_LOCK:
        if _pozadina_pokrenuta:
            return False
        _pozadina_pokrenuta = True
    try:
        from network.model_discovery import prime_cache_sync, start_background_discovery

        flota = _get_fleet()
        # prime_cache_sync ide u pozadinsku nit: sinkrono bi blokirao start (43 kljuca x 5 s timeout)
        threading.Thread(
            target=prime_cache_sync,
            args=(flota.fleet,),
            daemon=True,
            name="prime-cache",
        ).start()
        start_background_discovery(flota.fleet)
        print("[BOOKLYFI] Model discovery pokrenut (prime u background thread-u)")
    except Exception as _e:
        print(f"[BOOKLYFI] Model discovery nije pokrenut: {_e}")
    return True


# ── Shared state ─────────────────────────────────────────────────────────────
try:
    from config.settings import (
        CHECKPOINT_BASE_DIR,
        INPUT_DIR,
        OUTPUT_DIR,
        SERVER_RUN_ID,
        SHARED_CONTROLS,
        SHARED_STATS,
    )
except ImportError:
    INPUT_DIR = Path("data")
    OUTPUT_DIR = Path("data")
    SERVER_RUN_ID = "dev"
    CHECKPOINT_BASE_DIR = Path("data/_checkpoints")
    SHARED_STATS: dict = {
        "status": "IDLE",
        "pct": 0,
        "ok": "0 / 0",
        "skipped": 0,
        "current_file": "",
        "active_engine": "---",
        "fleet_active": 0,
        "live_audit": "",
        "output_file": "",
        "output_dir": "data",
        "est": "--:--:--",
        "quality_scores": {},
        "glosar_problemi": {},
        "knjiga_mode": None,
        "knjiga_mode_info": "",
    }
    SHARED_CONTROLS: dict = {"stop": False, "pause": False, "reset": False}

_engine_thread: threading.Thread | None = None


# ── Pomoćne ──────────────────────────────────────────────────────────────────


def _list_books() -> list[dict]:
    base = Path(INPUT_DIR)
    exts = {".epub", ".mobi", ".pdf"}
    books = []
    for p in sorted(base.glob("*")):
        if p.suffix.lower() in exts and not p.name.startswith("(LIVE)"):
            books.append(
                {
                    "name": p.name,
                    "path": str(p),
                    "size_bytes": p.stat().st_size,
                }
            )
    return books


def _find_epub(name: str) -> Path | None:
    for base in [OUTPUT_DIR, INPUT_DIR]:
        p = Path(base) / name
        if p.exists():
            return p
    return None


def _latest_prevedeno() -> Path | None:
    # FIX download: pokriva PREVEDENO_x.epub i x_PREVEDENO.epub; prvo aktivna knjiga,
    # tek onda najnovija (prije je uzimao najnoviji PREVEDENO_* bez obzira na knjigu).
    candidates = []
    for base in [OUTPUT_DIR, INPUT_DIR]:
        for pat in ("PREVEDENO_*.epub", "*_PREVEDENO.epub"):
            candidates += list(Path(base).glob(pat))
    candidates = [c for c in candidates if "styled" not in c.name.lower()]
    if not candidates:
        return None
    try:
        _cur = SHARED_STATS.get("current_file", "") or ""
        if not _cur:
            _lb = Path(INPUT_DIR) / "last_book.json"
            if _lb.exists():
                _cur = json.loads(_lb.read_text("utf-8")).get("last_book", "")
        _tok = [t for t in re.sub(r"[^a-z0-9]+", "_", Path(_cur).stem.lower()).split("_") if len(t) > 2][:6]
        if _tok:
            _akt = [c for c in candidates if all(t in re.sub(r"[^a-z0-9]+", "_", c.name.lower()) for t in _tok)]
            if _akt:
                return max(_akt, key=lambda p: p.stat().st_mtime)
            return None  # aktivna knjiga nema prevedeni EPUB: bolje 404 nego pogresna knjiga
    except Exception:
        logger.exception("[download] aktivna knjiga")
    return max(candidates, key=lambda p: p.stat().st_mtime)


def _latest_live() -> Path | None:
    candidates = list(Path(INPUT_DIR).glob("(LIVE)_*.epub"))
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def _mapa_knjige(book) -> Path | None:
    """P04: _skr_ mapa bas ove knjige ili None. Nikad najnovija ni 'slicna'."""
    if not book:
        return None
    p = Path(str(book))
    if p.suffix.lower() in (".html", ".xhtml", ".htm"):
        return None
    bez = re.sub(r"^(?:PREVEDENO_)+", "", p.stem, flags=re.IGNORECASE)
    bez = re.sub(r"(?:_PREVEDENO|_STYLED)+$", "", bez, flags=re.IGNORECASE)
    clean = re.sub(r"[^a-zA-Z0-9_\-]", "", bez)
    if not clean:
        return None
    base = Path(CHECKPOINT_BASE_DIR)
    tocna = base / f"_skr_{clean}"
    if any((tocna / "checkpoints").glob("*.chk")):
        return tocna
    from core.engine import _f10_skr_po_imenu

    k = _f10_skr_po_imenu(clean, base)
    if k is not None:
        return k
    md5 = re.search(r"[0-9a-f]{32}", clean)
    if md5:
        kand = [
            d for d in base.glob(f"_skr_*{md5.group(0)}*")
            if any((d / "checkpoints").glob("*.chk"))
        ]
        if len(kand) == 1:
            return kand[0]
    for ime in (clean, re.sub(r"[^a-zA-Z0-9_\-]", "", p.stem)):
        d = base / f"_skr_{ime}"
        if d.is_dir():
            return d
    return None


def _aktivna_knjiga() -> str:
    """P04: ime aktivne knjige (current_file je tokom obrade ime .html poglavlja)."""
    for v in (SHARED_STATS.get("current_file"), SHARED_STATS.get("aktivna_knjiga")):
        if v and Path(str(v)).suffix.lower() in (".epub", ".mobi", ".pdf"):
            return str(v)
    try:
        d = json.loads((Path(INPUT_DIR) / "last_book.json").read_text("utf-8"))
        return str(d.get("last_book", "") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def _zapamti_knjigu(ime: str) -> None:
    if SHARED_STATS.get("aktivna_knjiga") != ime:
        SHARED_STATS["quality_scores"] = {}
        SHARED_STATS.pop("skr_dir", None)
    SHARED_STATS["aktivna_knjiga"] = ime
    try:
        atomic_write_text(
            Path(INPUT_DIR) / "last_book.json",
            json.dumps({"last_book": ime}, ensure_ascii=False),
        )
    except OSError:
        logger.exception("[P04] last_book.json")


def _chk_dir(book) -> Path | None:
    d = _mapa_knjige(book)
    return d / "checkpoints" if d else None


def _get_checkpoint_count(book_path: Path) -> tuple[int, Path | None]:
    """Vraća (broj_checkpointa, checkpoint_dir) samo za datu knjigu."""
    d = _chk_dir(book_path.name)
    if d is None:
        return 0, None
    return (len(list(d.glob("*.chk"))) if d.exists() else 0), d


def _obrisi_checkpoint_i_kes(book: str) -> dict:
    """Briše cijeli _skr_ direktorij za datu knjigu."""
    from utils.checkpoint_cleaner import full_reset

    stem = re.sub(r"[^a-zA-Z0-9_\-]", "", Path(book).stem)
    return full_reset(stem)


# ── App factory ───────────────────────────────────────────────────────────────


def create_app() -> Flask:
    os.makedirs(INPUT_DIR, exist_ok=True)
    with contextlib.suppress(OSError):
        os.makedirs(OUTPUT_DIR, exist_ok=True)

    app = Flask(
        __name__,
        static_folder="static",
        template_folder="templates",
    )
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
    app.config["MAX_CONTENT_LENGTH"] = 200 * 1024 * 1024

    # L57: kad je BOOKLYFI_TOKEN postavljen, zahtjevi koji NE dolaze s loopbacka (drugi uredaji
    # na mrezi) moraju imati token: zaglavlje X-Booklyfi-Token, kolacic ili ?token= (jednom, pa kolacic).
    _LOOPBACK = ("127.0.0.1", "::1", "::ffff:127.0.0.1")

    @app.before_request
    def _l57_token():
        tok = os.environ.get("BOOKLYFI_TOKEN", "")
        if not tok or request.remote_addr in _LOOPBACK:
            return None
        import hmac as _hm

        poslano = (
            request.headers.get("X-Booklyfi-Token")
            or request.cookies.get("booklyfi_token")
            or request.args.get("token")
            or ""
        )
        if poslano and _hm.compare_digest(str(poslano), tok):
            return None
        return jsonify({"error": "Potreban je BOOKLYFI_TOKEN (otvori /?token=...)"}), 401

    @app.after_request
    def _l57_kolacic(resp):
        tok = os.environ.get("BOOKLYFI_TOKEN", "")
        if tok and request.remote_addr not in _LOOPBACK and request.args.get("token") == tok:
            resp.set_cookie(
                "booklyfi_token", tok, httponly=True, samesite="Lax", max_age=30 * 24 * 3600
            )
        return resp

    # ═════════════════════════════════════════════════════════════════════════
    # STRANICE
    # ═════════════════════════════════════════════════════════════════════════

    # Rute: api/routes/knjige.py
    _knjige_rute(app, sys.modules[__name__])

    # ═════════════════════════════════════════════════════════════════════════
    # MODELI
    # ═════════════════════════════════════════════════════════════════════════

    # Rute: api/routes/status.py
    _status_rute(app, sys.modules[__name__])

    # ═════════════════════════════════════════════════════════════════════════
    # QUALITY SCORES
    # ═════════════════════════════════════════════════════════════════════════

    # OCJENE KVALITETE: api/routes/ocjene.py
    _ocjene_rute(app, sys.modules[__name__])

    # ═════════════════════════════════════════════════════════════════════════
    # START — auto-detekcija moda, bez mode parametra
    # ═════════════════════════════════════════════════════════════════════════

    # Rute: api/routes/pokretanje.py
    _pokretanje_rute(app, sys.modules[__name__])

    # ═════════════════════════════════════════════════════════════════════════
    # KONTROLA — reset briše checkpoint + keš
    # ═════════════════════════════════════════════════════════════════════════

    # KONTROLA I RESET: api/routes/kontrola.py
    _kontrola_rute(app, sys.modules[__name__])

    # ═════════════════════════════════════════════════════════════════════════
    # API KLJUČEVI: api/routes/kljucevi.py
    _kljucevi_rute(app, lambda: _CONFIG_PATH, lambda: _get_fleet())

    # ═════════════════════════════════════════════════════════════════════════
    # FLEET
    # ═════════════════════════════════════════════════════════════════════════

    # Rute: api/routes/flota.py
    _flota_rute(app, sys.modules[__name__])

    # ═════════════════════════════════════════════════════════════════════════
    # DOWNLOAD
    # ═════════════════════════════════════════════════════════════════════════

    # PREUZIMANJE: api/routes/preuzimanje.py
    _preuzimanje_rute(app, sys.modules[__name__])

    # ═════════════════════════════════════════════════════════════════════════
    # REVIEW: api/routes/revizija_blokova.py
    _revizija_rute(app, sys.modules[__name__])

    # Rute: api/routes/popravak.py
    _popravak_rute(app, sys.modules[__name__])

    # Rute: api/routes/dodatne.py
    _dodatne_rute(app, sys.modules[__name__])

    return app


app = create_app()