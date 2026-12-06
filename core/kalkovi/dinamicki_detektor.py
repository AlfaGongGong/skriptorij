"""
Korak 11a — Dinamički detektor kalkova (pasivni mod)
Skuplja kandidate iz prijevoda bez mijenjanja postojećih lista.
Stack: classla + hunspell + regex + rapidfuzz
"""

import logging
import re
import sqlite3
import subprocess
from contextlib import closing
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

try:
    import classla

    CLASSLA_DOSTUPAN = True
except ImportError:
    CLASSLA_DOSTUPAN = False

from core.kalkovi import SVE_LISTE

log = logging.getLogger(__name__)

# --- Putanje ---
BASE_DIR = Path(__file__).resolve().parent.parent.parent
DB_PATH = BASE_DIR / "data" / "kalkovi_karantena.db"
HUNSPELL_LANG = "hr_HR"

# M01d-1 (R11b-9): baza karantene
DB_TIMEOUT_S = 30  # sekundi čekanja na zaključanu bazu (sqlite zadano: 5)
NGRAM_MAX_PO_BLOKU = 20  # najviše toliko n-grama po bloku ulazi u karantenu

# --- Ekavizmi za detekciju ---
# Samo stvarni ekavizmi (srbizmi). Uklonjene normalne hrvatske riječi (zaista, zapravo, upravo,
# posebno, međutim, naravno, svakako, dakle, naime, ipak) i "video" (u hrvatskom regularna
# imenica), "lepo/lepa" (lažna pogodišta, R11b-11).
EKAVIZMI_REGEX = re.compile(
    r"\b(neverovatno|neverovatan|poseduje|posedovati|posedujem|"
    r"odredjuje|određuje|sledeci|sledeći|cinjenica|ustvari|"
    r"vreme|vremena|mleko|videla|videti|"
    r"devojka|devojke|decu|deca|dete|"
    r"hiljada|hiljade|opština|opštine|tačno|tačka|uopšte|"
    r"posledica|poslednji|delovati|pretnja|sopstveni|porodica|"
    r"saglasan|preduzeti|uveren|uverenje|saglasnost|preduzeće)\b",
    re.IGNORECASE,
)


# --- Poznati kalkovi iz engine-a (za deduplikaciju) ---
POZNATI_REGEXI: list = []


def _ucitaj_poznate_kalkove() -> set:
    """SVE_LISTE: (pattern, zamjena[, kategorija]). Pattern je cesto regex (npr. \\bdete\\b), pa se uz
    cisti tekst pamte i kompilirani regexi (R11b-10); regexi koji pogode prazan/izmisljen niz se preskacu."""
    global POZNATI_REGEXI
    poznati, regexi = set(), []
    for unos in SVE_LISTE:
        if isinstance(unos, (list, tuple)) and len(unos) >= 2:
            p = str(unos[0])
        elif isinstance(unos, str):
            p = unos
        else:
            continue
        poznati.add(p.lower())
        if re.search(r"[\\\[\](){}|*+?^$]", p):
            try:
                rx = re.compile(p, re.I)
            except re.error:
                continue
            if rx.search("") is None and rx.search("xqzwv kjh") is None:
                regexi.append(rx)
    POZNATI_REGEXI = regexi
    _poznat_cached.cache_clear()
    return poznati


@lru_cache(maxsize=50000)
def _poznat_cached(pattern: str) -> bool:
    return pattern in POZNATI_KALKOVI or any(rx.search(pattern) for rx in POZNATI_REGEXI)


def _poznat(pattern: str) -> bool:
    """True ako pattern vec pokriva neko pravilo iz SVE_LISTE (tekst ili regex)."""
    if not POZNATI_KALKOVI:
        return False
    return _poznat_cached(pattern)


POZNATI_KALKOVI: set = set()  # lazy init


def _init_poznati():
    global POZNATI_KALKOVI
    if not POZNATI_KALKOVI:
        try:
            POZNATI_KALKOVI = _ucitaj_poznate_kalkove()
        except Exception as e:
            log.warning(f"Nije moguće učitati poznate kalkove: {e}")
            POZNATI_KALKOVI = set()


# --- Classla NLP pipeline (lazy init) ---
_nlp = None
_nlp_pokusano = False  # L68: jedan pokusaj inicijalizacije po procesu (bez mreze se ne ponavlja)


