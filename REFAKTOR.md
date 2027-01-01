# REFAKTOR: monoliti u module

## Cilj
Cijeli kod slozen iz manjih modula, da se krivac lakse nadje i kvar lakse popravi. Na kraju i sucelje u React komponentama.

## Stanje (HEAD 15e9f93)
| Sto | Velicina |
|---|---|
| app.py, funkcija create_app | 1737 redaka |
| epub/styler.py, funkcija run_epub_styler | 961 redak (fajl 3350) |
| processing/pipeline.py, process_chunk_with_ai | 754 retka (fajl 2520) |
| network/http_client.py | 2385 redaka |
| static/js/main.js | 3742 retka |
| static/css/style.css | 3813 redaka |

Rute su razbacane: app.py, api/routes/processing.py, api/routes/qualities.py, api/routes/monitor.py, api/routes/blokovi.py, api/file_browser.py. Dio se registrira zaobilazno (blokovi P2.3 i P2.6 u app.py).

## Pravila
- Jedan korak = jedna skripta = jedan modul.
- Selidba ne mijenja ponasanje. Popravci kvarova idu u zasebne korake.
- Testovi prije i poslije preko tools/test_usporedba.py, vracanje pri padu, commit i push.
- Stara imena ostaju uvoziva dok se testovi ne prebace.
- Testovi koji citaju izvorni kod prepravljaju se u testove ponasanja u istom koraku.

## Koraci
- [x] F0 Zastita: test koji pamti sve rute i metode; test izlaza stilizatora na mini knjizi
- [ ] F1 Mrtvi kod (raniji M01-M04, preskoceni po nalogu): arhivirati prije selidbe
- [ ] F2 Rute (selidba gotova; ostaje api/state.py i ciscenje P2.3/P2.6 u api/routes/dodatne.py): create_app u api/routes/ po temama, zajednicko stanje u api/state.py, izbaciti P2.3 i P2.6
- [ ] F3 epub/styler.py u epub/stil/ (ciscenje, naslovi, dropcap, toc, citanje i pisanje)
- [ ] F4 processing/pipeline.py u processing/koraci/ (chk, kapije, kalkovi, ocjena)
- [ ] F5 network/http_client.py u network/provideri/ (gemini, gemma, openai kompatibilni, rotacija)
- [ ] F6 Ostali veliki: engine, workers, api_fleet, packager, retro, run.py
- [ ] F7 main.js u ES module (api, stanje, pogledi), style.css po dijelovima
- [ ] F8 React (Vite): ekran po ekran, izgradjeni fajlovi u gitu
