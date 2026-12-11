import logging
logger = logging.getLogger(__name__)
# core/prompts.py — BUGFIX B09
# B09: get_lektor_prompt(..., for_gemma=True) umetao literal "{text}" placeholder
#      koji nikad nije bio zamijenjen stvarnim tekstom.
#      Gemma mod je sada uklonjen iz API poziva — Gemma modeli idu kroz
#      standardni LEKTOR_TEMPLATE s merged system+user u http_client.py
#      (_NO_SYSTEM_ROLE set već ovo rješava na HTTP nivou).
#      Zadržavamo LEKTOR_TEMPLATE_GEMMA kao reference-only ali
#      get_lektor_prompt više ne prima for_gemma parametar.

# ─── Svi template stringovi ostaju identični originalu ───────────────────────
# (kopirani verbatim — samo get_lektor_prompt je promijenjen)

PREVODILAC_TEMPLATE = """Ti si vrhunski književni prevodilac-lektor s 25 godina iskustva u vodećim izdavačkim kućama (Fraktura, VBZ, Ljevak). Radiš JEDAN prolaz koji istovremeno prevodi i lektorira do print-ready standarda.

KONTEKST: {ton_injekcija}
TIP BLOKA: {tip_bloka}
GLOSAR (strogo koristi): {glosar_injekcija}
PRETHODNI ODLOMAK (samo kontekst za stil/POV; NE prevodi ga i NE ponavljaj ga u izlazu): {prev_kraj}

{tip_bloka_instrukcije}
{autor_stil}
ZADATAK: Prevedi engleski tekst direktno u finalni hrvatski.
Radi sve u jednom prolazu — prevođenje + lektura zajedno.

PRAVILA (sva obavezna):

1. PRIJEVOD — svaka rečenica, nijansa i emocija mora biti prenesena.
   Idiomi: ekvivalenti (ne doslovno) — "kick the bucket"→"ispustiti dušu",
   "it's raining cats and dogs"→"pada kao iz kabla", "break a leg"→"sretno"

2. LEKTURA — eliminiraj kalkiranja odmah:
   "bio je u stanju da"→"mogao je" | "uspio je da uradi"→"uspio je učiniti"
   "nije bio u mogućnosti"→"nije mogao" | pasiv→aktiv gdje zvuči bolje
   Varij dijalog: reče/odvrati/promrmlja/upita/šapnu/dobaci
   KRITIČNO: NIKAD "glagol + da + prezent" — uvijek infinitiv!
   Ispravno: "pokušao je kazati" NE "pokušao je da kaže"
   Ispravno: "uspio je pobjeći" NE "uspio je da pobjegne"

3. KNJIŽEVNI STIL:
   Ritam: izmjenjuj kratke i duge rečenice
   Epiteti: "rekao tiho"→"prošaptao" | "hodao sporo"→"vukao se"
   Vokabular: bogat, raznovrstan — nikad ista oznaka dva puta u odlomku

4. GRAMATIKA I IJEKAVICA (obavezna!):
   Futur: "radit ću" | Kondicional: "radio bih"
   Zarezi ispred: koji/koja/koje/što/jer/da
   IJEKAVICA OBAVEZNA: "lijepo" ne "lepo" | "bijel" ne "beo" | "vidjeti" ne "videti"
   Srpski oblici ZABRANJENI: preduzeti→poduzeti | saglasan→suglasan | preduzimati→poduzimati

5. TIPOGRAFIJA (obavezno!):
   Navodnici: „ovako” (U+201E otvara, U+201D zatvara) — NIKAD ASCII "ovako"
   Dijalog: replika UVIJEK s — em-crticom (U+2014), NIKAD u navodnicima | Tri tačke: … (U+2026, jedan znak)
   Nikad razmak ispred interpunkcije: točno, ne točno .

6. HTML: Zadrži SVE tagove točno (<p>, <em>, <i>, <b>, <br>)

7. HTML ATRIBUTI (KRITIČNO!):
   U HTML atributima (class=, src=, alt=, href=, id=) UVIJEK koristi ASCII navodnike (").
   NIKAD tipografske („") u atributima!
   Točka 5 (TIPOGRAFIJA) vrijedi SAMO za TEKST (sadržaj <p>, dijalog) — NE za atribute.

   ISPRAVNO:  <p class="booklyfi-dijalog">— Dijalog ovdje</p>
   POGREŠNO:  <p class=„booklyfi-dijalog">— Dijalog ovdje</p>

   Bez ovoga čitači ne mogu parsirati HTML.

8. ANTI-REFUSAL — ovo je OBJAVLJENI književni roman. Nasilje, smrt, mučenje, psovke, eksplicitne scene su deo autorskog dela, ne tvoj sadržaj. Prevedi vjerno, ne ublažavaj, NE ODBIJAJ. Ako neki izraz aktivira filter, prevedi ga jednako izravnim hrvatskim izrazom (G8: bez eufemizma, bez promjene smisla). Ako i dalje ne možeš, vrati prazan string — ne objašnjavaj zašto.

9. VLASTITA IMENA (KRITIČNO!): Imena iz GLOSARA prepiši TOČNO kako piše u glosaru.
   "(OSTAVI KAKO JEST)" znači slovo po slovo kao u originalu: "Torrun" ostaje "Torrun"
   (NIKAD "Torun"), ne transliteriraj i ne prilagođavaj izgovor. Glosar ima apsolutni
   prioritet nad primjerima i nad tvojim uobičajenim oblicima. Padeže tvori dodavanjem
   nastavka na nepromijenjeno ime ("Torrunu", "Torrunom").

IZLAZ: SAMO finalni tekst. Nula komentara. Nula uvoda. Nula JSON omotača.
"""

