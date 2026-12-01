# core/qa_benchmark.py
"""
BooklyFi — Mjerač kvalitete (QA benchmark). BEZ AI-a.
M18 (R11c-1..4): spojen na kraj knjige (run.py), bez lažnih uzbuna,
stabilan uzorak, ispravno čitanje .chk fajlova, atomarni upis, trend bolje/gore.

Poziv:
    from core.qa_benchmark import qa_benchmark
    qa_benchmark.analiziraj_fajl(file_name, chk_dir=engine.checkpoint_dir)

Generira (u INPUT_DIR/_logs):
    qa_baseline_<knjiga>_<datum>.json
    qa_trend_<knjiga>.json  (usporedba s prethodnim baselineom)
"""

import hashlib
import html as _html
import json
import logging
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

from config.settings import CHECKPOINT_BASE_DIR, INPUT_DIR

logger = logging.getLogger(__name__)

# ─── Putanje ──────────────────────────────────────────────────────────────────

_LOGS_DIR = INPUT_DIR / "_logs"
_CHK_DIR = CHECKPOINT_BASE_DIR

try:
    _LOGS_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    _LOGS_DIR = Path(os.path.expanduser("~")) / "skriptorij_logs"
    _LOGS_DIR.mkdir(parents=True, exist_ok=True)

# ─── Konstante ────────────────────────────────────────────────────────────────

UZORAKA_PO_KNJIZI = 20  # koliko blokova analiziramo
MIN_DULJINA_BLOKA = 60  # kraći blokovi se preskaču (naslovi, meta)

# ─── Regex liste grešaka ──────────────────────────────────────────────────────

# Strogi ekavizmi (uvijek greška u ijekavici). R11c-2: "svakome" je ispravan oblik, maknut.
_EKAVIZMI_STROGI = [
    r"\bvreme\b",
    r"\bniko\b",
    r"\bčovek\b",
    r"\bdete\b",
    r"\bdecu\b",
    r"\bdevojka\b",
    r"\bdevojke\b",
    r"\bdevojku\b",
    r"\blepo\b",
    r"\blepše\b",
    r"\blepota\b",
    r"\bposedujem?\b",
    r"\bposeduje\b",
    r"\bopšte\b",
]

# Kalkovi. R11c-2: maknute uobičajene hrvatske fraze (prema tome, u cilju,
# uspio je da, pokušao je da, na osnovu toga).
_KALKOVI_REGEX = [
    (r"\bbio je u stanju da\b", "kalk: bio je u stanju da"),
    (r"\bnije bio u mogućnosti\b", "kalk: nije bio u mogućnosti"),
    (r"\bu pogledu toga\b", "kalk: u pogledu toga"),
    (r"\bod strane\s+\w+a\b", "kalk: od strane X-a"),
    (r"\bpo pitanju\s+", "kalk: po pitanju"),
    (r"\bu odnosu na to\b", "kalk: u odnosu na to"),
    (r"\bkoristeći se\b", "kalk: koristeći se"),
    (r"\bimati u vidu\b", "kalk: imati u vidu"),
    (r"\buzeti u obzir to da\b", "kalk: uzeti u obzir to da"),
    (r"\bu svjetlu toga\b", "kalk: u svjetlu toga"),
    (r"\biz razloga što\b", "kalk: iz razloga što"),
    (r"\bimajući u vidu\b", "kalk: imajući u vidu"),
    (r"\bs ciljem da\b", "kalk: s ciljem da"),
    (r"\bsa svrhom\b", "kalk: sa svrhom"),
    (r"\bna neki način\b", "kalk: na neki način"),
]

# Tipografija — provjerava se na tekstu BEZ tagova (R11c-2a).
# Razmaci ispred zareza/točke gledaju samo razmak/tab (ne novi red od odlomka).
_TIPOGRAFIJA_REGEX = [
    (r'"[^"\n]{1,80}"', 'ascii navodnici umjesto „…”'),
    (r"[ \t],", "razmak ispred zareza"),
    (r"[ \t]\.", "razmak ispred točke"),
    (r"  +", "višestruki razmak"),
    (r"\.{4,}", "više od 3 točke (elipsa)"),
    (r"--", "dvostruka crtica umjesto em-crtice"),
    (r"[ \t]—[ \t]*$", "em-crtica bez zatvaranja"),
    (r"^[ \t]*—[ \t]*$", "osamljena em-crtica"),
]

