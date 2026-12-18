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


def ucitaj_review(chk_dir) -> list:
    """REVIZIJA: stavke iz human_review.json (samo rjecnici sa stemom); prazan popis ako nema ili je pokvaren."""
    try:
        d = json.loads((Path(chk_dir) / "human_review.json").read_text("utf-8"))
    except Exception:
        return []
    if not isinstance(d, list):
        return []
    return [x for x in d if isinstance(x, dict) and x.get("stem")]


def _razlozi(s) -> list:
    return [x for x in str(s or "").split("; ") if x]


def spoji_review(postojeci, novi, izvor="retro") -> list:
    """REVIZIJA: spaja popise human_review po stemu.
    - zapis koji je upisao pipeline (bez 'izvor') ostaje; razlozi novog se dodaju, prazna polja se dopune
    - raniji zapis istog izvora ('retro') se osvjezava novim, a ako vise nije sumnjiv, ispada
    - novi stemovi se dodaju na kraj"""
    nova = {x["stem"]: x for x in (novi or []) if isinstance(x, dict) and x.get("stem")}
    izlaz, vidjeni = [], set()
    for it in postojeci or []:
        if not isinstance(it, dict) or not it.get("stem"):
            continue
        s = it["stem"]
        if s in vidjeni:
            continue
        vidjeni.add(s)
        n = nova.get(s)
        if n is None:
            if it.get("izvor") == izvor:
                continue
            izlaz.append(it)
            continue
        if it.get("izvor") == izvor:
            izlaz.append(dict(n))
            continue
        m = dict(it)
        rs = _razlozi(m.get("reason"))
        for r in _razlozi(n.get("reason")):
            if r not in rs:
                rs.append(r)
        m["reason"] = "; ".join(rs)
        for k in ("file", "severity", "preview"):
            if not m.get(k) and n.get(k):
                m[k] = n[k]
        if m.get("score") is None and n.get("score") is not None:
            m["score"] = n["score"]
        izlaz.append(m)
    for s, n in nova.items():
        if s not in vidjeni:
            izlaz.append(dict(n))
    return izlaz


def plain_iz_html(h) -> str:
    """REVIZIJA: goli tekst iz HTML-a; odlomci odvojeni praznim retkom, bez ogranicenja duljine."""
    import html as _html
    import re as _re

    t = _re.sub(r"<!--.*?-->", "", h or "", flags=_re.S)
    t = _re.sub(r"<br\s*/?>", "\n", t, flags=_re.I)
    t = _re.sub(r"</(p|h[1-6]|li|blockquote|div|tr)\s*>", "\n\n", t, flags=_re.I)
    t = _re.sub(r"<[^>]+>", "", t)
    t = _html.unescape(t)
    t = _re.sub(r"[ \t\r\f\v]+", " ", t)
    t = _re.sub(r" ?\n ?", "\n", t)
    t = _re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def html_iz_teksta(t) -> str:
    """REVIZIJA: ako tekst vec ima HTML oznake ostaje kakav je; goli tekst se pakira u <p> po odlomcima."""
    import html as _html
    import re as _re

    t = t or ""
    if _re.search(r"<\s*/?\s*[a-zA-Z][^>]*>", t):
        return t
    odlomci = [p.strip() for p in _re.split(r"\n\s*\n", t) if p.strip()]
    return "\n".join(
        "<p>%s</p>" % _html.escape(_re.sub(r"\s*\n\s*", " ", p), quote=False)
        for p in odlomci
    )
