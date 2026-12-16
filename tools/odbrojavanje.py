"""Evidencija Faze 3: broji korake i pojedinacne fikseve (R-id) iz LEDGER-a.
Osvjezi redak PREOSTALO u 04_HANDOFF.md, napise EVIDENCIJA.md i ispise stanje."""
import glob
import os
import re

_k = [os.environ.get("HO", "")] + glob.glob("/storage/emulated/0/Download/*/04_HANDOFF.md") + glob.glob("/storage/emulated/0/Download/04_HANDOFF.md") + ["04_HANDOFF.md"]
P = next((f for f in _k if f and os.path.isfile(f) and "\nFAZA 3 - popravci (plan K02" in open(f, encoding="utf-8").read()), None)
if P is None:
    raise SystemExit("FAIL: nema 04_HANDOFF.md s Fazom 3")
s = open(P, encoding="utf-8").read()
a = s.index("\nFAZA 3 ")
b = s.index("\nFAZA 4 ", a)
koraci = []
svi, gotovi = set(), set()
for l in s[a:b].splitlines():
    m = re.match(r"- \[([ x-])\] ([PSBMTCD]\d\d)\b(.*)", l)
    if not m:
        continue
    polja = m[3].split("|")
    ids = re.findall(r"\bR\d+[a-z]?-\d+\b", polja[1] if len(polja) > 1 else "")
    gotov = m[1] != " "
    naslov = re.sub(r"^\s*\(HEAD \w+\)", "", polja[0]).strip()
    koraci.append((m[2], gotov, naslov, ids))
    svi.update(ids)
    if gotov:
        gotovi.update(ids)
if not koraci or not svi:
    raise SystemExit("FAIL: ledger Faze 3 nije procitan")

kz = sum(k[1] for k in koraci)
kn, fn, fz = len(koraci), len(svi), len(gotovi)
sljedeci = next((k[0] for k in koraci if not k[1]), "nema")
red = "PREOSTALO: koraci %d od %d (zavrseno %d) | fiksevi %d od %d (zavrseno %d) | sljedeci: %s" % (
    kn - kz, kn, kz, fn - fz, fn, fz, sljedeci)
if re.search(r"^PREOSTALO: .*$", s, re.M):
    s = re.sub(r"^PREOSTALO: .*$", red, s, count=1, flags=re.M)
else:
    i = s.index("\n", a + 1)
    s = s[:i + 1] + red + "\n" + s[i + 1:]
pravilo = "- ODBROJAVANJE: svaka skripta nakon oznacavanja koraka pokrece `python3 tools/odbrojavanje.py`, a Claude korisniku javlja zavrseno/preostalo za korake i za fikseve."
s = re.sub(r"^- ODBROJAVANJE: .*\n", "", s, flags=re.M)
s = s.replace("## STALNO 2: PRAVILA\n", "## STALNO 2: PRAVILA\n" + pravilo + "\n", 1)
open(P, "w", encoding="utf-8").write(s)

out = ["# EVIDENCIJA POPRAVAKA", "",
       "| | Zavrseno | Preostalo | Ukupno | % |", "|---|---:|---:|---:|---:|",
       "| Koraci | %d | %d | %d | %.0f |" % (kz, kn - kz, kn, 100 * kz / kn),
       "| Fiksevi | %d | %d | %d | %.0f |" % (fz, fn - fz, fn, 100 * fz / fn),
       "", "## Po koracima", ""]
for sifra, gotov, naslov, ids in koraci:
    out.append("- [%s] **%s** (%d) %s: %s" % ("x" if gotov else " ", sifra, len(ids), naslov, ", ".join(ids)))
open(os.path.join(os.path.dirname(os.path.abspath(P)), "EVIDENCIJA.md"), "w", encoding="utf-8").write("\n".join(out) + "\n")

print("KORACI:  zavrseno %3d od %3d | preostalo %3d" % (kz, kn, kn - kz))
print("FIKSEVI: zavrseno %3d od %3d | preostalo %3d" % (fz, fn, fn - fz))
print("SLJEDECI KORAK: " + sljedeci)
