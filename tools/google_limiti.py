#!/usr/bin/env python3
"""F14: stvarni Google limiti i stanje po ključu × model (GEMINI + GEMMA)."""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
logging.disable(logging.WARNING)

import requests  # noqa: E402

from config.ai_config import GEMMA_MODEL_POOL, GOOGLE_MODEL_POOL, get_gemini_url  # noqa: E402


def _maska(k: str) -> str:
    return f"...{k[-4:]}"


def _bar(i: int, n: int, w: int = 24) -> str:
    f = int(w * i / n) if n else w
    return "█" * f + "░" * (w - f)


def _kljucevi() -> list[str]:
    from api_fleet import FleetManager

    fm = FleetManager()
    vidjeni, out = set(), []
    for prov in ("GEMINI", "GEMMA"):
        for ks in fm.fleet.get(prov, []):
            if ks.key not in vidjeni:
                vidjeni.add(ks.key)
                out.append(ks.key)
    return out


def _lokalno(kljucevi: list[str]) -> dict:
    """Čita quota_cooldowns.json: današnji brojači po modelu, cooldowni, 24h prozor."""
    try:
        from network.quota_tracker import dan_kvote, sekundi_do_reseta

        danas = dan_kvote()
        do_reseta = sekundi_do_reseta()
    except Exception:
        danas, do_reseta = None, None
    put = ROOT / "quota_cooldowns.json"
    out = {"dan_google": danas, "reset_za_h": round((do_reseta or 0) / 3600, 2), "kljucevi": {}}
    if not put.exists():
        return out
    try:
        data = json.loads(put.read_text("utf-8"))
    except Exception as e:
        out["greska"] = str(e)
        return out
    now = time.time()
    for prov, keys in data.items():
        if prov not in ("GEMINI", "GEMMA"):
            continue
        for k, ent in keys.items():
            if k not in kljucevi:
                continue
            red = out["kljucevi"].setdefault(_maska(k), {})
            cd = ent.get("cooldown_until", 0)
            red[prov] = {
                "zahtjeva_24h": len([t for t in ent.get("rpd_window", []) if now - t < 86400]),
                "cooldown_s": round(cd - now) if cd > now else 0,
                "cooldown_razlog": ent.get("cooldown_reason", "") if cd > now else "",
                "modeli_danas": {
                    m: e.get("n", 0)
                    for m, e in (ent.get("model_rpd") or {}).items()
                    if e.get("dan") == danas
                },
                "model_cooldown": {
                    m: {"s": round(mi.get("until", 0) - now), "razlog": mi.get("reason", "")}
                    for m, mi in (ent.get("model_cooldowns") or {}).items()
                    if mi.get("until", 0) > now
                },
            }
    return out


def _parsiraj_greske(body: dict) -> dict:
    err = (body or {}).get("error") or {}
    rez = {"poruka": (err.get("message") or "")[:220], "status": err.get("status", ""), "kvote": []}
    for d in err.get("details") or []:
        tip = d.get("@type", "")
        if tip.endswith("QuotaFailure"):
            for v in d.get("violations") or []:
                rez["kvote"].append({
                    "quotaId": v.get("quotaId", ""),
                    "quotaMetric": v.get("quotaMetric", ""),
                    "quotaValue": v.get("quotaValue", ""),
                    "dimenzije": v.get("quotaDimensions", {}),
                })
        elif tip.endswith("RetryInfo"):
            rez["retryDelay"] = d.get("retryDelay", "")
    return rez


def _proba(kljuc: str, model: str, timeout: float) -> dict:
    payload = {
        "contents": [{"role": "user", "parts": [{"text": "Reply with: OK"}]}],
        "generationConfig": {"maxOutputTokens": 16, "temperature": 0},
    }
    t0 = time.time()
    try:
        r = requests.post(
            get_gemini_url(model),
            headers={"x-goog-api-key": kljuc, "Content-Type": "application/json"},
            json=payload,
            timeout=(10, timeout),
        )
    except requests.exceptions.Timeout:
        return {"http": "TIMEOUT", "ms": int((time.time() - t0) * 1000)}
    except Exception as e:
        return {"http": "MREZA", "ms": int((time.time() - t0) * 1000), "poruka": str(e)[:160]}
    ms = int((time.time() - t0) * 1000)
    try:
        body = r.json()
    except Exception:
        body = {"error": {"message": r.text[:200]}}
    rez = {"http": r.status_code, "ms": ms}
    if r.status_code == 200:
        um = body.get("usageMetadata") or {}
        rez["tokeni"] = um.get("totalTokenCount", 0)
        rez["model_verzija"] = body.get("modelVersion", "")
    else:
        rez.update(_parsiraj_greske(body))
    return rez


def _kratko(p: dict) -> str:
    h = p.get("http")
    if h == 200:
        return f"✅ 200 {p['ms']}ms"
    if h == 429:
        dijelovi = []
        for q in p.get("kvote") or []:
            qid = q["quotaId"]
            vrsta = (
                "TPM" if "Token" in qid and "Minute" in qid
                else "RPD" if "Day" in qid
                else "RPM" if "Minute" in qid
                else qid[:24]
            )
            dijelovi.append(f"{vrsta}={q['quotaValue'] or '?'}")
        rd = p.get("retryDelay", "")
        return f"⛔ 429 {' '.join(dijelovi) or '(bez detalja)'}{' retry ' + rd if rd else ''}"
    if h == 503:
        return "🟠 503 preopterećen"
    if h in ("TIMEOUT", "MREZA"):
        return f"⚠️ {h}"
    return f"❌ {h} {p.get('status', '')}"


