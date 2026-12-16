"""Čišćenje checkpoint fajlova od JSON omotača i placeholder teksta."""

from utils.file_utils import atomic_write_text
import json
import logging
import re
import shutil
from pathlib import Path

logger = logging.getLogger(__name__)

try:
    from core.text_utils import _je_ai_anotacija as _detect_anotacija
except ImportError:
    logging.warning(
        "checkpoint_cleaner: core.text_utils nedostupan — detekcija anotacija isključena"
    )
    _detect_anotacija = None

_PLACEHOLDERS = {
    "lektorisani tekst ovdje",
    "korigirani tekst ovdje",
    "lektorirani tekst ovdje",
    "prevedeni tekst ovdje",
    "molim te, pošalji tekst za obradu. čekam ga.",
    "pošalji tekst za obradu.",
    "čekam ga.",
    "[prijevod ovdje]",
    "[lektura ovdje]",
    "[tekst ovdje]",
    "ovdje unesite tekst",
    "tekst za lekturu",
    "tekst za prijevod",
}

_PHANTOM_CONTAINS = [
    "molim te, pošalji tekst",
    "pošalji tekst za obradu",
    "naravno, evo lektoriranog",
    "naravno, evo prijevoda",
    "evo lektoriranog teksta:",
    "evo prijevoda:",
    "evo korigiranog teksta:",
    "svakako, evo",
    "kao što ste tražili",
    "kao što si tražio",
]


def _ocisti_escape(text: str) -> str:
    """2026-10-23: ocisti escape-ovane navodnike u HTML-u.

    class=„galley-rw" → class="galley-rw"
    class=\"galley-rw\" → class="galley-rw"
    \" → "
    """
    import re as _re

    # class=„X" ili class=„X” → class="X"
    text = _re.sub(r'=„([^"„”]*)["”]', r'="\1"', text)
    # class=\"X\" → class="X"
    text = _re.sub(r'=\\"([^"\\]*)\\"', r'="\1"', text)
    # class=\"X → class="X"
    text = _re.sub(r'=\\"([^"\\]*)', r'="\1"', text)
    # Ostali \" → " (samo van JSON konteksta)
    text = text.replace('\\"', '"')
    return text


