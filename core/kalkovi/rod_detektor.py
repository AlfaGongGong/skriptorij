"""
core/kalkovi/rod_detektor.py
─────────────────────────────
Aktivni detektor i korektor miješanja gramatičkog roda (GPR) kroz cijelu
knjigu. Radi u dva moda:

  1. LIVE (per-chunk u pipeline/workers_v2):
     - Gradi per-knjiga registar lika→rod iz textualnih clue-ova i glosara
     - Primjenjuje deterministiku korekciju za poznate likove
     - Bilježi propuštene greške u kalkovi_karantena.db

  2. RETRO (batch nad .chk fajlovima):
     - Čita sve finalne .chk fajlove
     - Primjenjuje iste korekcije bez AI
     - Ažurira .chk in-place i vraća statistiku

Problem: AI modeli miješaju muški i ženski rod glagolskih pridjeva radnih
(GPR) za iste likove — npr. "Marija je rekla" u jednom poglavlju i
"Marija je rekao" u sljedećem.

Korištenje:
    from core.kalkovi.rod_detektor import RodDetektor
    detektor = RodDetektor()
    tekst, n = detektor.primijeni(tekst, knjiga_id="moja_knjiga",
                                   glosar_rod={"Marija": "Ž", "Ivan": "M"})
"""

from __future__ import annotations

import contextlib
import functools
import json
import logging
import os
import re
import sqlite3
import threading
from pathlib import Path

log = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
REGISTRI_DIR = BASE_DIR / "data" / "rod_registri"
DB_PATH = BASE_DIR / "data" / "kalkovi_karantena.db"

# Minimalni broj clue-ova iste vrijednosti da se rod registrira.
# FIX 2026-09-25: bilo 3 — previsoko. Likovi koji se pojave 2x s rodom
# (npr. Aliz clue_z=2) ostajali su bez roda, AI ih miješao.
MIN_CLUE = 2

# FIX: minimalna razlika između clue_m i clue_z da bi se rod odabrao.
# Ako je 1:1, ostaje neriješeno (auto).
MIN_CLUE_DIFF = 2  # FIX 2026-09-27: bio 1, robusniji na šum

# ── GPR parovi: muški oblik → ženski oblik ────────────────────────────────────
# Format: {muški_GPR: ženski_GPR}
GPR_M_Z: dict[str, str] = {
    # biti
    "bio": "bila",
    # ići i složenice
    "išao": "išla",
    "otišao": "otišla",
    "prišao": "prišla",
    "ušao": "ušla",
    "izašao": "izašla",
    "prošao": "prošla",
    "sišao": "sišla",
    "dočekao": "dočekala",
    "došao": "došla",
    "našao": "našla",
    "pronašao": "pronašla",
    # reći/govoriti
    "rekao": "rekla",
    "kazao": "kazala",
    "govorio": "govorila",
    "progovorio": "progovorila",
    "odgovorio": "odgovorila",
    # vidjeti/gledati
    "vidio": "vidjela",
    "gledao": "gledala",
    "pogledao": "pogledala",
    "ugledao": "ugledala",
    "primijetio": "primijetila",
    # čuti
    "čuo": "čula",
    # modalci
    "htio": "htjela",
    "mogao": "mogla",
    "morao": "morala",
    "smio": "smjela",
    "znao": "znala",
    "trebao": "trebala",
    # imati/dati/uzeti
    "imao": "imala",
    "dao": "dala",
    "uzeo": "uzela",
    # sjesti/ležati/ustati/stati/stajati
    "sjeo": "sjela",
    "legao": "legla",
    "ustao": "ustala",
    "stao": "stala",
    "sjedio": "sjedila",
    "stajao": "stajala",
    # kretanje
    "krenuo": "krenula",
    "okrenuo": "okrenula",
    "trčao": "trčala",
    "hodao": "hodala",
    "bježao": "bježala",
    "pobjegao": "pobjegla",
    # pasti/doći/nastaviti
    "pao": "pala",
    "počeo": "počela",
    "prestao": "prestala",
    "nastavio": "nastavila",
    "vratio": "vratila",
    "ostao": "ostala",
    # misliti/osjećati/razumjeti
    "mislio": "mislila",
    "osjetio": "osjetila",
    "osjećao": "osjećala",
    "razumio": "razumjela",
    "shvatio": "shvatila",
    "pomislio": "pomislila",
    "sjetio": "sjetila",
    "zaboravio": "zaboravila",
    # raditi/napraviti
    "radio": "radila",
    "uradio": "uradila",
    "napravio": "napravila",
    "odlučio": "odlučila",
    "pokušao": "pokušala",
    # dati/uzimati
    "ponudio": "ponudila",
    "prihvatio": "prihvatila",
    "odbio": "odbila",
    "zamolio": "zamolila",
    "pozvao": "pozvala",
    "zvao": "zvala",
    "nazvao": "nazvala",
    # nositi/nosio
    "nosio": "nosila",
    "tražio": "tražila",
    # geste i emocije
    "klimnuo": "klimnula",
    "slegnuo": "slegnula",
    "osmjehnuo": "osmjehnula",
    "nasmijao": "nasmijala",
    "smijao": "smijala",
    "plakao": "plakala",
    "vikao": "vikala",
    "šaputao": "šaputala",
    # otvoriti/zatvoriti
    "otvorio": "otvorila",
    "zatvorio": "zatvorila",
    "spustio": "spustila",
    "podigao": "podigla",
    # čitati/pisati/pjevati/spavati
    "čitao": "čitala",
    "pisao": "pisala",
    "pjevao": "pjevala",
    "spavao": "spavala",
    # jesti/piti
    "jeo": "jela",
    "pio": "pila",
    # posjetiti/sjetiti/dobiti/izgubiti
    "posjetio": "posjetila",
    "dobio": "dobila",
    "izgubio": "izgubila",
    # pričati/pitati/čekati
    "pričao": "pričala",
    "pitao": "pitala",
    "čekao": "čekala",
}

