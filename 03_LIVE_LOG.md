
## 2026-12-11 20:17 SPOJI_LEKTOR
- Korektor spojen u lektora (core/prompts.py pravilo 7, processing/pipeline.py _bez_korektora). BOOKLYFI_KOREKTOR=1 vraća stari prolaz.
- VERIFIER ugašen po defaultu u main.py (BOOKLYFI_VERIFIER_ON=1 vraća). HEAD 5f955fb. Pali testovi: prije 0, poslije 0. Log: .logs/spoji_lektor_20261211_183347.log

## [2026-12-14 12:48] [Claude] - Gemini rok i tokeni
**Status:** DONE
**Commits:** 7e2862b
**Šta je urađeno:** rok rotacije 100 s, 6000 tokena za prevod i lekturu. Pali testovi: prije 8, poslije 8. Log: .logs/gemini_rok_20261214_112919.log
**Šta je ostalo:** neprevedeni blokovi (D7-D9)
**Sljedeći korak:** NEPREVEDENO_PREVOD

## [2026-12-14 13:59] [Claude] - brzi testovi i stanje plana
**Status:** DONE
**Commits:** a8ad336
**Šta je urađeno:** 4 spora testa bez stvarnih pauza; handoff i audit plan usklađeni.
**Šta je ostalo:** pali testovi (TEST_PAD)
**Sljedeći korak:** A12 Pregled stilizatora EPUB-a, prvi dio

2026-12-21 13:46 (HEAD 38a047c): OPISI ZA OSTATAK SREDNJIH izvadjeni u DIJAGNOZA.txt (14 od 14), kod nije mijenjan. Raniji pokusaj (DIO 1/2 FAILED 13:43): u ispisu testa nema zavrsne linije, popis palih isti kao prije (7 failed, 9 errors); istek vremena NEPOTVRDJENO. STANJE: sljedeci Ostatak srednjih (1. dio).

2026-12-21 13:48 (HEAD 38a047c): OPISI ZA OSTATAK SREDNJIH izvadjeni u DIJAGNOZA.txt (14 od 14), kod nije mijenjan. Raniji pokusaj (DIO 1/2 FAILED 13:43): u ispisu testa nema zavrsne linije, popis palih isti kao prije (7 failed, 9 errors); istek vremena NEPOTVRDJENO. STANJE: sljedeci Ostatak srednjih (1. dio).

## [2026-12-22 12:45] [Claude] - B01 DIO 1/2
**Status:** DONE
**Commits:** 7223b28
**Šta je urađeno:** epub/styler.py: R12-4 odlomci se normaliziraju jednom i usporedjuju po skupinama prefiksa (prag 80 znakova); R12-8 TOC putanje prema mapi nav/ncx datoteke uz unquote i normpath; R13-6 dedup blokova: najmanje 20 rijeci, kraci najmanje pola duljeg, skupovi rijeci racunati jednom; R13a-4 surogatni parovi \\uXXXX spojeni, samostalni surogat ostaje; R13a-5 div se vadi razdvajanjem i unutarnjih roditelja; R13a-15 odlomci s ugnijezdenim tagovima razdvajaju se po tekstnim cvorovima (unutar em/strong \\n postaje razmak); R13c-6 petlja po poglavljima u try, greska imenuje poglavlje i vraca ok=False. Test: tests/unit/test_b01_styler.py. Nepotvrdjeno na stvarnoj knjizi.
**Šta je ostalo:** B01 DIO 2/2 (R16-8, R16-16, R18b-10)
**Sljedeći korak:** B01 DIO 2/2

## [2026-12-22 13:01] [Claude] - B01 DIO 2/2
**Status:** DONE
**Commits:** 96a3dee
**Šta je urađeno:** R16-8: popis losih blokova (/api/quality, /api/quality_scores), kategorije kvalitete i RETRO koriste jedan prag core.quality._QUALITY_RESCUE_THRESHOLD (8.0; bilo 6.5), zastarjeli komentari u processing/retro.py ispravljeni; R16-16: uvoz app.py ne stvara flotu ni niti, _get_fleet() koristi api_fleet.get_shared_fleet, a pokreni_pozadinske_niti() zove main.py prije app.run; R18b-10: upload_from_path ne prepisuje postojecu knjigu (isti sadrzaj se ponovo koristi, drugaciji dobiva _2, _3), realpath umjesto abspath, tijelo 'null' daje 400, pocetna mapa preglednika nije tvrdo upisana. Test: tests/unit/test_b01_dio2.py. Nepotvrdjeno u pravom pokretanju servera. NAPOMENA: static/js moze imati vlastiti prag 6.5 (nije diran).
**Šta je ostalo:** nista za B01
**Sljedeći korak:** B02

## [2026-12-22 13:28] [Claude] - B02
**Status:** DONE
**Commits:** 58479b4
**Šta je urađeno:** R13c-8: stare ncx/nav stavke manifesta uklanjaju se prije dodavanja novih, spine toc je uvijek ncx; R18a-2: uklonjen _init_review_state pri uvozu; R18a-8: prazan EN tekst se ne pamti, istoimena poglavlja se spajaju, mape originala i Download su u config/settings.py (BOOKLYFI_ORIGINALI_DIR, BOOKLYFI_DOWNLOAD_DIR); R18a-10: prijedlog za sve vrste gresaka ide kroz cir2lat i provjeru jezika (kratak engleski fragment razlicit od originala moze proci). Test: tests/unit/test_b02.py. Nepotvrdjeno na stvarnoj knjizi.
**Sljedeći korak:** M01

## [2026-12-22 14:00] [Claude] - T01
**Status:** DONE
**Commits:** 275b629
**Šta je urađeno:** tests/conftest.py iskljucuje mrezu i uvozi main.py prije testova; golden stiler preskace kapiju jezika; testovi koji su trazili tekst u kodu (M18, F08) sada provjeravaju ponasanje; M07 koristi laznu zajednicku flotu. Palih testova: 0. M01-M04 preskoceni po nalogu korisnika (repo ociscen).
**Sljedeći korak:** T02
