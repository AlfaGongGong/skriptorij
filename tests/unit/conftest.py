"""Testovi ne smiju koristiti stvarne knjige iz checkpoint mape uredjaja (podudaranje imena _skr_*)."""
import pytest


@pytest.fixture(autouse=True)
def _prazna_checkpoint_mapa(tmp_path_factory, monkeypatch):
    import config.settings as cfg

    monkeypatch.setattr(cfg, "CHECKPOINT_BASE_DIR", tmp_path_factory.mktemp("cp_prazno"))


@pytest.fixture(autouse=True)
def _bez_spasavanja_preko_mreze(monkeypatch):
    """Spasavanje zove providera mimo _call_ai_engine; sa stvarnim kljucevima test je vrtio sve kljuceve."""
    import core.engine as eng

    async def _nista(self, *a, **k):
        return None, None

    monkeypatch.setattr(eng.SkriptorijAllInOne, "_call_single_provider", _nista)
