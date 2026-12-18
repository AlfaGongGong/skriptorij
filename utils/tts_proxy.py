"""Pomocne funkcije za Gemini TTS proxy (main.py: /tts/gemini). P30.

Odvojeno od Flask rute da se moze testirati bez mreze i bez ffmpeg-a.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request

MAX_TEKST = 8000
MAX_KLJUCEVA = 20
ZADANI_MODEL = "gemini-3.1-flash-tts-preview"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

GLASOVI = (
    "Kore", "Puck", "Charon", "Fenrir", "Aoede", "Leda", "Orus", "Zephyr",
    "Autonoe", "Enceladus", "Iapetus", "Umbriel", "Algieba", "Despina",
    "Erinome", "Algenib", "Rasalgethi", "Laomedeia", "Achernar", "Alnilam",
    "Schedar", "Gacrux", "Pulcherrima", "Achird", "Zubenelgenubi",
    "Vindemiatrix", "Sadachbia", "Sadaltager", "Sulafat",
)
_CUSTOM_GLAS = re.compile(r"^voice_[A-Za-z0-9_-]{1,64}$")
_RATE = re.compile(r"rate=(\d{4,6})")


def model_tts() -> str:
    """Model se ne hardkodira (P12): BOOKLYFI_TTS_MODEL nadjacuje zadani."""
    return os.environ.get("BOOKLYFI_TTS_MODEL", "").strip() or ZADANI_MODEL


def odaberi_glas(voice) -> str:
    s = str(voice or "").strip()
    if _CUSTOM_GLAS.match(s):
        return s
    for v in GLASOVI:
        if s.lower() == v.lower():
            return v
    for v in GLASOVI:
        if v.lower() in s.lower():
            return v
    return "Kore"


def glas_config(glas: str) -> dict:
    if glas.startswith("voice_"):
        return {"voiceConfig": {"voice": glas}}
    return {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": glas}}}


def _kao_kljuc(x):
    if isinstance(x, dict):
        x = x.get("key") or x.get("api_key") or x.get("value")
    if isinstance(x, str):
        x = x.strip()
        if 8 <= len(x) <= 256 and not re.search(r"\s", x):
            return x
    return None


def ucitaj_kljuceve(iz_zahtjeva, config_path) -> list:
    """Kljucevi iz zahtjeva; ako ih nema, iz dev_api.json (CONFIG_PATH), polje GEMINI."""
    sirovi = iz_zahtjeva if isinstance(iz_zahtjeva, list) else []
    kljucevi = [k for k in (_kao_kljuc(x) for x in sirovi) if k]
    if not kljucevi:
        try:
            with open(config_path, encoding="utf-8") as f:
                cfg = json.load(f)
            gem = cfg.get("GEMINI", []) if isinstance(cfg, dict) else []
            if isinstance(gem, (str, dict)):
                gem = [gem]
            if isinstance(gem, list):
                kljucevi = [k for k in (_kao_kljuc(x) for x in gem) if k]
        except (OSError, ValueError):
            kljucevi = []
    return kljucevi[:MAX_KLJUCEVA]


def _tijelo(text: str, glas: str) -> dict:
    return {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": glas_config(glas),
        },
    }


def _izvuci_audio(odgovor: dict):
    kandidati = odgovor.get("candidates") or [{}]
    dijelovi = ((kandidati[0] or {}).get("content") or {}).get("parts") or []
    for p in dijelovi:
        inl = p.get("inlineData") or p.get("inline_data") or {}
        if inl.get("data"):
            m = _RATE.search(str(inl.get("mimeType") or inl.get("mime_type") or ""))
            return base64.b64decode(inl["data"]), (int(m.group(1)) if m else 24000)
    return None, None


def zovi_gemini_tts(text, voice, kljucevi, model=None, timeout=30, _otvori=None):
    """Vraca (pcm, rate, None) ili (None, None, poruka_zadnje_greske).

    Custom glas (voice_*) nikad nije bio proban protiv API-ja (nepotvrdjeno):
    kod HTTP 400 jednom se pada na Kore da zahtjev ne propadne.
    """
    otvori = _otvori or urllib.request.urlopen
    glas = odaberi_glas(voice)
    url = GEMINI_URL.format(model=model or model_tts())
    zadnja = "nema kljuceva"
    for i, kljuc in enumerate(kljucevi):
        for pokusaj in (0, 1):
            try:
                req = urllib.request.Request(
                    url,
                    data=json.dumps(_tijelo(text, glas)).encode("utf-8"),
                    headers={"Content-Type": "application/json", "x-goog-api-key": kljuc},
                    method="POST",
                )
                with otvori(req, timeout=timeout) as r:
                    odgovor = json.loads(r.read().decode("utf-8"))
                pcm, rate = _izvuci_audio(odgovor)
                if pcm:
                    return pcm, rate, None
                zadnja = f"K{i + 1}: nema audio"
                break
            except urllib.error.HTTPError as e:
                zadnja = f"K{i + 1}: HTTP {e.code}"
                if e.code == 400 and glas.startswith("voice_") and pokusaj == 0:
                    glas = "Kore"
                    continue
                break
            except Exception as e:  # mreza, JSON, ...
                zadnja = f"K{i + 1}: {type(e).__name__}: {str(e)[:80]}"
                break
    return None, None, zadnja


def ffmpeg_dostupan() -> bool:
    return shutil.which("ffmpeg") is not None


def pcm_u_mp3(pcm: bytes, rate: int = 24000) -> bytes:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg nije instaliran")
    with tempfile.TemporaryDirectory(prefix="tts_") as d:
        ulaz = os.path.join(d, "u.raw")
        izlaz = os.path.join(d, "i.mp3")
        with open(ulaz, "wb") as f:
            f.write(pcm)
        try:
            subprocess.run(
                [ffmpeg, "-y", "-f", "s16le", "-ar", str(int(rate)), "-ac", "1",
                 "-i", ulaz, "-codec:a", "libmp3lame", "-b:a", "128k", izlaz],
                check=True, capture_output=True, timeout=60,
            )
        except subprocess.CalledProcessError as e:
            raise RuntimeError("ffmpeg nije uspio: " + e.stderr.decode("utf-8", "ignore")[-200:]) from e
        except subprocess.TimeoutExpired as e:
            raise RuntimeError("ffmpeg je prekoracio 60 s") from e
        with open(izlaz, "rb") as f:
            return f.read()
