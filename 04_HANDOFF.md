# HANDOFF — stanje na dan 2026-12-14 12:48 (HEAD 7e2862b)

## LEDGER
- [x] DIJAGNOZA1 (HEAD e701092) Prikupiti podatke o lošijem prevodu, padu ocjena nakon retro lekture i sporosti
- [x] ANALIZA1 (2026-12-11) Pročitan DIJAGNOZA.txt, uzroci potvrđeni (vidi NALAZI)
- [x] RETRO_OCJENE (HEAD 5785cf0) Retro: bez kazne za nepromijenjen tekst; retro ne smije pogoršati blok
- [x] SPOJI_LEKTOR (HEAD 5f955fb) Korektor spojen u lektora; verifier ugašen po defaultu
- [x] VERIFIER_VRIJEME Verifier ugašen po defaultu u main.py (BOOKLYFI_VERIFIER_ON=1 ga vraća)
- [x] GEMINI_ROK (HEAD 7e2862b) Gemini rok za rotaciju 100 s; 6000 tokena za prevod i lekturu
- [ ] NEPREVEDENO_PREVOD Knjiga 2: 87 blokova NEPREVEDENO: uzrok iz D7-D9 u DIJAGNOZA.txt, pa popravak pipelinea
- [ ] MODEL_PREVODA Prevod ne smije ići na slabiji 'lite' model (config/model_roles.py, config/ai_config.py)
- [ ] RETRO_BRZINA Ubrzati retro obradu (processing/retro.py)
- [ ] TIPOGRAFIJA_CRTICE Naracija dobiva crticu na početku, dvostruke crte "— —", miješani navodnici: naći post-processing koji to radi
- [ ] GEMMA1 Gemma u pipelineu stalno 503: popraviti poziv ili izbaciti
- [ ] TEST_PAD Jedan test pada i prije izmjena (vidi D10 u DIJAGNOZA.txt)
- [ ] L1 Analiza rotacije Gemini/Gemma modela i ključeva, quota_tracker, provider_router, model_discovery
- [ ] L2 Ispravak bagova u rutiranju, kvotama i greškama

## Zadatak
Lošiji prevod, obrada do 24 h po knjizi; zatim Gemini/Gemma rotacija.

## Urađeno
- Zadnja skripta (spoji lektor v2): HEAD 5f955fb; ishod u .logs/spoji_lektor_20261211_183347.log. gitignore popravak pusha (gemini_gemma_paket.txt) prošao (add7c9b).

## Gdje sam stao
GEMINI_ROK isporučen (Pali testovi: prije 8, poslije 8). Učinak na NEPREVEDENO blokove je nepotvrđen.

## Sljedeći korak
Korisnik šalje DIJAGNOZA.txt; pročitati D7-D9 i dovršiti NEPREVEDENO_PREVOD.

## NALAZI
- Knjiga 2: 87 finalnih .chk s NEPREVEDENO (knjiga 1: 2); ALL_FAILED 25 (prosj. 624 s), ISHOD_ALL_FAILED 95.
- NEPREVEDENO blokovi uključuju i 'chunk 0' sitnih stranica (contents, map, dramatis).
- Verifier ~24 h po knjizi (Gemma 26 s po pozivu + 596 pucanja po 58 s).
- Gemma stalno 503; gemini-3.8-flash 400 "Thinking level MINIMAL not supported"; lite modeli primarni od d6024ef.
- Tekst: naracija počinje crticom, "— —", miješani navodnici (uzrok NEPOTVRĐEN).
- Korektor spojen u lektora: BOOKLYFI_KOREKTOR=1 vraća zaseban prolaz.
- pre-commit ruff (F821/F811/E9) odbija commit: helperi moraju sami uvoziti ono što koriste.

## STALNO 2: PRAVILA
- Jedan odgovor = jedna kompletna skripta u ogradi od 4 backticka; kratak odgovor; bez pitanja.
- Kod se čita s GitHuba (AlfaGongGong/skriptorij) odjednom; korisnik ne lijepi kod; bez ponovljenih dijagnostičkih krugova.
- Skripte se ne pokreću u sandboxu; ishod se tvrdi samo iz ispisa, inače piše 'nepotvrđeno'.
- Svaka skripta: repo guard, git commit prije izmjene, ast.parse + py_compile, test, auto-rollback, commit, pa git push (neuspjeh pusha se prijavi, nije FAIL).
- Svaka skripta upisuje 03_LIVE_LOG.md (dno) i 04_HANDOFF.md (cijeli prepis), označava korak u LEDGER-u; dijagnoza ide u DIJAGNOZA.txt.
- Koraci imaju običan hrvatski naziv. Gotove knjige se ne popravljaju, popravlja se samo pipeline.
- Novi chat: pročitati handoff, prepisati ova pravila u memoriju, uzeti prvi '[ ]' iz LEDGER-a.
- Izlaz isključivo na hrvatskom. Ne ustezati se tražiti cijele funkcije i fajlove; što manje prolaza.
