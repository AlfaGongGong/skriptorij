import os as _os_v; _os_v.environ["BOOKLYFI_VERIFIER"] = _os_v.environ.get("BOOKLYFI_VERIFIER_ON", "0")  # verifikator ukljucen po defaultu
_os_v.environ.setdefault("BOOKLYFI_VERIFIER_FIX", "1")  # P2.19.3: verifikator ponovno prevodi flagirane blokove (kvaliteta > brzina)
import atexit
import contextlib
import json
import logging
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

# Uvoz fabrike aplikacije i dijeljenog stanja
from app import app, pokreni_pozadinske_niti  # B01-D2 (R16-16)
from config.logging_config import configure_logging
from config.settings import PORT, SHARED_CONTROLS, SHARED_STATS

logger = logging.getLogger("booklyfi.main")

# ── Putanje ──────────────────────────────────────────────────────────────────
# Prilagodi ako su tvoje putanje drugačije
_BASE = Path(__file__).parent
# Koristi apsolutne putanje iz config/settings.py
try:
    from config.settings import INPUT_DIR as _CFG_INPUT_DIR

    PROJECTS_ROOT = str(_CFG_INPUT_DIR)
    INPUT_DIR = str(_CFG_INPUT_DIR)
except ImportError:
    PROJECTS_ROOT = os.environ.get("PROJECTS_ROOT", str(_BASE / "projects"))
    INPUT_DIR = os.environ.get("INPUT_DIR", str(_BASE / "data"))

_INTRO_LOADED = True

# ANSI boje
_GREEN = "\x1b[1;92m"
_RED = "\x1b[1;91m"
_BRED = "\x1b[1;97;41m"
_YELLOW = "\x1b[1;93m"
_CYAN = "\x1b[1;96m"
_RESET = "\x1b[0m"

_AUDIT_INTERVAL = 300  # sekundi (5 minuta)


# ============================================================================
# FLASK AUDIT THREAD
# ============================================================================
def _flask_audit_loop(port: int) -> None:
    """Svakih 5 minuta provjerava dostupnost Flask servera."""
    import urllib.error
    import urllib.request

    url = f"http://127.0.0.1:{port}/api/status"
    time.sleep(15)

    while True:
        ts = time.strftime("%H:%M:%S")
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                code = resp.getcode()
                status = SHARED_STATS.get("status", "?")
                pct = SHARED_STATS.get("pct", 0)
                engine = SHARED_STATS.get("active_engine", "---")
                sys.stdout.write(
                    f"{_GREEN}[AUDIT {ts}] ✅ Flask OK (HTTP {code}) | "
                    f"status={status} | pct={pct}% | engine={engine}{_RESET}\n"
                )
                sys.stdout.flush()
        except urllib.error.URLError as exc:
            sys.stdout.write(
                f"{_BRED}[AUDIT {ts}] ❌ FLASK NEDOSTUPAN — {exc.reason}{_RESET}\n"
            )
            sys.stdout.flush()
        except Exception as exc:
            sys.stdout.write(
                f"{_RED}[AUDIT {ts}] ⚠️  Audit greška: {type(exc).__name__}: {exc}{_RESET}\n"
            )
            sys.stdout.flush()

        time.sleep(_AUDIT_INTERVAL)


# ============================================================================
# PID FAJL — sprječava dvostruko pokretanje servera
# ============================================================================
# FIX: dodano da se main.py moze pokrenuti ponovo bez rucnog ubijanja
# prethodne instance — sprjecava "Address already in use" pri restartu.
_PID_FILE = _BASE / ".skriptorij_server.pid"


def _pid_is_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # Proces postoji ali nije nas (drugi user) — tretiraj kao živ.
        return True
    return True


_SERVER_ZNAKOVI = ("main.py", "run.py", "app.py", "booklyfi", "skriptorij")


def _pid_je_nasa(pid: int, znakovi=None):
    """L62a: True ako cmdline procesa izgleda kao nas server, False ako je to
    tudi proces (PID iz starog fajla se reciklirao), None ako se ne moze procitati."""
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return None
    cmd = raw.replace(b"\x00", b" ").decode("utf-8", "ignore").lower()
    if not cmd.strip():
        return None
    if znakovi is not None:
        return any(z in cmd for z in znakovi)
    # P30: zadano je stroga provjera: "main.py" u cmdline-u i (put projekta u cmdline-u
    # ili radna mapa procesa = mapa projekta). Prije su "app.py"/"run.py"/"skriptorij"
    # hvatali tudje procese kad se PID reciklirao.
    if "main.py" not in cmd:
        return False
    baza = str(_BASE.resolve()).lower()
    if baza in cmd:
        return True
    try:
        cwd = os.path.realpath(os.readlink(f"/proc/{pid}/cwd")).lower()
    except OSError:
        return None
    return cwd == baza