# Reverse: ženski → muški
GPR_Z_M: dict[str, str] = {v: k for k, v in GPR_M_Z.items()}

# Sve poznate muške forme (za regex)
_SVE_M = sorted(GPR_M_Z.keys(), key=len, reverse=True)
# Sve poznate ženske forme (za regex)
_SVE_Z = sorted(GPR_Z_M.keys(), key=len, reverse=True)

# ── Regex patterne za detekciju ─────────────────────────────────────────────
# Vlastito ime: počinje velikim slovom, 2-25 slova (BS/HR dijakritici uključeni)
_IME_PAT = r"[A-ZČĆŠĐŽА-Я][a-zA-ZčćšđžА-Я\-]{1,24}"

# Forward: "Ime [se] je GPR" — najčešći oblik
_FWD_M_RE = re.compile(
    rf"\b({_IME_PAT})\s+(?:se\s+)?je\s+({'|'.join(re.escape(f) for f in _SVE_M)})\b",
    re.UNICODE,
)
_FWD_Z_RE = re.compile(
    rf"\b({_IME_PAT})\s+(?:se\s+)?je\s+({'|'.join(re.escape(f) for f in _SVE_Z)})\b",
    re.UNICODE,
)
# Backward: "GPR je Ime" — inverzni red (dijaloški uvod: 'rekao je Ivan')
_BWD_M_RE = re.compile(
    rf"\b({'|'.join(re.escape(f) for f in _SVE_M)})\s+je\s+({_IME_PAT})\b",
    re.UNICODE,
)
_BWD_Z_RE = re.compile(
    rf"\b({'|'.join(re.escape(f) for f in _SVE_Z)})\s+je\s+({_IME_PAT})\b",
    re.UNICODE,
)
# Titule — signalizuju rod bez GPR
_TITULA_Z_RE = re.compile(
    rf"\b(?:gospođa|gđa|mrs\.?|ms\.?|lady|miss)\s+({_IME_PAT})\b",
    re.IGNORECASE | re.UNICODE,
)
_TITULA_M_RE = re.compile(
    rf"\b(?:gospodin|g\.|mr\.?|sir|lord|dr\.?)\s+({_IME_PAT})\b",
    re.IGNORECASE | re.UNICODE,
)
# NAPOMENA (popravka): \s+ je ranije bio zalijepljen SAMO za "dr" granu, pa je
# regex bez razmaka nakon "mr"/"sir"/"gospodin"/"lord" hvatao SREDINU riječi
# kod svakog BCS pojma koji počinje tim slovima (npr. "mrzovoljnom" -> lažno
# ime "zovoljnom", "mrtvac" -> "tvac", "sirotinjski" -> "otinjski"). Time je i
# stvarna titula ("lord Fotanon") promašivala jer je tražila ime BEZ razmaka.

