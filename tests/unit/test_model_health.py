import time

import network.model_health as mh


def _priprema(monkeypatch, tmp_path):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr(mh, "_PUT", tmp_path / "mh.json")
    monkeypatch.setattr(mh, "_stanje", {})
    monkeypatch.setattr(mh, "_ucitano", True)
    monkeypatch.setattr(mh, "_zadnji_upis", 0.0)


def test_parkira_nakon_praga(monkeypatch, tmp_path):
    _priprema(monkeypatch, tmp_path)
    for i in range(8):
        mh.zabiljezi("m", False, "503", "k%d" % (i % 2))
    assert mh.parkiran("m")


def test_jedan_kljuc_ne_parkira(monkeypatch, tmp_path):
    _priprema(monkeypatch, tmp_path)
    for _ in range(20):
        mh.zabiljezi("m", False, "503", "kkkk")
    assert not mh.parkiran("m")


def test_uspjeh_resetira(monkeypatch, tmp_path):
    _priprema(monkeypatch, tmp_path)
    for i in range(7):
        mh.zabiljezi("m", False, "503", "k%d" % (i % 2))
    mh.zabiljezi("m", True)
    mh.zabiljezi("m", False, "503", "k0")
    assert not mh.parkiran("m")


def test_pokusni_poziv_ponovo_parkira_duze(monkeypatch, tmp_path):
    _priprema(monkeypatch, tmp_path)
    for i in range(8):
        mh.zabiljezi("m", False, "503", "k%d" % (i % 2))
    mh._stanje["m"]["until"] = time.time() - 1
    assert not mh.parkiran("m")
    mh.zabiljezi("m", False, "503", "k0")
    assert mh.parkiran("m")
    assert mh._stanje["m"]["level"] == 2
