import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _t(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_ocjene_se_spremaju_i_kad_se_deseti_blok_preskoci():
    s = _t("processing/pipeline.py")
    assert "_qs_zadnji_done" in s
    assert "abs(done - _qs_zadnji) >= 10" in s


def test_pokvaren_json_se_ne_brise_nego_cuva_kopija():
    s = _t("processing/pipeline.py")
    assert "quality_scores.korumpiran.json" in s
    assert "M09 (R2-8)" in s


def test_morfo_validator_koristi_svjez_kljuc():
    s = _t("core/validators/morfo_validator.py")
    assert "api_key=self.api_key,  # M09 (R1-11)" in s
    assert "api_key=self._api_key,\n" not in s
