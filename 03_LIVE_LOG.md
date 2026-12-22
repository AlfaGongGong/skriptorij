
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
