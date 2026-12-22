#!/usr/bin/env python3
"""core/glosar_ekstrakcija.py — Ekstrakcija, cistka i AI provjera glosara."""

import json
import logging
import re
import time

logger = logging.getLogger(__name__)

# P17: ukupni rok za jedan AI batch (svi provideri zajedno), sekunde
GLOSAR_BATCH_ROK_S = 300

# R10a-24: samo funkcijske rijeci, titule i uzvici; obicne imenice (Beauty, Wolf...) odlucuje AI korak
STOP_RIJECI = set(
    """
The And But Or Of To In On At For With By From As Is Was Were Be Been Being
Have Has Had Do Does Did Will Would Could Should May Might Must Can This That
These Those It Its He She They We You I Me Him Her Them Us My Your His Their
Our No Not So If Then Than Too There Here Where When Why How What Which Who
Whom All Any Some One Two Three Now Just Only Very Well Even Still Yet Also
Back Down Up Out Off Over Under Through Yes Oh Ah Hey Please Thanks Thank
Sorry Hello Maybe Perhaps Indeed Like Get Got Don Didn Wasn Couldn Isn Are
Man Men Woman Women Boy Girl Child Father Mother Son Daughter Brother Sister
King Queen Lord Lady Sir Madam Mr Mrs Miss Colonel Captain Lieutenant
Sergeant Corporal General Marshal Duke Duchess Prince Princess Chief Priest
Priestess Prophet God Goddess Holy Saint Devil Hell Heaven Gods Damn Shit
Fuck Fucking Bloody Good Bad Best Worst Better Worse Big Small Little Old
New Young Long Short High Low Deep Shallow Wide Narrow Right Left Wrong
True False Real Fake First Last Next Same Other Another Every Each Both
None Many Much More Most Less Least Few Several Enough Nothing Everything
Something Anything Someone Anyone Everyone Nobody Anybody Everybody
Whatever Whichever Whoever Wherever Whenever However Because Though
Although While Until Unless Since After Before During Without Within
Between Among Against Toward Towards Upon Into Onto About Around Near Far
Away Anywhere Somewhere Everywhere Nowhere Always Never Sometimes Often
Usually Rarely Once Twice Again Already Quite Rather Fairly Pretty Really
Truly Actually Exactly Probably Possibly Certainly Surely Definitely
Absolutely Honestly Sadly Hopefully Luckily Unfortunately Naturally
Obviously Clearly Apparently Basically Essentially Especially Particularly
Specifically Generally Normally Typically Commonly Frequently Occasionally
Seldom Hardly Barely Scarcely Nearly Almost Completely Totally Entirely
Fully Partly Slightly Somewhat Extremely Incredibly Amazingly Surprisingly
Shockingly Strangely Oddly Curiously Interestingly Funny Weird Strange Odd
Unusual Normal Usual Common Typical Regular Ordinary Average Standard
Special Unique Different Similar Equal Identical Various Numerous Countless
Endless Infinite
Nije Ali Sto Možda Samo Ako Kako Kada Zato Tako Onda Sada Ovdje Tamo Gdje
Zašto Jer Ipak Naravno Svakako Dakle Nego Niti Ili Zatim Poslije Prije Osim
Prema Protiv Bez Kroz Iznad Ispod Unatoč Usprkos Nakon Tijekom Bilo Bila
Bio Bili Bile Bitno Bože Gospode Hvala Molim Izvoli Izvolite
""".split()
)


def mehanicka_cistka(imena, min_pojava=3):
    """Obrisi stop-rijec, titule, prekratke."""
    rezultat = {}
    for ime, broj in imena.items():
        if broj < min_pojava:
            continue
        if ime in STOP_RIJECI:
            continue
        if len(ime) < 3:
            continue
        if "'" in ime:
            continue
        rezultat[ime] = broj
    return rezultat


