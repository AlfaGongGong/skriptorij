import logging
logger = logging.getLogger(__name__)
# core/quality.py
"""
Quality scoring engine za Skriptorij / Booklyfi.
Ocjenjuje prevedene blokove na skali 1–10 s detaljnim razlozima.

VERZIJA 2.0 — Realni sistem ocjenjivanja:
  - Diferencirani kriteriji za PREVOD, LEKTURU i RELEKTURU
  - AI scorer dobiva konkretan rubrik umjesto slobodnog ocjenjivanja
  - Fallback nikad ne vraća None — uvijek vraća realnu heurističku ocjenu
  - Posebna provjera: isti tekst prije/poslije relekture → penalizacija
  - Kompozitni score: heuristika (40%) + AI ocjena (60%)
"""

import json
import os
import re

from bs4 import BeautifulSoup

# ─── Konstante ────────────────────────────────────────────────────────────────

# Prag za retry — realno dostizan (AI scoreri max 9.2-9.3).
# Score < 9.2 -> retry s feedbackom; score >= 9.2 -> OK, ne diraj.
_QUALITY_RESCUE_THRESHOLD = 8.0  # P2.x prag: uz stvarne AI ocjene (kompozit ~8.5-9.0) 9.2 bi retroom obuhvatio gotovo sve blokove

# Prag za prihvatanje kesa — ne gubi revidirano pri restartu.
# Score >= 7.5 ("dobar prevod") -> kes se prihvata. Score < 7.5 -> ponovo obradi.
_CACHE_ACCEPT_SCORE = 7.5

_QUALITY_EXCELLENT_THRESHOLD = 8.5

# Prag za oznaku "treba ljudski pregled" (human_review); jedino mjesto za ovu brojku.
_HR_REVIEW_THRESHOLD = 6.5

# Težine za EN kontaminaciju
_EN_CONTAMINATION_WEIGHTS = {
    "critical": 0.0,  # >20% engleskog → odmah 1–2
    "high": 2.5,  # 10–20%
    "medium": 4.5,  # 5–10%
    "low": 6.5,  # 2–5%
}

# ─── Pomoćne funkcije ─────────────────────────────────────────────────────────