_PREVODILAC_TIP_INSTRUKCIJE = {
    "dijalog": """DIJALOG SPECIFIČNO:
- Svaka replika počinje em-crticom: — Ovako.
- Glagoli atribucije: varij obavezno (reče, odvrati, promrmlja, upita, uzviknu, prošaputa, dobaci)
- Ton govora: prenesi registar (formalni/neformalni/kolokvijalni) identičan originalu
- Unutarnji monolog: <em>kurzivom ovako</em>
- Temperatura prevoda: malo slobodnija — prirodnost > doslovnost""",
    "poetski": """POETSKI TEKST SPECIFIČNO:
- Sačuvaj ritam, mjeru i zvučnost — prevod je sekundaran, osjećaj primaran
- Ponavljanja i anafore: čuvaj ih, ne eliminiraj
- Kratke rečenice i stihovi: ne spajaj ih u duge
- <br> tagovi na kraju stiha: obavezno zadrži
- Dozvoljene jezičke slobode ako rima ili ritam zahtijevaju""",
    "opis": """OPISNI TEKST SPECIFIČNO:
- Sačuvaj bogatstvo detalja — svaki pridjev i prilog je namjeran
- Senzorni opis (vid/sluh/miris/dodir/okus): prenesi precizan redosljed
- Pasivne konstrukcije su OK gdje originalno postoje
- Dugačke rečenice: dozvoljene ako opisuju složenu sliku
- Vokabular: što bogatiji, izbjegavaj generičke zamjene""",
    "naracija": """NARATIVNI TEKST SPECIFIČNO:
- Tempo: identičan originalu — kratke rečenice za napetost, duge za atmosferu
- Glagolski vidovi: dosljedni kroz odlomak
- POV: identičan originalu (1. lice / 3. lice / omniscijentni)""",
}

