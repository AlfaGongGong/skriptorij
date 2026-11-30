import json
import threading
import time

import pytest

from core.kalkovi import rod_detektor as rd


@pytest.fixture(autouse=True)
def _izolacija(tmp_path, monkeypatch):
    monkeypatch.setattr(rd, "REGISTRI_DIR", tmp_path / "reg")
    monkeypatch.setattr(rd, "DB_PATH", tmp_path / "karantena.db")
    rd._rx_korekcije.cache_clear()


def test_tada_zatim_on_nisu_likovi():
    det = rd.RodDetektor()
    tekst = (
        "Tada je rekla da ide. Tada je otišla kući. Zatim je rekao ne. "
        "Zatim je rekao da. On je rekao istinu. On je rekao još."
    )
    det.primijeni(tekst, knjiga_id="f15a")
    podaci = det._dohvati_registar("f15a")._data
    for ime in ("Tada", "Zatim", "On"):
        assert ime not in podaci


def test_pravi_lik_se_registrira_i_ispravlja():
    det = rd.RodDetektor()
    tekst = (
        "Marija je rekla da dolazi. Marija je otišla kući. "
        "Marija je vidjela sve. Marija je rekao ne."
    )
    out, n = det.primijeni(tekst, knjiga_id="f15b")
    assert "Marija je rekla ne." in out
    assert n == 1


def test_glosar_naprijed_i_obrnuti_redoslijed():
    det = rd.RodDetektor()
    out, n = det.primijeni(
        "Rekao je Aida da ide. Marko je otišla.",
        knjiga_id="f15c",
        glosar_rod={"Aida": "Ž", "Marko": "M"},
    )
    assert out == "Rekla je Aida da ide. Marko je otišao."
    assert n == 2


def test_stari_registar_se_ocisti(tmp_path):
    (tmp_path / "reg").mkdir()
    sirovo = {
        "Tada": {"rod": "Ž", "clue_m": 0, "clue_z": 5},
        "Marija": {"rod": "Ž", "clue_m": 0, "clue_z": 3},
    }
    (tmp_path / "reg" / "f15e.json").write_text(json.dumps(sirovo), encoding="utf-8")
    det = rd.RodDetektor()
    podaci = det._dohvati_registar("f15e")._data
    assert "Tada" not in podaci
    assert "Marija" in podaci


def test_brzina_40_likova():
    imena = [f"Lik{'abcdefghij'[i % 10]}{'klmnopqrst'[i // 10]}" for i in range(40)]
    poznati = {ime: ("Ž" if i % 2 else "M") for i, ime in enumerate(imena)}
    tekst = " ".join(
        f"{ime} je {'rekla' if poznati[ime] == 'Ž' else 'rekao'} da ide." for ime in imena
    )
    tekst = tekst * 10
    t0 = time.perf_counter()
    out, n = rd._koriguj_chunk(tekst, poznati, "f15d")
    assert time.perf_counter() - t0 < 0.2
    assert n == 0
    assert out == tekst


def test_imenice_uz_sam_nisu_participi():
    assert rd.prebroji_pripovjedaca("<p>Slušala sam radio.</p>") == (0, 1)
    tekst = "<p>Čitala sam scenario, slušala sam radio i gledala sam film.</p>"
    out, n, _rod, _flag = rd.uskladi_pripovjedaca(tekst, "M")
    assert out == tekst
    assert n == 0


def test_participi_uz_sam_i_dalje_rade():
    tekst = "<p>Bila sam umorna, rekao sam to i otišao sam kući.</p>"
    out, n, rod, _flag = rd.uskladi_pripovjedaca(tekst, "Ž")
    assert out == "<p>Bila sam umorna, rekla sam to i otišla sam kući.</p>"
    assert n == 2
    assert rod == "Ž"


def test_replika_s_crticom_nije_pripovjedac():
    tekst = "<p>— Bila sam tamo — rekao je Jorg. Bio sam miran.</p>"
    assert rd.prebroji_pripovjedaca(tekst) == (1, 0)


def test_spremi_pod_lockom():
    reg = rd._RodRegistar("f15g")
    greske = []

    def radi(k):
        try:
            for i in range(100):
                reg.dodaj_clue(f"Lik{k}x{chr(97 + i % 20)}", "M")
                reg.spremi()
        except Exception as e:  # noqa: BLE001
            greske.append(e)

    niti = [threading.Thread(target=radi, args=(k,)) for k in range(4)]
    for n in niti:
        n.start()
    for n in niti:
        n.join()
    assert not greske
    assert isinstance(json.loads(reg._path.read_text(encoding="utf-8")), dict)
