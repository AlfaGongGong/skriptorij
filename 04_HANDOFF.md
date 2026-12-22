# HANDOFF — stanje na dan 2026-12-14 13:59 (HEAD a8ad336)

## Gdje sam stao
2026-12-21 13:48 (HEAD 38a047c): OPISI ZA OSTATAK SREDNJIH izvadjeni u DIJAGNOZA.txt (14 od 14), kod nije mijenjan. Raniji pokusaj (DIO 1/2 FAILED 13:43): u ispisu testa nema zavrsne linije, popis palih isti kao prije (7 failed, 9 errors); istek vremena NEPOTVRDJENO. STANJE: sljedeci Ostatak srednjih (1. dio).
2026-12-21 13:46 (HEAD 38a047c): OPISI ZA OSTATAK SREDNJIH izvadjeni u DIJAGNOZA.txt (14 od 14), kod nije mijenjan. Raniji pokusaj (DIO 1/2 FAILED 13:43): u ispisu testa nema zavrsne linije, popis palih isti kao prije (7 failed, 9 errors); istek vremena NEPOTVRDJENO. STANJE: sljedeci Ostatak srednjih (1. dio).
Testovi ubrzani, stanje plana usklađeno. Popravak neprevedenih blokova u knjizi 2 je otkazan po nalogu korisnika.

## Sljedeći korak
A12 Pregled stilizatora EPUB-a, prvi dio (po 06_AUDIT_PLAN.md)

## Otvoreno
- TEST_PAD: preostali pali testovi. Cijeli paket traje 232 s. Pali testovi:
  - tests/golden/test_styler.py::test_styler_output_has_nav_in_spine
  - tests/golden/test_styler.py::test_styler_output_is_valid_epub
  - tests/golden/test_styler.py::test_styler_run_on_mini_epub
  - tests/test_m18_mjerac.py::test_spojeno_u_run_i_workers
  - tests/unit/test_f08_odlomci.py::test_korektor_se_preskace_za_auto_hr
  - tests/unit/test_l62_main.py::test_pid_je_nasa_razlikuje_procese
  - tests/unit/test_l62_main.py::test_tudi_pid_se_ne_gasi
- Neki test pokusava stvarni poziv Geminiju (koji: nepotvrdeno).

## LEDGER - AUDIT DRUGE POLOVICE (HEAD f2f8151, 2026-12-04)
Ovaj ledger ima prednost; stariji redci "[ ]" iznad njega se ne izvršavaju dok se ne prijave. Prvi "[ ]" je sljedeći run. Označavanje: korak_gotov <šifra> (sekcija 5).

IMPERATIV v12 (korisnik, 2026-11-12 04:49; PRENOSI SE U SVAKI HANDOFF): NE MORAŠ SE USTEZATI TRAŽITI ŠTA GOD OD KODA, DOBIĆEŠ. ALI GLEDAJ DA JE U ŠTO MANJE PROLAZA: PLANIRAJ UNAPRIJED, UZIMAJ VEĆE DIJELOVE KODA (CIJELE FUNKCIJE I FAJLOVE) ČAK I AKO NE TREBAJU.

NALAZI (provjereno): zatvoreni R-id postoje samo do R11c; od R12 nastavak. Zamke za C01b: api/__init__.py:16, app.py ~2277-2330 (P2.3), tests/integration/test_api_routes.py:108,144, static/js/main.js:884 (/api/fleet).

FAZA 0 - čišćenje prije audita (da se ne čita mrtvi kod)
- [x] C01a (HEAD f86d5ae) Arhiviranje tri fajla koje nitko ne uvozi | stil_ai.py (1784 linije), epub/styler_ai.py, core/kalkovi_retro_scan.py u archive/ po uzoru na N02; izuzetak u tests/unit/test_g18_putanje.py:6 | 1 chat
- [x] C01b (HEAD 5a62b3a) Mrtvi blueprinti i mrtve rute | api/routes books, control, export, fleet, keys + 18 ruta u processing.py; prvo dijagnostika preko app.url_map (što app stvarno poslužuje i iz kojeg fajla), pa arhiviraj samo ono što nijedna ruta, test ni JS ne treba | 1-2 chata (DIO 1/2, 2/2)
- [x] C02 (HEAD 9c18a09) Uklonjeni TTS filter i zamjena imena | name_replacer.py i tts.py arhivirani