def _ocisti_json_wrapper(sadrzaj: str) -> str:
    # 2026-10-23: ukloni chunk_sha komentar pre provere
    sha_prefix = ""
    stripped = sadrzaj.strip()
    if stripped.startswith("<!--"):
        idx = stripped.find("-->")
        if idx > 0:
            sha_prefix = stripped[: idx + 3] + "\n"
            stripped = stripped[idx + 3 :].strip()

    if not stripped.startswith("{"):
        # 2026-10-23: ocisti escape-ovane navodnike i u cistom HTML-u
        _cleaned_html = _ocisti_escape(stripped)
        if _cleaned_html != stripped:
            return sha_prefix + _cleaned_html
        return sadrzaj

    # 2026-10-23: ocisti \" i \„ pre json.loads (Google/Gemma kvari escape)
    _cleaned = stripped.replace("\\„", '"').replace('\\"', '"')
    try:
        import json as _json_try

        _data = _json_try.loads(_cleaned)
        for _k in ("finalno_polirano", "korektura", "tekst", "prijevod"):
            if _k in _data and isinstance(_data[_k], str) and _data[_k].strip():
                _extracted = _data[_k].strip()
                if _extracted.lower() not in _PLACEHOLDERS:
                    return sha_prefix + _extracted
    except (ValueError, TypeError) as _e:
        logger.warning("[C2_parse] checkpoint_cleaner.py:96 %s", _e)
        # FIX 2026-10-30: ako JSON pukne, vrati original — ne propagiraj gore
        return sadrzaj

    # Normalizuj tipografske navodnike → ASCII za potrebe json.loads.
    # AI modeli ponekad koriste „..." umjesto ASCII "" čak i u JSON omotaču.
    _TYPO_Q = re.compile(r"[\u201e\u201c\u201d\u2018\u2019\u201a\u201b]")

    for candidate in (stripped, _TYPO_Q.sub('"', stripped)):
        try:
            data = json.loads(candidate)
            for k in ("finalno_polirano", "korektura", "tekst", "prijevod"):
                if k in data and isinstance(data[k], str) and data[k].strip():
                    extracted = data[k].strip()
                    if extracted.lower() not in _PLACEHOLDERS:
                        return extracted
        except (json.JSONDecodeError, ValueError):
            logger.warning("[C2_parse] checkpoint_cleaner.py:111 Exception")

    # FIX 2026-09-25: normaliziraj tipografske navodnike u stripped
    stripped_norm = _TYPO_Q.sub('"', stripped)
    # Regex fallback — handles truncated or malformed JSON wrappers.
    for k in ("finalno_polirano", "korektura", "tekst", "prijevod"):
        m = re.search(
            rf'"{k}"\s*:\s*"((?:[^"\\]|\\.)*)',
            stripped_norm,
            re.DOTALL,
        )
        if m:
            raw_val = m.group(1)
            try:
                # json.loads handles all JSON escape sequences (\n, \t, \\, \", …)
                extracted = json.loads(f'"{raw_val}"')
            except (json.JSONDecodeError, ValueError):
                extracted = raw_val
            extracted = extracted.strip()
            if extracted and extracted.lower() not in _PLACEHOLDERS:
                return extracted
        # Pohlepni fallback (.+) — namjerno hvata vrijednosti s neescape-danim
        # ASCII navodnicima unutar HTML sadržaja. Backtracking je O(n), nije eksponencijalan.
        m2 = re.search(
            rf'"{k}"\s*:\s*"(.+)"\s*\}}?\s*$',
            stripped,
            re.DOTALL,
        )
        if m2:
            extracted = m2.group(1).strip()
            if extracted and extracted.lower() not in _PLACEHOLDERS:
                return extracted
    # Fallback za truncated JSON — AI ponekad vrati {"korektura": "<div ..."}
    # bez zatvorene viticaste zagrade. Regex izvlaci vrijednost do kraja.
    import re as _re_fb

    m_fb = _re_fb.search(
        r'"(?:finalno_polirano|korektura|tekst|prijevod)"\s*:\s*"',
        stripped,
    )
    if m_fb:
        rest = stripped[m_fb.end() :]
        rest = rest.replace('\\\\"', '"').replace("\\\\", "\\").replace('\\"', '"')
        rest = rest.replace("\\n", "\n").replace("\\t", "\t")
        rest = rest.rstrip().rstrip('"').rstrip("}").rstrip()
        if len(rest) > 20:
            return rest

    return sadrzaj


_REASONING_MARKERS = (
    "the user wants",
    "let me analyze",
    "let me analyze",
    "let me fix",
    "i need to",
    "original text with",
    "analysing the",
    "i'll analyze",
)


def _je_placeholder(sadrzaj: str) -> bool:
    # M02_ZAJEDNICKI: marker NEPREVEDENO nikad nije prijevod
    if "[[NEPREVEDENO" in (sadrzaj or ""):
        return True
    # 2026-10-23: prekinut JSON wrapper (pocinje sa { ali nema })
    _s = sadrzaj.strip()
    if _s.startswith("<!--"):
        _idx = _s.find("-->")
        if _idx > 0:
            _s = _s[_idx + 3 :].strip()
    if _s.startswith("{") and not _s.rstrip().endswith("}"):
        return True  # prekinut JSON

    # 2026-10-23: reasoning markeri
    if any(_m in _s[:500].lower() for _m in _REASONING_MARKERS):
        return True

    cist = re.sub(r"<[^>]+>", "", sadrzaj).strip().lower()
    if cist in _PLACEHOLDERS or len(cist) < 5:
        return True
    if len(cist) < 150:
        for fraza in _PHANTOM_CONTAINS:
            if fraza in cist:
                return True
    # Provjeri je li sadržaj AI anotacija umjesto čistog teksta
    if _detect_anotacija is not None and _detect_anotacija(sadrzaj):
        return True
    return False


