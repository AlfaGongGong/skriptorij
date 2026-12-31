"""Rute za API kljuceve i sigurno citanje/pisanje dev_api.json."""
import json
import logging
import re
import threading
import time
from pathlib import Path

import requests
from flask import jsonify, request

logger = logging.getLogger("booklyfi.app")

_PING_CONNECT_TIMEOUT = 8
_PING_READ_TIMEOUT = 20
_MAX_PING_ERROR_LEN = 120


# L56: dev_api.json = cijela flota API kljuceva. Strogo citanje (neispravan JSON se NIKAD
# ne prepisuje), sigurnosna kopija .bak (samo kad je trenutni fajl ispravan) i atomski zapis.
_KEYS_LOCK = threading.Lock()


class _KeysCfgError(Exception):
    pass


def _keys_cfg_load(cfg_path):
    p = Path(cfg_path)
    if not p.exists():
        return {}
    txt = p.read_text("utf-8")
    if not txt.strip():
        return {}
    try:
        cfg = json.loads(txt)
    except ValueError as e:
        raise _KeysCfgError("dev_api.json nije ispravan JSON: " + str(e)[:80]) from e
    if not isinstance(cfg, dict):
        raise _KeysCfgError("dev_api.json nije JSON objekt")
    return cfg


def _prov_cist(provider: str) -> str:
    return re.sub(r"[^A-Z0-9_]", "", provider.upper())


def _kljucevi_stavke(raw) -> list:
    """(oznaka, kljuc) istim redom kao FleetManager; oznaka je indeks liste ili ime u dictu."""
    if isinstance(raw, list):
        parovi = list(enumerate(raw))
    elif isinstance(raw, dict):
        parovi = [(k, v.get("key", k) if isinstance(v, dict) else v) for k, v in raw.items()]
    else:
        parovi = []
    return [(o, s.strip()) for o, s in parovi if isinstance(s, str) and s.strip()]


def _dodaj_kljuc(cfg: dict, prov: str, key: str) -> None:
    raw = cfg.setdefault(prov, [])
    if any(k == key for _, k in _kljucevi_stavke(raw)):
        return
    if isinstance(raw, list):
        raw.append(key)
    elif isinstance(raw, dict):
        n = len(raw) + 1
        while f"key_{n}" in raw:
            n += 1
        raw[f"key_{n}"] = key
    else:
        cfg[prov] = [key]


def _keys_cfg_save(cfg_path, cfg):
    import shutil as _sh

    from utils.file_utils import atomic_write_json

    p = Path(cfg_path)
    if p.exists():
        try:
            if isinstance(json.loads(p.read_text("utf-8")), dict):
                _sh.copy2(p, p.with_suffix(p.suffix + ".bak"))
        except Exception:
            logger.warning("[kljucevi] config nije citljiv, .bak ostaje", exc_info=True)
    atomic_write_json(p, cfg)


