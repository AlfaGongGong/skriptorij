"""Centralne postavke i dijeljeno stanje aplikacije."""

import os
import sys
import tempfile
import uuid
from pathlib import Path

# ── Server ────────────────────────────────────────────────────────────────────
def _int_okolina(naziv: str, zadano: int, najmanje: int = 1, najvise: int = 65535) -> int:
    """Cijeli broj iz varijable okoline; neispravna vrijednost ne ruši uvoz (P30)."""
    try:
        v = int(os.environ.get(naziv, zadano))
    except (TypeError, ValueError):
        return zadano
    return v if najmanje <= v <= najvise else zadano


PORT: int = _int_okolina("SKRIPTORIJ_PORT", 8080)

# Unique ID for this server process — changes on every restart
SERVER_RUN_ID: str = str(uuid.uuid4())

# ── Korijenski direktorij projekta (apsolutno, uvijek tačno bez obzira na cwd) ──
# __file__ je config/settings.py → .parent je config/ → .parent je root projekta
_PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent

# ── Putanje ──────────────────────────────────────────────────────────────────

# Ulazni direktorij za knjige koje čekaju prijevod
INPUT_DIR: Path = Path(
    os.environ.get(
        "SKRIPTORIJ_INPUT_DIR",
        os.path.join(os.path.expanduser("~"), "Skriptorij", "data"),
    )
)
try:
    os.makedirs(INPUT_DIR, exist_ok=True)
except OSError as _exc:
    _rez = _PROJECT_ROOT / "data"
    print(f"[settings] INPUT_DIR {INPUT_DIR} nije moguce napraviti ({_exc}); koristim {_rez}", file=sys.stderr)
    INPUT_DIR = _rez
    os.makedirs(INPUT_DIR, exist_ok=True)

# Izlazni direktorij — Moon+ Reader biblioteka na Androidu.
_DEFAULT_OUTPUT = "/storage/emulated/0/Books/MoonReader/booklyfi"
OUTPUT_DIR: Path = Path(os.environ.get("SKRIPTORIJ_OUTPUT_DIR", _DEFAULT_OUTPUT))

try:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
except OSError:
    print(f"[settings] OUTPUT_DIR {OUTPUT_DIR} nije dostupan; izlaz ide u {INPUT_DIR}", file=sys.stderr)
    OUTPUT_DIR = INPUT_DIR

# ── Checkpoint putanje ────────────────────────────────────────────────────────
_ANDROID_CHECKPOINT_DIR = Path("/storage/emulated/0/booklyfi_checkpoints")
_LOCAL_CHECKPOINT_DIR = INPUT_DIR / "_checkpoints"


def _resolve_checkpoint_base() -> Path:
    """Pokušava koristiti Android storage, pada na lokalnu putanju."""
    try:
        _ANDROID_CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
        # jedinstveno ime: dva procesa ne brisu jedan drugome probnu datoteku
        with tempfile.NamedTemporaryFile(dir=_ANDROID_CHECKPOINT_DIR, prefix=".write_test_"):
            pass
        return _ANDROID_CHECKPOINT_DIR
    except OSError as exc:
        print(
            f"[settings] {_ANDROID_CHECKPOINT_DIR} nije dostupan ({exc}); "
            f"checkpointi idu u {_LOCAL_CHECKPOINT_DIR}",
            file=sys.stderr,
        )
        _LOCAL_CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
        return _LOCAL_CHECKPOINT_DIR


CHECKPOINT_BASE_DIR: Path = _resolve_checkpoint_base()