def _no_cisti_chk_fajlove(checkpoint_dir: Path, log_fn=None) -> int:
    if not checkpoint_dir.exists():
        return 0
    popravljeno = obrisano = 0
    for chk in checkpoint_dir.glob("*.chk"):
        try:
            sadrzaj = chk.read_text("utf-8", errors="ignore")
            if not sadrzaj.strip():
                continue
            ocisceno = _ocisti_json_wrapper(sadrzaj)
            if _je_placeholder(ocisceno):
                chk.unlink()
                obrisano += 1
                continue
            if ocisceno != sadrzaj:
                atomic_write_text(chk, ocisceno, encoding="utf-8")
                popravljeno += 1
        except Exception as e:
            if log_fn:
                log_fn(f"⚠️ Greška pri čišćenju {chk.name}: {e}", "warning")
    if log_fn and (popravljeno or obrisano):
        log_fn(
            f"🧹 Checkpoint čišćenje: {popravljeno} JSON omotača uklonjeno, "
            f"{obrisano} placeholder/anotacija fajlova obrisano.",
            "tech",
        )
    return popravljeno + obrisano


def full_reset(book_stem: str, log_fn=None) -> dict:
    """
    Potpuni reset za jednu knjigu:
      1. Briše cijeli _skr_<book_stem> direktorij unutar CHECKPOINT_BASE_DIR
         (uključuje sve .chk, book_analysis.json, quality_scores.json, ...)
      2. Vraća rječnik s info o tome šta je obrisano.

    Parametri:
        book_stem   — čisti stem naziva knjige (bez ekstenzije i specijalnih znakova),
                      npr. "MojaKnjiga" ili "My_Book_Title"
        log_fn      — opcionalna log funkcija, prima (poruka, tip) poziv

    Vraća:
        {
            "ok": bool,
            "obrisano_dir": str | None,   # putanja obrisanog direktorija
            "greska": str | None,
        }
    """
    from config.settings import CHECKPOINT_BASE_DIR

    # P03-D1: samo tocno ime mape; slicno ime se prijavljuje, nikad ne brise
    clean_stem = re.sub(r"[^a-zA-Z0-9_\-]", "", book_stem or "")
    bez = re.sub(r"^(?:PREVEDENO_)+", "", clean_stem, flags=re.IGNORECASE)
    bez = re.sub(r"(?:_PREVEDENO|_STYLED)+$", "", bez, flags=re.IGNORECASE)

    work_dir = None
    for ime in (clean_stem, bez):
        if ime and (CHECKPOINT_BASE_DIR / f"_skr_{ime}").is_dir():
            work_dir = CHECKPOINT_BASE_DIR / f"_skr_{ime}"
            break

    if work_dir is None:
        slicne = []
        if bez:
            slicne = sorted(p.name for p in CHECKPOINT_BASE_DIR.glob(f"_skr_{bez[:10]}*"))
        msg = f"ℹ️ full_reset: nema mape tocno za '{book_stem}', nista nije obrisano."
        if slicne:
            msg += " Slicne mape (ostavljene): " + ", ".join(slicne[:5])
        if log_fn:
            log_fn(msg, "warning" if slicne else "info")
        return {"ok": True, "obrisano_dir": None, "greska": None}

    try:
        shutil.rmtree(work_dir)
        msg = f"🗑️ full_reset: obrisan '{work_dir}'"
        if log_fn:
            log_fn(msg, "system")
        return {"ok": True, "obrisano_dir": str(work_dir), "greska": None}
    except Exception as e:
        msg = f"⚠️ full_reset greška pri brisanju '{work_dir}': {e}"
        if log_fn:
            log_fn(msg, "warning")
        return {"ok": False, "obrisano_dir": str(work_dir), "greska": str(e)}