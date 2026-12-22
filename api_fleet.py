# ============================================================================
# API FLEET MANAGER V12.0 — api_fleet.py
#
# V12.0: Reintegrisan QuotaTracker — per-key i per-provider praćenje:
#   • RPM (klizni 60s prozor), RPD (dnevni), TPD (dnevni tokeni)
#   • Cooldown po ključu (RPM 429 → Retry-After ili profil default)
#   • Cooldown dnevne kvote (RPD iscrpljen → do slijedećeg reseta)
#   • Provider-level cooldown (IP ban ili globalni 429)
#   • Greške po HTTP kodu praćene i u KeyState i u QuotaTracker
#   • get_best_key() sada poštuje availability iz QuotaTracker-a
#
# FIX 19.05.2026:
#   • GOOGLE_MODEL_POOL ažuriran — mrtvi modeli uklonjeni, živi dodani
#   • analyze_response: parsira retryDelay iz Google JSON body-a
#   • Ako nema retryDelay ali je RESOURCE_EXHAUSTED — cooldown do ponoći UTC
# ============================================================================

import atexit
import contextlib
import json
import logging
import os
import threading
import time
from pathlib import Path

from config.system_logger import syslog
from config.ai_config import AKTIVNI_PROVIDERI
from network.quota_tracker import quota_tracker

logger = logging.getLogger(__name__)

_STATE_DEBOUNCE_INTERVAL = 30.0

_active_fleet = None


def register_active_fleet(fleet):
    global _active_fleet
    _active_fleet = fleet


def get_active_fleet():
    return _active_fleet


_SHARED_FLEET_LOCK = threading.Lock()


def get_shared_fleet(config_path=None, state_path=None):
    """S03/R18e-2: jedan zajednicki FleetManager po procesu. Vraca vec registriranu flotu;
    ako je nema, stvara je i registrira. Svaki novi objekt ucitava config, registrira atexit
    i pise isti api_state.json (zadnji pisac pobjedjuje), pa se kreira samo kad nema nijednog."""
    global _active_fleet
    with _SHARED_FLEET_LOCK:
        if _active_fleet is not None:
            return _active_fleet
        if config_path is None:
            try:
                from config.settings import CONFIG_PATH as config_path
            except Exception:
                config_path = "dev_api.json"
        kw = {"state_path": state_path} if state_path is not None else {}
        _active_fleet = FleetManager(config_path=config_path, **kw)
        return _active_fleet


# FIX #11: unificirano s config.ai_config.PROVIDER_PRIORITY.
# Bilo je duplo definirano — sada samo alias.
try:
    from config.ai_config import PROVIDER_PRIORITY as ROLE_PREFERRED_PROVIDERS
except ImportError:
    # Fallback ako ai_config ne radi
    ROLE_PREFERRED_PROVIDERS = {
        "LEKTOR": [
            "GEMINI",
            "MISTRAL",
            "COHERE",
            "SAMBANOVA",
            "TOGETHER",
            "CHUTES",
            "GITHUB",
        ],
        "KOREKTOR": ["GROQ", "CEREBRAS", "GEMINI", "MISTRAL", "GITHUB"],
        "PREVODILAC": ["GROQ", "CEREBRAS", "SAMBANOVA", "GEMINI", "MISTRAL", "GITHUB"],
        "VALIDATOR": ["GROQ", "CEREBRAS", "GEMINI", "MISTRAL", "GITHUB"],
        "ANALIZA": ["GEMINI", "GROQ", "CEREBRAS", "TOGETHER", "GITHUB"],
        "GUARDIAN": ["GEMINI", "MISTRAL", "COHERE", "SAMBANOVA", "GITHUB"],
        "POLISH": ["GEMINI", "MISTRAL", "COHERE", "TOGETHER", "GITHUB"],
        "SCORER": ["GEMINI", "MISTRAL", "OPENROUTER", "GITHUB"],
    }

PROVIDER_ORDER = [
    "GEMINI",
    "MISTRAL",
    "COHERE",
    "SAMBANOVA",
    "TOGETHER",
    "FIREWORKS",
    "CHUTES",
    "GROQ",
    "CEREBRAS",
    "HUGGINGFACE",
    "KLUSTER",
    "OPENROUTER",
    "GITHUB",
    "GEMMA",
]


def _je_sadrzajni_razlog(reason: str) -> bool:
    """Sadrzajni blok (safety/prohibited): isti sadrzaj daje isti rezultat na svakom kljucu,
    pa kljuc nije kriv i ne smije se kazniti."""
    r = (reason or "").upper()
    return any(m in r for m in ("PROHIBITED_CONTENT", "SAFETY", "RECITATION", "CONTENT_FILTER",
                                      "BLOCKLIST", "SPII", "BLOCKREASON", "OTHER"))


def _tekst_greske(body) -> str:
    """Cijelo tijelo greske kao mala slova (poruka, status, detalji, quotaId)."""
    try:
        err = body.get("error", body) if isinstance(body, dict) else body
        return json.dumps(err, ensure_ascii=False).lower()
    except Exception:
        return str(body).lower()


_PACIFIK_REZERVA_JAVLJENA = False


