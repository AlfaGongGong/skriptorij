# HANDOFF - BOOKLYFI (2027-01-01 01:02, HEAD 8522c7b)
## Zadatak
Popraviti uzroke gresaka u pipelineu i razbiti velike fajlove.
## LEDGER
- [x] L1-L3 popravak blokova (slike, JSON omot), naslovi na hrvatskom, pdftotext za PDF
- [ ] L4 provjeriti na sljedecoj knjizi (slike, naslovi, omot) - radi korisnik
- [x] L5-L7 naslovi Uvod/Predgovor, pamcenje losih kljuceva, zastitni test
- [x] L8 adrese aplikacije iz app.py u api/routes/ (HEAD 8522c7b)
- [ ] L9 stilizator epub/styler.py u epub/stil/ (REFAKTOR.md F3), po dijelovima
## NALAZI
- Slobodni naslovi (npr. naslov dodatka) ostaju kako ih ostavi prijevod.
- Gotovu knjigu Necroscope NE slagati ponovno (rucno popravljena).
- GitHub javlja ranjivosti u zavisnostima; 28.12. prihvacen rizik za torch i protobuf.
## OTVORENO
- F2 ostatak: api/state.py i ciscenje zaobilazne registracije u api/routes/dodatne.py.
## STALNO 2: PRAVILA
- Novi chat: prvo upisi ova pravila u memoriju, procitaj handoff, uzmi prvi [ ].
- Kod citati s GitHuba odjednom, cijele funkcije; planirati unaprijed, sto manje prolaza.
- U jednu skriptu staviti sto vise koraka koji sigurno stanu; limit NE SMIJE puci prije isporuke skripte.
- Bez probnih pokretanja kod Claudea; testira skripta na mobitelu.
- Jedna kompletna skripta po odgovoru, kratko, na hrvatskom, koraci s razumljivim imenima.
- Skripta: repo guard, backup, test preko tools/test_usporedba.py, vracanje pri padu, commit, push, live log i handoff.