def _get_nlp():
    global _nlp, _nlp_pokusano
    if _nlp is None and CLASSLA_DOSTUPAN and not _nlp_pokusano:
        _nlp_pokusano = True
        res_dir = BASE_DIR / "data" / "classla_resources"
        try:
            # L68: download samo ako modeli nisu vec skinuti (inace svaki start trazi mrezu)
            if not (res_dir / "hr").is_dir():
                classla.download("hr", dir=str(res_dir))
            _nlp = classla.Pipeline(
                "hr",
                processors="tokenize,pos,lemma",
                dir=str(res_dir),
                logging_level="ERROR",
            )
        except Exception as e:
            log.warning(f"classla init greška: {e}")
            _nlp = None
    return _nlp


# --- Hunspell provjera ---
def _hunspell_neispravna(rijec: str) -> bool:
    """Vraća True ako hunspell smatra riječ neispravnom."""
    try:
        result = subprocess.run(
            ["hunspell", "-d", HUNSPELL_LANG, "-a"],
            input=f"{rijec}\n",
            capture_output=True,
            text=True,
            timeout=2,
        )
        # Hunspell izlaz: '&' = pogrešno, '*' = ispravno, '+' = ispravno (složenica)
        for line in result.stdout.splitlines():
            if line.startswith(("&", "#")):
                return True
        return False
    except Exception:
        return False


# --- N-gram ekstrakcija ---
def _ekstraktuj_ngrame(tekst: str, n: int = 3) -> list:
    """Ekstraktuje n-grame riječi iz teksta."""
    rijeci = re.findall(r"\b[a-zA-ZčćđšžČĆĐŠŽ]+\b", tekst.lower())
    if len(rijeci) < n:
        return []
    return [tuple(rijeci[i : i + n]) for i in range(len(rijeci) - n + 1)]


# --- Engleski kalkovi — pattern detekcija ---
EN_KALK_SIGNALI = [
    # Srpski/engleski leksički kalkovi koji se provlače
    (r"\b(imati smisla|napraviti smisao)\b", "make sense kalk"),
    (r"\b(uzeti u obzir|uzimati u obzir)\b", "take into account kalk"),
    (r"\b(biti u pravu)\b", "be right kalk — provjeri kontekst"),
    (r"\b(dati sve od sebe)\b", "give all of himself kalk"),
    (r"\b(on je bio kao)\b", "he was like kalk"),
    (r"\b(u redu je)\b", "it's okay kalk — možda OK"),
    (r"\bmislim da\b.{0,20}\bda\b", "I think that that — dupli veznik"),
    (r"\b(od kada|otkad)\b.{0,30}\bda\b", "since ... that — kalk"),
    (r"\bkoji je bio\b", "who was — možda nominalizacija"),
    (r"\bkoja je bila\b", "who was — možda nominalizacija"),
]

EN_KALK_RE = [(re.compile(p, re.IGNORECASE), opis) for p, opis in EN_KALK_SIGNALI]


