#!/usr/bin/env python3
"""F09: statistika PROHIBITED_CONTENT / Gemma događaja iz logs/f09_prohibited.jsonl.

Upotreba:
    python3 tools/f09_prohibited_stats.py            # sve
    python3 tools/f09_prohibited_stats.py --danas    # samo današnji
"""
import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

PUT = Path(__file__).resolve().parent.parent / "logs" / "f09_prohibited.jsonl"


def _bar(v, mx, w=28):
    f = int(w * v / mx) if mx else 0
    return "█" * f + "░" * (w - f)


def main():
    if not PUT.exists():
        print(f"Nema loga: {PUT}")
        return
    danas = "--danas" in sys.argv
    pref = date.today().isoformat()
    c = Counter()
    po_modelu = defaultdict(Counter)
    po_ar = defaultdict(Counter)
    rek = Counter()
    g_razl = Counter()  # F12
    nepr = []  # F11
    nepr_razlozi = Counter()
    for linija in PUT.read_text("utf-8").splitlines():
        try:
            z = json.loads(linija)
        except Exception:
            continue
        if danas and not z.get("ts", "").startswith(pref):
            continue
        d = z.get("dogadjaj", "?")
        c[d] += 1
        po_modelu[z.get("model") or "-"][d] += 1
        po_ar[z.get("anti_refusal", "?")][d] += 1
        if d == "neprevedeno":  # F11
            nepr.append(z)
            for r in (z.get("razlozi") or "").split(","):
                if r:
                    nepr_razlozi[r] += 1
        if d == "gemma_svi_kljucevi_pali":  # F12
            for r in (z.get("razlozi") or "").split(","):
                if r:
                    g_razl[r] += 1
        if d == "rekurzija":
            for k in ("recenica", "poziva", "prevedeno", "markirano"):
                rek[k] += int(z.get(k, 0) or 0)

    if not c:
        print("Nema događaja.")
        return
    mx = max(c.values())
    print(f"\n═══ F09 PROHIBITED / GEMMA statistika {'(danas)' if danas else ''} ═══")
    for d, v in c.most_common():
        print(f"  {d:<28} {v:>6}  {_bar(v, mx)}")

    gp = c.get("gemini_prohibited", 0)
    if gp:
        spaseno = sum(c.get(k, 0) for k in (
            "kontekst_ok", "fallback_gemma_ok", "fallback_groq_ok", "fallback_mistral_ok"))
        print(f"\n  Gemini PROHIBITED: {gp} | spašeno fallbackom: {spaseno} "
              f"({100 * spaseno / gp:.1f}%) | svi pali: {c.get('svi_fallbackovi_pali', 0)}")
        if c.get("kontekst_ok", 0) == 0 and gp >= 20:
            print("  ⚠️  'kontekst' fallback nije spasio NIŠTA — razmisli o BOOKLYFI_PROHIBITED_KONTEKST=0")

    g_ok = c.get("gemma_ok", 0)
    g_fail = c.get("gemma_max_tokens_odustao", 0) + c.get("gemma_budzet_istekao", 0)
    if g_ok or g_fail:
        print(f"\n  Gemma: ✅ {g_ok} | ❌ MAX_TOKENS/budžet {g_fail}"
              f" | thinking podržan: {c.get('gemma_thinking_podrzan', 0)}"
              f" / nepodržan: {c.get('gemma_thinking_nepodrzan', 0)}")

    if rek:
        print(f"\n  Rekurzija: {c['rekurzija']} odlomaka, {rek['recenica']} rečenica, "
              f"{rek['poziva']} poziva, ✅ {rek['prevedeno']} prevedeno, ⛔ {rek['markirano']} markirano")

    if nepr:  # F11
        sp = c.get("neprevedeno_spaseno", 0)
        print(f"\n  NEPREVEDENO: {len(nepr)} blokova | spašeno po odlomcima: {sp} | "
              f"ostao marker: {len(nepr) - sp}")
        print("    Razlozi (po pokušaju):")
        mxr = max(nepr_razlozi.values()) if nepr_razlozi else 1
        for r, v in nepr_razlozi.most_common():
            print(f"      {r:<24} {v:>4}  {_bar(v, mxr, 20)}")
        print("    Blokovi:")
        for z in nepr[-15:]:
            print(f"      {z.get('ts', '')}  {z.get('fajl', '?')}  blok {z.get('blok', '?')}  "
                  f"[{z.get('razlozi', '')}]")

    if g_razl:  # F12
        print(f"\n  Gemma — zašto su ključevi pali ({c.get('gemma_svi_kljucevi_pali', 0)}x 'svi pali'):")
        mxg = max(g_razl.values())
        for r, v in g_razl.most_common():
            print(f"      {r:<28} {v:>4}  {_bar(v, mxg, 20)}")
        if any(k.startswith("429-TPM") for k in g_razl):
            print("      ℹ️  429-TPM = limit TOKENA u minuti (Gemma free tier je nizak) — veliki blokovi ga brzo pojedu")
        if any(k.startswith("429-RPD") or k.startswith("RPD") for k in g_razl):
            print("      ℹ️  RPD = dnevni limit zahtjeva; Google reset je u ponoć po pacifičkom vremenu (~09:00 kod nas)")

    print("\n  Po anti_refusal modu (A/B):")
    for ar, cc in sorted(po_ar.items()):
        print(f"    BOOKLYFI_ANTI_REFUSAL={ar}: gemini_prohibited={cc.get('gemini_prohibited', 0)}, "
              f"gemma_ok={cc.get('gemma_ok', 0)}")

    print("\n  Po modelu:")
    for m, cc in sorted(po_modelu.items()):
        print(f"    {m:<28} " + ", ".join(f"{k}={v}" for k, v in cc.most_common()))
    print()


if __name__ == "__main__":
    main()
