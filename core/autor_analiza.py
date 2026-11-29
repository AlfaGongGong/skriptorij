"""
core/autor_analiza.py — Analiza autorovog stila pisanja.

Analizira prvih N rečenica iz knjige i vraća stilski profil:
- Dužina rečenica (kratke/detaljne)
- Omjer dijaloga i naracije
- Vrijeme (prošlo/sadašnje)
- Lice (1./3.)
- Prisutnost unutarnjeg monologa
- Tempo (brzi/spori)
- Ton (mračan/vedar/neutralan)

Profil se ubacuje u PREVODILAC prompt kao dinamička instrukcija.
"""

import json
import re
from pathlib import Path

# F13: engleska pravila — izvorni tekst je engleski, hrvatske riječi na njemu ne daju ništa.
_PRAVILA = {
    "hr": {
        "proslo": r"\b\w+(ao|io|eo|la|lo|li|le)\b",
        "sadasnje": r"\b\w+(am|aš|a|amo|ate|aju|im|iš|i|imo|ite|e)\b",
        "prvo": r"\b(ja|mene|mi|nas|nama|moj|moja|moje)\b",
        "trece": r"\b(on|ona|ono|njega|nje|njima|njihov|njegov|njezin)\b",
        "unutarnji": (
            r"\b(mislio|mislila|pomislio|pomislila|osjećao|osjećala|znao|znala|"
            r"želio|željela|nadala|nadao|bojao|bojala)\b"
        ),
        "akcija": (
            r"\b(trčao|trčala|skočio|skočila|udario|udarila|ubio|ubila|"
            r"povukao|povukla|jurnuo|jurnula|poletio|poletjela)\b"
        ),
        "tamni": (
            r"\b(krv|smrt|ubio|ubila|mrtav|mrtva|rana|bol|tama|mrak|hladno|"
            r"strah|uzas|jeza|grozno|lešina|krvav)\b"
        ),
        "svijetli": (
            r"\b(smijeh|nasmijao|sretan|sreća|radost|ljubav|toplo|sunce|svjetlo|"
            r"lijepo|krasno|nježno|nada)\b"
        ),
    },
    "en": {
        "proslo": (
            r"\b(?:was|were|had|did|said|went|came|saw|knew|thought|felt|took|"
            r"made|looked|asked|told|\w{3,}ed)\b"
        ),
        "sadasnje": (
            r"\b(?:is|are|am|has|does|says|goes|comes|sees|knows|thinks|feels|"
            r"takes|makes|looks|asks|tells)\b"
        ),
        "prvo": r"\b(?:i|me|my|mine|myself|we|us|our|ours)\b",
        "trece": r"\b(?:he|she|him|her|his|hers|they|them|their)\b",
        "unutarnji": (
            r"\b(?:thought|wondered|felt|knew|wished|hoped|feared|realized|"
            r"imagined|remembered)\b"
        ),
        "akcija": (
            r"\b(?:ran|jumped|hit|killed|pulled|grabbed|lunged|flew|struck|"
            r"slammed|dodged|charged|fired|swung)\b"
        ),
        "tamni": (
            r"\b(?:blood|death|dead|kill|killed|wound|wounded|pain|dark|darkness|"
            r"cold|fear|horror|rage|corpse|bloody|scream|screamed)\b"
        ),
        "svijetli": (
            r"\b(?:laugh|laughed|laughter|smile|smiled|happy|joy|love|warm|sun|"
            r"sunlight|light|beautiful|gentle|hope)\b"
        ),
    },
}

_EN_RIJECI = r"\b(?:the|and|of|to|was|were|he|she|you|that|with|his|her)\b"
_HR_RIJECI = r"\b(?:je|se|da|su|sam|ali|koji|što|nije|bio|bila|ona|ono|kao|ovo)\b"
_ISKLJUCI_TOKENI = {"toc", "nav", "cover", "titlepage"}


def _je_engleski(tekst: str) -> bool:
    """True ako u tekstu prevladavaju engleske funkcijske riječi."""
    t = tekst.lower()
    return len(re.findall(_EN_RIJECI, t)) > 2 * len(re.findall(_HR_RIJECI, t))