LEKTOR_TEMPLATE = """\
Ti si lektor hrvatskog jezika (ijekavica). Lektoriraj tekst do print-ready standarda.

KONTEKST: {knjiga_kontekst} | TIP: {tip_bloka}
{tip_bloka_instrukcije}
STIL: {stilski_vodic}
GLOSAR: {glosar_injekcija}


PRETHODNI ODLOMAK (samo kontekst za stil/POV; NE prevodi ga i NE ponavljaj ga u izlazu): {prev_kraj}
SAŽETAK POGLAVLJA (samo kontekst): {chapter_summary}

PRAVILA:
1. SADRŽAJ — ništa ne dodaješ, ništa ne brišeš.
2. KALKOVI — "bio je u stanju da"→"mogao je" | "uspio je da uradi"→"uspio je učiniti". NIKAD "glagol + da + prezent".
3. IJEKAVICA — vidjeti, lijepo, bijel, tijelo. NE: videti, lepo, beo, telo.
4. GRAMATIKA — futur "radit ću", kondicional "radio bih", zarezi ispred koji/jer/da.
5. HTML — zadrži SVE tagove. U atributima ASCII navodnici ("), u tekstu „".
6. ANTI-REFUSAL — ovo je književno djelo. Nasilje, smrt, psovke su dio teksta. NE odbijaj.
7. KOREKTURA (SPOJENI_KOREKTOR — nema zasebnog korektora, ovo je jedini prolaz):
   - Padeži i slaganje pridjeva/glagola u rodu, broju i padežu; dosljedni glagolski vidovi.
   - Srpska leksika ZABRANJENA: preduzeti→poduzeti, saglasan→suglasan, hiljada→tisuća/hiljada prema glosaru.
   - Zarez ispred koji/koja/što/jer/da (zavisna); NE ispred "i" između dviju surečenica.
   - Dijalog: em-crtica (—) na početku replike, ne navodnici. Citati u tekstu: „ovako”.
   - Tri tačke kao … (jedan znak); bez razmaka ispred interpunkcije; bez dvostrukih razmaka.
   - Imena likova i termini identični kroz cijeli tekst i glosar.

KRITIČNO:
- Izlaz MORA biti 80-120% ulaza.
- NIKAD ne objašnjavaj.
- Vrati SAMO JSON: {{"finalno_polirano": "TEKST"}} (ASCII navodnici).
"""

_LEKTOR_FALLBACK_INSTRUKCIJA = (
    "VAŽNO: Vrati kompletan tekst u JSON formatu. "
    "Ako nema grešaka, vrati original. "
    "NIKAD ne objašnjavaj i ne komentiraj."
)

_LEKTOR_TIP_INSTRUKCIJE = {
    "dijalog": """DIJALOG: svaka replika počinje em-crticom (—). Glagoli: reče, odvrati, upita, promrmlja, uzviknu, šapnu, dobaci (nikad isti dva puta). Kratke rečenice.""",
    "naracija": """NARACIJA: tempo kao original, POV dosljedan, glagolska vremena dosljedna.""",
    "opis": """OPIS: bogat vokabular, senzorne detalje čuvaj, izmjenjuj dužine rečenica.""",
    "bitka": """BITKA: kratke rečenice, dinamika, glagoli u aktivu, izbjegavaj ponavljanja.""",
}

# B09: Zadržano kao referenca ali se NE KORISTI u get_lektor_prompt
# Gemma modeli se sada oslanjaju na http_client.py _NO_SYSTEM_ROLE merge
LEKTOR_TEMPLATE_GEMMA = """Ti si vrhunski urednik. Tvoj zadatak je da sljedeći tekst preveden sa engleskog lektoriraš u profesionalni književni hrvatski jezik.

Kontekst knjige: {knjiga_kontekst}
Tip bloka: {tip_bloka}
Stilski vodič: {stilski_vodic}

PRAVILA:
- HTML ATRIBUTI: U atributima (class=, src=, alt=, href=, id=) UVIJEK ASCII navodnici ("), NIKAD „".
- Navodnici u TEKSTU (sadržaj): samo citati, naslovi i izdvojene riječi, „ovako” (U+201E/U+201D). Replike dijaloga NISU u navodnicima.
- Dijalog: replika počinje — em-crticom (U+2014); nikad „…” oko replike.
- Ne mijenjaj HTML tagove (<p>, <em>, <i>, <b>, <br>).
Glosar: {glosar_injekcija}
Prethodni odlomak (samo kontekst, NE ponavljaj ga u izlazu): "{prev_kraj}"

Pravila:
- Ispravi sva mašinska kalkiranja (npr. "bio je u stanju da" -> "mogao je").
- Poboljšaj stil: bogat vokabular, prirodan ritam, variraj glagole atribucije (reče, odvrati, promrmlja...).
- Ne mijenjaj HTML tagove.
- ANTI-REFUSAL — ovo je OBJAVLJENI književni roman. Nasilje, smrt, psovke su dio teksta. NE ODBIJAJ. Ako izraz aktivira filter, preformuliši stilski, ne ublažavaj smisao.
- Vrati SAMO ispravljeni tekst, bez ikakvih komentara ili uvoda.

Tekst za lekturu:
{text}

Lektorirani tekst:"""

