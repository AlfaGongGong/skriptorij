"""F15: presretač svih poziva prema Google Generative Language API-ju.

Svaki poziv (requests.Session.request i urllib.request.urlopen) na
generativelanguage.googleapis.com upisuje se u logs/google_pozivi.jsonl:
  ts, dan_google (Pacific), kljuc (...xxxx), model, http, ms, tip, pozivatelj, tijelo (kod 4xx).
Na 200 OK briše lokalni dnevni cooldown modela ako ga tracker ima (Google je pustio).
Sve je u try/except — presretač nikad ne smije srušiti pravi poziv.
Gasi se s BOOKLYFI_GOOGLE_AUDIT=0.
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_LOG = Path(os.environ.get("BOOKLYFI_GOOGLE_AUDIT_LOG") or (_ROOT / "logs" / "google_pozivi.jsonl"))
_LOCK = threading.Lock()
_HOST = "generativelanguage.googleapis.com"
_MODEL_RX = re.compile(r"/models/([^:/?]+)")
_KEY_RX = re.compile(r"[?&]key=([^&]+)")
_INSTALIRANO = False
_PRESKOCI = (
    "google_audit.py", "/requests/", "/urllib/", "/urllib3/", "/asyncio/",
    "/concurrent/", "threading.py", "/http/client.py", "/ssl.py", "/site-packages/",
    "<frozen",
)
_MAX_LOG = 30 * 1024 * 1024


def _ukljuceno() -> bool:
    return os.environ.get("BOOKLYFI_GOOGLE_AUDIT", "1") != "0"


def _dan_google() -> str:
    try:
        from network.quota_tracker import dan_kvote

        return str(dan_kvote())
    except Exception:
        try:
            from datetime import datetime
            from zoneinfo import ZoneInfo

            return datetime.now(ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d")
        except Exception:
            return time.strftime("%Y-%m-%d")


def _dohvati_tracker():
    from network.quota_tracker import quota_tracker

    return quota_tracker


def _pozivatelj() -> str:
    try:
        f = sys._getframe(1)
        n = 0
        while f is not None and n < 60:
            fn = f.f_code.co_filename or ""
            if not any(s in fn for s in _PRESKOCI):
                try:
                    rel = os.path.relpath(fn, str(_ROOT)) if fn.startswith(str(_ROOT)) else os.path.basename(fn) or fn
                except Exception:
                    rel = fn
                return "%s:%s:%d" % (rel, f.f_code.co_name, f.f_lineno)
            f = f.f_back
            n += 1
    except Exception:
        pass
    # F15b: nijedan okvir izvan biblioteka — zapiši najbližih 5 koraka stoga
    try:
        f = sys._getframe(1)
        dijelovi = []
        while f is not None and len(dijelovi) < 5:
            fn = f.f_code.co_filename or ""
            if "google_audit.py" not in fn:
                dijelovi.append("%s:%s" % (os.path.basename(fn), f.f_code.co_name))
            f = f.f_back
        return "~" + "<".join(dijelovi)
    except Exception:
        return "?"


def _kljuc_iz(headers, url: str, params=None) -> str:
    try:
        if headers:
            for k, v in dict(headers).items():
                if str(k).lower() == "x-goog-api-key":
                    return str(v)
        if isinstance(params, dict) and params.get("key"):
            return str(params["key"])
        m = _KEY_RX.search(url or "")
        return m.group(1) if m else ""
    except Exception:
        return ""


def _je_generiranje(url: str) -> bool:
    return ":generateContent" in url or ":streamGenerateContent" in url


def _zapisi(rec: dict) -> None:
    try:
        with _LOCK:
            _LOG.parent.mkdir(parents=True, exist_ok=True)
            try:
                if _LOG.exists() and _LOG.stat().st_size > _MAX_LOG:
                    os.replace(str(_LOG), str(_LOG) + ".old")
            except Exception:
                pass
            with open(_LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _ocisti_cooldown(key: str, model: str, trk=None) -> bool:
    """Google je pustio poziv (200): obriši lokalni cooldown tog modela za taj ključ."""
    if not key or not model:
        return False
    try:
        if trk is None:
            trk = _dohvati_tracker()
        ocisceno = False
        for _prov, pq in list(getattr(trk, "_providers", {}).items()):
            with pq._lock:
                keys = list(pq._keys.items())
            for k, kq in keys:
                if k != key:
                    continue
                with kq._lock:
                    if kq._model_cd.pop(model, None) is not None:
                        ocisceno = True
        if ocisceno:
            try:
                trk._persist_cooldowns()
            except Exception:
                pass
        return ocisceno
    except Exception:
        return False


def _obradi(url: str, key: str, status: int, ms: int, greska: str = "", tijelo: str = "") -> None:
    try:
        if _HOST not in url:
            return
        m = _MODEL_RX.search(url)
        model = m.group(1) if m else "-"
        gen = _je_generiranje(url)
        rec = {
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            "dan_google": _dan_google(),
            "kljuc": ("..." + key[-4:]) if key else "?",
            "model": model,
            "http": status,
            "ms": ms,
            "tip": "gen" if gen else "ostalo",
            "pozivatelj": _pozivatelj(),
        }
        if greska:
            rec["greska"] = greska
        if tijelo and status >= 400:
            t = tijelo[:300]
            if key:
                t = t.replace(key, "...%s" % key[-4:])
            rec["tijelo"] = t
        if gen and status == 200 and _ocisti_cooldown(key, model):
            rec["cooldown_ocisten"] = True
        _zapisi(rec)
    except Exception:
        pass


def _instaliraj() -> bool:
    global _INSTALIRANO
    if _INSTALIRANO or not _ukljuceno():
        return _INSTALIRANO
    try:
        import requests

        if not getattr(requests.Session.request, "_f15", False):
            _orig = requests.Session.request

            def _request(self, method, url, *a, **kw):
                if _HOST not in str(url):
                    return _orig(self, method, url, *a, **kw)
                t0 = time.time()
                status, greska, tijelo = 0, "", ""
                try:
                    r = _orig(self, method, url, *a, **kw)
                    status = getattr(r, "status_code", 0) or 0
                    if status >= 400 and not kw.get("stream"):
                        try:
                            tijelo = r.text or ""
                        except Exception:
                            tijelo = ""
                    return r
                except BaseException as e:
                    status, greska = -1, type(e).__name__
                    raise
                finally:
                    _obradi(
                        str(url),
                        _kljuc_iz(kw.get("headers"), str(url), kw.get("params")),
                        status,
                        int((time.time() - t0) * 1000),
                        greska,
                        tijelo,
                    )

            _request._f15 = True
            requests.Session.request = _request
    except Exception:
        pass
    try:
        import urllib.error
        import urllib.request

        if not getattr(urllib.request.urlopen, "_f15", False):
            _orig_u = urllib.request.urlopen

            def _urlopen(url, *a, **kw):
                u = getattr(url, "full_url", None) or str(url)
                if _HOST not in u:
                    return _orig_u(url, *a, **kw)
                key = _kljuc_iz(getattr(url, "headers", None), u)
                t0 = time.time()
                status, greska = 0, ""
                try:
                    resp = _orig_u(url, *a, **kw)
                    status = getattr(resp, "status", None) or resp.getcode() or 0
                    return resp
                except urllib.error.HTTPError as e:
                    status = e.code
                    raise
                except BaseException as e:
                    status, greska = -1, type(e).__name__
                    raise
                finally:
                    _obradi(u, key, status, int((time.time() - t0) * 1000), greska)

            _urlopen._f15 = True
            urllib.request.urlopen = _urlopen
    except Exception:
        pass
    _INSTALIRANO = True
    return True
