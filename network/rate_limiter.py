"""network/rate_limiter.py

Per-ključ i per-provider throttling i semafor zaštita.

Semafori:
  - Per-key: threading.Semaphore (MAX_CONCURRENT_PER_KEY=1) — process-wide, cross-thread
  - Per-provider: threading.Semaphore (MAX_CONCURRENT_PER_PROVIDER=2) — IP-level zaštita

Throttling:
  - Per-key min_gap: čeka razliku od zadnjeg stvarnog slanja (ne rezervacije)
  - Provider-level backoff: globalni cooldown nakon 429
  - Dinamički gap: EWMA prilagodba na osnovu opaženih RPM/TPM limita iz headera
"""

import asyncio
import logging
import random
import threading
import time

from config.system_logger import syslog

logger = logging.getLogger(__name__)

_PROVIDER_LOCKS: dict = {}
_LAST_CALLS: dict = {}
_LAST_CALLS_KEY: dict = {}
_LAST_CALLS_KEY_LOCK = threading.Lock()
_PROVIDER_COOLDOWN_UNTIL: dict = {}
_PROVIDER_DYNAMIC_GAP: dict = {}

try:
    from config.ai_config import get_min_gap as _get_provider_min_gap

    def _provider_gap(prov: str) -> float:
        return _get_provider_min_gap(prov)
except ImportError:
    _PROVIDER_MIN_GAP_FALLBACK = {
        # FIX sve_fix: smanjeni gapovi (503 ne zahtijeva dug gap)
        "GEMINI": 4.0,
        "GROQ": 2.0,
        "CEREBRAS": 2.0,
        "SAMBANOVA": 6.0,
        "MISTRAL": 60.0,
        "COHERE": 3.0,
        "OPENROUTER": 3.5,
        "GITHUB": 6.0,
        "TOGETHER": 3.5,
        "FIREWORKS": 3.5,
        "CHUTES": 6.0,
        "HUGGINGFACE": 7.0,
        "KLUSTER": 4.0,
        "GEMMA": 4.0,
        "NVIDIA": 2.0,
        "CLOUDFLARE": 3.0,
    }

    def _provider_gap(prov: str) -> float:
        return _PROVIDER_MIN_GAP_FALLBACK.get(prov.upper(), 5.0)


_RPM_THROTTLE_MULTIPLIER = 1.8
_JITTER_MIN = 1.0
_JITTER_MAX = 3.0

# Provajderi čiji rate limit je globalan na nivou accounta (ne per-key).
# Kod njih N ključeva ne znači N × RPM kapaciteta — svi ključevi dijele isti bazen.
# Za ove provajdere primjenjujemo dvostruki throttle:
#   1) per-key gap (kao i inače)
#   2) provider-level gap = 60s / rpm_safe (sprječava burst kad više ključeva krene odjednom)
# FIX #2: GROQ uklonjen — Groq ima per-key RPM limit, ne global.
# Global RPM je samo za provajdere koji dijele jedan account-level bazen.
# FIX #10: NVIDIA/CLOUDFLARE dodani ako imaju >1 ključ (account-level).
_PROVIDERS_WITH_GLOBAL_RPM: frozenset[str] = frozenset({"CEREBRAS"})
_PROVIDER_GLOBAL_LAST_CALL: dict[str, float] = {}
_PROVIDER_GLOBAL_LAST_CALL_LOCK = threading.Lock()


def _provider_global_rpm_gap(prov: str) -> float:
    """Razmak između bilo koja dva poziva na globalno-limitiran provajder (sekunde)."""
    try:
        from config.ai_config import get_rpm_safe

        rpm = get_rpm_safe(prov)
        if rpm > 0:
            return 60.0 / rpm
    except Exception:
        logger.exception("[C1_http] rate_limiter.py:88 Exception")
    return 2.5


async def _ensure_provider_lock(prov: str) -> asyncio.Lock:
    current_loop_id = id(asyncio.get_running_loop())
    entry = _PROVIDER_LOCKS.get(prov)
    if entry is not None:
        stored_loop_id, lock = entry
        if current_loop_id == stored_loop_id:
            return lock
    lock = asyncio.Lock()
    _PROVIDER_LOCKS[prov] = (current_loop_id, lock)
    return lock


