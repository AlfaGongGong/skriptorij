
## 2026-12-11 20:17 SPOJI_LEKTOR
- Korektor spojen u lektora (core/prompts.py pravilo 7, processing/pipeline.py _bez_korektora). BOOKLYFI_KOREKTOR=1 vraća stari prolaz.
- VERIFIER ugašen po defaultu u main.py (BOOKLYFI_VERIFIER_ON=1 vraća). HEAD 5f955fb. Pali testovi: prije 0, poslije 0. Log: .logs/spoji_lektor_20261211_183347.log
