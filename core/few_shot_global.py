"""
Globalni Few-Shot — uči iz svih obrađenih knjiga.
BEZ DEGRADACIJE: koristi se samo za NOVE chunkove, ne mijenja postojeće.
"""

import json
import re
import threading
from difflib import SequenceMatcher
from pathlib import Path

FEW_SHOT_PATH = Path(__file__).parent.parent / "data" / "few_shot_abercombie.json"
MAX_SHOTS = 5000
_LOCK = threading.Lock()
MIN_SCORE = 9.0  # BEZ DEGRADACIJE: samo odlični (9+) idu u bazu
MIN_SIMILARITY = 0.4  # sniženo: pasusi iz različitih knjiga retko imaju >0.5; 0.4 hvata najsličnije


def _norm(s):
    return re.sub(r"\s+", " ", s).strip().lower()


def _zabranjeni_regex():
    """2026-11-02 T1: oblici koji ne smiju uci u few-shot (uce model
    pogresnom imenu). Popis iz data/few_shot_zabranjeni.json plus odbacene_varijante
    iz svih kanona."""
    oblici = set()
    try:
        _zp = Path(__file__).parent.parent / "data" / "few_shot_zabranjeni.json"
        if _zp.exists():
            _zl = json.loads(_zp.read_text(encoding="utf-8"))
            oblici.update(o for o in _zl if isinstance(o, str) and len(o) >= 3)
    except Exception:
        pass
    try:
        kd = Path(__file__).parent.parent / "data" / "kanon" / "knjige"
        for p in kd.glob("*.json"):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            for v in (d.get("termini") or {}).values():
                for o in (v.get("odbacene_varijante") or []):
                    if isinstance(o, str) and len(o) >= 4 and o[:1].isupper():
                        oblici.add(o)
    except Exception:
        pass
    return re.compile(
        r"(?<!\w)(?:" + "|".join(re.escape(o) + r"\w*" for o in sorted(oblici)) + ")"
    )


_ZABRANJENI = _zabranjeni_regex()


def _similarity(a, b):
    return SequenceMatcher(None, _norm(a)[:300], _norm(b)[:300]).ratio()


def load_shots():
    """Tolerira prazan/korumpiran fajl — vraća [] umjesto da pukne.
    Podržava oba formata:
      - list (stari few_shot_global.json)
      - dict sa ključem "parovi" (novi few_shot_abercombie.json)
    """
    if not FEW_SHOT_PATH.exists():
        return []
    try:
        content = FEW_SHOT_PATH.read_text(encoding="utf-8")
        if not content.strip():
            return []
        data = json.loads(content)
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and isinstance(data.get("parovi"), list):
            return data["parovi"]
        return []
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        # Korumpiran ili prazan — vrati []
        return []


def save_shots(shots):
    """Atomarno snimanje — ne ostavlja prazan fajl ako pukne."""
    FEW_SHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = FEW_SHOT_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(shots, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(FEW_SHOT_PATH)


def dodaj_odlican_prevod(en_text, bs_text, score, tip_bloka):
    """Zakljucano: poziva se iz vise niti (asyncio.to_thread)."""
    with _LOCK:
        return _dodaj_odlican_prevod_nelockan(en_text, bs_text, score, tip_bloka)


def _dodaj_odlican_prevod_nelockan(en_text, bs_text, score, tip_bloka):
    """Dodaje prevod u globalnu bazu. BEZ DEGRADACIJE: samo score >= 9.0"""
    if score < MIN_SCORE:
        return
    if not en_text or not bs_text:
        return
    if _ZABRANJENI.search(bs_text):
        return  # T1: ne ucimo pogresna imena
    shots = load_shots()
    # Provjeri da nije duplikat
    en_norm = _norm(en_text)[:200]
    for s in shots:
        if _similarity(en_norm, s["en"]) > 0.90:
            return  # već imamo sličan primjer

    shots.append(
        {
            "en": en_text[:500],
            "bs": bs_text[:500],
            "score": score,
            "tip": tip_bloka,
        }
    )
    shots.sort(key=lambda x: x["score"], reverse=True)
    shots = shots[:MAX_SHOTS]
    save_shots(shots)


def pronadji_slicne(en_text, tip_bloka=None, max_n=3):
    """Vraća top N sličnih primjera iz baze za zadati tekst."""
    shots = load_shots()
    shots = [s for s in shots if not _ZABRANJENI.search(str(s.get("bs", "")))]
    if tip_bloka:
        shots = [s for s in shots if s.get("tip") == tip_bloka]
    if not shots:
        return []

    scored = [(s, _similarity(en_text, s["en"])) for s in shots]
    scored.sort(key=lambda x: x[1], reverse=True)
    return [s for s, sim in scored[:max_n] if sim >= MIN_SIMILARITY]


def formatiraj_za_prompt(en_text, tip_bloka=None, max_n=3):
    """Formatira few-shot primjere za ubacivanje u prompt."""
    primjeri = pronadji_slicne(en_text, tip_bloka, max_n)
    if not primjeri:
        return ""

    lines = ["\nPRIMJERI SLIČNIH PREVODA (iz prethodnih knjiga):"]
    for i, p in enumerate(primjeri, 1):
        lines.append(f"{i}. EN: {p['en'][:150]}...")
        lines.append(f"   HR: {p['bs'][:150]}...")
    return "\n".join(lines)


def broj_primjera():
    return len(load_shots())