def register_provider_backoff(provider: str | None, retry_after: float | None) -> None:
    if not provider:
        return
    try:
        ra = float(retry_after) if retry_after is not None else 0.0
    except (TypeError, ValueError):
        return
    if ra <= 0:
        return

    prov = provider.upper()
    until = time.time() + ra
    prev = _PROVIDER_COOLDOWN_UNTIL.get(prov, 0.0)
    if until > prev:
        _PROVIDER_COOLDOWN_UNTIL[prov] = until
        logger.warning(
            "[rate_limiter] %s backoff: %.1fs (do %s)",
            prov,
            ra,
            time.strftime("%H:%M:%S", time.localtime(until)),
        )
        syslog.warning(
            "[rate_limiter] %s backoff: %.1fs (do %s)",
            prov,
            ra,
            time.strftime("%H:%M:%S", time.localtime(until)),
        )

    try:
        from network.quota_tracker import quota_tracker

        quota_tracker.set_provider_cooldown(
            prov, ra, reason=f"register_provider_backoff {ra:.0f}s"
        )
    except Exception as e:
        logger.debug("[rate_limiter] quota_tracker propagacija backoffa: %s", e)


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _header_float(headers, names):
    if not headers:
        return None
    for name in names:
        v = headers.get(name) or headers.get(name.lower()) or headers.get(name.upper())
        fv = _to_float(v)
        if fv is not None:
            return fv
    return None


def _extract_total_tokens(body) -> float | None:
    if not isinstance(body, dict):
        return None

    usage_meta = body.get("usageMetadata")
    if isinstance(usage_meta, dict):
        total = _to_float(usage_meta.get("totalTokenCount"))
        if total and total > 0:
            return total
        prompt = _to_float(usage_meta.get("promptTokenCount")) or 0.0
        candidates = _to_float(usage_meta.get("candidatesTokenCount")) or 0.0
        if prompt > 0 or candidates > 0:
            return prompt + candidates

    usage = body.get("usage")
    if isinstance(usage, dict):
        total = usage.get("total_tokens")
        if total is None:
            prompt = _to_float(usage.get("prompt_tokens")) or 0.0
            completion = _to_float(usage.get("completion_tokens")) or 0.0
            total = prompt + completion
        result = _to_float(total)
        if result and result > 0:
            return result

    meta = body.get("meta")
    if isinstance(meta, dict):
        tokens = meta.get("tokens")
        if isinstance(tokens, dict):
            inp = _to_float(tokens.get("input_tokens")) or 0.0
            out = _to_float(tokens.get("output_tokens")) or 0.0
            if inp > 0 or out > 0:
                return inp + out

    return None


def register_provider_runtime_limits(
    provider: str | None, headers=None, body=None
) -> None:
    if not provider:
        return
    prov = provider.upper()

    rpm_limit = _header_float(
        headers,
        [
            "x-ratelimit-limit-requests",
            "ratelimit-limit",
            "x-limit-requests",
        ],
    )
    tpm_limit = _header_float(
        headers,
        [
            "x-ratelimit-limit-tokens",
            "ratelimit-limit-tokens",
            "x-limit-tokens",
        ],
    )
    token_cost = _extract_total_tokens(body)

    rpm_gap = (60.0 / rpm_limit) if (rpm_limit and rpm_limit > 0) else 0.0
    tpm_gap = (
        (60.0 * token_cost / tpm_limit)
        if (tpm_limit and tpm_limit > 0 and token_cost and token_cost > 0)
        else 0.0
    )

    observed_gap = max(rpm_gap, tpm_gap, 0.0)
    if observed_gap <= 0:
        return

    observed_gap = min(observed_gap * 1.15, 20.0)

    prev = _PROVIDER_DYNAMIC_GAP.get(prov, 0.0)
    if prev <= 0:
        _PROVIDER_DYNAMIC_GAP[prov] = observed_gap
        logger.info(
            "[rate_limiter] %s: dinamički gap inicijaliziran na %.2fs",
            prov,
            observed_gap,
        )
    else:
        new_gap = (0.70 * prev) + (0.30 * observed_gap)
        _PROVIDER_DYNAMIC_GAP[prov] = new_gap
        if abs(new_gap - prev) > 0.5:
            logger.debug(
                "[rate_limiter] %s: dinamički gap %.2fs→%.2fs", prov, prev, new_gap
            )