class DinamickiDetektor:
    """
    Pasivni detektor — analizira prijevode i sprema kandidate u karantenu.
    Ne mijenja prijevode, samo bilježi sumnjive obrasce.
    """

    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        _init_poznati()
        self.db_greske = 0  # M01d-1: broj neuspjelih upisa u bazu (greška se ne guta tiho)
        self._init_db()

    def _spoji(self):
        """Nova konekcija s duljim čekanjem na zaključanu bazu (M01d-1, R11b-9). Zatvara je pozivatelj (closing)."""
        return sqlite3.connect(self.db_path, timeout=DB_TIMEOUT_S)

    @staticmethod
    def _ukljuci_wal(conn) -> None:
        """WAL: čitanje i pisanje se ne blokiraju. Ako datotečni sustav ne dopušta, ostaje zadani način (uz upozorenje)."""
        try:
            conn.execute("PRAGMA journal_mode=WAL")
        except sqlite3.Error as e:
            log.warning("[M01d] karantena: WAL nije moguć (%s), ostaje zadani način", e)

    def _init_db(self):
        """Inicijalizira SQLite bazu ako ne postoji (sve potrebne kolone u jednom koraku)."""
        with closing(self._spoji()) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS kandidati (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pattern TEXT NOT NULL,
                    tip TEXT NOT NULL,
                    kontekst TEXT,
                    knjiga TEXT,
                    chunk_idx INTEGER,
                    broj_pojavljivanja INTEGER DEFAULT 1,
                    ukupan_score REAL DEFAULT 0.0,
                    status TEXT DEFAULT 'kandidat',
                    datum_prvog TEXT DEFAULT (datetime('now')),
                    datum_zadnjeg TEXT DEFAULT (datetime('now')),
                    knjige_set TEXT DEFAULT '[]',
                    rollback_count INTEGER DEFAULT 0,
                    validator_napomena TEXT DEFAULT '',
                    broj_ocjena INTEGER DEFAULT 0
                )
            """)
            conn.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS idx_pattern_tip
                ON kandidati(pattern, tip)
            """)
            # Migracija: dodaj kolone ako nedostaju (za postojeće baze)
            postojece = {
                r[1] for r in conn.execute("PRAGMA table_info(kandidati)").fetchall()
            }
            _migracije = {
                "knjige_set": "TEXT DEFAULT '[]'",
                "rollback_count": "INTEGER DEFAULT 0",
                "validator_napomena": "TEXT DEFAULT ''",
            }
            for kolona, tip_sql in _migracije.items():
                if kolona not in postojece and kolona in _migracije:
                    # Sigurno: kolona i tip su iz hardkodiranog rječnika
                    conn.execute(
                        f"ALTER TABLE kandidati ADD COLUMN {kolona} {tip_sql}"  # noqa: S608
                    )
            if "broj_ocjena" not in postojece:
                # M01d2 (R11b-6): stari redovi s ocjenama: ocjena se tada zbrajala uz svako pojavljivanje
                try:
                    conn.execute(
                        "ALTER TABLE kandidati ADD COLUMN broj_ocjena INTEGER DEFAULT 0"
                    )
                    conn.execute(
                        "UPDATE kandidati SET broj_ocjena = broj_pojavljivanja WHERE ukupan_score > 0"
                    )
                except sqlite3.OperationalError as e:
                    log.warning("[M01d2] migracija broj_ocjena: %s", e)
            conn.commit()
            self._ukljuci_wal(conn)

    # ─── FILTER protiv smeća ───
    _HTML_RE = re.compile(
        r"[<>]|class=|style=|\b(?:span|div|body|text|char|italic|href|src|img)\b", re.I
    )
    _EN_RE = re.compile(
        r"\b(we|us|our|you|your|they|their|them|he|she|it|this|that|these|those|"
        r"is|are|was|were|be|been|being|have|has|had|does|did|will|would|"
        r"can|could|should|may|might|must|the|an|and|or|but|if|then|than|"
        r"need|want|like|just|only|very|really|actually|basically|"
        r"thinking|process|analyze|user|input|output|result)\b",
        re.I,
    )

    def _je_smece(self, pattern: str) -> bool:
        """Vraća True ako je pattern smeće (HTML, EN, interpunkcija)."""
        p = pattern.strip()
        if len(p) < 3:
            return True
        if len(p) > 60:
            return True
        # HTML
        if self._HTML_RE.search(p):
            return True
        # Engleski
        if self._EN_RE.search(p):
            return True
        # Interpunkcija na početku/kraju
        if p[0] in ".,;:!?\"'()[]{}—–-":
            return True
        if p[-1] in ".,;:!?\"'()[]{}—–-":
            return True
        # Nema samoglasnika (osim kratkih)
        if not re.search(r"[aeiouAEIOU]", p) and len(p) > 3:
            return True
        return False

    def _pripremi_red(
        self,
        pattern: str,
        tip: str,
        kontekst: str = "",
        knjiga: str = "",
        chunk_idx: int = 0,
        score=None,
    ):
        """Filtrira i normalizira kandidata. Vraća torku za upis ili None (smeće / već poznat kalk)."""
        pattern = pattern.strip().lower()[:200]
        if not pattern or len(pattern) < 3:
            return None
        # filter smeća
        if self._je_smece(pattern):
            return None
        # preskoči ako je već u poznatim kalkovima
        if _poznat(pattern):
            return None
        return (pattern, tip, (kontekst or "")[:500], knjiga, chunk_idx, score)

    def _dodaj_u_paket(
        self,
        paket: list,
        pattern: str,
        tip: str,
        kontekst: str = "",
        knjiga: str = "",
        chunk_idx: int = 0,
        score=None,
    ) -> bool:
        """Dodaje kandidata u paket jednog bloka (bez upisa u bazu). True ako je prošao filtre."""
        red = self._pripremi_red(pattern, tip, kontekst, knjiga, chunk_idx, score)
        if red is None:
            return False
        paket.append(red)
        return True

    @staticmethod
    def _ocjena_vrijedi(score) -> bool:
        """M01d2: ocjena se broji samo ako je stvaran broj > 0 (None i 0.0 = nepoznato, nije ocjena)."""
        return isinstance(score, (int, float)) and not isinstance(score, bool) and score > 0

    def _upisi_paket(self, paket: list) -> int:
        """Upisuje sve kandidate jednog bloka u JEDNOJ konekciji i jednoj transakciji (R11b-9).
        Greška baze se prijavljuje (warning + brojač db_greske), ne guta se tiho; prijevod se ne dira."""
        if not paket:
            return 0
        try:
            with closing(self._spoji()) as conn:
                for pattern, tip, kontekst, knjiga, chunk_idx, score in paket:
                    postoji = conn.execute(
                        "SELECT id FROM kandidati WHERE pattern=? AND tip=?",
                        (pattern, tip),
                    ).fetchone()
                    ima_ocjenu = self._ocjena_vrijedi(score)
                    if postoji:
                        conn.execute(
                            """
                            UPDATE kandidati
                            SET broj_pojavljivanja = broj_pojavljivanja + 1,
                                ukupan_score = ukupan_score + ?,
                                broj_ocjena = COALESCE(broj_ocjena, 0) + ?,
                                kontekst = ?,
                                knjiga = ?,
                                datum_zadnjeg = datetime('now')
                            WHERE id = ?
                            """,
                            (
                                float(score) if ima_ocjenu else 0.0,
                                1 if ima_ocjenu else 0,
                                kontekst,
                                knjiga,
                                postoji[0],
                            ),
                        )
                    else:
                        conn.execute(
                            """
                            INSERT INTO kandidati
                            (pattern, tip, kontekst, knjiga, chunk_idx, ukupan_score, broj_ocjena)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                pattern,
                                tip,
                                kontekst,
                                knjiga,
                                chunk_idx,
                                float(score) if ima_ocjenu else 0.0,
                                1 if ima_ocjenu else 0,
                            ),
                        )
                conn.commit()
            return len(paket)
        except Exception as e:
            self.db_greske += 1
            log.warning(
                "[M01d] karantena: upis %d kandidata nije uspio (%s: %s)",
                len(paket),
                type(e).__name__,
                e,
            )
            return 0

    def _zapisi_kandidata(
        self,
        pattern: str,
        tip: str,
        kontekst: str = "",
        knjiga: str = "",
        chunk_idx: int = 0,
        score=None,
    ):
        """Jedan kandidat odmah u bazu (zadržano za pozive izvan analiziraj)."""
        paket: list = []
        if self._dodaj_u_paket(paket, pattern, tip, kontekst, knjiga, chunk_idx, score):
            self._upisi_paket(paket)

    def analiziraj(
        self,
        original: str,
        prijevod: str,
        knjiga: str = "",
        chunk_idx: int = 0,
        quality_score=None,
    ) -> dict:
        """
        Glavna metoda — analizira par (original, prijevod).
        Vraća rječnik s pronađenim kandidatima.
        Poziva se pasivno, ne utječe na prijevod.
        """
        rezultati = defaultdict(list)
        paket: list = []  # M01d-1: kandidati bloka, upis odjednom

        # 1. Ekavizmi
        for m in EKAVIZMI_REGEX.finditer(prijevod):
            word = m.group(0)
            self._dodaj_u_paket(
                paket,
                pattern=word,
                tip="ekavizam",
                kontekst=prijevod[max(0, m.start() - 40) : m.end() + 40],
                knjiga=knjiga,
                chunk_idx=chunk_idx,
                score=quality_score,
            )
            rezultati["ekavizmi"].append(word)

        # 2. Engleski kalkovi
        for regex, opis in EN_KALK_RE:
            for m in regex.finditer(prijevod):
                phrase = m.group(0)
                self._dodaj_u_paket(
                    paket,
                    pattern=phrase,
                    tip=f"kalk_en:{opis}",
                    kontekst=prijevod[max(0, m.start() - 40) : m.end() + 40],
                    knjiga=knjiga,
                    chunk_idx=chunk_idx,
                    score=quality_score,
                )
                rezultati["kalkovi_en"].append(phrase)

        # 3. Classla — morfološka analiza (ako dostupno)
        nlp = _get_nlp()
        if nlp and len(prijevod) < 2000:
            try:
                doc = nlp(prijevod)
                for sent in doc.sentences:
                    for word in sent.words:
                        # Detekcija dugih nominalizacija (imenice na -nje, -ost, -stvo)
                        if (
                            word.upos == "NOUN"
                            and word.lemma
                            and re.search(r"(anje|enje|nost|stvo|acija)$", word.lemma)
                        ):
                            # Provjeri hunspell
                            if len(word.lemma) > 8:
                                rezultati["nominalizacije_kandidati"].append(word.lemma)
            except Exception as e:
                log.debug(f"classla analiza greška: {e}")

        # 4. N-gram statistika — ponavljajući obrasci (M01d-1: najviše NGRAM_MAX_PO_BLOKU po bloku)
        if len(prijevod) > 200:
            ngrami = _ekstraktuj_ngrame(prijevod, n=3)
            frekv = defaultdict(int)
            for ng in ngrami:
                frekv[ng] += 1
            # Trigrami koji se pojavljuju 3+ puta; najčešći prvi, kod iste čestine abecedno
            cesti = sorted(
                ((ng, br) for ng, br in frekv.items() if br >= 3),
                key=lambda x: (-x[1], x[0]),
            )
            zapisano = 0
            for ng, br in cesti:
                if zapisano >= NGRAM_MAX_PO_BLOKU:
                    break
                phrase = " ".join(ng)
                if _poznat(phrase):
                    continue
                if self._dodaj_u_paket(
                    paket,
                    pattern=phrase,
                    tip="ngram_ponavljanje",
                    kontekst=f"Pojavilo se {br}x u chunku",
                    knjiga=knjiga,
                    chunk_idx=chunk_idx,
                    score=quality_score,
                ):
                    zapisano += 1
                    rezultati["ngrami_ponavljanje"].append((phrase, br))

        # M01d-1: svi kandidati bloka u jednoj konekciji
        self._upisi_paket(paket)

        return dict(rezultati)

    def dohvati_top_kandidate(
        self, limit: int = 50, min_pojavljivanja: int = 3
    ) -> list:
        """Vraća top kandidate sortirane po broju pojavljivanja."""
        with closing(self._spoji()) as conn:
            rows = conn.execute(
                """
                SELECT pattern, tip, broj_pojavljivanja,
                       CASE WHEN broj_ocjena > 0
                            THEN ukupan_score * 1.0 / broj_ocjena
                            ELSE NULL END as avg_score,
                       kontekst, datum_zadnjeg
                FROM kandidati
                WHERE status = 'kandidat'
                  AND broj_pojavljivanja >= ?
                ORDER BY broj_pojavljivanja DESC, (broj_ocjena > 0) DESC, avg_score ASC
                LIMIT ?
            """,
                (min_pojavljivanja, limit),
            ).fetchall()
        return [
            {
                "pattern": r[0],
                "tip": r[1],
                "pojavljivanja": r[2],
                "avg_score": round(r[3], 2) if r[3] is not None else None,
                "kontekst": r[4],
                "datum": r[5],
            }
            for r in rows
        ]

    def statistika(self) -> dict:
        """Brza statistika karantene."""
        with closing(self._spoji()) as conn:
            ukupno = conn.execute("SELECT COUNT(*) FROM kandidati").fetchone()[0]
            po_tipu = conn.execute("""
                SELECT tip, COUNT(*) FROM kandidati GROUP BY tip ORDER BY COUNT(*) DESC
            """).fetchall()
            gotovi = conn.execute(
                "SELECT COUNT(*) FROM kandidati WHERE status != 'kandidat'"
            ).fetchone()[0]
        return {"ukupno_kandidata": ukupno, "gotovi": gotovi, "po_tipu": dict(po_tipu)}
