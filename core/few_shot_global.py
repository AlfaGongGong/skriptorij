"""
Globalni Few-Shot — uci iz svih obradenih knjiga.
BEZ DEGRADACIJE: koristi se samo za NOVE chunkove, ne mijenja postojece.

P17 (R10a-16..23; opisi nepoznati, popravak izveden iz koda):
  - prazan popis zabranjenih oblika vise ne odbija SVE primjere;
  - popis zabranjenih oblika se osvjezava kad se promijene njegove datoteke;
  - primjer nosi oznaku knjige; primjer iz tude ili neoznacene knjige ide u prompt
    samo ako nema vlastitih imena (inace uci model imenima iz druge knjige);
  - najvise MAX_PO_KNJIZI novih primjera po knjizi;
  - baza se cita jednom po promjeni datoteke, slicnost ide kroz brzi predfilter;
  - kontaminirani parovi (korektura, odsjeceni JSON, markeri) ne ulaze u bazu.
"""

import json
import logging
import os
import re
import shutil
import threading
from difflib import SequenceMatcher
from pathlib import Path

FEW_SHOT_PATH = Path(__file__).parent.parent / "data" / "few_shot_primjeri.json"
_STARO_IME = "few_shot_abercombie.json"  # R10a-15: baza je nosila ime jedne knjige
logger = logging.getLogger(__name__)
MAX_SHOTS = 5000
MAX_PO_KNJIZI = 1500
_LOCK = threading.Lock()  # pisanje u bazu
_CACHE_LOCK = threading.RLock()  # predmemorija citanja
MIN_SCORE = 9.0  # BEZ DEGRADACIJE: samo odlicni (9+) idu u bazu
MIN_SIMILARITY = 0.4  # pasusi iz razlicitih knjiga rijetko imaju >0.5
_DUP_PRAG = 0.90
_NIKAD = re.compile(r"(?!x)x")
_CACHE = {"sig": None, "shots": [], "norm": []}


def _norm(s):
    return re.sub(r"\s+", " ", str(s)).strip().lower()


# ── zabranjeni oblici ────────────────────────────────────────────────────────
def _regex_iz_oblika(oblici):
    """Prazan popis = regex koji nikad ne pogadja (prazna alternacija pogadjala bi SVAKI tekst)."""
    if not oblici:
        return _NIKAD
    # R10a-16: cijela rijec, ne prefiks ("Vuk" ne izbacuje "Vukovi" ni "Vukovar")
    return re.compile(
        r"(?<!\w)(?:"
        + "|".join(re.escape(o) for o in sorted(oblici, key=len, reverse=True))
        + r")(?!\w)"
    )


def _zabranjeni_izvori():
    korijen = Path(__file__).parent.parent / "data"
    izvori = [korijen / "few_shot_zabranjeni.json"]
    try:
        izvori += sorted((korijen / "kanon" / "knjige").glob("*.json"))
    except OSError:
        pass
    return izvori


def _zabranjeni_potpis():
    pot = []
    for p in _zabranjeni_izvori():
        try:
            st = p.stat()
        except OSError:
            continue
        pot.append((str(p), st.st_mtime_ns, st.st_size))
    return tuple(pot)


def _zabranjeni_regex():
    """Oblici koji ne smiju uci u few-shot (uce model pogresnom imenu):
    data/few_shot_zabranjeni.json plus odbacene_varijante iz svih kanona."""
    oblici = set()
    zp = Path(__file__).parent.parent / "data" / "few_shot_zabranjeni.json"
    try:
        if zp.exists():
            for o in json.loads(zp.read_text(encoding="utf-8")):
                if isinstance(o, str) and len(o) >= 3:
                    oblici.add(o)
    except Exception:
        pass
    try:
        kd = Path(__file__).parent.parent / "data" / "kanon" / "knjige"
        for p in kd.glob("*.json"):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(d, dict):
                continue
            for v in (d.get("termini") or {}).values():
                if not isinstance(v, dict):
                    continue
                for o in v.get("odbacene_varijante") or []:
                    if isinstance(o, str) and len(o) >= 4 and o[:1].isupper():
                        oblici.add(o)
    except Exception:
        pass
    return _regex_iz_oblika(oblici)


