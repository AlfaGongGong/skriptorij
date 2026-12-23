import logging
logger = logging.getLogger(__name__)
# core/text_utils.py
#
# BUGFIX:
#   B02: _detektuj_en_ostatke — vraćala 0.0 za SVE tekstove koji imaju ikoji
#        HR dijakritički znak, čak i ako je 90% tekst engleski.
#        Ispravka: HR dijakritici smanjuju EN score ali ga ne nulliraju.
#   B07: _automatska_korekcija — regex operisao na HTML-u pa propuštao
#        matcheve u "bio je u stanju da<br> uradi". Sada strip HTML tagova.
#        Dodano još kalkova koji su bili propušteni.
#   B19: _strip_ai_json broken regex `r"?` ``` `\s*$"` — fixed u svim fajlovima
#        gdje se pojavljuje (ovdje je _smart_extract).

import json
import re

from bs4 import BeautifulSoup

import re as _re_tu

# Shared regex za detekciju HTML taga (ne entiteta) u stringu.
# Koristi se u workers.py i retro.py — definirano ovdje da nema dupliciranja.
_HTML_TAG_RE = re.compile(r"<[a-zA-Z][^>]*>")


def _booklyfi_fix_spojnice(tekst: str) -> str:
    """
    Ispravlja slijepljene riječi nastale pri chunking/joining operacijama.
    1. "daBancroftovi" → "da Bancroftovi"  (malo+Veliko bez razmaka)
    2. "B io je"       → "Bio je"           (slovo+razmak+slova = razlomljena riječ)
    3. Višestruki razmaci → jedan razmak
    """
    if not tekst:
        return tekst
    # Fix 1: malo slovo direktno uz veliko (bez razmaka) — ubaci razmak
    # Izuzetak: HTML tagovi, akronimi, vlastita imena s apostrofom
    tekst = _re_tu.sub(r"(?<=[a-zčćšžđ])(?=[A-ZČĆŠŽĐ])", " ", tekst)
    # Fix 2: Izolirano slovo + razmak + nastavak (razlomljena riječ pri copy/paste)
    # "B io" → "Bio", "P oglavlje" → "Poglavlje"
    tekst = _re_tu.sub(
        r"\b([A-ZČĆŠŽĐ])\s+([a-zčćšžđ]{2,})", lambda m: m.group(1) + m.group(2), tekst
    )
    # Fix 3: višestruki razmaci (osim newline)
    tekst = _re_tu.sub(r"[^\S\n]{2,}", " ", tekst)
    return tekst


# FIX: Strane riječi koje EN detektor NE smije brojati kao engleski ostatak
_STRANI_JEZIK_WHITELIST = frozenset(
    {
        # Njemački (čest u književnim prijevodima)
        "der",
        "die",
        "das",
        "den",
        "dem",
        "des",
        "ein",
        "eine",
        "einen",
        "und",
        "oder",
        "nicht",
        "mit",
        "von",
        "bei",
        "nach",
        "aus",
        "auf",
        "ist",
        "war",
        "hat",
        "haben",
        "sein",
        "sind",
        "wird",
        "wurde",
        "ich",
        "du",
        "er",
        "wir",
        "ihr",
        "mich",
        "mein",
        "lassen",
        "schlemmen",
        "nacht",
        "mann",
        "herr",
        "gut",
        "verdammte",
        # Latinski
        "et",
        "ad",
        "per",
        "sub",
        "pro",
        "de",
        "ex",
        # Talijanski/Španski
        "el",
        "los",
        "del",
        "una",
    }
)

_HR_DIACRITICALS = frozenset("šćčžđŠĆČŽĐ")


def _strip_html_wrapper(tekst: str) -> str:
    """
    Uklanja <html><body>...</body></html> omotače koje AI modeli ponekad
    dodaju oko HTML fragmenata koje im je proslijeđen. Vraća samo sadržaj
    <body> taga. Ako nema <html>/<body> omotača, vraća tekst nepromijenjen.
    """
    if not tekst or "<html" not in tekst.lower():
        return tekst
    try:
        s = BeautifulSoup(tekst, "html.parser")
        if s.body:
            inner = "".join(str(c) for c in s.body.children)
            # Samo zamijeni ako smo dobili nešto korisno (ne prazno)
            if inner.strip():
                return inner
    except Exception:
        logger.debug("[C3_fallback] text_utils.py:131 Exception")
    return tekst


