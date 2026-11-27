#!/usr/bin/env python3
"""F15: izvještaj o Googleovim pozivima (iz logs/google_pozivi.jsonl) -> DIJAGNOZA.txt.

Po ključu x modelu: pozivi koje je vidio Google (audit) naspram onoga što je brojao tracker
(quota_cooldowns.json), razlika = NEBROJANI pozivi; 429/503; po pozivatelju; cooldowni.
Upotreba: python3 tools/google_pozivi.py [YYYY-MM-DD dan po Pacificu]
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = Path(os.environ.get("BOOKLYFI_GOOGLE_AUDIT_LOG") or (ROOT / "logs" / "google_pozivi.jsonl"))
COOL = ROOT / "quota_cooldowns.json"
IZLAZ = os.environ.get("BOOKLYFI_DIJAGNOZA") or "/storage/emulated/0/Download/CLAUDE_HANDOFF_PACKAGE/DIJAGNOZA.txt"


def ucitaj():
    r = []
    if LOG.exists():
        for l in LOG.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r.append(json.loads(l))
            except Exception:
                pass
    return r


def zapisi(linije):
    tekst = "\n".join(linije) + "\n"
    try:
        Path(IZLAZ).parent.mkdir(parents=True, exist_ok=True)
        Path(IZLAZ).write_text(tekst, encoding="utf-8")
        put = IZLAZ
    except Exception:
        put = str(ROOT / ".logs" / "DIJAGNOZA.txt")
        (ROOT / ".logs").mkdir(exist_ok=True)
        Path(put).write_text(tekst, encoding="utf-8")
    print(tekst)
    print("📄 Izvještaj: %s" % put)


def trackerski_brojevi(dan):
    brojevi = Counter()
    cooldowni = []
    if not COOL.exists():
        return brojevi, cooldowni
    try:
        data = json.loads(COOL.read_text(encoding="utf-8"))
    except Exception:
        return brojevi, cooldowni
    now = time.time()
    for prov, keys in data.items():
        for key, ent in (keys or {}).items():
            k4 = "..." + key[-4:]
            for m, e in (ent.get("model_rpd") or {}).items():
                if e.get("dan") == dan:
                    brojevi[(k4, m)] += int(e.get("n", 0))
            if ent.get("cooldown_until", 0) > now:
                cooldowni.append("%s %s ključ: %.0f min (%s)" % (prov, k4, (ent["cooldown_until"] - now) / 60, ent.get("cooldown_reason", "")))
            for m, mc in (ent.get("model_cooldowns") or {}).items():
                if mc.get("until", 0) > now:
                    cooldowni.append("%s %s %s: %.1f h (%s)" % (prov, k4, m, (mc["until"] - now) / 3600, mc.get("reason", "")))
    return brojevi, cooldowni


def main():
    P = []
    a = P.append
    a("DIJAGNOZA — Googleovi pozivi — %s" % time.strftime("%F %T"))
    r = ucitaj()
    if not r:
        a("Nema zapisanih poziva. Aplikacija još nije pokrenuta s praćenjem (restartaj prevođenje) ili nitko nije zvao Google.")
        zapisi(P)
        return 0
    dani = sorted({x.get("dan_google", "?") for x in r})
    dan = sys.argv[1] if len(sys.argv) > 1 else dani[-1]
    danas = [x for x in r if x.get("dan_google") == dan]
    gen = [x for x in danas if x.get("tip") == "gen"]
    a("Google dan (Pacific): %s | dani u logu: %s" % (dan, ", ".join("%s=%d" % (d, sum(1 for x in r if x.get('dan_google') == d and x.get('tip') == 'gen')) for d in dani)))
    a("")
    a("1) UKUPNO generiranje danas: %d | statusi: %s" % (len(gen), dict(Counter(x.get("http") for x in gen))))
    a("")
    a("2) PO KLJUČU I MODELU (audit = što je Google vidio; tracker = što smo brojali)")
    a("%-9s %-26s %5s %5s %5s %5s %5s | %7s %7s" % ("ključ", "model", "ukup", "200", "429", "503", "ostal", "tracker", "razlika"))
    trk, cooldowni = trackerski_brojevi(dan)
    po = defaultdict(Counter)
    for x in gen:
        k = (x.get("kljuc"), x.get("model"))
        po[k]["n"] += 1
        h = x.get("http")
        po[k][h if h in (200, 429, 503) else "o"] += 1
    nebrojani = 0
    for (k, m), c in sorted(po.items(), key=lambda kv: -kv[1]["n"]):
        t = trk.get((k, m), 0)
        raz = c["n"] - t
        if raz > 0:
            nebrojani += raz
        a("%-9s %-26s %5d %5d %5d %5d %5d | %7d %+7d%s" % (k, m[:26], c["n"], c[200], c[429], c[503], c["o"], t, raz, "  <-- NEBROJANO" if raz > 0 else ""))
    a("Ukupno nebrojanih poziva (audit > tracker): %d" % nebrojani)
    a("")
    a("3) PO POZIVATELJU (tko zove Google)")
    pz = defaultdict(Counter)
    for x in gen:
        pz[x.get("pozivatelj", "?")][x.get("http")] += 1
        pz[x.get("pozivatelj", "?")]["n"] += 1
    for p, c in sorted(pz.items(), key=lambda kv: -kv[1]["n"]):
        a("%5d  %s   %s" % (c["n"], p, {k: v for k, v in c.items() if k != "n"}))
    a("")
    a("4) TIJELA 429/503 (prva 3 različita po statusu)")
    viđeno = set()
    for x in gen:
        if x.get("http") in (429, 503) and x.get("tijelo"):
            kljuc = (x["http"], x["tijelo"][:80])
            if kljuc in viđeno or sum(1 for v in viđeno if v[0] == x["http"]) >= 3:
                continue
            viđeno.add(kljuc)
            a("  %s %s %s: %s" % (x["http"], x.get("kljuc"), x.get("model"), x["tijelo"][:220].replace("\n", " ")))
    a("")
    a("5) LOKALNI COOLDOWN OBRISAN jer je Google ipak pustio (200)")
    oc = Counter((x.get("kljuc"), x.get("model")) for x in danas if x.get("cooldown_ocisten"))
    for (k, m), n in oc.items():
        a("  %s %s: %dx" % (k, m, n))
    if not oc:
        a("  (nijednom)")
    a("")
    a("6) COOLDOWNI TRENUTNO U TRACKERU")
    for c in cooldowni or ["(nema)"]:
        a("  " + c)
    a("")
    a("7) ZADNJIH 10 POZIVA")
    for x in r[-10:]:
        a("  %s %s %s %s %s ms | %s" % (x.get("ts"), x.get("kljuc"), x.get("model"), x.get("http"), x.get("ms"), x.get("pozivatelj")))
    zapisi(P)
    return 0


if __name__ == "__main__":
    sys.exit(main())
