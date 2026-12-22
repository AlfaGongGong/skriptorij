"""C01 DIO 2/2: rute za kljuceve i uklonjena ruta."""
import json

import pytest

import app as app_mod


class _Flota:
    def reload(self):
        pass


@pytest.fixture
def klijent(tmp_path, monkeypatch):
    cfg = tmp_path / "dev_api.json"
    monkeypatch.setattr(app_mod, "_CONFIG_PATH", str(cfg))
    monkeypatch.setattr(app_mod, "_get_fleet", lambda: _Flota())
    a = app_mod.create_app()
    a.config["TESTING"] = True
    with a.test_client() as c:
        yield c, cfg, a


def _citaj(cfg):
    return json.loads(cfg.read_text("utf-8"))


def test_naziv_provajdera_se_cisti(klijent):
    c, cfg, _ = klijent
    assert c.post("/api/keys/gem.ini", json={"key": "AIzaNovi00001"}).status_code == 200
    assert _citaj(cfg) == {"GEMINI": ["AIzaNovi00001"]}


def test_dict_oblik_dodaj_i_brisi(klijent):
    c, cfg, _ = klijent
    cfg.write_text(json.dumps({"GEMINI": {"key_2": "AIzaStari0002"}}), "utf-8")
    assert c.post("/api/keys/gemini", json={"key": "AIzaNovi00003"}).status_code == 200
    assert sorted(_citaj(cfg)["GEMINI"].values()) == ["AIzaNovi00003", "AIzaStari0002"]
    assert c.delete("/api/keys/gemini/0").status_code == 200
    assert list(_citaj(cfg)["GEMINI"].values()) == ["AIzaNovi00003"]
    assert c.delete("/api/keys/gemini/5").status_code == 400


def test_stara_ruta_vise_ne_postoji(klijent):
    _, _, a = klijent
    assert "/api/clean_annotations" not in {r.rule for r in a.url_map.iter_rules()}