def detektuj_jezik(epub_path):
    """Vrati 'HR' ili 'EN' na osnovu prvih paragrafa."""
    import zipfile

    from bs4 import BeautifulSoup

    try:
        with zipfile.ZipFile(epub_path) as z:
            for n in z.namelist():
                if not n.lower().endswith((".xhtml", ".html", ".htm")):  # R10a-26
                    continue
                try:
                    html = z.read(n).decode("utf-8", errors="replace")
                except Exception:
                    continue
                soup = BeautifulSoup(html, "html.parser")
                tekst = soup.get_text(" ", strip=True)[:5000].lower()
                if len(tekst) < 500:
                    continue

                hr_dijakritici = sum(tekst.count(c) for c in "čćžšđ")
                hr_rijeci = 0
                for w in [
                    " je ",
                    " se ",
                    " da ",
                    " na ",
                    " za ",
                    " koji ",
                    " koja ",
                    " koje ",
                    " nije ",
                    " kao ",
                ]:
                    hr_rijeci += tekst.count(w)
                en_rijeci = 0
                for w in [
                    " the ",
                    " and ",
                    " of ",
                    " is ",
                    " that ",
                    " was ",
                    " he ",
                    " she ",
                ]:
                    en_rijeci += tekst.count(w)

                hr_score = hr_dijakritici + hr_rijeci * 3
                en_score = en_rijeci * 3

                if hr_score > en_score * 1.5:
                    logger.info("detektuj_jezik: HR (hr=%d, en=%d) %s", hr_score, en_score, n)
                    return "HR"
                if en_score > hr_score * 1.5:
                    logger.info("detektuj_jezik: EN (hr=%d, en=%d) %s", hr_score, en_score, n)
                    return "EN"
    except Exception:
        logger.exception("[C1_kriticno] glosar_ekstrakcija.py:134 Exception")
    logger.warning("detektuj_jezik: nije odlucio, podrazumijevano EN (%s)", epub_path)  # R10a-26
    return "EN"


def _kvota_iscrpljena(provider):
    """P17: True ako je dnevna kvota providera iscrpljena (greska u provjeri = nije iscrpljena)."""
    try:
        from network.quota_tracker import quota_tracker as _qt

        iscr, _ = _qt.dnevna_kvota_iscrpljena(provs=[provider])
        return bool(iscr)
    except Exception:
        return False