def _ocisti_escape_artifacts(s: str) -> str:
    """
    2026-10-24: ocisti '"..."' pattern u HTML atributima.
    Escape artifact iz AI odgovora: class='"galley-rw"' -> class="galley-rw"
    """
    return re.sub(r"""=\s*'\"([^\"]*)\"'""", r'="\1"', s)


def _unescape_json_fallback(s: str) -> str:
    """FIX: regex fallback ispod hvata sirovi sadrzaj JSON stringa BEZ
    json unescape-ovanja (namjerno - originalni tekst cesto ima
    neescape-ovane navodnike koji bi inace srusili json.loads). Zato
    ostaju sirovi "\\n" umjesto pravih prijeloma reda - rucno ih ispravljamo.
    """
    s = s.replace("\\n", "\n")
    s = s.replace("\\t", "\t")
    s = s.replace("\\r", "\r")
    s = s.replace('\\"', '"')
    # 2026-10-24: ocisti '"..."' artifacts u HTML atributima
    s = re.sub(
        r"\\u(?![dD][89a-fA-F])([0-9a-fA-F]{4})",
        lambda m: chr(int(m.group(1), 16)),
        s,
    )
    return _ocisti_escape_artifacts(s)


_OUT_TAG_RE = re.compile(r"<\\?/?\s*out\s*>", re.IGNORECASE)


def _strip_out_tag(s: str) -> str:
    """P0.6: modeli (Gemini/Groq) ponekad omotaju izlaz u <out>...</out>."""
    return _OUT_TAG_RE.sub("", s) if s and "out" in s.lower() else s


def _smart_extract(raw: str) -> str:
    if not raw:
        return ""
    raw = _strip_out_tag(raw).strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```\s*$", "", raw)  # B19 FIX: bio r"?```\s*$"

    # Normalizacija tipografskih navodnika → ASCII prije JSON parsiranja.
    # Neki AI modeli (posebno manji) prate "NAVODNICI" pravilo premijerno i
    # koriste „..." i u JSON omotaču (ključevi, graničnici stringa), što
    # proizvodi nevaljani JSON. Normalizacijom omogućavamo uspješan json.loads.
    _TYPO_Q = re.compile(r"[\u201e\u201c\u201d\u2018\u2019\u201a\u201b]")

    for candidate in (raw, _TYPO_Q.sub('"', raw)):
        try:
            data = json.loads(candidate)
            if isinstance(data, dict):
                # B01 FIX: "finalno_polirano" je prvi — to je što LEKTOR_TEMPLATE vraća
                for k in [
                    "finalno_polirano",
                    "korektura",
                    "translated",
                    "tekst",
                    "text",
                ]:
                    if isinstance(data.get(k), str) and data[k].strip():
                        return _ocisti_escape_artifacts(
                            _strip_html_wrapper(str(data[k]).strip())
                        )
                return ""  # valjan JSON bez teksta nije prijevod
        except Exception as _e:
            if candidate.lstrip().startswith("{"):
                logger.warning("[C2_parse] JSON nije valjan: %s", str(_e)[:120])
            else:
                logger.debug("[C2_parse] odgovor nije JSON (%s)", type(_e).__name__)

    # Regex fallback za finalno_polirano: pohlepni (.+) namjerno hvata vrijednosti
    # s neescape-danim ASCII navodnicima unutar HTML-a (npr. dijalog sekcije).
    # Ispravno-escapirani JSON je već uhvaćen json.loads iznad.
    # Pohlepni backtracking je O(n) — nema eksponencijalnog rizika za ovaj obrazac.
    # FIX 2026-09-25: normaliziraj tipografske navodnike u raw PRIJE regex fallbacka.
    # AI vraća „korektura" (tipografski otvarajući + ASCII zatvarajući) ili „finalno_polirano".
    # Stari regex je tražio samo ASCII → propuštao JSON artefakte u .chk.
    raw_norm = _TYPO_Q.sub('"', raw)

    # 2026-10-24: \}? -> [\}]* (hvata i {{...}} dupli JSON)
    m = re.search(r'"finalno_polirano"\s*:\s*"(.+)"\s*[\}]*\s*$', raw_norm, re.DOTALL)
    if m:
        return _unescape_json_fallback(m.group(1))

    m = re.search(r'"korektura"\s*:\s*"(.+)"\s*[\}]*\s*$', raw_norm, re.DOTALL)
    if m:
        return _unescape_json_fallback(m.group(1))

    # 2026-11-01: AI ponekad vrati JSON omotač bez validnog JSON-a
    # (npr. '{"korektura": "<div..." odsječeno' ili '{"korektura: <div...'
    # bez zatvaranja). json.loads padne, regex fallback padne, pa skini
    # prepoznatljiv prefiks ručno prije _agresivno_cisti.
    raw_clean = re.sub(
        r"^\s*\{\s*[„\"“]?\s*(?:korektura|finalno_polirano|translated|tekst|text)"
        r"\s*[„\"“]?\s*[:—-]\s*[—\-]?\s*[„\"“]?\s*",
        "",
        raw,
        count=1,
        flags=re.IGNORECASE,
    )
    if raw_clean != raw and len(raw_clean.strip()) < 10:
        return ""

    cist = _agresivno_cisti(raw_clean)
    # Odbaci ako je AI vratio anotacijski odgovor umjesto čistog teksta
    if _je_ai_anotacija(cist):
        return ""
    return cist