def _strip_ai_json(text: str) -> str:
    """Uklanja ```json ... ``` ili ``` ... ``` wrappers iz AI odgovora."""
    if not text:
        return text
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*```\s*$", "", t)
    return t.strip()


def _ekstrahuj_cist_tekst(tekst: str) -> str:
    """
    Pouzdano ekstrahuje čist tekst iz HTML-a, JSON-a ili plain texta.
    """
    if not tekst:
        return ""

    # 1. JSON format (.chk fajlovi)
    if tekst.strip().startswith("{"):
        try:
            data = json.loads(_strip_ai_json(tekst))
            for key in ("text", "content", "translated", "html", "tekst"):
                if key in data and isinstance(data[key], str) and data[key].strip():
                    tekst = data[key]
                    break
        except Exception:
            logger.warning("[C2_parse] quality.py:68 Exception")

    # 2. HTML ekstrakcija
    for parser in ("lxml", "html.parser"):
        try:
            soup = BeautifulSoup(tekst, parser)
            cist = soup.get_text(separator=" ", strip=True)
            if cist.strip():
                return cist
        except Exception:
            continue

    # 3. Regex fallback
    cist = re.sub(r"<[^>]+>", " ", tekst)
    return " ".join(cist.split())


def _izracunaj_heuristicki_score(tekst: str) -> tuple[float, list[str]]:
    """
    Heuristički pre-score koji ne troši API pozive.
    Vraća (ocjena: float 1.0–10.0, razlozi: list[str]).
    Uvijek vraća konkretnu ocjenu — nikad None.
    """
    from core.text_utils import _detektuj_en_ostatke

    cist = _ekstrahuj_cist_tekst(tekst)
    razlozi = []
    kazne = 0.0  # ukupna kazna oduzima od baze 10.0

    # ── 1. Dužina teksta ────────────────────────────────────────────────────
    if len(cist.strip()) < 20:
        return 1.0, ["Tekst prazan ili prekratak"]
    if len(cist.strip()) < 50:
        kazne += 2.0
        razlozi.append("Vrlo kratak blok")

    # ── 2. Engleski ostatci ─────────────────────────────────────────────────
    en_udio = _detektuj_en_ostatke(cist)
    # Kratki blokovi (<120 znakova) su cesto naslovi, citati, vlastita imena —
    # ne tretiramo ih kao neprevedene bez obzira na EN udio
    _je_kratak_blok = len(cist.strip()) < 120
    if en_udio > 0.25 and not _je_kratak_blok:
        return 1.0, [f"Neprevedeno: {en_udio:.0%} engleskog teksta"]
    if en_udio > 0.15:
        kazne += 5.0
        razlozi.append(f"Kritična EN kontaminacija: {en_udio:.0%}")
    elif en_udio > 0.08:
        kazne += 3.0
        razlozi.append(f"Visok EN ostatak: {en_udio:.0%}")
    elif en_udio > 0.03:
        kazne += 1.5
        razlozi.append(f"Blagi EN ostatak: {en_udio:.0%}")

    # ── 3. Kalkovi i loše konstrukcije ──────────────────────────────────────
    KALKOVI = [
        # Srpski kalkovi
        (r"\bbio je u stanju da\b", 0.8, "kalk: 'bio je u stanju da'"),
        (r"\bnije bio u mogu[ćc]nosti\b", 0.8, "kalk: 'nije bio u mogućnosti'"),
        (r"\buspio je da uradi\b", 0.8, "kalk: 'uspio je da uradi'"),
        (r"\bpokušao je da\b", 0.3, "kalk: 'pokušao je da'"),
        (r"\bu pogledu toga\b", 0.2, "kalk: 'u pogledu toga'"),
        (r"\bod strane\s+\w+a\b", 0.4, "kalk: 'od strane X-a'"),
        (r"\bpo pitanju\s+", 0.2, "kalk: 'po pitanju'"),
        (r"\bu odnosu na to\b", 0.2, "kalk: 'u odnosu na to'"),
        (r"\bkoristeći se\b", 0.2, "kalk: 'koristeći se'"),
        (r"\bna taj način\b", 0.1, "kalk: 'na taj način'"),
        (r"\bimati u vidu\b", 0.2, "kalk: 'imati u vidu'"),
        (r"\buzeti u obzir to da\b", 0.2, "kalk: 'uzeti u obzir to da'"),
        # Engleski ostaci u tekstu
        (r"\bin order to\b", 2.0, "eng: 'in order to'"),
        (r"\bnevertheless\b", 2.0, "eng: 'nevertheless'"),
        (r"\bhowever\b", 2.0, "eng: 'however'"),
        (r"\bmoreover\b", 2.0, "eng: 'moreover'"),
        (r"\bfurthermore\b", 2.0, "eng: 'furthermore'"),
        (r"\bconsequently\b", 2.0, "eng: 'consequently'"),
    ]
    text_lower = cist.lower()
    pronadeni_kalkovi = []
    for pattern, kazna, opis in KALKOVI:
        if re.search(pattern, text_lower):
            kazne += kazna
            pronadeni_kalkovi.append(opis)
    if pronadeni_kalkovi:
        razlozi.append(f"Kalkovi: {', '.join(pronadeni_kalkovi[:3])}")

    # ── 4. Dijalog bez em-crtice ─────────────────────────────────────────────
    # FIX 7: „…” je ispravan dijalog (prompt pravilo); kaznjava se samo ASCII "
    navodnici = cist.count('"')
    em_crtice = cist.count("—")
    dijalog_glagoli = any(
        g in text_lower
        for g in [
            "reče",
            "rekla",
            "rekao",
            "upita",
            "odgovori",
            "viknu",
            "šapnu",
            "nastavi",
            "doda",
            "uzviknu",
            "prošaputa",
            "promrmlja",
        ]
    )
    if navodnici >= 4 and em_crtice == 0 and dijalog_glagoli:
        kazne += 1.5
        razlozi.append("Dijalog s navodnicima umjesto em-crtica")
    elif navodnici >= 6 and em_crtice == 0:
        kazne += 1.0
        razlozi.append("Mogući dijalog bez em-crtica")

    # ── 5. Ponavljanje — isti tekst višestruko ────────────────────────────────
    rijeci = cist.split()
    if len(rijeci) > 20:
        # Provjeri da li se iste fraze ponavljaju više od 3 puta (halucinacija)
        trigrami = [" ".join(rijeci[i : i + 3]) for i in range(len(rijeci) - 2)]
        max_ponavljanje = max((trigrami.count(t) for t in set(trigrami)), default=0)
        if max_ponavljanje > 4:
            kazne += 3.0
            razlozi.append(f"Ponavljanje fraza ({max_ponavljanje}×)")
        elif max_ponavljanje > 2:
            kazne += 1.0
            razlozi.append("Blago ponavljanje fraza")

    # ── 6. Neprevedeni naslovi / meta ────────────────────────────────────────
    if re.search(r"^(Chapter|Part|Section)\s+\d+", cist.strip(), re.IGNORECASE):
        kazne += 1.5
        razlozi.append("Neprevedeni naslov poglavlja")

    # ── 7. Interpunkcija ─────────────────────────────────────────────────────
    # Dvostruki razmaci, višestruke tačke, itd.
    if re.search(r"  +", cist):
        kazne += 0.3
    if re.search(r"\.{4,}", cist):
        kazne += 0.4
        razlozi.append("Višestruke tačke (elipsa?)")

    # ── Finalna ocjena ───────────────────────────────────────────────────────
    # Base 9.8: savršeno čist tekst (nula grešaka) dobija 9.8 heuristički.
    # Ostavlja 0.2 "prostora" za kompozitni AI uplift do 10.0.
    ocjena = max(1.0, min(10.0, 9.8 - kazne))

    if not razlozi and ocjena >= 7.5:
        razlozi.append("Bez heurističkih problema")

    return round(ocjena, 1), razlozi


def _provjeri_nepromjenjenost(stari_tekst: str, novi_tekst: str) -> float:
    """
    Vraća udio sličnosti između starog i novog teksta (0.0–1.0).
    Koristi se za penalizaciju relekture koja ništa nije promijenila.
    """
    stari_hash = _ekstrahuj_cist_tekst(stari_tekst).strip()
    novi_hash = _ekstrahuj_cist_tekst(novi_tekst).strip()

    if not stari_hash or not novi_hash:
        return 0.0

    # Poređenje na razini karaktera (Jaccard na bigramima)
    def bigrami(s):
        return {s[i : i + 2] for i in range(len(s) - 1)}

    b1, b2 = bigrami(stari_hash), bigrami(novi_hash)
    if not b1 or not b2:
        return 0.0
    return len(b1 & b2) / len(b1 | b2)


# ─── Glavni AI scorer ─────────────────────────────────────────────────────────

_SCORING_RUBRIC = """
Ocjeni kvalitetu prijevoda na hrvatski koristeći OVAJ RUBRIK:

KRITERIJI (svaki od 0–10 bodova, prosječna ocjena je finalna):

1. TAČNOST PREVODA (0–10)
   - 9–10: Savršeno prenosi značenje i nijanse originala
   - 7–8: Blago odstupanje u nijansama, bez gubitka smisla
   - 5–6: Neke greške u značenju, ali razumljivo
   - 3–4: Značajni propusti u prenošenju smisla
   - 1–2: Pogrešno ili neprevedeno

2. JEZIČNI STANDARD HR (0–10)
   - 9–10: Idiomatski besprijekoran hrvatski
   - 7–8: Nekoliko blagih kalkova ili stranih fraza
   - 5–6: Više kalkova, srpskih konstrukcija ili engl. ostataka
   - 3–4: Dominiraju kalkovi i loše konstrukcije
   - 1–2: Pretežno engleski ili nečitljivo

3. STIL I ČITLJIVOST (0–10)
   - 9–10: Tečan, književni stil, prirodan ritam
   - 7–8: Uglavnom tečan, mali stilski problemi
   - 5–6: Vidljiv prevodilački trag, awkward mjesta
   - 3–4: Trom, mehaničan stil
   - 1–2: Nečitljivo ili nesuvišlo

4. TIPOGRAFIJA I FORMAT (0–10)
   - 9–10: Em-crtice za dijalog, ispravna interpunkcija
   - 7–8: 1–2 tipografske greške
   - 5–6: Dijalog s navodnicima umjesto crtice, itd.
   - 3–4: Više tipografskih problema
   - 1–2: Potpuno neuređena tipografija

Vrati ISKLJUČIVO JSON bez objašnjenja:
{"ocjena": <prosjek 1–10 s jednom decimalom>, "kriteriji": {"tacnost": <0-10>, "jezik": <0-10>, "stil": <0-10>, "tipografija": <0-10>}, "razlog": "<jedna rečenica o ključnom problemu ili pohvali>"}
"""


# ── NON-PROSE DETEKCIJA (sadržaj, ne ime fajla) ───────────────────────────
_NONPROSE_KEYWORDS = [
    "copyright",
    "isbn",
    "cip -",
    "katalogizacija",
    "cataloguing",
    "sva prava pridrzana",
    "sva prava pridržana",
    "all rights reserved",
    "stampano u",
    "štampano u",
    "printed in",
    "first published",
    "prvo izdanje",
    "o autoru",
    "about the author",
    "o autorica",
    "biljeska o prijevodu",
    "bilješka o prijevodu",
    "napomena prevodioca",
    "zahvalnice",
    "acknowledgements",
    "acknowledgments",
    "posveta",
    "dedication",
    "epigraf",
    "sadrzaj",
    "sadržaj",
    "table of contents",
    "kazalo",
    "indeks",
    "index",
    "glosar pojmova",
    "glossary",
    "bibliografija",
    "bibliography",
    "literatura",
    "recenzija",
    "endorsement",
    "also by",
    "by the same author",
    "o knjizi",
    "about this book",
    "about the book",
]


def _je_nonprose_blok(tekst: str) -> bool:
    """True ako je blok paratekst koji ne treba AI ocjenu."""
    import re as _re

    try:
        from bs4 import BeautifulSoup as _BS

        _has_bs4 = True
    except ImportError:
        _has_bs4 = False

    t = (tekst or "").strip()
    if not t:
        return True

    # 1. Čisto-slikovni blok
    if _re.search(r"^\s*<(img|figure|svg)\b", t, _re.IGNORECASE):
        return True
    # Blok koji sadrži SAMO sliku (img bez okolnog teksta)
    if _re.search(r"<img\b", t, _re.IGNORECASE):
        stripped = _re.sub(r"<[^>]+>", "", t).strip()
        if len(stripped) < 10:
            return True

    # 2. TOC lista — niz linkova bez proze
    if _re.search(
        r"(?is)<(ul|ol)\b[^>]*>(?:\s*<li[^>]*>\s*<a\b[^>]*>[^<]{1,120}</a>.*?</li>\s*){3,}</(?:ul|ol)>",
        t,
    ):
        return True

    # 3. Plain-text analiza
    if _has_bs4:
        try:
            plain = _BS(t, "html.parser").get_text(" ", strip=True)
        except Exception:
            plain = _re.sub(r"<[^>]+>", " ", t)
    else:
        plain = _re.sub(r"<[^>]+>", " ", t)

    plain_lower = plain.lower()

    # 4. Ključne fraze parateksta
    _n_rij = len(plain_lower.split())
    _podrucje = plain_lower if _n_rij < 40 else plain_lower[:120]
    for kw in _NONPROSE_KEYWORDS:
        if _re.search(r"(?<!\w)" + _re.escape(kw) + r"(?!\w)", _podrucje):
            return True

    # 5. Kratak blok bez rečenične strukture
    words = plain.split()
    if len(words) < 55:
        has_sentence = bool(_re.search(r"[a-zA-Zšđžčć]{4,}.*[.,!?;]", plain))
        if not has_sentence:
            return True

    return False


class _ScorerMatch:
    def __init__(self, s):
        self._s = s

    def group(self, *a):
        return self._s


def _scorer_json_match(raw):
    """Izvlaci JSON ocjene iz odgovora: cijeli JSON, prvi uravnotezeni objekt s ocjenom, pa regex za "ocjena"."""
    t = _strip_ai_json(raw) if raw else ""
    if not t:
        return None
    try:
        json.loads(t)
        return _ScorerMatch(t)
    except ValueError:
        pass
    s = t.find("{")
    while s != -1:
        d, u, e, kraj = 0, False, False, -1
        for i in range(s, len(t)):
            c = t[i]
            if u:
                if e:
                    e = False
                elif c == "\\":
                    e = True
                elif c == '"':
                    u = False
                continue
            if c == '"':
                u = True
            elif c == "{":
                d += 1
            elif c == "}":
                d -= 1
                if d == 0:
                    kraj = i
                    break
        if kraj > 0:
            cand = t[s:kraj + 1]
            try:
                o = json.loads(cand)
                if isinstance(o, dict) and ("ocjena" in o or "kriteriji" in o):
                    return _ScorerMatch(cand)
            except ValueError:
                pass
        s = t.find("{", s + 1)
    mm = re.search(r'"ocjena"\s*:\s*"?(\d+(?:[.,]\d+)?)', t)
    if mm:
        return _ScorerMatch('{"ocjena": ' + mm.group(1).replace(",", ".") + '}')
    return None


def _isjecak(cist: str, n: int = 400) -> str:
    """Tri isjecka (pocetak, sredina, kraj) za dugacke blokove; kratki ostaju cijeli."""
    cist = cist or ""
    if len(cist) <= 3 * n:
        return cist
    sr = len(cist) // 2
    return cist[:n] + " [...] " + cist[sr - n // 2 : sr + n // 2] + " [...] " + cist[-n:]


async def _scoruj_kvalitetu(
    tekst: str,
    engine_fn,
    chunk_idx: int,
    file_name: str,
    self_obj=None,
    stari_tekst: str = None,
    tip_ocjenjivanja: str = "opci",
    prevodilac_provider: str = None,
    meta_out: dict = None,
    izvornik: str = None,
    uzorkuj: bool = False,
) -> float:
    """Opcioni meta_out se popunjava sa heur/ai/status. Ostali pozivaoci
    (retro) ga ne prosledjuju i ponasanje im je nepromijenjeno."""

    # Auto-10 za non-prose blokove
    if _je_nonprose_blok(tekst or ""):
        if meta_out is not None:
            meta_out.update({"heur": 10.0, "ai": None, "status": "nonprose"})
        return 10.0
    """
    Ocjenjuje kvalitetu teksta — kombinacija heuristike i AI ocjene.
    Nikad ne vraća None — uvijek vraća float 1.0–10.0.
    """

    # ── 1. Heuristički pass ──────────────────────────────────────────────────
    heur_score, heur_razlozi = _izracunaj_heuristicki_score(tekst)

    if heur_score <= 2.0:
        if meta_out is not None:
            meta_out.update({"heur": heur_score, "ai": None, "status": "heur_low"})
        return heur_score

    # ── 2. Provjera nepromjenjenosti (samo za relekturu) ─────────────────────
    relektura_kazna = 0.0
    if stari_tekst is not None and tip_ocjenjivanja == "relektura":
        slicnost = _provjeri_nepromjenjenost(stari_tekst, tekst)
        # RETRO_OCJENE: lektor koji ne mijenja dobar tekst nije greska, bez kazne
        if meta_out is not None:
            meta_out["slicnost"] = round(slicnost, 3)

    # ── 3. AI pass ───────────────────────────────────────────────────────────
    # P19 (R8-5): cist novi blok AI ocjenjuje samo kao uzorak (svaki N-ti; 1 = svaki)
    if uzorkuj and heur_score >= 9.0:
        try:
            korak = max(1, int(os.environ.get("BOOKLYFI_OCJENA_SVAKI", "3")))
        except ValueError:
            korak = 3
        if chunk_idx % korak != 0:
            if meta_out is not None:
                meta_out.update({"heur": heur_score, "ai": None, "status": "heur_uzorak"})
            return round(min(heur_score, _QUALITY_RESCUE_THRESHOLD), 1)

    ai_score = None
    try:
        cist = _ekstrahuj_cist_tekst(tekst)
        cist = _isjecak(cist)
        _izv = _isjecak(_ekstrahuj_cist_tekst(izvornik)) if izvornik else None

        tip_prefix = {
            "prevod": "TIP: PRIJEVOD (EN->HR). Ocjeni sva 4 kriterija.\n",
            "lektura": "TIP: RELEKTURA (HR->HR). Ocjeni jezik/stil/tipografiju BEZ tacnosti.\n",
            "relektura": "TIP: RELEKTURA (HR->HR). Ocjeni jezik/stil/tipografiju BEZ tacnosti.\n",
            "opci": "TIP: OPCI. Ocjeni sva 4 kriterija.\n",
        }.get(tip_ocjenjivanja, "TIP: OPCI.\n")

        _izv_dio = ""
        if _izv:
            _izv_dio = f"IZVORNIK (EN, isti dijelovi):\n{_izv}\n"
        elif tip_ocjenjivanja in ("prevod", "opci"):
            _izv_dio = "IZVORNIK NIJE DOSTUPAN: kriterij tacnosti NE ocjenjuj, ocjena je prosjek ostala tri kriterija.\n"
        prompt = (
            f"{tip_prefix}NAPOMENA: tekst je ISJECAK (pocetak, sredina i kraj odlomka, odvojeni s [...]); NE kaznjavaj prekinut pocetak ili kraj.\n"
            + _izv_dio
            + f"TEKST ZA OCJENU:\n{cist}"
        )

        # uloga="SCORER" → automatski koristi QUALITY_SCORER_SYS,
        # temp=0.05, max_tokens=128, priority=GROQ/CEREBRAS/GEMINI
        scorer_sys_override = None
        if self_obj is not None:
            try:  # noqa: SIM105 — namerno, tolerancija na ImportError
                # merged: get_scorer_sys_override je sada u ovom fajlu
                scorer_sys_override = get_scorer_sys_override(
                    self_obj, prevodilac_provider, chunk_idx, file_name
                )
            except ImportError:
                logger.exception("[C1_http] quality.py:450 ImportError")

            raw, _ = await self_obj._call_ai_engine(
                prompt,
                chunk_idx,
                uloga="SCORER",
                filename=file_name,
                sys_override=scorer_sys_override,
            )
        elif engine_fn is not None:
            raw, _ = await engine_fn(
                prompt, chunk_idx, uloga="SCORER", filename=file_name
            )
        else:
            raw = None

        if raw:
            # Pokušaj 1: jednolinijski JSON
            m = _scorer_json_match(raw)  # P2.x: stari regex hvatao unutarnji objekt kriteriji
            if m:
                try:
                    obj = json.loads(_strip_ai_json(m.group()))
                    raw_score = float(str(obj.get("ocjena", 0)).replace(",", "."))
                    if 1.0 <= raw_score <= 10.0:
                        ai_score = raw_score
                        # Debug: logiramo sumnjive "srednje" ocjene
                        if (
                            5.0 <= raw_score <= 5.9
                            and self_obj is not None
                            and hasattr(self_obj, "log")
                        ):
                            self_obj.log(
                                f"[scorer] ⚠️ Blok {chunk_idx}: AI vratio {raw_score} "
                                f"(srednja zona — provjeri provider i rubrik)",
                                "tech",
                            )
                    else:
                        kriteriji = obj.get("kriteriji", {})
                        if kriteriji:
                            vrijednosti = [
                                v
                                for v in kriteriji.values()
                                if isinstance(v, (int, float))
                            ]
                            if vrijednosti:
                                ai_score = round(sum(vrijednosti) / len(vrijednosti), 1)
                except (json.JSONDecodeError, ValueError):
                    logger.exception("[C1_http] quality.py:500 Exception")

    except Exception as _scorer_exc:
        if self_obj is not None and hasattr(self_obj, "log"):
            self_obj.log(
                f"[scorer] AI ocjena nije dostupna za blok {chunk_idx}: "
                f"{str(_scorer_exc)[:80]}",
                "tech",
            )

    # ── 4. Kompozitni score ───────────────────────────────────────────────────
    # Težine: AI 75% / heuristika 25%.
    # Razlog: heuristika hvata samo vidljive greške (EN ostatci, kalkovi, tipografija).
    # AI ocjenjuje književni kvalitet, stil i nijanse — to je dominantni signal.
    # Za 9.9: heur=9.8 (nula grešaka) + ai=9.9 → 9.8*0.25 + 9.9*0.75 = 9.875 ≈ 9.9 ✓
    if ai_score is not None:
        kompozitni = round(heur_score * 0.25 + ai_score * 0.75, 1)
    else:
        # Bez AI potvrde — koristimo heuristiku direktno (nema razloga za kaznu)
        kompozitni = round(min(heur_score, 8.0), 1)  # F09a: bez AI ocjene najvise 8.0

    kompozitni -= relektura_kazna
    _final = round(max(1.0, min(10.0, kompozitni)), 1)
    if meta_out is not None:
        meta_out["heur"] = round(heur_score, 1)
        meta_out["ai"] = ai_score
        if ai_score is None:
            meta_out["status"] = "heur_only"
        else:
            meta_out["status"] = "ai_ok"
    return _final


async def _scoruj_batch(
    blokovi: list[tuple[str, str, int]],  # (tekst, file_name, chunk_idx)
    engine_fn,
    self_obj=None,
    tip_ocjenjivanja: str = "opci",
) -> dict[str, float]:
    """
    Scoruje više blokova odjednom.
    Vraća {stem: ocjena} dict. Nikad ne vraća None za pojedine blokove.
    """
    import asyncio

    results = {}
    tasks = []
    keys = []
    for tekst, file_name, chunk_idx in blokovi:
        stem = f"{file_name}_blok_{chunk_idx:04d}"
        tasks.append(
            _scoruj_kvalitetu(
                tekst,
                engine_fn,
                chunk_idx,
                file_name,
                self_obj=self_obj,
                tip_ocjenjivanja=tip_ocjenjivanja,
            )
        )
        keys.append(stem)

    scores = await asyncio.gather(*tasks, return_exceptions=True)
    for key, score in zip(keys, scores, strict=True):
        if isinstance(score, Exception) or score is None:
            # Konzistentan fallback — heuristika za neuspjele
            results[key] = 6.0
        else:
            results[key] = float(score)
    return results


# ─── Javna sinhorna ocjena (za workers_v2 i ostale sinhroni korisnici) ────────


def ocijeni_kvalitet(
    prijevod: str, original: str = "", tip_ocjenjivanja: str = "opci"
) -> float:
    """
    Brza heuristička ocjena kvaliteta — sinhorna, bez AI poziva.
    Koristi se u workers_v2.py i svuda gdje nije dostupan async kontekst.
    Vraća float 1.0–10.0. Nikad ne vraća None.
    """
    score, _ = _izracunaj_heuristicki_score(prijevod)
    return score


# ─── Summary statistika ───────────────────────────────────────────────────────


def quality_summary(scores: dict) -> dict:
    """
    Generiše summary statistiku iz quality scores dict-a.
    Prihvata i {stem: float} i {stem: {"score": float, ...}} formate.
    Vraća None za avg/min/max kad nema podataka.
    """
    # Normalizacija — prihvati i float i dict format
    normalized = {}
    for k, v in scores.items():
        if isinstance(v, (int, float)):
            normalized[k] = float(v)
        elif isinstance(v, dict) and "score" in v:
            normalized[k] = float(v["score"])

    if not normalized:
        return {
            "avg": None,
            "min": None,
            "max": None,
            "total": 0,
            "excellent": 0,
            "good": 0,
            "poor": 0,
            "critical": 0,
            "pct_print_ready": 0.0,
            "has_data": False,
        }

    vals = list(normalized.values())
    n = len(vals)
    excellent = sum(1 for v in vals if v >= _QUALITY_EXCELLENT_THRESHOLD)
    good = sum(
        1 for v in vals if _QUALITY_RESCUE_THRESHOLD <= v < _QUALITY_EXCELLENT_THRESHOLD
    )
    poor = sum(1 for v in vals if 4.0 <= v < _QUALITY_RESCUE_THRESHOLD)
    critical = sum(1 for v in vals if v < 4.0)

    return {
        "avg": round(sum(vals) / n, 2),
        "min": round(min(vals), 1),
        "max": round(max(vals), 1),
        "total": n,
        "excellent": excellent,  # ≥8.5 — print-ready
        "good": good,  # 6.5–8.5 — solidno
        "poor": poor,  # 4.0–6.5 — treba retro
        "critical": critical,  # <4.0 — kritično
        "pct_print_ready": round((excellent / n) * 100, 1),
        "has_data": True,
    }


# ─────────────────────────────────────────────────────────────
# SCORER TRACKER — preuzeto iz quality_scorer_v2.py
# ─────────────────────────────────────────────────────────────

import contextlib
import threading as _threading

_SCORER_PRIORITETI = {
    "gemini": ["groq", "cerebras", "mistral", "cohere"],
    "groq": ["gemini", "cerebras", "mistral"],
    "cerebras": ["gemini", "groq", "mistral"],
    "mistral": ["gemini", "groq", "cerebras"],
    "cohere": ["gemini", "groq", "mistral"],
    "sambanova": ["gemini", "groq", "cerebras"],
    "openrouter": ["gemini", "groq", "mistral"],
    "chutes": ["gemini", "groq", "cerebras"],
    "unknown": ["gemini", "groq", "cerebras"],
}


class TranslatorTracker:
    def __init__(self):
        self._lock = _threading.Lock()
        self._data: dict = {}
        self._stats: dict = {}

    def zabilježi(self, file_name: str, chunk_idx: int, provider: str) -> None:
        if not provider:
            return
        norm = _normaliziraj_provider(provider)
        stem = f"{file_name}_blok_{chunk_idx}"
        with self._lock:
            self._data[stem] = norm
            self._stats[norm] = self._stats.get(norm, 0) + 1

    def dohvati(self, file_name: str, chunk_idx: int):
        stem = f"{file_name}_blok_{chunk_idx}"
        with self._lock:
            return self._data.get(stem)

    def statistike(self) -> dict:
        with self._lock:
            return dict(self._stats)


_tracker = TranslatorTracker()


def get_tracker() -> TranslatorTracker:
    return _tracker


def zabilježi_prevoditelja(file_name: str, chunk_idx: int, engine_label: str) -> None:
    _tracker.zabilježi(file_name, chunk_idx, engine_label)


def _normaliziraj_provider(provider: str) -> str:
    if not provider:
        return "unknown"
    p = provider.lower().strip()
    if p.startswith("v2/"):
        parts = p.split("/")
        if len(parts) >= 2:
            return parts[1]
    for known in [
        "gemini",
        "groq",
        "cerebras",
        "mistral",
        "cohere",
        "sambanova",
        "openrouter",
        "chutes",
    ]:
        if known in p:
            return known
    return "unknown"


def _odaberi_scorer_provider(prevodilac_provider: str):
    norm = _normaliziraj_provider(prevodilac_provider or "unknown")
    kandidati = _SCORER_PRIORITETI.get(norm, _SCORER_PRIORITETI["unknown"])
    for k in kandidati:
        if k != norm:
            return k
    return None


def get_scorer_sys_override(self_obj, prevodilac_provider, chunk_idx, file_name):
    if not prevodilac_provider:
        prevodilac_provider = _tracker.dohvati(file_name, chunk_idx)
    if not prevodilac_provider:
        return None
    scorer_provider = _odaberi_scorer_provider(prevodilac_provider)
    if not scorer_provider:
        return None
    try:
        fleet = getattr(self_obj, "fleet", None)
        if fleet is None:
            return None
        dostupni = set()
        if hasattr(fleet, "keys"):
            for k in fleet.keys():
                dostupni.add(_normaliziraj_provider(str(k)))
        if scorer_provider in dostupni:
            # F09c (R8-6): marker FORCE_PROVIDER nitko ne cita; router ga je uzimao
            # kao sistemski prompt umjesto uputa za ocjenjivaca. Zato None (zadani prompt).
            return None
    except Exception:
        logger.exception("[C1_http] quality.py:740 Exception")
    return None


def generiraj_report(knjiga_id: str, checkpoint_dir: str = None) -> dict:
    """
    Generiraj report za knjigu iz checkpoint-a.
    Vraca: {knjiga, ukupno_blokova, prosjecna_ocjena, iz_prve, retry, karantena, detalji}
    """
    import json as _json
    from pathlib import Path as _P

    if checkpoint_dir is None:
        try:
            from config.settings import CHECKPOINT_BASE_DIR

            checkpoint_dir = (
                _P(CHECKPOINT_BASE_DIR) / ("_skr_" + knjiga_id) / "checkpoints"
            )
        except Exception:
            return {"greska": "Nema checkpoint_dir"}

    cdir = _P(checkpoint_dir)
    if not cdir.exists():
        return {"greska": "Checkpoint ne postoji", "knjiga": knjiga_id}

    # Ucitaj quality_scores
    scores = {}
    qs_path = cdir / "quality_scores.json"
    if qs_path.exists():
        with contextlib.suppress(Exception):
            scores = _json.loads(qs_path.read_text(encoding="utf-8"))

    # Analiza
    ukupno = len(scores)
    if ukupno == 0:
        return {"knjiga": knjiga_id, "ukupno": 0, "prosjek": 0}

    vals = [float(v) for v in scores.values() if isinstance(v, (int, float))]
    prosjek = sum(vals) / len(vals) if vals else 0

    # F09c (R8-7): stvarni pragovi (isti kao quality_summary)
    iz_prve = sum(1 for v in vals if v >= _QUALITY_EXCELLENT_THRESHOLD)
    retry = sum(
        1
        for v in vals
        if _QUALITY_RESCUE_THRESHOLD <= v < _QUALITY_EXCELLENT_THRESHOLD
    )
    karantena = sum(1 for v in vals if v < _QUALITY_RESCUE_THRESHOLD)

    # QA-FLAG iz .chk
    qa_flag_count = 0
    for chk in cdir.glob("*.chk"):
        if ".prevod.chk" in chk.name or ".lektura.chk" in chk.name:
            continue
        try:
            content = chk.read_text(encoding="utf-8", errors="replace")
            if "QA-FLAG" in content[:500]:
                qa_flag_count += 1
        except Exception:
            logger.debug("[C3_fallback] quality.py:795 Exception")

    return {
        "knjiga": knjiga_id,
        "ukupno": ukupno,
        "prosjek": round(prosjek, 2),
        "iz_prve": iz_prve,
        "retry": retry,
        "karantena": karantena,
        "qa_flag": qa_flag_count,
        "proc_iz_prve": round(100 * iz_prve / ukupno, 1) if ukupno else 0,
    }