# Zaustavne riječi — vlastita imena koja zapravo nisu (homonimi, čestice,
# zamjenice i prilozi koji na početku rečenice dobiju veliko slovo i lako
# upadnu u "Ime je GPR" / "GPR je Ime" obrazac).
_ZAUSTAVI = frozenset(
    {
        "Ali",
        "Jer",
        "Dok",
        "Kad",
        "Kada",
        "Što",
        "Koji",
        "Koja",
        "Koje",
        "Koju",
        "Ovaj",
        "Ova",
        "Ovo",
        "Taj",
        "Ta",
        "To",
        "Onaj",
        "Ona",
        "Ono",
        "Jedan",
        "Jedna",
        "Jedno",
        "Neko",
        "Neka",
        "Neki",
        "Netko",
        "Nešto",
        "Ovdje",
        "Tamo",
        "Ondje",
        "Tu",
        "Gdje",
        "Kuda",
        "Odakle",
        "Kamo",
        "Ili",
        "Nego",
        "Dakle",
        "Naime",
        "Zato",
        "Stoga",
        "Zbog",
        "Ipak",
        "Međutim",
        "Također",
        "Tek",
        "Već",
        "Baš",
        "Samo",
        "Čak",
        "Sve",
        "Svi",
        "Svaki",
        "Svaka",
        "Svako",
        "Svugdje",
        "Nikad",
        "Nikada",
        "Nije",
        "Nema",
        "Jest",
        "Jesu",
        "Bio",
        "Bila",
        "Bili",
        "Bile",
        "Rekao",
        "Rekla",
        "Otišao",
        "Otišla",
        "Sada",
        "Sad",
        "Nekad",
        "Nekada",
        "Odmah",
        "Uskoro",
        "Konačno",
        "Napokon",
        "Doista",
        "Zaista",
        "Uistinu",
        "Valjda",
        "Možda",
        "Vjerovatno",
        "Sigurno",
        "Tako",
        "Ovako",
        "Onako",
        "Otkako",
        "Otkad",
        "Dotad",
        "Dotle",
        "Tko",
        "Ko",
        "Šta",
        "Ako",
        "Kako",
        "Zašto",
        "Kolika",
        "Koliko",
        "Da",
        "Ne",
        "Ni",
        "Niti",
        "Pa",
        "A",
        "I",
        "Te",
        "Prvi",
        "Prva",
        "Prvo",
        "Drugi",
        "Druga",
        "Drugo",
        "Treći",
        "Treća",
        "Treće",
        "Posljednji",
        "Posljednja",
        "Posljednje",
        "Ostali",
        "Ostala",
        "Ostalo",
        "Ništa",
        "Nitko",
        "Niko",
        "Svatko",
        "Ponovno",
        "Opet",
        "Iznova",
        "Naravno",
        "Očito",
        "Očigledno",
        "Nažalost",
        "Srećom",
    }
)


# ── Karantena upis ────────────────────────────────────────────────────────────


def _zapisi_rod_gresku(ime: str, gpr_greska: str, kontekst: str, knjiga: str) -> None:
    """Upisuje rod_mijesanje u karantena DB (fail-safe)."""
    try:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        pattern = f"rod:{ime}:{gpr_greska}"[:200]
        with sqlite3.connect(DB_PATH) as conn:
            # Osiguraj da tablica postoji
            conn.execute("""
                CREATE TABLE IF NOT EXISTS kandidati (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pattern TEXT NOT NULL,
                    tip TEXT NOT NULL,
                    kontekst TEXT,
                    knjiga TEXT,
                    chunk_idx INTEGER DEFAULT 0,
                    broj_pojavljivanja INTEGER DEFAULT 1,
                    ukupan_score REAL DEFAULT 0.0,
                    status TEXT DEFAULT 'kandidat',
                    datum_prvog TEXT DEFAULT (datetime('now')),
                    datum_zadnjeg TEXT DEFAULT (datetime('now')),
                    knjige_set TEXT DEFAULT '[]',
                    rollback_count INTEGER DEFAULT 0,
                    validator_napomena TEXT DEFAULT ''
                )
            """)
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_pattern_tip ON kandidati(pattern, tip)"
            )
            existing = conn.execute(
                "SELECT id FROM kandidati WHERE pattern=? AND tip='rod_mijesanje'",
                (pattern,),
            ).fetchone()
            if existing:
                conn.execute(
                    """UPDATE kandidati
                       SET broj_pojavljivanja = broj_pojavljivanja + 1,
                           kontekst = ?,
                           knjiga = ?,
                           datum_zadnjeg = datetime('now')
                       WHERE id = ?""",
                    (kontekst[:500], knjiga, existing[0]),
                )
            else:
                conn.execute(
                    """INSERT INTO kandidati
                       (pattern, tip, kontekst, knjiga, status)
                       VALUES (?, 'rod_mijesanje', ?, ?, 'info')""",
                    (pattern, kontekst[:500], knjiga),
                )
            conn.commit()
    except Exception as e:
        log.debug(f"[rod_detektor] DB greška: {e}")


# ── Registar per-knjiga ────────────────────────────────────────────────────────


# F15-MARKER
_ZAUSTAVI_DODATNO = frozenset(
    {
        "Tada", "Zatim", "Onda", "Potom", "Tad", "Poslije", "Prije", "Kasnije",
        "Jednom", "Odjednom", "Najednom", "Zbilja", "Često", "Ponekad",
        "Uvijek", "Gotovo", "Zapravo", "Doduše", "Jedva", "Tiho", "Polako",
        "Brzo", "Naglo", "On", "Mi", "Vi", "Oni", "One", "Ja", "Ti", "Još",
        "Isto", "Sasvim", "Odande", "Odavde", "Odatle", "Danas", "Sutra",
        "Jučer", "Večeras", "Ujutro", "Navečer", "Noću", "Pritom", "Usto",
        "Osim", "Čim", "Mada", "Iako", "Premda", "Poput", "Kao", "Inače",
        "Eto", "Evo", "Gle",
    }
)
_ZAUSTAVI_MALA = frozenset(x.lower() for x in (_ZAUSTAVI | _ZAUSTAVI_DODATNO))