def _bez_dijaloga(tekst: str) -> str:
    """Naracija bez navodnika (u dijalogu su vrijeme i lice drugačiji)."""
    return re.sub(r'“[^”]{0,500}”|"[^"]{0,500}"', " ", tekst)


def _prirodni_kljuc(s: str) -> list:
    """Prirodni redoslijed: ch2 ispred ch10."""
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", s.lower())]


def _html_imena(imena) -> list:
    """HTML/XHTML fajlovi u prirodnom redoslijedu; isključivanje po cijeloj riječi imena, ne podnizu."""
    izlaz = []
    for n in imena:
        if not n.lower().endswith((".html", ".xhtml", ".htm")):
            continue
        tokeni = set(re.split(r"[^a-z0-9]+", Path(n).stem.lower()))
        if tokeni & _ISKLJUCI_TOKENI:
            continue
        izlaz.append(n)
    return sorted(izlaz, key=_prirodni_kljuc)


def analiziraj_tekst(tekst: str) -> dict:
    """Analizira stil pisanja iz sirovog teksta."""
    if not tekst or len(tekst) < 500:
        return {}

    # ─── 1. Rečenice ───
    recenice = re.split(r"(?<=[.!?…])\s+", tekst)
    recenice = [r.strip() for r in recenice if len(r.strip()) > 10]

    if not recenice:
        return {}

    # Broj riječi po rečenici
    br_rijeci = [len(r.split()) for r in recenice]
    prosjek_rijeci = sum(br_rijeci) / len(br_rijeci)
    median_rijeci = sorted(br_rijeci)[len(br_rijeci) // 2]

    # Kratke rečenice (<10 riječi)
    kratke = sum(1 for b in br_rijeci if b < 10)
    # Duge rečenice (>25 riječi)
    duge = sum(1 for b in br_rijeci if b > 25)

    # ─── 2. Dijalozi ───
    dijalozi = 0
    for r in recenice:
        if r.startswith(('"', "„", "“", "—", "-", "–")):
            dijalozi += 1
    omjer_dijaloga = dijalozi / len(recenice)

    # ─── 3-7. Vrijeme, lice, monolog, tempo, ton (F13: pravila po jeziku) ───
    en = _je_engleski(tekst)
    R = _PRAVILA["en" if en else "hr"]
    low = tekst.lower()
    osnova = _bez_dijaloga(tekst) if en else tekst
    if len(osnova) < 200:
        osnova = tekst
    osnova = osnova.lower()

    proslo = len(re.findall(R["proslo"], osnova))
    sadasnje = len(re.findall(R["sadasnje"], osnova))
    vrijeme = (
        "prošlo"
        if proslo > sadasnje * 1.5
        else ("sadašnje" if sadasnje > proslo * 1.5 else "miješano")
    )

    prvo_lice = len(re.findall(R["prvo"], osnova))
    trece_lice = len(re.findall(R["trece"], osnova))
    lice = (
        "prvo"
        if prvo_lice > trece_lice * 1.5
        else ("treće" if trece_lice > prvo_lice * 1.5 else "miješano")
    )

    unutarnji = len(re.findall(R["unutarnji"], low))
    ima_unutarnji = unutarnji > len(recenice) * 0.1

    akcioni_glagoli = len(re.findall(R["akcija"], low))
    brz_tempo = (kratke > len(recenice) * 0.4) or (
        akcioni_glagoli > len(recenice) * 0.05
    )

    tamni_markeri = len(re.findall(R["tamni"], low))
    svijetli_markeri = len(re.findall(R["svijetli"], low))
    if tamni_markeri > svijetli_markeri * 2:
        ton = "mračan"
    elif svijetli_markeri > tamni_markeri * 2:
        ton = "vedar"
    else:
        ton = "neutralan"

    # ─── 8. Stil rečenica ───
    if median_rijeci < 12:
        stil = "kratke, sjeckave rečenice"
    elif median_rijeci < 20:
        stil = "srednje duge, tečne rečenice"
    else:
        stil = "duge, opisne rečenice"

    return {
        "prosjek_rijeci": round(prosjek_rijeci, 1),
        "median_rijeci": median_rijeci,
        "kratke_pct": round(100 * kratke / len(recenice), 1),
        "duge_pct": round(100 * duge / len(recenice), 1),
        "omjer_dijaloga": round(omjer_dijaloga, 2),
        "vrijeme": vrijeme,
        "lice": lice,
        "ima_unutarnji": ima_unutarnji,
        "brz_tempo": brz_tempo,
        "ton": ton,
        "stil": stil,
        "ukupno_recenica": len(recenice),
    }


def napravi_prompt(profil: dict) -> str:
    """Pretvori profil u dinamički prompt za PREVODILAC."""
    if not profil:
        return ""

    upute = []
    upute.append(
        f"STIL AUTORA: {profil['stil']} (prosjek {profil['prosjek_rijeci']} riječi/rečenici)."
    )

    if profil["omjer_dijaloga"] > 0.3:
        upute.append(
            f"DIJALOG DOMINIRA ({int(profil['omjer_dijaloga'] * 100)}% rečenica). "
            "Pazi na prirodnost govora, koristi crticu — za dijalog."
        )
    elif profil["omjer_dijaloga"] < 0.1:
        upute.append("NARACIJA DOMINIRA. Fokus na opisima i unutarnjem doživljaju.")

    if profil["vrijeme"] == "prošlo":
        upute.append("VRIJEME: prošlo (npr. 'rekao je', 'otišao je').")
    elif profil["vrijeme"] == "sadašnje":
        upute.append("VRIJEME: sadašnje (npr. 'kaže', 'ide'). Sačuvaj prezent.")

    if profil["lice"] == "prvo":
        upute.append("PRVO LICE (ja). Sačuvaj perspektivu.")
    elif profil["lice"] == "treće":
        upute.append("TREĆE LICE (on/ona). Sačuvaj perspektivu.")

    if profil["ima_unutarnji"]:
        upute.append("UNUTARNJI MONOLOG je prisutan. Sačuvaj introspekciju.")

    if profil["brz_tempo"]:
        upute.append("TEMPO: brz. Kratke rečenice, akcioni glagoli.")
    else:
        upute.append("TEMPO: sporiji. Dozvoli opisima da dišu.")

    if profil["ton"] == "mračan":
        upute.append("TON: mračan, brutalan. Ne ublažavaj.")
    elif profil["ton"] == "vedar":
        upute.append("TON: vedar, topao.")
    else:
        upute.append("TON: neutralan, književni.")

    return "\n".join(upute)


def analiziraj_knjigu(epub_path: str, max_znakova: int = 30000) -> dict:
    """Zbirke (vise autora) nemaju jedan autorski glas: vraca {"greska": ...}, pozivatelji preskacu profil."""
    try:
        from core.zbirka import je_zbirka
        zb, razlog = je_zbirka(epub_path)
    except Exception as e:
        print("[autor-analiza] provjera zbirke nije uspjela:", repr(e))
        zb, razlog = False, ""
    if zb:
        return {"greska": "zbirka: " + razlog}
    return _analiziraj_knjigu_orig(epub_path, max_znakova)


def _analiziraj_knjigu_orig(epub_path: str, max_znakova: int = 30000) -> dict:
    """
    Analizira stil iz EPUB-a.
    Uzima prvih max_znakova iz prvih 5 poglavlja.
    """
    import zipfile

    from bs4 import BeautifulSoup

    try:
        with zipfile.ZipFile(epub_path) as z:
            html_names = _html_imena(z.namelist())
            tekst = ""
            for name in html_names:
                try:
                    html = z.read(name).decode("utf-8", errors="replace")
                except Exception:
                    continue
                soup = BeautifulSoup(html, "html.parser")
                body = soup.find("body")
                if body:
                    tekst += body.get_text(" ", strip=True) + " "
                if len(tekst) > max_znakova:
                    break
    except Exception as e:
        return {"greska": str(e)}

    return analiziraj_tekst(tekst[:max_znakova])


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Koristenje: python3 -m core.autor_analiza <knjiga.epub>")
        sys.exit(1)
    profil = analiziraj_knjigu(sys.argv[1])
    print(json.dumps(profil, indent=2, ensure_ascii=False))
    print()
    print("=" * 60)
    print("DINAMIČKI PROMPT:")
    print("=" * 60)
    print(napravi_prompt(profil))
