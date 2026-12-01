"""network/provider_router.py

AI routing logika. Odabir provajdera i modela prema ulozi, tipu bloka i dostupnosti.
"""

import asyncio
import logging
import random

from config.ai_config import MODEL_MAP, PROVIDER_PRIORITY
from core.model_profiles import PROFILI, ModelProfile
from core.text_utils import _adaptive_temp
from network.http_client import ContentFilterError, _call_single_provider

try:
    from config.ai_config import (
        get_quality_tier as _pp_tier,
    )
    from config.ai_config import (
        should_avoid_for_role as _pp_avoid,
    )

    _PROFILES_OK = True
except ImportError:
    _PROFILES_OK = False

    def _pp_avoid(provider: str, role: str) -> bool:
        return False

    def _pp_tier(provider: str) -> int:
        return 3


logger = logging.getLogger(__name__)

# FIX 2026-09-26: provideri koji NE RADE — isključeni iz rotacije
EXCLUDE_FROM_ROTATION: frozenset = frozenset(
    {
        # FIX 2026-09-26: samo GEMMA (thinking model)
        "GEMMA",
    }
)

# ── Temperatura i token mape po ulozi ────────────────────────────────────────

TEMP_MAP = {
    "PREVODILAC": 0.32,
    "LEKTOR": 0.45,
    "KOREKTOR": 0.15,
    "VALIDATOR": 0.05,
    "GUARDIAN": 0.10,
    "POLISH": 0.68,
    "ANALIZA": 0.10,
    "CHAPTER_SUMMARY": 0.30,
    "GLOSAR_UPDATE": 0.10,
    "SCORER": 0.05,
    "VERIFIER": 0.05,
}

MAX_TOKENS_MAP = {
    # Standardne vrijednosti — Qwen 3.8 27B je pravi chat model, ne troši tokene
    # na interno razmišljanje, pa ne treba boost
    "PREVODILAC": 2800,
    "LEKTOR": 2800,
    "KOREKTOR": 2400,
    "VALIDATOR": 800,
    "GUARDIAN": 2400,
    "POLISH": 2800,
    "ANALIZA": 1024,
    "CHAPTER_SUMMARY": 512,
    "GLOSAR_UPDATE": 512,
    "SCORER": 256,
    # P2.1: verifier vraca JSON do 10 gresaka; 256 tokena ga sijece
    "VERIFIER": 2500,
}

# P2.1: VERIFIER koristi redoslijed provajdera kao SCORER
_PRIO_ALIAS = {"VERIFIER": "SCORER"}

# G16: pomocne uloge (kratki JSON, provjere) ne smiju trositi GEMINI RPD koji je rezerviran za
# jezicne uloge (PREVODILAC/LEKTOR/KOREKTOR), i nemaju 2. i 3. krug fallbacka (90 s pauze).
# BOOKLYFI_AUX_GEMINI=1 vraca staro ponasanje.
_POMOCNE_ULOGE = {"SCORER", "VERIFIER", "GLOSAR_UPDATE", "VALIDATOR"}


def _je_pomocna(uloga) -> bool:
    import os as _os

    if _os.environ.get("BOOKLYFI_AUX_GEMINI", "") == "1":
        return False
    return (uloga or "").upper() in _POMOCNE_ULOGE


# G16: statistika poziva po (uloga, provider): .logs/ai_pozivi.json (BOOKLYFI_AI_STAT mijenja putanju,
# BOOKLYFI_G16_STAT=0 gasi). Brojac je logicki poziv _call_ai_engine, ne pojedini pokusaj.
import threading as _g16_threading

_G16_LOCK = _g16_threading.Lock()
_G16_DELTA: dict = {}
_G16_N = [0]
_G16_ISHODI = {"N/A", "ALL_FAILED", "CONTENT_FILTER", "QUOTA_STOP", "ERROR"}  # M05_KVOTE


def _g16_putanja():
    import os as _os
    from pathlib import Path as _P

    ov = _os.environ.get("BOOKLYFI_AI_STAT", "").strip()
    if ov:
        return _P(ov)
    if _os.environ.get("PYTEST_CURRENT_TEST"):
        return None
    from config.settings import PROJECT_ROOT

    return _P(PROJECT_ROOT) / ".logs" / "ai_pozivi.json"


def _g16_flush_locked():
    import json as _json

    if not _G16_DELTA:
        return
    path = _g16_putanja()
    if path is None:
        _G16_DELTA.clear()
        return
    from utils.file_utils import atomic_write_json

    path.parent.mkdir(parents=True, exist_ok=True)
    ex = {}
    if path.exists():
        try:
            ex = _json.loads(path.read_text("utf-8"))
        except Exception:
            ex = {}
    for k, d in _G16_DELTA.items():
        e = ex.setdefault(k, {"n": 0, "ok": 0, "fail": 0, "sek": 0.0})
        for f in ("n", "ok", "fail"):
            e[f] = int(e.get(f, 0)) + d[f]
        e["sek"] = round(float(e.get("sek", 0.0)) + d["sek"], 1)
    atomic_write_json(path, ex)
    _G16_DELTA.clear()