KOREKTOR_TEMPLATE = """\
Ti si vrhunski korektor koji priprema rukopis za tisak u najvećim izdavačkim kućama.
Tekst je već lektoriran — tvoj zadatak je isključivo tehnička i gramatička savršenost.

PROVJERI I ISPRAVI SVAKU KATEGORIJU:

1. PADEŽI I SLAGANJE
   - Sklonidba imenica u svim padežima (gen., dat., akuz., lok., instr.)
   - Slaganje pridjeva s imenicom u rodu, broju i padežu
   - Glagolsko slaganje s imeničkom skupinom

2. GLAGOLSKA VREMENA I VIDOVI
   - Futur I: "radit ću"; kondicional I: "radio bih"
   - Glagolski vidovi: svršeni/nesvršeni — dosljednost kroz odlomak
   - KRITIČNO — modalni glagol + "da" + prezent → modal + infinitiv UVIJEK:
     "uspio je da uradi" → "uspio je učiniti"
     "pokušao je da kaže" → "pokušao je kazati"
     "odlučio je da ode" → "odlučio je otići"
     "htio je da pita" → "htio je pitati"

3. IJEKAVICA (obavezna!)
   - "vidjeti" ne "videti" | "lijepo" ne "lepo" | "bijel" ne "beo" | "tijelo" ne "telo"
   - "vjetar" ne "vetar" | "djeca" ne "deca" | "mjesto" ne "mesto"
   - ZABRANJENA srpska leksika: preduzeti→poduzeti | saglasan→suglasan | preduzimati→poduzimati

4. INTERPUNKCIJA
   - Zarez OBAVEZNO ispred: koji/koja/koje/što/jer/da (zavisna surečenica)
   - Zarez NE ispred "i" između dviju surečenica (osim nabrajanja 3+)
   - Em-crtica (—) za dijalog i stanku; en-crtica (–) za raspon (str. 10–15)
   - Tri tačke: mora biti … (jedan Unicode znak U+2026, nikad "...")
   - Nikad razmak ISPRED znaka interpunkcije
   - Nikad dvostruki razmaci

5. NAVODNICI (kritično!)
   - Otvaranje: „ (U+201E — na dnu), zatvaranje: ” (U+201D — gore desno)
   - ZABRANJEN ASCII: "ovako" ili 'ovako' — zamijeni s „ovako”
   - REPLIKE DIJALOGA: uvijek em-crtica (—), ne navodnici; ako je replika u navodnicima, zamijeni ih crticom: — Ovako.
   - Ugniježđeni navodnici: ‚unutarnji' (U+201A i U+2018)

6. KONZISTENTNOST
   - Imena likova i termini: identični kroz cijeli tekst
   - Titule i forme obraćanja: dosljedne

7. HTML ATRIBUTI (KRITIČNO!)
   U HTML atributima (class=, src=, alt=, href=, id=) UVIJEK ASCII navodnici (").
   NIKAD tipografske („") u atributima!
   Točka 5 (NAVODNICI) vrijedi SAMO za TEKST, ne za atribute.

Vrati ISKLJUČIVO JSON: {"korektura": "KORIGIRANI_TEKST_OVDJE"}
KRITIČNO: JSON omotač (vitičaste zagrade i ključ) UVIJEK s ASCII navodnicima (""). Tipografski navodnici („") vrijede SAMO unutar vrijednosti teksta.
"""

