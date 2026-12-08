Arhiva: tri fajla koje nitko nije uvozio (korak C01a, 2026-12-04).
stil_ai.py: stari samostalni stilizator s AI normalizacijom dijaloga (zamijenio ga epub/styler.py).
styler_ai.py: omotač (subprocess) oko stil_ai.py, bio u epub/.
kalkovi_retro_scan.py: stara samostalna skripta za retro-skeniranje kalkova, bila u core/.
Ništa nije obrisano; fajlovi imaju nastavak .txt da ih pytest i uvozi ne pokupe.
Vraćanje: git mv archive/mrtvi_fajlovi/<ime>.py.txt na staro mjesto bez nastavka .txt.
Korak C02 (2026-12-08, odluka korisnika): name_replacer.py (zamjena imena, bio u epub/), tts.py (TTS filter, bio u korijenu) i test_name_replacer_tag_aware.py (bio u tests/unit/) arhivirani; izrezani dijelovi ruta i testova su u archive/mrtve_rute/c02_izrezano.txt.