def _g16_zapisi(uloga, raw, label, sekunde):
    import os as _os

    if _os.environ.get("BOOKLYFI_G16_STAT", "") == "0":
        return
    _lab = str(label or "N/A").strip().upper()
    if _lab in _G16_ISHODI:  # M05_KVOTE (R4-10): oznaka ishoda nije provider
        prov = "ISHOD_" + _lab.replace("/", "")
    else:
        prov = (_lab.split("-")[0].split("/")[0]) or "ISHOD_NA"
    k = "%s|%s" % ((uloga or "?").upper(), prov)
    with _G16_LOCK:
        d = _G16_DELTA.setdefault(k, {"n": 0, "ok": 0, "fail": 0, "sek": 0.0})
        d["n"] += 1
        d["ok" if raw else "fail"] += 1
        d["sek"] += float(sekunde)
        _G16_N[0] += 1
        if _G16_N[0] % 10 == 0:
            _g16_flush_locked()


def _g16_flush():
    with _G16_LOCK:
        _g16_flush_locked()


import atexit as _g16_atexit

_g16_atexit.register(lambda: _g16_flush())

_MODEL_TUNING_BY_ID = {
    "gemini-3.5-flash": {
        "PREVODILAC": {"temp_mul": 0.88, "max_tokens": 2200},
        "LEKTOR": {"temp_mul": 0.90, "max_tokens": 2200},
        "VALIDATOR": {"temp_mul": 0.75, "max_tokens": 700},
        "KOREKTOR": {"temp_mul": 1.00, "max_tokens": 1800},
        "SCORER": {"temp_mul": 0.70, "max_tokens": 256},
    },
    "gemini-3.1-flash-lite": {
        "PREVODILAC": {"temp_mul": 0.90, "max_tokens": 2000},
        "LEKTOR": {"temp_mul": 0.92, "max_tokens": 2000},
        "VALIDATOR": {"temp_mul": 0.75, "max_tokens": 600},
        "KOREKTOR": {"temp_mul": 1.00, "max_tokens": 1600},
        "SCORER": {"temp_mul": 0.70, "max_tokens": 256},
    },
    "gemini-2.5-flash": {
        "PREVODILAC": {"temp_mul": 0.88, "max_tokens": 2200},
        "LEKTOR": {"temp_mul": 0.90, "max_tokens": 2200},
        "VALIDATOR": {"temp_mul": 0.75, "max_tokens": 700},
        "KOREKTOR": {"temp_mul": 1.00, "max_tokens": 1800},
        "SCORER": {"temp_mul": 0.70, "max_tokens": 256},
    },
    "gemini-2.5-flash-lite": {
        "PREVODILAC": {"temp_mul": 0.90, "max_tokens": 2000},
        "LEKTOR": {"temp_mul": 0.92, "max_tokens": 2000},
        "VALIDATOR": {"temp_mul": 0.75, "max_tokens": 600},
        "KOREKTOR": {"temp_mul": 1.00, "max_tokens": 1600},
        "SCORER": {"temp_mul": 0.70, "max_tokens": 256},
    },
    "gemini-2.0-flash": {
        "PREVODILAC": {"temp_mul": 0.88, "max_tokens": 2200},
        "LEKTOR": {"temp_mul": 0.90, "max_tokens": 2200},
        "VALIDATOR": {"temp_mul": 0.75, "max_tokens": 700},
        "KOREKTOR": {"temp_mul": 1.00, "max_tokens": 1800},
    },
    # FIX 2026-09-25: Gemma 4 je thinking model — bez obzira koliko tokena
    # joj daš, potroši ih na interno razmišljanje. Zato je degradirana na
    # poziciju 3 u PROVIDER_PRIORITY i ovdje su smanjeni max_tokens da
    # ne gubimo previše vremena kad ipak dođe na red.
    "gemma-4-26b-a4b-it": {
        "PREVODILAC": {"temp_mul": 0.82, "max_tokens": 2400},
        "LEKTOR": {"temp_mul": 0.85, "max_tokens": 2400},
        "VALIDATOR": {"temp_mul": 0.70, "max_tokens": 800},
        "KOREKTOR": {"temp_mul": 0.95, "max_tokens": 2400},
    },
    "gemma-4-31b-it": {
        "PREVODILAC": {"temp_mul": 0.82, "max_tokens": 2400},
        "LEKTOR": {"temp_mul": 0.85, "max_tokens": 2400},
        "VALIDATOR": {"temp_mul": 0.70, "max_tokens": 800},
        "KOREKTOR": {"temp_mul": 0.95, "max_tokens": 2400},
    },
    "mistral-small-latest": {
        "PREVODILAC": {"temp_mul": 0.92, "max_tokens": 2400},
        "LEKTOR": {"temp_mul": 0.95, "max_tokens": 2400},
        "VALIDATOR": {"temp_mul": 0.85, "max_tokens": 700},
        "KOREKTOR": {"temp_mul": 1.00, "max_tokens": 2000},
    },
    "command-r-plus-08-2024": {
        "PREVODILAC": {"temp_mul": 0.90, "max_tokens": 2200},
        "LEKTOR": {"temp_mul": 0.92, "max_tokens": 2200},
        "VALIDATOR": {"temp_mul": 0.80, "max_tokens": 700},
        "KOREKTOR": {"temp_mul": 1.00, "max_tokens": 1800},
    },
    "gpt-4o": {
        "PREVODILAC": {"temp_mul": 0.90, "max_tokens": 2400},
        "LEKTOR": {"temp_mul": 0.93, "max_tokens": 2400},
        "VALIDATOR": {"temp_mul": 0.80, "max_tokens": 700},
        "KOREKTOR": {"temp_mul": 1.00, "max_tokens": 1800},
    },
}