def _kill_previous_instance() -> None:
    """Ako je stara instanca servera i dalje živa (po PID fajlu), gasi je
    prije nego nova krene."""
    if not _PID_FILE.exists():
        return
    try:
        old_pid = int(_PID_FILE.read_text(encoding="utf-8").strip())
    except (ValueError, OSError):
        _PID_FILE.unlink(missing_ok=True)
        return

    if old_pid == os.getpid() or not _pid_is_alive(old_pid):
        _PID_FILE.unlink(missing_ok=True)
        return

    if _pid_je_nasa(old_pid) is False:
        print(
            f"{_YELLOW}[BOOKLYFI]{_RESET} PID {old_pid} iz starog fajla nije nas server — ne diram taj proces."
        )
        _PID_FILE.unlink(missing_ok=True)
        return

    print(
        f"{_YELLOW}[BOOKLYFI]{_RESET} Zatečena živa instanca (PID {old_pid}) — gasim je..."
    )
    try:
        os.kill(old_pid, signal.SIGTERM)
    except ProcessLookupError:
        _PID_FILE.unlink(missing_ok=True)
        return
    except PermissionError:
        print(
            f"{_RED}[BOOKLYFI]{_RESET} Nemam dozvolu da ugasim PID {old_pid} — nastavljam, moguć je konflikt na portu."
        )
        return

    for _ in range(20):  # do ~5 sekundi
        if not _pid_is_alive(old_pid):
            break
        time.sleep(0.25)
    else:
        print(f"{_RED}[BOOKLYFI]{_RESET} PID {old_pid} se ne gasi — šaljem SIGKILL...")
        try:
            os.kill(old_pid, signal.SIGKILL)
            time.sleep(0.5)
        except ProcessLookupError:
            pass

    _PID_FILE.unlink(missing_ok=True)


def _write_pid_file() -> None:
    with contextlib.suppress(OSError):
        _PID_FILE.write_text(str(os.getpid()), encoding="utf-8")


def _remove_pid_file() -> None:
    with contextlib.suppress(OSError):
        _PID_FILE.unlink(missing_ok=True)


# ============================================================================
# GRACEFUL SHUTDOWN
# ============================================================================
_GASENJE = {"u_tijeku": False}


def _graceful_shutdown(_signum, _frame):
    if _GASENJE["u_tijeku"]:
        # drugi signal: korisnik ne zeli cekati -> odmah van (P30)
        _remove_pid_file()
        os._exit(130)
    _GASENJE["u_tijeku"] = True
    SHARED_CONTROLS["stop"] = True
    SHARED_STATS["status"] = "ZAUSTAVLJENO"
    print(
        f"\n{_YELLOW}[SHUTDOWN] Signal primljen — zaustavljam server (drugi CTRL+C gasi odmah)...{_RESET}"
    )
    _remove_pid_file()
    sys.exit(0)


# ============================================================================
# POMOĆNA FUNKCIJA — aktivna knjiga
# ============================================================================
def _resolve_book() -> str:
    """Vraća naziv aktivne knjige iz SHARED_STATS ili last_book.json."""
    book = SHARED_STATS.get("current_file", "")
    if book:
        return book
    lbp = _BASE / "last_book.json"  # uvijek relativno od projekta
    if lbp.exists():
        with contextlib.suppress(Exception):
            book = json.loads(lbp.read_text("utf-8")).get("last_book", "")
    return book


def _termux_wake_lock():
    if shutil.which("termux-wake-lock"):
        with contextlib.suppress(subprocess.TimeoutExpired, OSError):
            subprocess.run(["termux-wake-lock"], check=False, timeout=10)
        _WAKE["aktivan"] = True
    else:
        print(f"{_YELLOW}[WARN]{_RESET} termux-api nije instaliran, wake-lock preskočen")


_WAKE = {"aktivan": False}


def _termux_wake_unlock():
    if not _WAKE["aktivan"]:
        return  # P30: otpusti se samo jednom (finally + atexit)
    _WAKE["aktivan"] = False
    if shutil.which("termux-wake-unlock"):
        with contextlib.suppress(subprocess.TimeoutExpired, OSError):
            subprocess.run(["termux-wake-unlock"], check=False, timeout=10)
    else:
        print(f"{_YELLOW}[WARN]{_RESET} termux-api nije instaliran, wake-unlock preskočen")




# ── Gemini TTS proxy endpoint (2026-11-02; P30: logika je u utils/tts_proxy.py) ──
# Lokalni endpoint za TTS Server plugin: Flask zove Gemini API iz Pythona,
# plugin zove 127.0.0.1:8080/tts/gemini. Zaobilazi drake.net probleme.

