from config.ai_config import JEZICNE_ULOGE, PROVIDER_PRIORITY, STRICT_PROVIDER_ROLES
from network import http_client as hc
from tests.unit.test_f05_zadnja_linija import _pokreni


def test_gemma_nije_u_jezicnim_ulogama():
    for uloga in JEZICNE_ULOGE:
        assert "GEMMA" not in PROVIDER_PRIORITY[uloga]
    for lista in STRICT_PROVIDER_ROLES.values():
        assert "GEMMA" not in lista
    assert "GEMMA" in PROVIDER_PRIORITY["SCORER"]


class _Odgovori(dict):
    def __init__(self, *a):
        super().__init__(*a)
        self.zastavice = []

    def get(self, k, d=None):
        self.zastavice.append(hc.BEZ_GEMME.get())
        return super().get(k, d)


def test_router_ne_zove_gemmu_za_jezik(monkeypatch, tmp_path):
    for uloga in JEZICNE_ULOGE:
        o = _Odgovori({"GEMMA": "x"})
        _, pozvani = _pokreni(monkeypatch, tmp_path, uloga, o)
        assert "GEMMA" not in pozvani, uloga
        assert o.zastavice and all(o.zastavice)


def test_provjere_i_dalje_smiju_gemmu(monkeypatch, tmp_path):
    o = _Odgovori({"GEMMA": "x"})
    _, pozvani = _pokreni(monkeypatch, tmp_path, "GUARDIAN", o)
    assert "GEMMA" in pozvani
    assert not any(o.zastavice)