def _agresivno_cisti(tekst: str) -> str:
    if not tekst:
        return ""
    tekst = re.sub(r"```.*?```", "", tekst, flags=re.DOTALL)
    tekst = re.sub(r"<OVDJE_IDI_[A-Z_]+>", "", tekst)
    tekst = _strip_html_wrapper(tekst)
    tekst = _ocisti_ai_markere(tekst.strip())
    # 2026-11-01: \" unutar HTML tagova (escape iz JSON-a koji _smart_extract
    # nije uhvatio jer nije bio validan JSON). Ne diraj van tagova — tamo
    # _post_process_tipografija radi svoj posao.
    tekst = re.sub(r"<[^>]+>", lambda m: m.group(0).replace('\\"', '"'), tekst)
    return tekst


def _ocisti_ai_markere(tekst: str) -> str:
    # Skida samo AI uvod na početku odgovora ("Naravno! Evo prijevoda:").
    # "naravno"/"svakako"/"izvolite" u dijalogu ostaju netaknuti.
    tekst = re.sub(r"^\s*(?:Naravno|Svakako)[,!:]?\s+(?=Evo\s+(?:rezultata|prijevoda)\b)", "", tekst, flags=re.IGNORECASE)
    tekst = re.sub(r"^\s*Evo\s+(?:rezultata|prijevoda)[:.]?\s*", "", tekst, flags=re.IGNORECASE)
    tekst = re.sub(r"^\s*Izvolite[:!]?\s*(?=\n|<)", "", tekst, flags=re.IGNORECASE)
    return tekst.strip()


def _je_placeholder(tekst: str) -> bool:
    if "[[NEPREVEDENO" in (tekst or ""):  # M02_ZAJEDNICKI
        return True
    cist = re.sub(r"<[^>]+>", "", tekst).strip().lower()
    return cist in {"lektorisani tekst ovdje", "korigirani tekst ovdje"}


def _je_odsjecen_html(tekst: str) -> bool:
    """True ako tekst zavrsava usred HTML taga ili ima <p> bez </p>.
    Hvata odsjecen odgovor (finishReason=MAX_TOKENS ili trim)."""
    if not tekst:
        return False
    t = tekst.rstrip()
    if re.search(r"<[^<>]*$", t):
        return True
    if "<p" in t and "</p>" not in t:
        return True
    return False


def _je_prekinut_tekst(original: str, finalno: str) -> bool:
    """
    FIX 1.7: Provjerava da li se tekst prekida usred rečenice.
    Ako original završava pravom interpunkcijom, a finalno ne,
    i finalno završava slovom ili crticom — tekst je prekinut.
    """
    # 2026-11-01: odsjecen HTML (usred taga) je takodje prekinut tekst.
    # Strip-ovanje tagova ispod ne vidi "</p><" na kraju, pa hvataj ranije.
    if _je_odsjecen_html(finalno):
        return True
    orig_clean = re.sub(r"<[^>]+>", "", original).strip()
    final_clean = re.sub(r"<[^>]+>", "", finalno).strip()

    if not orig_clean or not final_clean:
        return False

    # Ako original završava pravom interpunkcijom (tačka, uzvik, pitanje, navodnik)
    if orig_clean[-1] in '.!?"”…':
        # A ako finalno završava sa slovom ili crticom (nema interpunkcije)
        if final_clean[-1].isalpha() or final_clean[-1] in "-—–":
            return True
    return False