@app.route("/tts/gemini", methods=["POST"])
def tts_gemini_endpoint():
    """Body: {"text": "...", "voice": "Kore", "keys": ["..."]}.
    Vraca MP3 (audio/mpeg) ili JSON gresku."""
    from flask import Response, jsonify, request

    from config.settings import CONFIG_PATH
    from utils import tts_proxy as _tts

    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "Tijelo mora biti JSON objekt"}), 400
        text = str(data.get("text") or "").strip()
        if not text:
            return jsonify({"error": "Prazan text"}), 400
        if len(text) > _tts.MAX_TEKST:
            return jsonify({"error": f"Tekst je predug (najvise {_tts.MAX_TEKST} znakova)"}), 413
        keys = _tts.ucitaj_kljuceve(data.get("keys"), CONFIG_PATH)
        if not keys:
            return jsonify({"error": "Nema Gemini kljuceva"}), 400
        if not _tts.ffmpeg_dostupan():
            return jsonify({"error": "ffmpeg nije instaliran (pkg install ffmpeg)"}), 503
        pcm, rate, greska = _tts.zovi_gemini_tts(text, data.get("voice"), keys, pamcenje=_tts.PAMCENJE)
        if greska:
            return jsonify({"error": "Svi kljucevi pali", "last": greska}), 502
        mp3 = _tts.pcm_u_mp3(pcm, rate)
        return Response(mp3, mimetype="audio/mpeg")
    except Exception as e:
        logger.exception("[tts] neocekivana greska")
        return jsonify({"error": f"{type(e).__name__}: {str(e)[:200]}"}), 500

# ── Kraj Gemini TTS endpoint ────────────────────────────────────────────────

if __name__ == "__main__":
    import os as _os
    _host = _os.environ.get("BOOKLYFI_HOST", "127.0.0.1")
    configure_logging(os.environ.get("BOOKLYFI_LOG_LEVEL") or logging.ERROR)
    os.system("clear" if os.name == "posix" else "cls")

    signal.signal(signal.SIGTERM, _graceful_shutdown)
    signal.signal(signal.SIGINT, _graceful_shutdown)

    _kill_previous_instance()
    _write_pid_file()

    if _host not in ("127.0.0.1", "localhost", "::1") and not _os.environ.get("BOOKLYFI_TOKEN"):
        import secrets as _secrets

        _os.environ["BOOKLYFI_TOKEN"] = _secrets.token_urlsafe(12)
        print(
            f"{_YELLOW}[BOOKLYFI]{_RESET} Server je dostupan s mreže ({_host}); drugi uređaji trebaju token."
            f" Otvori s drugog uređaja: http://<IP>:{PORT}/?token={_os.environ['BOOKLYFI_TOKEN']}"
        )
    print(f"{_GREEN}[BOOKLYFI]{_RESET} Server na http://{_host}:{PORT}…")
    if _INTRO_LOADED:
        print(f"{_CYAN}[BOOKLYFI]{_RESET} Intro animacija: AKTIVAN")
    print(f"{_YELLOW}[BOOKLYFI]{_RESET} CTRL+C za zaustavljanje.\n")

    def _open_browser():
        time.sleep(1.5)
        # FIX: cache-bust query param — tjera browser da povuce svjezu
        # stranicu umjesto stare iz keša/service workera (bez rucnog
        # hard-refresha nakon svakog restarta servera).
        url = f"http://127.0.0.1:{PORT}/?_fresh={int(time.time())}"
        try:
            TERMUX_OPEN = "/data/data/com.termux/files/usr/bin/termux-open-url"
            if os.path.exists(TERMUX_OPEN):
                rc = subprocess.run([TERMUX_OPEN, url], capture_output=True).returncode
                if rc != 0:
                    print(
                        f"{_YELLOW}[BOOKLYFI]{_RESET} termux-open-url exit {rc} — otvori ručno: {url}"
                    )
            else:
                if not webbrowser.open(url):
                    print(
                        f"{_YELLOW}[BOOKLYFI]{_RESET} Browser se nije otvorio — otvori ručno: {url}"
                    )
        except Exception:
            logger.debug("[C3_fallback] main.py:221 Exception")

    threading.Thread(target=_open_browser, daemon=True).start()

    threading.Thread(
        target=_flask_audit_loop,
        args=(PORT,),
        daemon=True,
        name="flask-audit",
    ).start()

    _termux_wake_lock()
    atexit.register(_termux_wake_unlock)

    pokreni_pozadinske_niti()  # B01-D2 (R16-16): flota i otkrivanje modela tek pri stvarnom startu

    try:
        app.run(
            host=_host, port=PORT, debug=False, use_reloader=False, threaded=True
        )
    except Exception as exc:
        sys.stdout.write(
            f"{_BRED}[KRITIČNA GREŠKA] Flask se nije pokrenuo: "
            f"{type(exc).__name__}: {exc}{_RESET}\n"
        )
        sys.stdout.write(traceback.format_exc())
        sys.stdout.flush()
        sys.exit(1)
    finally:
        _termux_wake_unlock()
        _remove_pid_file()