import pytest

P = pytest.importorskip("api.routes.processing", reason="processing.py se ne moze uvesti")


def test_aktivna_knjiga_bez_verifiera_ne_pada_na_staru(monkeypatch, tmp_path):
    root = tmp_path / "ck"
    (root / "_skr_Nova" / "checkpoints").mkdir(parents=True)
    st = root / "_skr_Stara" / "checkpoints"
    st.mkdir(parents=True)
    (st / "quality_verifier.json").write_text("{}", "utf-8")
    monkeypatch.setattr(P, "CHECKPOINT_BASE_DIR", root)
    monkeypatch.setattr(P, "SHARED_STATS", {"skr_dir": str(root / "_skr_Nova")})
    monkeypatch.setattr(P, "PROJECTS_ROOT", tmp_path)
    assert P._p26_knjiga() == "Nova"