import threading as _threading

_key_semaphores: dict[str, _threading.Semaphore] = {}
_key_semaphores_lock = _threading.Lock()
MAX_CONCURRENT_PER_KEY = 1

_PROVIDER_SEMAPHORES: dict[str, _threading.Semaphore] = {}
_PROVIDER_SEMAPHORES_LOCK = _threading.Lock()
MAX_CONCURRENT_PER_PROVIDER = 2  # default
_PROVIDER_MAX_CONCURRENT = {
    "GEMMA": 10,
    "GEMINI": 8,
    "GROQ": 4,
    "NVIDIA": 2,
    "CLOUDFLARE": 2,
}

# FIX: globalna kocnica preko SVIH provajdera zajedno — sve ide sa istog
# IP-a, pa ni per-provider semafori ne sprjecavaju da npr. 6 paralelnih
# chunkova istovremeno gadja 6 RAZLICITIH provajdera u istom trenutku,
# ili da se vise chunkova probudi iz "svi provajderi u cooldownu" sna
# u istoj sekundi i svi navale odjednom.
MAX_CONCURRENT_GLOBAL = 8  # FIX: bilo 4 — s 13 Gemma + 9 Gemini ključeva možemo više
_GLOBAL_SEMAPHORE = _threading.Semaphore(MAX_CONCURRENT_GLOBAL)
_GLOBAL_MIN_GAP = 0.4
_GLOBAL_LAST_CALL_LOCK = _threading.Lock()
_GLOBAL_LAST_CALL = 0.0


def get_key_semaphore(key: str) -> _threading.Semaphore:
    with _key_semaphores_lock:
        if key not in _key_semaphores:
            _key_semaphores[key] = _threading.Semaphore(MAX_CONCURRENT_PER_KEY)
        return _key_semaphores[key]


def get_provider_semaphore(provider: str) -> _threading.Semaphore:
    prov = provider.upper()
    with _PROVIDER_SEMAPHORES_LOCK:
        if prov not in _PROVIDER_SEMAPHORES:
            limit = _PROVIDER_MAX_CONCURRENT.get(prov, MAX_CONCURRENT_PER_PROVIDER)
            _PROVIDER_SEMAPHORES[prov] = _threading.Semaphore(limit)
        return _PROVIDER_SEMAPHORES[prov]