def rute(app, cfg_put, flota):
    """cfg_put() daje putanju configa, flota() zajednicku flotu."""
    # API KLJUČEVI
    # ═════════════════════════════════════════════════════════════════════════

    @app.route("/api/keys")
    def api_keys_get():
        try:
            fleet = flota()
            result = {}
            for prov, keys in fleet.fleet.items():
                if keys:
                    result[prov] = [ks.masked for ks in keys]
            return jsonify(result)
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/keys/<provider>", methods=["POST"])
    def api_keys_add(provider):
        try:
            data = request.get_json(force=True) or {}
            key = data.get("key", "").strip()
            if not key or len(key) < 8:
                return jsonify({"error": "Ključ je prekratak (min 8 znakova)"}), 400
            prov_u = _prov_cist(provider)
            if not prov_u:
                return jsonify({"error": "Neispravan naziv provajdera"}), 400
            cfg_path = Path(cfg_put())
            with _KEYS_LOCK:
                try:
                    cfg = _keys_cfg_load(cfg_path)
                except _KeysCfgError as _ke:
                    return jsonify({"error": str(_ke), "hint": "dev_api.json nije izmijenjen"}), 409
                _dodaj_kljuc(cfg, prov_u, key)
                _keys_cfg_save(cfg_path, cfg)
            flota().reload()
            return jsonify({"ok": True, "provider": prov_u})
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/keys/<provider>/<int:index>", methods=["DELETE"])
    def api_keys_delete(provider, index):
        try:
            prov_u = _prov_cist(provider)
            if not prov_u:
                return jsonify({"error": "Neispravan naziv provajdera"}), 400
            cfg_path = Path(cfg_put())
            with _KEYS_LOCK:
                try:
                    cfg = _keys_cfg_load(cfg_path)
                except _KeysCfgError as _ke:
                    return jsonify({"error": str(_ke), "hint": "dev_api.json nije izmijenjen"}), 409
                if prov_u not in cfg:
                    return jsonify({"error": "Provajder nije pronađen"}), 404
                stavke = _kljucevi_stavke(cfg[prov_u])
                if index >= len(stavke):
                    return jsonify({"error": "Index van granica"}), 400
                oznaka, removed = stavke[index]
                del cfg[prov_u][oznaka]
                _keys_cfg_save(cfg_path, cfg)
            flota().reload()
            return jsonify({"ok": True, "removed": removed[:8] + "..."})
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/keys/<provider>/<int:index>/ping", methods=["POST"])
    def api_keys_ping(provider, index):
        try:
            from config.ai_config import GOOGLE_MODEL_POOL, MODEL_MAP, get_gemini_url
            from network.provider_urls import get_url as _get_provider_url

            prov_u = re.sub(r"[^A-Z0-9_]", "", provider.upper())
            if not prov_u:
                return jsonify({"error": "Neispravan naziv provajdera"}), 400

            cfg_path = Path(cfg_put())
            cfg = json.loads(cfg_path.read_text("utf-8"))
            raw = cfg.get(prov_u)
            if raw is None:
                return jsonify({"error": "Provajder nije pronađen"}), 404

            keys_list = [k for _, k in _kljucevi_stavke(raw)]
            if index < 0 or index >= len(keys_list):
                return jsonify({"error": "Index van granica"}), 400

            key = str(keys_list[index]).strip()
            if not key:
                return jsonify({"error": "Prazan ključ"}), 400

            model = MODEL_MAP.get(prov_u, "")
            if not model and prov_u == "GEMINI":
                model = GOOGLE_MODEL_POOL[0]["model"]

            if prov_u in ("GEMINI", "GEMMA"):
                url = get_gemini_url(model)
                headers = {"Content-Type": "application/json", "x-goog-api-key": key}
                payload = {
                    "contents": [{"role": "user", "parts": [{"text": "ok"}]}],
                    "generationConfig": {"temperature": 0.0, "maxOutputTokens": 1},
                }
            else:
                try:
                    url = _get_provider_url(prov_u)
                except Exception:
                    return jsonify({"error": f"Nepodržan provajder: {prov_u}"}), 400
                headers = {
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {key}",
                }
                payload = {
                    "model": model,
                    "max_tokens": 1,
                    "messages": [{"role": "user", "content": "ok"}],
                }

            t0 = time.time()
            resp = requests.post(
                url,
                headers=headers,
                json=payload,
                timeout=(_PING_CONNECT_TIMEOUT, _PING_READ_TIMEOUT),
            )
            latency = int((time.time() - t0) * 1000)
            sc = resp.status_code

            if sc == 200:
                return jsonify({"ok": True, "latency_ms": latency, "status_code": sc})
            if sc == 429:
                try:
                    body = resp.json()
                    err = (
                        body.get("error", {}).get("message", str(body))[
                            :_MAX_PING_ERROR_LEN
                        ]
                        if isinstance(body, dict)
                        else str(body)[:_MAX_PING_ERROR_LEN]
                    )
                except Exception:
                    err = "Rate limit"
                return jsonify(
                    {
                        "ok": False,
                        "latency_ms": latency,
                        "status_code": sc,
                        "error": f"429 Rate limit — {err}",
                    }
                )
            if sc in (401, 403):
                return jsonify(
                    {
                        "ok": False,
                        "latency_ms": latency,
                        "status_code": sc,
                        "error": "Ključ nevažeći (401/403)",
                    }
                )

            try:
                err = str(resp.json())[:_MAX_PING_ERROR_LEN]
            except Exception:
                err = (resp.text or "")[:_MAX_PING_ERROR_LEN]
            return jsonify(
                {
                    "ok": False,
                    "latency_ms": latency,
                    "status_code": sc,
                    "error": err or f"HTTP {sc}",
                }
            )
        except requests.exceptions.Timeout:
            elapsed_ms = (
                int((time.time() - t0) * 1000)
                if "t0" in locals()
                else (_PING_CONNECT_TIMEOUT + _PING_READ_TIMEOUT) * 1000
            )
            return jsonify(
                {
                    "ok": False,
                    "latency_ms": elapsed_ms,
                    "status_code": 0,
                    "error": f"Timeout ({_PING_CONNECT_TIMEOUT + _PING_READ_TIMEOUT}s)",
                }
            )
        except FileNotFoundError:
            return jsonify({"error": "Konfiguracija nije pronađena"}), 404
        except Exception:
            return jsonify({"error": "Greška pri testiranju ključa"}), 500

    # ═════════════════════════════════════════════════════════════════════════

    # ─────────────────────────────────────────────────────────────────────
    # KEY RENEWAL — Smart reset pri obnovi ključa od provajdera
    # ─────────────────────────────────────────────────────────────────────

    @app.route("/api/keys/<provider>/<int:index>/renew", methods=["POST"])
    def api_keys_renew(provider, index):
        """
        Resetuje stanje ključa prema tipu obnove od provajdera.
        Body: { "mode": "rpm_reset" | "rpd_reset" | "full_reset" | "unban" }
        """
        _VALID_RENEWAL_MODES = {"rpm_reset", "rpd_reset", "full_reset", "unban"}
        _RENEWAL_LABELS = {
            "rpm_reset": "Minutni RPM cooldown resetovan",
            "rpd_reset": "Dnevna kvota resetovana (provider ponoćni reset)",
            "full_reset": "Potpuni reset ključa (regenerisan ili operatorski)",
            "unban": "Ključ odbanovan (provider reaktivirao nalog)",
        }
        try:
            prov_u = re.sub(r"[^A-Z0-9_]", "", provider.upper())
            if not prov_u:
                return jsonify({"error": "Neispravan naziv provajdera"}), 400
            data = request.get_json(silent=True) or {}
            mode = data.get("mode", "").strip().lower()
            if mode not in _VALID_RENEWAL_MODES:
                return jsonify(
                    {
                        "error": f"Neispravan mode '{mode}'. Dozvoljeni: {', '.join(sorted(_VALID_RENEWAL_MODES))}",
                        "valid_modes": sorted(_VALID_RENEWAL_MODES),
                    }
                ), 400
            cfg = json.loads(Path(cfg_put()).read_text("utf-8"))
            raw = cfg.get(prov_u)
            if raw is None:
                return jsonify({"error": f"Provajder {prov_u} nije pronađen"}), 404
            keys_list = [k for _, k in _kljucevi_stavke(raw)]
            if index < 0 or index >= len(keys_list):
                return jsonify({"error": "Indeks van opsega"}), 400
            key = keys_list[index].strip()
            if not key:
                return jsonify({"error": "Prazan ključ"}), 400
            from network.key_renewal import renew_key

            result = renew_key(prov_u, key, mode)
            result["mode_label"] = _RENEWAL_LABELS.get(mode, mode)
            return jsonify(result), 200 if result["ok"] else 500
        except FileNotFoundError:
            return jsonify({"error": "Konfiguracija nije pronađena"}), 404
        except Exception:
            logger.exception("[api_keys_renew] Greška")
            return jsonify({"error": "Greška pri resetovanju ključa"}), 500

    @app.route("/api/keys/<provider>/renew_all", methods=["POST"])
    def api_keys_renew_all(provider):
        """
        Resetuje sve ključeve jednog provajdera.
        Body: { "mode": "rpd_reset" | "full_reset" | "unban" }
        """
        _BATCH_MODES = {"rpd_reset", "full_reset", "unban"}
        _RENEWAL_LABELS = {
            "rpd_reset": "Dnevna kvota resetovana (provider ponoćni reset)",
            "full_reset": "Potpuni reset svih ključeva",
            "unban": "Svi ključevi odbanovani",
        }
        try:
            prov_u = re.sub(r"[^A-Z0-9_]", "", provider.upper())
            if not prov_u:
                return jsonify({"error": "Neispravan naziv provajdera"}), 400
            data = request.get_json(silent=True) or {}
            mode = data.get("mode", "").strip().lower()
            if mode not in _BATCH_MODES:
                return jsonify(
                    {
                        "error": f"Neispravan mode '{mode}'. Za renew_all dozvoljeni: {', '.join(sorted(_BATCH_MODES))}",
                        "valid_modes": sorted(_BATCH_MODES),
                    }
                ), 400
            from network.key_renewal import renew_provider

            result = renew_provider(prov_u, mode)
            result["mode_label"] = _RENEWAL_LABELS.get(mode, mode)
            status = (
                200 if result["ok"] else (207 if result.get("success", 0) > 0 else 500)
            )
            return jsonify(result), status
        except Exception:
            logger.exception("[api_keys_renew_all] Greška")
            return jsonify({"error": "Greška pri resetovanju provajdera"}), 500