# ── Detekcija AI anotacija (annotation-style odgovora) ───────────────────────
# Kada AI (Lektor/Korektor) umjesto čistog teksta vrati listu izmjena u
# markdown formatu (npr. "1. **Interpunkcija:** → **novo**"), taj odgovor
# NIKAD ne smije ući u .chk fajlove niti u EPUB izlaz.

# Minimalan broj pronađenih anotacijskih obrazaca da bi tekst bio odbačen
_MIN_ANOTACIJA_PATTERNS: int = 2

_ANOTACIJA_PATERN_RE = re.compile(
    r"""
    (?:
        ^\d+\.\s+\*\*[^\n*]{1,60}:?\*\*      # "1. **Tipografija:**" na početku retka
      | →\s+(?:\*\*|„)                         # "→ **novo**" ili "→ „novo""
      | \*\*[A-ZŠĆČŽĐ][a-zšćčžđA-ZŠĆČŽĐ\s]{1,40}:\*\*  # "**Sekcija:**"
      | ^[-—]\s+(?:Dodan|Ispravlj|Zamijen)  # "— Dodano ...", "— Dodan ...", "- Ispravljeno ..."
    )
    """,
    re.MULTILINE | re.VERBOSE,
)


def _je_ai_anotacija(tekst: str) -> bool:
    """
    Detektuje da li je AI vratio format anotacija/bilješki o izmjenama
    umjesto čistog teksta.  Primjeri:

        1. **Tipografija:** „staro" → **„novo"**
        2. **Interpunkcija:** — Dodana em-crtica ...
        - *„staro"* → **„novo"** (objašnjenje)

    Ako se nađe ≥_MIN_ANOTACIJA_PATTERNS takva obrasca tekst se tretira
    kao nevaljana anotacija.  Vraća True → pozivalac pada na fallback tekst.
    """
    if not tekst or len(tekst) < 20:
        return False
    return len(_ANOTACIJA_PATERN_RE.findall(tekst)) >= _MIN_ANOTACIJA_PATTERNS


_EN_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "was",
        "for",
        "with",
        "his",
        "they",
        "have",
        "from",
        "this",
        "that",
        "are",
        "not",
        "but",
        "had",
        "her",
        "she",
        "him",
        "been",
        "when",
        "into",
        "there",
        "then",
        "than",
        "would",
        "could",
        "their",
    }
)


def _en_recenice(tekst: str, min_rijeci: int = 5, prag: float = 0.20) -> int:
    """P2.14: broj rečenica koje izgledaju engleski (udio EN stop-riječi >= prag).
    Rečenice s HR dijakriticima i kratke rečenice (<min_rijeci) se preskaču."""
    try:
        cist = re.sub(r"<[^>]+>", " ", tekst)
        n = 0
        for rec in re.split(r"(?<=[.!?…])\s+", cist):
            low = rec.lower()
            if any(c in _HR_DIACRITICALS for c in low):
                continue
            words = re.findall(r"\b[a-z]{2,}\b", low)
            if len(words) < min_rijeci:
                continue
            if sum(1 for w in words if w in _EN_STOPWORDS) / len(words) >= prag:
                n += 1
        return n
    except Exception:
        return 0


def _detektuj_en_ostatke(tekst: str) -> float:
    """
    B02 FIX — Stara verzija vraćala 0.0 za SVE tekstove s ikim HR dijakritičkim
    znakom. To znači da blok "the big house. Kuća. the car. the man. č" nikad
    nije triggerovao rescue (0.0 < 0.08 → ok). Sada: HR dijakritici smanjuju
    score ali ne nulliraju ga — HR tekst normalno dobija nizak score jer ima
    malo EN stop-word, mješani tekst dobija proporcionalan score.
    """
    try:
        cist = re.sub(r"<[^>]+>", "", tekst).lower()
        words = re.findall(r"\b[a-z]{2,}\b", cist)
        if not words:
            return 0.0

        # Broj HR dijakritičkih znakova smanjuje EN signal
        hr_chars = sum(1 for c in cist if c in _HR_DIACRITICALS)
        hr_ratio = hr_chars / max(1, len(cist))

        en_hits = sum(1 for w in words if w in _EN_STOPWORDS)
        raw_en_ratio = en_hits / len(words)

        # Ako ima izrazite HR dijakritike (>0.5% teksta), smanji EN score
        # ali ne nulliraj. 0.005 HR ratio → 50% penalty na EN score.
        if hr_ratio > 0.005:
            damping = max(0.0, 1.0 - (hr_ratio / 0.01))
            return round(raw_en_ratio * damping, 4)

        return round(raw_en_ratio, 4)

    except Exception:
        return 0.0