def _pacifik_utc_pomak_h(utc_sada) -> int:
    """S03/R18e-8: pomak America/Los_Angeles od UTC bez tzdata: -7 (PDT) od 2. nedjelje u
    ozujku 10:00 UTC do 1. nedjelje u studenom 09:00 UTC, inace -8 (PST)."""
    import datetime

    utc = datetime.timezone.utc
    g = utc_sada.year

    def n_ta_nedjelja(mj, n):
        d = datetime.date(g, mj, 1)
        d += datetime.timedelta(days=(6 - d.weekday()) % 7)
        return d + datetime.timedelta(weeks=n - 1)

    pocetak = datetime.datetime.combine(n_ta_nedjelja(3, 2), datetime.time(10, 0), tzinfo=utc)
    kraj = datetime.datetime.combine(n_ta_nedjelja(11, 1), datetime.time(9, 0), tzinfo=utc)
    return -7 if pocetak <= utc_sada < kraj else -8


def _sekunde_do_ponoci_pacifika() -> float:
    """Google resetira dnevnu kvotu u ponoc po America/Los_Angeles (ne UTC)."""
    import datetime

    utc = datetime.timezone.utc
    try:
        from zoneinfo import ZoneInfo

        sada = datetime.datetime.now(ZoneInfo("America/Los_Angeles"))
    except Exception:
        # S03/R18e-8: nema zoneinfo/tzdata (cesto na Androidu): racunaj pomak rucno, ne UTC
        global _PACIFIK_REZERVA_JAVLJENA
        if not _PACIFIK_REZERVA_JAVLJENA:
            _PACIFIK_REZERVA_JAVLJENA = True
            logger.warning("[FleetManager] zoneinfo/tzdata nedostaje — ponoc Pacifika racunam rucno (pip install tzdata)")
        _u = datetime.datetime.now(utc)
        sada = _u.astimezone(datetime.timezone(datetime.timedelta(hours=_pacifik_utc_pomak_h(_u))))
    ponoc = (sada + datetime.timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return (ponoc.astimezone(utc) - sada.astimezone(utc)).total_seconds() + 60.0


def _parse_trajanje_s(val):
    """S03/R18e-9: '30', '30.5', '2m59.5s', '1h2m3s', '500ms' -> sekunde; None ako se ne moze."""
    import re as _re

    if val is None:
        return None
    s = str(val).strip().lower()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        pass
    m = _re.fullmatch(
        r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m(?!s))?(?:(\d+(?:\.\d+)?)s)?(?:(\d+(?:\.\d+)?)ms)?",
        s,
    )
    if not m or not any(m.groups()):
        return None
    h, mi, se, ms = (float(x) if x else 0.0 for x in m.groups())
    return h * 3600.0 + mi * 60.0 + se + ms / 1000.0


def _check_body_content(provider: str, body) -> tuple:
    """
    FIX: Provjeri je li 200 OK odgovor STVARNO koristan.
    Vraća (is_valid: bool, reason: str).

    GEMMA/GEMINI vraćaju 200 s:
      - prazan content (content=null, reasoning_content popunjen) — reasoning model
      - finishReason=PROHIBITED_CONTENT — safety filter
      - finishReason=MAX_TOKENS/LENGTH — odrezan odgovor
    """
    if not isinstance(body, dict):
        return True, ""  # ne možemo provjeriti, tretiraj kao OK

    prov_u = provider.upper()

    # Gemini/GEMMA native format
    if prov_u in ("GEMINI", "GEMMA"):
        candidates = body.get("candidates", [])
        if not candidates:
            _pf = body.get("promptFeedback")
            _br = _pf.get("blockReason") if isinstance(_pf, dict) else None
            if _br:
                return False, f"blokiran prompt (blockReason={_br})"
            return False, "nema candidates"
        cand = candidates[0]
        finish = (cand.get("finishReason") or "").upper()
        if finish == "PROHIBITED_CONTENT":
            return False, "PROHIBITED_CONTENT"
        if finish == "SAFETY":
            return False, "SAFETY"
        if finish == "RECITATION":
            return False, "RECITATION"
        # Provjeri ima li content.parts s tekstom
        content = cand.get("content", {})
        parts = content.get("parts", []) if isinstance(content, dict) else []
        has_text = any(isinstance(p, dict) and p.get("text") for p in parts)
        if not has_text:
            return False, f"prazan content (finish={finish or '?'})"
        if finish == "MAX_TOKENS":
            return False, "MAX_TOKENS (odrezano)"
        return True, ""

    # OpenAI-compat format (GROQ, NVIDIA, CLOUDFLARE, MISTRAL, ...)
    choices = body.get("choices", [])
    if not choices:
        return False, "nema choices"
    choice = choices[0]
    finish = (choice.get("finish_reason") or "").lower()
    if finish == "content_filter":
        return False, "content_filter"
    msg = choice.get("message", {})
    content = msg.get("content") if isinstance(msg, dict) else None

    # Reasoning modeli (muse-glimmer, nemotron): content=null, reasoning_content popunjen
    if not content or not str(content).strip():
        reasoning = msg.get("reasoning_content") if isinstance(msg, dict) else None
        if reasoning:
            return False, "reasoning-only (content=null)"
        return False, "prazan content"

    if finish == "length":
        return False, "length (odrezano)"

    return True, ""