def _je_zaustavna(ime: str) -> bool:
    """F15 (R11b-12): obične riječi koje počinju rečenicu nisu likovi."""
    return len(ime) < 2 or ime in _ZAUSTAVI or ime.lower() in _ZAUSTAVI_MALA


_TITULE = frozenset(
    "the lord lady sir gospodin gospođa gđa mr mrs ms miss dr kralj kraljica princ princeza "
    "otac majka brat sestra teta ujak stric baka djed kapetan general knez kneginja "
    "vojvoda vojvotkinja stari stara mladi mlada".split()
)


def _prosiri_imena(glosar_rod: dict) -> dict:
    """R11b-17: uz puno ime ("Katherine Ancrath") dodaje i samo ime, kad je rod jednoznacan."""
    prva: dict = {}
    for ime, rod in glosar_rod.items():
        dijelovi = ime.split() if isinstance(ime, str) else []
        if rod not in ("M", "Ž") or len(dijelovi) < 2:
            continue
        p = dijelovi[0]
        if len(p) < 3 or not p[:1].isupper() or p.lower().rstrip(".") in _TITULE or _je_zaustavna(p):
            continue
        prva.setdefault(p, set()).add(rod)
    out = dict(glosar_rod)
    for p, rodovi in prva.items():
        if p not in out and len(rodovi) == 1:
            out[p] = next(iter(rodovi))
    return out


