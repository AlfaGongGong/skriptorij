"""api/routes/monitor.py — Real-time praćenje stanja ključeva."""

import logging
logger = logging.getLogger(__name__)
import contextlib
import time
from datetime import UTC, datetime

from flask import Blueprint, jsonify, request

from config.settings import SHARED_STATS

bp = Blueprint("monitor", __name__)


def _do_reseta(now, ponoc_utc):
    """F17: dnevna kvota Googlea resetira se u ponoć PACIFIC (ne UTC)."""
    try:
        from network.quota_tracker import sekundi_do_reseta

        return sekundi_do_reseta(now)
    except Exception:
        return ponoc_utc - now


def _modeli_kljuca(qt, prov, key):
    """F17: poziva danas (Pacific dan) i cooldown po modelu za jedan ključ."""
    out = []
    if not qt:
        return out
    try:
        from network.quota_tracker import dan_kvote

        dan = dan_kvote()
        pq = qt._providers.get(prov)
        if pq is None:
            return out
        with pq._lock:
            kq = pq._keys.get(key)
        if kq is None:
            return out
        now = time.time()
        with kq._lock:
            rpd = {mm: int(e.get("n", 0)) for mm, e in kq._model_rpd.items() if e.get("dan") == dan}
            cds = {mm: (u, r) for mm, (u, r) in kq._model_cd.items() if u > now}
        for mm in sorted(set(rpd) | set(cds)):
            u, r = cds.get(mm, (0.0, ""))
            out.append(
                {
                    "model": mm,
                    "n": rpd.get(mm, 0),
                    "cd_left": round(max(0.0, u - now), 1),
                    "cd_reason": r or None,
                }
            )
    except Exception:
        logger.debug("[F17] _modeli_kljuca Exception")
    return out


def _fleet():
    from api_fleet import get_active_fleet

    return get_active_fleet()


@bp.route("/api/monitor/status", methods=["GET"])
def status():
    fleet = _fleet()
    if fleet is None:
        return jsonify(
            {
                "status": "INICIJALIZACIJA",
                "message": "FleetManager nije registrovan (engine se još pokreće)",
                "providers": {},
            }
        )
    now = time.time()
    utc = datetime.now(UTC)
    ponoc = utc.replace(hour=0, minute=0, second=0, microsecond=0).timestamp() + 86400

    # QuotaTracker
    try:
        from network.quota_tracker import quota_tracker as qt
    except Exception:
        qt = None

    # Provider profili (RPM/RPD)
    try:
        from config.ai_config import PROVIDER_PROFILES as PP
    except Exception:
        PP = {}

    out = {
        "utc": utc.strftime("%H:%M:%S"),
        "ts": now,
        "reset_in_s": _do_reseta(now, ponoc),
        "providers": {},
    }

    for prov, keys in fleet.fleet.items():
        if not keys:
            continue
        pu = prov.upper()
        pd = {"model": fleet.get_active_model(pu), "keys": []}
        prof = PP.get(pu)
        if prof:
            pd["rpm"] = getattr(prof, "rpm_limit", None)
            pd["rpd"] = getattr(prof, "rpd_limit", None)
        for ks in keys:
            k = ks.key if hasattr(ks, "key") else str(ks)
            short = k[:6] + "…" + k[-4:] if len(k) > 12 else k[:10]
            kd = {
                "key": short,
                "available": getattr(ks, "available", None),
                "success_rate": round(getattr(ks, "success_rate", 0.0), 3),
                "calls_ok": getattr(ks, "calls_ok", 0),
                "calls_failed": getattr(ks, "calls_failed", 0),
                "total_requests": getattr(ks, "total_requests", 0),
                "last_used_ago": round(now - getattr(ks, "last_used", 0.0), 1)
                if getattr(ks, "last_used", 0.0)
                else None,
                "cooldown_left": round(
                    max(0, getattr(ks, "cooldown_until", 0.0) - now), 1
                ),
                "cooldown_reason": getattr(ks, "cooldown_reason", None),
            }
            if qt:
                try:
                    ok, reason = qt.is_key_available(pu, k)
                    kd["qt_available"] = ok
                    kd["qt_reason"] = None if ok else reason
                except Exception:
                    logger.debug("[C3_fallback] monitor.py:87 Exception")
            kd["modeli"] = _modeli_kljuca(qt, pu, k)
            pd["keys"].append(kd)
        pd["n_total"] = len(pd["keys"])
        pd["n_available"] = sum(1 for x in pd["keys"] if x.get("available"))
        out["providers"][prov] = pd

    return jsonify(out)


@bp.route("/api/monitor/reset_key", methods=["POST"])
def reset_key():
    data = request.get_json(silent=True) or {}
    prov = (data.get("provider") or "").upper()
    prefix = data.get("key_prefix") or ""
    if not prov or not prefix:
        return jsonify({"ok": False, "error": "provider i key_prefix"}), 400
    fleet = _fleet()
    hit = 0
    try:
        from network.quota_tracker import quota_tracker as qt
    except Exception:
        qt = None
    for ks in fleet.fleet.get(prov, []):
        k = ks.key if hasattr(ks, "key") else str(ks)
        if k.startswith(prefix):
            if hasattr(ks, "cooldown_until"):
                ks.cooldown_until = 0.0
            if hasattr(ks, "cooldown_reason"):
                ks.cooldown_reason = None
            if qt:
                with contextlib.suppress(Exception):
                    qt.reset(prov, k)
            hit += 1
    return jsonify({"ok": True, "reset": hit})


@bp.route("/api/monitor/audit", methods=["GET"])
def audit():
    """Vraca audit_events kao JSON. Inkrementalno preko ?since=id."""
    since = request.args.get("since", type=int, default=0)
    events = SHARED_STATS.get("audit_events", [])
    next_id = SHARED_STATS.get("audit_next_id", 1)
    filtered = [e for e in events if e.get("id", 0) > since]
    return jsonify(
        {
            "events": filtered,
            "next_id": next_id,
            "since": since,
        }
    )