def _detektuj_halucinaciju(original: str, prijevod: str, uloga: str = "LEKTOR") -> bool:
    try:
        orig_len = len(re.sub(r"<[^>]+>", "", original).strip())
        prev_len = len(re.sub(r"<[^>]+>", "", prijevod).strip())
        if orig_len == 0:
            return False
        if prev_len < 15:
            return orig_len >= 100
        ratio = prev_len / orig_len
        # LEKTOR: stroga provjera (prijevod→HR ne smije puno rasti/padati)
        if uloga == "LEKTOR" and (ratio < 0.92 or ratio > 1.12):
            return True
        # RETRO: šire granice — blokovi s lošom ocjenom mogu zahtijevati
        # značajniju preradu (npr. ostatak engleskog koji lektor ispravlja)
        if uloga == "RETRO" and (ratio < 0.75 or ratio > 1.35):
            return True
        # PREVODILAC: HR je obično 10-30% duži od EN — šire granice
        if uloga == "PREVODILAC" and (ratio < 0.70 or ratio > 1.50):
            return True
    except Exception:
        logger.debug("[C3_fallback] text_utils.py:362 Exception")
    return False


def detektuj_tip_bloka(html_chunk: str) -> str:
    """
    Određuje tip bloka na osnovu HTML sadržaja.
    Vraća: 'dijalog' | 'poetski' | 'opis' | 'naracija'
    """
    cist = BeautifulSoup(html_chunk, "html.parser").get_text()

    dialog_markers = len(re.findall(r'(?:^|\n)\s*[—"„]', cist))
    recjenice = [r.strip() for r in re.split(r"[.!?]+", cist) if r.strip()]
    if recjenice:
        dash_count = len(re.findall(r"[—–]|(?:^|(?<=\s))-{1,2}(?=\s)", cist))
        quote_count = len(re.findall(r'[„“”"]+\s', cist))
        if (
            dialog_markers / max(1, len(recjenice)) > 0.25
            or (dash_count + quote_count) > len(recjenice) * 0.4
        ):
            return "dijalog"

    br_count = len(re.findall(r"<br\s*/?>", html_chunk, re.IGNORECASE))
    em_block = bool(
        re.search(
            r"<(?:em|i)[^>]*>.*?</(?:em|i)>", html_chunk, re.IGNORECASE | re.DOTALL
        )
    )
    prosjecna_duljina = (
        sum(len(r) for r in recjenice) / max(1, len(recjenice)) if recjenice else 0
    )
    if br_count >= 3 or (em_block and prosjecna_duljina < 60):
        return "poetski"
    _n_p = len(re.findall(r"<p\b", html_chunk, re.IGNORECASE))
    if (
        prosjecna_duljina < 40
        and len(recjenice) >= 3
        and _n_p >= 3
        and len(recjenice) <= _n_p * 1.5
    ):
        return "poetski"

    glagoli_govora = len(
        re.findall(
            r"\b(?:said|told|asked|replied|whispered|shouted|answered"
            r"|reče|odvrati|upita|prošaputa)\b",
            cist,
            re.IGNORECASE,
        )
    )
    if prosjecna_duljina > 120 and glagoli_govora == 0:
        return "opis"

    return "naracija"