FAZA 1 - audit ostatka (samo čitanje; red slijedi lanac: završni EPUB, upravljanje procesom, konfiguracija)
- [ ] A12 Pregled stilizatora EPUB-a, prvi dio | epub/styler.py 1-1400
- [ ] A13 Pregled stilizatora EPUB-a, drugi dio | epub/styler.py 1400-kraj (~1685)
- [ ] A14 Pregled slaganja i čitanja EPUB-a | epub/packager.py + parser.py + normalizer.py (~1945)
- [ ] A15a Pregled pomocnih EPUB fajlova | epub/manager.py + ocisti.py + styling.py (~360; name_replacer arhiviran)
- [ ] A15b Pregled PDF ulaza i naknadne obrade | epub/pdf_ulaz.py + processing/retro.py (~1215)
- [ ] A16 Pregled aplikacije, prvi dio | app.py 1-1200
- [ ] A17 Pregled aplikacije, drugi dio i pokretanja | app.py 1200-kraj + main.py (~1636)
- [ ] A18a Pregled ruta za obradu | api/routes/processing.py (~1700, manje nakon C01b)
- [ ] A18b Pregled ostalih ruta | api/routes/qualities.py, monitor.py, __init__, api/file_browser.py, api/middleware
- [ ] A18c Pregled konfiguracije | config/ (tts.py arhiviran)
- [ ] A18d Pregled pomoćnih alata i pokretanja | utils/ + run.py (~1673)
- [ ] A20 Što je mrtvo i što test ne pokriva | tools/ + tests/ (samo alati: vulture, graf uvoza, pytest --cov; iskoristi rezultate DIO 0 iz TASKS)
- [ ] A21 Sinteza | samo iz TASKS_najnoviji.md (šalje se u chat), bez čitanja koda: poredani popis, ocjena zrelosti 1-5 po modulu, prijedlozi poboljšanja s veličinom

FAZA 2 - razvrstavanje svih nalaza po važnosti
- [ ] K01 Razvrstavanje svih nalaza u razine | skripta na mobitelu čita TASKS_najnoviji.md (R0-R20) i git log, izbaci zatvorene, piše DIJAGNOZA.txt (otvoreno po razini i po datoteci + prijedlog grupa); pravila u sekciji 4; šalješ DIJAGNOZA.txt natrag | 1 chat
- [ ] K02 Raspored popravaka | iz DIJAGNOZA.txt napravi konkretne runove (popis R-id po runu) i zamijeni Fazu 3 ovog ledgera; nema koda; skripta na kraju upiše ledger u handoff i napravi DIJAGNOZA.txt za prvi popravak | 1 chat