def posalji_ai_batch(jezik, batch, fleet, sistem=None):
    """Posalji batch AI-ju. Rotira SVE providere. Ako svi padnu — deterministicki fallback."""
    from network.http_client import api_call

    if jezik == "HR":
        SYSTEM = """Ti si urednik hrvatskog knjizevnog teksta.

Dobit ces listu termina iz HR knjige. Za SVAKI termin odluci:

  1. Je li to VLASTITO IME (lik, mjesto) ili SPECIFICAN TERMIN?
     - DA: lik, mjesto, termin
     - NE: obicna hrvatska rijec, veznik, glagol, pridjev

  2. Ako je DA:
     - kategorija: lik | mjesto | termin
     - hr: POTVRDI postojeci hrvatski oblik (ne mijenjaj ako je OK)
     - spoji_sa: ako je nadimak/varijanta, navedi glavni. Inace null.

  3. Ako je NE: vrati {"en": "...", "izbaci": true}

Vrati ISKLJUCIVO JSON:
{"rezultati": [{"en": "Sev", "kategorija": "lik", "hr": "Sev", "spoji_sa": "Sevedija"}]}
"""
    else:
        SYSTEM = """Ti si strucnjak za knjizevni prijevod s engleskog na hrvatski.

Dobit ces listu termina iz EN knjige. Za SVAKI termin odluci:
je li VLASTITO IME (lik, mjesto, specificna titula) ili OBI\u010cNA RIJE\u010c?

KRITICNO — BUDI STROG:
- VELIKA SLOVA NISU dovoljan signal. Svaka rijec na pocetku recenice
  je velikim slovom. To NE znaci da je vlastito ime.
- OBI\u010cNE RIJE\u010cI (glagoli, pridjevi, prilozi, opce imenice) se ODBACUJU
  cak i ako su velikim slovom i ponavljaju se.

Primjeri ODBACIVANJA (izbaci: true):
  "Seems"     -> glagol (3. lice jednine od "seem"), ODBACI
  "Change"    -> opca imenica/glagol, ODBACI
  "Great"     -> pridjev, ODBACI (osim ako je dio titule "the Great")
  "Well"      -> prilog/uzvik, ODBACI
  "Never"     -> prilog, ODBACI
  "Has"       -> glagol, ODBACI
  "Being"     -> glagol/imenica, ODBACI
  "Said"      -> glagol, ODBACI
  "Then"      -> prilog, ODBACI
  "Now"       -> prilog, ODBACI

Primjeri PRIHVACANJA (kategorija: lik | mjesto | termin):
  "Aldren"    -> lik (osobno ime, ne postoji kao EN rijec)
  "Torrun"    -> lik (izmiljeno ime)
  "Veyra"     -> lik (izmiljeno ime)
  "Marlowe"   -> lik (prezime)
  "Kestrel"   -> lik (nadimak, specifican)
  "Concord"   -> termin (politicka tvorevina, specificna u knjizi)
  "Wardenmark" -> termin (izmisljena organizacija, specificna u knjizi)

PRAVILO: Ako nisi 100% siguran da je rijec VLASTITO IME ili TITULA
specificna za ovu knjigu — ODBACI. Bolje propustiti ime nego
zagaditi glosar obicnom rijecom.

Vrati ISKLJUCIVO JSON:
{"rezultati": [{"en": "...", "izbaci": true}, {"en": "...", "kategorija": "lik", "hr": "...", "spoji_sa": ""}]}
"""
    if sistem:
        SYSTEM = sistem
    lista = "\n".join("- " + t for t in batch)
    user_prompt = "Termini:\n\n" + lista

    # Rotiraj kroz SVE moguce providere
    # GEMMA samo za dugačke promptove (batch >= 20) — inače timeout/500
    from config.ai_config import PROVIDER_PRIORITY as _PP_G

    PROVIDERI = [
        p for p in _PP_G.get("GLOSAR_UPDATE", ["GROQ", "GEMINI", "NVIDIA"])
        if p != "GEMMA" or len(batch) >= 20  # Gemma samo za dugacke promptove
    ]

    _lm = {t.lower(): t for t in batch}  # P17: kljucevi rezultata vezani na termine iz batcha
    _rok = time.monotonic() + GLOSAR_BATCH_ROK_S  # P17: ukupni rok za sve providere
    for provider in PROVIDERI:
        _preostalo = int(_rok - time.monotonic())
        if _preostalo < 15:
            logger.warning("[glosar] ukupni rok od %d s istekao, prekidam providere", GLOSAR_BATCH_ROK_S)
            break
        if _kvota_iscrpljena(provider):
            logger.warning("[glosar] %s: dnevna kvota iscrpljena, preskacem", provider)
            continue
        try:
            key = fleet.get_best_key(provider)
            if not key:
                continue
            api_key = key.key if hasattr(key, "key") else str(key)
            model = fleet.get_active_model(provider)
            if not model:
                continue

            # GEMMA ne podrzava system role — merge u user
            if not getattr(
                fleet.get_profile(provider) if hasattr(fleet, "get_profile") else None,
                "supports_system_role",
                True,
            ):
                merged = SYSTEM + "\n\n" + user_prompt
                res = api_call(
                    provider=provider,
                    model=model,
                    api_key=api_key,
                    system="",
                    user=merged,
                    temperature=0.2,
                    max_tokens=6000,
                    timeout=min(180, _preostalo),
                )
            else:
                res = api_call(
                    provider=provider,
                    model=model,
                    api_key=api_key,
                    system=SYSTEM,
                    user=user_prompt,
                    temperature=0.2,
                    max_tokens=6000,
                    timeout=min(180, _preostalo),
                )
            if not res:
                logger.warning("[glosar] %s: prazan odgovor", provider)
                continue

            clean = re.sub(r"```(?:json)?\s*", "", res).replace("```", "").strip()
            start = clean.find("{")
            end = clean.rfind("}") + 1
            if start < 0 or end <= start:
                continue
            data = json.loads(clean[start:end])

            rezultati = {}
            for r in data.get("rezultati", []):
                en = (r.get("en") or "").strip()
                if not en:
                    continue
                if r.get("izbaci"):
                    rezultati[en] = {"izbaci": True}
                else:
                    _kat = str(r.get("kategorija") or "termin").strip().lower()
                    if _kat not in ("lik", "mjesto", "termin"):
                        _kat = "termin"
                    _fv = r.get("forbidden_variants")
                    rezultati[en] = {
                        "kategorija": _kat,
                        "hr": str(r.get("hr") or "").strip() or _lm.get(en.lower(), en),
                        "spoji_sa": str(r.get("spoji_sa") or "").strip(),
                        "forbidden_variants": [x for x in _fv if isinstance(x, str)] if isinstance(_fv, list) else [],
                    }
            if rezultati:
                return {_lm.get(k.lower(), k): v for k, v in rezultati.items()}
        except Exception as _e_prov:
            logger.warning("[glosar] %s nije uspio: %s", provider, _e_prov)
            continue

    # DETERMINISTICKI FALLBACK — svi AI provideri pali
    # R10a-22: bez kategorije i s oznakom fallback; termin ostaje nepotvrden (ne "lik" za svaku veliku rijec)
    rezultati = {}
    for t in batch:
        if not t or not t.strip():
            continue
        if t[0].isupper():
            rezultati[t.strip()] = {
                "kategorija": "",
                "hr": t.strip(),
                "spoji_sa": "",
                "fallback": True,
            }
    if rezultati:
        logger.warning("[glosar] svi provideri pali, fallback bez kategorije za %d termina", len(rezultati))
    return rezultati