def _adaptive_temp(uloga: str, tip_bloka: str, bazna_temp: float) -> float:
    if uloga in ("LEKTOR", "GUARDIAN"):
        if tip_bloka == "dijalog":
            return min(bazna_temp + 0.15, 0.72)
        if tip_bloka == "poetski":
            return min(bazna_temp + 0.25, 0.82)
        if tip_bloka == "opis":
            return min(bazna_temp + 0.05, 0.55)
    if uloga == "POLISH":
        if tip_bloka == "poetski":
            return 0.85
        if tip_bloka == "dijalog":
            return 0.75
        if tip_bloka == "opis":
            return 0.60
    if uloga == "PREVODILAC":
        if tip_bloka == "dijalog":
            return min(bazna_temp + 0.08, 0.30)
        if tip_bloka == "poetski":
            return min(bazna_temp + 0.15, 0.38)
    return bazna_temp


def _navodnici_u_tekstu(html: str) -> str:
    """2026-11-04: alias — tipografiju radi samo core/tipografija.py."""
    from core.tipografija import normaliziraj
    return normaliziraj(html)


def _post_process_tipografija(tekst: str) -> str:
    """2026-11-04: delegira na core/tipografija.py (jedini normalizator)."""
    from core.tipografija import normaliziraj
    return normaliziraj(tekst)


def _automatska_korekcija(tekst: str) -> str:
    """
    B07 FIX: Sada strip HTML tagova prije regex matchinga, pa vrati HTML strukturu.
    Prošireno s više kalkova koji su bili propušteni.
    """

    # Radi na čistom tekstu → primijeni korekcije → tekst se vraća u HTML blok
    # NAPOMENA: korekcije se primjenjuju samo na text nodove, HTML tagovi ostaju
    def _korigiraj_cist(cist: str) -> str:
        zamjene = [
            # ── Modalni kalkovi (da + prezent → infinitiv) ──────────────────
            (r"\bnije\s+bio\s+u\s+mogu[ćc]nosti\b", "nije mogao"),
            (r"\bnije\s+bila\s+u\s+mogu[ćc]nosti\b", "nije mogla"),
            (r"\buspio\s+je\s+da\s+uradi\b", "uspio je uraditi"),
            # ── Srpski oblici → HR ───────────────────────────────────────────
            (r"\bsaglasan\b", "suglasan"),
            (r"\bsaglasnost\b", "suglasnost"),
            (r"\bpreduzeti\b", "poduzeti"),
            (r"\bpreduzeo\b", "poduzeo"),
            (r"\bpreduzeće\b", "poduzeće"),
            (r"\bpreduzima\b", "poduzima"),
            (r"\buočio\s+je\s+da\b", "uočio je kako"),
            # ── Fraze/kalkovi ─────────────────────────────────────────────────
            (r"\bu\s+pogledu\s+toga\b", "što se toga tiče"),
            (r"\bimati\s+u\s+vidu\b", "imati na umu"),
            (r"\bna\s+kraju\s+krajeva\b", "naposljetku"),
            (r"\bu\s+cilju\s+toga\s+da\b", "kako bi"),
            (r"\bs\s+ciljem\s+da\b", "s namjerom da"),
            (r"\bu\s+smislu\s+toga\b", "u tom smislu"),
            (r"\bkao\s+rezultat\s+toga\b", "stoga"),
            (r"\bprovesti\s+u\s+djelo\b", "ostvariti"),
            (r"\bkoristeć[ia]\s+se\b", "koristeći"),
            (r"\bod\s+strane\s+(\w+)a\b", r"od \1a"),  # samo glajšanje
        ]
        def _zamijeni(m, zamjena):
            # čuva veliko početno slovo ako je original počinjao velikim
            out = m.expand(zamjena)
            if m.group(0)[:1].isupper() and out[:1].islower():
                out = out[:1].upper() + out[1:]
            return out

        for pattern, zamjena in zamjene:
            cist = re.sub(
                pattern,
                lambda m, z=zamjena: _zamijeni(m, z),
                cist,
                flags=re.IGNORECASE,
            )
        return cist

    # Parsiramo HTML, korigiramo samo tekst nodove
    from bs4 import NavigableString

    try:
        soup = BeautifulSoup(tekst, "html.parser")
        for node in soup.find_all(string=True):
            if type(node) is not NavigableString:  # komentari, doctype, CDATA
                continue
            korigiran = _korigiraj_cist(node.string)
            if korigiran != node.string:
                node.replace_with(korigiran)
        return str(soup)
    except Exception:
        # Fallback: direktna zamjena na cijelom tekstu
        return _korigiraj_cist(tekst)