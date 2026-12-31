"""P30: server, logiranje i TTS proxy (main.py, config/logging_config.py, config/settings.py, utils/tts_proxy.py)."""
import base64
import io
import json
import os
import subprocess
import sys
import time
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


class _Odg:
    def __init__(self, obj):
        self._b = json.dumps(obj).encode("utf-8")

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _audio(pcm=b"\x01\x02", mime="audio/L16;codec=pcm;rate=16000"):
    return {"candidates": [{"content": {"parts": [{"inlineData": {
        "mimeType": mime, "data": base64.b64encode(pcm).decode()}}]}}]}


def _http(kod):
    return urllib.error.HTTPError("http://x", kod, "greska", {}, io.BytesIO(b""))


def _niz(*koraci, zapis=None):
    koraci = list(koraci)

    def otvori(req, timeout=None):
        if zapis is not None:
            zapis.append(json.loads(req.data.decode("utf-8")))
        k = koraci.pop(0)
        if isinstance(k, Exception):
            raise k
        return _Odg(k)

    return otvori


# ── utils/tts_proxy.py ───────────────────────────────────────────────────────
def test_odabir_glasa():
    from utils import tts_proxy as t
    assert t.odaberi_glas("voice_moj-glas1") == "voice_moj-glas1"
    assert t.odaberi_glas("charon") == "Charon"
    assert t.odaberi_glas("nesto Puck xyz") == "Puck"
    assert t.odaberi_glas(None) == "Kore"
    assert t.odaberi_glas("voice_ lose;") == "Kore"


def test_kljucevi_iz_zahtjeva_i_iz_configa(tmp_path):
    from utils import tts_proxy as t
    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps({"GEMINI": ["A" * 20, {"key": "B" * 20}, "kratko"]}))
    assert t.ucitaj_kljuceve(["C" * 20, 5, "x y z" * 5], str(cfg)) == ["C" * 20]
    assert t.ucitaj_kljuceve("nije lista", str(cfg)) == ["A" * 20, "B" * 20]
    assert t.ucitaj_kljuceve(None, str(tmp_path / "nema.json")) == []


def test_gemini_preskace_429_i_cita_rate():
    from utils import tts_proxy as t
    pcm, rate, greska = t.zovi_gemini_tts(
        "tekst", "Kore", ["K" * 20, "L" * 20], _otvori=_niz(_http(429), _audio()))
    assert (pcm, rate, greska) == (b"\x01\x02", 16000, None)


def test_gemini_svi_kljucevi_padaju():
    from utils import tts_proxy as t
    pcm, rate, greska = t.zovi_gemini_tts(
        "tekst", "Kore", ["K" * 20, "L" * 20], _otvori=_niz(_http(500), _http(429)))
    assert pcm is None and rate is None and greska == "K2: HTTP 429"


def test_gemini_nema_audio():
    from utils import tts_proxy as t
    pcm, _, greska = t.zovi_gemini_tts(
        "t", "Kore", ["K" * 20], _otvori=_niz({"candidates": [{"content": {"parts": [{"text": "x"}]}}]}))
    assert pcm is None and greska == "K1: nema audio"


