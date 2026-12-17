import asyncio
import json

from core import quality
from processing import workers

PROZA = "Marko je dugo sjedio kraj prozora i gledao kako kiša pada po krovovima staroga grada. "


def test_rezervna_ocjena_ne_izmislja():
    qa = workers._qa_ocjena("<p>" + PROZA + "</p>")
    assert qa["bez_ai"] is True
    assert qa["ukupno"] <= quality._QUALITY_RESCUE_THRESHOLD
    assert "vjernost" not in qa and "stil" not in qa


def test_bez_ai_nema_ponovnog_prevodjenja():
    qa = {"ukupno": 5.0, "bez_ai": True}
    assert workers._retry_s_feedbackom(None, "a", "b", qa, object(), 0) == ("a", qa, False)


def test_proza_nije_paratekst():
    tekst = PROZA * 3 + "Rekao je da ga literatura nikada nije zanimala."
    assert quality._je_nonprose_blok(tekst) is False


def test_isjecak_vidi_i_kraj():
    s = quality._isjecak("P" * 2000 + "KRAJ")
    assert s.startswith("PPP") and s.endswith("KRAJ")


def test_bez_ai_najvise_osam():
    meta = {}
    o = asyncio.run(quality._scoruj_kvalitetu(PROZA * 4, None, 0, "x", meta_out=meta))
    assert o <= 8.0 and meta["status"] == "heur_only"


def test_izvjestaj_koristi_stvarne_pragove(tmp_path):
    (tmp_path / "quality_scores.json").write_text(json.dumps({"a": 8.7}), "utf-8")
    r = quality.generiraj_report("k", str(tmp_path))
    assert r["karantena"] == 0 and r["iz_prve"] == 1