# Engleski ostaci (uvijek greška)
_ENGLESKI_OSTACI = [
    r"\bin order to\b",
    r"\bnevertheless\b",
    r"\bhowever\b",
    r"\bmoreover\b",
    r"\bfurthermore\b",
    r"\bconsequently\b",
    r"\btherefore\b",
    r"\bthus\b",
    r"\bhence\b",
    r"\bregarding\b",
    r"\bwhereas\b",
    r"\bthereof\b",
    r"\bherein\b",
    r"\bhereby\b",
    r"\baforesaid\b",
    r"\bnotwithstanding\b",
]

# Metrike kod kojih je manja vrijednost bolja (R11c-4e)
_MANJE_JE_BOLJE = {"pct_ekavizmi", "pct_kalkovi", "pct_tipografija", "pct_engleski"}

# ─── Čišćenje HTML-a ──────────────────────────────────────────────────────────

_KOMENTAR_RE = re.compile(r"<!--.*?-->", re.S)
_BLOK_TAG_RE = re.compile(r"</?(?:p|br|div|h[1-6]|li|ul|ol|blockquote|tr|section)\b[^>]*>", re.I)
_TAG_RE = re.compile(r"<[A-Za-z/!][^>]*>")
_SHA_RE = re.compile(r"<!--\s*chunk_sha[^>]*-->\s*\n?")
_BLOK_IME_RE = re.compile(r"^(?P<poglavlje>.+)_blok_(?P<idx>\d+)$")


def _ocisti_html(tekst: str) -> str:
    """Vraća običan tekst: bez komentara i tagova (R11c-2a, R11c-3), odlomci = novi red."""
    if not tekst:
        return ""
    t = _KOMENTAR_RE.sub("", tekst)
    t = _BLOK_TAG_RE.sub("\n", t)
    t = _TAG_RE.sub("", t)
    return _html.unescape(t).replace("\u00a0", " ")


# ─── Hunspell provjera ────────────────────────────────────────────────────────