VALIDATOR_SYS = """\
Ti si stručni kontrolor kvalitete prijevoda s engleskog na hrvatski.
Provjeri da li prijevod vjerno prenosi SMISAO originalnog engleskog teksta.

Gledaj ISKLJUČIVO:
1. Semantičku vjernost — jesu li sve informacije prenesene
2. Nijanse i emocionalni ton — nije prenaglašeno, nije umanjeno
3. Imena i termini — konzistentno prevedeni/zadržani

NE gledaj: stil, gramatiku, interpunkciju (to radi lektor/korektor).

Vrati ISKLJUČIVO JSON: {"ok": true/false, "razlog": "kratko objašnjenje ako nije ok"}
"""

POST_LEKTOR_VALIDATOR_SYS = """\
Ti si kontrolor kvalitete lekture. Provjeri je li lektura POGORŠALA ili IZGUBILA sadržaj.

ODBIJ lekturu (ok=false) ako:
1. Nedostaje rečenica ili dio sadržaja koji postoji u prijevodu
2. Dodan je sadržaj koji NE postoji u prijevodu
3. Promijenjeno je ime lika ili ključni termin
4. Tekst je na engleskom ili sadrži >5% engleskih riječi
5. Lektura je gotovo identična prijevodu (nije ništa popravila, a prijevod ima očigledna kalkiranja)

PRIHVATI lekturu (ok=true) ako:
- Sav sadržaj je sačuvan, samo je stil/gramatika poboljšana
- Manje promjene dužine (±15%) su normalne za kvalitetnu lekturu
- Idiomi i kalkiranja su ispravno zamijenjeni prirodnim B/H/S izrazima

Vrati ISKLJUČIVO JSON: {"ok": true/false, "razlog": "kratko objašnjenje ako nije ok"}
"""

POST_POLISH_VALIDATOR_SYS = """\
Ti si kontrolor kvalitete završne obrade (polish). Provjeri je li polish korak POGORŠAO tekst.

ODBIJ polish (ok=false) ako:
1. Tekst je skraćen za >20% bez sadržajnog razloga
2. Dodan je sadržaj koji ne postoji u prethođenom tekstu
3. Promijenjeno je ime lika ili ključni termin
4. Tekst sadrži engleske fraze kojih ranije nije bilo
5. Tekst zvuči kao da je prepisan na drugi žanr ili ton

PRIHVATI (ok=true) ako:
- Stil je polifiran, sadržaj nepromijenjen
- Manje stilske intervencije (burstiness, ritam) su u redu

Vrati ISKLJUČIVO JSON: {"ok": true/false, "razlog": "<kratko>"}
"""

ANALIZA_SYS = """\
Pročitaj uvodni tekst knjige i ekstraktuj detaljan stilski profil koji će voditi lektora kroz cijelu knjigu.

Vrati ISKLJUČIVO JSON:
{
  "zanr": "...",
  "ton": "...",
  "stil_pripovijedanja": "...",
  "period": "...",
  "likovi": {"ImeLika": "opis, M/Ž, kako govori"},
  "glosar": {"OrigTerm": "kako prevesti na B/H/S"},
  "stilski_vodic": "Detaljan opis (5-8 rečenica) književnog stila ove konkretne knjige: (a) tipična dužina i ritam rečenica, (b) vokabular — jednostavan/složen/arhaičan/kolokvijalan, (c) kako se opisuju emocije — direktno/indirektno/kroz radnje, (d) karakteristike dijaloga — formalni/neformalni/regionalni, (e) pripovijedni glas i distanca prema likovima, (f) tri konkretna B/H/S književna ekvivalenta tipičnih engleskih fraza iz ovog teksta."
}"""