async def _throttle_provider(provider: str | None, key: str | None = None) -> None:
    if not provider:
        return

    prov = provider.upper()

    # FIX: globalni stagger — bez obzira na provajdera, ne dozvoli da dva
    # zahtjeva krenu u istoj pod-sekundnoj sekundi.
    global _GLOBAL_LAST_CALL
    # R5-10 stagger: termin se REZERVIRA unutar brave. Prije su svi koji stignu odjednom
    # procitali isti _GLOBAL_LAST_CALL, cekali isto i krenuli zajedno.
    with _GLOBAL_LAST_CALL_LOCK:
        _now_g = time.time()
        _slot_g = max(_now_g, _GLOBAL_LAST_CALL + _GLOBAL_MIN_GAP)
        _GLOBAL_LAST_CALL = _slot_g
        global_wait = _slot_g - _now_g
    if global_wait > 0:
        await asyncio.sleep(global_wait + random.uniform(0.05, 0.25))

    provider_cooldown_until = _PROVIDER_COOLDOWN_UNTIL.get(prov, 0.0)
    now = time.time()
    if provider_cooldown_until > now:
        wait = min(provider_cooldown_until - now, 120.0)
        if wait > 0:
            logger.info("[rate_limiter] %s cooldown aktivan — čekam %.1fs", prov, wait)
            await asyncio.sleep(wait)

    base_gap = _provider_gap(prov)
    dynamic_gap = _PROVIDER_DYNAMIC_GAP.get(prov, 0.0)
    base_gap = max(base_gap, dynamic_gap)

    if key:
        composite = f"{prov}:{key}"
        with _LAST_CALLS_KEY_LOCK:
            last_sent = _LAST_CALLS_KEY.get(composite, 0.0)
    else:
        last_sent = _LAST_CALLS.get(prov, 0.0)

    gap = base_gap + random.uniform(0.5, 1.5)
    wait = (last_sent + gap) - time.time()

    if wait > 0:
        logger.debug(
            "[rate_limiter] %s ...%s throttle %.2fs (gap=%.1f+jitter)",
            prov,
            (key or "")[-4:],
            wait,
            base_gap,
        )
        await asyncio.sleep(wait)

    # FIX #2: Provajderi s globalnim account-level RPM limitom (Groq, Cerebras).
    # Per-key throttle nije dovoljan — N ključeva može krenuti paralelno i svi
    # pogoditi isti globalni limit. Ovdje dodajemo provider-level serijalizaciju:
    # čekamo dok od zadnjeg BILO KOJEG poziva na taj provajder ne prođe globalni gap.
    if prov in _PROVIDERS_WITH_GLOBAL_RPM:
        global_gap = _provider_global_rpm_gap(prov)
        with _PROVIDER_GLOBAL_LAST_CALL_LOCK:
            # R5-10: rezervacija termina (isti razlog kao gore)
            _now_p = time.time()
            _slot_p = max(_now_p, _PROVIDER_GLOBAL_LAST_CALL.get(prov, 0.0) + global_gap)
            _PROVIDER_GLOBAL_LAST_CALL[prov] = _slot_p
            global_wait = _slot_p - _now_p
        if global_wait > 0:
            logger.debug(
                "[rate_limiter] %s global RPM throttle %.2fs (gap=%.1fs)",
                prov,
                global_wait,
                global_gap,
            )
            await asyncio.sleep(global_wait)

    now_sending = time.time()
    if key:
        composite = f"{prov}:{key}"
        with _LAST_CALLS_KEY_LOCK:
            _LAST_CALLS_KEY[composite] = now_sending
    else:
        _LAST_CALLS[prov] = now_sending


async def _acquire_async(sem, max_cekanje: float = 240.0) -> None:
    """Zauzmi semafor bez blokiranja niti; prekid (cancel) ne ostavlja zauzet slot."""
    t0 = time.monotonic()
    while not sem.acquire(blocking=False):
        if time.monotonic() - t0 > max_cekanje:
            raise RuntimeError("semafor: slot nije oslobođen u %.0fs" % max_cekanje)
        await asyncio.sleep(0.05 + random.uniform(0.0, 0.1))


def _cekanje_za_razlog(reason: str):
    """R5-6: sekunde cekanja za razlog nedostupnosti (isti pragovi kao u _acquire_key_orig);
    None ako se za taj razlog ne ceka (RPD i ostalo)."""
    import re as _re

    r = reason or ""
    m = _re.search(r"([\d.]+)s", r)
    try:
        broj = float(m.group(1)) if m else None
    except ValueError:
        broj = None
    _mg = _re.search(r"min_gap \(([\d.]+)s < ([\d.]+)s\)", r)
    if _mg:  # (prošlo < traženo): čekaj razliku, ne prvi broj
        try:
            return min(max(float(_mg.group(2)) - float(_mg.group(1)), 0.0) + 0.3, 15.0)
        except ValueError:
            return 5.0
    if "min_gap" in r or ("cooldown" in r and "čekanje" in r):
        return min(broj if broj is not None else 5.0, 15.0)
    if "cooldown" in r:
        return min(max(broj if broj is not None else 30.0, 1.0), 60.0)  # "0s" je zaokruženo (<0.5s), ne nula
    if "tpm_gate" in r:
        return min((broj if broj is not None else 30.0) + 1.0, 90.0)
    return None