# P2.22 autori u kanonu
_POZ_RX = re.compile(
    r"(?:^|/)(?:cover|title(?:page)?|halftitle|copyright|colophon|about|author|also|toc|nav|"
    r"dedication|acknowledg\w*|praise|epigraph|permissions|credits|imprint|contents)[^/]*$",
    re.I,
)
_IME = r"((?:[A-ZČĆŠĐŽ][\w'’\-]*\s+){0,3}[A-ZČĆŠĐŽ][\w'’\-]*)"
_AUTOR_RX = [
    re.compile(
        r"\b(?:Introduction|Foreword|Afterword|Preface|Edited|Written|Translated|Illustrated|Text|Words)"
        r"\s+(?:and\s+\w+\s+)?by\s+" + _IME
    ),
    re.compile(r"(?:©|Copyright|\(c\))\s*(?:©\s*)?\d{4}(?:\s*[-–,]\s*\d{4})*\s+(?:by\s+)?" + _IME),
]


def je_pozadinski_fajl(naziv):
    """Naslovnica, copyright, o autoru, 'also by'... — ne daju likove za glosar."""
    return bool(_POZ_RX.search(str(naziv).replace("\\", "/")))


def autori_iz_teksta(tekst):
    """Skup riječi koje su dijelovi imena autora/urednika (iz 'Introduction by X Y', 'Copyright 1979 X Y')."""
    res = set()
    for rx in _AUTOR_RX:
        for m in rx.finditer(tekst or ""):
            for t in m.group(1).split():
                t = t.strip(".,;:'’\"")
                if len(t) >= 3:
                    res.add(t)
    return res


OPF_MAX_BAJTOVA = 5 * 1024 * 1024  # R10a-27


def opf_autori(epub_path):
    """Riječi iz dc:creator / dc:contributor u OPF-u."""
    import zipfile

    res = set()
    try:
        with zipfile.ZipFile(epub_path) as z:
            for n in z.namelist():
                if n.endswith(".opf"):
                    if z.getinfo(n).file_size > OPF_MAX_BAJTOVA:  # R10a-27
                        logger.warning("opf_autori: OPF prevelik (%d B), preskacem %s", z.getinfo(n).file_size, n)
                        continue
                    opf = z.read(n).decode("utf-8", "replace")
                    for m in re.finditer(r"<dc:(?:creator|contributor)[^>]*>([^<]+)</dc:", opf):
                        for t in re.split(r"[\s,;&]+", m.group(1)):
                            if len(t) >= 3 and t[0].isupper():
                                res.add(t)
    except Exception:
        pass
    return res


# P2.25 uloge: obicne imenice (sluge, zanimanja) koje se kroz blokove prevode razlicito
ULOGE_EN = (
    "valet butler footman coachman chauffeur steward chamberlain housemaid governess housekeeper "
    "gardener servant courtier jester herald bailiff constable innkeeper blacksmith apothecary "
    "midwife huntsman gamekeeper lackey equerry seneschal maid"
).split()
_ULOGE_RX = re.compile(r"\b(" + "|".join(sorted(ULOGE_EN, key=len, reverse=True)) + r")(?:es|s)?\b", re.I)

SYSTEM_ULOGE = """Ti si urednik knjizevnog prijevoda s engleskog na hrvatski.

Dobit ces listu OBICNIH imenica (sluge, zanimanja, uloge) koje se u knjizi cesto ponavljaju.
Za SVAKU odaberi JEDAN hrvatski prijevod koji ce se DOSLJEDNO koristiti kroz cijelu knjigu
(nominativ jednine, mala slova, uobicajena rijec, bez izmisljanja). Ne izbacuj nista.

Vrati ISKLJUCIVO JSON:
{"rezultati": [{"en": "valet", "hr": "sobar"}]}
"""


def prebroji_uloge(tekst, brojac=None):
    """Broji pojave uloga (jednina/mnozina, bez obzira na velika slova). Vraca dict baza->broj."""
    if brojac is None:
        brojac = {}
    for m in _ULOGE_RX.finditer(tekst or ""):
        k = m.group(1).lower()
        brojac[k] = brojac.get(k, 0) + 1
    return brojac