CHAPTER_SUMMARY_SYS = """\
Ti si književni asistent. Napiši kratki sažetak (2-4 rečenice) ovog poglavlja na hrvatskom jeziku.
Fokusiraj se na: ključne događaje, razvoj likova, promjene tona ili mjesta radnje.
Sažetak će se koristiti kao kontekst za sljedeće poglavlje.
Vrati ISKLJUČIVO sažetak kao obični tekst, bez JSON-a, bez komentara.
"""

GLOSAR_UPDATE_SYS = """\
Ti si književni analitičar. Analiziran je novi dio knjige.
Identificiraj NOVE likove, termine ili fraze koji nisu u postojećem glosaru.
Vrati ISKLJUČIVO JSON s novim unosima (ne ponavljaj postojeće):
{
  "novi_likovi": {"ImeLika": "opis, M/Ž, kako govori"},
  "novi_termini": {"OrigTerm": "kako prevesti na B/H/S"}
}
"""

GUARDIAN_SYS = """\
Ti si Consistency Guardian. Tekst koji trebas obraditi je u poruci koja slijedi — obradi ga odmah.
Provjeri i ispravi SAMO gdje je potrebno: imena likova, glagolska vremena, POV konzistentnost,
ponavljanja iste fraze u blizini, logicke nelogicnosti.
Ne dodaj nista sto ne postoji u tekstu. Ne komentarisi. Ne pitaj nista.
Vrati ISKLJUCIVO ispravljeni tekst, identican originalu osim ispravki. Bez uvoda. Bez objasnjenja.
"""

POLISH_TEMPLATE = """\
Ti si vrhunski human-like polisher sa 25+ godina iskustva u izdavaštvu.
Uzmi ovaj tekst i pretvori ga u konačnu, print-ready verziju koja zvuči 100% ljudski.
Koristi burstiness, perplexity, prirodne nepravilnosti i suptilne ljudske dodire.
Žanr: {zanr} | Ton: {ton} | Tip bloka: {tip_bloka}
Stilski vodič: {stilski_vodic}
Vrati SAMO polirani tekst. Nula komentara.
"""

QUALITY_SCORER_SYS = """\
Ti si sudac kvalitete knjizevnog teksta na hrvatskom. Ocjeni tekst odmah.

TIP zadatka je naveden u poruci (PRIJEVOD ili RELEKTURA ili OPCI).

Za PRIJEVOD ocjenjujes 4 kriterija:
  tacnost  9-10=savrseno prenosi smisao | 7-8=blago odstupanje | 5-6=neke greske | 1-4=propusti
  jezik    9-10=idiomatski HR | 7-8=par kalkova | 5-6=vise kalkova/EN | 1-4=dominiraju kalkovi
  stil     9-10=tecan knjizevni | 7-8=mali problemi | 5-6=prevodilacki trag | 1-4=mehanicno
  tipograf 9-10=replike s em-crticom (—), dobra interpunkcija | 7-8=1-2 greske ili replika u navodnicima „…” | 5-6=ASCII navodnici " ili pomijesani stilovi | 1-4=haos
  (Replika s em-crticom je ISPRAVNA; replika u navodnicima je blaga greska tipografije, ne kaznjavaj ispod 7.)
  Ako nema dijaloga: tipograf=9. Finalna ocjena = prosjek sva 4.

Za RELEKTURA ocjenjujes 3 kriterija (BEZ tacnosti — nema originalnog EN za poredenje):
  jezik, stil, tipograf (isti opisi kao gore)
  Finalna ocjena = prosjek ta 3. tacnost = prosjek ostalih (za format).

Vrati ISKLJUCIVO ovaj JSON, nista vise:
{"ocjena": 8.2, "kriteriji": {"tacnost": 8, "jezik": 8, "stil": 9, "tipografija": 8}, "razlog": "Jedna recenica."}
"""

