# B01-D2: R16-8 (jedan prag losih blokova), R16-16 (uvoz app.py bez flote i niti), R18b-10 (file_browser)
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

import app as app_mod
import api.file_browser as fb
from config.settings import SHARED_STATS
from core.quality import _QUALITY_RESCUE_THRESHOLD

KORIJEN = Path(__file__).resolve().parents[2]


@pytest.fixture
def klijent():
    a = app_mod.create_app()
    a.config["TESTING"] = True
    with a.test_client() as c:
        yield c


# ---- R16-8
def test_r16_8_losi_blokovi_koriste_jedinstveni_prag(klijent, monkeypatch):
    srednji = round(_QUALITY_RESCUE_THRESHOLD - 0.5, 1)  # prije: iznad 6.5, pa nije bio "los"
    assert srednji > 6.5
    ocjene = {"k_blok_0": srednji, "k_blok_1": 9.4, "k_blok_2": 3.0}
    monkeypatch.setitem(SHARED_STATS, "quality_scores", ocjene)
    a = klijent.get("/api/quality").get_json()
    assert set(a["loši_blokovi"]) == {"k_blok_0", "k_blok_2"}, a
    b = klijent.get("/api/quality_scores").get_json()
    assert set(b["losi_blokovi"]) == {"k_blok_0", "k_blok_2"}, b


# ---- R16-16
def test_r16_16_uvoz_app_ne_stvara_flotu_ni_niti():
    kod = ("import api_fleet, app, threading\n"
           "print(api_fleet._active_fleet is None, any(t.name == 'prime-cache' for t in threading.enumerate()))")
    r = subprocess.run([sys.executable, "-c", kod], cwd=str(KORIJEN), capture_output=True, text=True, timeout=180)
    assert r.stdout.strip().splitlines()[-1] == "True False", (r.stdout[-300:], r.stderr[-300:])


def test_r16_16_pokreni_pozadinske_niti_jednom(monkeypatch):
    import network.model_discovery as md

    poziva = []
    monkeypatch.setattr(md, "prime_cache_sync", lambda f: poziva.append("prime"))
    monkeypatch.setattr(md, "start_background_discovery", lambda f: poziva.append("disc"))
    monkeypatch.setattr(app_mod, "_get_fleet", lambda: types.SimpleNamespace(fleet={}))
    monkeypatch.setattr(app_mod, "_pozadina_pokrenuta", False)
    assert app_mod.pokreni_pozadinske_niti() is True
    assert app_mod.pokreni_pozadinske_niti() is False
    import time

    for _ in range(50):
        if "prime" in poziva:
            break
        time.sleep(0.05)
    assert sorted(poziva) == ["disc", "prime"], poziva


# ---- R18b-10
@pytest.fixture
def mape(tmp_path, monkeypatch):
    src = tmp_path / "in"
    src.mkdir()
    dest = tmp_path / "dest"
    dest.mkdir()
    monkeypatch.setenv("BOOKLYFI_BROWSE_ROOTS", str(src))
    monkeypatch.setattr(fb, "INPUT_DIR", dest)
    return src, dest


def test_r18b_10_ne_prepisuje_postojecu_knjigu(klijent, mape):
    src, dest = mape
    (dest / "a.epub").write_bytes(b"STARA")
    (src / "a.epub").write_bytes(b"NOVA")
    r = klijent.post("/api/upload_from_path", json={"path": str(src / "a.epub")})
    j = r.get_json()
    assert r.status_code == 200 and j["name"] == "a_2.epub" and j["preimenovano"] is True, j
    assert (dest / "a.epub").read_bytes() == b"STARA" and (dest / "a_2.epub").read_bytes() == b"NOVA"
    r2 = klijent.post("/api/upload_from_path", json={"path": str(src / "a.epub")}).get_json()
    assert r2["name"] == "a_2.epub" and r2["vec_postojalo"] is True
    assert sorted(p.name for p in dest.iterdir()) == ["a.epub", "a_2.epub"]


def test_r18b_10_isti_sadrzaj_se_ne_kopira_ponovo(klijent, mape):
    src, dest = mape
    (src / "b.epub").write_bytes(b"ISTO")
    j1 = klijent.post("/api/upload_from_path", json={"path": str(src / "b.epub")}).get_json()
    j2 = klijent.post("/api/upload_from_path", json={"path": str(src / "b.epub")}).get_json()
    assert j1["name"] == j2["name"] == "b.epub" and j2["vec_postojalo"] is True
    assert [p.name for p in dest.iterdir()] == ["b.epub"]


def test_r18b_10_simbolicka_veza_ne_izlazi_iz_mape(klijent, mape, tmp_path):
    src, dest = mape
    izvan = tmp_path / "tajna.epub"
    izvan.write_bytes(b"x")
    try:
        os.symlink(str(izvan), str(src / "veza.epub"))
    except (OSError, NotImplementedError):
        pytest.skip("simbolicke veze nisu dostupne")
    assert klijent.post("/api/upload_from_path", json={"path": str(src / "veza.epub")}).status_code == 403
    assert not list(dest.iterdir())


def test_r18b_10_tijelo_null_je_400(klijent, mape):
    for ruta in ("/api/upload_from_path", "/api/browse_files"):
        r = klijent.post(ruta, data="null", content_type="application/json")
        assert r.status_code == 400, (ruta, r.status_code)


def test_r18b_10_pocetna_mapa_nije_tvrdo_upisana(klijent, mape):
    src, dest = mape
    (src / "k.epub").write_bytes(b"x")
    r = klijent.post("/api/browse_files", json={})
    j = r.get_json()
    assert r.status_code == 200 and j["path"] == str(src) and any(f["name"] == "k.epub" for f in j["files"]), j
    r = klijent.post("/api/browse_files", json={"path": str(src / "nema_ove_mape")})
    assert r.status_code == 200 and r.get_json()["path"] == str(src)