class _RodRegistar:
    """
    Per-knjiga evidencija lika -> rod. Perzistira u REGISTRI_DIR/{knjiga_id}.json.
    Threadsafe (F15): sve čitanje i pisanje podataka ide pod bravom, upis je atomaran.
    """

    def __init__(self, knjiga_id: str):
        safe_id = re.sub(r"[^\w\-]", "_", knjiga_id or "default")[:80] or "default"
        self.knjiga_id = safe_id
        self._lock = threading.RLock()
        self._dirty = False
        # {ime: {"rod": "M"|"Ž"|None, "clue_m": int, "clue_z": int}}
        self._data: dict[str, dict] = {}
        candidate = (REGISTRI_DIR / f"{safe_id}.json").resolve()
        if not str(candidate).startswith(str(REGISTRI_DIR.resolve())):
            candidate = (REGISTRI_DIR / "default.json").resolve()
        self._path = candidate
        self._ucitaj()

    def _ucitaj(self) -> None:
        if not self._path.exists():
            return
        try:
            sirovo = json.loads(self._path.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(sirovo, dict):
            return
        # F15 (R11b-12): stari lažni likovi (Tada, Zatim, On...) se brišu pri učitavanju
        cist = {
            k: v
            for k, v in sirovo.items()
            if isinstance(v, dict) and not _je_zaustavna(k)
        }
        if len(cist) != len(sirovo):
            self._dirty = True
        self._data = cist

    def spremi(self) -> None:
        """F15 (R11b-16): pod bravom, atomarno (tmp + replace), samo kad ima promjena."""
        with self._lock:
            if not self._dirty:
                return
            tmp = self._path.with_name(
                f"{self._path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
            )
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                tmp.write_text(
                    json.dumps(self._data, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                os.replace(tmp, self._path)
                self._dirty = False
            except Exception as e:
                log.debug(f"[rod_detektor] Snimanje registra palo: {e}")
                with contextlib.suppress(OSError):
                    tmp.unlink(missing_ok=True)

    def dodaj_clue(self, ime: str, rod: str) -> None:
        """Dodaje clue za rod (M ili Ž). Ne mijenja potvrđeni rod."""
        if rod not in ("M", "Ž") or _je_zaustavna(ime):
            return
        with self._lock:
            entry = self._data.setdefault(ime, {"rod": None, "clue_m": 0, "clue_z": 0})
            if rod == "M":
                entry["clue_m"] = entry.get("clue_m", 0) + 1
            else:
                entry["clue_z"] = entry.get("clue_z", 0) + 1
            self._dirty = True
            if entry["rod"] is None:
                m = entry["clue_m"]
                z = entry["clue_z"]
                if m >= MIN_CLUE and (m - z) >= MIN_CLUE_DIFF:
                    entry["rod"] = "M"
                    log.debug(f"[rod_detektor] '{ime}' registriran kao M (clue_m={m})")
                elif z >= MIN_CLUE and (z - m) >= MIN_CLUE_DIFF:
                    entry["rod"] = "Ž"
                    log.debug(f"[rod_detektor] '{ime}' registriran kao Ž (clue_z={z})")

    def dodaj_iz_glosara(self, glosar_rod: dict[str, str]) -> None:
        """Inicijalizira registar iz book_context glosara (visoka pouzdanost)."""
        with self._lock:
            for ime, rod in _prosiri_imena(glosar_rod).items():
                if rod in ("M", "Ž") and not _je_zaustavna(ime):
                    entry = self._data.setdefault(
                        ime, {"rod": None, "clue_m": 0, "clue_z": 0}
                    )
                    entry["rod"] = rod
                    kljucni_clue = "clue_m" if rod == "M" else "clue_z"
                    entry[kljucni_clue] = max(entry.get(kljucni_clue, 0), MIN_CLUE)
                    self._dirty = True

    def rod_za(self, ime: str) -> str | None:
        """Vraća 'M', 'Ž', ili None ako rod nije poznat."""
        with self._lock:
            return self._data.get(ime, {}).get("rod")

    def svi_poznati(self) -> dict[str, str]:
        """Vraća {ime: rod} za sve poznate likove."""
        with self._lock:
            return {
                ime: v["rod"]
                for ime, v in self._data.items()
                if v.get("rod") in ("M", "Ž")
            }

    def statistika(self) -> dict:
        with self._lock:
            poznati = self.svi_poznati()
            return {
                "ukupno": len(self._data),
                "muski": sum(1 for r in poznati.values() if r == "M"),
                "zenski": sum(1 for r in poznati.values() if r == "Ž"),
                "nepoznati": len(self._data) - len(poznati),
            }


# -- Korekcija: zamjena pogresnog GPR-a --


def _sacuvaj_velicinu(original: str, zamjena: str) -> str:
    """Prilagodi veliko/malo početno slovo zamjene prema originalu."""
    if not original or not zamjena:
        return zamjena
    if original[0].isupper():
        return zamjena[0].upper() + zamjena[1:]
    return zamjena


# P36 (R1-13): "sam vidio je Marija" - glagol uz "sam/si" ne slaze se s imenom iza "je"
_UZ_SAM = re.compile(r"\b(?:sam|si|nisam|nisi)(?:\s+[^\W\d_]+){0,3}\s+$", re.IGNORECASE)


@functools.lru_cache(maxsize=64)
def _rx_korekcije(rod: str, imena: tuple):
    """F15 (R11b-15): jedan regex po rodu (ne po liku i obliku); kesiran."""
    forme = sorted(GPR_M_Z if rod == "Ž" else GPR_Z_M, key=len, reverse=True)
    f = "|".join(re.escape(x) for x in forme)
    n = "|".join(re.escape(x) for x in imena)
    fwd = re.compile(rf"\b({n})(\s+(?:se\s+)?je\s+)((?i:{f}))\b", re.UNICODE)
    bwd = re.compile(rf"\b((?i:{f}))(\s+je\s+)({n})\b", re.UNICODE)
    return fwd, bwd


def _koriguj_chunk(
    tekst: str,
    poznati: dict[str, str],
    knjiga_id: str,
) -> tuple[str, int]:
    """
    Primjenjuje rod korekcije na tekst.
    Vraća (ispravljeni_tekst, broj_zamjena).
    """
    if not tekst or not poznati:
        return tekst, 0

    izmjene = []
    for rod in ("M", "Ž"):
        imena = tuple(
            sorted((i for i, r in poznati.items() if r == rod and i), key=lambda s: (-len(s), s))
        )
        if not imena:
            continue
        mapa = GPR_M_Z if rod == "Ž" else GPR_Z_M
        fwd, bwd = _rx_korekcije(rod, imena)

        def _fwd(m, mapa=mapa, rod=rod):
            iz = mapa.get(m.group(3).lower())
            if iz is None:
                return m.group(0)
            izmjene.append((rod, m.group(1), m.group(3).lower()))
            return m.group(1) + m.group(2) + _sacuvaj_velicinu(m.group(3), iz)

        def _bwd(m, mapa=mapa, rod=rod):
            iz = mapa.get(m.group(1).lower())
            if iz is None or _UZ_SAM.search(m.string[max(0, m.start() - 60) : m.start()]):
                return m.group(0)
            izmjene.append((rod, m.group(3), m.group(1).lower()))
            return _sacuvaj_velicinu(m.group(1), iz) + m.group(2) + m.group(3)

        tekst = bwd.sub(_bwd, fwd.sub(_fwd, tekst))

    for rod, ime, forma in sorted(set(izmjene)):
        _zapisi_rod_gresku(ime, forma, f"[{rod}] {ime}: {forma}", knjiga_id)
    return tekst, len(izmjene)


# -- Detekcija clue-ova iz teksta --


def _detektuj_clue_ove(tekst: str, registar: _RodRegistar) -> None:
    """Skenira tekst i ažurira registar. F15 (R11b-12): preskače obične riječi
    (stop-lista, riječi koje se u istom tekstu pojavljuju i malim slovom, titule bez velikog slova)."""
    if not tekst:
        return
    cist = re.sub(r"<[^>]+>", " ", tekst)
    mala = {w for w in re.findall(r"[^\W\d_]{2,}", cist) if w.islower()}

    def _ok(ime: str) -> bool:
        return ime[:1].isupper() and not _je_zaustavna(ime) and ime.lower() not in mala

    for rx, grupa, rod in (
        (_FWD_M_RE, 1, "M"),
        (_FWD_Z_RE, 1, "Ž"),
        (_BWD_M_RE, 2, "M"),
        (_BWD_Z_RE, 2, "Ž"),
        (_TITULA_Z_RE, 1, "Ž"),
        (_TITULA_M_RE, 1, "M"),
    ):
        for m in rx.finditer(tekst):
            ime = m.group(grupa)
            if _ok(ime):
                registar.dodaj_clue(ime, rod)


# -- Glavna klasa --


class RodDetektor:
    """
    Singleton-like rod detektor za upotrebu u pipeline/workers_v2.
    Jedan objekt može opsluživati više knjiga — koristi odvojene registre.

    Upotreba:
        detektor = RodDetektor()
        tekst, n = detektor.primijeni(tekst, knjiga_id="moja_knjiga",
                                       glosar_rod={"Marija": "Ž"})
    """

    def __init__(self) -> None:
        # {knjiga_id: _RodRegistar}
        self._registri: dict[str, _RodRegistar] = {}
        self._lock = threading.Lock()

    def _dohvati_registar(self, knjiga_id: str) -> _RodRegistar:
        safe_id = re.sub(r"[^\w\-]", "_", knjiga_id or "default")[:80] or "default"
        with self._lock:
            if safe_id not in self._registri:
                self._registri[safe_id] = _RodRegistar(safe_id)
            return self._registri[safe_id]

    def primijeni(
        self,
        tekst: str,
        knjiga_id: str = "",
        glosar_rod: dict[str, str] | None = None,
    ) -> tuple[str, int]:
        """
        Glavna metoda — detektuje i ispravlja rod u jednom chunku.

        Args:
            tekst:      Ulazni prevedeni tekst (može biti HTML).
            knjiga_id:  Identifikator knjige (za per-knjiga registar).
            glosar_rod: Rječnik {ime: 'M'|'Ž'} iz BookContext.

        Returns:
            (ispravljeni_tekst, broj_korekcija)
        """
        if not tekst or not tekst.strip():
            return tekst, 0

        registar = self._dohvati_registar(knjiga_id)

        # 1. Inicijaliziraj registar iz glosara (visoka pouzdanost)
        if glosar_rod:
            registar.dodaj_iz_glosara(glosar_rod)

        # 2. Detektuj clue-ove iz teksta (gradi registar organički)
        _detektuj_clue_ove(tekst, registar)

        # 3. Primijeni korekcije za sve poznate likove
        poznati = registar.svi_poznati()
        if not poznati:
            return tekst, 0

        tekst, n_korekcija = _koriguj_chunk(tekst, poznati, knjiga_id)

        # 4. Spremi registar (periodično — svaki poziv)
        registar.spremi()

        return tekst, n_korekcija

    def batch_primijeni(
        self,
        chk_fajlovi: list[Path],
        knjiga_id: str = "",
        glosar_rod: dict[str, str] | None = None,
        log_fn=None,
    ) -> dict:
        """
        Retroaktivna batch korekcija nad listom .chk fajlova.
        Čita, ispravlja i piše nazad. Vraća statistiku.

        Args:
            chk_fajlovi: Lista Path objekata za .chk fajlove.
            knjiga_id:   Identifikator knjige.
            glosar_rod:  Opcioni rječnik {ime: rod} iz BookContext.
            log_fn:      Callback za logiranje (engine.log).

        Returns:
            {"obradjeno": int, "korigovano": int, "korekcija_ukupno": int,
             "po_fajlu": {stem: int}}
        """

        def _log(msg, nivo="info"):
            if log_fn:
                log_fn(msg, nivo)
            else:
                log.info(msg)

        statistika = {
            "obradjeno": 0,
            "korigovano": 0,
            "korekcija_ukupno": 0,
            "po_fajlu": {},
        }

        if not chk_fajlovi:
            _log("⚠️ [rod_detektor] Nema .chk fajlova za retro korekciju", "warning")
            return statistika

        registar = self._dohvati_registar(knjiga_id)
        if glosar_rod:
            registar.dodaj_iz_glosara(glosar_rod)

        # Prva prolaznica — samo detekcija (gradi registar iz svih .chk fajlova)
        _log(
            f"[rod_detektor] Retro scan: detektujem rod iz {len(chk_fajlovi)} .chk fajlova...",
            "tech",
        )
        for chk in chk_fajlovi:
            try:
                tekst = chk.read_text("utf-8", errors="ignore")
                _detektuj_clue_ove(tekst, registar)
            except Exception as e:
                log.debug(f"[rod_detektor] Scan greška ({chk.name}): {e}")

        registar.spremi()
        poznati = registar.svi_poznati()
        _log(
            f"[rod_detektor] Registar: {len(poznati)} likova s poznatim rodom "
            f"({sum(1 for r in poznati.values() if r == 'M')} M / "
            f"{sum(1 for r in poznati.values() if r == 'Ž')} Ž)",
            "system",
        )

        if not poznati:
            _log(
                "ℹ️ [rod_detektor] Nijedan lik s poznatim rodom — korekcija preskočena",
                "tech",
            )
            return statistika

        # Druga prolaznica — korekcija
        for chk in chk_fajlovi:
            try:
                tekst_orig = chk.read_text("utf-8", errors="ignore")
                tekst_kor, n = _koriguj_chunk(tekst_orig, poznati, knjiga_id)
                statistika["obradjeno"] += 1
                if n > 0:
                    # Atomičan upis (privremeni fajl → rename)
                    tmp = chk.with_suffix(".rod_tmp")
                    tmp.write_text(tekst_kor, encoding="utf-8")
                    tmp.replace(chk)
                    statistika["korigovano"] += 1
                    statistika["korekcija_ukupno"] += n
                    statistika["po_fajlu"][chk.stem] = n
                    _log(f"[rod_detektor] ✅ {chk.name}: {n} rod korekcija", "tech")
            except Exception as e:
                log.warning(f"[rod_detektor] Greška u {chk.name}: {e}")

        _log(
            f"[rod_detektor] 🔄 Retro završen: {statistika['korigovano']}/"
            f"{statistika['obradjeno']} fajlova korigovano, "
            f"{statistika['korekcija_ukupno']} ukupnih zamjena",
            "system",
        )
        return statistika


# ── Gotova instanca ───────────────────────────────────────────────────────────

rod_detektor: RodDetektor = RodDetektor()


# ── CLI test ─────────────────────────────────────────────────────────────────


# ── P2.19: pripovjedač u 1. licu — usklađivanje roda glagolskih pridjeva uz "sam" ──
_PRIP_NEPR = {
    "bio": "bila", "mogao": "mogla", "pomogao": "pomogla", "rekao": "rekla",
    "stigao": "stigla", "pobjegao": "pobjegla", "legao": "legla",
    "došao": "došla", "ušao": "ušla", "našao": "našla", "prošao": "prošla",
    "otišao": "otišla", "izašao": "izašla", "sišao": "sišla",
    "pronašao": "pronašla", "prišao": "prišla", "vidio": "vidjela",
    "htio": "htjela", "uspio": "uspjela", "sjeo": "sjela",
}
_PRIP_Z_M = {z: m for m, z in {**GPR_M_Z, **_PRIP_NEPR}.items()}
_PRIP_STOP = frozenset({"kao", "tako", "onako", "ovako", "nikako", "svako", "dosta",
                       "budala", "vješala", "vjesala", "kandila", "bubala", "scenario", "studio", "video", "trio", "portfolio"})  # J3b: imenice, ne participi
_PRIP_KLIT = r"(?:\s+(?:se|si|ga|je|ih|mu|joj|im|me|te|ju|ti))*"
_PRIP_BEF = re.compile(r"\b([^\W\d_]{3,})\s+sam\b")
_PRIP_AFT = re.compile(r"\bsam" + _PRIP_KLIT + r"\s+([^\W\d_]{3,})\b")


def _prip_klasa(w: str):
    l = w.lower()
    if l in _PRIP_STOP:
        return None
    if l in _PRIP_NEPR or l in GPR_M_Z:
        return "M"
    if l in _PRIP_Z_M:
        return "Ž"
    if len(l) >= 5 and l.endswith(("ao", "io")):
        return "M"
    if len(l) >= 5 and l.endswith(("ala", "ila")):
        return "Ž"
    return None


def _prip_konv(w: str, cilj: str) -> str:
    l = w.lower()
    n = None
    if cilj == "Ž":
        n = _PRIP_NEPR.get(l) or GPR_M_Z.get(l)
        if n is None:
            if l.endswith(("kao", "gao", "hao")):
                return w  # moguće nepravilno (reći/moći/vući): ne diraj
            if l.endswith("ao"):
                n = l[:-2] + "ala"
            elif l.endswith("io"):
                n = l[:-2] + "ila"
    else:
        n = _PRIP_Z_M.get(l)
        if n is None:
            if l.endswith("ala"):
                n = l[:-3] + "ao"
            elif l.endswith("ila"):
                n = l[:-3] + "io"
    if not n:
        return w
    return n[:1].upper() + n[1:] if w[:1].isupper() else n


def _prip_nadji(dio: str) -> dict:
    """F15 (R11b-13): oblici uz "sam". Riječ iza "sam" nije participij ako je ispred "sam"
    već participij ("Slušala sam radio", "Čitala sam scenario")."""
    d = {}
    zauzeti = set()
    for mt in _PRIP_BEF.finditer(dio):
        d[mt.span(1)] = mt.group(1)
        if _prip_klasa(mt.group(1)):
            zauzeti.add(mt.end())
    for mt in _PRIP_AFT.finditer(dio):
        if mt.start() + 3 in zauzeti:
            continue
        d[mt.span(1)] = mt.group(1)
    return d


_PRIP_CRTE = "\u2014\u2013"


def _prip_segmenti(tekst: str):
    """Dijeli tekst na (dio, vanjski). Tagovi, navodnici i replike s crticom (F15, R11b-14) nisu vanjski."""
    segs = []
    u_nav = False
    u_crt = False
    poc = True
    buf = []

    def _isprazni():
        if buf:
            segs.append(("".join(buf), not u_nav and not u_crt))
            buf.clear()

    for tok in re.split(r"(<[^>]*>)", tekst):
        if not tok:
            continue
        if tok[0] == "<" and tok[-1] == ">":
            segs.append((tok, False))
            if re.match(r"</?(?:p|div|h[1-6]|li|blockquote|br)\b", tok, re.I):
                poc = True
                u_crt = False
            continue
        pos0 = -1
        if poc:
            ls = tok.lstrip()
            if ls:
                poc = False
                if ls[0] in _PRIP_CRTE or (ls[0] == "-" and ls[1:2] == " "):
                    u_crt = True
                    pos0 = len(tok) - len(ls)
        for i, ch in enumerate(tok):
            if (
                u_crt
                and i != pos0
                and i > 0
                and tok[i - 1] == " "
                and (ch in _PRIP_CRTE or (ch == "-" and tok[i + 1 : i + 2] == " "))
            ):
                _isprazni()
                segs.append((ch, False))
                u_crt = False
            elif ch in "„«" or (ch == '"' and not u_nav):
                _isprazni()
                segs.append((ch, False))
                u_nav = True
            elif ch in "”»“" or (ch == '"' and u_nav):
                _isprazni()
                segs.append((ch, False))
                u_nav = False
            else:
                buf.append(ch)
        _isprazni()
    return segs


def uskladi_pripovjedaca(tekst: str, zadnji_rod=None):
    """Pripovjedač u 1. licu: uskladi rod glagolskih pridjeva uz "sam" izvan dijaloga.
    Vraća (tekst, n_zamjena, rod, flag). Fail-safe: bez jasne većine ne mijenja ništa."""
    if not tekst or " sam" not in tekst.lower() and "sam " not in tekst.lower():
        return tekst, 0, None, ""
    segs = _prip_segmenti(tekst)
    nadjeno = []
    m = f = 0
    for dio, vanjski in segs:
        d = {}
        if vanjski:
            d = _prip_nadji(dio)
            for w in d.values():
                k = _prip_klasa(w)
                if k == "M":
                    m += 1
                elif k == "Ž":
                    f += 1
        nadjeno.append(d)
    if m + f == 0:
        return tekst, 0, None, ""
    rod = None
    flag = ""
    if abs(m - f) >= 2 and m + f >= 3:
        rod = "Ž" if f > m else "M"
    elif m and f:
        if zadnji_rod in ("M", "Ž"):
            rod = zadnji_rod
        else:
            flag = f"m={m} z={f}"
    if rod is None or (m if rod == "Ž" else f) == 0:
        return tekst, 0, rod, flag
    n = 0
    izlaz = []
    for (dio, vanjski), d in zip(segs, nadjeno):
        if not vanjski or not d:
            izlaz.append(dio)
            continue
        nov = dio
        for (a, b), w in sorted(d.items(), reverse=True):
            k = _prip_klasa(w)
            if k and k != rod:
                z = _prip_konv(w, rod)
                if z != w:
                    nov = nov[:a] + z + nov[b:]
                    n += 1
        izlaz.append(nov)
    return "".join(izlaz), n, rod, flag


def prebroji_pripovjedaca(tekst: str):
    """J2: (m, z) = broj muskih i zenskih oblika uz "sam" izvan dijaloga (bez izmjene teksta)."""
    if not tekst:
        return 0, 0
    m = z = 0
    for dio, vanjski in _prip_segmenti(tekst):
        if not vanjski:
            continue
        d = _prip_nadji(dio)
        for w in d.values():
            k = _prip_klasa(w)
            if k == "M":
                m += 1
            elif k == "\u017d":
                z += 1
    return m, z


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG, format="%(levelname)s %(message)s")

    testovi = [
        ("Marija je rekao da želi ostati.", {"Marija": "Ž"}),
        ("Ivan je rekla da odlazi.", {"Ivan": "M"}),
        ("Rekao je Aida: 'Idem kući.'", {"Aida": "Ž"}),
        ("Rekla je John: 'Ostani.'", {"John": "M"}),
        ("Marko je otišla bez riječi.", {"Marko": "M"}),
        ("Ispravna rečenica: Sara je otišla kući.", {"Sara": "Ž"}),
    ]

    detektor = RodDetektor()
    print("=== RodDetektor — lokalni test ===\n")
    for tekst, glosar in testovi:
        rezultat, n = detektor.primijeni(tekst, knjiga_id="test", glosar_rod=glosar)
        status = "✅ ISPRAVNO" if n == 0 else f"🔧 {n} korekcija"
        print(f"[{status}]")
        print(f"  IN:  {tekst}")
        if n:
            print(f"  OUT: {rezultat}")
        print()