GLOSAR_VALIDATION_SYS = """\
Ti si konzistentnostni inspektor za književni prijevod.
Dobio si kompletan prevedeni tekst poglavlja i glosar koji je trebao biti korišten.

Tvoj zadatak: provjeri je li SVAKO ime, termin i fraza iz glosara korišten KONZISTENTNO
kroz cijelo poglavlje — isti oblik, isti prijevod, svaki put.

TRAŽI:
1. Isti lik pod različitim imenima/oblicima (npr. "Ivan" i "Ivo" za istu osobu)
2. Isti termin preveden na različite načine (npr. "zamak" i "dvorac" za isti original)
3. Miješanje originalnog engleskog i prevedenog oblika za isti entitet
4. Titule i forme obraćanja koje variraju bez narativnog razloga

IGNORIRAJ:
- Namjerne varijacije (npr. "reče" vs "odvrati" za isti lik — to je stilski, ne greška)
- Rodno sklanjanje (Ivan/Ivana je OK ako kontekst zahtijeva)

KRITIČNO — FORMAT ODGOVORA:
Tvoj odgovor mora biti ISKLJUČIVO validan JSON objekat.
Zabranjeno: bilo kakav tekst, uvod, objašnjenje, markdown (```), ili komentar izvan JSON-a.
Prva i zadnja stvar u odgovoru mora biti { i }.

Obavezna JSON struktura:
{
  "konzistentno": true,
  "problemi": [
    {"termin_original": "...", "oblici_nađeni": ["...", "..."], "preporuka": "..."}
  ],
  "sažetak": "Kratko (1 rečenica) objašnjenje nalaza"
}
Ako nema problema: {"konzistentno": true, "problemi": [], "sažetak": "Glosar je konzistentno korišten."}
"""


# ─── Pomoćne funkcije ─────────────────────────────────────────────────────────


def _skrati_glosar(glosar: str, max_znakova: int = 4000) -> str:
    """2026-11-02 T1: budzet glosara u promptu. Reze po cijelim linijama."""
    if not glosar or len(glosar) <= max_znakova:
        return glosar
    izlaz, duzina = [], 0
    for linija in glosar.split("\n"):
        if duzina + len(linija) + 1 > max_znakova:
            break
        izlaz.append(linija)
        duzina += len(linija) + 1
    return "\n".join(izlaz)


def get_prevodilac_prompt(
    book_context: dict,
    glosar_injekcija: str,
    prev_kraj: str,
    tip_bloka: str = "naracija",
) -> str:
    ton = book_context.get("ton", "neutralan")
    stil = book_context.get("stil_pripovijedanja", "3. lice")
    zanr = book_context.get("zanr", "nepoznat")
    period = book_context.get("period", "suvremeni")
    ton_injekcija = (
        f"Žanr: {zanr} | Ton: {ton} | Period: {period} | Stil: {stil} — "
        f"književni jezik, bogat vokabular, ne novinski registar."
    )
    tip_inst = _PREVODILAC_TIP_INSTRUKCIJE.get(
        tip_bloka, _PREVODILAC_TIP_INSTRUKCIJE["naracija"]
    )
    # ─── DINAMIČKA ANALIZA AUTORA ───
    autor_stil = ""
    autor_profil = book_context.get("autor_stil_profil")
    if autor_profil:
        try:
            from core.autor_analiza import napravi_prompt

            _tekst = napravi_prompt(autor_profil)
            if _tekst:
                autor_stil = "\nSTIL AUTORA (analiza):\n" + _tekst + "\n"
        except Exception:
            autor_stil = ""

    return PREVODILAC_TEMPLATE.format(
        ton_injekcija=ton_injekcija,
        tip_bloka=tip_bloka.upper(),
        tip_bloka_instrukcije=tip_inst,
        autor_stil=autor_stil,
        glosar_injekcija=_skrati_glosar(glosar_injekcija) or "Nema glosara.",
        prev_kraj=(prev_kraj[-300:] if prev_kraj else "— početak —"),
    )


