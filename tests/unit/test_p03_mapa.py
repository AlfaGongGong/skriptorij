from utils.checkpoint_cleaner import full_reset


def _mapa(base, ime):
    d = base / ("_skr_" + ime)
    (d / "checkpoints").mkdir(parents=True)
    return d


def _baza(monkeypatch, tmp_path):
    monkeypatch.setattr("config.settings.CHECKPOINT_BASE_DIR", tmp_path)


def test_slicno_ime_se_ne_brise(monkeypatch, tmp_path):
    _baza(monkeypatch, tmp_path)
    d = _mapa(tmp_path, "The_Wheel_of_Time")
    r = full_reset("The_Wheel_of_Osheim")
    assert r["obrisano_dir"] is None and d.exists()


def test_prazno_ime_ne_brise(monkeypatch, tmp_path):
    _baza(monkeypatch, tmp_path)
    d = _mapa(tmp_path, "Neka_Knjiga")
    assert full_reset("")["obrisano_dir"] is None
    assert d.exists()


def test_tocno_ime_i_prefiks_prevedeno(monkeypatch, tmp_path):
    _baza(monkeypatch, tmp_path)
    d = _mapa(tmp_path, "Neka_Knjiga")
    r = full_reset("PREVEDENO_Neka_Knjiga_STYLED")
    assert r["ok"] and not d.exists()