def test_custom_glas_pada_na_kore_kod_400():
    from utils import tts_proxy as t
    zapis = []
    pcm, rate, g = t.zovi_gemini_tts(
        "t", "voice_abc", ["K" * 20],
        _otvori=_niz(_http(400), _audio(mime="audio/L16"), zapis=zapis))
    assert pcm and g is None and rate == 24000
    assert zapis[0]["generationConfig"]["speechConfig"]["voiceConfig"] == {"voice": "voice_abc"}
    assert zapis[1]["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Kore"


# ── ruta /tts/gemini ─────────────────────────────────────────────────────────
@pytest.fixture()
def tts(monkeypatch):
    import main
    from utils import tts_proxy as t
    monkeypatch.setattr(t, "ucitaj_kljuceve", lambda k, p: ["K" * 20])
    monkeypatch.setattr(t, "ffmpeg_dostupan", lambda: True)
    return main, t


def _kod(odg):
    return odg[1] if isinstance(odg, tuple) else odg.status_code


def _zovi(main, **tijelo):
    with main.app.test_request_context("/tts/gemini", method="POST", json=tijelo):
        return main.tts_gemini_endpoint()


def test_ruta_tijelo_nije_json(tts):
    main, _ = tts
    with main.app.test_request_context("/tts/gemini", method="POST", data="nije json", content_type="text/plain"):
        assert _kod(main.tts_gemini_endpoint()) == 400


def test_ruta_prazan_i_predug_tekst(tts):
    main, t = tts
    assert _kod(_zovi(main, text="   ")) == 400
    assert _kod(_zovi(main, text="a" * (t.MAX_TEKST + 1))) == 413


def test_ruta_bez_ffmpega_je_503(tts, monkeypatch):
    main, t = tts
    monkeypatch.setattr(t, "ffmpeg_dostupan", lambda: False)
    assert _kod(_zovi(main, text="zdravo")) == 503


def test_ruta_svi_kljucevi_pali_je_502(tts, monkeypatch):
    main, t = tts
    monkeypatch.setattr(t, "zovi_gemini_tts", lambda *a, **k: (None, None, "K1: HTTP 429"))
    assert _kod(_zovi(main, text="zdravo")) == 502


def test_ruta_uspjeh_vraca_mp3(tts, monkeypatch):
    main, t = tts
    monkeypatch.setattr(t, "zovi_gemini_tts", lambda *a, **k: (b"pcm", 24000, None))
    monkeypatch.setattr(t, "pcm_u_mp3", lambda pcm, rate=24000: b"MP3DATA")
    odg = _zovi(main, text="zdravo", voice="Charon")
    assert odg.status_code == 200 and odg.mimetype == "audio/mpeg" and odg.get_data() == b"MP3DATA"


def test_ruta_greska_ffmpega_je_500(tts, monkeypatch):
    main, t = tts
    monkeypatch.setattr(t, "zovi_gemini_tts", lambda *a, **k: (b"pcm", 24000, None))

    def pukni(pcm, rate=24000):
        raise RuntimeError("ffmpeg nije uspio")

    monkeypatch.setattr(t, "pcm_u_mp3", pukni)
    assert _kod(_zovi(main, text="zdravo")) == 500


# ── main.py: provjera tudjeg PID-a ───────────────────────────────────────────
def _pokreni(argv, cwd):
    return subprocess.Popen(argv, cwd=str(cwd), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _cekaj(main, pid):
    for _ in range(60):
        if main._pid_je_nasa(pid, ("sh",)) is True:
            return True
        time.sleep(0.05)
    return False


def test_pid_je_nasa_trazi_main_py_iz_mape_projekta(tmp_path):
    import main
    argv = ["sh", "-c", "sleep 30", "main.py"]
    p1 = _pokreni(argv, ROOT)
    p2 = _pokreni(argv, tmp_path)
    p3 = _pokreni(["sh", "-c", "sleep 30", "app.py"], ROOT)
    try:
        if not (_cekaj(main, p1.pid) and _cekaj(main, p2.pid) and _cekaj(main, p3.pid)):
            pytest.skip("/proc/<pid>/cmdline nije citljiv u ovom okruzenju")
        assert main._pid_je_nasa(p1.pid) is True
        assert main._pid_je_nasa(p2.pid) is False
        assert main._pid_je_nasa(p3.pid) is False
    finally:
        for p in (p1, p2, p3):
            p.kill()
            p.wait()


# ── config/logging_config.py ─────────────────────────────────────────────────
def test_konfiguracija_logova_bez_duplikata():
    kod = (
        "import logging, sys\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "from config.logging_config import configure_logging\n"
        "configure_logging(logging.ERROR)\n"
        "configure_logging('ERROR')\n"
        "print('ROOT', logging.getLogger().level)\n"
        "logging.getLogger('p30test').error('PORUKA_P30_XYZ')\n"
        "logging.getLogger('p30test').info('INFO_P30_TIHO')\n"
    )
    env = {**os.environ, "PYTHONIOENCODING": "utf-8",
           "BOOKLYFI_LOG_FILE_LEVEL": "INFO", "BOOKLYFI_LOG_LEVEL": "ERROR"}
    r = subprocess.run([sys.executable, "-c", kod], capture_output=True, text=True,
                       encoding="utf-8", timeout=90, cwd=str(ROOT), env=env)
    assert r.returncode == 0, r.stderr[-500:]
    assert "ROOT 20" in r.stdout          # root nize od konzole: datoteka dobiva INFO
    assert r.stdout.count("PORUKA_P30_XYZ") == 1   # greska samo jednom
    assert "INFO_P30_TIHO" not in r.stdout          # konzola ostaje na ERROR


# ── config/settings.py ───────────────────────────────────────────────────────
def test_int_okolina(monkeypatch):
    from config import settings as s
    monkeypatch.setenv("X_P30_PORT", "abc")
    assert s._int_okolina("X_P30_PORT", 8080) == 8080
    monkeypatch.setenv("X_P30_PORT", "70000")
    assert s._int_okolina("X_P30_PORT", 8080) == 8080
    monkeypatch.setenv("X_P30_PORT", "9090")
    assert s._int_okolina("X_P30_PORT", 8080) == 9090
    monkeypatch.delenv("X_P30_PORT")
    assert s._int_okolina("X_P30_PORT", 8080) == 8080


def test_pamcenje_preskace_iscrpljen_kljuc_i_rotira():
    from utils import tts_proxy as t
    p = t.Pamcenje(sat=lambda: 1000.0)
    kljucevi = ["K" * 20, "L" * 20, "M" * 20]
    pcm, _, greska = t.zovi_gemini_tts(
        "t", "Kore", kljucevi, _otvori=_niz(_http(429), _audio()), pamcenje=p)
    assert pcm and greska is None
    assert [i for i, _ in p.poredak(kljucevi)] == [2, 1]


def test_pamcenje_kad_su_svi_losi_uzima_prvog_slobodnog():
    from utils import tts_proxy as t
    p = t.Pamcenje(sat=lambda: 1000.0)
    p.lose("K" * 20, 500)
    p.lose("L" * 20, 100)
    assert p.poredak(["K" * 20, "L" * 20]) == [(1, "L" * 20)]
