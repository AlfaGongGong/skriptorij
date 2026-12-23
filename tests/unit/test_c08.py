"""C08: losi odgovori AI-ja i velicina KES-a."""
from core import sidro
from core.text_utils import _detektuj_halucinaciju, _smart_extract, _unescape_json_fallback


def test_json_bez_teksta_se_odbija():
    assert _smart_extract('{"prijevod": "Bok."}') == ""
    assert _smart_extract('{"tekst": ["a", "b"]}') == ""
    assert _smart_extract('{"tekst": "Bok."}') == "Bok."


def test_kod_slova_postaje_slovo():
    assert _unescape_json_fallback(chr(92) + "u010dekao") == "\u010dekao"


def test_prekratak_odgovor():
    assert _detektuj_halucinaciju("a" * 200, "Ne mogu.")
    assert not _detektuj_halucinaciju("Da.", "Da.")


def test_kes_ima_granicu(monkeypatch):
    monkeypatch.setattr(sidro, "KES", {})
    monkeypatch.setattr(sidro, "KES_MAKS", 3)
    for i in range(5):
        sidro.zapamti(i, i)
    assert list(sidro.KES) == [2, 3, 4]
