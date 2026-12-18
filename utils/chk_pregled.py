"""P26: zajednicko citanje blokova (.chk) i ocjena za rute pregleda i revizije u app.py."""
import json
from pathlib import Path

IZVAN_ZAVRSNIH = (".prevod.chk", ".lektura.chk")


def ocjena_broj(v):
    """Ocjena kao float ili None; podrzava float (AI) i dict {'score': ...} (ljudski ispravak)."""
    if isinstance(v, dict):
        v = v.get("score")
    if isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def ocjene_iz_dict(raw) -> dict:
    """Rjecnik stem -> float; neispravne ocjene se preskacu (ne ruse cijeli popis)."""
    if not isinstance(raw, dict):
        return {}
    out = {}
    for k, v in raw.items():
        o = ocjena_broj(v)
        if o is not None:
            out[k] = o
    return out


def ocjene_iz(chk_dir) -> dict:
    """Ocjene iz quality_scores.json u mapi blokova; prazan rjecnik ako nema ili je pokvaren."""
    try:
        return ocjene_iz_dict(json.loads((Path(chk_dir) / "quality_scores.json").read_text("utf-8")))
    except Exception:
        return {}


def finalni_chk(chk_dir) -> list:
    """Zavrsni .chk blokovi (bez medukoraka) u prirodnom redoslijedu (ch2 prije ch10)."""
    from core.natural_sort import natural_sort_key

    fs = [f for f in Path(chk_dir).glob("*.chk") if not f.name.endswith(IZVAN_ZAVRSNIH)]
    return sorted(fs, key=natural_sort_key)


def tekst_iz_chk(raw) -> str:
    """Tekst bloka: JSON omotac se raspakira istim kodom kao u parseru/styleru (P13)."""
    from epub.chk_omotac import izvuci_iz_omotaca

    t, status = izvuci_iz_omotaca(raw)
    if status == "prazan":
        return ""
    return t if isinstance(t, str) else str(raw)