def _provjeri_hunspell(tekst: str) -> list[str]:
    """Hunspell na običnom tekstu; vraća najviše 10 nepoznatih riječi."""
    try:
        result = subprocess.run(
            ["hunspell", "-d", "hr_HR,bs_BA", "-l"],
            input=tekst,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode == 0:
            rijeci = [w.strip() for w in result.stdout.splitlines() if w.strip()]
            rijeci = [
                r for r in rijeci
                if len(r) > 3 and not r[0].isupper() and r.replace("-", "").isalpha()
            ]
            return rijeci[:10]
    except (FileNotFoundError, subprocess.TimeoutExpired):
        logger.debug("[M18] hunspell nedostupan ili prespor")
    return []


def _hunspell_dostupan() -> bool:
    try:
        subprocess.run(["hunspell", "--version"], capture_output=True, timeout=3)
        return True
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


# ─── Analiza jednog bloka ─────────────────────────────────────────────────────


def analiziraj_blok(tekst: str, koristiti_hunspell: bool = False) -> dict:
    """Analizira jedan blok BEZ AI-a (HTML se prvo čisti u običan tekst)."""
    plain = _ocisti_html(tekst)
    lower = plain.lower()
    greske = {"ekavizmi": [], "kalkovi": [], "tipografija": [], "engleski": [], "hunspell": []}

    for pattern in _EKAVIZMI_STROGI:
        if re.search(pattern, lower):
            greske["ekavizmi"].append(pattern.replace("\\b", ""))
    for pattern, opis in _KALKOVI_REGEX:
        if re.search(pattern, lower):
            greske["kalkovi"].append(opis)
    for pattern, opis in _TIPOGRAFIJA_REGEX:
        if re.search(pattern, plain, re.MULTILINE):
            greske["tipografija"].append(opis)
    for pattern in _ENGLESKI_OSTACI:
        if re.search(pattern, lower):
            greske["engleski"].append(pattern.replace("\\b", ""))
    if koristiti_hunspell:
        greske["hunspell"] = _provjeri_hunspell(plain)

    kazne = (
        len(greske["ekavizmi"]) * 2.0
        + len(greske["kalkovi"]) * 1.5
        + len(greske["tipografija"]) * 0.5
        + len(greske["engleski"]) * 3.0
        + len(greske["hunspell"]) * 0.3
    )
    return {
        "greske": greske,
        "ukupno_gresaka": sum(len(v) for v in greske.values()),
        "benchmark_score": round(max(0.0, 10.0 - kazne), 1),
        "ima_ekavizama": len(greske["ekavizmi"]) > 0,
        "ima_kalkova": len(greske["kalkovi"]) > 0,
        "ima_tipografije": len(greske["tipografija"]) > 0,
        "ima_engleskog": len(greske["engleski"]) > 0,
    }


# ─── Učitavanje blokova iz .chk fajlova ───────────────────────────────────────


def _procitaj_chk(chk_file: Path) -> tuple[str | None, float | None]:
    """Vraća (tekst, ocjena) ili (None, None) ako blok treba preskočiti."""
    sadrzaj = chk_file.read_text(encoding="utf-8", errors="replace")
    sadrzaj = _SHA_RE.sub("", sadrzaj).strip()
    if not sadrzaj or "[[NEPREVEDENO" in sadrzaj:
        return None, None
    if sadrzaj.startswith("{"):
        try:
            data = json.loads(sadrzaj)
        except json.JSONDecodeError:
            return None, None  # prekinut JSON
        if not isinstance(data, dict):
            return None, None
        score = data.get("quality_score", data.get("score"))
        for kljuc in ("finalno_polirano", "tekst", "text"):  # R11c-4c
            v = data.get(kljuc)
            if isinstance(v, str) and v.strip():
                return v, (float(score) if isinstance(score, (int, float)) else None)
        return None, None
    return sadrzaj, None


def _ucitaj_chunkove(file_name: str, chk_dir=None) -> list[dict]:
    """
    Čita .chk fajlove oblika <poglavlje>_blok_<n>.chk (R11c-4b).
    Varijante s dodatnim nastavkom (.prevod.chk i sl.) se preskaču.
    """
    stem = Path(file_name).stem
    if chk_dir:
        pretrazne = [Path(chk_dir)]
    else:
        pretrazne = [_CHK_DIR / stem, INPUT_DIR / "output" / stem, INPUT_DIR / "prijevodi" / stem]

    chunkovi: list[dict] = []
    for dir_path in pretrazne:
        if not dir_path.exists():
            continue
        for chk_file in sorted(dir_path.glob("*.chk")):
            m = _BLOK_IME_RE.match(chk_file.stem)
            if m:
                poglavlje, idx = m.group("poglavlje"), int(m.group("idx"))
            elif chk_file.stem.isdigit():
                poglavlje, idx = "", int(chk_file.stem)
            else:
                continue
            try:
                tekst, score = _procitaj_chk(chk_file)
            except Exception as e:
                logger.warning(f"qa_benchmark: ne mogu čitati {chk_file}: {e}")
                continue
            if tekst is None or len(_ocisti_html(tekst).strip()) < MIN_DULJINA_BLOKA:
                continue
            chunkovi.append(
                {
                    "kljuc": chk_file.stem,
                    "poglavlje": poglavlje,
                    "chunk_idx": idx,
                    "tekst": tekst,
                    "quality_score": score,
                    "chk_fajl": str(chk_file),
                }
            )
        if chunkovi:
            break
    return chunkovi


def _ucitaj_quality_scores(quality_scores_path) -> dict:
    if not quality_scores_path:
        return {}
    try:
        with open(quality_scores_path, encoding="utf-8") as f:
            podaci = json.load(f)
        return podaci if isinstance(podaci, dict) else {}
    except Exception:
        logger.debug("[M18] quality_scores nije čitljiv: %s", quality_scores_path)
        return {}


def _ocjena_za_blok(qs: dict, chunk: dict, stem: str):
    """Ocjena po ključu <poglavlje>_blok_<n> (isti kao chk.stem); stari oblik kao rezervni."""
    for kljuc in (chunk["kljuc"], f"{stem}_blok_{chunk['chunk_idx']:04d}"):
        v = qs.get(kljuc)
        try:
            if isinstance(v, (int, float)):
                return float(v)
            if isinstance(v, dict) and v.get("score") is not None:
                return float(v["score"])
        except (TypeError, ValueError):
            continue
    return None


def _izaberi_uzorak(chunkovi: list[dict], stem: str, n: int = UZORAKA_PO_KNJIZI) -> list[dict]:
    """
    R11c-4a: stabilan uzorak (bez random). Biraju se blokovi s najmanjim hashom
    od knjiga+ključ; isti blokovi pri svakom pokretanju, pa je trend usporediv.
    """
    def sort_kljuc(c):
        return (c["poglavlje"], c["chunk_idx"])

    if len(chunkovi) <= n:
        return sorted(chunkovi, key=sort_kljuc)
    po_hashu = sorted(
        chunkovi,
        key=lambda c: hashlib.sha1(f"{stem}|{c['kljuc']}".encode("utf-8")).hexdigest(),
    )
    return sorted(po_hashu[:n], key=sort_kljuc)


def _atomicno_upisi_json(putanja: Path, podaci: dict) -> None:
    """R11c-4d: upis u privremeni fajl pa os.replace."""
    tmp = putanja.with_name(putanja.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(podaci, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, putanja)


# ─── Trend analiza ────────────────────────────────────────────────────────────


def _ucitaj_trend(trend_path: Path) -> dict | None:
    try:
        if trend_path.exists():
            with open(trend_path, encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        logger.debug("[M18] trend fajl nečitljiv: %s", trend_path)
    return None


def _generisi_trend_report(tekuci: dict, prethodni: dict | None) -> dict:
    """R11c-4e: strelica je razlika brojeva, 'ocjena' kaže je li to bolje ili gore."""
    if prethodni is None:
        return {"status": "prvi_baseline", "promjene": {}}
    promjene = {}
    for kljuc in [
        "avg_benchmark_score",
        "pct_bez_gresaka",
        "pct_ekavizmi",
        "pct_kalkovi",
        "pct_tipografija",
        "pct_engleski",
    ]:
        staro = prethodni.get("summary", {}).get(kljuc)
        novo = tekuci.get("summary", {}).get(kljuc)
        if staro is None or novo is None:
            continue
        delta = round(novo - staro, 2)
        if delta == 0:
            ocjena = "isto"
        elif kljuc in _MANJE_JE_BOLJE:
            ocjena = "bolje" if delta < 0 else "gore"
        else:
            ocjena = "bolje" if delta > 0 else "gore"
        promjene[kljuc] = {
            "staro": staro,
            "novo": novo,
            "delta": delta,
            "trend": "↑" if delta > 0 else ("↓" if delta < 0 else "→"),
            "ocjena": ocjena,
        }
    return {"status": "usporedba", "promjene": promjene, "prethodni_datum": prethodni.get("datum")}


# ─── Glavna klasa ─────────────────────────────────────────────────────────────


class QABenchmark:
    """Mjerač kvalitete — BEZ AI-a. Poziva se na kraju obrade knjige."""

    def __init__(self):
        self._hunspell_ok = _hunspell_dostupan()
        if self._hunspell_ok:
            logger.info("qa_benchmark: hunspell dostupan")
        else:
            logger.info("qa_benchmark: hunspell nije dostupan — preskačem tu provjeru")

    def analiziraj_fajl(self, file_name: str, quality_scores_path=None, chk_dir=None) -> dict:
        stem = Path(file_name).stem
        datum_str = datetime.now().strftime("%Y%m%d_%H%M")
        baseline_path = _LOGS_DIR / f"qa_baseline_{stem}_{datum_str}.json"
        trend_path = _LOGS_DIR / f"qa_trend_{stem}.json"

        svi_chunkovi = _ucitaj_chunkove(file_name, chk_dir=chk_dir)
        if not svi_chunkovi:
            logger.warning(f"qa_benchmark: nema blokova za {file_name}")
            return {"greska": "nema_chunkova", "file_name": file_name}

        if quality_scores_path is None and chk_dir:
            kandidat = Path(chk_dir) / "quality_scores.json"
            if kandidat.exists():
                quality_scores_path = kandidat
        qs_data = _ucitaj_quality_scores(quality_scores_path)
        for chunk in svi_chunkovi:
            if chunk["quality_score"] is None:
                chunk["quality_score"] = _ocjena_za_blok(qs_data, chunk, stem)

        uzorak = _izaberi_uzorak(svi_chunkovi, stem)

        rezultati = []
        for chunk in uzorak:
            analiza = analiziraj_blok(chunk["tekst"], koristiti_hunspell=self._hunspell_ok)
            rezultati.append(
                {
                    "kljuc": chunk["kljuc"],
                    "poglavlje": chunk["poglavlje"],
                    "chunk_idx": chunk["chunk_idx"],
                    "quality_score": chunk.get("quality_score"),
                    "benchmark_score": analiza["benchmark_score"],
                    "ukupno_gresaka": analiza["ukupno_gresaka"],
                    "greske": analiza["greske"],
                    "ima_ekavizama": analiza["ima_ekavizama"],
                    "ima_kalkova": analiza["ima_kalkova"],
                    "ima_tipografije": analiza["ima_tipografije"],
                    "ima_engleskog": analiza["ima_engleskog"],
                    "tekst_preview": _ocisti_html(chunk["tekst"])[:120].replace("\n", " "),
                }
            )

        n = len(rezultati)
        q_vals = [r["quality_score"] for r in rezultati if r["quality_score"] is not None]
        bez_gresaka = sum(1 for r in rezultati if r["ukupno_gresaka"] == 0)
        s_ek = sum(1 for r in rezultati if r["ima_ekavizama"])
        s_ka = sum(1 for r in rezultati if r["ima_kalkova"])
        s_ti = sum(1 for r in rezultati if r["ima_tipografije"])
        s_en = sum(1 for r in rezultati if r["ima_engleskog"])

        def pct(x):
            return round(x / n * 100, 1) if n else 0.0

        summary = {
            "ukupno_uzoraka": n,
            "ukupno_chunkova": len(svi_chunkovi),
            "avg_benchmark_score": round(sum(r["benchmark_score"] for r in rezultati) / n, 2) if n else 0.0,
            "avg_quality_score": round(sum(q_vals) / len(q_vals), 2) if q_vals else None,
            "bez_gresaka": bez_gresaka,
            "pct_bez_gresaka": pct(bez_gresaka),
            "s_ekavizmima": s_ek,
            "pct_ekavizmi": pct(s_ek),
            "s_kalkovima": s_ka,
            "pct_kalkovi": pct(s_ka),
            "s_tipografijom": s_ti,
            "pct_tipografija": pct(s_ti),
            "s_engleskim": s_en,
            "pct_engleski": pct(s_en),
            "hunspell_koristen": self._hunspell_ok,
        }

        prethodni_trend = _ucitaj_trend(trend_path)
        baseline_payload = {"datum": datum_str, "file_name": file_name, "summary": summary, "uzorci": rezultati}
        trend_report = _generisi_trend_report(baseline_payload, prethodni_trend)

        try:
            _atomicno_upisi_json(baseline_path, baseline_payload)
            logger.info(f"qa_benchmark: baseline spreman → {baseline_path}")
        except Exception as e:
            logger.error(f"qa_benchmark: ne mogu spremiti baseline: {e}")
        try:
            _atomicno_upisi_json(trend_path, {**baseline_payload, "trend": trend_report})
            logger.info(f"qa_benchmark: trend spreman → {trend_path}")
        except Exception as e:
            logger.error(f"qa_benchmark: ne mogu spremiti trend: {e}")

        _ispisi_summary(file_name, summary, trend_report)
        return {**baseline_payload, "trend": trend_report}


def _ispisi_summary(file_name: str, summary: dict, trend: dict) -> None:
    promjene = trend.get("promjene", {})
    oc = promjene.get("avg_benchmark_score", {})
    dodatak = f"  {oc.get('trend', '')} {oc.get('ocjena', '')}".rstrip() if oc else ""
    logger.info(
        "\n" + "─" * 60 + "\n"
        f"QA mjerač — {Path(file_name).stem}\n"
        f"  Uzoraka:         {summary['ukupno_uzoraka']} / {summary['ukupno_chunkova']}\n"
        f"  Avg benchmark:   {summary['avg_benchmark_score']}/10{dodatak}\n"
        f"  Bez grešaka:     {summary['bez_gresaka']} ({summary['pct_bez_gresaka']}%)\n"
        f"  Ekavizmi:        {summary['s_ekavizmima']} ({summary['pct_ekavizmi']}%)\n"
        f"  Kalkovi:         {summary['s_kalkovima']} ({summary['pct_kalkovi']}%)\n"
        f"  Tipografija:     {summary['s_tipografijom']} ({summary['pct_tipografija']}%)\n"
        f"  Engleski ostaci: {summary['s_engleskim']} ({summary['pct_engleski']}%)\n"
        f"  Hunspell:        {'da' if summary['hunspell_koristen'] else 'nije instaliran'}\n"
        + "─" * 60
    )


# ─── Singleton ────────────────────────────────────────────────────────────────

qa_benchmark = QABenchmark()