_ZABRANJENI = _zabranjeni_regex()
_ZABR_POTPIS = _zabranjeni_potpis()


def _aktualni_zabranjeni():
    global _ZABRANJENI, _ZABR_POTPIS
    pot = _zabranjeni_potpis()
    if pot != _ZABR_POTPIS:
        with _CACHE_LOCK:
            if pot != _ZABR_POTPIS:
                _ZABRANJENI = _zabranjeni_regex()
                _ZABR_POTPIS = pot
    return _ZABRANJENI


# ── pomocne provjere ─────────────────────────────────────────────────────────
_RIJEC_RX = re.compile(r"[.!?\u2026]+|[^\W\d_]+")


def _vlastita_imena(tekst):
    """Rijeci s velikim slovom usred recenice (>=3 slova) = vjerojatna vlastita imena."""
    imena, pocetak = set(), True
    for m in _RIJEC_RX.finditer(str(tekst or "")):
        t = m.group(0)
        if not t[0].isalpha():
            pocetak = True
            continue
        if t[0].isupper() and len(t) >= 3 and not pocetak:
            imena.add(t)
        pocetak = False
    return imena


def _kontaminiran(*tekstovi):
    for t in tekstovi:
        if not t or not str(t).strip():
            return True
        s = str(t).strip()
        sl = s.lower()
        if "korektura" in sl or "[[neprevedeno" in sl or "[[manual" in sl:
            return True
        if s.startswith("{") and not s.endswith("}"):
            return True
    return False


def _ocjena(s):
    try:
        return float(s.get("score", 0))
    except (TypeError, ValueError, AttributeError):
        return 0.0


def _similarity(a, b):
    return SequenceMatcher(None, _norm(a)[:300], _norm(b)[:300]).ratio()


