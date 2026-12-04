"""L50-2: prompti traze dijalog u crticama, ne u navodnicima."""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]


def _t(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_prompti_bez_dopustanja_navodnika_za_dijalog():
    p = _t("core/prompts.py")
    assert "\u00bbtekst\u00bb ili" not in p
    assert "Dijalog u navodnicima \u201e\u2026\u201d je ISPRAVAN" not in p
    assert "REPLIKE DIJALOGA" in p
    # N02: 'ISKLJUCIVO s em-crticom' bila je u V2 TIP_BLOKA_PATCHES (arhivirano)


def test_workers_scorer_ne_hvali_navodnike():
    w = _t("processing/workers.py")
    assert "je ISPRAVAN i ne kaznjava se" not in w
    assert "replika s em-crticom" in w


def test_prompt_se_slaze():  # N02: V2 get_system_prompt arhiviran, provjera na V1 predlosku
    from core.prompts import PREVODILAC_TEMPLATE
    assert "em-crtic" in PREVODILAC_TEMPLATE and "NIKAD u navodnicima" in PREVODILAC_TEMPLATE