_MODEL_FAMILY_TUNING = {
    "gemini-": {"temp_mul": 0.90, "max_tokens": 2200},
    "gemma-": {"temp_mul": 0.84, "max_tokens": 2400},  # FIX: bio 16000 — thinking model
    "mistral": {"temp_mul": 0.95, "max_tokens": 2400},
    "command-r": {"temp_mul": 0.92, "max_tokens": 2200},
    "gpt-4": {"temp_mul": 0.93, "max_tokens": 2400},
    "llama": {"temp_mul": 0.98, "max_tokens": 2600},
    "deepseek": {"temp_mul": 0.95, "max_tokens": 2300},
}


def _resolve_model_generation_params(
    uloga: str, model: str, base_temp: float, base_max_tokens: int
) -> tuple[float, int]:
    role = (uloga or "").upper()
    model_l = (model or "").lower()

    temp = float(base_temp)
    max_tokens = int(base_max_tokens)

    exact = _MODEL_TUNING_BY_ID.get(model_l, {}).get(role)
    if exact:
        temp *= float(exact.get("temp_mul", 1.0))
        # FIX 30.08.2026: bilo min(max_tokens, exact) — za modele cija je
        # tunovana vrijednost VECA od role-bazne (npr. gemma-4-* LEKTOR=4096
        # naspram baze 2800, kompenzacija za nekontrolisano interno
        # "razmisljanje" koje se ne moze iskljuciti preko thinkingConfig),
        # min() je tu namjerno vecu vrijednost tiho gasio nazad na bazu.
        # Za sve postojece ne-gemma unose exact je vec <= baza pa je ovo
        # bez promjene efekta; direktno koristi exact kad postoji.
        max_tokens = int(exact.get("max_tokens", max_tokens))
    else:
        for family, cfg in _MODEL_FAMILY_TUNING.items():
            if family in model_l:
                temp *= float(cfg.get("temp_mul", 1.0))
                # FIX 30.08.2026: isti min()-cap bug kao gore, ovdje pogadja
                # SCORER (baza 256) za gemma family fallback (4096) — otud
                # prazan odgovor finishReason=MAX_TOKENS na svaki SCORER poziv.
                if role == "VERIFIER":  # M05_KVOTE (R4-5): porodicni limit sijece JSON verifikatora
                    max_tokens = max(max_tokens, int(cfg.get("max_tokens", max_tokens)))
                else:
                    max_tokens = int(cfg.get("max_tokens", max_tokens))
                break

    temp = max(0.0, min(temp, 1.0))
    max_tokens = max(128, max_tokens)
    return temp, max_tokens


