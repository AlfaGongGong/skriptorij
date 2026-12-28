"""Zdravlje Google modela (Gemini/Gemma).

Model koji uzastopno ne radi (503, timeout, prazan odgovor) na 2+ kljuca
privremeno se parkira i zaobilazi; nakon isteka dobiva jedan pokusni poziv.
Stanje: data/model_health.json. Pregled: python -m network.model_health
Iskljucivanje: BOOKLYFI_MODEL_HEALTH=0. U pytestu je iskljuceno.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path

logger = logging.getLogger(__name__)
_PUT = Path(__file__).resolve().parent.parent / "data" / "model_health.json"
_LOCK = threading.RLock()
_stanje: dict = {}
_ucitano = False
_zadnji_upis = 0.0


def _ukljuceno() -> bool:
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return False
    return os.environ.get("BOOKLYFI_MODEL_HEALTH", "1") != "0"


def _novo() -> dict:
    return {
        "fails": 0,
        "kljucevi": [],
        "level": 0,
        "until": 0.0,
        "ok_total": 0,
        "fail_total": 0,
        "last_ok": 0.0,
        "last_fail": 0.0,
        "last_kind": "",
    }


def _ucitaj() -> None:
    global _ucitano
    if _ucitano:
        return
    _ucitano = True
    try:
        if _PUT.exists():
            data = json.loads(_PUT.read_text("utf-8"))
            if isinstance(data, dict):
                for m, s in data.items():
                    if isinstance(s, dict):
                        n = _novo()
                        n.update(s)
                        _stanje[m] = n
    except Exception:
        logger.debug("[MODEL_HEALTH] ucitavanje nije uspjelo", exc_info=True)


def _spremi(sila: bool = False) -> None:
    global _zadnji_upis
    now = time.time()
    if not sila and now - _zadnji_upis < 30:
        return
    _zadnji_upis = now
    try:
        _PUT.parent.mkdir(parents=True, exist_ok=True)
        tmp = _PUT.with_suffix(".tmp")
        tmp.write_text(json.dumps(_stanje, ensure_ascii=False, indent=1), "utf-8")
        os.replace(tmp, _PUT)
    except Exception:
        logger.debug("[MODEL_HEALTH] spremanje nije uspjelo", exc_info=True)


def _ostali(model: str):
    """Ostali modeli istog poola; None ako model nije ni u jednom."""
    try:
        from config.ai_config import GEMMA_MODEL_POOL, GOOGLE_MODEL_POOL

        for pool in (GOOGLE_MODEL_POOL, GEMMA_MODEL_POOL):
            imena = [x["model"] for x in pool]
            if model in imena:
                return [x for x in imena if x != model]
    except Exception:
        logger.debug("[MODEL_HEALTH] pool nije dostupan", exc_info=True)
    return None


def parkiran(model: str) -> bool:
    if not _ukljuceno():
        return False
    with _LOCK:
        _ucitaj()
        now = time.time()

        def _park(m):
            return float((_stanje.get(m) or {}).get("until", 0.0)) > now

        if not _park(model):
            return False
        # NIKAD_SVI: parkiranje vrijedi samo dok u istom poolu postoji drugi model
        ostali = _ostali(model)
        return ostali is None or any(not _park(m) for m in ostali)


def zabiljezi(model: str, ok: bool, vrsta: str = "", kljuc: str = "") -> None:
    if not _ukljuceno() or not model:
        return
    now = time.time()
    with _LOCK:
        _ucitaj()
        s = _stanje.setdefault(model, _novo())
        if ok:
            bio = s["level"] > 0 or s["until"] > 0
            s["ok_total"] += 1
            s["fails"] = 0
            s["kljucevi"] = []
            s["level"] = 0
            s["until"] = 0.0
            s["last_ok"] = now
            if bio:
                logger.warning("[MODEL_HEALTH] %s opet radi - vracen u rotaciju", model)
                _spremi(True)
            else:
                _spremi()
            return
        s["fail_total"] += 1
        s["fails"] += 1
        s["last_fail"] = now
        s["last_kind"] = str(vrsta)[:40]
        kt = str(kljuc)[-4:] or "?"
        if kt not in s["kljucevi"]:
            s["kljucevi"].append(kt)
        pokusni = s["until"] > 0 and now >= s["until"]
        prag = int(os.environ.get("BOOKLYFI_MODEL_PARK_PRAG", "8"))
        if pokusni or (s["fails"] >= prag and len(s["kljucevi"]) >= 2):
            s["level"] = min(int(s["level"]) + 1, 6)
            osnova = float(os.environ.get("BOOKLYFI_MODEL_PARK_MIN", "15"))
            min_ = min(osnova * (4 ** (s["level"] - 1)), 360.0)
            s["until"] = now + min_ * 60
            s["fails"] = 0
            s["kljucevi"] = []
            logger.warning(
                "[MODEL_HEALTH] %s parkiran %.0f min (razina %d, zadnji razlog: %s)",
                model, min_, s["level"], s["last_kind"],
            )
            _spremi(True)
        else:
            _spremi()


def pregled() -> str:
    with _LOCK:
        _ucitaj()
        now = time.time()
        redovi = []
        for m, s in sorted(_stanje.items()):
            if s["until"] > now:
                st = "PARKIRAN %.0f min" % ((s["until"] - now) / 60)
            elif s["until"] > 0:
                st = "pokusni poziv"
            else:
                st = "ok"
            redovi.append(
                "%-28s %-18s ok=%d neuspjeh=%d zadnja_vrsta=%s"
                % (m, st, s["ok_total"], s["fail_total"], s["last_kind"] or "-")
            )
        return "\n".join(redovi) or "(nema podataka)"


if __name__ == "__main__":
    print(pregled())