async def _provjeri_nakon_semafora(provider, key):
    """R4-18: dok je blok cekao na semafore, prethodni poziv je mogao dobiti 429/cooldown ili tek
    poslati zahtjev. Ponovna provjera: min_gap se docekuje (najvise 5 s); cooldown/RPD/tpm_gate
    baca RuntimeError (pozivatelj otpusta slotove, http_client prelazi na sljedeci kljuc)."""
    import re as _re

    try:
        from network.quota_tracker import quota_tracker

        ok, reason = quota_tracker.is_key_available(provider, key)
    except Exception:
        return
    if ok:
        return
    if "min_gap" in reason:
        brojevi = _re.findall(r"([\d.]+)s", reason)
        ostalo = 1.0
        if len(brojevi) >= 2:
            try:
                ostalo = float(brojevi[1]) - float(brojevi[0])
            except ValueError:
                ostalo = 1.0
        await asyncio.sleep(min(max(ostalo, 0.0) + 0.05, 5.0))
        return
    raise RuntimeError(f"Ključ nedostupan nakon čekanja na semafor: {reason}")


async def acquire_key(key: str, provider: str | None = None):
    """R5-6: nakon cekanja dostupnost kljuca se provjerava ponovo (do 3 provjere, najvise
    2 cekanja). Prije se nakon sleepa slijepo nastavljalo i kljuc je mogao biti jos u cooldownu."""
    if provider:
        for _krug in range(3):
            try:
                from network.quota_tracker import quota_tracker

                ok, reason = quota_tracker.is_key_available(provider, key)
            except Exception:
                break
            if ok:
                break
            wait_s = _cekanje_za_razlog(reason)
            if wait_s is None:
                break  # RPD i ostalo: _acquire_key_orig baca RuntimeError
            if _krug == 2:
                raise RuntimeError(f"Ključ nedostupan nakon čekanja: {reason}")
            await asyncio.sleep(wait_s)
    await _acquire_key_orig(key, provider)