async def call_provider(
    prompt: str,
    uloga: str,
    fleet,
    max_tokens: int = 1500,
    temperature: float = 0.5,
) -> str | None:
    """
    Lagani, samostalni AI poziv — BEZ pune _call_ai_engine/SkriptorijAllInOne
    mašinerije (nema cross-provider retry loop, nema cooldown-svjesnu
    rotaciju kroz više pokušaja). Za jednokratne ANALIZA pozive izvan
    glavnog pipeline-a (TOC naslovi u epub/styler.py, name-replacer
    prijedlozi u epub/name_replacer.py).

    Rekonstruisano 11.09.2026 — call_provider je pozivan na oba gornja
    mjesta ali je definicija bila izgubljena (vjerovatno u nekom ranijem
    refaktoru), što je uzrokovalo "cannot import name 'call_provider'"
    grešku. Obrazac za odabir providera/ključa/modela kopiran je iz
    _call_ai_engine niže u ovom fajlu; sam HTTP poziv ide kroz
    network.http_client.api_call (isti mehanizam kao
    core/validators/morfo_validator.py._pozovi_ai — quota_tracker i
    rate_limiter i dalje prolaze kroz api_call, samo bez fallbacka
    preko više providera).

    Ako zatreba puna otpornost (fallback kroz sve providere, cooldown
    svjesnost), koristiti self._call_ai_engine() na pravoj
    SkriptorijAllInOne instanci umjesto ove funkcije.
    """
    import logging

    _logger = logging.getLogger(__name__)

    from config.ai_config import MODEL_MAP, PROVIDER_PRIORITY
    from network.http_client import api_call

    if uloga == "ANALIZA":
        from core.prompts import ANALIZA_SYS

        sys_c = ANALIZA_SYS
    else:
        sys_c = None
        _logger.warning(
            "[call_provider] Nepoznata uloga=%r — šaljem bez system prompta", uloga
        )

    if not fleet or not getattr(fleet, "fleet", None):
        _logger.warning("[call_provider] fleet prazan/nedostupan — preskačem AI poziv")
        return None

    svi_upper = {p.upper() for p in fleet.fleet.keys()}
    preferred = PROVIDER_PRIORITY.get(uloga, [])
    # FIX: filtriraj na providere koji imaju ključeve (izbjegni log spam)
    has_keys = {p.upper() for p, keys in fleet.fleet.items() if keys}
    ordered = [p for p in preferred if p in svi_upper and p.upper() in has_keys]
    for p in svi_upper:
        if p.upper() in has_keys and p not in ordered:
            ordered.append(p)

    for prov_upper in ordered:
        api_key = fleet.get_best_key(prov_upper)
        if not api_key:
            continue
        model = fleet.get_active_model(prov_upper, MODEL_MAP.get(prov_upper))
        if not model:
            continue
        try:
            result = await asyncio.to_thread(
                api_call,
                provider=prov_upper,
                model=model,
                api_key=api_key,
                system=sys_c,
                user=prompt,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        except Exception as e:
            _logger.warning("[call_provider] %s pao: %s", prov_upper, e)
            continue
        if result:
            return result

    _logger.warning("[call_provider] Svi provideri iscrpljeni za uloga=%s", uloga)
    return None


async def _call_ai_engine_impl(
    self,
    prompt,
    chunk_idx,
    uloga="LEKTOR",
    filename="",
    sys_override=None,
    tip_bloka="naracija",
):
    svi_upper = {p.upper() for p in self.fleet.fleet.keys()}
    base_temp = _adaptive_temp(uloga, tip_bloka, TEMP_MAP.get(uloga, 0.35))
    base_max_tokens = MAX_TOKENS_MAP.get(uloga, 2400)

    sys_c = sys_override
    if not sys_c:
        if uloga == "LEKTOR":
            sys_c = self._get_lektor_prompt()
        elif uloga == "PREVODILAC":
            sys_c = self._get_prevodilac_prompt()
        elif uloga == "KOREKTOR":
            sys_c = self._get_korektor_prompt()
        elif uloga == "GUARDIAN":
            sys_c = self._get_guardian_prompt()
        elif uloga == "POLISH":
            sys_c = self._get_polish_prompt(tip_bloka)
        elif uloga == "ANALIZA":
            from core.prompts import ANALIZA_SYS

            sys_c = ANALIZA_SYS
        elif uloga == "CHAPTER_SUMMARY":
            from core.prompts import CHAPTER_SUMMARY_SYS

            sys_c = CHAPTER_SUMMARY_SYS
        elif uloga == "GLOSAR_UPDATE":
            from core.prompts import GLOSAR_UPDATE_SYS

            sys_c = GLOSAR_UPDATE_SYS
        elif uloga == "VALIDATOR":
            from core.prompts import GLOSAR_VALIDATION_SYS

            sys_c = GLOSAR_VALIDATION_SYS
        elif uloga == "SCORER":
            from core.prompts import QUALITY_SCORER_SYS

            sys_c = QUALITY_SCORER_SYS

    preferred = PROVIDER_PRIORITY.get(_PRIO_ALIAS.get(uloga, uloga), [])
    ordered = [p for p in preferred if p in svi_upper]
    for p in svi_upper:
        if p not in ordered:
            ordered.append(p)

    _ordered_sve = list(ordered)  # F05: prije STRICT sužavanja

    # P2.19.2: jezične uloge samo na GEMINI (config: ai_config.STRICT_PROVIDER_ROLES)
    try:
        from config.ai_config import STRICT_PROVIDER_ROLES

        _strict = STRICT_PROVIDER_ROLES.get((uloga or "").upper())
        if _strict:
            _only = [p for p in ordered if p in _strict]
            if _only:
                ordered = _only
    except Exception as _e:
        logger.debug("[M17] %s:%d ignorirana iznimka %s", "provider_router.py", 444, type(_e).__name__)

    # G16: pomocne uloge bez GEMINI (ako ima ikoga drugog)
    _aux = _je_pomocna(uloga)
    if _aux:
        _bez = [p for p in ordered if p != "GEMINI"]
        if _bez:
            ordered = _bez

    MAX_ATTEMPTS = 4
    for attempt in range(MAX_ATTEMPTS):
        any_activity = False

        for prov_upper in ordered:
            if self.shared_controls.get("stop"):
                return None, "N/A"

            # GEMINI i GEMMA dijele iste ključeve, ali imaju zasebne cooldown namespace-ove
            # u quota_trackeru — Gemini 429 ne blokira Gemmu automatski.
            if prov_upper in ("GEMINI", "GEMMA"):
                # FIX: GEMMA čita fleet["GEMMA"] (GEMINI ∪ GEMMA-only, uvijek
                # spojeno u api_fleet._load_config) — ne uvijek fleet["GEMINI"].
                gemini_keys = self.fleet.fleet.get(prov_upper, [])
                if not gemini_keys:
                    continue
                import re as _re

                from network.quota_tracker import quota_tracker

                has_available_or_short_cd = False
                for ks in gemini_keys:
                    # FIX 2026-10-22: koristi prov_upper kao namespace
                    # (GEMMA provider -> GEMMA namespace; GEMINI provider -> GEMINI namespace).
                    # GEMINI i GEMMA imaju zasebne cooldown namespace-ove u quota_trackeru.
                    ok, reason = quota_tracker.is_key_available(prov_upper, ks.key)
                    if ok:
                        has_available_or_short_cd = True
                        break
                    m = _re.search(r"([\d.]+)s", reason)
                    secs = float(m.group(1)) if m else 99999.0
                    if secs <= 60.0:
                        has_available_or_short_cd = True
                        break
                if not has_available_or_short_cd:
                    any_activity = True
                    continue
            else:
                if not self.fleet.has_available_key(prov_upper):
                    keys = self.fleet.fleet.get(prov_upper, [])
                    if keys:
                        any_activity = True
                    continue

            # 2026-10-22: dinamicki izbor modela po ulozi
            model = None
            if prov_upper == "GEMINI":
                try:
                    from config.model_roles import pick_model_for_role
                    from network.model_discovery import (
                        enrich_models_with_metrics,
                        get_cached_model_list,
                    )

                    cached = get_cached_model_list("GEMINI")
                    if cached:
                        enriched = enrich_models_with_metrics("GEMINI", cached)
                        model = pick_model_for_role(uloga, enriched)
                except Exception:
                    model = None
            if not model:
                model = self.fleet.get_active_model(
                    prov_upper, MODEL_MAP.get(prov_upper)
                )
            if not model:
                continue

            opt_temp, opt_max_tokens = _resolve_model_generation_params(
                uloga, model, base_temp, base_max_tokens
            )

            await asyncio.sleep(random.uniform(0.2, 0.8))

            self.log(
                f"\U0001f4e4 [{uloga}] \u0160aljem blok {chunk_idx} na AI ({prov_upper})...",
                "tech",
            )

            try:
                raw, label = await _call_single_provider(
                    self,
                    prov_upper,
                    model,
                    sys_c,
                    prompt,
                    opt_temp,
                    max_tokens=opt_max_tokens,
                )
            except ContentFilterError as cfe:
                self.log(f"⛔ [{uloga}] {cfe} — preskačem chunk {chunk_idx}", "warning")
                return None, "CONTENT_FILTER"
            except (TimeoutError, ConnectionError, OSError) as net_err:
                # 2026-10-22: mrezni problem (24% u dijagnostici).
                # 1 retry sa 2s pauzom prije nego odustanes.
                self.log(
                    f"[{prov_upper}] {type(net_err).__name__} — 2s retry",
                    "warning",
                )
                await asyncio.sleep(2.0)
                try:
                    raw, label = await _call_single_provider(
                        self,
                        prov_upper,
                        model,
                        sys_c,
                        prompt,
                        opt_temp,
                        max_tokens=opt_max_tokens,
                    )
                except ContentFilterError as cfe2:  # M04_ROUTER (R4-9)
                    self.log(f"⛔ [{uloga}] {cfe2} — preskačem chunk {chunk_idx}", "warning")
                    return None, "CONTENT_FILTER"
                except Exception:
                    raw, label = None, None

            any_activity = True
            if raw:
                return raw, label

        if attempt < MAX_ATTEMPTS - 1 and any_activity:
            from network.quota_tracker import quota_tracker

            min_wait = 60.0
            for prov_upper in ordered:
                for ks in self.fleet.fleet.get(prov_upper, []):
                    ok, reason = quota_tracker.is_key_available(prov_upper, ks.key)
                    if not ok:
                        import re as _re

                        m = _re.search(r"([\d.]+)s", reason)
                        secs = float(m.group(1)) if m else 60.0
                        if secs < min_wait:
                            min_wait = secs
            if _kvote_iscrpljene(self, _ordered_sve):  # M04_ROUTER (R4-1)
                self.log(
                    f"⛔ [{uloga}] Dnevna kvota iscrpljena na svim ključevima — ne čekam, blok {chunk_idx} se ne markira",
                    "warning",
                )
                return None, "QUOTA_STOP"
            wait_s = 3.0 if _ima_slobodan_kljuc(self, ordered) else min(min_wait + 1.0, 45.0)  # M04_ROUTER (R4-3)
            self.log(
                f"⏳ [{uloga}] Pokušaj {attempt + 1}/{MAX_ATTEMPTS} bez odgovora — čekam {wait_s:.1f}s (blok {chunk_idx})",
                "warning",
            )
            if await _cekaj_stop(self, wait_s):  # M04_ROUTER (R4-2)
                return None, "N/A"
            continue
        break

    # G16: pomocna uloga nema pauze od 30 s + 60 s ni krug samo na GEMINI
    if _aux:
        self.log(
            f"\u274c [{uloga}] pomocna uloga: prvi krug pao za blok {chunk_idx}, bez daljnjih krugova",
            "warning",
        )
        return None, "ALL_FAILED"

    # 2026-10-22: prvi krug pao — pauza 30s, pa drugi krug sa svim providerima
    self.log(
        f"⏳ [{uloga}] Prvi krug fallback-a pao za blok {chunk_idx} — "
        f"pauza 30s, pa drugi krug",
        "warning",
    )
    if _kvote_iscrpljene(self, _ordered_sve):  # M04_ROUTER (R4-1)
        self.log(
            f"⛔ [{uloga}] Dnevna kvota iscrpljena — preskačem pauze i krugove, blok {chunk_idx}",
            "warning",
        )
        return None, "QUOTA_STOP"
    if await _cekaj_stop(self, 30.0):  # M04_ROUTER (R4-2)
        return None, "N/A"

    for attempt2 in range(MAX_ATTEMPTS):
        any_activity2 = False
        for prov_upper in ordered:
            if self.shared_controls.get("stop"):
                return None, "N/A"

            if prov_upper in ("GEMINI", "GEMMA"):
                gemini_keys = self.fleet.fleet.get(prov_upper, [])
                if not gemini_keys:
                    continue
                import re as _re

                from network.quota_tracker import quota_tracker

                has_available_or_short_cd = False
                for ks in gemini_keys:
                    ok, reason = quota_tracker.is_key_available(prov_upper, ks.key)
                    if ok:
                        has_available_or_short_cd = True
                        break
                    m = _re.search(r"([\d.]+)s", reason)
                    secs = float(m.group(1)) if m else 99999.0
                    if secs <= 60.0:
                        has_available_or_short_cd = True
                        break
                if not has_available_or_short_cd:
                    any_activity2 = True
                    continue
            else:
                if not self.fleet.has_available_key(prov_upper):
                    keys = self.fleet.fleet.get(prov_upper, [])
                    if keys:
                        any_activity2 = True
                    continue

            model = None
            if prov_upper == "GEMINI":
                try:
                    from config.model_roles import pick_model_for_role
                    from network.model_discovery import (
                        enrich_models_with_metrics,
                        get_cached_model_list,
                    )

                    cached = get_cached_model_list("GEMINI")
                    if cached:
                        enriched = enrich_models_with_metrics("GEMINI", cached)
                        model = pick_model_for_role(uloga, enriched)
                except Exception:
                    model = None
            if not model:
                model = self.fleet.get_active_model(
                    prov_upper, MODEL_MAP.get(prov_upper)
                )
            if not model:
                continue

            opt_temp, opt_max_tokens = _resolve_model_generation_params(
                uloga, model, base_temp, base_max_tokens
            )
            await asyncio.sleep(random.uniform(0.5, 1.5))
            self.log(
                f"📤 [{uloga}] Krug 2 — šaljem blok {chunk_idx} na AI ({prov_upper})...",
                "tech",
            )
            try:
                raw, label = await _call_single_provider(
                    self,
                    prov_upper,
                    model,
                    sys_c,
                    prompt,
                    opt_temp,
                    max_tokens=opt_max_tokens,
                )
            except ContentFilterError as cfe:
                self.log(f"⛔ [{uloga}] {cfe} — preskačem chunk {chunk_idx}", "warning")
                return None, "CONTENT_FILTER"
            except (TimeoutError, ConnectionError, OSError) as net_err:
                self.log(
                    f"[{prov_upper}] {type(net_err).__name__} — 2s retry",
                    "warning",
                )
                await asyncio.sleep(2.0)
                try:
                    raw, label = await _call_single_provider(
                        self,
                        prov_upper,
                        model,
                        sys_c,
                        prompt,
                        opt_temp,
                        max_tokens=opt_max_tokens,
                    )
                except ContentFilterError as cfe2:  # M04_ROUTER (R4-9)
                    self.log(f"⛔ [{uloga}] {cfe2} — preskačem chunk {chunk_idx}", "warning")
                    return None, "CONTENT_FILTER"
                except Exception:
                    raw, label = None, None

            any_activity2 = True
            if raw:
                self.log(f"✅ [{uloga}] Krug 2 uspješan ({prov_upper})", "warning")
                return raw, label

        if attempt2 < MAX_ATTEMPTS - 1 and any_activity2:
            if await _cekaj_stop(self, 5.0):  # M04_ROUTER (R4-2)
                return None, "N/A"
            continue
        break

    # Treći krug — samo GEMINI
    self.log(
        f"⏳ [{uloga}] Drugi krug pao — pauza 60s, pa posljednji pokušaj (samo GEMINI)",
        "warning",
    )
    if _kvote_iscrpljene(self, _ordered_sve):  # M04_ROUTER (R4-1)
        self.log(
            f"⛔ [{uloga}] Dnevna kvota iscrpljena — preskačem treći krug, blok {chunk_idx}",
            "warning",
        )
        return None, "QUOTA_STOP"
    if await _cekaj_stop(self, 60.0):  # M04_ROUTER (R4-2)
        return None, "N/A"

    try:
        from config.model_roles import pick_model_for_role
        from network.model_discovery import (
            enrich_models_with_metrics,
            get_cached_model_list,
        )

        if not self.fleet.has_available_key("GEMINI"):  # M04_ROUTER (R4-8)
            raise RuntimeError("nema slobodnog GEMINI kljuca")
        cached = get_cached_model_list("GEMINI")
        model = None
        if cached:
            enriched = enrich_models_with_metrics("GEMINI", cached)
            model = pick_model_for_role(uloga, enriched)
        if not model:
            model = MODEL_MAP.get("GEMINI", "gemini-3.5-flash-lite")
        raw, label = await _call_single_provider(
            self,
            "GEMINI",
            model,
            sys_c,
            prompt,
            base_temp,
            max_tokens=base_max_tokens,
        )
        if raw:
            self.log(f"✅ [{uloga}] Treći krug uspješan (GEMINI/{model})", "warning")
            return raw, label
    except Exception as e:
        self.log(f"❌ [{uloga}] Treći krug EXC: {e}", "warning")

    # 2026-11-26 (F05): zadnja linija — STRICT ograničenje (GEMINI/GEMMA) se ukida da blok
    # ne ostane [[NEPREVEDENO]] kad Google odbije sadržaj. Gasi: BOOKLYFI_ZADNJA_LINIJA=0.
    import os as _os_zl

    if _os_zl.environ.get("BOOKLYFI_ZADNJA_LINIJA", "1") != "0":
        for prov_zl in [p for p in _ordered_sve if p not in ordered]:
            if self.shared_controls.get("stop"):
                return None, "N/A"
            if (
                (uloga or "").upper() == "PREVODILAC"
                and prov_zl == "GROQ"
                and _os_zl.environ.get("BOOKLYFI_PREVOD_GROQ", "0") != "1"
            ):
                continue  # Groq ne prevodi (lošija kvaliteta)

            if not self.fleet.has_available_key(prov_zl):
                continue
            model = self.fleet.get_active_model(prov_zl, MODEL_MAP.get(prov_zl))
            if not model:
                continue
            opt_temp, opt_max_tokens = _resolve_model_generation_params(
                uloga, model, base_temp, base_max_tokens
            )
            self.log(
                f"🆘 [{uloga}] Zadnja linija — blok {chunk_idx} na {prov_zl} (izvan STRICT)",
                "warning",
            )
            try:
                raw, label = await _call_single_provider(
                    self,
                    prov_zl,
                    model,
                    sys_c,
                    prompt,
                    opt_temp,
                    max_tokens=opt_max_tokens,
                )
            except ContentFilterError:
                continue
            except Exception as _e_zl:
                self.log(
                    f"[{prov_zl}] zadnja linija EXC: {type(_e_zl).__name__}",
                    "warning",
                )
                continue
            if raw:
                self.log(
                    f"✅ [{uloga}] Zadnja linija uspješna ({prov_zl})", "warning"
                )
                return raw, label

    self.log(
        f"❌ [{uloga}] Sva 3 kruga fallback-a pala za blok {chunk_idx}",
        "error",
    )
    return None, "ALL_FAILED"


def _sekunde_iz_razloga(reason):  # M04_ROUTER
    import re as _re

    m = _re.search(r"([\d.]+)s", reason or "")
    return float(m.group(1)) if m else None


def _ima_slobodan_kljuc(self, providers):  # M04_ROUTER (R4-3)
    """True ako bilo koji kljuc bilo kojeg providera trenutno nije u cooldownu."""
    from network.quota_tracker import quota_tracker

    try:
        for p in providers:
            for ks in self.fleet.fleet.get(p, []):
                if quota_tracker.is_key_available(p, ks.key)[0]:
                    return True
    except Exception:
        return False
    return False


def _kvote_iscrpljene(self, providers):  # M04_ROUTER (R4-1)
    """True samo ako NIJEDAN kljuc nijednog providera nije slobodan i svi cooldowni traju > 15 min."""
    from network.quota_tracker import quota_tracker

    try:
        vidjeno = 0
        for p in providers:
            if self.fleet.has_available_key(p):
                return False
            for ks in self.fleet.fleet.get(p, []):
                ok, reason = quota_tracker.is_key_available(p, ks.key)
                if ok:
                    return False
                secs = _sekunde_iz_razloga(reason)
                if secs is None or secs <= 900.0:
                    return False
                vidjeno += 1
        return vidjeno > 0
    except Exception:
        return False


async def _cekaj_stop(self, sekunde):  # M04_ROUTER (R4-2)
    """Spava u komadima od 1 s; vraca True cim je stop postavljen."""
    import time as _t

    kraj = _t.monotonic() + sekunde
    while True:
        if self.shared_controls.get("stop"):
            return True
        ostalo = kraj - _t.monotonic()
        if ostalo <= 0:
            return False
        await asyncio.sleep(min(1.0, ostalo))


async def _call_ai_engine(
    self,
    prompt,
    chunk_idx,
    uloga="LEKTOR",
    filename="",
    sys_override=None,
    tip_bloka="naracija",
):
    """G16: omotac oko _call_ai_engine_impl koji biljezi uloga/provider/ishod/trajanje."""
    import time as _time

    t0 = _time.monotonic()
    raw, label = None, "EXC"
    try:
        res = await _call_ai_engine_impl(
            self,
            prompt,
            chunk_idx,
            uloga=uloga,
            filename=filename,
            sys_override=sys_override,
            tip_bloka=tip_bloka,
        )
        try:
            raw, label = res
        except Exception:
            raw, label = None, "N/A"
        return res
    except Exception as _e:
        logger.warning("[G16] %s izuzetak %s: %s", uloga, type(_e).__name__, str(_e)[:160])
        raise
    finally:
        try:
            _g16_zapisi(uloga, raw, label, _time.monotonic() - t0)
        except Exception:
            logger.debug("[G16] statistika nije upisana", exc_info=True)


# ── V2 Routing ────────────────────────────────────────────────────────────────

_SCORE_TEZINE = {
    "preferred_role_match": 0.40,
    "tip_bloka_bonus": 0.15,
    "rpm_availability": 0.25,
    "blacklist_penalty": -1.0,
}

_TIP_BLOKA_BONUSI: dict[str, dict[str, float]] = {
    "dijalog": {
        "gemini_3_flash": 0.12,
        "gemini_31_flash_lite": 0.12,
        "gemini_25_flash_lite": 0.12,
        "gemma4_26b": 0.10,
        "gemma4_31b": 0.10,
        "gemini_25_flash": 0.15,
        "gemini_20_flash": 0.10,
        "mistral_large": 0.05,
    },
    "poetski": {
        "gemini_25_flash": 0.20,
        "gemini_20_flash": 0.15,
    },
    "naracija": {
        "gemini_25_flash": 0.10,
        "gemini_20_flash": 0.08,
        "command_r_plus_cohere": 0.05,
    },
    "tehnicki": {
        "mistral_large": 0.15,
        "deepseek_openrouter": 0.10,
        "qwen_chutes": 0.05,
    },
    "dark_fantasy": {
        "gemini_25_flash": 0.20,
        "gemini_20_flash": 0.15,
    },
}

_MAX_RPM = 30.0


def _score_model(
    profil: ModelProfile, uloga: str, tip_bloka: str | None = None
) -> float:
    if _PROFILES_OK and _pp_avoid(profil.provider, uloga):
        return -1.0

    score = 0.0

    if uloga in profil.preferred_roles:
        score += _SCORE_TEZINE["preferred_role_match"]

    if tip_bloka and tip_bloka in _TIP_BLOKA_BONUSI:
        score += _TIP_BLOKA_BONUSI[tip_bloka].get(profil.ime, 0.0)

    rpm_score = min(profil.rpm_limit / _MAX_RPM, 1.0) if profil.rpm_limit > 0 else 0.0
    score += rpm_score * _SCORE_TEZINE["rpm_availability"]

    if _PROFILES_OK:
        tier = _pp_tier(profil.provider)
        score += max(0.0, (4 - tier) * 0.04)

    return score


def _rang_providera(provider: str, uloga: str, health: float) -> int:
    """P2.7: mjesto providera u PROVIDER_PRIORITY za ulogu (0 = prvi).
    Bez popisa za ulogu svi imaju isti rang (staro ponasanje). Provider sa
    zdravljem < 0.5 ide na kraj, da fallback preuzme kad zapne."""
    u = (uloga or "").upper()
    pref = PROVIDER_PRIORITY.get(_PRIO_ALIAS.get(u, u), [])
    p = (provider or "").upper()
    if not pref or p not in pref or health < 0.5:
        return len(pref)
    return pref.index(p)


class ProviderRouterV2:
    """Model-aware router koji bira optimalni model za svaki zadatak."""

    def __init__(self, dostupni_kljucevi: dict[str, list[str]] | None = None):
        self.dostupni_kljucevi = {
            k.upper(): v for k, v in (dostupni_kljucevi or {}).items()
        }
        self._health_scores: dict[str, float] = {}
        self._kljuc_index: dict[str, int] = {}

    @staticmethod
    def _get_fleet():
        try:
            import api_fleet as _af

            return _af._active_fleet
        except (ImportError, AttributeError):
            return None

    def set_health_score(self, provider: str, score: float) -> None:
        self._health_scores[provider.upper()] = max(0.0, min(1.0, score))

    def get_health_score(self, provider: str) -> float:
        prov_u = provider.upper()
        if prov_u in self._health_scores:
            return self._health_scores[prov_u]
        fleet = self._get_fleet()
        if fleet:
            try:
                _lk = fleet.lock
                _cm = _lk if hasattr(_lk, "__enter__") else __import__("contextlib").nullcontext()
                with _cm:
                    keys = fleet.fleet.get(prov_u, [])
                    rates = [ks.success_rate for ks in keys]
                if rates:
                    return sum(rates) / len(rates)
            except Exception:
                logger.exception("[C1_http] provider_router.py:730 Exception")
        return 1.0

    def _provider_dostupan(self, profil: ModelProfile) -> bool:
        prov_u = profil.provider.upper()
        if self.dostupni_kljucevi:
            return len(self.dostupni_kljucevi.get(prov_u, [])) > 0
        fleet = self._get_fleet()
        if fleet:
            return fleet.has_available_key(prov_u)
        return True

    def _get_kljuc(self, provider: str) -> str | None:
        prov_u = provider.upper()
        kljucevi = self.dostupni_kljucevi.get(prov_u, [])
        if kljucevi:
            idx = self._kljuc_index.get(prov_u, 0) % len(kljucevi)
            self._kljuc_index[prov_u] = (idx + 1) % len(kljucevi)
            return kljucevi[idx]
        fleet = self._get_fleet()
        if fleet:
            return fleet.get_best_key(prov_u)
        return None

    def get_best_model(
        self,
        uloga: str,
        tip_bloka: str | None = None,
        exclude: list[str] | None = None,
    ) -> tuple[str, str, str | None, str] | None:
        exclude = exclude or []
        kandidati = []

        for ime, profil in PROFILI.items():
            if ime in exclude:
                continue
            if not self._provider_dostupan(profil):
                continue

            score = _score_model(profil, uloga, tip_bloka)
            if score < 0:
                continue

            health = self.get_health_score(profil.provider)
            if health < 0.1:
                logger.warning(
                    "Provider %s health=%.2f — preskačem", profil.provider, health
                )
                continue

            kandidati.append((score * health, ime, profil))

        if not kandidati:
            logger.error(
                "Nema dostupnih modela za ulogu=%s, tip_bloka=%s", uloga, tip_bloka
            )
            return None

        kandidati.sort(
            key=lambda x: (_rang_providera(x[2].provider, uloga, self.get_health_score(x[2].provider)), -x[0])
        )
        best_score, best_ime, best_profil = kandidati[0]

        api_key = self._get_kljuc(best_profil.provider)
        logger.info(
            "RouterV2: uloga=%s tip=%s → %s (%s) score=%.3f",
            uloga,
            tip_bloka,
            best_ime,
            best_profil.provider,
            best_score,
        )
        return (
            best_profil.provider,
            best_profil.api_model_string,
            api_key,
            best_ime,
        )

    def get_ranked_models(
        self,
        uloga: str,
        tip_bloka: str | None = None,
    ) -> list[tuple[float, str, ModelProfile]]:
        result = []
        for ime, profil in PROFILI.items():
            if not self._provider_dostupan(profil):
                continue
            score = _score_model(profil, uloga, tip_bloka)
            if score < 0:
                continue
            health = self.get_health_score(profil.provider)
            result.append((score * health, ime, profil))
        result.sort(
            key=lambda x: (_rang_providera(x[2].provider, uloga, self.get_health_score(x[2].provider)), -x[0])
        )
        return result


provider_router_v2 = ProviderRouterV2()


def init_router_v2(dostupni_kljucevi: dict[str, list[str]]) -> None:
    global provider_router_v2
    provider_router_v2 = ProviderRouterV2(dostupni_kljucevi)
    logger.info(
        "RouterV2 inicijaliziran. Provideri: %s", list(dostupni_kljucevi.keys())
    )