def main() -> None:
    ap = argparse.ArgumentParser(description="Google limiti po ključu × model")
    ap.add_argument("--lokalno", action="store_true", help="samo lokalni brojači, bez API poziva")
    ap.add_argument("--modeli", default="", help="zarezom odvojeni modeli (default: GOOGLE + GEMMA pool)")
    ap.add_argument("--kljuc", default="", help="samo ključevi koji završavaju ovim znakovima")
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--razmak", type=float, default=1.0, help="sekundi između proba")
    a = ap.parse_args()

    kljucevi = _kljucevi()
    if a.kljuc:
        kljucevi = [k for k in kljucevi if k.endswith(a.kljuc)]
    if not kljucevi:
        print("❌ Nema GEMINI/GEMMA ključeva (provjeri config i BOOKLYFI_AKTIVNI_PROVIDERI)")
        return
    modeli = [m.strip() for m in a.modeli.split(",") if m.strip()] or [
        m["model"] for m in GOOGLE_MODEL_POOL
    ] + [m["model"] for m in GEMMA_MODEL_POOL]

    lok = _lokalno(kljucevi)
    print(f"\n═══ Google limiti — {len(kljucevi)} ključ(a) × {len(modeli)} model(a) ═══")
    print(f"  Google dan (Pacific): {lok.get('dan_google')} | reset za {lok.get('reset_za_h')} h")

    print("\n── LOKALNO (quota_cooldowns.json — šta je Skriptorij izbrojao) ──")
    for k in kljucevi:
        red = lok["kljucevi"].get(_maska(k), {})
        for prov in ("GEMINI", "GEMMA"):
            e = red.get(prov)
            if not e:
                continue
            md = ", ".join(f"{m}={n}" for m, n in e["modeli_danas"].items()) or "—"
            cd = f" | ⏸ cooldown {e['cooldown_s']}s ({e['cooldown_razlog']})" if e["cooldown_s"] else ""
            mcd = "".join(
                f" | ⏸ {m} {v['s']}s ({v['razlog']})" for m, v in e["model_cooldown"].items()
            )
            print(f"  {_maska(k)} {prov:<6} 24h={e['zahtjeva_24h']:<4} danas: {md}{cd}{mcd}")

    izvjestaj = {"vrijeme": datetime.now().isoformat(timespec="seconds"), "lokalno": lok, "proba": {}}
    if not a.lokalno:
        ukupno = len(kljucevi) * len(modeli)
        print(f"\n── PROBA ({ukupno} mini-zahtjeva, po 1 na ključ × model) ──")
        i = 0
        for k in kljucevi:
            for m in modeli:
                i += 1
                print(f"\r  [{_bar(i, ukupno)}] {i}/{ukupno} {_maska(k)} {m:<26}", end="", flush=True)
                izvjestaj["proba"].setdefault(_maska(k), {})[m] = _proba(k, m, a.timeout)
                time.sleep(a.razmak)
        print()

        sir = max(32, max(len(m) for m in modeli))
        print("\n  " + "ključ    " + " | ".join(m.ljust(sir) for m in modeli))
        for k in kljucevi:
            r = izvjestaj["proba"][_maska(k)]
            print(f"  {_maska(k)}  " + " | ".join(_kratko(r[m])[:sir].ljust(sir) for m in modeli))

        detalji = [
            (kk, m, p) for kk, mm in izvjestaj["proba"].items() for m, p in mm.items()
            if p.get("http") not in (200,)
        ]
        if detalji:
            print("\n── DETALJI GREŠAKA (Googleov odgovor) ──")
            for kk, m, p in detalji:
                print(f"  {kk} {m}: HTTP {p.get('http')} {p.get('status', '')}")
                for q in p.get("kvote") or []:
                    print(f"      quotaId={q['quotaId']}  quotaValue={q['quotaValue']}  "
                          f"dim={q['dimenzije']}")
                if p.get("retryDelay"):
                    print(f"      retryDelay={p['retryDelay']}")
                if p.get("poruka"):
                    print(f"      {p['poruka']}")

        st = {}
        for mm in izvjestaj["proba"].values():
            for p in mm.values():
                st[str(p.get("http"))] = st.get(str(p.get("http")), 0) + 1
        print("\n  Zbirno: " + ", ".join(f"{k}×{v}" for k, v in sorted(st.items())))
        print("  ℹ️  Broj limita Google vraća samo u 429 odgovoru (quotaValue). Za ključeve koji")
        print("     prolaze, puni pregled je na https://aistudio.google.com/rate-limit (po projektu).")

    put = ROOT / "logs" / f"google_limiti_{datetime.now():%Y%m%d_%H%M%S}.json"
    put.write_text(json.dumps(izvjestaj, ensure_ascii=False, indent=2), "utf-8")
    print(f"\n  📄 Izvještaj: {put.relative_to(ROOT)}\n")


if __name__ == "__main__":
    main()