async def _acquire_key_orig(key: str, provider: str | None = None):
    if provider:
        try:
            from network.quota_tracker import quota_tracker

            ok, reason = quota_tracker.is_key_available(provider, key)
            if not ok:
                if "min_gap" in reason or (
                    "cooldown" in reason and "čekanje" in reason
                ):
                    import re as _re

                    match = _re.search(r"([\d.]+)s", reason)
                    wait_s = min(float(match.group(1)) if match else 5.0, 15.0)
                    syslog.debug(
                        "[rate_limiter] %s ...%s čekam %.1fs — %s",
                        provider.upper(),
                        key[-4:],
                        wait_s,
                        reason,
                    )
                    await asyncio.sleep(wait_s)
                elif "cooldown" in reason:
                    # timeout/429 cooldown — čekamo stvarni ostatak, ne max 15s
                    # kako bismo izbjegli feedback loop (worker proba, opet timeout,
                    # opet cooldown, ukupno > 90s → novi timeout → novi cooldown)
                    import re as _re

                    match = _re.search(r"([\d.]+)s", reason)
                    wait_s = min(float(match.group(1)) if match else 30.0, 60.0)
                    syslog.debug(
                        "[rate_limiter] %s ...%s cooldown čekam %.1fs — %s",
                        provider.upper(),
                        key[-4:],
                        wait_s,
                        reason,
                    )
                    await asyncio.sleep(wait_s)
                elif "tpm_gate" in reason:
                    import re as _re

                    match = _re.search(r"([\d.]+)s", reason)
                    wait_s = float(match.group(1)) if match else 30.0
                    # FIX #5b: buffer iznad 60s (stvarni wait može biti 60-90s)
                    wait_s = min(wait_s + 1.0, 90.0)
                    syslog.debug(
                        "[rate_limiter] %s ...%s tpm_gate cekam %.1fs — %s",
                        provider.upper(),
                        key[-4:],
                        wait_s,
                        reason,
                    )
                    await asyncio.sleep(wait_s)
                elif "RPD" in reason or "dnevna" in reason.lower():
                    syslog.debug(
                        "[rate_limiter] %s ...%s skip — %s",
                        provider.upper(),
                        key[-4:],
                        reason,
                    )
                    raise RuntimeError(f"Ključ nedostupan (RPD): {reason}")
                else:
                    syslog.debug(
                        "[rate_limiter] %s ...%s skip — %s",
                        provider.upper(),
                        key[-4:],
                        reason,
                    )
                    raise RuntimeError(f"Ključ nedostupan: {reason}")
        except ImportError:
            logger.exception("[C1_http] rate_limiter.py:444 ImportError")
        except RuntimeError:
            raise

    # Throttle PRIJE semaphore — ne blokiramo ostale ključeve dok čekamo gap/cooldown
    await _throttle_provider(provider, key=key)

    # 2026-11-24: slotovi se zauzimaju bez blokirajućih niti. Stari kod (to_thread(sem.acquire))
    # je pri prekidu poziva (asyncio.wait_for u verifikatoru) ostavljao zauzet slot koji nitko
    # nije oslobodio; nakon 8 takvih globalni semafor je bio prazan i sve je stalo satima.
    _zauzeto = []
    try:
        if provider:
            prov_sem = get_provider_semaphore(provider)
            await _acquire_async(prov_sem)
            _zauzeto.append(prov_sem)
        # FIX: globalna kocnica preko SVIH provajdera — vidi MAX_CONCURRENT_GLOBAL
        await _acquire_async(_GLOBAL_SEMAPHORE)
        _zauzeto.append(_GLOBAL_SEMAPHORE)
        sem = get_key_semaphore(key)
        await _acquire_async(sem)
        _zauzeto.append(sem)
        if provider:
            await _provjeri_nakon_semafora(provider, key)
    except BaseException:
        for _s in reversed(_zauzeto):
            try:
                _s.release()
            except Exception:
                pass
        raise
    logger.debug(
        "[rate_limiter] semafori zauzeti: ...%s (%s)", key[-4:], (provider or "").upper()
    )

    # S01/R4-18: dostupnost se provjerava ponovo TEK NAKON uzimanja semafora. Blok koji je
    # cekao iza poziva sto je upravo dobio 429 ili poslao zahtjev inace bi isao na kljuc u
    # cooldownu / unutar min_gap. Kratko cekanje (do 5 s) se prihvaca, duze oslobadja slotove.
    if provider:
        try:
            from network.quota_tracker import quota_tracker as _qt_s01

            _razlog_s01 = None
            for _pokusaj_s01 in range(2):
                try:
                    _ok_s01, _r_s01 = _qt_s01.is_key_available(provider, key)
                except Exception:
                    _ok_s01, _r_s01 = True, ""
                if _ok_s01:
                    _razlog_s01 = None
                    break
                _razlog_s01 = _r_s01
                _w_s01 = _cekanje_za_razlog(_r_s01)
                if _pokusaj_s01 == 1 or _w_s01 is None or _w_s01 > 5.0:
                    break
                await asyncio.sleep(_w_s01)
            if _razlog_s01:
                raise RuntimeError(f"Ključ nedostupan nakon čekanja na red: {_razlog_s01}")
        except ImportError:
            pass
        except BaseException:
            for _s_s01 in reversed(_zauzeto):
                try:
                    _s_s01.release()
                except Exception:
                    pass
            raise

    if provider:
        try:
            from network.quota_tracker import quota_tracker

            quota_tracker.record_request(provider, key)
        except Exception:
            logger.exception("[C1_http] rate_limiter.py:488 Exception")


def release_key(key: str, provider: str | None = None):
    try:
        _GLOBAL_SEMAPHORE.release()
        logger.debug("[rate_limiter] GLOBAL-semaphore oslobođen")
    except Exception:
        logger.debug("[C3_fallback] rate_limiter.py:496 Exception")
    sem = _key_semaphores.get(key)
    if sem is not None:
        sem.release()
        logger.debug("[rate_limiter] key-semaphore oslobođen: ...%s", key[-4:])
        syslog.debug("[rate_limiter] key-semaphore oslobođen: ...%s", key[-4:])
    if provider:
        prov_sem = _PROVIDER_SEMAPHORES.get(provider.upper())
        if prov_sem is not None:
            prov_sem.release()
            logger.debug("[rate_limiter] %s IP-semaphore oslobođen", provider.upper())
            syslog.debug("[rate_limiter] %s IP-semaphore oslobođen", provider.upper())