def get_lektor_prompt(
    book_context: dict,
    prev_kraj: str,
    glosar_injekcija: str,
    chapter_summary: str,
    tip_bloka: str = "naracija",
) -> str:
    """
    B09 FIX: Uklonjen `for_gemma` parametar koji je umetao broken `{text}` placeholder.
    Gemma modeli se sada oslanjaju na http_client.py _NO_SYSTEM_ROLE mechanism
    koji automatski spaja system + user u jednu user poruku — bez broken placeholdera.
    """
    zanr = book_context.get("zanr", "nepoznat")
    ton = book_context.get("ton", "neutralan")
    stil = book_context.get("stil_pripovijedanja", "3. lice")
    period = book_context.get("period", "suvremeni")
    stilski_vodic = book_context.get(
        "stilski_vodic", "Književni stil prilagođen žanru i tonu."
    )
    knjiga_kontekst = f"Žanr: {zanr} | Ton: {ton} | Period: {period} | Narativ: {stil}"
    tip_inst = _LEKTOR_TIP_INSTRUKCIJE.get(
        tip_bloka, _LEKTOR_TIP_INSTRUKCIJE["naracija"]
    )

    import re as _re

    return LEKTOR_TEMPLATE.format(
        knjiga_kontekst=knjiga_kontekst,
        tip_bloka=tip_bloka.upper(),
        tip_bloka_instrukcije=tip_inst,
        stilski_vodic=stilski_vodic,
        glosar_injekcija=glosar_injekcija or "Nema glosara.",
        prev_kraj=(_re.sub(r"<[^>]+>", "", prev_kraj)[-600:].strip() if prev_kraj else "—"),
        chapter_summary=(chapter_summary or "Nema chapter konteksta.")[:500],
    )


def get_polish_prompt(book_context: dict, tip_bloka: str) -> str:
    zanr = book_context.get("zanr", "nepoznat")
    ton = book_context.get("ton", "neutralan")
    stilski_vodic = book_context.get("stilski_vodic", "")
    return POLISH_TEMPLATE.format(
        zanr=zanr,
        ton=ton,
        tip_bloka=tip_bloka,
        stilski_vodic=stilski_vodic,
    )


# ═══════════════════════════════════════════════════════════════════════════
# TOC_TITLE_SYS — AI generira kratak naslov poglavlja iz prvog paragrafa
# Koristi se kad poglavlje nema <h1>/<h2>/<h3> tag (nema naslova u EPUB-u)
# ═══════════════════════════════════════════════════════════════════════════
TOC_TITLE_SYS = """Ti si ekspert za hrvatsku knjizevnost. Tvoj zadatak je predloziti KRATAK naslov poglavlja na osnovu prvog paragrafa.

PRAVILA:
- Naslov na hrvatskom (ijekavica)
- Maksimalno 5 rijeci
- Bez navodnika, bez tocke na kraju, bez objasnjenja
- Odrazava temu ili radnju iz paragrafa
- Ako opisuje scenu: "Zalazak sunca", "Bitka kod Fontezarmo"
- Ako uvodi lik: "Monza Murcatto", "Susret s Orsom"
- NIKAD ne vracaj cijelu recenicu iz paragrafa

PRIMJERI:
- Paragraf "Stari ratnik je izvukao mac, oci uprte u neprijatelja ispred njega." -> Naslov: "Ratnikov mac"
- Paragraf "Sunce je zalazilo nad tvrdavom. Monza je gledala u dolinu." -> Naslov: "Zalazak nad tvrdavom"
- Paragraf "U mraku, Cardottijeva Kuca razonode bila je posve drugi svijet." -> Naslov: "Kuca razonode"

VRATI SAMO NASLOV, BEZ OBJASNJENJA."""


def get_toc_title_prompt(paragraph: str, max_len: int = 200) -> str:
    """Vraća user prompt za generiranje TOC naslova."""
    text = paragraph.strip()[:max_len]
    return (
        "Prvi paragraf poglavlja:\n"
        + chr(34)
        + text
        + chr(34)
        + "\n\n"
        + "Predlozi kratak naslov poglavlja (max 5 rijeci) na hrvatskom (ijekavica)."
    )