def _503_hladjenje_s() -> float:
    """P01 (R18e-1): sekunde izbacivanja kljuca iz odabira nakon HTTP 503. 503 je kapacitet
    MODELA, ne kvar kljuca, pa je zadano 0 (ne hladi). Staro ponasanje: BOOKLYFI_503_KEY_HLADJENJE_S=60."""
    try:
        return max(0.0, float(os.environ.get("BOOKLYFI_503_KEY_HLADJENJE_S", "0") or 0))
    except ValueError:
        return 0.0


def _bez_503_hladnih(keys: list, now: float) -> list:
    h = _503_hladjenje_s()
    if h <= 0:
        return keys
    return [k for k in keys if (now - getattr(k, "_last_503_time", 0)) >= h]


class KeyState:
    """Stanje jednog API ključa — sadrži samo pozivne brojače."""

    def __init__(self, key: str, provider: str, saved: dict = None):
        self.key = key
        self.provider = provider.upper()
        s = saved or {}

        self.total_requests: int = (
            0  # FIX: pozivi se ne cuvaju izmedju sesija, uvijek 0 na startu
        )
        self.last_used: float = s.get("last_used", 0.0)

        self.calls_ok: int = s.get("calls_ok", 0)
        self._last_503_time: float = 0.0  # FIX sve_fix: zadnji 503 timestamp
        self.calls_failed: int = s.get("calls_failed", 0)
        self.calls_rejected: dict = {
            int(k): int(v)
            for k, v in s.get("calls_rejected", {}).items()
            if str(k).lstrip("-").isdigit()
        }

    @property
    def available(self) -> bool:
        ok, reason = quota_tracker.is_key_available(self.provider, self.key)
        if not ok:
            logger.debug(
                "[FleetManager] %s ...%s nedostupan: %s",
                self.provider,
                self.key[-4:],
                reason,
            )
        return ok

    def quota_info(self) -> dict:
        pq = quota_tracker._get_provider(self.provider)
        if not pq:
            return {}
        kq = pq.get_key(self.key)
        return kq.to_status_dict() if kq else {}

    @property
    def success_rate(self) -> float:
        total = self.calls_ok + self.calls_failed + sum(self.calls_rejected.values())
        if total == 0:
            return 1.0
        return round(self.calls_ok / total, 4)

    @property
    def masked(self) -> str:
        if len(self.key) <= 8:
            return "***"
        return self.key[:4] + "…" + self.key[-4:]

    def to_dict(self) -> dict:
        return {
            "total_requests": self.total_requests,
            "last_used": self.last_used,
            "calls_ok": self.calls_ok,
            "calls_failed": self.calls_failed,
            "calls_rejected": {str(k): v for k, v in self.calls_rejected.items()},
        }

    def to_ui_dict(self) -> dict:
        qi = self.quota_info()
        return {
            "key": self.masked,
            "masked": self.masked,
            "available": self.available,
            "success_rate": self.success_rate,
            "calls_ok": self.calls_ok,
            "calls_failed": self.calls_failed,
            "calls_rejected": {str(k): v for k, v in self.calls_rejected.items()},
            "total_requests": self.total_requests,
            "rpm": qi.get("rpm_current", 0),
            "rpm_safe": qi.get("rpm_safe", 0),
            "rpd": qi.get("rpd_current", 0),
            "rpd_safe": qi.get("rpd_safe", 0),
            "tpd": qi.get("tpd_current", 0),
            "cooldown_s": qi.get("cooldown_s", 0.0),
            "cooldown_reason": qi.get("cooldown_reason", ""),
        }


