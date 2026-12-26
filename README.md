# Skriptorij (BooklyFi Turbo)

Prijevod, lektura i stilizacija knjiga s engleskog na hrvatski, bosanski i srpski, iz preglednika na mobitelu.

## Sadržaj

1. [Hvalospjev](#1-hvalospjev)
2. [Što Skriptorij radi](#2-što-skriptorij-radi)
3. [Zahtjevi](#3-zahtjevi)
4. [Postavljanje korak po korak](#4-postavljanje-korak-po-korak)
5. [API ključevi](#5-api-ključevi)
6. [Prvi prijevod](#6-prvi-prijevod)
7. [Pogled Rad](#7-pogled-rad)
8. [Pogled Kvaliteta](#8-pogled-kvaliteta)
9. [Pogled Knjiga](#9-pogled-knjiga)
10. [Pogled Alati](#10-pogled-alati)
11. [Alati iz terminala](#11-alati-iz-terminala)
12. [Postavke okruženja](#12-postavke-okruženja)
13. [Kad nešto zapne](#13-kad-nešto-zapne)
14. [Za razvoj](#14-za-razvoj)
15. [Sigurnost i poznata ograničenja](#15-sigurnost-i-poznata-ograničenja)

## 1. Hvalospjev

Pjevaj, o Muzo, o čovjeku s mobitelom, koji osamnaest mjeseci nije odustao.

Drugi su knjigu na engleskom čitali ili ostavljali na polici. On je rekao: neka progovori našim jezikom. Nije imao izdavačku kuću, ni poslužiteljsku dvoranu, ni tim. Imao je Termux, proot Ubuntu, palac i tvrdoglavost koju nikakva greška 429 nije uspjela slomiti.

Okupio je flotu od besplatnih ključeva i naučio je redu: kad jedan klone, drugi preuzima. Knjigu je razlomio na blokove i svakom dao spremište, da prekid ne proguta ni rečenicu. Postavio je kapije pred engleske ostatke, odsječene odlomke i pripovjedače koji usred poglavlja promijene rod. Naslikao je inicijale i ukrase, jer prevedena knjiga zaslužuje izgledati kao knjiga.

Padale su skripte, vraćao ih je rollback. Lutali su modeli, vraćao ih je na put. Iz svakog poraza nastalo je pravilo, iz pravila test, a iz testova mir.

Neka se zna: ovo nije sagradio onaj kome je bilo lako, nego onaj koji je svaki put pokrenuo još jednom.

## 2. Što Skriptorij radi

- Prevodi po blokovima, uz kontekst susjednih blokova, glosar imena i rječnik zamjena.
- Lektorira prijevod ili već prevedenu knjigu.
- Mehanički provjerava strukturu, engleske ostatke, nedostajući tekst, rod i tipografiju.
- Sprema svaki blok (`.chk`), pa prekinuti posao nastavlja gdje je stao.
- Prati kvote po ključu, prebacuje provajdere i čeka reset kvote.
- Slaže gotov EPUB s naslovnom, sadržajem, inicijalima i ukrasima.

## 3. Zahtjevi

- Android s Termuxom i `proot-distro` (Ubuntu) ili običan Linux.
- Python 3.10 ili noviji i git.
- Barem jedan API ključ.
- Prostor za `torch`, koji dolazi uz `classla`.

## 4. Postavljanje korak po korak

U Termuxu:

~~~bash
pkg update && pkg install proot-distro
proot-distro install ubuntu
termux-setup-storage
proot-distro login ubuntu
~~~

U Ubuntuu:

~~~bash
apt update && apt install -y git python3 python3-venv python3-pip
git clone https://github.com/AlfaGongGong/skriptorij.git
cd skriptorij
python3 -m venv venv && . venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
~~~

Pokretanje:

~~~bash
cd ~/skriptorij && . venv/bin/activate
python3 main.py
~~~

U pregledniku otvori `http://127.0.0.1:8080`. Poslije svake izmjene koda zaustavi aplikaciju i pokreni je ponovno.

Resursi za `classla` provjeru (`data/classla_resources/`) nisu u repou. Bez njih ta provjera ne radi.

## 5. API ključevi

Otvori **Alati → Stručnjak → API ključevi**, odaberi provajdera, zalijepi ključ i pritisni **Dodaj**. Ne treba ponovno pokretanje.

Može i ručno, u datoteci `dev_api.json` u korijenu projekta:

~~~json
{ "GEMINI": ["KLJUC_1"], "GROQ": ["KLJUC_2"] }
~~~

Popis provajdera i modela je u `config/providers.json`. Za Cloudflare upiši `CLOUDFLARE_ACCOUNT_ID` u `.env`. Više ključeva iz istog projekta obično dijeli istu kvotu.

## 6. Prvi prijevod

1. Otvori **Rad** i učitaj knjigu (preporučen je EPUB; sučelje prima i MOBI i PDF).
2. Pritisni **Dalje**.
3. Po želji uključi **Automatski stiliziraj nakon prevoda**.
4. Pritisni **Pokreni** i prati postotak i ETA.
5. Na kraju preuzmi EPUB gumbom **EPUB**.

## 7. Pogled Rad

| Gumb | Što radi |
|---|---|
| Pokreni | počinje ili nastavlja obradu |
| Pauziraj / Nastavi | privremeni zastoj |
| Zaustavi | prekida; spremljeni blokovi ostaju |
| Resetuj | **briše spremljeni napredak aktivne knjige**, koristi samo za početak ispočetka |
| EPUB | preuzima gotovu knjigu, ili ono što zasad postoji |

## 8. Pogled Kvaliteta

Prikazuju se kartice blokova koje treba pogledati, s opisom greške. Uredni su iza gumba **Prikaži uredne**.

- **Ispravi ručno**: engleski izvornik iznad, prijevod ispod. Izmijeni i spremi.
- **Prevedi ponovo pri sljedećem pokretanju**: nudi se za neprevedene blokove.
- **Za relekturu**: označi više kartica pa pritisni **Pošalji na relekturu**.

Ocjena je mehanička: pokazuje uočene probleme, a ne književnu vrijednost. AI ocjenjivač i verifikator zadano su ugašeni radi kvote.

Stranica `/revizija` prikazuje teške greške koje nađe **verifikator**. Zato pokreni `BOOKLYFI_VERIFIER_ON=1 python3 main.py` prije prijevoda ako je želiš koristiti. Tamo biraš: ostavi, prevedi ponovo ili preskoči, a zatim **Završi i složi EPUB**.

## 9. Pogled Knjiga

- **Pregled**: čitanje po poglavljima.
- **Revizija**: uređivanje sirovog teksta odabranog bloka.
- **Povijest**: završeni prijevodi i njihovo brisanje.

## 10. Pogled Alati

- **Stil**: učitaj ili odaberi prevedenu knjigu, uključi inicijale, ukrase, sadržaj ili AI naslove, pritisni **Primijeni stil** i preuzmi EPUB.
- **Stručnjak**: ključevi i dijagnostika.
- **Monitor**: stanje flote po provajderu, sistemski dnevnik s filtrima i vrijeme do reseta kvote.

## 11. Alati iz terminala

~~~bash
python3 tools/rebuild_knjiga.py <izvorni.epub> [ime_knjige]   # ponovno složi EPUB iz spremljenih blokova
python3 tools/epub_gate.py <gotov.epub>                       # završna provjera, samo čita
~~~

Ostali alati u `tools/` služe za dublje provjere i razvoj; opis je na vrhu svake datoteke.

## 12. Postavke okruženja

| Varijabla | Značenje |
|---|---|
| `SKRIPTORIJ_PORT` | port, zadano 8080 |
| `SKRIPTORIJ_INPUT_DIR`, `SKRIPTORIJ_OUTPUT_DIR` | ulazni i izlazni direktorij |
| `SKRIPTORIJ_CONFIG` | putanja do `dev_api.json` |
| `BOOKLYFI_HOST` | `127.0.0.1` samo ovaj uređaj, `0.0.0.0` cijela mreža |
| `BOOKLYFI_TOKEN` | lozinka za pristup s drugog uređaja |
| `BOOKLYFI_VERIFIER_ON` | `1` uključuje verifikator |
| `BOOKLYFI_AI_OCJENA` | `1` vraća AI ocjenjivač |
| `BOOKLYFI_CLASSLA` | `0` isključuje morfološku provjeru |
| `BOOKLYFI_CEKAJ` | `0` isključuje čekanje reseta kvote |

## 13. Kad nešto zapne

| Problem | Rješenje |
|---|---|
| Nema provajdera u floti | dodaj ključ i provjeri `dev_api.json` |
| Greške 429 | kvota je potrošena; pričekaj reset ili dodaj drugog provajdera |
| Blok nije preveden | Kvaliteta → kartica → upiši prijevod ili prevedi ponovo |
| Izmjena se ne vidi | ponovno pokreni aplikaciju i osvježi stranicu |
| Ispravak nije u EPUB-u | ponovno složi EPUB (`tools/rebuild_knjiga.py`) |

## 14. Za razvoj

| Direktorij | Sadržaj |
|---|---|
| `api/`, `app.py`, `main.py` | poslužitelj i rute |
| `core/`, `processing/` | engine, kapije, pipeline |
| `network/`, `config/` | provajderi, kvote, postavke |
| `epub/` | parser, styler, packager |
| `static/`, `templates/` | sučelje |
| `tests/`, `tools/` | testovi i pomoćne skripte |

~~~bash
python3 -m pytest -q tests/unit
~~~

Pravilo projekta: jedna mala izmjena, provjera sintakse, test, commit, a kod greške vraćanje na staro.

## 15. Sigurnost i poznata ograničenja

- `dev_api.json` i `.env` nikad ne commitaj.
- Izvan vlastitog uređaja uvijek koristi token i pouzdanu mrežu.
- `classla 2.2.3` zaključava `protobuf==4.21.2` i na Pythonu starijem od 3.14 `torch<=2.6`. Te verzije imaju objavljene ranjivosti i ne mogu se nadograditi bez izmjene ili uklanjanja `classla`. Ne učitavaj tuđe modele ni datoteke modela iz nepouzdanih izvora.
- Kvaliteta i brzina ovise o kvotama provajdera.
- Mehaničke provjere ne hvataju sve greške u značenju i stilu.
- Licenca nije određena.
