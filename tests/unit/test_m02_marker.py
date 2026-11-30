from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MARKER = "<p>[[NEPREVEDENO: blok 3]]</p>"
NORMALNO = ("<p>Ona je polako otvorila teška vrata i zagledala se u mrak koji ih je čekao, "
            "a vjetar je nosio miris vlažne zemlje i dalekih požara kroz prazne hodnike dvorca.</p>")


def test_cleaner():
    from utils.checkpoint_cleaner import _je_placeholder
    assert _je_placeholder(MARKER)
    assert not _je_placeholder(NORMALNO)


def test_text_utils():
    from core.text_utils import _je_placeholder
    assert _je_placeholder(MARKER)
    assert not _je_placeholder(NORMALNO)


def test_pipeline_lokalni():
    from processing.pipeline import _je_placeholder_lokalni
    assert _je_placeholder_lokalni(MARKER)
    assert not _je_placeholder_lokalni(NORMALNO)


def test_kratki_izlaz_bez_engleskog_originala():
    src = (ROOT / "processing/workers.py").read_text("utf-8")
    i = src.index("sumnjivo kratak output")
    blok = src[i:i + 400]
    assert "final_parts.append(chunks[i])" not in blok
    assert "NEPREVEDENO" in blok


def test_kratki_chk_odbacen():
    src = (ROOT / "processing/pipeline.py").read_text("utf-8")
    assert "len(_text_src) >= 200 and len(_text_chk) < 50" in src