FAZA 3 - popravci po razinama (okvir; K02 ga popunjava, dijeli i briše prazne). Redoslijed: VISOK, SREDNJE, NISKO, KOZMETIKA.
- [ ] ZV01 Podaci ne smiju nestati | poprečno kroz sve fajlove: visoke greške izgubljenog ili pokvarenog teksta i zapisa (nezaštićen upis, trke, krivi indeksi, tiha iznimka koja gubi podatak)
- [ ] ZV02 Završni EPUB | visoke u epub/ i processing/retro.py
- [ ] ZV03 Upravljanje procesom | visoke u app.py, main.py, api/, run.py
- [ ] ZV04 Kvote i konfiguracija | visoke u config/, tts.py, utils/ (kvote koje se troše bez potrebe, krive putanje)
- [ ] ZV05 Sigurnost | tajne u logu i otvorene rute, sve razine
- [ ] ZV06 Ostatak visokih iz DIO 0-11 koje K01 nađe otvorene
- [ ] ZS01 Tihe iznimke u novim fajlovima | nastavak M17 (logger.debug umjesto šutnje)
- [ ] ZS02 Srednje greške u epub/ | po fajlu (a, b)
- [ ] ZS03 Srednje greške u app.py, api/, run.py, tts.py
- [ ] ZS04 Poboljšanja koja dižu kvalitetu prijevoda i robusnost | IDEJA srednje iz A21
- [ ] ZS05 Ostatak srednjih iz DIO 0-11
- [ ] ZN01 Mrtvi kod nađen u auditu | arhiviranje, nastavak C01
- [ ] ZN02 Dupli kod | jedan zajednički pomoćnik
- [ ] ZN03 Testovi za važna mjesta pipelinea bez testa | iz A20
- [ ] ZN04 Ostale niske greške
- [ ] ZK01 Imena, komentari, docstringovi, tekst poruka
- [ ] ZK02 Izgled sučelja | static/, templates/; tek nakon A19
- [ ] ZZ01 Završna provjera | svaki R-id zatvoren ili svjesno odbačen, pytest, handoff finalan

FAZA 4 - sučelje (niži prioritet; kreće kad su VISOK i SREDNJE gotovi)
- [ ] A19a Pregled sučelja, prvi dio | static/js/main.js 1-1500
- [ ] A19b Pregled sučelja, drugi dio | static/js/main.js 1500-3000
- [ ] A19c Pregled sučelja, treći dio | static/js/main.js 3000-kraj
- [ ] A19d Pregled stranica i malih skripti | templates/ + heatmap.js + sw.js + api-client.js (~1470); CSS samo alatom (neiskorišteni selektori)
- [ ] K03 Razvrstavanje novih nalaza R19 | isto kao K01 + K02 za R19*, doda runove u Fazu 3

## Raniji ledger (gotovo)
- [x] DIJAGNOZA1, ANALIZA1
- [x] RETRO_OCJENE (HEAD 5785cf0) Retro ne smije pogorsati blok
- [x] SPOJI_LEKTOR (HEAD 5f955fb) Korektor spojen u lektora
- [x] VERIFIER_VRIJEME Verifier ugasen po defaultu
- [x] GEMINI_ROK (HEAD 7e2862b) Rok 100 s, 6000 tokena
- [x] GEMINI_400 (HEAD b94a19f) thinkingLevel se ne salje modelima koji ga odbijaju
- [x] TEST_BRZINA Testovi bez stvarnih pauza

## Odlozeno (ne izvrsava se bez naloga)
- [-] NEPREVEDENO_PREVOD (otkazano)
- [-] MODEL_PREVODA, RETRO_BRZINA, TIPOGRAFIJA_CRTICE, GEMMA1, L1, L2

## STALNO 2: PRAVILA
- Jedan odgovor = jedna kompletna skripta; kratak odgovor; bez pitanja.
- Kod se cita s GitHuba (AlfaGongGong/skriptorij) odjednom; korisnik ne lijepi kod; bez ponovljenih dijagnostickih krugova.
- Skripte se ne pokrecu u sandboxu; ishod se tvrdi samo iz ispisa, inace 'nepotvrdeno'.
- Svaka skripta: repo guard, git commit prije izmjene, ast.parse + py_compile, test, auto-rollback, commit, git push (neuspjeh pusha se prijavi, nije FAIL).
- Svaka skripta upisuje 03_LIVE_LOG.md (dno) i 04_HANDOFF.md (cijeli prepis), oznacava korak u LEDGER-u.
- Gotove knjige se ne popravljaju, popravlja se samo pipeline. Izlaz na hrvatskom.
- IMPERATIV v12: trazi koliko god koda treba, u sto manje prolaza, velikim dijelovima.