# ── FIX: CONFIG_PATH mora biti apsolutna putanja ──────────────────────────────
# Staro: CONFIG_PATH = os.environ.get("SKRIPTORIJ_CONFIG", "dev_api.json")
# Problem: relativna putanja "dev_api.json" se rješava od cwd(), a ne od
#          mjesta gdje je projekat. Kad Termux pokrene app iz drugog direktorija,
#          FleetManager tiho ne učita ni jedan ključ → "Nema provajdera u floti."
# Ispravno: uvijek koristiti apsolutnu putanju relativnu od korijena projekta.
CONFIG_PATH: str = os.environ.get(
    "SKRIPTORIJ_CONFIG",
    str(_PROJECT_ROOT / "dev_api.json"),  # ← apsolutna putanja
)

# Ime projekta (koristi se u logovima i imenima direktorija)
PROJECTS_ROOT: Path = INPUT_DIR

# ── G18: putanje (jedan izvor istine; sve se moze nadjacati okolinom) ──────────
# Na Androidu (Termux) ostaju stare lokacije; bez /storage/emulated/0 pada na ~/Skriptorij.
PROJECT_ROOT: Path = _PROJECT_ROOT
_ANDROID_BOOKS = Path("/storage/emulated/0/Books/MoonReader")
_HOME_SKR = Path(os.path.expanduser("~")) / "Skriptorij"


def _android_ili(rel: str, lokalno: Path) -> Path:
    return _ANDROID_BOOKS / rel if Path("/storage/emulated/0").is_dir() else lokalno


# B02 (R18a-8): izvorni (EN) EPUB-ovi i Download mapa
ORIGINALI_DIR: Path = Path(
    os.environ.get("BOOKLYFI_ORIGINALI_DIR") or _android_ili("original", _HOME_SKR / "original")
)
DOWNLOAD_DIR: Path = Path(
    os.environ.get("BOOKLYFI_DOWNLOAD_DIR")
    or (
        "/storage/emulated/0/Download"
        if Path("/storage/emulated/0").is_dir()
        else Path(os.path.expanduser("~")) / "Downloads"
    )
)

KANON_DIR: Path = Path(
    os.environ.get("BOOKLYFI_KANON_DIR") or (_PROJECT_ROOT / "data" / "kanon" / "knjige")
)
KANON_ZRCALO_DIR: Path = Path(
    os.environ.get("BOOKLYFI_KANON_ZRCALO_DIR") or _android_ili("kanon", _HOME_SKR / "kanon")
)
STYLED_DIR: Path = Path(
    os.environ.get("BOOKLYFI_STYLED_DIR") or _android_ili("STYLED", _HOME_SKR / "STYLED")
)
ORNAMENTS_DIR: Path = Path(
    os.environ.get("BOOKLYFI_ORNAMENTS_DIR")
    or _android_ili("ornaments_small_size", _HOME_SKR / "ornaments_small_size")
)

# ── Dijeljeno stanje (zajednički rječnik između Flask threada i processing threada) ─
SHARED_STATS: dict = {
    "status": "IDLE",
    "active_engine": "---",
    "current_file": "---",
    "current_file_idx": 0,
    "total_files": 0,
    "current_chunk_idx": 0,
    "total_file_chunks": 0,
    "ok": "0 / 0",
    "skipped": "0",
    "pct": 0,
    "est": "--:--:--",
    "fleet_active": 0,
    "live_audit": "Sistem spreman. Čekam inicijalizaciju...",
    "output_file": "",
    "output_dir": str(OUTPUT_DIR),
    "stvarno_prevedeno": 0,
    "spaseno_iz_checkpointa": 0,
    "quality_scores": {},
    "glosar_problemi": {},
    "knjiga_mode": None,
    "knjiga_mode_info": "",
}

SHARED_CONTROLS: dict = {
    "pause": False,
    "stop": False,
    "reset": False,
}


# FIX: Cloudflare Workers AI account ID (nije tajna, kao username)
_os = os  # kompatibilnost: stari uvozi koriste _os

CLOUDFLARE_ACCOUNT_ID = _os.environ.get(
    "CLOUDFLARE_ACCOUNT_ID", "60937b61622ebe7bf0d85c1a9dcfc85a"
)