class FleetManager:
    """V12.0 Fleet Manager."""

    def __init__(self, config_path="dev_api.json", state_path="api_state.json"):
        self.config_path = Path(config_path)
        if str(state_path) == "api_state.json":
            # S03/R18e-2: zadani put ne ovisi o cwd (isto mjesto kao dosad kad se pokrece iz korijena repoa)
            state_path = Path(__file__).resolve().parent / "api_state.json"
        self.state_path = Path(state_path)
        self.lock = threading.Lock()
        self.fleet: dict = {}
        self.resolved_models: dict = {}
        self._rr_index: dict = {}
        self._last_call: dict = {}

        self._last_save_time: float = 0.0
        self._dirty: bool = False
        self._save_lock = threading.Lock()
        self._debounce_timer: threading.Timer | None = None

        self._load_config()
        self._resolve_models()
        atexit.register(self._flush_pri_izlazu)

    def _flush_pri_izlazu(self):
        try:
            self.flush_now()
        except Exception:
            pass

    def _load_config(self):
        try:
            raw = json.loads(self.config_path.read_text("utf-8"))
            logger.debug("[FleetManager] Konfiguracija učitana iz %s", self.config_path)
        except Exception as e:
            if self.fleet:
                logger.error(
                    "[FleetManager] Konfiguracija nečitljiva (%s): %s — zadržavam staru flotu",
                    self.config_path,
                    e,
                )
                return
            logger.warning(
                "[FleetManager] Nije moguće učitati konfiguraciju (%s): %s — flota prazna",
                self.config_path,
                e,
            )
            raw = {}
        try:
            saved = json.loads(self.state_path.read_text("utf-8"))
            logger.debug(
                "[FleetManager] Stanje ključeva učitano iz %s", self.state_path
            )
        except Exception:
            saved = {}

        # GEMMA i GEMINI su odvojeni servisi — svaki ima svoj pool ključeva.
        # Vidi reviziju 2026-10-19. Ne spajamo ih više.
        # Fallback: ako GEMMA nema vlastite ključeve, koristi GEMINI
        # (backward compat za stare konfiguracije bez odvojenog GEMMA poola).
        if "GEMINI" in raw and "GEMMA" in AKTIVNI_PROVIDERI:

            def _as_key_list(v):
                if isinstance(v, list):
                    return [k for k in v if isinstance(k, str) and k.strip()]
                if isinstance(v, dict):
                    out = []
                    for kk, vv in v.items():
                        if isinstance(vv, dict) and "key" in vv:
                            out.append(vv["key"])
                        elif isinstance(vv, str):
                            out.append(vv)
                        else:
                            out.append(kk)
                    return [k for k in out if isinstance(k, str) and k.strip()]
                return []

            _gemini_list = _as_key_list(raw["GEMINI"])
            _gemma_list = _as_key_list(raw.get("GEMMA"))
            if _gemma_list:
                # GEMMA ima svoj pool — koristi samo njega
                raw["GEMMA"] = _gemma_list
                logger.info(  # F10
                    "[FleetManager] GEMMA pool: %d vlastitih ključeva (odvojeno od GEMINI %d)",
                    len(_gemma_list),
                    len(_gemini_list),
                )
            else:
                # Backward compat: GEMMA nema svoje ključeve → dijeli GEMINI
                raw["GEMMA"] = list(_gemini_list)
                logger.info(  # F10: vidljivo pri startu
                    "[FleetManager] GEMMA pool: %d ključeva (dijeli GEMINI ključeve; "
                    "per-key semafor sprječava istovremeno korištenje)",
                    len(_gemini_list),
                )

        self.fleet = {}
        self._rr_index = {}

        for prov, data in raw.items():
            prov_u = prov.upper()
            if prov_u in {"EPUB_BACKGROUND", "PROXIES", "PROXIES_OFF"}:
                continue
            if prov_u not in AKTIVNI_PROVIDERI:
                logger.info("[FleetManager] %s ugašen (aktivni: %s), preskačem", prov_u, ",".join(AKTIVNI_PROVIDERI))
                continue
            self.fleet[prov_u] = []
            self._rr_index[prov_u] = 0

            key_list = []
            if isinstance(data, list):
                key_list = [k.strip() for k in data if isinstance(k, str) and k.strip()]
            elif isinstance(data, dict):
                for k, v in data.items():
                    if isinstance(v, dict) and "key" not in v:
                        key_list.append(k.strip())
                    elif isinstance(v, dict) and "key" in v:
                        key_list.append(v["key"].strip())
                    elif isinstance(v, str) and v.strip():
                        key_list.append(v.strip())

            _kh_stanje = __import__("network.quota_tracker", fromlist=["_kh"])._kh  # M05B_KVOTE (R4-12/R6-18)
            prov_saved = saved.get(prov_u, {})
            for k_str in key_list:
                self.fleet[prov_u].append(
                    KeyState(k_str, prov_u, prov_saved.get(_kh_stanje(k_str)) or prov_saved.get(k_str))
                )
            logger.info(
                "[FleetManager] %s: %d ključ(a) učitan(o)", prov_u, len(key_list)
            )
            syslog.info(
                "[FleetManager] %s: %d ključ(a) učitan(o)", prov_u, len(key_list)
            )

        quota_tracker.initialize_from_fleet(self.fleet)
        syslog.info("[FleetManager] QuotaTracker inicijaliziran iz flote")

    def _resolve_models(self):
        from network.model_discovery import FALLBACK_MODELS

        self.resolved_models = dict(FALLBACK_MODELS)

    def _save_state(self):
        with self._save_lock:
            self._dirty = True
            now = time.time()
            elapsed = now - self._last_save_time
            if elapsed >= _STATE_DEBOUNCE_INTERVAL:
                self._flush_state()
            else:
                if self._debounce_timer is None or not self._debounce_timer.is_alive():
                    remaining = _STATE_DEBOUNCE_INTERVAL - elapsed
                    self._debounce_timer = threading.Timer(
                        remaining, self._flush_state_safe
                    )
                    self._debounce_timer.daemon = True
                    self._debounce_timer.start()

    def _flush_state(self):
        if not self._dirty:
            return
        _kh_stanje = __import__("network.quota_tracker", fromlist=["_kh"])._kh  # M05B_KVOTE (R4-12/R6-18)
        state = {
            p: {_kh_stanje(ks.key): ks.to_dict() for ks in keys} for p, keys in self.fleet.items()
        }
        try:
            from utils.file_utils import atomic_write_json as _awj

            _awj(self.state_path, state)
            self._last_save_time = time.time()
            self._dirty = False
            logger.debug("[FleetManager] Stanje flushed u %s", self.state_path)
        except Exception as e:
            logger.error(
                "[FleetManager] Nije moguće snimiti stanje u %s: %s", self.state_path, e
            )

    def _flush_state_safe(self):
        with self._save_lock:
            self._flush_state()

    def flush_now(self):
        with self._save_lock:
            if self._debounce_timer:
                self._debounce_timer.cancel()
                self._debounce_timer = None
            self._flush_state()

    def reload(self):
        self.flush_now()  # R6-12: brojaci se spreme prije ponovnog citanja
        with self.lock:
            stara = self.fleet
            self._load_config()
            self._resolve_models()
            nova = self.fleet
        # S03/R6-6: discovery nit je cuvala referencu na STARI rjecnik flote
        if nova is not stara:
            try:
                from network import model_discovery as _md

                if _md._FLEET_REF.get("fleet") is stara:
                    _md.start_background_discovery(nova)
            except Exception:
                logger.debug("[FleetManager] discovery nije preusmjeren na novu flotu")

    def get_active_model(self, provider_upper: str, static_fallback: str = "") -> str:
        from network.model_discovery import (
            get_cached_model,
            get_cached_model_list,
            get_dead_models,
            trigger_rediscover_background,
        )

        prov = provider_upper.upper()
        dead = get_dead_models(prov)

        discovered = get_cached_model(prov)
        if discovered and discovered not in dead:
            return discovered

        # Cached "best" model je mrtav (ili nema ga) -- probaj ostale
        # kandidate iz otkrivene liste prije pada na staticki fallback.
        for candidate in get_cached_model_list(prov):
            if candidate not in dead:
                return candidate

        fallback = self.resolved_models.get(prov, "") or static_fallback
        if not fallback:
            try:
                from config.ai_config import MODEL_MAP as _MM

                fallback = _MM.get(prov, "")
            except Exception:
                logger.debug("[FleetManager] MODEL_MAP nije dostupan", exc_info=True)
        if fallback and fallback not in dead:
            return fallback

        # Sve sto znamo o ovom provajderu je mrtvo -- okini pozadinski
        # rediscover umjesto da tiho vracamo isti mrtvi ID zauvijek.
        try:
            key = self.peek_key(prov)  # S03/R6-9: bez pomaka kotaca kljuceva
            if key:
                trigger_rediscover_background(prov, key)
        except Exception:
            logger.debug("[FleetManager] ponovno otkrivanje modela nije pokrenuto", exc_info=True)
        return fallback

    def get_best_key(self, provider: str):
        # FIX #6: uklonjen mrtav kod (503 filter koji se odmah preglašavao).
        # Filter 503-hladnih ključeva je integriran unutar lock bloka.
        prov_u = provider.upper()
        now = time.time()
        with self.lock:
            keys = self.fleet.get(prov_u, [])
            if not keys:
                # FIX 2026-09-26: DEBUG umjesto WARNING
                logger.debug(
                    "[FleetManager] get_best_key(%s): nema ključeva u floti", prov_u
                )
                return None

            # FIX #6: 503 filter unutar lock-a
            keys = _bez_503_hladnih(keys, now)
            if not keys:
                logger.warning(
                    "[FleetManager] %s: svi ključevi 503-hladni (<%.0fs)", prov_u, _503_hladjenje_s()
                )
                return None

            available = [ks for ks in keys if ks.available]
            if not available:
                reasons = []
                for ks in keys:
                    ok, reason = quota_tracker.is_key_available(prov_u, ks.key)
                    reasons.append(f"...{ks.key[-4:]}: {reason}")
                syslog.warning(
                    "[FleetManager] %s: svi ključevi nedostupni — %s",
                    prov_u,
                    " | ".join(reasons),
                )
                logger.debug(
                    "[FleetManager] get_best_key(%s): svi ključevi nedostupni (%d ključ(a))",
                    prov_u,
                    len(keys),
                )
                return None

            # RR rotacija s monotonim brojačem — ne ovisi o len(available).
            # Prethodni kod: index = rr % len(available) pa novi_rr = (index+1) % len(available)
            # Problem: kad available raste/pada (cooldown dolazi/odlazi) wraparound skoči
            # na isti ključ više puta uzastopno. Rješenje: rr je monotoni brojač,
            # biramo available[rr % len(available)] i inkrementujemo za 1.
            rr = self._rr_index.get(prov_u, 0)
            idx = rr % len(available)
            chosen = available[idx]
            self._rr_index[prov_u] = rr + 1
            logger.debug(
                "[FleetManager] get_best_key(%s): odabran ...%s (success_rate=%.2f, %d/%d dostupno)",
                prov_u,
                chosen.key[-4:],
                chosen.success_rate,
                len(available),
                len(keys),
            )
            syslog.debug(
                "[FleetManager] get_best_key(%s): odabran ...%s (sr=%.2f, %d/%d dostupno)",
                prov_u,
                chosen.key[-4:],
                chosen.success_rate,
                len(available),
                len(keys),
            )
            return chosen.key

    def peek_key(self, provider: str):
        """S03/R6-9: prvi dostupan kljuc; NE pomice kotac (za pozadinske provjere)."""
        prov_u = provider.upper()
        now = time.time()
        with self.lock:
            for ks in _bez_503_hladnih(self.fleet.get(prov_u, []), now):
                if ks.available:
                    return ks.key
        return None

    def has_available_key(self, provider: str) -> bool:
        """Je li ima dostupan ključ; NE pomiče kotač (za provjere prije stvarnog odabira)."""
        prov_u = provider.upper()
        now = time.time()
        with self.lock:
            keys = self.fleet.get(prov_u, [])
            keys = _bez_503_hladnih(keys, now)
            return any(ks.available for ks in keys)


    def record_request(self, provider: str, key: str):
        """Zabilježi POKUŠAJ poziva (ne uspjeh). S03/R18e-7: pod lockom kao ostale metode."""
        prov_u = provider.upper()
        with self.lock:
            for ks in self.fleet.get(prov_u, []):
                if ks.key == key:
                    ks.total_requests += 1
                    ks.last_used = time.time()
                    return

    def record_success(self, provider: str, key: str):
        """Zabilježi USPJEŠAN poziv. S03/R18e-7: pod lockom."""
        prov_u = provider.upper()
        with self.lock:
            for ks in self.fleet.get(prov_u, []):
                if ks.key == key:
                    ks.calls_ok += 1
                    return

    def record_failure(self, provider: str, key: str):
        """Zabilježi neuspješan poziv (total_requests je već brojao record_request). S03/R18e-7: pod lockom."""
        prov_u = provider.upper()
        with self.lock:
            for ks in self.fleet.get(prov_u, []):
                if ks.key == key:
                    ks.calls_failed += 1
                    return

    def record_usage(
        self, provider: str, key: str, req_count: int = 1, success: bool = True
    ):
        prov_u = provider.upper()
        with self.lock:
            ks = self._find_key(prov_u, key)
            if not ks:
                return
            if success:
                ks.calls_ok += req_count
            else:
                ks.calls_failed += 1
        self._save_state()

    def record_network_failure(self, provider: str, key: str):
        prov_u = provider.upper()
        with self.lock:
            ks = self._find_key(prov_u, key)
            if ks:
                ks.calls_failed += 1
        self._save_state()

    def analyze_response(
        self, provider: str, key: str, status_code: int, headers, body=None, model=None
    ):
        """
        Ažurira pozivne brojače ključa prema HTTP status kodu.
        Poziva QuotaTracker koji upravlja cooldown-om i kvotama.
        """
        prov_u = provider.upper()

        # Izvuci tokene iz body-a
        # OpenAI-compat format:  body["usage"]["total_tokens"] / prompt_tokens + completion_tokens
        # Gemini native format:  body["usageMetadata"]["totalTokenCount"]
        tokens = 0
        if isinstance(body, dict):
            usage = body.get("usage", {})
            if isinstance(usage, dict):
                tokens = int(usage.get("total_tokens", 0) or 0)
                if tokens == 0:
                    tokens = int(
                        (usage.get("prompt_tokens") or 0)
                        + (usage.get("completion_tokens") or 0)
                    )
            if tokens == 0:
                # Gemini native API
                meta = body.get("usageMetadata", {})
                if isinstance(meta, dict):
                    tokens = int(meta.get("totalTokenCount", 0) or 0)

        # Izvuci Retry-After iz headera
        retry_after = None
        if headers and status_code >= 400:  # S03/R18e-9: samo za greske; ne staje na necitljivom zaglavlju
            for hdr in ("Retry-After", "retry-after", "x-ratelimit-reset-requests"):
                val = headers.get(hdr)
                if val:
                    _p_ra = _parse_trajanje_s(val)
                    if _p_ra is not None:
                        retry_after = _p_ra
                        break

        # FIX: Google Gemini ne šalje Retry-After header za RPD — šalje retryDelay u JSON body-u
        # Format: {"error": {"details": [{"retryDelay": "86400s"}]}}
        if retry_after is None and status_code == 429 and isinstance(body, dict):
            try:
                details = body.get("error", {}).get("details", [])
                for d in details:
                    rd = d.get("retryDelay", "")
                    if rd and isinstance(rd, str) and rd.endswith("s"):
                        _retry_val = float(rd[:-1])
                        # 2026-10-23 FIX: Google moze poslati retryDelay 36564s (10h)
                        # za RPM ili TPM burst, ne samo RPD. Ne blokiraj kljuceve 10h
                        # bez eksplicitne RPD oznake u message-u. Ovo je dovelo do
                        # 2x 12h blokade svih kljuceva 23.10.2026.
                        if _retry_val > 3600:
                            _err_msg_check = _tekst_greske(body)
                            _is_rpd_hint = (
                                "rpd" in _err_msg_check
                                or "per day" in _err_msg_check
                                or "perday" in _err_msg_check
                                or "daily" in _err_msg_check
                                or "po danu" in _err_msg_check
                            )
                            if _is_rpd_hint:
                                retry_after = _retry_val
                                logger.warning(
                                    "[FleetManager] %s ...%s retryDelay %.0fs "
                                    "(RPD eksplicitno) — cooldown %.1fh",
                                    prov_u,
                                    key[-4:],
                                    _retry_val,
                                    _retry_val / 3600,
                                )
                            else:
                                retry_after = 60.0
                                logger.warning(
                                    "[FleetManager] %s ...%s retryDelay %.0fs "
                                    "(>1h, nije RPD) — RPM 60s (sprecena 10h blokada)",
                                    prov_u,
                                    key[-4:],
                                    _retry_val,
                                )
                        else:
                            retry_after = _retry_val
                            logger.info(
                                "[FleetManager] %s ...%s retryDelay iz body-a: %.0fs",
                                prov_u,
                                key[-4:],
                                retry_after,
                            )
                        break
            except Exception:
                logger.debug("[FleetManager] retryDelay nije citljiv", exc_info=True)

            # Ako je RESOURCE_EXHAUSTED bez retryDelay — ne znamo je li RPM ili RPD.
            # 2026-10-23 FIX: Google za RPM 429 salje SAMO
            # "Resource has been exhausted (e.g. check quota)." bez retryDelay.
            # NIKAD ne pretpostavljaj RPD (24h) samo na osnovu streak-a — to je
            # dovelo do 12h blokade svih kljuceva 23.10.2026.
            # RPD SAMO ako Google eksplicitno kaze "rpd", "daily", "per day",
            # ili retry_after > 3600 (1h).
            if retry_after is None:
                err_msg = _tekst_greske(body)
                err_status = str(body.get("error", {}).get("status", "").lower())
                if "resource_exhausted" in err_status or "quota" in err_msg:
                    # Eksplicitna RPD detekcija
                    _is_explicit_rpd = (
                        "rpd" in err_msg
                        or "per day" in err_msg
                        or "perday" in err_msg
                        or "daily" in err_msg
                        or "po danu" in err_msg
                    )
                    if _is_explicit_rpd:
                        # Google je rekao RPD — cooldown do ponoci UTC
                        retry_after = _sekunde_do_ponoci_pacifika()
                        logger.warning(
                            "[FleetManager] %s ...%s RPD iscrpljen (eksplicitno) "
                            "— cooldown do ponoci Pacifika %.1fh",
                            prov_u,
                            key[-4:],
                            retry_after / 3600,
                        )
                        syslog.warning(
                            "[FleetManager] %s ...%s RPD iscrpljen — cooldown %.1fh",
                            prov_u,
                            key[-4:],
                            retry_after / 3600,
                        )
                    else:
                        # Nije eksplicitno RPD — uvek RPM 60s
                        retry_after = 60.0
                        logger.info(
                            "[FleetManager] %s ...%s 429 bez RPD oznake "
                            "— RPM cooldown 60s",
                            prov_u,
                            key[-4:],
                        )

                # FIX 21.05.2026: RATE_LIMIT_EXCEEDED (RPM 429) — nema retryDelay ni header.
                # Gemini šalje ovaj status za RPM prekoračenje. Bez cooldowna → burst → 401 ban.
                # Koristimo cooldown_429_s iz profila (12s za Gemini).
                elif "rate_limit_exceeded" in err_status or "rate limit" in err_msg:
                    try:
                        from config.ai_config import get_cooldown_429

                        retry_after = get_cooldown_429(prov_u)
                    except Exception:
                        retry_after = 15.0
                    logger.info(
                        "[FleetManager] %s ...%s RATE_LIMIT_EXCEEDED bez retryDelay "
                        "— cooldown iz profila: %.0fs",
                        prov_u,
                        key[-4:],
                        retry_after,
                    )
                    syslog.warning(
                        "[FleetManager] %s ...%s RPM 429 RATE_LIMIT_EXCEEDED "
                        "— cooldown %.0fs",
                        prov_u,
                        key[-4:],
                        retry_after,
                    )

        # L33: dnevni limit jednog modela -> cooldown samo tog modela, ne cijelog ključa
        _model_limit = False
        if status_code == 429 and model and prov_u in ("GEMINI", "GEMMA"):
            try:
                _model_limit = quota_tracker.obradi_429_model(prov_u, key, model, body)
            except Exception:
                logger.exception("[L33] obradi_429_model")

        # QuotaTracker — cooldown, kvote, tokeni
        quota_tracker.record_response(
            provider=prov_u,
            key=key,
            status_code=status_code,
            tokens=tokens,
            retry_after=retry_after,
            headers=headers,
            model=model,
            model_limit=_model_limit,
        )

        with self.lock:
            ks = self._find_key(prov_u, key)
            if not ks:
                return

            if status_code == 200:
                # 2026-10-22: resetuj RPM streak na uspjeh
                _streak_key = f"_rpm_429_streak_{key[-4:]}"
                if hasattr(self, _streak_key):
                    setattr(self, _streak_key, 0)
                # FIX: provjeri je li odgovor STVARNO koristan.
                # Reasoning modeli (muse-glimmer) vraćaju content=null.
                # Gemini vraća finishReason=PROHIBITED_CONTENT.
                _valid, _reason = _check_body_content(prov_u, body)
                if not _valid:
                    _sadrzajni = _je_sadrzajni_razlog(_reason)
                    if not _sadrzajni:
                        ks.calls_failed += 1
                    ks.last_used = time.time()
                    logger.warning(
                        "[FleetManager] %s ...%s → 200 ali nevalidan: %s (failed=%d)",
                        prov_u,
                        key[-4:],
                        _reason,
                        ks.calls_failed,
                    )
                    syslog.warning(
                        "[FleetManager] %s ...%s → 200 ali nevalidan: %s",
                        prov_u,
                        key[-4:],
                        _reason,
                    )
                    try:
                        # (globalni import vec postoji)
                        # FIX #8: ispravni pozivi — set_key_cooldown postoji,
                        # record_error na QuotaTracker ne postoji.
                        # 2026-10-24 FIX A: MAX_TOKENS/length ne cooldownira kljuc
                        _is_trunc = (
                            "MAX_TOKENS" in _reason
                            or "length" in _reason.lower()
                            or "truncat" in _reason.lower()
                        )
                        if not _is_trunc and not _sadrzajni:
                            quota_tracker.set_key_cooldown(prov_u, key, 90.0, _reason)
                        logger.debug(
                            "[FleetManager] %s ...%s nevalidan 200 — cooldown 90s (%s)",
                            prov_u,
                            key[-4:],
                            _reason,
                        )
                    except Exception as e:
                        logger.debug(
                            "[FleetManager] neuspjelo postavljanje cooldowna: %s", e
                        )
                else:
                    ks.calls_ok += 1
                    logger.debug(
                        "[FleetManager] %s ...%s → 200 OK (ok=%d, tokeni=%d)",
                        prov_u,
                        key[-4:],
                        ks.calls_ok,
                        tokens,
                    )
                    syslog.debug(
                        "[FleetManager] %s ...%s → 200 OK (ok=%d, tokeni=%d)",
                        prov_u,
                        key[-4:],
                        ks.calls_ok,
                        tokens,
                    )
            elif status_code >= 500:
                ks.calls_failed += 1
                if status_code == 503:
                    ks._last_503_time = time.time()
                logger.warning(
                    "[FleetManager] %s ...%s → %d server error (failed=%d)",
                    prov_u,
                    key[-4:],
                    status_code,
                    ks.calls_failed,
                )
                syslog.warning(
                    "[FleetManager] %s ...%s → %d server error (failed=%d)",
                    prov_u,
                    key[-4:],
                    status_code,
                    ks.calls_failed,
                )
            elif status_code >= 400:
                ks.calls_rejected[status_code] = (
                    ks.calls_rejected.get(status_code, 0) + 1
                )
                logger.warning(
                    "[FleetManager] %s ...%s → %d odbijen (rejected[%d]=%d)",
                    prov_u,
                    key[-4:],
                    status_code,
                    status_code,
                    ks.calls_rejected[status_code],
                )
                syslog.warning(
                    "[FleetManager] %s ...%s → %d odbijen (rejected[%d]=%d, retry_after=%s)",
                    prov_u,
                    key[-4:],
                    status_code,
                    status_code,
                    ks.calls_rejected[status_code],
                    f"{retry_after:.0f}s" if retry_after else "n/a",
                )

        self._save_state()

    def get_fleet_summary(self) -> dict:
        with self.lock:
            summary = {}
            for prov, keys in self.fleet.items():
                summary[prov] = {
                    "total": len(keys),
                    "calls_ok": sum(k.calls_ok for k in keys),
                    "calls_failed": sum(k.calls_failed for k in keys),
                }
        return summary

    @staticmethod
    def _prov_ui_entry(keys: list) -> dict:
        ui_keys = [ks.to_ui_dict() for ks in keys]
        sr = (
            round(sum(k["success_rate"] for k in ui_keys) / len(ui_keys), 4)
            if ui_keys
            else 1.0
        )
        return {"total": len(keys), "success_rate": sr, "keys": ui_keys}

    def get_fleet_ui(self) -> dict:
        with self.lock:
            result = {}
            for prov in PROVIDER_ORDER:
                keys = self.fleet.get(prov, [])
                if not keys:
                    continue
                result[prov] = self._prov_ui_entry(keys)
            for prov, keys in self.fleet.items():
                if prov not in result and keys:
                    result[prov] = self._prov_ui_entry(keys)
        return result

    def get_total_active_keys(self) -> int:
        # PROBLEM #2 fix: broji samo dostupne ključeve (available=True),
        # ne sve — ključevi u cooldownu ne smiju utjecati na window_size
        with self.lock:
            return len({ks.key for keys in self.fleet.values() for ks in keys if ks.available})  # R6-17

    def get_translation_key_count(self) -> int:
        """P02: razliciti dostupni kljucevi providera koji smiju prevoditi."""
        from config.ai_config import STRICT_PROVIDER_ROLES

        smiju = STRICT_PROVIDER_ROLES.get("PREVODILAC")
        with self.lock:
            return len({
                ks.key
                for prov, keys in self.fleet.items()
                if not smiju or prov.upper() in smiju
                for ks in keys
                if ks.available
            })

    def _find_key(self, prov_u: str, key_str: str):
        for ks in self.fleet.get(prov_u, []):
            if ks.key == key_str:
                return ks
        return None