# ── citanje i pisanje baze ───────────────────────────────────────────────────
def _potpis_fajla():
    try:
        st = FEW_SHOT_PATH.stat()
        return (str(FEW_SHOT_PATH), st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _ucitaj_s_diska():
    """Tolerira prazan/korumpiran fajl, vraca [] umjesto da pukne.
    Formati: list (stari) ili dict s kljucem "parovi"."""
    try:
        content = FEW_SHOT_PATH.read_text(encoding="utf-8")
        if not content.strip():
            return []
        data = json.loads(content)
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        return []
    if isinstance(data, dict):
        data = data.get("parovi")
    if not isinstance(data, list):
        return []
    return [s for s in data if isinstance(s, dict) and isinstance(s.get("en"), str)]


def _preseli_staru_bazu():
    """Kopira bazu sa starog imena na novo (jednom); stara datoteka ostaje kao kopija."""
    stara = FEW_SHOT_PATH.with_name(_STARO_IME)
    if FEW_SHOT_PATH.exists() or not stara.is_file():
        return
    tmp = FEW_SHOT_PATH.with_name(f"{FEW_SHOT_PATH.name}.{os.getpid()}.tmp")
    try:
        shutil.copy2(stara, tmp)
        tmp.replace(FEW_SHOT_PATH)
    except OSError as e:
        logger.warning("few-shot: baza nije preseljena iz %s: %r", stara.name, e)


def _stanje():
    """(shots, norm) iz predmemorije; fajl se cita samo kad mu se potpis promijeni."""
    with _CACHE_LOCK:
        _preseli_staru_bazu()
        sig = _potpis_fajla()
        if sig is None:
            _CACHE.update(sig=None, shots=[], norm=[])
            return [], []
        if _CACHE["sig"] != sig:
            shots = _ucitaj_s_diska()
            norm = [_norm(s.get("en", ""))[:300] for s in shots]
            _CACHE.update(sig=sig, shots=shots, norm=norm)
        return _CACHE["shots"], _CACHE["norm"]


def load_shots():
    return list(_stanje()[0])


def save_shots(shots):
    """Atomarno snimanje; ne ostavlja prazan fajl ako pukne."""
    FEW_SHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = FEW_SHOT_PATH.with_name(
        f"{FEW_SHOT_PATH.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    )
    try:
        tmp.write_text(json.dumps(shots, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(FEW_SHOT_PATH)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
        with _CACHE_LOCK:
            _CACHE["sig"] = None


def dodaj_odlican_prevod(en_text, bs_text, score, tip_bloka, knjiga=None):
    """Zakljucano: poziva se iz vise niti (asyncio.to_thread)."""
    with _LOCK:
        return _dodaj_odlican_prevod_nelockan(en_text, bs_text, score, tip_bloka, knjiga)


def _dodaj_odlican_prevod_nelockan(en_text, bs_text, score, tip_bloka, knjiga=None):
    """Dodaje prevod u globalnu bazu. BEZ DEGRADACIJE: samo score >= 9.0"""
    try:
        score = float(score)
    except (TypeError, ValueError):
        return
    if score < MIN_SCORE:
        return
    if not en_text or not bs_text:
        return
    if _kontaminiran(en_text, bs_text):
        return
    if _aktualni_zabranjeni().search(bs_text):
        return  # T1: ne ucimo pogresna imena
    kn = (knjiga or "").strip()
    stare, norm = _stanje()
    shots = list(stare)
    if kn and sum(1 for s in shots if s.get("knjiga") == kn) >= MAX_PO_KNJIZI:
        return  # jedna knjiga ne puni cijelu bazu
    sm = SequenceMatcher(None)
    sm.set_seq2(_norm(en_text)[:300])
    for n in norm:
        sm.set_seq1(n)
        if sm.real_quick_ratio() <= _DUP_PRAG or sm.quick_ratio() <= _DUP_PRAG:
            continue
        if sm.ratio() > _DUP_PRAG:
            return  # vec imamo slican primjer
    novi = {"en": en_text[:500], "bs": bs_text[:500], "score": score, "tip": tip_bloka}
    if kn:
        novi["knjiga"] = kn
    shots.append(novi)
    shots.sort(key=_ocjena, reverse=True)
    save_shots(shots[:MAX_SHOTS])


def pronadji_slicne(en_text, tip_bloka=None, max_n=3, knjiga=None):
    """Top N slicnih primjera. Primjer iz tude/neoznacene knjige samo ako nema vlastitih imena."""
    shots, norm = _stanje()
    if not shots or not en_text:
        return []
    zabr = _aktualni_zabranjeni()
    kn = (knjiga or "").strip()
    sm = SequenceMatcher(None)
    sm.set_seq2(_norm(en_text)[:300])
    nadjeno = []
    for s, n in zip(shots, norm):
        if tip_bloka and s.get("tip") != tip_bloka:
            continue
        sm.set_seq1(n)
        if sm.real_quick_ratio() < MIN_SIMILARITY or sm.quick_ratio() < MIN_SIMILARITY:
            continue
        sim = sm.ratio()
        if sim < MIN_SIMILARITY:
            continue
        bs = str(s.get("bs", ""))
        if zabr.search(bs):
            continue
        if not (kn and s.get("knjiga") == kn) and _vlastita_imena(bs):
            continue
        nadjeno.append((sim, s))
    nadjeno.sort(key=lambda x: x[0], reverse=True)
    return [s for _, s in nadjeno[:max_n]]


def formatiraj_za_prompt(en_text, tip_bloka=None, max_n=3, knjiga=None):
    """Formatira few-shot primjere za ubacivanje u prompt."""
    primjeri = pronadji_slicne(en_text, tip_bloka, max_n, knjiga)
    if not primjeri:
        return ""

    lines = ["\nPRIMJERI SLIČNIH PREVODA (iz prethodnih knjiga):"]
    for i, p in enumerate(primjeri, 1):
        lines.append(f"{i}. EN: {p['en'][:150]}...")
        lines.append(f"   HR: {p['bs'][:150]}...")
    return "\n".join(lines)


def broj_primjera():
    return len(_stanje()[0])
